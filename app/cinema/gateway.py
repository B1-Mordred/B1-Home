"""Unix-only control plane and short, receiver-bound leases on the LAN."""

import asyncio
import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

import aiohttp
from aiohttp import web

from ..nodes.catalog import address
from .library import NAS, Library, Plex, Problem, clean, granted, number
from .provision import Setup, route
from .stream import convert, file_response, proxy
from .targets import Target

SOCKET = "/cinema/gateway.sock"
PORT = 8896


@dataclass
class Session:
    key: str
    receiver: object
    provider: object
    row: dict
    project: str
    voice: str
    mode: str
    audio: int
    position: int
    deadline: float
    started: float
    start_position: int = 0
    state: str = "loading"
    reported: float = 0
    warning: str = ""
    seen: bool = False
    woken: bool = False

    @property
    def mime(self):
        if self.mode == "original":
            return self.row["mime"]
        return "audio/mpeg" if self.row["kind"] == "track" else "video/mp4"

    @property
    def base(self):
        return 0 if self.mode == "original" else self.start_position

    def valid(self):
        return self.deadline > time.monotonic()


def config(path):
    data = json.loads(path.read_text())
    for name in ("sources", "targets"):
        rows = data.get(name, [])
        if not isinstance(rows, list) or len(rows) > 32:
            raise ValueError()
        ids = set()
        for row in rows:
            key = row["id"]
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", key) or key in ids or key == "browser":
                raise ValueError()
            ids.add(key)
            if not all(row[k] and clean(row[k], 64) == row[k] for k in ("project", "name")):
                raise ValueError()
            voices = row.get("voices", [])
            if not isinstance(voices, list) or any(not isinstance(v, str) or not v for v in voices):
                raise ValueError()
            if "sections" in row and (
                not isinstance(row["sections"], list)
                or not all(isinstance(k, str) and k.isdecimal() for k in row["sections"])
            ):
                raise ValueError()
            if name == "sources" and row["type"] not in {"nas", "plex"}:
                raise ValueError()
            if name == "targets":
                address(row["ip"])
                if clean(row["room"], 44) != row["room"]:
                    raise ValueError()
    return data


