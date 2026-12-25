"""JARVIS 4.2. Numeric test vectors, isolated local services and synthetic identities only."""

import asyncio
import io
from datetime import datetime, timedelta
import time
import unittest
from unittest.mock import AsyncMock, patch
import wave

import numpy as np
import test_cameras as camera
import test_integration as integration
import test_speakers as base
from app import authority, personal, voice, web
from app.common import auth
from app.speakers import acoustics, commands, dialog, profiles, sound, stations


def pattern(seed, scale=2500, n=1280):
    return np.random.default_rng(seed).normal(0, scale, n).clip(-32768, 32767).astype("<i2")


def silent_wav():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", ""))
        w.writeframes(bytes(44100 * 4))
    return buf.getvalue()


class AcousticTests(unittest.IsolatedAsyncioTestCase):
    async def test_echo_filter_suppresses_delay_and_reflection(self):
        ref = pattern(0, n=12800).astype(np.float32)
        echo = 0.6 * ref[2500:3780] + 0.3 * ref[2410:3690]
        self.assertLess(np.std(acoustics.subtract(echo, ref)), 0.03 * np.std(echo))
        near = pattern(2).astype(np.float32)
        self.assertGreater(np.std(acoustics.subtract(near + echo, ref)), 0.90 * np.std(near))

    async def test_only_active_source_can_cut_output_echo_is_not_a_command(self):
        ref = pattern(3, n=40000)
        s = sound.Sound()
        track = s.begin("cam/diele", ref.tobytes())
        track.start = time.monotonic() - 0.45
        noise = pattern(8, n=3840).tobytes()
        self.assertFalse(s.interrupt("browser/0", noise))
        self.assertFalse(s.interrupt("cam/diele", ref[2800:6640].tobytes()))
        self.assertFalse(s.interrupt("cam/diele", noise[:5120]))
        self.assertEqual(s.interrupt("cam/diele", noise[5120:]), track.track)
        self.assertTrue(track.cancelled)
        self.assertTrue(s.muted())
        self.assertFalse(s.claim(base.block()))
        self.assertFalse(s.interrupt("cam/diele", noise))

    async def test_prior_output_guard_survives_cut_and_stop(self):
        s = sound.Sound()
        s.output(5)
        guard = s.until
        t = s.begin("device", pattern(3, n=60000).tobytes())
        t.start -= 0.5
        self.assertEqual(s.interrupt("device", pattern(42, n=3840).tobytes()), t.track)
        self.assertGreaterEqual(s.until, guard)
        t = s.begin("device", base.block())
        s.stop()
        self.assertTrue(t.cancelled)

    async def test_arbitration_ignores_duplicate_source_and_revocation(self):
        sel = acoustics.Selection(delay=0.1)
        pending = asyncio.create_task(sel.enter("device", base.block()))
        await asyncio.sleep(0)
        self.assertFalse(await sel.enter("device", base.block(2)))
        sel.reset()
        self.assertFalse(await pending)

    def test_scoped_consent_and_no_silent_fallback_to_model(self):
        for role, rights in [
            ("guest", {"browser": ["files"]}),
            ("admin", {"cam/notthere": ["context"]}),
            ("family", {"browser": ["shell"]}),
            ("admin", {"device": "calendar"}),
        ]:
            with self.assertRaises(ValueError):
                profiles.details(dict(base.fields(role), rights=rights))
        for phrase in ["Lösche alle Aufgaben", "Termine von Paul", "Kalender exportieren"]:
            with self.assertRaises(ValueError):
                commands.parse(phrase)
        self.assertEqual(dialog.safe("privat@test.invalid", 40), "Inhalt gesperrt")
        self.assertEqual(dialog.safe("Hey Jarvis Licht an", 40), "Inhalt gesperrt")


