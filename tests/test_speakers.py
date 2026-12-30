"""No human voice data. Test vectors, counters and silence cover protocol and authority boundaries."""

import asyncio
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np
import test_integration as integration
from app import authority, listener, storage, voice
from app.common import auth
from app.speakers import commands, model, profiles, sound


def vector(i=0, variant=0):
    v = np.zeros(model.DIM, dtype=np.float32)
    v[i] = 1
    v[100 + variant] = 0.28
    return model.unit(v)


def measure(i=0, variant=4):
    return dict(model=model.MODEL, frames=140, vector=vector(i, variant).tolist(), segments=[])


def references(i=0):
    return [vector(i, x) for x in range(3)]


def fields(role="admin"):
    n = profiles.ROLES[role]
    return dict(name="Test", role=role, level=n, rights=[k for k, v in profiles.ACTIONS.items() if v <= n])


def block(i=1):
    return bytes([i]) * 96000


class Identity(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)
        self.v = profiles.Vault(self.base)
        self.addCleanup(self.v.db.close)

    def enroll(self, i=0):
        return self.v.enroll("P", profiles.details(dict(fields(), name="Name" + str(i))), references(i))

    def test_project_isolation_cross_channel_and_unmatched(self):
        i = self.enroll()
        who = self.v.identify("P", measure())
        self.assertEqual(who.ident, i)
        self.assertEqual(who.level, 4)
        self.assertEqual(set(who.rights), set(profiles.ACTIONS))
        self.assertIsNone(self.v.identify("Q", measure()))
        self.assertIsNone(self.v.identify("P", measure(2)))
        self.assertIsNone(self.v.identify("P", dict(measure(), segments=[vector(1).tolist()])))
        self.enroll(1)
        self.assertIsNone(self.v.identify("P", dict(measure(), vector=(vector() + vector(1)).tolist())))
        self.v.erase("P")
        self.assertIsNone(self.v.identify("P", measure()))
        self.assertTrue(self.v.protected)
        self.v.disable()
        self.assertFalse(self.v.protected)

    def test_invalid_profiles_silence_and_spoof(self):
        for config in [
            dict(fields(), role="root"),
            dict(fields("guest"), level=3),
            dict(fields(), faceDevices=["cam/../"]),
            dict(fields(), level=True),
            dict(fields(), name="<img>"),
        ]:
            with self.assertRaises((ValueError, TypeError)):
                profiles.details(config)
        for data in [
            dict(measure(), model="other"),
            dict(measure(), frames=12),
            dict(measure(), vector=[np.nan] * 256),
            dict(measure(), vector=[1, 2]),
        ]:
            with self.assertRaises(ValueError):
                profiles.measurement(data)
        with self.assertRaises(ValueError):
            model.speech(bytes(96000))
        extractor = model.Extractor.__new__(model.Extractor)
        extractor.pad = SimpleNamespace(run=lambda *args: [np.array([[2.0, -1.0]])])
        with (
            patch.object(model, "speech", return_value=(np.zeros(52000), 125)),
            self.assertRaises(ValueError),
        ):
            extractor.verify(bytes(104000))
        extractor.pad = SimpleNamespace(run=lambda *args: [np.array([[np.inf, -1.0]])])
        with self.assertRaises(ValueError):
            extractor.classify(np.zeros(1300))

    def test_reject_duplicate_and_inconsistent_registration(self):
        self.enroll()
        with self.assertRaises(ValueError):
            self.v.enroll("P", profiles.details(dict(fields("guest"), name="Other")), references())
        with self.assertRaises(ValueError):
            self.v.enroll("P", profiles.details(dict(fields("guest"), name="Other")), [vector(), vector(1), vector(2)])
        with self.assertRaises(ValueError):
            self.v.disable()

    def test_encrypted_replay_revocation_and_restart(self):
        if not storage.cipher:
            self.skipTest("SQLCipher required")
        import secrets

        root = self.base / "sealed"
        root.mkdir()
        master = self.base / "key"
        master.write_text(secrets.token_hex(32))
        v = profiles.Vault(root, master)
        i = v.enroll("P", profiles.details(dict(fields(), name="Testperson")), references())
        self.assertTrue(v.fresh(i, block()))
        v.db.close()
        db = root / "speakers.sqlite"
        self.assertFalse(storage.plain(db))
        self.assertNotIn(b"Testperson", db.read_bytes())
        v = profiles.Vault(root, master)
        try:
            self.assertTrue(v.protected)
            self.assertFalse(v.fresh(i, block()))
            self.assertTrue(v.fresh(i, block(2)))
            v.change("P", i)
            self.assertEqual(v.db.execute("SELECT COUNT(*) FROM replay").fetchone()[0], 0)
        finally:
            v.db.close()

    def test_echo_tail_and_acoustic_repetition(self):
        # Numeric test pattern, never sent to any playback device.
        raw = (np.arange(48000, dtype=np.int32) ** 2 % 2000 - 1000).astype("<i2")
        gate = sound.Sound()
        with patch("time.monotonic", return_value=100):
            self.assertTrue(gate.claim(raw.tobytes()))
            gate.output(1)
        with patch("time.monotonic", return_value=101.5):
            self.assertTrue(gate.muted())
        with patch("time.monotonic", return_value=104):
            self.assertFalse(gate.muted())
            self.assertTrue(gate.overlaps(raw.tobytes()))
            self.assertFalse(gate.overlaps(bytes(32000)))
        with patch("time.monotonic", return_value=110):
            self.assertFalse(gate.claim(bytes(640) + (raw * 2).tobytes()))
        with patch("time.monotonic", return_value=230):
            self.assertTrue(gate.claim(raw.tobytes()))

    def test_grammar_only(self):
        self.assertEqual(commands.parse("Wie lange kocht Reis?").name, "dialog")
        self.assertEqual(commands.parse("Stelle einen Timer auf fünf Minuten.").arg, "5")
        self.assertEqual(commands.parse("Schalte das Licht im Arbeitszimmer aus.").value, "off")
        self.assertEqual(commands.parse("Kamera nach rechts").arg, "right")
        for text in (
            "Öffne die Tür",
            "Schalte das Licht aus und sende Geld",
            "Timer 121 Minuten",
            "/web geheim",
            "Starte den Rechner neu",
            "Bestätige die Aktion",
        ):
            with self.assertRaises(ValueError):
                commands.parse(text)

    def test_worker_lanes_and_readiness(self):
        s = voice.Speech.__new__(voice.Speech)
        s.rooms = {}
        s.np = np
        s.threshold = 0.55
        s.new_wake = lambda: SimpleNamespace(reset=lambda: None, predict=lambda x: {"key": 0.9})
        keys = [("%032x" % i).encode() for i in range(9)]
        for k in keys:
            s.execute("room-reset", k)
        self.assertFalse(s.execute("room-wake", keys[0] + bytes(2560))["awake"])
        self.assertTrue(s.execute("room-wake", keys[1] + bytes(5120))["awake"])
        self.assertTrue(s.execute("room-wake", keys[0] + bytes(2560))["awake"])
        s.extractor = SimpleNamespace(verify=lambda _: measure())
        self.assertEqual(s.execute("speaker-ready", b""), {"model": model.MODEL})
        self.assertEqual(s.execute("speaker", block()), measure())


