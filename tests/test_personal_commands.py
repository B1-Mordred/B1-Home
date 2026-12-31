"""Only an authenticated person may use a personal command at their own endpoint."""
import base64
import json
import time
import unittest
from unittest.mock import patch

import test_speakers as voices
import test_voice_direct as grants
from app.speakers import direct
from app.world import stations


class Personal(voices.Rig, unittest.IsolatedAsyncioTestCase):
    person = grants.Direct.person
    save = grants.Direct.save

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.w = self.d.world
        self.w.enabled = self.w.displays.enabled = True
        self.d.set_policy(self.p, 4, dict(speakers=4, terminals=4, world=4, memory=4, rules=3))
        self.start = self.d.policy.view(self.p)
        self.ident = self.register(rights=[*direct.LABELS, "context", "nodes", "timer"])
        self.bypass_signal()
        self.h.selection.delay = .001
        self.i = 0
        self.station = "d" * 64
        stations.remember(self.w, self.station, dict(p=self.p, name="labor", room="Labor", profile="full",
                          talk=True, camera=False, minutes=10, epoch=self.w.epoch(self.p)))
        self.r = stations.resume(self.w.displays, self.station, time.monotonic())

    async def enable(self, *rights):
        self.assertEqual(await self.save(*rights), 200)
        await self.arm("browser", "device", "term/labor")

    async def ask(self, text):
        self.text = text
        self.i += 1
        data = base64.b64encode(voices.block(self.i)).decode()
        return (await self.w.displays.speak(self.r, data, output=False))["text"]

    async def test_control_browser_and_device(self):
        await self.enable("calendar")
        for i, device in enumerate((False, True), 1):
            self.text = "Termine morgen" if device else "Termine heute"
            response = await self.speak(i, device=device)
            self.assertEqual(response.status, 200)
            self.assertIn("Kein Termin", (await response.json())["answer"])

    async def test_fixed_private_voice_without_handoff(self):
        await self.enable("calendar", "tasks", "files")
        self.assertFalse(self.w.displays.focus)
        self.assertIn("Kein Termin", await self.ask("Termine heute"))
        self.assertIn("Keine offenen Aufgaben", await self.ask("Meine offenen Aufgaben"))
        self.assertIn("Projektwissen", await self.ask("Projektwissen Regenbogen"))
        self.assertFalse(self.w.displays.focus)
        self.assertEqual(self.d.policy.view(self.p), self.start)
        self.assertFalse(self.up.requests)

    async def test_system_learning_on_private_terminal_with_text_and_speech(self):
        from app.nodes import catalog
        from app.speakers.hub import ASR_DETAIL
        bearer = "a" * 36
        digest = catalog.digest(bearer.encode())
        self.w.displays.clients[digest] = self.w.displays.clients.pop(self.station)
        self.w.db.execute("UPDATE world_stations SET digest=? WHERE digest=?", (digest,self.station))
        await self.enable("calendar")
        await self.identify()
        learning = self.d.dialog_learning
        session = self.front.sessions[self.sid]
        def action(verb):
            fields = {"systemVersion":learning.system_version(self.p)} if verb=="systemReport" else {}
            return learning.request(self.p,session,dict(verb=verb,action="dialogLearning",
                project=self.p,revision=learning.master(self.p,session)["revision"],confirm=True,code=self.code,**fields))
        action("systemStart")
        exchange = self.w.displays.exchange
        state=await exchange("poll",bearer,{})
        self.assertTrue(state["systemLearning"])
        self.assertEqual(state["operatingMode"],"learning")
        observed=[]
        async def worker(op,body):
            answer=await self.worker(op,body)
            if op=="stt":
                observed.append(ASR_DETAIL.get())
                if observed[-1]:
                    answer.update(engine="nano",diagnostic=dict(decoders=dict(
                        nano=dict(text=self.text,ms=48,confidence=.84))))
            return answer
        self.h.worker.side_effect=worker
        await self.ask("Termine heute")
        with patch.object(self.w.displays,"feed",return_value={"ok":True}), \
                patch("app.life.rooms.spoken",return_value="Die Luft ist angenehm."):
            self.assertIn("angenehm",await self.ask("Raumstatus"))
        self.assertFalse(ASR_DETAIL.get())
        state=await exchange("personal",bearer,dict(action="unlock",pin="6281-4075"))
        await exchange("personal",bearer,dict(action="command",text="Termine morgen",revision=state["revision"]))
        report=action("systemReport")
        self.assertEqual([(r["source"],r["entry"]) for r in report["events"]],
                         [("text","terminal"),("voice","terminal"),("voice","terminal")])
        self.assertNotIn("6281",str(report["pairs"]))
        self.assertEqual(len(report["pairs"]),3)
        self.assertEqual(observed,[True,True])
        for event in report["events"][1:]:
            row=self.d.db.execute("SELECT data FROM dialog_traces WHERE event=?",(event["id"],)).fetchone()
            trace=json.loads(row[0])
            self.assertIn("similarity",trace["speaker"])
            self.assertNotIn("vector",row[0])
            self.assertEqual(trace["asr"]["alternatives"][0]["ms"],48)
        action("systemStop")
        self.assertNotIn("systemLearning",await exchange("poll",bearer,{}))
        self.assertFalse(self.up.requests)

    async def test_low_workspace_allows_only_explicit_owner_on_private_voice_station(self):
        self.w.displays.revoke(self.p)
        self.d.set_policy(self.p, 4, dict(speakers=4, terminals=2, world=2, memory=2))
        options = dict(p=self.p, name="labor", room="Labor", profile="full", talk=True,
                       camera=True, minutes=10, epoch=self.w.epoch(self.p))
        stations.remember(self.w, self.station, options)
        self.r = stations.resume(self.w.displays, self.station, time.monotonic())
        self.assertTrue(self.r["personal_only"])
        panel = stations.panel(self.w, self.p, self.r["s"])
        self.assertEqual(panel["terminalLevel"], 2)
        self.assertTrue(panel["stations"][0]["personalOnly"])
        self.assertFalse(self.r["camera"])
        await self.enable("calendar")
        self.assertIn("Kein Termin", await self.ask("Termine heute"))
        self.assertFalse(self.w.displays.focus or self.r.get("feed"))
        self.assertFalse(self.d.cinema.terminal_ok(self.r, self.p, self.r["identity"]))
        with self.assertRaises(ValueError):
            await self.ask("Erzähl eine Geschichte")
        self.assertFalse(self.up.requests)
        self.h.sources.remove("term/labor")
        with self.assertRaises(ValueError):
            await self.ask("Termine morgen")
        self.w.displays.drop(self.p)
        self.w.db.execute("UPDATE world_stations SET shared=1 WHERE digest=?", (self.station,))
        self.assertIsNone(stations.resume(self.w.displays, self.station, time.monotonic()))

    async def test_terminal_input_never_lowers_an_already_authorized_calendar(self):
        for level in (3, 4):
            self.w.displays.revoke(self.p)
            self.d.set_policy(self.p, 4, dict(speakers=4, terminals=2, world=2, memory=2, calendar=level))
            stations.remember(self.w, self.station, dict(p=self.p, name="labor", room="Labor", profile="full",
                              talk=True, camera=False, minutes=10, epoch=self.w.epoch(self.p)))
            self.r = stations.resume(self.w.displays, self.station, time.monotonic())
            self.assertTrue(self.r["personal_only"])
            await self.arm("browser", "term/labor")
            self.assertIn("Kein Termin", await self.ask("Termine heute" if level == 3 else "Termine morgen"))
            self.assertFalse(self.w.displays.focus or self.up.requests)

    async def test_unavailable_inputs_and_ambiguous_audio(self):
        await self.enable("calendar")
        for field, value in (("fixed",False), ("talk",False), ("profile","display"), ("shared",True)):
            with self.subTest(field=field), patch.dict(self.r, {field:value}), self.assertRaises((ValueError, KeyError)):
                await self.ask("Termine heute")
        self.assertNotIn("personalAccess", self.r)
        self.h.sources.remove("term/labor")
        with self.assertRaises(ValueError):
            await self.ask("Termine morgen")
        self.h.sources.add("term/labor")
        previous = self.worker
        async def uncertain(op, raw):
            if op == "stt":
                return dict(text="Termine heute", uncertain=True)
            return await previous(op, raw)
        self.h.worker.side_effect = uncertain
        self.assertNotIn("Kein Termin", await self.ask("Termine heute"))
        self.assertFalse(self.up.requests)

    async def test_revocation_during_transcription_cancels_turn(self):
        await self.enable("calendar")
        previous = self.worker
        async def revoke(op, raw):
            if op == "stt":
                self.assertEqual(await self.save(), 200)
                self.assertEqual(await self.save("calendar"), 200)
            return await previous(op, raw)
        self.h.worker.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.ask("Termine heute")
        self.h.worker.side_effect = previous
        self.assertIn("Kein Termin", await self.ask("Termine morgen"))

    async def set_code(self, pin="6281 4075", **options):
        state = (await self.person())["pin"]
        data = dict(id=self.ident, pin=pin, confirm=True, revision=state["revision"])
        return await self.control("personalCode", **(data | options))

    async def identify(self):
        self.assertEqual((await self.set_code()).status, 200)
        reply = await self.post("personal", action="unlock", pin="62814075")
        self.assertEqual(reply.status, 200)
        self.assertTrue((await reply.json())["unlocked"])

    async def test_browser_text_uses_own_session_without_opening_a_microphone(self):
        self.assertEqual(await self.save("calendar", "tasks"), 200)
        await self.identify()
        self.assertFalse(self.h.sources)
        status = await (await self.post("personal", action="status")).json()
        response = await self.post("chat", prompt="Termine heute", source="typed", personal=status["revision"])
        self.assertEqual(response.status, 200)
        self.assertIn("Kein Termin", await response.text())
        self.assertEqual(self.d.policy.view(self.p), self.start)
        self.assertFalse(self.up.requests)
        await self.login()
        self.assertFalse((await (await self.post("personal",action="status")).json())["unlocked"])
        self.assertFalse(self.h.sources)

    async def test_no_access_on_wrong_code_private_mode_or_replay(self):
        self.assertEqual(await self.save("calendar"), 200)
        offer = (await self.person())["pin"]
        for options in (dict(confirm=False),dict(code="wrong"),dict(revision="old"),
                        dict(id="missing"),dict(pin="short"),dict(pin=12345678)):
            self.assertEqual((await self.set_code(**options)).status,403)
        await self.identify()
        self.assertEqual((await self.set_code(revision=offer["revision"])).status,403)
        self.assertNotIn("62814075", str(await self.person()))
        self.assertNotIn("62814075", str(self.h.codes.rows(self.p)))
        s = self.front.sessions[self.sid]
        s["private"] = True
        self.assertFalse((await (await self.post("personal", action="status")).json())["unlocked"])
        s["private"] = False
        for _ in range(5):
            self.assertEqual((await self.post("personal", action="unlock", pin="44448888")).status,403)
        self.assertEqual((await self.post("personal", action="unlock", pin="62814075")).status,403)
        self.assertFalse(self.up.requests)

    async def test_expiry_logout_and_profile_revoke(self):
        await self.identify()
        s = self.front.sessions[self.sid]
        until = s["personalAccess"].until
        self.assertAlmostEqual(until-time.monotonic(),900,delta=2)
        self.assertTrue((await (await self.post("personal",action="status")).json())["unlocked"])
        self.assertEqual(until,s["personalAccess"].until)
        s["personalAccess"].until = time.monotonic()-1
        self.assertFalse((await (await self.post("personal",action="status")).json())["unlocked"])
        await self.identify()
        self.assertEqual((await self.set_code("")).status,200)
        self.assertFalse((await (await self.post("personal",action="status")).json())["unlocked"])
        self.assertEqual((await self.post("personal",action="unlock",pin="62814075")).status,403)
        await self.identify()
        previous = s["personalAccess"]
        self.assertEqual((await self.post("logout")).status,200)
        self.assertRaises(ValueError, self.h.codes.verify, self.p, s, s, previous)

    async def test_terminal_pin_is_separate_from_voice_and_browser(self):
        from app.nodes import catalog
        bearer = "a" * 36
        digest = catalog.digest(bearer.encode())
        self.w.displays.clients[digest] = self.w.displays.clients.pop(self.station)
        self.w.db.execute("UPDATE world_stations SET digest=? WHERE digest=?", (digest,self.station))
        await self.enable("calendar", "tasks")
        await self.identify()
        exchange = self.w.displays.exchange
        info = await exchange("poll", bearer, {})
        self.assertTrue(info["personal"])
        self.assertFalse(info["unlocked"])
        msg = dict(action="command", text="Termine heute")
        with self.assertRaises(ValueError):
            await exchange("personal", bearer, msg)
        self.assertIn("Kein Termin",await self.ask("Termine heute"))
        with self.assertRaises(ValueError):
            await exchange("personal", bearer, msg)
        state = await exchange("personal", bearer, dict(action="unlock", pin="6281-4075"))
        with self.assertRaises(ValueError):
            await exchange("personal", bearer, msg)
        msg["revision"] = state["revision"]
        self.assertIn("Kein Termin", (await exchange("personal", bearer, msg))["text"])
        self.assertTrue((await exchange("poll", bearer, {}))["unlocked"])
        await exchange("personal", bearer, dict(action="lock"))
        with self.assertRaises(ValueError):
            await exchange("personal", bearer, msg)
        self.assertTrue((await (await self.post("personal",action="status")).json())["unlocked"])
        self.r["shared"] = True
        with self.assertRaises(ValueError):
            await exchange("personal", bearer, dict(action="unlock", pin="62814075"))
        self.assertFalse(self.up.requests)

    async def typed(self, text):
        s = self.front.sessions[self.sid]
        return await self.h.codes.command(self.p, s, s, text, sid=self.sid)

    async def test_confirmation_is_bound_to_sender_channel_and_profile(self):
        await self.enable("settings", "partner")
        await self.identify()
        self.assertIn("Einstellungen mit Bestätigung erlaubt", await self.ask("Welche Rechte habe ich?"))
        self.assertIn("Dein Profil", (await self.typed("Welche Rechte habe ich?"))["text"])
        message = "Stelle die Lautstärke auf siebzig Prozent"
        phrase = (await self.ask(message)).split("„")[1].split("“")[0]
        self.assertNotIn("characterChanged", await self.typed(phrase))
        self.assertNotEqual(self.front.character.data["profiles"][0]["volume"], 70)
        self.assertIn("Gespeichert", await self.ask(phrase))
        self.assertEqual(self.front.character.data["profiles"][0]["volume"], 70)
        self.assertIn("kurze antworten", await self.ask("Antworte mir kurz"))
        self.assertNotIn("Gespeichert", await self.ask("Erhöhe meine Autonomie auf Stufe vier"))
        msg = await self.typed("Stelle die Lautstärke auf achtzig Prozent")
        phrase = msg["text"].split("„")[1].split("“")[0]
        self.assertEqual((await self.typed(phrase))["characterChanged"], ("volume", 80))
        self.assertEqual(self.d.policy.view(self.p), self.start)
        self.assertFalse(self.up.requests)

    async def test_draft_needs_owner_and_live_profile_even_without_a_microphone(self):
        self.assertEqual(await self.save("card"), 200)
        await self.identify()
        self.assertIn("B1", (await self.typed("Neue Aufgabe Labor prüfen"))["text"])
        proposal, = (await (await self.control("list")).json())["pending"]
        self.assertEqual(self.d.db.execute("SELECT count(*) FROM cards").fetchone()[0], 0)
        self.assertEqual((await self.control("approve", token=proposal["token"])).status, 200)
        await self.typed("Neue Aufgabe Labor lüften")
        token, = self.h.pending
        await self.post("personal", action="lock")
        self.assertEqual((await self.control("approve", token=token)).status, 403)
        self.assertEqual(self.d.db.execute("SELECT count(*) FROM cards").fetchone()[0], 1)
        self.assertFalse(self.h.sources)

    async def test_calendar_followup_and_local_terminal_screen_without_a_workspace(self):
        await self.enable("tasks", "partner")
        rows = [dict(id=i, priority=1, title=f"Schritt {i}", done=False, kind="task", due=0, end=0)
                for i in range(1, 6)]
        with patch("app.personal.items", return_value=rows):
            first = await self.ask("Meine offenen Aufgaben")
            self.assertIn("Die nächsten drei", first)
            after = await self.ask("Die nächsten drei bitte")
            self.assertIn("Schritt", after)
            self.assertNotEqual(first, after)
        self.assertIn("kein Arbeitsstand", await self.ask("Zeige den Arbeitsstand"))
        self.assertIn("dimme", await self.ask("Schalte den Nachtmodus ein"))
        self.assertFalse(self.w.displays.focus)

    async def test_new_vault_session_keeps_only_the_verifier_and_not_the_unlock(self):
        from pathlib import Path
        from app.speakers import profiles
        from app.speakers.hub import Speakers
        self.assertEqual(await self.save("calendar"), 200)
        await self.identify()
        old = self.front.sessions[self.sid]
        previous = old["personalAccess"]
        self.h.lock(shutdown=True)
        recovered = Speakers(self.front, Path(self.temp.name))
        self.addCleanup(recovered.vault.db.close)
        self.assertFalse(recovered.codes.status(self.p, old, old)["unlocked"])
        self.assertRaises(ValueError, recovered.codes.verify, self.p, old, old, previous)
        self.assertTrue((await recovered.codes.request(self.p, old, old,
                            dict(action="unlock", pin="6281 4075")))["unlocked"])
        self.assertNotIn("Kein Termin", str(recovered.codes.status(self.p, old, old)))
        recovered.vault.change(self.p, self.ident, profiles.details(dict(voices.fields(), rights=["timer"])))
        self.assertFalse(recovered.codes.rows(self.p))
        self.assertFalse(recovered.codes.status(self.p, old, old)["unlocked"])

    async def test_code_not_accepted_in_chat_or_shared_with_another_profile(self):
        from app.speakers import profiles
        other = self.h.vault.enroll(self.p, profiles.details(dict(voices.fields(), name="Zweit",
                                  rights=["files"])), voices.references(1))
        await self.identify()
        offer = (await self.person(other))["pin"]
        duplicate = await self.control("personalCode", id=other, confirm=True,
                                       revision=offer["revision"], pin="6281-4075")
        self.assertEqual(duplicate.status, 403)
        with patch.object(self.d.dialog_learning, "begin") as observe:
            for text in ("62814075", "6281-4075", "Meine PIN ist 6281 4075"):
                response = await self.post("chat", prompt=text, source="typed")
                self.assertEqual(response.status, 403)
                self.assertNotIn("6281", await response.text())
            observe.assert_not_called()
        self.assertFalse(self.up.requests)

    async def test_project_change_and_stopped_system_reject_old_grant(self):
        from app import knowledge
        await self.identify()
        s = self.front.sessions[self.sid]
        original = s["personalAccess"]
        knowledge.reset(s)
        s["project"] = "Anderes"
        self.assertRaises(ValueError, self.h.codes.verify, self.p, s, s, original)
        s["project"] = self.p
        self.assertRaises(ValueError, self.h.codes.verify, self.p, s, s, original)
        await self.identify()
        self.d.set_policy(self.p, 4, self.start["tools"], halt=True)
        self.assertFalse(self.h.codes.status(self.p, s, s)["unlocked"])

    async def test_personal_text_requires_profile_and_endpoint_device_grant(self):
        import json
        from unittest.mock import AsyncMock
        from device_grants import allow
        import test_valetudo as robot
        await self.enable("vacuum")
        await self.identify()
        control, sim = self.d.vacuum, robot.Sim()
        control.enabled = True
        control.call = AsyncMock(side_effect=sim.call)
        row = dict(project=self.p, device=robot.DEV, link="a" * 32, cap=3, rooms={}, zones={},
                   generation="start", last="")
        with self.d.db:
            self.d.db.execute("INSERT INTO vacuums VALUES(?,?,?)", (self.p, robot.DEV, json.dumps(row)))
        s = self.front.sessions[self.sid]
        allow(self.d, self.p, "vacuum", row, voice=self.ident)
        query = "Wo ist der Saugroboter?"
        with self.assertRaises(ValueError):
            await self.typed(query)
        control.call.assert_not_awaited()
        self.assertIn("90 Prozent", await self.ask(query))
        allow(self.d, self.p, "vacuum", row, session=s)
        self.assertIn("90 Prozent", (await self.typed(query))["text"])
        await self.h.codes.request(self.p, self.r, s, dict(action="unlock", pin="62814075"))
        with self.assertRaises(ValueError):
            await self.h.codes.command(self.p, self.r, s, query)
        allow(self.d, self.p, "vacuum", row, terminal=self.station)
        self.assertIn("90 Prozent", (await self.h.codes.command(self.p, self.r, s, query))["text"])

        async def revoke(*args, **kwargs):
            result = await sim.call(*args, **kwargs)
            self.d.rights.forget_browser(s["deviceBrowser"])
            return result
        control.call.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.typed(query)

    async def test_terminal_speaking_the_proposal_does_not_invalidate_it(self):
        from unittest.mock import AsyncMock, MagicMock

        await self.enable("card")
        for i, revoke in enumerate((False, True), 1):
            self.h.sound.until = 0
            self.text = "Neue Aufgabe Labor " + ("lüften" if revoke else "prüfen")
            raw = base64.b64encode(voices.block(i)).decode()
            tts = MagicMock()
            tts.__aenter__.return_value.status = 200
            tts.__aenter__.return_value.read = AsyncMock(return_value=b"synthetic" * 24)
            with patch.object(self.front.http, "post", return_value=tts):
                result = await self.w.displays.speak(self.r, raw, output=True)
            self.assertTrue(result["audio"])
            self.assertTrue(self.h.sound.muted())
            proposal, = (await (await self.control("list")).json())["pending"]
            if revoke:
                self.assertEqual(await self.save(), 200)
            response = await self.control("approve", token=proposal["token"])
            self.assertEqual(response.status, 403 if revoke else 200)
        self.assertEqual(self.d.db.execute("SELECT count(*) FROM cards").fetchone()[0], 1)

    async def test_stale_tab_cannot_act_as_a_new_profile(self):
        await self.save("calendar")
        await self.identify()
        call = dict(prompt="Termine heute", source="typed")
        status = await (await self.post("personal", action="status")).json()
        self.assertEqual((await self.post("chat", **call)).status, 403)
        again = await (await self.post("personal", action="unlock", pin="62814075")).json()
        self.assertNotEqual(status["revision"], again["revision"])
        self.assertEqual((await self.post("chat", personal=status["revision"], **call)).status, 403)
        self.assertEqual((await self.post("chat", personal=again["revision"], **call)).status, 200)
        await self.post("personal", action="lock")
        self.assertEqual((await self.post("chat", personal=again["revision"], **call)).status, 403)
        self.assertFalse(self.up.requests)

    async def test_revoke_code_even_when_speech_limit_is_lower(self):
        await self.identify()
        self.d.set_policy(self.p, 4, {**self.start["tools"], "speakers": 2})
        self.assertFalse((await (await self.post("personal", action="status")).json())["unlocked"])
        self.assertEqual((await self.set_code("")).status, 200)
        self.assertEqual((await self.set_code()).status, 403)
        self.d.set_policy(self.p, 4, self.start["tools"])
        self.assertEqual((await self.post("personal", action="unlock", pin="62814075")).status, 403)

    async def test_timer_survives_own_playback_and_text_expiry_without_extending_authority(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock

        await self.enable()
        await self.identify()
        self.text = "Timer für zwanzig Minuten"
        raw = base64.b64encode(voices.block(10)).decode()
        tts = MagicMock()
        tts.__aenter__.return_value.status = 200
        tts.__aenter__.return_value.read = AsyncMock(return_value=b"synthetic" * 24)
        release = asyncio.Event()
        real_sleep = asyncio.sleep

        async def wait(seconds, *args, **kwargs):
            if seconds == 1200:
                await release.wait()
            else:
                await real_sleep(seconds, *args, **kwargs)

        with (patch.object(self.front.http, "post", return_value=tts),
              patch("app.speakers.hub.asyncio.sleep", wait),
              patch.object(self.d.schedule, "notify") as notify):
            response = await self.w.displays.speak(self.r, raw, output=True)
            self.assertIn("20 Minuten", response["text"])
            self.assertIn("20 Minuten", (await self.typed(self.text))["text"])
            s = self.front.sessions[self.sid]
            s["personalAccess"].until = time.monotonic() - 1
            self.assertFalse(self.h.codes.status(self.p, s, s)["unlocked"])
            release.set()
            await asyncio.gather(*self.h.timers)
            self.assertEqual(notify.call_count, 2)
            with self.assertRaises(ValueError):
                await self.typed(self.text)