class Gateway:
    def __init__(
        self,
        settings,
        http,
        root=Path("/nas"),
        private=Path("/connections"),
        online=False,
        *,
        store=Path("/pairs"),
        hints=Path("/players/players.json"),
    ):
        self.http = http
        self.bind = address(settings["bind"]) if settings.get("bind") else None
        self.library = Library(
            {
                r["id"]: NAS(r, root) if r["type"] == "nas" else Plex(r, private, http)
                for r in settings["sources"]
                if r["type"] == "nas" or online
            }
        )
        self.targets = {r["id"]: Target(r, http, store) for r in settings.get("targets", [])}
        self.sessions = {}
        self.slots = asyncio.Semaphore(2)
        self.guard = asyncio.Lock()
        self.loopback = ""
        self.listen = None
        self.setup = Setup(self, root, store, hints, online)

    async def stream_host(self, receiver):
        if not receiver or receiver.mode == "plex" or self.bind:
            return self.bind
        if not self.listen:
            raise Problem("Lokale Adresse von B1 fehlt.")
        host = route(receiver.ip)
        if host == receiver.ip:
            raise Problem("B1 ist kein Wiedergabeziel.")
        await self.listen(host)
        return host

    async def report(self, s, force=False):
        if not isinstance(s.provider, Plex) or s.receiver and s.receiver.mode == "plex":
            return
        if s.state not in {"playing", "paused", "stopped"}:
            return
        if not force and time.monotonic() - s.reported < 10:
            return
        s.reported = time.monotonic()
        try:
            async with asyncio.timeout(3):
                await s.provider.report(s.row, s.key, s.state, s.position)
            s.warning = ""
        except (aiohttp.ClientError, OSError, ValueError, LookupError, TypeError):
            s.warning = "Plex-Fortschritt konnte nicht synchronisiert werden."

    async def close(self, s, send=True):
        if self.sessions.pop(s.key, None) is not s:
            return
        s.deadline = 0
        if s.receiver and send:
            try:
                async with asyncio.timeout(5):
                    state, _ = await s.receiver.status()
                    if state in {"playing", "paused"}:
                        await s.receiver.command("stop")
            except Exception:  # noqa: BLE001 - a failed receiver must never keep a lease alive
                s.warning = "Gerätestopp unbestätigt."
        s.state = "stopped"
        if s.seen:
            await self.report(s, True)

    async def expire(self):
        while True:
            await asyncio.sleep(1)
            self.setup.expire()
            self.library.expire()
            for s in list(self.sessions.values()):
                if not s.valid():
                    await self.close(s)

    def check_selection(self, p, voice, provider, receiver):
        if (
            self.library.providers.get(provider.src["id"]) is not provider
            or not granted(provider.src, p, voice)
            or receiver
            and (
                self.targets.get(receiver.row["id"]) is not receiver
                or not granted(receiver.row, p, voice)
            )
        ):
            raise Problem("Freigabe hat sich geändert. Bitte erneut auswählen.")

    async def prepare(self, p, voice, provider, row, receiver, data):
        key = secrets.token_urlsafe(32)
        row = row | await provider.details(row)
        mode = data.get("mode", "original")
        audio = number(data.get("audio"), 99)
        if mode not in {"original", "copy", "convert"} or audio >= max(1, len(row.get("audio", []))):
            raise ValueError()
        if row["kind"] == "photo":
            mode = "original"
        elif (audio and mode == "original") or (row["kind"] == "track" and mode == "copy"):
            mode = "convert"
        if receiver and receiver.mode == "plex":
            if not isinstance(provider, Plex):
                raise Problem("Plex Companion benötigt einen Plex-Titel.")
            if mode != "original":
                raise Problem("Ton und Qualität bitte in der Plex-App wählen.")
        elif isinstance(provider, Plex):
            await provider.permit(row, key)
        now = time.monotonic()
        pos = 0 if row["kind"] == "photo" else min(number(data.get("position")), row["duration"] or 86400000)
        s = Session(key, receiver, provider, row, p, voice, mode, audio, pos, now + 35, now)
        s.start_position = pos
        return s

    async def start(self, p, voice, provider, row, receiver, data):
        if len(self.sessions) >= 12:
            raise Problem("Zu viele aktive Wiedergaben.")
        host = await self.stream_host(receiver)
        s = await self.prepare(p, voice, provider, row, receiver, data)
        if receiver:
            self.check_selection(p, voice, provider, receiver)
            if receiver.info()["binding"] != data.get("binding"):
                raise ValueError()
            ticket = self.setup.remember((p, voice), "media", (s, host, data["binding"]), seconds=30)
            return {"ticket": ticket, "wake": receiver.row.get("autoWake") is True}
        return await self.play(s, host, "")

    async def play(self, s, host, binding):
        key, row, pos = s.key, s.row, s.position
        p, voice, provider, receiver = s.project, s.voice, s.provider, s.receiver
        async with self.guard:
            if len(self.sessions) >= 12 or not s.valid():
                raise Problem("Wiedergabe abgelaufen oder belegt.")
            self.check_selection(p, voice, provider, receiver)
            if receiver and receiver.info()["binding"] != binding:
                raise ValueError()
            if receiver and any(
                other.receiver and other.receiver.ip == receiver.ip for other in self.sessions.values()
            ):
                raise Problem("Dieses Gerät ist belegt.")
            self.sessions[key] = s
        try:
            if receiver:
                await receiver.start(
                    f"http://{host}:{PORT}/watch/{key}", s.mime, row, pos - s.base, provider
                )
            s.deadline = time.monotonic() + 15
            return {
                "key": key,
                "mime": s.mime,
                "base": s.base,
                "mode": s.mode,
                "position": pos,
                "item": {
                    k: row[k] for k in ("id", "source", "title", "kind", "duration", "audio", "genres")
                },
            }
        except BaseException:
            await self.close(s, False)
            raise

    async def run(self, data):
        p, voice, op = data["project"], data["voice"], data["op"]
        targets = {k: t for k, t in self.targets.items() if granted(t.row, p, voice)}
        if op in {"list", "start", "details", "preflight", "catalogNight"}:
            blocked = self.library.sync(p, data.get("catalogPermits", {}), self.setup.store,
                                        source=data.get("source"))
            if op == "list":
                data = dict(data, catalogBlocked=blocked)
            elif data["source"] in blocked:
                raise Problem(blocked[data["source"]])
        if op == "catalogEnable":
            from .catalog import Snapshot

            provider = self.library.providers[data["source"]]
            if (voice or not self.setup.online or not isinstance(provider, Plex)
                    or provider.src["project"] != p or provider.binding != data["binding"]):
                raise ValueError()
            snapshot = Snapshot(self.setup.store, provider, data["secret"])
            self.library.drop(data["source"])
            snapshot.enabled.open("xb").close()
            return {}
        if op == "catalogForget":
            from .catalog import Snapshot

            sid = data["source"]
            snapshot = self.library.snapshots.get(sid)
            if snapshot and snapshot.key == data["secret"] and snapshot.provider.src["project"] == p:
                self.library.drop(sid)
            else:
                Snapshot.delete(self.setup.store, data["binding"], data["secret"])
            return {}
        if op == "catalogNight":
            sid = data["source"]
            snapshot = self.library.snapshots.get(sid)
            if (voice or not self.setup.online or not snapshot
                    or snapshot.provider.src["project"] != p or not data["run"]):
                raise ValueError()
            await self.library.read(sid, p, "", night=data["run"], renew=data["first"],
                                    extend=not data["first"], commit=data["commit"])
            return {"pending": bool(snapshot.working and snapshot.working.pending)}
        if op == "setup":
            return await self.setup.run(p, data["action"], data["scope"], data["args"])
        if op == "state":
            return {
                "sources": [
                    {k: self.library.providers[s].src[k] for k in ("id", "name", "type")}
                    for s in self.library.allowed(p, voice)
                ],
                "targets": [t.info() for t in targets.values()],
            }
        if op == "list":
            return await self.library.browse(p, voice, data)
        if op == "device":
            t = targets[data["target"]]
            if (data["command"] == "pair" or data["command"] != "probe"
                    and data.get("binding") != t.info()["binding"]):
                raise ValueError()
            if data["command"] not in t.info()["actions"]:
                raise ValueError()
            return {"text": await t.command(data["command"])}
        if op in {"wakePrepared", "playPrepared"}:
            ticket = data["ticket"]
            s, host, binding = self.setup.recall((p, voice), "media", ticket)
            if op == "wakePrepared":
                receiver = s.receiver
                self.check_selection(p, voice, s.provider, receiver)
                if (not receiver.row.get("autoWake") or s.woken
                        or receiver.info()["binding"] != binding
                        or any(r.receiver and r.receiver.ip == receiver.ip for r in self.sessions.values())):
                    raise ValueError()
                s.woken = True
                await receiver.command("wake")
                await asyncio.sleep(min(15, number(receiver.row.get("wakeSeconds", 6))))
                return {"ok": True}
            self.setup.pending.pop(ticket)
            return await self.play(s, host, binding)
        if op in {"start", "details", "preflight"}:
            provider, row = await self.library.get(p, voice, data["source"], data["id"])
            if op == "details":
                return await provider.details(row)
            target = targets[data["device"]] if data.get("device") else None
            if target and target.info()["binding"] != data.get("binding"):
                raise ValueError()
            if op == "preflight":
                await self.prepare(p, voice, provider, row, target, data)
                self.check_selection(p, voice, provider, target)
                return {"ok": True}
            return await self.start(p, voice, provider, row, target, data)
        s = self.sessions[data["key"]]
        if (p, voice) != (s.project, s.voice) or not s.valid():
            raise ValueError()
        if op == "stop":
            await self.close(s)
        elif op == "beat":
            s.deadline = time.monotonic() + 15
            prev = s.state
            if s.receiver:
                async with asyncio.timeout(7):
                    state, pos = await s.receiver.status()
                if state == "stopped" and not s.seen and time.monotonic() - s.started < 15:
                    state = "loading"
                if state in {"playing", "paused"}:
                    s.position = pos + s.base
            else:
                state = data["state"]
                if state not in {"playing", "paused", "stopped", "loading"}:
                    raise ValueError()
                s.position = number(data["position"])
            if state == "loading" and time.monotonic() - s.started > 60 and not s.seen:
                state = "stopped"
            s.state = state
            if state == "playing":
                s.seen = True
            if state == "stopped":
                await self.close(s, False)
            elif s.seen:
                await self.report(s, prev != state)
        elif op == "control" and s.receiver:
            cmd = data["command"]
            if cmd not in {"pause", "play", "seek"}:
                raise ValueError()
            if s.row["kind"] == "photo":
                raise Problem("Bei einem einzelnen Foto sind Pause, Fortsetzen und Spulen nicht verfügbar.")
            if cmd == "seek" and s.mode != "original":
                raise Problem("Zum Spulen Originalqualität wählen.")
            await s.receiver.command(cmd, number(data.get("position")))
        else:
            raise ValueError()
        return {"state": s.state, "position": s.position, "warning": s.warning}

    async def rpc(self, req):
        try:
            return web.json_response(await self.run(await req.json()))
        except Problem as exc:
            return web.json_response({"error": str(exc)}, status=422)
        except Exception:  # noqa: BLE001 - never disclose tokens or paths from external adapters
            return web.json_response({"error": "Quelle, Gerät oder Verbindung prüfen."}, status=422)

    async def art(self, req):
        try:
            h = req.headers
            provider, row = await self.library.get(
                req.query["p"], req.query["v"], h["Source"], h["Item"]
            )
            if not row["_cover"]:
                raise ValueError()
            return await self.original(req, provider, row, lambda: True, True)
        except (ValueError, KeyError, OSError):
            raise web.HTTPNotFound()

    async def original(self, req, provider, row, valid, art=False):
        if isinstance(provider, NAS):
            f = await asyncio.to_thread(provider.open, row, art)
            mime = "image/jpeg" if art and row["kind"] != "photo" else row["mime"]
            return await file_response(req, f, mime, valid)
        path = row["_cover" if art else "_part"]
        try:
            return await proxy(
                req, self.http, provider.url + path, valid, provider.headers,
                None if art else row["mime"], art,
            )
        except web.HTTPForbidden:
            if provider.on_denied:
                provider.on_denied()
            raise

    async def stream(self, req, origin):
        if origin == "lan" and req.match_info["key"] in self.setup.clips:
            return self.setup.stream(req, req.match_info["key"])
        s = self.sessions.get(req.match_info["key"])
        if not s or not s.valid():
            raise web.HTTPForbidden()
        if origin == "lan" and (
            not s.receiver or s.receiver.mode == "plex" or req.remote != s.receiver.ip
        ):
            raise web.HTTPForbidden()
        if origin == "web" and s.receiver:
            raise web.HTTPForbidden()
        if origin == "loop" or s.mode == "original":
            return await self.original(req, s.provider, s.row, s.valid)
        return await convert(req, self.loopback + s.key, s, s.valid, self.slots)

    def app(self, origin):
        app = web.Application(client_max_size=16384)
        if origin == "web":

            async def registered(req):
                return web.json_response(self.setup.registered(labels=req.query.get("labels") == "1"))

            app.router.add_get("/registered", registered)
            app.router.add_post("/rpc", self.rpc)
            app.router.add_get("/art", self.art)

        async def watch(req):
            return await self.stream(req, origin)

        app.router.add_get("/watch/{key}", watch)
        if origin == "lan":

            async def dlna(req, res):
                res.headers["transferMode.dlna.org"] = "Streaming"
                res.headers["contentFeatures.dlna.org"] = "DLNA.ORG_OP=" + (
                    "01" if res.headers.get("Accept-Ranges") == "bytes" else "00"
                )
                res.headers["Access-Control-Allow-Origin"] = "*"

            app.on_response_prepare.append(dlna)
        return app


