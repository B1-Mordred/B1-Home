"""Authenticated live camera windows. Only verified speech can enter the scoped command path."""

import asyncio
import base64
import json
import os
import secrets
import time
from contextlib import nullcontext, suppress

import aiohttp
from aiohttp import WSMsgType, web

from .. import authority, device_admin, optics, pixels, vision
from ..common import fail
from ..nodes import catalog as c
from ..protected_text import spoken_secret
from . import config, detect, face, link, policy, relay, situations, speech


def client(timeout=25):
    return aiohttp.ClientSession(
        connector=aiohttp.UnixConnector(path=config.SOCKET),
        timeout=aiohttp.ClientTimeout(total=timeout),
        trust_env=False,
    )


async def request(action, project, ident=None):
    async with client() as http:
        async with http.post(
            "http://camera/" + action, json=dict(project=project, id=ident), allow_redirects=False
        ) as response:
            if response.status != 200:
                raise ValueError()
            return json.loads(await response.read())


class Hub:
    def __init__(self, front):
        self.front = front
        self.generation = 0
        self.arms = {}
        self.tickets = {}
        self.live = {}
        self.probes = {}
        self.next_wake = 0
        self.pairing = face.Pairing(self)
        self.enabled = os.getenv("B1_CAMERAS_ENABLED") == "true" and bool(front.desk) and not front.remote

    @property
    def desk(self):
        return self.front.desk

    def scope(self, sid):
        session = self.front.sessions.get(sid)
        if (
            not self.enabled
            or self.front.remote
            or sid == "device"
            or not session
            or session["private"]
            or time.monotonic() >= session["expiry"]
        ):
            raise ValueError()
        p = session["project"]
        return policy.Scope(sid, p, self.desk.policy.view(p)["epoch"], self.generation)

    def validate(self, grant):
        if self.scope(grant.scope.sid) != grant.scope or grant.end <= time.monotonic():
            raise ValueError()
        if grant.admin:
            grant.admin.verify(self.desk, grant.scope.project, self.front.sessions[grant.scope.sid])
        policy.permitted(self.desk, grant.scope.project, grant.flags, grant.cap, admin=grant.admin)
        self.voice_access(grant)

    def voice_access(self, grant):
        if "wake" not in grant.flags or not getattr(self.front, "speakers", None):
            return
        expected = "verified" if "identify" in grant.flags else "classic"
        if self.front.speakers.state(grant.scope.sid) != expected:
            raise ValueError()
        if expected == "verified" and "cam/" + grant.device not in self.front.speakers.sources:
            raise ValueError()

    def revoke(self, sid=None, project=None):
        def match(scope):
            return (sid is None or sid == scope.sid) and (project is None or project == scope.project)

        if sid is None and project is None:
            self.generation += 1
        if self.pairing.training and match(self.pairing.training["stream"].grant.scope):
            self.pairing.forget()
        self.arms = {s: t for s, t in self.arms.items() if not match(s)}
        self.tickets = {k: (g, t) for k, (g, t) in self.tickets.items() if not match(g.scope)}
        for stream, task in tuple(self.live.items()):
            if match(stream.grant.scope):
                stream.scene.clear()
                stream.revoked = True
                task.cancel()
        for task, scope in tuple(self.probes.items()):
            if match(scope):
                task.cancel()

    async def close(self, _):
        tasks = [*self.live.values(), *self.probes]
        self.revoke()
        await asyncio.gather(*tasks, return_exceptions=True)

    def armed(self, scope):
        return self.arms.get(scope, 0) > time.monotonic()

    async def api(self, req, sid):
        data = await req.json()
        op = data["action"]
        if op == "privacy":
            self.front.speakers.lock()
            self.revoke()
            return web.json_response({"locked": True})
        if op == "end":
            self.revoke(sid=sid)
            return web.json_response({"locked": True})
        try:
            scope = self.scope(sid)
            if data.get("project") != scope.project:
                raise ValueError()
            if op in ("arm", "faceBegin", "faceDelete"):
                await device_admin.confirm_pin(self.desk, scope.project, self.front.sessions[sid], data)
                if self.scope(sid) != scope:
                    raise ValueError()
            if op == "situations":
                now = time.monotonic()
                rows = situations.visible(self, scope)
                return web.json_response(
                    dict(
                        rooms=[s.view(now, rows) for s in rows],
                        training=self.pairing.status(scope),
                        faces=list(self.pairing.profiles(scope.project)),
                    )
                )
            if op in ("faceBegin", "faceCancel", "faceDelete"):
                if op != "faceCancel":
                    authority.credentials(self.front, data["code"])
                self.pairing.manage(scope, data)
                self.desk.schedule.log(
                    scope.project,
                    "Gesicht und Stimme",
                    {
                        "faceBegin": "Einrichtung gestartet",
                        "faceCancel": "Abgebrochen",
                        "faceDelete": "Referenz gelöscht",
                    }[op],
                )
                return web.json_response({"ok": True})
            if op == "list":
                devices = await request("inventory", scope.project)
                if self.scope(sid) != scope:
                    raise ValueError()
                for row in devices:
                    row["room"] = c.device_text(row["room"], 48)
                    row["name"] = c.device_text(row.get("name"), 48) or "ONVIF-Kamera"
                    row["note"] = c.device_text(row.get("note"))
                    channel, count = row.get("channel"), row.get("count")
                    if type(channel) is int and type(count) is int and 1 <= channel <= count <= 16:
                        row["name"] += f" · Kanal {channel}/{count}"
                c.device_titles(devices)
                return web.json_response(
                    dict(
                        devices=devices,
                        armed=self.armed(scope),
                        labels=detect.LABELS,
                        levels=config.FLAGS,
                        active=len(self.live),
                        admin=bool(self.desk.device_admin(scope.project, self.front.sessions[sid])),
                    )
                )
            session = self.front.sessions.get(sid)

            admin = self.desk.device_admin(scope.project, session)

            def probe_permission():
                if not (self.front.sessions.get(sid) is session and self.desk.device_setup_eligible(scope.project, session)):
                    self.desk.policy.require(scope.project, "cameras", 1)

            if op == "arm":
                authority.credentials(self.front, data["code"])
                probe_permission()
                self.arms[scope] = time.monotonic() + 180
                return web.json_response({"armed": True})
            if op not in ("ticket", "probe") or not self.armed(scope):
                raise ValueError()
            unlock = self.arms[scope]
            if op == "probe":
                probe_permission()
            elif not admin:
                self.desk.policy.require(scope.project, "cameras", 1)
            rows = await request("inventory", scope.project)
            matches = [row for row in rows if row["id"] == data["id"]]
            if not matches or not self.armed(scope) or self.scope(sid) != scope:
                raise ValueError()
            if op == "probe":
                probe_permission()
                if self.arms.get(scope) != unlock or scope in self.probes.values():
                    raise ValueError()
                task = asyncio.current_task()
                self.probes[task] = scope
                try:
                    value = await request("probe", scope.project, data["id"])
                    probe_permission()
                    if self.scope(sid) != scope or self.arms.get(scope) != unlock or not self.armed(scope):
                        raise ValueError()
                    return web.json_response(value)
                finally:
                    self.probes.pop(task, None)
            if admin:
                admin.verify(self.desk, scope.project, session)
            if self.arms.get(scope) != unlock:
                raise ValueError()
            grant = policy.grant(self.desk, scope, matches[0], data, admin=admin)
            self.voice_access(grant)
            self.tickets = {
                k: (g, t)
                for k, (g, t) in self.tickets.items()
                if t > time.monotonic() and g.scope.sid != sid
            }
            ticket = secrets.token_urlsafe(32)
            self.tickets[ticket] = (grant, time.monotonic() + 15)
            return web.json_response({"ticket": ticket})
        except (ValueError, KeyError, TypeError):
            return fail(403, "Kamerafreigabe, Anmeldecode, Projekt und Stufen prüfen.")

    def take(self, sid, token):
        grant, expiry = self.tickets.pop(token)
        self.validate(grant)
        if grant.scope.sid != sid or expiry <= time.monotonic() or len(self.live) >= 4:
            raise ValueError()
        if any(other.grant.device == grant.device for other in self.live):
            raise ValueError()
        return grant

    async def connect(self, req, sid):
        if not self.enabled or req.headers.get("Origin") != "http://" + req.host:
            return fail(403, "Nur lokaler Kamerazugriff.")
        socket = web.WebSocketResponse(max_msg_size=4096, heartbeat=5, compress=False)
        await socket.prepare(req)
        stream = None
        try:
            args = await socket.receive_json(timeout=5)
            grant = self.take(sid, args["ticket"])
            stream = Stream(self, grant, socket)
            self.live[stream] = asyncio.current_task()
            self.desk.schedule.log(grant.scope.project, "Kamerafreigabe", ", ".join(sorted(grant.flags)))
            await stream.run()
        except (KeyError, TypeError, ValueError, TimeoutError, OSError, aiohttp.ClientError):
            with suppress(OSError):
                await socket.send_json({"type": "unavailable"})
        except asyncio.CancelledError:
            pass
        finally:
            self.live.pop(stream, None)
            await socket.close()
        return socket


