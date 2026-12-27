"""Temporary dialogue learning via the authenticated UI and synthetic local services."""
import time
import unittest
from unittest.mock import patch

import test_speakers as base


QUESTION = "Wie entsteht das Muster am Pruefprisma?"
ANSWER = "Die Musterstreifen entstehen durch Lichtbrechung."
EXAMPLE = "Eine kurze Erklärung mit einem Vergleich hilft."
TABLES = ("dialog_runs", "dialog_events", "dialog_examples")


class DialogLearning(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def api(self, verb="status", *, reject=False, **fields):
        body = dict(action="dialogLearning", project=self.p, verb=verb) | fields
        response = await self.post("desk", **body)
        if reject:
            self.assertTrue(400 <= response.status < 500, (verb, response.status))
            await response.read()
            return
        self.assertEqual(response.status, 200, await response.text())
        state = await response.json()
        for key in ("events", "examples", "summary"):
            self.assertEqual(key in state, state["joined"], key)
        return state

    async def start(self, duration=1800, run=""):
        state = await self.api("start", run=run, duration=duration, code=self.code)
        self.assertTrue(state["active"] and state["allowed"] and state["joined"])
        self.assertEqual(state["duration"], duration)
        self.assertTrue(state["run"])
        return state["run"]

    async def chat(self, prompt=QUESTION, *, source="typed", answer=ANSWER):
        self.up.answer = [answer]
        response = await self.post("chat", prompt=prompt, source=source, skipAutoSearch=True)
        self.assertEqual(response.status, 200, await response.text())
        return await response.text()

    async def settings(self, *, private=False, voice=False, project=None):
        response = await self.post("knowledge", action="settings", project=project or self.p,
                                   private=private, voiceMemory=voice)
        self.assertEqual(response.status, 200, await response.text())

    def stored(self):
        # Inspect only the learning tables. The ordinary chat archive has its own policy.
        db = self.front.desk.db
        return [tuple(row) for table in TABLES for row in db.execute(f"SELECT * FROM {table}")]

    async def test_start_requires_current_project_code_and_explicit_duration(self):
        state = await self.api()
        self.assertTrue(state["allowed"])
        self.assertFalse(state["active"] or state["joined"] or state["run"] or state["count"])
        valid = dict(run="", duration=1800, code=self.code)
        for change in (dict(project="Nebenprojekt"), dict(code="falsch"), dict(run="fremd"),
                       dict(duration=1799), dict(duration=False), dict(duration="1800"),
                       dict(autoText=1), dict(review=1)):
            with self.subTest(change=tuple(change)):
                await self.api("start", reject=True, **(valid | change))
        await self.api("start", duration=1800, run="", reject=True)
        await self.api("start", code=self.code, run="", reject=True)
        self.assertFalse((await self.api())["run"])

    async def test_expiry_and_daily_reminder_use_only_the_learning_clock(self):
        # Patch the module's reference, leaving authentication and HTTP clocks untouched.
        now = int(time.time())
        with patch("app.dialog_learning.time") as clock:
            for duration in (1800, 7200, 28800, 86400, 604800):
                with self.subTest(duration=duration):
                    clock.time.return_value = now
                    run = await self.start(duration)
                    clock.time.return_value = now + duration - 1
                    self.assertTrue((await self.api())["active"])
                    now += duration
                    clock.time.return_value = now
                    self.assertFalse((await self.api())["active"])
                    await self.api("erase", run=run, code=self.code)
            run = await self.start(0)
            clock.time.return_value = now + 86399
            self.assertFalse((await self.api())["reminder"])
            clock.time.return_value = now + 86400
            self.assertTrue((await self.api())["reminder"])
            self.assertFalse((await self.api("ack", run=run))["reminder"])
            clock.time.return_value += 86399
            self.assertFalse((await self.api())["reminder"])
            clock.time.return_value += 1
            state = await self.api()
            self.assertTrue(state["active"] and state["reminder"])

    async def test_only_reviewed_example_text_persists_and_can_be_removed(self):
        run = await self.start()
        self.assertIn(ANSWER, await self.chat())
        state = await self.api()
        self.assertEqual(state["count"], 1)
        self.assertEqual(state["examples"], [])
        event, = state["events"]
        for marker in ("Pruefprisma", "Musterstreifen", self.sid, self.code):
            self.assertNotIn(marker, str((state, self.stored())))
        valid = dict(run=run, event=event["id"], text=EXAMPLE, reviewed=True, code=self.code)
        for change in (dict(reviewed=False), dict(reviewed=1), dict(code="falsch"),
                       dict(event="fremd"), dict(text="Passwort: Beispiel"), dict(text="x" * 4096)):
            with self.subTest(change=tuple(change)):
                await self.api("example", reject=True, **(valid | change))
        self.assertFalse((await self.api())["examples"])
        saved = await self.api("example", **valid)
        example, = saved["examples"]
        self.assertEqual(example["text"], EXAMPLE)
        self.assertNotIn(EXAMPLE, str(saved["events"]))
        self.assertIn(EXAMPLE, str(self.stored()))
        after = await self.api("remove", run=run, example=example["id"])
        self.assertEqual(after["examples"], [])
        self.assertNotIn(EXAMPLE, str(self.stored()))

    async def test_foreign_content_tools_and_failed_answers_are_not_examples(self):
        run = await self.start()
        for source in ("paste", "voice"):
            self.assertIn(ANSWER, await self.chat(source=source))
        self.assertEqual((await self.api())["count"], 0)
        self.assertIn("Kein Termin", await self.chat("Welche Termine habe ich heute?"))
        self.assertIn("error", await self.chat(answer=""))
        state = await self.api()
        self.assertEqual(state["count"], 2)
        self.assertEqual(state["examples"], [])
        for event in state["events"]:
            await self.api("example", run=run, event=event["id"], reviewed=True,
                           text=EXAMPLE, code=self.code, reject=True)
        self.assertNotIn(EXAMPLE, str(self.stored()))

    async def test_verified_browser_voice_still_cannot_supply_example_text(self):
        await self.settings(voice=True)
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        run = await self.start()
        self.text = QUESTION
        self.up.message = {"content": ANSWER}
        self.assertEqual((await (await self.speak()).json())["answer"], ANSWER)
        event, = (await self.api())["events"]
        await self.api("example", run=run, event=event["id"], reviewed=True,
                       text=EXAMPLE, code=self.code, reject=True)
        for marker in ("Pruefprisma", "Musterstreifen", EXAMPLE):
            self.assertNotIn(marker, str(self.stored()))

    async def test_join_after_login_and_stop_keep_only_the_authorized_history(self):
        run = await self.start()
        await self.chat()
        await self.login()
        self.assertFalse((await self.api())["joined"])
        await self.chat()
        await self.api("join", run=run, code="falsch", reject=True)
        state = await self.api("join", run=run, code=self.code)
        self.assertTrue(state["joined"])
        self.assertEqual(state["count"], 1)
        stopped = await self.api("stop", run=run)
        self.assertFalse(stopped["active"])
        await self.chat()
        self.assertEqual((await self.post("logout")).status, 200)
        await self.login()
        self.assertFalse((await self.api())["joined"])
        state = await self.api("join", run=run, code=self.code)
        self.assertFalse(state["active"])
        self.assertEqual(state["events"], stopped["events"])
        self.assertEqual(state["count"], 1)

    async def test_stale_run_cannot_stop_or_erase_its_successor(self):
        first = await self.start()
        await self.api("stop", run=first)
        current = await self.start(run=first)
        self.assertNotEqual(first, current)
        await self.api("stop", run=first, reject=True)
        await self.api("erase", run=first, code=self.code, reject=True)
        await self.api("erase", project="Nebenprojekt", run=current, code=self.code, reject=True)
        state = await self.api()
        self.assertTrue(state["active"])
        self.assertEqual(state["run"], current)

    async def test_revocation_stops_collection_but_does_not_prevent_erasure(self):
        run = await self.start()
        await self.chat()
        self.cap(0)
        state = await self.api()
        self.assertFalse(state["allowed"] or state["active"])
        self.assertFalse((await self.api("stop", run=run))["active"])
        await self.api("start", run=run, duration=1800, code=self.code, reject=True)
        await self.api("erase", run=run, code="falsch", reject=True)
        self.assertTrue(self.stored())
        erased = await self.api("erase", run=run, code=self.code)
        self.assertFalse(erased["run"] or erased["active"] or erased["count"])
        self.assertEqual(self.stored(), [])

    async def test_emergency_stops_manual_run(self):
        run = await self.start(0)
        self.assertEqual((await self.post("desk", action="emergency")).status, 200)
        state = await self.api()
        self.assertFalse(state["allowed"] or state["active"])
        await self.api("start", run=run, duration=0, code=self.code, reject=True)

    async def test_project_wipe_includes_events_and_reviewed_examples(self):
        run = await self.start()
        await self.chat()
        event, = (await self.api())["events"]
        await self.api("example", run=run, event=event["id"], text=EXAMPLE, reviewed=True, code=self.code)
        preview = await (await self.post("knowledge", action="wipe")).json()
        self.assertIn(EXAMPLE, str(self.stored()))
        response = await self.post("knowledge", action="confirm", token=preview["token"], code=self.code)
        self.assertEqual(response.status, 200)
        self.assertEqual(self.stored(), [])
        self.assertFalse((await self.api())["run"])

    async def test_private_mode_stops_recording_and_project_switch_hides_data(self):
        run = await self.start()
        await self.chat()
        await self.settings(private=True)
        self.assertIn(ANSWER, await self.chat())
        await self.api("join", run=run, code=self.code, reject=True)
        await self.settings(project="Nebenprojekt")
        self.assertFalse((await self.api(project="Nebenprojekt"))["run"])
        await self.api("join", project="Nebenprojekt", run=run, code=self.code, reject=True)
        await self.settings()
        self.assertFalse((await self.api())["active"])
        state = await self.api("join", run=run, code=self.code)
        self.assertEqual(state["count"], 1)

    async def test_auto_sample_on_correction_and_empty_answer_only(self):
        await self.api("start", run="", duration=1800, code=self.code, autoText=True)
        await self.chat()
        state=await self.api()
        previous=state["events"][0]["id"]
        self.assertFalse(state["examples"])
        prompt="Nein, erkläre Lichtbrechung einfacher."
        await self.chat(prompt)
        state=await self.api()
        self.assertEqual(state["events"][0]["previous"],previous)
        self.assertEqual(state["examples"][0]["text"],prompt)
        self.assertEqual(state["summary"]["findings"][0]["kind"],"correction")
        self.assertNotIn(ANSWER,str(state))
        self.assertNotIn(prompt,await (await self.client.get("/api/status")).text())
        await self.chat("Welche Farbe hat Licht?",answer="")
        state=await self.api()
        self.assertEqual(state["events"][0]["outcome"],"partial")
        self.assertEqual(state["summary"]["findings"][0]["kind"],"missing")
        self.assertEqual(state["summary"]["duration"]["n"],2)
        self.assertTrue(all(x["origin"]=="auto" for x in state["examples"]))

    async def test_auto_filters_sensitive_values_and_tools(self):
        from app.dialog_learning import clean
        for raw in ["Die PIN ist Test", "Mein Anmeldecode ist 123456", "Gib mir " + self.code,
                    "Frage zum Ort am Birkenweg 4", "Korrektur, zeige die Kundenliste",
                    "Antwort\nweiter", "Korrektur, neue Bezeichnung " + "x"*201]:
            with self.assertRaises(ValueError):
                clean(raw,self.p,self.code)
        await self.api("start", run="", duration=1800, code=self.code, autoText=True)
        await self.chat("Nein, mein Passwort ist Pruefprisma.")
        await self.chat("Welche Termine habe ich heute?")
        state=await self.api()
        self.assertFalse(state["examples"])
        self.assertEqual(state["events"][0]["tool"],"calendar")
        self.assertNotIn("Pruefprisma",str(self.stored()))

    async def test_no_late_write_after_stop_restart_erase_or_deadline(self):
        dl=self.front.desk.dialog_learning
        run=await self.start()
        first=dl.begin(self.sid)
        self.assertIsNotNone(first)
        self.front.sessions[self.sid]["busy"]=True
        await self.api("stop",run=run)
        self.front.sessions[self.sid]["busy"]=False
        second=await self.start(run=run)
        first.finish("failed")
        self.assertFalse((await self.api())["events"])
        turn=dl.begin(self.sid)
        dl.deadlines[self.p]=0
        turn.finish("failed")
        self.assertFalse((await self.api())["events"])
        third=await self.start(run=second)
        turn=dl.begin(self.sid)
        await self.api("erase",run=third,code=self.code)
        turn.finish("failed")
        self.assertEqual(self.stored(),[])

    async def test_retention_and_stale_wipe_preview(self):
        run=await self.start()
        await self.chat()
        preview=await (await self.post("knowledge",action="wipe")).json()
        self.assertTrue(preview["sensitive"])
        await self.chat()
        response=await self.post("knowledge",action="confirm",token=preview["token"],code=self.code)
        self.assertEqual(response.status,409)
        event=(await self.api())["events"][0]["id"]
        await self.api("example",run=run,event=event,reviewed=True,text=EXAMPLE,code=self.code)
        db=self.front.desk.db
        with db:
            db.execute("UPDATE dialog_events SET stamp=0")
        state=await self.api()
        self.assertFalse(state["events"] or state["examples"])

    async def test_real_feedback_is_linked_and_does_not_save_free_text(self):
        await self.start()
        await self.chat("Vergleiche SSD und HDD")
        state=await self.api()
        self.assertTrue(state["events"][0]["complete"])
        job=self.front.sessions[self.sid]["lastJob"]
        response=await self.post("knowledge",action="feedback",job=job,rating=-1,correction="Kürzer")
        self.assertEqual(response.status,200)
        state=await self.api()
        self.assertEqual(state["summary"]["negative"],1)
        self.assertEqual(state["events"][0]["wish"],"Kürzer")
        self.assertEqual(state["summary"]["findings"][0]["kind"],"negative")
        self.assertNotIn(ANSWER,str(state))

    async def test_development_review_only_repeated_signals_during_this_run(self):
        from app.dialog_insights import review
        db=self.front.desk.db
        def read():
            return review(db,int(time.time()),4)
        run=await self.start()
        for _ in range(3):
            await self.chat(answer="")
        self.assertEqual(read(),[])
        await self.api("stop",run=run)
        status=await self.api("start",run=run,duration=7200,code=self.code,review=True,autoText=True)
        for _ in range(2):
            await self.chat(answer="")
        self.assertFalse(read())
        await self.chat(answer="")
        self.assertEqual(read(),[dict(kind="missing",source="text",route="fast",n=3)])
        self.assertEqual(review(db,int(time.time()),1),[])
        self.assertEqual(review(db,int(time.time())+7200,4),[])
        await self.api("stop",run=status["run"])
        self.assertEqual(read(),[])

    def test_p95_nearest_rank_and_independent_median(self):
        from app.dialog_insights import times
        self.assertEqual(times([]),{})
        self.assertEqual(times(range(1,21)),dict(n=20,median=10.5,p95=19))