class Rig:
    startpatch = integration.Integration.startpatch
    listen = integration.Integration.listen
    post = integration.Integration.post
    login = integration.Integration.login

    async def asyncSetUp(self):
        await integration.Integration.asyncSetUp(self)
        await self.login()
        self.p = "Allgemein"
        self.h = self.front.speakers
        self.code = integration.secret("login")
        self.sid = next(sid for sid in self.front.sessions if sid != "device")
        self.text = "Wie lange kocht Reis?"
        self.proof = measure()
        self.started = []
        self.h.worker = AsyncMock(side_effect=self.worker)
        self.cap(4)

    def qualified_selection(self):
        # The production router now requires fresh, local selection results before a read.
        from app.model_manager import TRIALS
        manager=self.model.manager
        manager.rows["analysis"]=[[True,False,300] for _ in TRIALS]
        manager.created["analysis"]=int(time.time())
        self.startpatch(patch.object(manager,"sample",return_value={
            "free":16000,"cpu":5,"gpu":{"mode":"ready","total":6144,"used":4500}}))

    def cap(self, n):
        self.front.desk.set_policy(self.p, n, {k: n for k in authority.TOOLS})

    async def worker(self, op, body):
        self.started.append(op)
        if op == "speaker-ready":
            return {"model": model.MODEL}
        if op == "speaker":
            if self.h.enrollment:
                return measure(0, len(self.h.enrollment["rows"]))
            return self.proof
        if op == "stt":
            return {"text": self.h.enrollment["phrase"] if self.h.enrollment else self.text}
        if op == "room-wake":
            return {"awake": True}
        return {"ok": True}

    async def control(self, action, **kw):
        return await self.post(
            "speakers", **dict({"project": self.p, "action": action, "code": self.code}, **kw)
        )

    async def arm(self, *channels):
        selected = list(channels or ("browser", "device", "cam/diele"))
        choice = dict(channels=selected)
        if any(source.startswith("term/") for source in selected):
            view = await (await self.control("list")).json()
            choice["terminalRevision"] = view["terminalRevision"]
        self.assertEqual((await self.control("arm", **choice)).status, 200)

    def register(self, role="admin", **settings):
        d = dict(fields(role), **settings)
        return self.h.vault.enroll(self.p, profiles.details(d), references())

    async def speak(self, i=1, device=False, serial=None):
        headers = auth(integration.secret("device")) if device else self.origin.copy()
        headers["X-B1-Voice"] = self.h.serial if serial is None else serial
        return await self.client.post("/api/voice-command", headers=headers, data=block(i))

    def bypass_signal(self):
        self.startpatch(patch.object(self.h.sound, "claim", return_value=True))


