"""Identity, permissions and revocation for all microphone transports."""

import asyncio
import secrets
import time
from collections import deque
from dataclasses import dataclass, replace
from contextlib import suppress

import aiohttp
from aiohttp import web

from .. import authority, storage
from ..common import fail
from ..cameras import speech
from . import commands, profiles
from .sound import Sound

UNAVAILABLE = (ValueError, TypeError, KeyError, IndexError, OSError, aiohttp.ClientError, *storage.ERRORS)


@dataclass
class Access:
    hub: object
    sid: str
    project: str
    source: str
    serial: str
    stream: object = None
    cap: int = 1
    intent: object = None

    def check(self):
        h = self.hub
        if self.serial != h.serial or not h.valid() or (self.sid != "device" and self.sid != h.owner):
            raise ValueError()
        if self.stream:
            self.stream.check("identify")
            if self.stream.grant.scope.sid != self.sid or self.stream.grant.scope.project != self.project:
                raise ValueError()
        level = self.intent.level if self.intent else 1
        desk = h.front.desk
        desk.policy.require(self.project, "speakers", level, self.cap)
        if self.intent:
            desk.policy.require(self.project, self.intent.tool, level, self.cap)
            if self.intent.name == "timer" and not desk.automation:
                raise ValueError()


class Speakers:
    def __init__(self, front, base):
        self.front = front
        self.vault = profiles.Vault(base)
        self.owner = self.project = self.epoch = None
        self.serial = secrets.token_urlsafe(24)
        self.enrollment = None
        self.sound = Sound()
        self.pending = {}
        self.jobs = set()
        self.timers = set()
        self.wakes = {}
        self.drops = set()
        self.sources = set()
        self.limits = deque(maxlen=32)
        self.busy = False
        self.last_words = {}
        self.available = bool(front.desk and not front.remote)

    async def lifetime(self, _):
        async def reap():
            while True:
                await asyncio.sleep(2)
                self.expire()

        task = asyncio.create_task(reap())
        yield
        self.lock()
        task.cancel()
        await asyncio.gather(task, *self.timers, *self.jobs, *self.drops, return_exceptions=True)
        self.vault.db.close()

    def expire(self):
        now = time.monotonic()
        if self.owner and not self.valid():
            self.lock()
        if self.enrollment and self.enrollment["expires"] <= now:
            self.enrollment = None
        self.pending = {k: v for k, v in self.pending.items() if v[3] > now}
        self.wakes = {k: v for k, v in self.wakes.items() if v[1] > now}
        self.last_words = {k: v for k, v in self.last_words.items() if now - v < 6}
        self.sound.expire()

    def valid(self):
        s = self.front.sessions.get(self.owner)
        return bool(
            self.available
            and self.vault.protected
            and s
            and not self.front.remote
            and s["project"] == self.project
            and not s["private"]
            and s["expiry"] > time.monotonic()
            and self.front.desk.policy.view(self.project)["epoch"] == self.epoch
            and self.front.desk.policy.limit(self.project, "speakers") >= 1
        )

    def lock(self, sid=None, project=None):
        def match(user, p):
            return (sid is None or sid == user) and (project is None or project == p)

        if self.enrollment and match(self.enrollment["sid"], self.enrollment["p"]):
            self.enrollment = None
        if not match(self.owner, self.project):
            return
        self.owner = self.project = self.epoch = None
        self.serial = secrets.token_urlsafe(24)
        self.pending.clear()
        self.sources.clear()
        for key, _, _ in self.wakes.values():
            self.forget(key)
        self.wakes.clear()
        self.sound.epoch += 1
        for task in self.jobs | self.timers:
            if task is not asyncio.current_task():
                task.cancel()

    def forget(self, key):
        async def drop():
            with suppress(*UNAVAILABLE, RuntimeError):
                async with asyncio.timeout(2):
                    await self.worker("room-drop", key)

        job = asyncio.create_task(drop())
        self.drops.add(job)
        job.add_done_callback(self.drops.discard)

    def state(self, sid):
        if not self.vault.protected:
            return "classic"
        return "verified" if self.valid() and sid in {self.owner, "device"} else "locked"

    async def worker(self, op, body):
        from ..web import VOICE

        async with self.front.http.post(
            VOICE + "/" + op, data=body, headers=self.front.voice_headers, timeout=30, allow_redirects=False
        ) as r:
            if r.status != 200:
                raise ValueError()
            return await r.json()

    def local(self, sid):
        s = self.front.sessions[sid]
        if (
            not self.available
            or self.front.remote
            or sid == "device"
            or s["private"]
            or time.monotonic() >= s["expiry"]
        ):
            raise ValueError()
        return s["project"]

    async def control(self, req, sid):
        try:
            self.expire()
            data = await req.json()
            action = data["action"]
            if action == "stop":
                self.vault.protect()
                self.lock()
                self.front.rooms.revoke()
                return web.json_response({"locked": True})
            p = self.local(sid)
            if data.get("project") != p:
                raise ValueError()
            return web.json_response(await self.manage(sid, p, action, data))
        except UNAVAILABLE:
            return fail(403, "Projekt, Anmeldecode, Freigaben und Stimmprofil prüfen.")

    async def manage(self, sid, p, action, data):
        if action == "list":
            generation = self.serial
            rows = [
                dict(id=v.ident, name=v.name, role=v.role, sources=v.sources)
                for v in self.vault.profiles(p)
            ]
            previews = []
            if self.state(sid) == "verified":
                for token, (ctx, _, text, _) in list(self.pending.items()):
                    try:
                        ctx.check()
                        previews.append(dict(token=token, text=text, source=ctx.source))
                    except ValueError:
                        self.pending.pop(token, None)
            sources = {"browser": "Browser und USB", "device": "B1 · ALSA"}
            if self.front.rooms.enabled:
                from ..cameras.hub import request

                with suppress(*UNAVAILABLE):
                    async with asyncio.timeout(3):
                        for d in await request("inventory", p):
                            if "identify" in d["allow"]:
                                sources["cam/" + d["id"]] = d["room"] + " · " + d["id"]
            if self.local(sid) != p or self.serial != generation:
                raise ValueError()
            return dict(
                profiles=rows,
                mode=self.state(sid),
                pending=previews,
                sources=sources,
                cap=self.front.desk.policy.limit(p, "speakers"),
            )
        if action == "cancel":
            if self.enrollment and self.enrollment["sid"] == sid:
                self.enrollment = None
            return {}
        if action in ("approve", "deny"):
            if sid != self.owner or not self.valid():
                raise ValueError()
            ctx, draft, _, deadline = self.pending.pop(data["token"])
            if deadline <= time.monotonic():
                raise ValueError()
            ctx.check()
            if action == "approve":
                self.jobs.add(asyncio.current_task())
                try:
                    # Always checks the existing secret and one-time desk token, never a spoken PIN.
                    await self.front.desk.confirm(p, draft, dict(token=data["token"], code=data["code"]))
                finally:
                    self.jobs.discard(asyncio.current_task())
            return {}
        authority.credentials(self.front, data["code"])
        if action == "legacy":
            self.vault.disable()
            self.lock()
        elif action == "remove":
            self.vault.change(p, data["id"])
            self.lock()
        elif action == "update":
            self.vault.change(p, data["id"], profiles.details(data))
            self.lock()
        elif action == "arm":
            self.front.desk.policy.require(p, "speakers", 1)
            generation = self.serial
            epoch = self.front.desk.policy.view(p)["epoch"]
            sources = {
                key for person in self.vault.profiles(p) for key, value in person.sources.items() if value
            }
            if not sources or (await self.worker("speaker-ready", b""))["model"] != profiles.MODEL:
                raise ValueError()
            if (
                p != self.local(sid)
                or self.serial != generation
                or epoch != self.front.desk.policy.view(p)["epoch"]
            ):
                raise ValueError()
            self.front.desk.policy.require(p, "speakers", 1)
            self.lock()
            self.owner, self.project = sid, p
            self.sources = sources
            self.epoch = epoch
        elif action == "begin":
            if data["consent"] is not True:
                raise ValueError()
            self.front.desk.policy.require(p, "speakers", 1)
            details = profiles.details(data)
            self.lock()
            self.enrollment = dict(
                sid=sid,
                p=p,
                details=details,
                expires=time.monotonic() + 240,
                epoch=self.front.desk.policy.view(p)["epoch"],
                rows=[],
                busy=False,
            )
            return self.prompt(self.enrollment)
        elif action == "save":
            e = self.current(sid, p, data["token"])
            if len(e["rows"]) != 3 or e["busy"]:
                raise ValueError()
            self.vault.enroll(p, e["details"], e["rows"])
            self.lock()
        else:
            raise ValueError()
        self.front.desk.schedule.log(
            p,
            "Stimmprofile",
            {
                "legacy": "Klassisch",
                "remove": "Entfernt",
                "update": "Rechte geändert",
                "arm": "Aktiviert",
                "save": "Gespeichert",
            }[action],
        )
        return {}

    def current(self, sid, p, token):
        e = self.enrollment
        if (
            not e
            or e["sid"] != sid
            or e["p"] != p
            or e["token"] != token
            or e["expires"] <= time.monotonic()
            or e["epoch"] != self.front.desk.policy.view(p)["epoch"]
        ):
            raise ValueError()
        return e

    @staticmethod
    def prompt(e):
        e.update(phrase=profiles.phrase() if len(e["rows"]) < 3 else "", token=secrets.token_urlsafe(24))
        return dict(phrase=e["phrase"], token=e["token"], count=len(e["rows"]))

    async def sample(self, req, sid):
        e = None
        try:
            p = self.local(sid)
            token = req.headers.get("X-B1-Challenge", "")
            current = self.current(sid, p, token)
            if current["busy"] or not current["phrase"] or self.sound.muted():
                raise ValueError()
            e = current
            e["busy"] = True
            raw = await req.read()
            if not 64000 <= len(raw) <= 384000 or len(raw) % 2 or self.sound.overlaps(raw):
                raise ValueError()
            vector, _ = profiles.measurement(await self.worker("speaker", raw), True)
            words = (await self.worker("stt", raw))["text"]
            if self.current(sid, self.local(sid), token) is not e or profiles.normal(
                words
            ) != profiles.normal(e["phrase"]):
                raise ValueError()
            if any(not 0.42 <= float(v @ vector) < 0.99999 for v in e["rows"]):
                raise ValueError()
            e["rows"].append(vector)
            return web.json_response(self.prompt(e))
        except UNAVAILABLE:
            return fail(
                422, "Probe abgelehnt. Alle fünf Wörter deutlich sprechen, Abstand und Geräusche prüfen."
            )
        finally:
            if e:
                e["busy"] = False

    def timer(self, ctx, minutes):
        # A local timer can outlive a camera view, but never an owner's speaker grant.
        ctx = replace(ctx, stream=None)
        if len(self.timers) >= 8:
            raise ValueError()

        async def fire():
            await asyncio.sleep(minutes * 60)
            with suppress(ValueError):
                ctx.check()
                self.front.desk.schedule.notify(ctx.project, "Sprachtimer", "Die Zeit ist abgelaufen.")

        t = asyncio.create_task(fire())
        self.timers.add(t)
        t.add_done_callback(self.timers.discard)

    def channel(self, sid, stream=None):
        source = "cam/" + stream.grant.device if stream else "device" if sid == "device" else "browser"
        if source not in self.sources:
            raise ValueError()
        ctx = Access(self, sid, self.project, source, self.serial, stream)
        ctx.check()
        return ctx

    async def hear(self, sid, raw, serial, stream=None):
        """One clip, one trusted source, one decision. Ignore caller-supplied text, roles and scores."""
        self.expire()
        ctx = self.channel(sid, stream)
        now = time.monotonic()
        if serial != ctx.serial or len(raw) % 2 or not 32000 <= len(raw) <= 960000:
            raise ValueError()
        if self.busy or self.enrollment or self.sound.muted():
            return ""
        while self.limits and now - self.limits[0] > 60:
            self.limits.popleft()
        if len(self.limits) >= 24 or not self.sound.claim(raw):
            return ""
        self.limits.append(now)
        sound_epoch = self.sound.epoch
        task = asyncio.current_task()
        self.jobs.add(task)
        self.busy = True
        try:
            self.front.governor.voice()
            proof = await self.worker("speaker", raw)
            ctx.check()
            person = self.vault.identify(ctx.project, proof)
            if person and not person.cap(ctx.source):
                return ""
            result = await self.worker("stt", raw)
            ctx.check()
            if sound_epoch != self.sound.epoch or self.sound.muted():
                return ""
            text = result["text"].strip()
            if not text:
                return ""
            # Independent of the microphone, timestamp, gain, punctuation or selected profile.
            key = hash(profiles.normal(text))
            if key in self.last_words:
                return ""
            self.last_words[key] = time.monotonic()
            if not person:
                public = profiles.normal(text)
                if public in ("status", "wie spät ist es", "wie viel uhr ist es", "uhrzeit"):
                    return speech.reply(public, [])
                return ""
            if not self.vault.fresh(person.ident, raw):
                return ""
            ctx.cap = min(person.cap(ctx.source), stream.grant.cap if stream else 4)
            effective = self.front.desk.policy.limit(ctx.project, "speakers", ctx.cap)
            if effective < 1:
                return ""
            response = await commands.dispatch(self, ctx, text)
            ctx.check()
            if ctx.intent.name not in ("dialog", "info"):
                self.front.desk.schedule.log(
                    ctx.project,
                    "Sprachbefehl",
                    {
                        "timer": "Timer gestartet",
                        "ptz": "PTZ übergeben",
                        "light": "Licht zur Prüfung",
                        "card": "Aufgabe zur Prüfung",
                    }[ctx.intent.name],
                )
            return response
        finally:
            self.busy = False
            self.jobs.discard(task)

    async def command(self, req, sid):
        try:
            answer = await self.hear(sid, await req.read(), req.headers.get("X-B1-Voice", ""))
            return web.json_response({"answer": answer})
        except UNAVAILABLE:
            return fail(403, "Sprachbefehl nicht freigegeben oder Stimme nicht sicher erkannt.")

    async def wake(self, req, sid, op):
        """One wake state per source. Only trusted HTTP credentials can select the ALSA channel."""
        self.channel(sid)
        slot = req.headers.get("X-B1-Slot", "0")
        if slot not in (("0",) if sid == "device" else ("0", "1", "2", "3")):
            raise ValueError()
        pair = (sid, slot)
        now = time.monotonic()
        current = self.wakes.get(pair)
        if op == "acquire":
            key = secrets.token_hex(16).encode()
            if current:
                await self.worker("room-drop", current[0])
            serial = self.serial
            await self.worker("room-reset", key)
            if serial != self.serial:
                self.forget(key)
                raise ValueError()
            self.wakes[pair] = (key, now + 90, self.sound.epoch)
            return web.json_response({"ok": True, "verified": True, "serial": serial})
        if op == "release":
            if current:
                self.wakes.pop(pair, None)
                await self.worker("room-drop", current[0])
            return web.json_response({"ok": True})
        if not current:
            raise ValueError()
        raw = await req.read()
        if not 2560 <= len(raw) <= 25600 or len(raw) % 2560:
            raise ValueError()
        key, _, epoch = current
        generation = self.serial
        if self.sound.muted():
            return web.json_response({"awake": False})
        if epoch != self.sound.epoch:
            await self.worker("room-reset", key)
        if generation != self.serial or self.wakes.get(pair) != current:
            raise ValueError()
        mark = self.sound.epoch
        self.wakes[pair] = (key, now + 90, mark)
        result = await self.worker("room-wake", key + raw)
        return web.json_response(
            {
                "awake": bool(
                    result["awake"]
                    and mark == self.sound.epoch
                    and self.state(sid) == "verified"
                    and self.wakes.get(pair, (None,))[0] == key
                )
            }
        )