class Experience(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.005
        self.h.stations.device = "pair"
        self.h.stations.binding = "a" * 64
        self.bypass_signal()
        self.number = 0

    def add_person(self, i=0, **rights):
        data = dict(base.fields(), name=f"Person{i}", rights=rights)
        return self.h.vault.enroll(self.p, profiles.details(data), base.references(i))

    async def talk(self, text, *, follow="", device=False, slot="0"):
        self.text = text
        self.number += 1
        return await self.h.hear(
            "device" if device else self.sid,
            base.block(self.number),
            self.h.serial,
            follow=follow,
            slot=slot,
        )

    async def test_only_the_best_input_can_create_a_timer_and_answer(self):
        self.register()
        await self.arm()
        self.h.selection.delay = 0.05
        self.text = "Timer fünf Minuten"
        good = pattern(1, n=48000)
        good[:12000] = 0
        bad = pattern(2, scale=35000, n=48000)
        noise = pattern(4, n=48000)
        result = await asyncio.gather(
            *(
                self.h.hear(sid, raw.tobytes(), self.h.serial, slot=slot)
                for sid, raw, slot in ((self.sid, bad, "0"), ("device", good, "0"), (self.sid, noise, "1"))
            )
        )
        self.assertEqual(result[0], "")
        self.assertIn("5 Minuten", result[1])
        self.assertEqual(result[2], "")
        self.assertEqual(len(self.h.timers), 1)
        self.assertEqual(self.started.count("speaker"), 1)
        self.assertEqual(self.started.count("stt"), 1)

    async def test_local_reads_scoped_by_source_no_private_data_in_model(self):
        self.add_person(browser=["context", "calendar", "tasks", "files"], device=["context"])
        await self.arm()
        d = self.front.desk
        tomorrow = (datetime.now(personal.ZONE) + timedelta(days=1)).replace(hour=10, minute=0, second=0)
        due = int(tomorrow.timestamp())
        with d.db:
            personal.save(
                d.db, self.p, personal.card(dict(kind="event", title="Bauplanung", due=due, end=due + 1800))
            )
            personal.save(d.db, self.p, personal.card(dict(kind="task", title="Zeichnung abgeben")))
            personal.save(d.db, "Andere", personal.card(dict(kind="task", title="Fremde Aufgabe")))
            d.shelf.enable(self.p)
            d.shelf.add(self.p, "Orion.txt", "1", "a" * 64, [("Seite 1", "Orion hat drei Schrauben.")])
            d.shelf.add(self.p, "Notiz/Privat", "1", "b" * 64, [("Test", "Pulsar ist privat.")])
        await self.talk("Welche Termine habe ich heute?")
        follow = self.h.dialog.token("browser/0")
        self.assertTrue(follow)
        answer = await self.talk("Und morgen?", follow=follow)
        self.assertIn("10 Uhr 00 Bauplanung", answer)
        self.assertIn("Bauplanung", await self.talk("Wann ist mein nächster Termin?"))
        self.assertEqual(await self.talk("Was sind meine Aufgaben?"), "Offene Aufgaben. Zeichnung abgeben.")
        self.assertIn("drei Schrauben", await self.talk("Suche im Projekt nach Orion"))
        self.assertNotIn("privat", await self.talk("Projektwissen Pulsar"))
        with self.assertRaises(ValueError):
            await self.talk("Meine Aufgaben", device=True)
        self.assertFalse(self.up.requests)
        self.assertFalse(self.h.dialog.history)
        await self.talk("Erkläre mir das")
        self.assertEqual(len(self.up.requests[-1][1]["messages"]), 2)

    async def test_legacy_and_limited_profiles_do_not_inherit_grants(self):
        self.register()
        await self.arm()
        with self.assertRaises(ValueError):
            await self.talk("Meine Aufgaben")
        await self.talk("Wie weit ist es zum Mond?")
        self.assertFalse(self.h.dialog.windows or self.h.dialog.history)
        record = next(iter(self.h.vault.profiles(self.p)))
        values = dict(base.fields(), rights={"browser": ["context", "calendar"]})
        self.assertEqual((await self.control("update", id=record.ident, **values)).status, 200)
        self.front.desk.set_policy(
            self.p, 4, {**dict.fromkeys(authority.TOOLS, 4), "calendar": 2, "memory": 1}
        )
        await self.arm()
        with self.assertRaises(ValueError):
            await self.talk("Meine Termine")
        await self.talk("Was bedeutet das?")
        self.assertFalse(self.h.dialog.windows or self.h.dialog.history)
        self.assertEqual(len(self.up.requests), 2)

    async def test_conversation_is_personal_bounded_and_can_be_forgotten(self):
        first = self.add_person(browser=["context"], device=["context"])
        self.add_person(2, browser=["context"])
        await self.arm()
        for i in range(5):
            await self.talk(f"Wie geht Schritt {i}?")
        messages = self.up.requests[-1][1]["messages"]
        self.assertEqual(len(messages), 8)
        self.assertEqual(messages[1]["content"], "Wie geht Schritt 1?")
        token = self.h.dialog.token("browser/0")
        self.assertEqual(await self.talk("So?", device=True, follow=token), "")
        await self.talk("Erkläre Schritt vier noch einmal", device=True)
        self.assertEqual(len(self.up.requests[-1][1]["messages"]), 2)  # ALSA has its own history.
        self.proof = base.measure(2)
        with self.assertRaises(ValueError):
            await self.talk("Wie ging das?", device=True, follow=self.h.dialog.token("device"))
        await self.talk("Was ist der aktuelle Stand?")
        self.assertEqual(len(self.up.requests[-1][1]["messages"]), 2)
        self.proof = base.measure()
        self.assertIn("beendet", await self.talk("Gespräch beenden"))
        self.assertFalse(any(k[:2] == (self.p, first) for k in self.h.dialog.history))
        self.assertFalse(self.h.dialog.windows)
        self.assertEqual(len(self.h.dialog.history), 1)
        for key, row in self.h.dialog.history.items():
            self.h.dialog.history[key] = (0, row[1])
        self.h.expire()
        self.assertFalse(self.h.dialog.history)

    async def test_follow_up_is_fresh_verified_one_use_read_only_and_expires(self):
        self.add_person(browser=["context"])
        await self.arm()
        await self.talk("Erkläre ein Teleskop")
        headers = {**self.origin, "X-B1-Voice": self.h.serial}

        async def send(op, **extra):
            return await self.client.post("/api/audio/" + op, headers=headers, **extra)

        self.assertEqual((await send("acquire")).status, 200)
        data = await (await send("wake", data=pattern(77).tobytes())).json()
        self.assertNotIn("room-wake", self.started)
        self.assertTrue(data["awake"])
        self.text = "Timer zwei Minuten"
        post = {**headers, "X-B1-Follow": data["follow"]}
        r = await self.client.post("/api/voice-command", headers=post, data=base.block(20))
        self.assertEqual(r.status, 403)
        self.assertFalse(self.h.timers)
        self.assertEqual(self.started.count("speaker"), 2)
        self.assertEqual(await self.talk("Nochmal?", follow=data["follow"]), "")
        await self.talk("Wie funktioniert ein Okular?")
        window = self.h.dialog.windows["browser/0"]
        self.h.dialog.playback("browser/0", 8)
        self.assertGreater(window.until, time.monotonic() + 18)
        window.until = 0
        self.h.expire()
        self.assertEqual(await self.talk("Weiter", follow=window.token), "")
        self.assertEqual((await send("wake", data=pattern(9).tobytes())).status, 200)
        self.assertIn("room-wake", self.started)

    async def test_interrupt_only_drops_active_track_no_recognition(self):
        self.register()
        await self.arm()
        headers = {**self.origin, "X-B1-Voice": self.h.serial}
        await self.client.post("/api/audio/acquire", headers=headers)
        track = self.h.playback("browser/0", pattern(44, n=24000).tobytes())
        track.start -= 0.5
        r = await self.client.post("/api/audio/wake", headers=headers, data=pattern(2, n=3840).tobytes())
        self.assertEqual(await r.json(), {"cut": track.track, "awake": False})
        self.assertFalse({"speaker", "stt", "room-wake"}.intersection(self.started))
        self.assertTrue(self.h.sound.muted())

    async def test_tts_is_bound_to_verified_input_and_stale_serial_cannot_play(self):
        class Fake:
            def execute(self, op, data):
                return silent_wav()

        with patch.object(voice, "key", integration.secret):
            server = voice.Worker(Fake())
        self.addCleanup(server.pool.shutdown)
        self.addCleanup(server.verifier.shutdown)
        target = await self.listen(server.app())
        self.startpatch(patch.object(web, "VOICE", str(target.make_url("/")).rstrip("/")))
        self.register()
        await self.arm()
        headers = {**self.origin, "X-B1-Voice": self.h.serial, "X-B1-Slot": "2"}

        async def submit():
            return await self.client.post("/api/audio/tts", headers=headers, json={"text": "Test"})

        result = await submit()
        self.assertEqual(result.status, 200)
        self.assertEqual(await result.read(), silent_wav())
        track = self.h.sound.playing
        self.assertEqual(track.channel, "browser/2")
        self.assertEqual(result.headers["X-B1-Playback"], track.track)
        await self.control("stop")
        self.assertTrue(track.cancelled)
        await self.arm()
        self.assertEqual((await submit()).status, 403)
        self.assertIsNone(self.h.sound.playing)

    async def launch(self, **kwargs):
        return await self.control("stations", **{"sources": {"device": 3}, "consent": True, **kwargs})

    async def test_background_requires_positive_consent_eligible_source_and_levels(self):
        self.register()
        self.cap(3)
        for data in [
            dict(consent=False),
            dict(code="wrong"),
            dict(resume=True),
            dict(sources={"browser": 3}),
            dict(sources={"device": 2}),
            dict(sources={"device": 4}),
            dict(sources={}),
        ]:
            self.assertEqual((await self.launch(**data)).status, 403)
        self.cap(2)
        self.assertEqual((await self.launch()).status, 403)
        self.cap(3)
        self.assertEqual((await self.launch()).status, 200)
        self.assertEqual(self.h.state("device"), "verified")
        self.h.lock(shutdown=True)
        self.h.stations.load()
        self.assertFalse(self.h.valid())

    async def test_detach_keeps_station_only_device_bound_and_join_requires_code(self):
        self.add_person(browser=["context"], device=["context"])
        self.assertEqual((await self.launch()).status, 200)
        await self.talk("Wie ist das Wetter?")
        self.h.detach(self.sid)
        self.assertEqual(self.h.owner, stations.STATION)
        self.assertFalse(self.h.dialog.history)
        self.assertEqual(self.h.state(self.sid), "locked")
        headers = {**auth(integration.secret("device")), "X-B1-Station": "1"}

        async def request(op, **kw):
            return await self.client.post("/api/audio/" + op, headers={**headers, **kw})

        self.assertEqual((await request("acquire")).status, 403)
        self.assertEqual((await request("acquire", **{"X-B1-Audio": "other"})).status, 403)
        headers["X-B1-Audio"] = "pair"
        reply = await (await request("acquire")).json()
        headers["X-B1-Voice"] = reply["serial"]
        self.assertEqual(self.h.stations.status["device"], "Verbunden")
        self.h.stations.last_device -= 9
        self.h.expire()
        self.assertEqual(self.h.stations.status["device"], "ALSA wartet")
        self.assertEqual((await request("lease")).status, 200)
        self.assertEqual(self.h.stations.status["device"], "Verbunden")
        self.assertEqual((await self.control("join", code="wrong")).status, 403)
        self.assertEqual((await self.control("join")).status, 200)
        self.assertEqual(self.h.owner, self.sid)
        self.assertEqual((await self.control("stop")).status, 200)
        self.assertEqual((await request("lease")).status, 403)
        self.assertEqual((await request("acquire")).status, 403)
        self.assertFalse(self.h.valid())

    async def test_restart_explicit_bound_revocable_and_policy_checked(self):
        self.register()
        self.assertEqual((await self.launch(resume=True)).status, 200)
        serial = self.h.serial
        self.h.lock(shutdown=True)
        self.h.stations.load()
        self.assertTrue(self.h.valid())
        self.assertNotEqual(self.h.serial, serial)
        self.assertEqual(self.h.owner, stations.STATION)
        self.h.lock(shutdown=True)
        self.h.stations.device = "new-pair"
        self.h.stations.load()
        self.assertFalse(self.h.valid())
        self.assertEqual((await self.launch(resume=True)).status, 200)
        self.h.lock(shutdown=True)
        self.cap(3)
        self.h.stations.load()
        self.assertFalse(self.h.valid())
        self.assertFalse(self.h.vault.db.execute("SELECT * FROM station").fetchall())


class Rooms(camera.RoomRig, unittest.IsolatedAsyncioTestCase):
    async def test_headless_station_audio_only_renews_and_privacy_revokes(self):
        h = self.front.speakers
        p = "Allgemein"
        self.front.desk.set_policy(p, 4, dict.fromkeys(authority.TOOLS, 4))
        h.vault.enroll(p, profiles.details(base.fields()), base.references())
        h.worker = AsyncMock(return_value={"model": profiles.MODEL})

        async def start(source):
            return await self.post(
                "speakers",
                action="stations",
                project=p,
                code=integration.secret("login"),
                consent=True,
                sources={source: 3},
            )

        self.assertEqual((await start("cam/absent")).status, 403)
        self.assertEqual((await start("cam/diele")).status, 200)

        async def ready(previous=None):
            async with asyncio.timeout(6):
                while True:
                    if h.stations.status.get("cam/diele") == "Verbunden" and self.rooms.live:
                        stream = next(iter(self.rooms.live))
                        if stream is not previous:
                            return stream
                    await asyncio.sleep(0.02)

        stream = await ready()
        self.assertIsNone(stream.socket)
        self.assertFalse(stream.monitor)
        self.assertEqual(stream.flags, frozenset(stations.FLAGS))
        for flag in ("video", "ptz", "follow", "record"):
            with self.assertRaises(ValueError):
                stream.check(flag)

        # A spoken reply must reach only this station, with no audio forwarding to a browser.
        async def worker(op, body):
            if op == "speaker":
                return base.measure()
            if op == "stt":
                return {"text": "Status"}
            return {"model": profiles.MODEL}

        h.worker.side_effect = worker
        stream.voice = AsyncMock(
            side_effect=lambda op, *args, **kw: (
                silent_wav() if op == "tts" else {"awake": op == "room-wake"}
            )
        )
        stream.backend.send_bytes = AsyncMock()
        stream.ear.feed(bytes(2560))
        await asyncio.sleep(0.01)
        for frame in [pattern(i).tobytes() for i in range(18)] + [bytes(2560)] * 12:
            stream.ear.feed(frame)
            await asyncio.sleep(0)
        async with asyncio.timeout(4):
            while not stream.backend.send_bytes.await_count:
                await asyncio.sleep(0.01)
        track = h.sound.playing
        self.assertEqual(track.channel, "cam/diele")
        for i in range(3):
            stream.ear.feed(pattern(70 + i).tobytes())
        await asyncio.wait_for(stream.tts, 1)
        self.assertTrue(track.cancelled)
        self.assertLess(stream.backend.send_bytes.await_count, 50)
        self.assertFalse(self.up.requests)
        await self.call("end")
        stream.check("identify")
        stream.revoked = True
        new = await ready(stream)
        self.assertIsNot(new, stream)
        self.assertEqual((await self.call("privacy")).status, 200)
        self.assertFalse(h.valid())
        await asyncio.gather(*h.stations.tasks, return_exceptions=True)
        self.assertFalse(self.rooms.live)
        with self.assertRaises(ValueError):
            new.check()


if __name__ == "__main__":
    unittest.main()