class Flow(Rig, unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_speaker_is_distinct_only_after_authorization(self):
        self.register()
        with patch.object(self.h, "worker", AsyncMock(side_effect=[TimeoutError(), {"model":"other"}])) as worker:
            denied = await self.control("arm", channels=["browser"], code="incorrect")
            self.assertEqual(denied.status, 403)
            worker.assert_not_awaited()
            for op in ("arm", "remember"):
                r = await self.control(op, channels=["browser"], consent=True)
                self.assertEqual(r.status, 503)
                self.assertIn("Sprecherdienst", (await r.json())["error"]["message"])
                self.assertFalse(self.h.valid())
        await self.arm("browser")

    async def test_wipe_discloses_profile_and_limits_and_rechecks_personal_confirmation(self):
        async def preview():
            return await (await self.post("knowledge",action="wipe")).json()

        async def confirm(proposal,code=""):
            return (await self.post("knowledge",action="confirm",token=proposal["token"],code=code)).status

        empty=await preview()
        self.assertFalse(empty["sensitive"])
        ident=self.register(name="Stimmprobe")
        self.assertEqual(await confirm(empty,self.code),409)
        first=await preview()
        self.assertTrue(first["sensitive"])
        for note in ("Stimmprofile im Projekt · 1","Stimmprüfung","Projektstufe 4","auf Stufe 2","Werkzeuggrenzen"):
            self.assertIn(note,first["label"])
        self.assertNotIn("Stimmprobe",first["label"])
        self.h.vault.change(self.p,ident,profiles.details(dict(fields(),name="Neue Probe")))
        self.assertEqual(await confirm(first,self.code),409)
        self.assertEqual(await confirm(await preview()),403)
        self.assertEqual(self.front.desk.policy.view(self.p)["level"],4)
        self.assertEqual(len(list(self.h.vault.profiles(self.p))),1)
        fresh=await preview()
        self.h.vault.enroll("Nebenprojekt",profiles.details(fields()),references())
        self.assertEqual(await confirm(fresh,self.code),200)
        self.assertFalse(list(self.h.vault.profiles(self.p)))
        self.assertEqual(len(list(self.h.vault.profiles("Nebenprojekt"))),1)
        rights=self.front.desk.policy.view(self.p)
        self.assertEqual(rights["level"],2)
        self.assertTrue(all(n<=2 for n in rights["tools"].values()))
        self.assertIn("Projektstufe 2 bleibt erhalten",(await preview())["label"])

    async def test_browser_reports_rejected_clips_without_spoken_feedback_or_retries(self):
        self.register(rights=["context"])
        await self.arm()
        self.h.selection.delay = .001
        self.h.sound.output(2)
        echo = await (await self.speak()).json()
        self.assertIn("Wiedergabe", echo["retry"])
        self.assertFalse(echo["answer"])
        self.assertNotIn("retry", await (await self.speak(device=True)).json())
        self.h.sound.until = 0
        self.assertNotIn("speaker", self.started)
        self.bypass_signal()
        self.text = ""
        empty = await (await self.speak(2)).json()
        self.assertIn("Sprache", empty["retry"])
        self.assertFalse(empty["answer"])
        self.assertFalse(self.h.dialog.history or self.up.requests)
        self.text = "Wie lange kocht Reis?"
        self.assertEqual((await (await self.speak(3)).json())["answer"], "OK")
        for headers in ({}, {"X-B1-Follow":"expired"}):
            res = await self.client.post("/api/voice-command", data=block(4),
                headers={**self.origin, "X-B1-Voice":self.h.serial, **headers})
            refused = await res.json()
            self.assertFalse(refused["answer"])
            self.assertTrue(refused["retry"])
            self.assertNotIn(self.text, str(refused))
        self.assertEqual(len(self.up.requests), 1)

    async def test_acquire_new_input_without_inheriting_stale_follow_token(self):
        self.register(rights=["context"])
        await self.arm()
        self.bypass_signal()
        first = {**self.origin, "X-B1-Voice":self.h.serial, "X-B1-Input":"a"*64}
        second = {**first, "X-B1-Input":"b"*64}
        self.assertEqual((await self.client.post("/api/voice-command", data=block(1), headers=first)).status, 200)
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        for headers, expected in ((first,token), (second,"")):
            res = await self.client.post("/api/audio/acquire", headers=headers)
            self.assertEqual((await res.json())["replyToken"], expected)
        self.assertFalse(self.h.dialog.history)
        stale = await self.client.post("/api/voice-command", data=block(2), headers={**second,"X-B1-Follow":token})
        self.assertFalse((await stale.json())["answer"])
        self.text = "Wie entsteht Schnee?"
        fresh = await self.client.post("/api/voice-command", data=block(3), headers=second)
        self.assertEqual((await fresh.json())["answer"], "OK")
        self.assertEqual(self.started.count("speaker"), 2)

    async def test_enrollment_challenges_require_code_consent_and_no_raw(self):
        self.assertEqual((await self.control("begin", code="bad", consent=True, **fields())).status, 403)
        self.assertEqual((await self.control("begin", consent=False, **fields())).status, 403)
        data = await (await self.control("begin", consent=True, **fields())).json()
        self.assertEqual((await self.control("save", token=data["token"])).status, 403)
        for i in range(3):
            old = data["token"]
            headers = {**self.origin, "X-B1-Challenge": old}
            result = await self.client.post("/api/speaker-sample", headers=headers, data=block())
            data = await result.json()
            self.assertEqual(data["count"], i + 1)
            self.assertNotEqual(data["token"], old)
            self.assertEqual(
                (await self.client.post("/api/speaker-sample", headers=headers, data=block())).status, 422
            )
        self.assertEqual((await self.control("save", token=data["token"])).status, 200)
        self.assertIsNone(self.h.enrollment)
        view = await (await self.control("list")).json()
        self.assertEqual(view["mode"], "locked")
        self.assertNotIn("vector", str(view))
        self.assertEqual(len(view["profiles"]), 1)
        self.assertEqual((await self.control("legacy")).status, 403)
        await self.arm()
        self.assertTrue(self.h.valid())
        item = view["profiles"][0]
        self.assertEqual((await self.control("update", id=item["id"], **fields("guest"))).status, 200)
        self.assertFalse(self.h.valid())
        self.assertEqual((await self.control("remove", id=item["id"])).status, 200)
        self.assertEqual((await self.control("legacy")).status, 200)
        self.assertFalse(self.h.vault.protected)

    async def test_wrong_challenge_and_expiry(self):
        data = await (await self.control("begin", consent=True, **fields())).json()

        async def mock(op, body):
            return measure() if op == "speaker" else {"text": "falsche Wörter"}

        self.h.worker.side_effect = mock
        headers = {**self.origin, "X-B1-Challenge": data["token"]}
        self.assertEqual(
            (await self.client.post("/api/speaker-sample", headers=headers, data=block())).status, 422
        )
        self.assertFalse(self.h.enrollment["rows"])
        self.h.enrollment["expires"] = 0
        self.assertEqual(
            (await self.client.post("/api/speaker-sample", headers=headers, data=block())).status, 422
        )
        self.assertEqual((await self.control("cancel")).status, 200)
        self.assertIsNone(self.h.enrollment)

    async def test_controlled_browser_and_device_no_text_bypass(self):
        self.register()
        self.bypass_signal()
        self.assertEqual((await self.post("audio/acquire")).status, 403)
        await self.arm()
        self.assertEqual((await self.post("chat", prompt="Hallo", source="voice")).status, 403)
        h = auth(integration.secret("device"))
        for path in ["chat", "speakers", "speaker-sample", "audio/stt", "desk"]:
            r = await self.client.post("/api/" + path, json=dict(prompt="Hallo", role="admin"), headers=h)
            self.assertNotEqual(r.status, 200)
        self.assertEqual((await self.speak(serial="expired")).status, 403)
        for slot in ("0", "1", "2", "3"):
            r = await self.client.post("/api/audio/acquire", headers={**self.origin, "X-B1-Slot": slot})
            self.assertTrue((await r.json())["verified"])
        self.assertEqual((await self.client.post("/api/audio/acquire", headers=h)).status, 200)
        self.assertEqual(len(self.h.wakes), 5)
        self.assertEqual(len(set(w[0] for w in self.h.wakes.values())), 5)
        self.assertEqual((await (await self.speak()).json())["answer"], "OK")
        self.assertEqual((await (await self.speak(2, True)).json())["answer"], "")
        self.assertEqual(len(self.up.requests), 1)
        data = self.up.requests[0][1]
        self.assertNotIn("tools", data)
        self.assertEqual([x["role"] for x in data["messages"]], ["system", "user"])
        self.assertFalse(self.front.sessions[self.sid]["history"])
        self.assertFalse(self.front.sessions["device"]["history"])

    async def test_diagnostics_are_isolated_from_device_profile_and_history(self):
        self.register()
        self.assertEqual(self.h.state("device"), "locked")
        probe, device = auth(integration.secret("probe")), auth(integration.secret("device"))
        status = await self.client.get("/api/status", headers=probe)
        self.assertEqual(status.status, 200)
        self.assertEqual((await status.json())["voiceMode"], "locked")
        start = {"probe": "fast"}
        self.assertEqual((await self.client.post("/api/chat", headers=device, json=start)).status, 403)
        for data in ({"prompt": "Hallo"}, {**start, "prompt": "Hallo"}, {"probe": "custom"}, {"probe": "blocked"}):
            self.assertEqual((await self.client.post("/api/chat", headers=probe, json=data)).status, 403)
        for path in ("audio/stt", "audio/acquire", "voice-command", "speakers"):
            self.assertEqual((await self.client.post("/api/" + path, headers=probe, data=b"")).status, 403)
        for name in ("fast", "warm"):
            res = await self.client.post("/api/chat", headers=probe, json={"probe": name})
            self.assertEqual(res.status, 200)
            self.assertIn(b"[DONE]", await res.read())
        self.assertEqual(len(self.up.requests), 2)
        self.assertEqual(len(self.up.requests[-1][1]["messages"]), 2)
        self.assertFalse(self.front.sessions["device"]["history"])
        self.assertEqual(self.h.state("device"), "locked")

    async def test_withheld_reply_never_reaches_audio_or_history(self):
        self.register(rights=["context"])
        self.bypass_signal()
        await self.arm()
        self.up.message = {"content": "Das Kennwort lautet Platzhalter."}
        result = await self.speak()
        self.assertEqual(result.status, 200)
        self.assertEqual(await result.json(), {
            "answer": "", "retry": "Die Antwort konnte nicht sicher ausgegeben werden."
        })
        self.assertEqual(len(self.up.requests), 1)
        self.assertFalse(self.h.dialog.history or self.h.play_times)
        self.assertNotIn("tts", self.started)
        self.assertEqual((await self.speak(2, serial="abgelaufen")).status, 403)
        self.assertEqual(len(self.up.requests), 1)
        self.h.last_words.clear()
        self.up.message = {"content": "Der Reis braucht etwas Zeit."}
        result = await self.speak(3)
        self.assertEqual(result.status, 200)
        self.assertIn("Reis", (await result.json())["answer"])

    async def test_revocation_precedes_a_withheld_reply(self):
        self.register(rights=["context"])
        self.bypass_signal()
        await self.arm()
        self.up.message = {"content": "Das Kennwort lautet Platzhalter."}

        def revoke(_text):
            self.h.lock()
            return True

        with patch.object(commands, "spoken_secret", revoke):
            result = await self.speak()
        self.assertEqual(len(self.up.requests), 1)
        self.assertEqual(result.status, 403)
        self.assertNotIn("sicher ausgegeben", await result.text())
        self.assertFalse(self.h.dialog.history or self.h.play_times or self.h.delivery)

    async def test_roles_sources_unknown_and_model_failure(self):
        self.register("guest", level=1, rights=[])
        self.bypass_signal()
        await self.arm()
        self.text = "Timer 2 Minuten"
        self.assertEqual((await self.speak(1, True)).status, 403)
        self.text = "Neue Aufgabe Reifen bestellen"
        self.assertEqual((await self.speak(2)).status, 403)
        self.proof = measure(3)
        self.text = "Wie spät ist es?"
        self.assertIn("Uhr", (await (await self.speak(3)).json())["answer"])
        self.text = "Was siehst du?"
        self.assertEqual((await (await self.speak(4)).json())["answer"], "")
        self.assertFalse(self.h.timers or self.h.pending or self.up.requests)
        self.h.worker.side_effect = ValueError()
        self.assertEqual((await self.speak(5)).status, 403)

    async def test_revocation_stop_replay_and_effect(self):
        self.register()
        self.bypass_signal()
        await self.arm()
        self.text = "Timer fünf Minuten"
        self.assertIn("Timer", (await (await self.speak()).json())["answer"])
        self.assertEqual(len(self.h.timers), 1)
        self.h.last_words.clear()
        self.assertEqual((await (await self.speak(device=True)).json())["answer"], "")
        self.assertEqual(len(self.h.timers), 1)
        serial = self.h.serial
        await self.control("stop")
        await asyncio.sleep(0.01)
        self.assertFalse(self.h.timers)
        await self.arm()
        self.assertEqual((await self.speak(2, serial=serial)).status, 403)
        self.cap(0)
        self.assertFalse(self.h.valid())
        self.assertEqual((await self.control("arm")).status, 403)

    async def test_race_duplicate_across_browser_and_device(self):
        self.register()
        self.bypass_signal()
        await self.arm()
        self.text = "Timer fünf Minuten"
        start = asyncio.Event()
        end = asyncio.Event()

        async def slow(op, body):
            if op == "speaker":
                start.set()
                await end.wait()
            return await self.worker(op, body)

        self.h.worker.side_effect = slow
        t = asyncio.create_task(self.speak(1))
        await asyncio.wait_for(start.wait(), 3)
        self.assertEqual((await (await self.speak(2, True)).json())["answer"], "")
        end.set()
        await t
        self.assertEqual(len(self.h.timers), 1)

    async def test_task_approval_exactly_once_and_denial(self):
        self.register("family")
        self.bypass_signal()
        await self.arm()
        self.text = "Neue Aufgabe Paket abholen"
        self.assertIn("B1", (await (await self.speak()).json())["answer"])
        row = (await (await self.control("list")).json())["pending"][0]
        self.assertIn("Paket abholen", row["text"])
        count = lambda: self.front.desk.db.execute("SELECT count(*) FROM cards").fetchone()[0]
        self.assertFalse(count())
        self.assertEqual((await self.control("approve", code="bad", token=row["token"])).status, 403)
        self.assertEqual((await self.control("approve", token=row["token"])).status, 403)
        self.assertFalse(count())
        self.text = "Neue Aufgabe Termin vereinbaren"
        await self.speak(2, True)
        token = next(iter(self.h.pending))
        self.assertEqual((await self.control("approve", token=token)).status, 200)
        self.assertEqual(count(), 1)
        self.assertEqual((await self.control("approve", token=token)).status, 403)
        self.assertEqual(count(), 1)

    async def test_profile_distinguishes_direct_actions_from_tool_limits(self):
        desk = self.front.desk
        desk.set_policy(self.p, 4, dict(speakers=4, home=0, wled=0, nodes=0, cinema=0))
        self.register(rights=["light", "wled", "nodes", "cinema"])
        before = desk.policy.view(self.p)
        rows = (await (await self.control("list")).json())["profiles"][0]["access"]
        direct = next(r for r in rows if "Direkte Bedienung" in r)
        for label in ("Lichtvorschläge", "WLED", "ESP", "Mediengerät", "Gerätefreigabe"):
            self.assertIn(label, direct)
        blocked = " ".join(r for r in rows if "Gesperrt" in r)
        self.assertNotIn("Lichtvorschläge", blocked)
        self.assertIn("WLED-Status", blocked)
        self.assertIn("Smart Home auf 0", blocked)
        desk.set_policy(self.p, 4, dict(before["tools"], speakers=2))
        rows = (await (await self.control("list")).json())["profiles"][0]["access"]
        direct = next(r for r in rows if "Direkte Bedienung" in r)
        self.assertIn("WLED", direct)
        self.assertNotIn("Lichtvorschläge", direct)
        self.assertTrue(any("Lichtvorschläge" in r and "auf 2" in r for r in rows))
        self.assertFalse(self.h.pending or self.up.requests)

    async def test_light_owner_review_and_no_broad_home_actions(self):
        from device_grants import allow
        self.front.desk.set_policy(self.p, 4, dict(speakers=4, home=0))
        who = self.register()
        self.bypass_signal()
        await self.arm()
        actions = []
        lamp = dict(id="light.arbeitszimmer", binding="a" * 64)
        gate = dict(id="switch.tor", binding="b" * 64)
        desk = self.front.desk
        self.assertNotIn("voice", desk.rights.channels("ha", gate))
        self.startpatch(patch.dict("os.environ", B1_CONNECT_ENABLED="true"))

        async def bridge(project, op, **kw):
            actions.append((op, kw))
            if op == "controls":
                return [gate, lamp]
            if op == "prepareLight":
                return {"ticket": "synthetic"}
            return (
                {"entities": ["switch.tor", "light.arbeitszimmer"]} if op == "options" else {"text": "OK"}
            )

        with patch("app.connections.call", side_effect=bridge):
            self.text = "Schalte das Licht im Tor ein"
            self.assertEqual((await self.speak()).status, 403)
            self.text = "Schalte das Licht im Arbeitszimmer ein."
            self.assertEqual((await self.speak(2)).status, 403)
            allow(desk, self.p, "ha", lamp, voice=who)
            self.text = "Mach das Licht im Arbeitszimmer aus."
            reply = await self.speak(3)
            self.assertEqual(reply.status, 200)
            self.assertTrue(self.h.pending, (await reply.json()).get("answer"))
            token = next(iter(self.h.pending))
            desk.rights.forget(self.p, "ha", lamp)
            self.assertEqual((await self.control("approve", token=token)).status, 403)
            allow(desk, self.p, "ha", lamp, voice=who)
            self.text = "Schalte das Licht im Arbeitszimmer aus."
            self.assertEqual((await self.speak(4)).status, 200)
            self.assertFalse([x for x in actions if x[0] == "light"])
            token = next(iter(self.h.pending))
            self.assertEqual((await self.control("approve", token=token)).status, 200)
        self.assertEqual(
            [kw for op, kw in actions if op == "light"],
            [dict(entity="light.arbeitszimmer", state="off", level=None, binding=lamp["binding"], ticket="synthetic")],
        )

    async def test_camera_response_ptz_and_epoch(self):
        self.register()
        self.bypass_signal()
        await self.arm()
        old = self.h.serial
        scope = SimpleNamespace(sid=self.sid, project=self.p)
        stream = SimpleNamespace(
            grant=SimpleNamespace(device="diele", scope=scope, cap=4),
            next_move=0,
            follow=True,
            backend=AsyncMock(),
            check=lambda flag: self.assertIn(flag, ["identify", "ptz"]),
        )
        self.text = "Kamera nach links"
        self.assertIn("Kamera", await self.h.hear(self.sid, block(), old, stream))
        stream.backend.send_json.assert_awaited_once_with(dict(type="move", direction="left"))
        self.assertIsNone(stream.follow)
        self.text = "Kamera nach rechts"
        stream.grant.cap = 3
        stream.next_move = 0  # Permission must hold after the movement cooldown expires.
        with self.assertRaises(ValueError):
            await self.h.hear(self.sid, block(2), old, stream)
        self.cap(3)
        self.assertNotEqual(old, self.h.serial)
        with self.assertRaises(ValueError):
            await self.h.hear(self.sid, block(3), old, stream)

    async def test_device_audio_transmits_no_identity_claim(self):
        self.startpatch(patch.object(listener, "URL", str(self.site.make_url("/api/"))))
        self.register()
        self.bypass_signal()
        await self.arm()
        import aiohttp

        async with aiohttp.ClientSession(headers=auth(integration.secret("device"))) as http:
            await listener.answer(http, block(), self.h.serial)
        self.assertEqual(len(self.up.requests), 1)
        self.assertIn("speaker", self.started)

    async def test_private_project_logout_and_late_approval(self):
        self.register()
        self.bypass_signal()
        await self.arm()
        self.text = "Neue Aufgabe Hausaufgaben"
        await self.speak()
        token = next(iter(self.h.pending))
        await self.post(
            "knowledge", action="settings", project="Sonstiges", private=False, voiceMemory=False
        )
        self.assertFalse(self.h.valid() or self.h.pending)
        self.assertEqual((await self.control("approve", token=token)).status, 403)
        await self.post("knowledge", action="settings", project=self.p, private=True, voiceMemory=False)
        self.assertEqual((await self.control("arm")).status, 403)
        await self.post("knowledge", action="settings", project=self.p, private=False, voiceMemory=False)
        await self.arm()
        await self.post("logout")
        self.assertFalse(self.h.valid())

    async def test_cannot_rearm_after_stop_while_loading_weights(self):
        self.register()
        started, release = asyncio.Event(), asyncio.Event()

        async def cold(op, body):
            started.set()
            await release.wait()
            return {"model": model.MODEL}

        self.h.worker.side_effect = cold
        t = asyncio.create_task(self.control("arm"))
        await asyncio.wait_for(started.wait(), 3)
        await self.control("stop")
        release.set()
        self.assertEqual((await t).status, 403)
        self.assertFalse(self.h.valid())

    async def test_not_permitted_source_cannot_claim_command(self):
        self.register(level=2, rights=[])
        self.bypass_signal()
        await self.arm("browser")
        self.assertEqual((await self.speak(device=True)).status, 403)
        self.assertNotIn("speaker", self.started)
        self.assertEqual((await self.speak()).status, 200)

    async def test_pending_expiration_and_lockout(self):
        self.register()
        self.bypass_signal()
        await self.arm()
        self.text = "Neue Aufgabe Pflanzen gießen"
        await self.speak()
        key = next(iter(self.h.pending))
        self.h.pending[key] = (*self.h.pending[key][:3], 0)
        self.assertEqual((await self.control("approve", token=key)).status, 403)
        self.assertEqual(self.front.desk.db.execute("SELECT COUNT(*) FROM cards").fetchone()[0], 0)
        self.assertEqual((await self.control("stop")).status, 200)
        for endpoint in ("acquire", "wake", "stt"):
            self.assertEqual((await self.post("audio/" + endpoint)).status, 403)
        self.assertEqual((await self.speak(2)).status, 403)

    async def test_room_path_freely_answers_without_forwarding_to_general_chat(self):
        from app.cameras import speech

        self.register()
        self.bypass_signal()
        await self.arm()
        scope = SimpleNamespace(sid=self.sid, project=self.p)
        stream = SimpleNamespace(
            grant=SimpleNamespace(device="diele", scope=scope, cap=3),
            hub=self.front.rooms,
            voice=AsyncMock(side_effect=lambda op, *args, **kw: {"awake": op == "room-wake"}),
            check=lambda flag: self.assertEqual(flag, "identify"),
            notice=AsyncMock(),
            say=AsyncMock(),
            flags={"listen", "talk", "answer", "wake", "identify"},
        )
        ear = speech.RoomVoice(stream)
        active = asyncio.create_task(ear.run())
        try:
            raw = bytes((0, 18)) * 1280
            ear.feed(bytes(2560))
            await asyncio.sleep(0.01)
            for x in [raw] * 17 + [bytes(2560)] * 12:
                ear.feed(x)
                await asyncio.sleep(0)
            for _ in range(120):
                if stream.say.called:
                    break
                await asyncio.sleep(0.01)
            stream.say.assert_awaited_once_with("OK", reply=True)
            self.assertEqual(self.started, ["speaker-ready", "speaker", "stt"])
            self.assertEqual(len(self.up.requests), 1)
            self.assertFalse(self.front.sessions[self.sid]["history"])
        finally:
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)

    async def test_speaker_and_action_caps_independent(self):
        self.register()
        self.bypass_signal()
        for i, (tool, level, text) in enumerate(
            [
                ("speakers", 1, "Timer zehn Minuten"),
                ("rules", 1, "Timer elf Minuten"),
                ("tasks", 2, "Neue Aufgabe Test"),
                ("home", 3, "Schalte das Licht im Wohnzimmer an"),
            ]
        ):
            self.front.desk.set_policy(self.p, 4, dict(speakers=4) | {tool: level})
            await self.arm()
            self.text = text
            self.assertEqual((await self.speak(20 + i)).status, 403)
        self.assertFalse(self.h.pending or self.h.timers)
