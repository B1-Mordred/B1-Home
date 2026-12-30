"""Temporary dialogue learning via the authenticated UI and synthetic local services."""
import time
import unittest
from unittest.mock import patch

import test_speakers as base


QUESTION = "Wie entsteht das Muster am Pruefprisma?"
ANSWER = "Die Musterstreifen entstehen durch Lichtbrechung."
EXAMPLE = "Eine kurze Erklärung mit einem Vergleich hilft."
TABLES = ("dialog_runs", "dialog_events", "dialog_examples", "dialog_pairs")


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

    async def coach(self):
        return (await self.api("start", run="", duration=1800, code=self.code,
                               review=True, coaching=True))["run"]

    def brief(self):
        from app.dialog_coach import report
        return report(self.front.desk.db, int(time.time()), 4)

    async def test_coach_single_case_and_actual_router_result(self):
        from app.dialog_insights import review
        for extra in (dict(coaching=True), dict(coaching=1, review=True)):
            await self.api("start", run="", duration=1800, code=self.code, reject=True, **extra)
        run = await self.coach()
        await self.chat()
        state = await self.api()
        pair, = state["pairs"]
        self.assertEqual((pair["question"], pair["answer"]), (QUESTION, ANSWER))
        fields = dict(run=run, event=pair["event"], issue="reasoning", expected="Auch die Brechzahl erklären.")
        for invalid in (dict(issue="x"), dict(expected=self.code), dict(expected="x"*601), dict(event=True)):
            await self.api("diagnose", reject=True, **(fields | invalid))
        await self.api("diagnose", **fields)
        item, = self.brief()["windows"]
        case, = item["cases"]
        self.assertEqual(case["kind"], "reasoning")
        self.assertEqual(case["untrusted"]["turn"]["expected"], fields["expected"])
        self.assertEqual(case["decision"]["served"], "fast")
        self.assertEqual(case["decision"]["backend"], "chat-default")
        self.assertEqual(item["routes"]["fast"]["duration"]["n"], 1)
        self.assertIn("p95", item["routes"]["fast"]["first"])
        self.assertFalse(review(self.front.desk.db, int(time.time()), 4))
        for marker in (self.sid, run, self.code, self.p):
            self.assertNotIn(marker, str(item))
        self.assertNotIn(QUESTION, await (await self.client.get("/api/status")).text())
        await self.api("forgetPair", run=run, event=pair["event"])
        self.assertNotIn(QUESTION, str(self.brief()))
        self.assertFalse((await self.api())["pairs"])

    async def test_coach_context_corrected_turn_and_stop(self):
        run = await self.coach()
        await self.chat()
        await self.chat("Welche Farbe hat Licht?")
        await self.chat("Nein, ich meinte den Regenbogen.")
        case = self.brief()["windows"][0]["cases"][0]
        self.assertEqual(case["kind"], "correction")
        self.assertEqual(case["untrusted"]["preceding"]["question"], QUESTION)
        self.assertEqual(case["untrusted"]["turn"]["question"], "Welche Farbe hat Licht?")
        self.assertIn("Regenbogen", case["untrusted"]["correction"])
        await self.api("stop", run=run)
        self.assertFalse(self.brief()["windows"])
        new = await self.api("start", run=run, code=self.code, duration=1800, review=True, coaching=True)
        self.assertFalse(new["pairs"])
        self.assertNotIn(QUESTION, str(self.brief()))
        await self.api("erase", run=new["run"], code=self.code)
        self.assertFalse(self.front.desk.db.execute("SELECT 1 FROM dialog_pairs").fetchall())

    async def test_coach_cannot_collect_secrets_or_pasted_content(self):
        await self.coach()
        await self.chat(source="paste")
        await self.chat("Die PIN ist 4862.")
        await self.chat("Welche Farbe hat Licht?", answer="Kurze Antwort. " + self.code)
        self.assertFalse((await self.api())["pairs"])
        self.assertNotIn(self.code, str(self.brief()))

    async def test_coach_does_not_link_a_voice_correction_to_another_input(self):
        await self.settings(voice=True)
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        await self.coach()

        async def say(n, slot, question, answer):
            self.text = question
            self.up.message = {"content": answer}
            headers = dict(self.origin, **{"X-B1-Voice": self.h.serial, "X-B1-Slot": slot})
            res = await self.client.post("/api/voice-command", headers=headers, data=base.block(n))
            self.assertEqual(res.status, 200)
            return (await self.api())["events"][0]

        await say(1, "0", "Wie lange dauert die Fahrt?", None)
        await say(2, "1", "Welche Farbe hat die Schachtel?", "Rot.")
        missing = await say(3, "0", "Korrektur, es sind nur zwei Stationen.", "Eine Minute.")
        self.assertNotIn("previous", missing)
        self.assertNotIn("preceding", missing)
        await say(4, "0", "Welcher Tag ist nach Samstag?", "Sonntag.")
        other = await say(5, "1", "Ich meinte die Farbe des Deckels.", "Blau.")
        self.assertNotIn("previous", other)
        self.assertNotIn("preceding", other)
        valid = await say(6, "1", "Korrektur, ich meinte die Seite.", "Grün.")
        self.assertEqual(valid["previous"], other["id"])
        self.assertEqual(valid["preceding"], other["id"])

    async def correction_outcomes(self, questions):
        await self.settings(voice=True)
        ident = self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        await self.coach()
        opt = self.h.optimizer
        row = opt.record((self.p, ident, "browser/0", ""))
        original = opt.outcome

        def observe(ctx, trace, outcome):
            # Simulate an authorized comparison without starting a second recognizer.
            ctx.comparison = (row, row.learning, opt.version, ("nano",))
            with patch.object(opt, "learned", return_value=row), patch.object(opt, "coaching", return_value=True):
                original(ctx, trace, outcome)

        with patch.object(opt, "outcome", side_effect=observe):
            for i, question in enumerate(questions, 1):
                self.text = question
                self.up.message = {"content": "Rot." if i == 1 else "Blau."}
                self.assertEqual((await self.speak(i)).status, 200)
        self.assertNotIn("Schachtel", str(row.outcomes))
        return [o["correction"] for o in row.outcomes]

    async def test_recognizer_correction_skips_an_intervening_clock_read(self):
        flags = await self.correction_outcomes(("Welche Farbe hat die Schachtel?", "Wie spät ist es?",
                                                "Korrektur, ich meinte den Deckel."))
        self.assertEqual(flags, [True, False, False])

    async def test_undo_never_attributes_a_correction_to_the_deleted_pair(self):
        flags = await self.correction_outcomes(("Welche Farbe hat die Schachtel?", "Wie groß ist die Tasche?",
                                                "Vergiss die letzte Antwort", "Korrektur, ich meinte den Deckel."))
        self.assertEqual(len(flags), 4)
        self.assertFalse(flags[1])
        self.assertNotIn("Tasche", str(self.h.dialog.history))
        self.assertIn("Deckel", str(self.h.dialog.history))

    async def test_withheld_voice_reply_does_not_create_a_coaching_pair(self):
        await self.settings(voice=True)
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        await self.coach()
        self.text = QUESTION
        self.up.message = {"content": "Das Kennwort lautet Platzhalter."}
        result = await (await self.speak()).json()
        self.assertIn("nicht sicher ausgegeben", result["retry"])
        status = await self.api()
        self.assertFalse(status["pairs"])
        self.assertFalse(self.h.dialog.history)
        self.assertNotIn(QUESTION, str(self.brief()))
        self.assertNotIn("Platzhalter", str(self.brief()))
        self.h.last_words.clear()
        self.up.message = {"content": ANSWER}
        await self.speak(2)
        pair, = (await self.api())["pairs"]
        self.assertEqual((pair["question"], pair["answer"]), (QUESTION, ANSWER))

    async def test_coaching_requires_verified_browser_voice_and_voice_memory(self):
        await self.settings(voice=True)
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        await self.coach()
        self.text = QUESTION
        self.up.message = {"content": ANSWER}
        self.assertEqual((await (await self.speak()).json())["answer"], ANSWER)
        state = await self.api()
        pair, = state["pairs"]
        self.assertEqual(pair["question"], QUESTION)
        self.assertEqual(pair["answer"], ANSWER)
        self.assertEqual(state["events"][0]["served"], "fast")
        self.assertIn("recognition", state["events"][0])
        await self.settings(private=True)
        self.assertFalse(self.brief()["windows"])

    async def test_coach_retention_and_epoch(self):
        run = await self.coach()
        dl = self.front.desk.dialog_learning
        for i in range(101):
            turn = dl.begin(self.sid)
            turn.question("Was ist ein Prisma?")
            turn.packet({"text": ANSWER})
            turn.finish("answered")
        state = await self.api()
        self.assertEqual(len(state["pairs"]), 100)
        self.assertEqual(state["count"], 101)
        await self.api("diagnose", run=run, event=state["events"][-1]["id"],
                       issue="facts", expected="Prisma", reject=True)
        self.cap(1)
        self.assertFalse(self.brief()["windows"])
        await self.api("erase", run=run, code=self.code)
        self.assertFalse(dl.db.execute("SELECT 1 FROM dialog_pairs").fetchall())

    async def test_snapshot_is_local_read_only_and_does_not_infer(self):
        from app import common, dialog_runtime
        from test_integration import secret
        with patch.object(common, "key", secret), patch.dict("os.environ", {"B1_BUILD_REVISION": "a"*40}):
            info = await dialog_runtime.snapshot()
        self.assertTrue(info["available"])
        self.assertEqual(info["revision"], "a"*40)
        self.assertEqual({m["name"] for m in info["models"]}, {"fast", "analysis"})
        self.assertFalse(self.up.requests)

    async def test_real_route_snapshot_and_text_stay_in_opted_in_window(self):
        from app import model_control
        await self.coach()
        with patch.object(self.model.manager, "sample", return_value={"free":16000, "cpu":5, "gpu":{"mode":"idle"}}):
            await self.chat()
        data = self.brief()["windows"][0]
        self.assertEqual(data["spotChecks"][0]["untrusted"]["question"], QUESTION)
        self.assertIn("gpu_idle", data["routes"]["fast"]["analysisBlocks"])
        self.assertEqual(data["routes"]["fast"]["served"], {"fast":1})
        with patch.object(model_control, "select", return_value=model_control.Route("coldmodel","dialog","Test",2)):
            await self.chat("Welche Farbe hat die Blume?")
        row = (await self.api())["events"][0]
        self.assertEqual((row["selected"],row["served"]), ("coldmodel","fast"))

    async def test_detailed_window_comparison_and_permission_reset(self):
        run = await self.coach()
        dl = self.front.desk.dialog_learning
        def add(fail):
            for _ in range(6):
                t = dl.begin(self.sid)
                t.question(QUESTION)
                t.packet(dict(route="fast",text="" if fail else ANSWER))
                t.finish("failed" if fail else "answered")
        add(True)
        await self.api("stop", run=run)
        status = await self.api("start", run=run, duration=1800, code=self.code, review=True, coaching=True)
        add(False)
        state = await self.api()
        self.assertEqual(state["comparison"][0]["trend"], "lower")
        self.assertEqual(state["comparison"], self.brief()["windows"][0]["comparison"])
        self.assertEqual(state["currentCount"], 6)
        self.assertEqual(len(state["pairs"]), 6)
        await self.api("stop", run=status["run"])
        await self.api("start", run=status["run"], duration=1800, code=self.code, review=True)
        self.assertFalse(self.brief()["windows"])

    async def test_analysis_is_confirmed_after_the_planner_replaces_headers(self):
        from app import model_control
        await self.coach()
        with patch.object(model_control, "select", return_value=model_control.Route("analysis","dialog","Test",2)):
            await self.chat()
        row = (await self.api())["events"][0]
        self.assertEqual(self.up.requests[-1][0], "strata")
        self.assertEqual((row["selected"],row["served"],row["backend"]), ("analysis","analysis","native-qwen"))

    async def test_voice_fallback_preserves_reason_and_actual_model(self):
        from app import model_control
        await self.settings(voice=True)
        self.register(rights=["context","deep"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        await self.coach()
        self.text = "Analysiere diese Architektur"
        self.up.ready = False
        self.up.message = {"content": ANSWER}
        choice = model_control.Route("analysis","logic","Test",2)
        with patch.object(model_control, "select", return_value=choice):
            self.assertEqual((await (await self.speak()).json())["answer"], ANSWER)
        row = (await self.api())["events"][0]
        self.assertEqual(row["route"],"fallback")
        self.assertEqual(row["fallback"],"unavailable")
        self.assertEqual((row["selected"],row["served"]), ("analysis","fast"))
