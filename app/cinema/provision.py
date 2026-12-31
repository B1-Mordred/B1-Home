"""Owner-approved additions to the read-only installation. Runs only inside the media gateway."""

import asyncio
import copy
import json
import os
import re
import secrets
import socket
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from xml.etree.ElementTree import ParseError

import aiohttp
from defusedxml.common import DefusedXmlException

from ..nodes.catalog import address, checked_text, device_text, digest
from .library import NAS, Plex, Problem, bounded, clean
from .targets import Target


def private_write(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as f:
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def label(value, size=64):
    if not isinstance(value, str) or not value or clean(value, size) != value:
        raise Problem("Name oder Raum prüfen.")
    return value


def route(ip):
    # Ask the host for the outbound interface without sending a datagram.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((address(ip), 1900))
        return address(sock.getsockname()[0])


def available_servers(resources):
    for entry in resources:
        if "server" not in entry.get("provides", "").split(","):
            continue
        token = entry.get("accessToken", "")
        if not isinstance(token, str) or not re.fullmatch(r"[a-zA-Z0-9._~=-]{8,4096}", token):
            continue
        for connection in entry.get("connections", []):
            url = connection.get("uri", "").rstrip("/")
            if not re.fullmatch(r"https://[a-zA-Z0-9._-]+(?::[0-9]{1,5})?", url):
                continue
            try:
                port = urlsplit(url).port
            except ValueError:
                continue
            if port == 0:
                continue
            mode = "Relay" if connection.get("relay") else "LAN" if connection.get("local") else "Remote"
            yield {
                "name": label(entry["name"]),
                "url": url,
                "token": token,
                "mode": mode,
                "owner": "eigen" if entry.get("owned") else "geteilt",
            }


class Setup:
    def __init__(self, gateway, root, store, hints, online):
        self.g = gateway
        self.root, self.store, self.hints, self.online = root, store, hints, online
        self.path = store / "media.json"
        self.data = {"sources": {}, "targets": {}, "rights": {}}
        self.lock = asyncio.Lock()
        self.pending = {}
        self.clips = {}
        if self.path.is_file():
            if self.path.is_symlink():
                raise ValueError()
            self.data = json.loads(self.path.read_text())
            for group in ("sources", "targets"):
                for key, row in self.data[group].items():
                    if (
                        key != row["id"]
                        or not re.fullmatch("[a-z][a-z0-9_-]{0,30}", key)
                        or key in self.table(group)
                    ):
                        raise Problem("Doppelte Medienkennung. Lokale Einrichtung prüfen.")
                    if group == "sources" and row["type"] == "plex" and not online:
                        continue
                    self.add(group, self.make(group, row))
                for key, item in self.table(group).items():
                    row = self.row(group, item)
                    override = self.data["rights"].get(self.signature(group, row))
                    if override is not None:
                        row["voices"] = override

    def table(self, group):
        if group not in ("targets", "sources"):
            raise ValueError()
        return self.g.targets if group == "targets" else self.g.library.providers

    @staticmethod
    def row(group, item):
        return item.row if group == "targets" else item.src

    @staticmethod
    def signature(group, row):
        return digest([group, {k: v for k, v in row.items() if k != "voices"}])

    def make(self, group, row):
        if group == "targets":
            return Target(row, self.g.http, self.store)
        return NAS(row, self.root) if row["type"] == "nas" else Plex(row, self.store, self.g.http)

    def add(self, group, obj):
        key = self.row(group, obj)["id"]
        self.table(group)[key] = obj
        if group == "sources":
            self.g.library.cache.pop(key, None)
            previous = self.g.library.snapshots.pop(key, None)
            if previous:
                previous.cancel()
            self.g.library.locks[key] = asyncio.Lock()

    def save(self, data):
        private_write(self.path, json.dumps(data, ensure_ascii=False))
        self.data = data

    def entries(self, project):
        rows = []
        for group in ("targets", "sources"):
            for key, obj in self.table(group).items():
                row = self.row(group, obj)
                if row["project"] == project:
                    fields = ("id", "type", "name", "room", "note", "voices", "autoWake", "discovery")
                    rows.append(
                        dict(
                            group=group,
                            editable=key in self.data[group],
                            hasMac=bool(row.get("mac")),
                            **({"catalogBinding": obj.binding} if isinstance(obj, Plex) else {}),
                            **{k: row[k] for k in fields if k in row},
                        )
                    )
        return rows

    def folders(self):
        if not self.root.is_dir():
            return []
        return sorted(
            d.name
            for d in self.root.iterdir()
            if re.fullmatch("[a-z][a-z0-9_-]{0,30}", d.name)
            and d.name != "browser"
            and not d.is_symlink()
            and d.is_dir()
            and d.name not in self.g.library.providers
            and d.name not in self.data["sources"]
        )[:128]

    def found(self):
        if self.hints.is_symlink() or not self.hints.is_file() or self.hints.stat().st_size > 65536:
            return {}
        snapshot = json.loads(self.hints.read_text())
        if not 0 <= time.monotonic() - snapshot["at"] <= 85:
            return {}
        rows = {}
        for ref, hint in snapshot["players"].items():
            if (
                len(rows) < 64
                and re.fullmatch("[0-9a-f]{64}", ref)
                and hint["via"] in ("SSDP", "mDNS")
                and re.fullmatch("[a-f0-9]{32}", hint["uuid"])
                and (
                    digest(["media", hint["uuid"]]) == ref
                    or hint.get("samsung") is True and hint["via"] == "SSDP"
                    and int(hint["uuid"], 16) != 0
                    and ref in {digest(["tv", digest("uuid:" + value)])
                                for value in (hint["uuid"], str(uuid.UUID(hint["uuid"])))}
                )
            ):
                rows[ref] = {
                    "ip": address(hint["ip"]),
                    "uuid": hint["uuid"],
                    "via": hint["via"],
                    "samsung": hint["via"] == "SSDP" and hint.get("samsung") is True,
                    "model": clean(hint.get("model"), 48),
                    "name": clean(hint.get("name"), 48),
                }
        return rows

    def registered(self, *, labels=False):
        # Only the desk reads this projection. An address match suppresses a duplicate
        # prompt, but never changes a registered destination or its permissions.
        known = {}
        for target in self.g.targets.values():
            ref = target.row.get("discovery")
            if ref:
                known[ref] = target.row["project"]
        if self.g.targets:
            for ref, hint in self.found().items():
                owners = {v.row["project"] for v in self.g.targets.values() if v.ip == hint["ip"]}
                if len(owners) == 1:
                    known.setdefault(ref, owners.pop())
        if labels:
            # An address-only match suppresses a duplicate prompt but must
            # never transfer a user's name to a different receiver.
            names = {}
            for target in self.g.targets.values():
                row = target.row
                ref = row.get("discovery")
                if ref and known.get(ref) == row["project"]:
                    names[ref] = dict(name=device_text(row.get("name"), 64),
                                      room=device_text(row.get("room"), 44),
                                      note=device_text(row.get("note")))
            return {"owners": known, "labels": names}
        return known

    def expire(self):
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        self.clips = {k: v for k, v in self.clips.items() if v[0] > now}

    def remember(self, scope, kind, value, seconds=180):
        self.expire()
        now = time.monotonic()
        if len(self.pending) >= 128:
            raise Problem("Zu viele offene Anfragen. Bitte kurz warten.")
        key = secrets.token_urlsafe(24)
        self.pending[key] = (now + seconds, scope, kind, value)
        return key

    def recall(self, scope, kind, ticket):
        until, owner, purpose, value = self.pending.get(ticket, (0, None, None, None))
        if owner != scope or kind != purpose or until <= time.monotonic():
            raise Problem("Auswahl abgelaufen. Bitte erneut suchen.")
        return value

    async def identify(self, scope, ref, hint):
        mode = "cast" if hint["via"] == "mDNS" else "dlna"
        unit = {"ip": hint["ip"], "type": mode, "discovery": ref, "uuid": hint["uuid"]}
        model = hint["model"]
        name = hint["name"]
        manufacturer = ""
        if mode == "dlna":
            try:
                player = Target(dict(unit, id="inspect"), self.g.http, self.store)
                async with asyncio.timeout(5):
                    await player.discover()
                manufacturer, model, name = player.identity
                if "samsung" in (manufacturer + " " + name + " " + model).casefold():
                    unit["type"] = "samsung"
            except (
                OSError,
                ValueError,
                LookupError,
                aiohttp.ClientError,
                ParseError,
                DefusedXmlException,
            ):
                pass
        if hint.get("samsung") and mode == "dlna" and not manufacturer:
            unit["type"] = "samsung"
            manufacturer = "Samsung"
            name = name or model or "Samsung TV"
        ticket = self.remember(scope, "tv", unit)
        return {
            "ticket": ticket,
            "ref": ref,
            "type": unit["type"],
            "manufacturer": manufacturer,
            "model": model,
            "name": name or model or ("Chromecast" if mode == "cast" else "DLNA-Gerät"),
        }

    async def discover(self, scope, allowed):
        # The desk has already filtered the snapshot for this project and owner.
        used = self.registered()
        found = [(ref, h) for ref, h in self.found().items() if ref in allowed and ref not in used]
        return {"devices": await asyncio.gather(*(self.identify(scope, k, v) for k, v in found[:16]))}

    async def plex_api(self, client, path, token=None):
        headers = {
            "X-Plex-Client-Identifier": client,
            "X-Plex-Product": "JARVIS B1",
            "Accept": "application/json",
        }
        if token:
            headers["X-Plex-Token"] = token
        host = "clients.plex.tv" if token else "plex.tv"
        async with self.g.http.request(
            "POST" if path.startswith("pins?") else "GET",
            f"https://{host}/api/v2/{path}",
            headers=headers,
            timeout=10,
            allow_redirects=False,
        ) as r:
            if r.status not in (200, 201):
                raise Problem("Plex-Anmeldung nicht bestätigt.")
            return json.loads(await bounded(r, 2 * 1024 * 1024))

    async def plex(self, scope, action, args):
        if not self.online:
            raise Problem("Plex ist im lokalen Startprofil deaktiviert.")
        if action == "plexLogin":
            client = secrets.token_hex(16)
            pin = await self.plex_api(client, "pins?strong=true")
            url = "https://app.plex.tv/auth#!?" + urlencode(
                {"clientID": client, "code": pin["code"], "context[device][product]": "JARVIS B1"}
            )
            return {"url": url, "ticket": self.remember(scope, "login", (client, int(pin["id"])))}
        client, pin = self.recall(scope, "login", args["ticket"])
        result = await self.plex_api(client, "pins/" + str(pin))
        token = result.get("authToken")
        if not token:
            return {"waiting": True}
        resources = await self.plex_api(client, "resources?includeHttps=1&includeRelay=1", token)
        self.pending.pop(args["ticket"], None)
        options = {}
        for item in available_servers(resources):
            if len(options) >= 64:
                break
            key = self.remember(scope, "server", dict(item, client=client))
            options[key] = {k: v for k, v in item.items() if k != "token"}
        return {"servers": options}

    def receiver(self, scope, args):
        if args.get("ticket"):
            item = self.recall(scope, "tv", args["ticket"])
            hint = self.found().get(item["discovery"])
            if (
                item["discovery"] not in args["allowed"]
                or not hint
                or hint["ip"] != item["ip"]
                or hint["via"] != ("mDNS" if item["type"] == "cast" else "SSDP")
            ):
                raise Problem("Gerät nicht mehr eindeutig erreichbar. Bitte erneut suchen.")
            row = dict(item)
        else:
            row = {"ip": address(args["ip"])}
        mode = args["type"]
        if mode not in ("dlna", "samsung", "cast", "plex"):
            raise ValueError()
        if args.get("ticket") and mode != row["type"] and {mode, row["type"]} != {"samsung", "dlna"}:
            raise ValueError()
        if mode == "cast":
            row["uuid"] = row.get("uuid") or args["uuid"]
        else:
            row.pop("uuid", None)
        if mode == "plex":
            row["client"] = args["client"]
        if mode == "samsung" and args.get("sha256"):
            row["sha256"] = args["sha256"].replace(":", "").lower()
        if args.get("mac"):
            row.update(mac=args["mac"].replace(":", "").lower(), autoWake=args.get("autoWake") is True)
        if any(t.ip == row["ip"] and t.mode == mode for t in self.g.targets.values()):
            raise Problem("Dieses Gerät ist für diese Verbindung bereits registriert.")
        return dict(row, type=mode, room=label(args["room"], 44))

    def register(self, scope, args):
        project = scope[0]
        group = args["group"]
        table = self.table(group)
        if len(set(table) | set(self.data[group])) >= 32:
            raise Problem("Maximal 32 Einträge pro Kategorie.")
        row = {
            "project": project,
            "name": label(args["name"]),
            "voices": args["voices"],
            "id": "m" + secrets.token_hex(10),
        }
        token = None
        if group == "targets":
            row.update(self.receiver(scope, args))
            checked_text(row["name"], 64)
            checked_text(row["room"], 44)
            row["note"] = checked_text(args.get("note", ""))
        elif args["type"] == "nas" and args["folder"] in self.folders():
            row.update(type="nas", id=args["folder"])
        elif args["type"] == "plex" and self.online:
            server = self.recall(scope, "server", args["ticket"])
            row.update(type="plex", url=server["url"], client=server["client"])
            token = self.store / (row["id"] + ".token")
            private_write(token, server["token"])
        else:
            raise Problem("Quelle nicht verfügbar. Freigabe und Startprofil prüfen.")
        try:
            obj = self.make(group, row)
            data = copy.deepcopy(self.data)
            data[group][row["id"]] = row
            self.save(data)
        except Exception:
            if token:
                token.unlink(missing_ok=True)
            raise
        self.add(group, obj)
        if row["type"] != "nas":
            self.pending.pop(args.get("ticket"), None)
        return {"id": row["id"], "ref": row.get("discovery"), "text": "Gespeichert."}

    def edit(self, p, action, args):
        group, key = args["group"], args["id"]
        table = self.table(group)
        row = self.row(group, table[key])
        if row["project"] != p:
            raise ValueError()
        if group == "sources" and self.g.library.locks[key].locked():
            raise Problem("Quelle wird gerade eingelesen. Bitte kurz warten.")
        if any(
            key == (s.receiver.row["id"] if s.receiver else None)
            if group == "targets"
            else key == s.provider.src["id"]
            for s in self.g.sessions.values()
        ):
            raise Problem("Bitte zuerst die Wiedergabe beenden.")
        data = copy.deepcopy(self.data)
        if action == "rights":
            if "visibleVoices" in args and args.get("clearVoices") is not True:
                available = set(args["visibleVoices"])
                hidden = {v for v in row.get("voices", []) if v not in available and v != "*"}
                if not available and "*" in row.get("voices", []):
                    hidden.add("*")
                args["voices"] = sorted(set(args["voices"]) | hidden)
            if key in data[group]:
                updated = dict(row, voices=args["voices"], name=label(args["name"]))
                if group == "targets":
                    checked_text(updated["name"], 64)
                    updated.update(
                        room=checked_text(label(args["room"], 44), 44),
                        autoWake=args.get("autoWake", row.get("autoWake")) is True,
                    )
                    if "note" in args:
                        updated["note"] = checked_text(args["note"])
                    if "mac" in args:
                        if args["mac"]:
                            updated["mac"] = args["mac"].replace(":", "")
                        else:
                            updated.pop("mac", None)
                obj = self.make(group, updated)
                data[group][key] = updated
                self.save(data)
                self.add(group, obj)
            else:
                data["rights"][self.signature(group, row)] = args["voices"]
                self.save(data)
                row["voices"] = args["voices"]
        elif action == "remove" and key in data[group]:
            del data[group][key]
            self.save(data)
            del table[key]
            if group == "sources":
                self.g.library.drop(key)
                self.g.library.locks.pop(key, None)
                if row["type"] == "plex":
                    (self.store / (key + ".token")).unlink(missing_ok=True)
            else:
                (self.store / (key + ".pair")).unlink(missing_ok=True)
                self.clips = {k: v for k, v in self.clips.items() if v[1] != row["ip"]}
        else:
            raise ValueError()
        return {"text": "Einrichtung aktualisiert."}

    async def run(self, project, action, scope, args):
        scope = (project, scope)
        if action == "overview":
            return {"entries": self.entries(project), "folders": self.folders(), "online": self.online}
        if action == "discover":
            return await self.discover(scope, args["allowed"])
        if action in ("plexLogin", "plexServers"):
            return await self.plex(scope, action, args)
        if action in ("register", "rights", "remove"):
            if self.lock.locked():
                raise Problem("Testwiedergabe läuft. Bitte kurz warten.")
            async with self.lock:
                if action == "register":
                    return self.register(scope, args)
                return self.edit(project, action, args)
        if action == "preparePair":
            target = self.g.targets[args["id"]]
            if target.row["project"] != project or target.mode != "samsung":
                raise ValueError()
            value = await target.samsung("pair", defer=True)
            return {"ticket": self.remember(scope, "pair", (target, value), seconds=4)}
        if action == "savePair":
            target, value = self.recall(scope, "pair", args["ticket"])
            self.pending.pop(args["ticket"])
            if self.g.targets.get(target.row["id"]) is not target or time.monotonic() >= args["until"]:
                raise ValueError()
            if any(s.receiver is target for s in self.g.sessions.values()):
                raise Problem("Vor dem erneuten Koppeln die laufende Wiedergabe beenden.")
            previous = target.info()["binding"]
            paired = json.loads(value)
            paired["incarnation"] = secrets.token_hex(16)
            private_write(target.file, json.dumps(paired))
            target.pairing = paired["incarnation"]
            return {"text": "Kopplung bestätigt.", "previous": previous}
        if action == "test":
            prepared = self.recall(scope, "test", args["ticket"])
            self.pending.pop(args["ticket"])
            return await self.play_test(*prepared)
        if action == "prepareTest":
            target = self.g.targets[args["id"]]
            if target.row["project"] != project or target.info()["binding"] != args.get("binding"):
                raise ValueError()
            return await self.test(scope, target, args["binding"], args.get("audio") is True)
        raise ValueError()

    async def test(self, scope, target, binding, audio):
        if target.mode == "plex":
            raise Problem("Für Plex Companion bitte einen eigenen Plex-Titel auswählen.")
        async with self.lock:
            if self.g.targets.get(target.row["id"]) is not target or any(
                s.receiver and s.receiver.ip == target.ip for s in self.g.sessions.values()
            ):
                raise Problem("Gerät belegt oder geändert.")
            host = await self.g.stream_host(target)
            args = (
                ["-i", "sine=frequency=440:duration=2", "-af", "volume=0.15", "-f", "mp3"]
                if audio
                else [
                    "-i",
                    "testsrc2=size=640x360:rate=24:duration=6",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
                    "-preset",
                    "veryfast",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "frag_keyframe+empty_moov",
                    "-f",
                    "mp4",
                ]
            )
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                *args,
                "pipe:1",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                clip, _ = await asyncio.wait_for(proc.communicate(), 10)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            if proc.returncode or not 0 < len(clip) <= 4 * 1024 * 1024:
                raise Problem("Testmedium konnte nicht erstellt werden.")
            # Do not let a slow conversion authorize a send after withdrawal or re-pairing.
            self.expire()
            if sum(item[2] == "test" for item in self.pending.values()) >= 4:
                raise Problem("Bitte kurz warten.")
            return {"ticket": self.remember(scope, "test", (target, binding, host, clip, audio), seconds=4)}

    async def play_test(self, target, binding, host, clip, audio):
        if self.lock.locked():
            raise Problem("Gerät ist belegt.")
        async with self.lock:
            if (self.g.targets.get(target.row["id"]) is not target or target.info()["binding"] != binding
                    or any(s.receiver and s.receiver.ip == target.ip for s in self.g.sessions.values())):
                raise Problem("Gerät belegt oder geändert.")
            key = secrets.token_urlsafe(32)
            mime = "audio/mpeg" if audio else "video/mp4"
            self.clips = {
                k: v for k, v in self.clips.items() if v[0] > time.monotonic() and v[1] != target.ip
            }
            if len(self.clips) >= 8:
                raise Problem("Bitte kurz warten.")
            self.clips[key] = (time.monotonic() + 35, target.ip, mime, clip)
            try:
                await target.start(
                    f"http://{host}:8896/watch/{key}", mime, {"title": "JARVIS · Test"}, 0, None
                )
            except BaseException:
                self.clips.pop(key, None)
                raise
            return {
                "text": "Testton angefordert." if audio else "Testbild für sechs Sekunden angefordert."
            }

    def stream(self, req, key):
        from aiohttp import web

        from .stream import HEADERS, select_range

        until, ip, mime, clip = self.clips[key]
        if time.monotonic() >= until or req.remote != ip:
            raise web.HTTPForbidden()
        status, start, end = select_range(req.headers.get("Range"), len(clip))
        headers = {**HEADERS, "Accept-Ranges": "bytes"}
        if status == 206:
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{len(clip)}"
        return web.Response(body=clip[start:end], status=status, content_type=mime, headers=headers)