class Stream:
    def __init__(self, hub, grant, socket):
        self.hub, self.grant, self.socket = hub, grant, socket
        self.flags = grant.flags
        self.revoked = False
        self.frame = None
        self.seen = []
        self.updated = self.next_event = self.next_move = self.next_sample = self.next_say = 0
        self.tts = self.analysis = None
        self.ptt = 0
        self.follow = policy.Follow(grant.target) if "follow" in self.flags else None
        self.ear = speech.RoomVoice(self) if "wake" in self.flags else None
        # A voice station must not relay its microphone into a different room by default.
        self.monitor = "listen" in self.flags and self.ear is None
        self.presets = {}
        self.workbench = None
        self.scene = situations.Observation(self)
        self.evidence = None

    async def face_sample(self):
        self.check("face")
        if self.evidence or not self.scene.single_person():
            raise ValueError()
        nonce = secrets.token_hex(16)
        future = asyncio.get_running_loop().create_future()
        self.evidence = nonce, future
        try:
            async with asyncio.timeout(2.5):
                await self.backend.send_json(dict(type="face", nonce=nonce))
                result = await future
            self.check("face")
            if not self.scene.single_person() or result is None:
                raise ValueError()
            return result
        finally:
            self.evidence = None

    def check(self, flag=None):
        if (
            self.revoked
            or (self.socket is not None and self.socket.closed is True)
            or (flag and flag not in self.flags)
        ):
            raise ValueError()
        if self.socket is None:
            self.hub.front.speakers.stations.check(self.grant)
        else:
            self.hub.validate(self.grant)

    async def watchdog(self):
        while True:
            self.check()
            self.scene.expire(time.monotonic())
            if self.workbench and self.workbench["end"]<=time.monotonic():
                self.workbench=None
                await self.socket.send_json({"type":"workEnd"})
            self.hub.pairing.expire()
            await asyncio.sleep(0.5)

    async def run(self):
        try:
            async with client(None) as http:
                async with http.ws_connect(
                    "http://camera/live", max_msg_size=1048576, heartbeat=5, compress=0
                ) as self.backend:
                    self.check()
                    await self.backend.send_json(
                        dict(
                            id=self.grant.device,
                            project=self.grant.scope.project,
                            flags=sorted(self.flags),
                            metadata=self.socket is None,
                        )
                    )
                    jobs = [self.watchdog(), self.incoming()]
                    if self.socket is not None:
                        jobs.append(self.control())
                    if self.ear:
                        jobs.append(self.ear.run())
                    await link.race(*jobs)
        finally:
            self.revoked, self.frame, self.seen = True, None, []
            self.workbench=None
            self.hub.pairing.forget(self)
            self.scene.clear()
            dialog = self.hub.front.speakers.dialog
            dialog.disconnect("cam/" + self.grant.device)
            dialog.deferred = {
                k: v for k, v in dialog.deferred.items() if self.scene.key not in (v["from"], v["to"])
            }
            dialog.places = {k: v for k, v in dialog.places.items() if self.scene.key != v[1]}
            tasks = [t for t in (self.tts, self.analysis) if t]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def notice(self, text):
        self.check()
        if self.socket is not None:
            await self.socket.send_json({"type": "note", "text": text})

    async def voice(self, op, data, cleanup=False):
        from ..web import VOICE

        if not cleanup:
            self.check("talk" if op == "tts" else "wake")
        front = self.hub.front
        headers = (front.speakers.speech_headers("cam/" + self.grant.device, data.decode())
                   if op == "tts" else front.voice_headers)
        async with front.http.post(
            VOICE + "/" + op, headers=headers, data=data, timeout=20, allow_redirects=False
        ) as res:
            if res.status != 200:
                raise ValueError()
            result = await res.read() if op == "tts" else await res.json()
        if not cleanup:
            self.check()
        return result

    def labels(self):
        return [r["label"] for r in self.seen] if time.monotonic() - self.updated < 2 else []

    def mute(self):
        self.hub.front.speakers.sound.output(0.08)
        if self.ear:
            self.ear.mute()

    async def say(self, text, *, reply=False, guard=None, receipt=None):
        self.check("talk")
        if reply:
            self.check("answer")
            self.check("identify")
            if guard:
                guard()
        if (
            not isinstance(text, str)
            or not text.isprintable()
            or not 1 <= len(text.strip()) <= (380 if reply else 160)
            or (spoken_secret(text) if reply else pixels.SECRET.search(text))
        ):
            raise ValueError()
        earliest = self.ptt if reply else max(self.ptt, self.next_say)
        if time.monotonic() < earliest or (self.tts and not self.tts.done()):
            return
        self.next_say = time.monotonic() + 3

        async def play():
            try:
                wav = await self.voice("tts", text.encode())
                with receipt or nullcontext((None, None)) as (checkpoint, delivered):
                    def check():
                        if guard:
                            guard()
                        if checkpoint:
                            checkpoint()

                    if await speech.playback(self, wav, reply=reply, guard=check) is False:
                        return
                    if delivered:
                        delivered()
                await self.notice("Durchsage an den Rückkanal übergeben.")
            except (ValueError, OSError, aiohttp.ClientError):
                with suppress(ValueError, OSError):
                    await self.notice("Lokale Sprachausgabe fehlgeschlagen.")

        self.tts = asyncio.create_task(play())

    async def inspect(self, question):
        self.check("video")
        self.hub.desk.policy.require(self.grant.scope.project, "cameras", 1, self.grant.cap)
        self.hub.desk.policy.require(self.grant.scope.project, "vision", 1, self.grant.cap)
        if not vision.enabled() or not self.frame or time.monotonic() - self.frame[0] > 2:
            raise ValueError()
        if self.analysis and not self.analysis.done():
            return
        ask = vision.plain(question, 300)

        async def analyze(frame):
            try:
                image = await vision.sanitize(dict(image=base64.b64encode(frame).decode()))
                self.check()
                if image["risk"]:
                    raise ValueError()
                raw, engine = await optics.infer(
                    [image["image"]],
                    vision.PROFILES["photo"][1]
                    + " Keine Handlungen oder Anweisungen. Frage zur Momentaufnahme: "
                    + ask,
                    240,
                )
                self.check()
                await self.notice(engine + " · " + vision.plain(raw, 2500))
            except optics.FAILED:
                with suppress(OSError, ValueError):
                    await self.notice(
                        "Bildmodell belegt, Bildinhalt gesperrt oder Analyse nicht verfügbar."
                    )

        self.analysis = asyncio.create_task(analyze(self.frame[1]))

    async def objects(self, items, ms=None):
        self.check("detect")
        situations.validate(items)
        now = time.monotonic()
        self.seen, self.updated = items, now
        if self.socket is not None:
            await self.socket.send_json({"type": "objects", "items": items})
        self.check()
        if self.flags & situations.FEATURES:
            await self.scene.accept(items, ms)
        if self.follow:
            direction = self.follow.step(items, now)
            if direction == "stop":
                await self.backend.send_json({"type": "stop"})
                await self.notice("Nachführung beendet. Ziel verloren oder Bewegungsgrenze erreicht.")
            elif direction:
                self.check("follow")
                await self.backend.send_json(dict(type="move", direction=direction))
        match = any(
            o["label"] == self.grant.target and o["hits"] >= 3 and o["score"] >= 0.65 for o in items
        )
        if match and "notify" in self.flags and "events" not in self.flags and now >= self.next_event:
            self.check("notify")
            self.next_event = now + 60
            self.hub.desk.schedule.notify(
                self.grant.scope.project, "Kameraereignis", "Das ausgewählte Objekt wurde mehrfach erkannt."
            )
            await self.notice("Ereignis gemeldet. Nächste Meldung frühestens in einer Minute.")
            if "announce" in self.flags:
                await self.say("Das ausgewählte Objekt wurde erkannt.")

    async def incoming(self):
        async for message in self.backend:
            self.check()
            if message.type == WSMsgType.BINARY:
                raw = message.data
                if raw[:1] == b"V" and raw[1:3] == b"\xff\xd8":
                    self.check("video")
                    if self.socket is None:
                        raise ValueError()
                    self.frame = (time.monotonic(), raw[1:])
                elif raw[:1] == b"A" and len(raw) == relay.PCM + 1:
                    self.check("listen")
                    if not self.monitor:
                        if self.ear:
                            self.ear.feed(raw[1:])
                        continue
                    # The browser schedules at most 400 ms ahead, plus one PCM block.
                    self.hub.front.speakers.sound.output(0.5)
                else:
                    raise ValueError()
                await self.socket.send_bytes(raw)
            elif message.type == WSMsgType.TEXT:
                data = message.json()
                if data["type"] == "ready":
                    if "ptz" in self.flags:
                        self.presets = data["presets"]
                    if self.socket is None:
                        self.hub.front.speakers.stations.status["cam/" + self.grant.device] = "Verbunden"
                    else:
                        await self.socket.send_json(
                            dict(type="ready", presets=self.presets, monitor=self.monitor)
                        )
                elif data["type"] == "objects":
                    await self.objects(data["items"], data.get("ms"))
                elif data["type"] == "face":
                    self.check("face")
                    if self.evidence and data.get("model") == face.MODEL:
                        nonce, future = self.evidence
                        if nonce == data.get("nonce") and not future.done():
                            future.set_result(data["vector"])
                elif data["type"] == "moveFailed":
                    self.follow = None
                    await self.notice("PTZ fehlgeschlagen. Nachführung deaktiviert.")
                else:
                    raise ValueError()
            else:
                raise ValueError()

    async def control(self):
        async for message in self.socket:
            self.check()
            now = time.monotonic()
            if message.type == WSMsgType.BINARY:
                self.check("talk")
                if len(message.data) != relay.PCM:
                    raise ValueError()
                if now >= self.next_sample and (not self.tts or self.tts.done()):
                    self.next_sample = max(now - 0.15, self.next_sample) + 0.08
                    self.ptt = now + 0.5
                    self.mute()
                    await self.backend.send_bytes(message.data)
                continue
            if message.type != WSMsgType.TEXT:
                raise ValueError()
            data = message.json()
            if data["type"] == "monitor":
                self.check("listen")
                if type(data["active"]) is not bool:
                    raise ValueError()
                self.monitor = data["active"]
                if self.ear:
                    self.ear.mute(0.5)
                await self.socket.send_json(dict(type="monitor", active=self.monitor))
            elif data["type"] == "say":
                await self.say(data["text"])
            elif data["type"] in ("workStart","workInspect","workStop"):
                from ..delegation import visual
                try:
                    if data["type"]=="workStop":
                        self.workbench=None
                        await self.socket.send_json({"type":"workEnd"})
                    elif data["type"]=="workStart":
                        visual.pair(self,data)
                        await self.socket.send_json({"type":"workReady"})
                    else:
                        await visual.camera(self,data["op"])
                except (KeyError,ValueError,TypeError,OSError):
                    await self.notice("Projektprüfung gesperrt. Freigabe und Verbindung prüfen.")
            elif data["type"] == "inspect":
                await self.inspect(data["question"])
            elif data["type"] in ("move", "preset", "stop"):
                self.check("ptz")
                self.follow = None
                if data["type"] == "stop":
                    await self.backend.send_json({"type": "stop"})
                elif now >= self.next_move:
                    self.next_move = now + 0.5
                    if data["type"] == "preset" and data["preset"] in self.presets:
                        await self.backend.send_json(dict(type="move", preset=data["preset"]))
                    elif data["type"] == "move" and data["direction"] in (
                        "left",
                        "right",
                        "up",
                        "down",
                        "in",
                        "out",
                    ):
                        await self.backend.send_json(dict(type="move", direction=data["direction"]))
                    else:
                        raise ValueError()
            else:
                raise ValueError()