async def serve():
    import sys

    settings = config(Path("/connections/config.json"))
    trace = aiohttp.TraceConfig()

    async def deny_redirect(*args):
        raise ValueError()

    trace.on_request_redirect.append(deny_redirect)
    async with aiohttp.ClientSession(
        trust_env=False,
        cookie_jar=aiohttp.DummyCookieJar(),
        headers={"Accept-Encoding": "identity"},
        trace_configs=[trace],
    ) as http:
        service = Gateway(settings, http, online=os.getenv("B1_PLEX_ONLINE") == "true")
        if sys.argv[1:] == ["check"]:
            for name, provider in service.library.providers.items():
                if isinstance(provider, NAS) and (
                    provider.root.is_symlink() or not provider.root.is_dir()
                ):
                    raise SystemExit("NAS-Verzeichnis fehlt: " + name)
            print(
                f"{len(service.library.providers)} Quellen und {len(service.targets)} Geräte konfiguriert. Keine Wiedergabe gestartet."
            )
            return
        runners = []

        async def runner(kind):
            r = web.AppRunner(
                service.app(kind), access_log=None, handler_cancellation=True, shutdown_timeout=3
            )
            await r.setup()
            runners.append(r)
            return r

        local = await runner("loop")
        await web.TCPSite(local, "127.0.0.1", 0).start()
        service.loopback = f"http://127.0.0.1:{local.addresses[0][1]}/watch/"
        lan = await runner("lan")
        listening = set()
        lock = asyncio.Lock()

        async def listen(host):
            async with lock:
                if host not in listening:
                    await web.TCPSite(lan, host, PORT).start()
                    listening.add(host)

        service.listen = listen
        if service.bind:
            await listen(service.bind)
        Path(SOCKET).unlink(missing_ok=True)
        await web.UnixSite(await runner("web"), SOCKET).start()
        Path(SOCKET).chmod(0o600)
        try:
            await service.expire()
        finally:
            await asyncio.gather(*(service.close(s) for s in list(service.sessions.values())))
            for r in runners:
                await r.cleanup()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    os.umask(0o077)
    try:
        asyncio.run(serve())
    except (OSError, ValueError, TypeError, LookupError, RuntimeError):
        raise SystemExit("Medienkonfiguration, Token-Datei, Port und NAS-Zugriff prüfen.")
