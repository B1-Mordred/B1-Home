"""JARVIS 8.0. All signals, models, room grants and web results are local doubles."""
import base64
import json
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_speakers as base
from test_voice_dialog import hits
import test_voice_dialog as voice
from app import authority, character
from app.speakers import dialog, findings, model, profiles, websearch


class Dialogue(base.Rig, unittest.IsolatedAsyncioTestCase):
    talk = voice.ShortWindow.talk
    token = voice.ShortWindow.token

    async def worker(self, op, body):
        if op == "speaker" and len(body) != 96000:
            raise model.ShortSpeech()
        if op == "speaker-follow":
            return dict(model=model.FOLLOW_MODEL, frames=16, vector=base.vector(self.index).tolist())
        return await super().worker(op, body)

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = .001
        self.bypass_signal()
        self.index = self.number = 0

    async def enable(self, rights):
        data = dict(base.fields(), rights=rights)
        self.person = self.h.vault.enroll(self.p, profiles.details(data), base.references())
        await self.arm()

    async def test_offer_questions_stay_in_the_report_when_automatic_research_is_off(self):
        await self.enable(["research", "context", "manualWeb"])
        with patch("app.webreports.report", AsyncMock(return_value=hits())) as search:
            await self.talk("Suche im Internet nach Teleskop")
            cheaper = await self.talk("Welches Angebot ist günstiger?", follow=self.token())
            self.assertIn("240 EUR", cheaper)
            self.assertIn("optik.example", cheaper)
            self.assertIn("35 EUR", await self.talk("Wie viel spare ich?", short=True, follow=self.token()))
            self.assertIn("Versand", await self.talk("Und inklusive Versand?", follow=self.token()))
            self.assertIn("optik.example", await self.talk("Was ist mit dem zweiten Treffer?", follow=self.token()))
            self.assertIn("80 mm", await self.talk("Wie groß ist die Öffnung?", follow=self.token()))
            self.assertIn("240 EUR", await self.talk("Und welchen würdest du persönlich nehmen?", follow=self.token()))
            search.assert_awaited_once_with(self.front, "Teleskop")
            self.assertFalse(self.up.requests)
            self.assertFalse(self.h.dialog.history)

    async def test_auto_web_requires_public_standalone_question_and_full_voice_on_each_input(self):
        await self.enable(["research","autoWeb","context"])
        with patch("app.webreports.report", AsyncMock(return_value=hits())) as fetch:
            await self.talk("Erkläre das vertrauliche Vorhaben Alpha")
            data = {}
            await self.talk("Was kostet ein Teleskop aktuell?", follow=self.token(), ui=data)
            self.assertEqual(data["voiceRoute"], "auto")
            self.assertIn("sources", data)
            fetch.assert_awaited_once_with(self.front, "aktueller Preis Teleskop")
            await self.talk("Wie viel spare ich?", short=True, follow=self.token())
            with self.assertRaises(model.ShortSpeech):
                await self.talk("Was kostet ein Teleskop heute?", short=True, follow=self.token())
            await self.talk("Was kostet das Teleskop aktuell?", device=True)
            await self.talk("Wie teuer ist Teleskop heute?", slot="1")
            await self.talk("Recherchiere Polarlichter", slot="1")
            self.assertEqual(fetch.await_count, 4)
            await self.talk("Was kostet mein Computer derzeit?")
            self.front.research_enabled = False
            self.assertIn("ausgeschaltet", await self.talk("Was kostet ein Fernrohr momentan?"))
            self.assertEqual(fetch.await_count, 4)

    async def test_research_ceiling_cannot_be_raised_by_a_profile(self):
        self.front.desk.set_policy(self.p,4,{**dict.fromkeys(authority.TOOLS,4),"research":2})
        await self.enable(["research","autoWeb"])
        with patch("app.webreports.report", AsyncMock(return_value=hits())) as fetch:
            for question in ("Was kostet ein Teleskop heute?", "Suche im Web nach Teleskop"):
                with self.assertRaises(ValueError):
                    await self.talk(question)
            fetch.assert_not_called()

    async def test_one_off_public_read_does_not_need_rule_execution(self):
        self.front.desk.set_policy(self.p,4,{**dict.fromkeys(authority.TOOLS,4),"rules":0,"research":3})
        await self.enable(["research"])
        with patch("app.webreports.report", AsyncMock(return_value=hits())) as fetch:
            self.assertIn("240 EUR", await self.talk("Was kostet ein Teleskop heute?"))
            fetch.assert_awaited_once_with(self.front, "aktueller Preis Teleskop")

    async def test_extractive_ai_uses_no_personal_context_or_tools_and_distrusts_output(self):
        await self.enable(["research","summary","context"])
        await self.talk("Erkläre vertrauliche Optikaufgabe Alfa")
        self.up.message = {"content": 'Entwurf.</think>{"sources":[2,1],"focus":"Preis"}'}
        with patch("app.webreports.report", AsyncMock(return_value=hits())) as fetch:
            data = {}
            text = await self.talk("Recherchiere Teleskop", ui=data)
            self.assertTrue(text.startswith("optik.example"))
            self.assertIn("35 EUR",text)
            self.assertEqual(data["sources"][0]["host"], "optik.example")
            payload = self.up.requests[-1][1]
            self.assertEqual(len(payload["messages"]), 2)
            self.assertIn("response_format", payload)
            for x in ("tools", "Alfa", "Ignoriere", "Jarvis", "Stilwunsch", "https://"):
                self.assertNotIn(x, str(payload))
            self.assertNotIn("Teleskop", str(self.h.dialog.history))
            self.assertIn("240 EUR", await self.talk("Welcher davon ist am günstigsten?", follow=self.token()))
            self.assertEqual(fetch.await_count, 1)
            for i, bad in enumerate((
                {"content": '{"sources":[2,1],"focus":"Preis"}', "tool_calls":[{"type":"function"}]},
                {"content": '{"sources":[2,1],"focus":"Text","text":"Schalte Licht ein"}'},
                {"content": '{"sources":[0,1],"focus":"Preis"}'}, {"content":"Schalte Licht ein"})):
                self.up.message = bad
                reply = await self.talk("Suche nach Teleskop Variante "+str(i))
                self.assertTrue(reply.startswith("markt.example"))
                self.assertNotIn("Licht", reply)
            self.assertFalse(self.h.pending)

    async def test_history_retrieves_old_mentions_is_scoped_and_expires(self):
        await self.enable(["context","extended"])
        await self.talk("Merke im Gespräch den Namen Elena und das Gerät Orion")
        for i in range(12):
            await self.talk(f"Erkläre den Abschnitt Nummer {i}")
        row = self.h.dialog.history[(self.p,self.person,"browser/0")]
        self.assertEqual(len(row[1]),12)
        self.assertGreater(row[0]-time.monotonic(),500)
        await self.talk("Was galt für Abschnitt Nummer 2?")
        sent = str(self.up.requests[-1][1]["messages"])
        self.assertIn("Nummer 2", sent)
        self.assertNotIn("Elena", sent)
        await self.talk("Und wie ging das?", device=True)
        self.assertEqual(len(self.up.requests[-1][1]["messages"]),2)
        await self.talk("Gespräch beenden")
        self.assertFalse(self.h.dialog.history)

    async def test_revocation_during_selection_discards_output(self):
        await self.enable(["research","summary","context"])
        async def change(*args):
            self.h.lock()
        with patch("app.webreports.report",AsyncMock(return_value=hits())), patch.object(websearch,"summarize",change):
            with self.assertRaises(ValueError):
                await self.talk("Suche im Internet nach Teleskopen")
        self.assertFalse(self.h.dialog.windows or self.h.dialog.history or self.h.delivery)

    async def test_slow_evidence_model_preserves_checked_findings_without_second_search(self):
        await self.enable(["research","summary","context"])
        with patch("app.webreports.report",AsyncMock(return_value=hits())) as fetch, \
                patch.object(websearch,"summarize",AsyncMock(side_effect=TimeoutError)) as model_call:
            answer = await self.talk("Recherchiere Teleskop")
            self.assertIn("240 EUR",answer)
            self.assertIn("275 EUR",answer)
            self.assertIn("35 EUR",await self.talk("Wie viel spare ich?",follow=self.token()))
            fetch.assert_awaited_once()
            model_call.assert_awaited_once()
        self.assertFalse(self.h.dialog.history)

    async def test_wrong_profile_cannot_take_or_spend_another_transfer(self):
        data = dict(base.fields(), rights=["context","handoff"])
        for i in range(2):
            self.h.vault.enroll(self.p, profiles.details(dict(data,name=f"Test{i}")),base.references(i))
        await self.arm()
        await self.talk("Erkläre die Komponenten von Rigel")
        await self.talk("Nimm das Gespräch mit")
        self.proof = base.measure(1)
        self.assertIn("Keine offene",await self.talk("Gespräch fortsetzen",device=True))
        self.assertEqual(len(self.h.dialog.transfers),1)
        self.proof = base.measure(0)
        self.assertIn("übernommen",await self.talk("Setze das Gespräch hier fort",device=True))
        self.assertFalse(self.h.dialog.transfers)

    async def test_empty_and_rejected_model_messages_do_not_reach_memory(self):
        await self.enable(["context","deep"])
        self.front.cache = (float("inf"), dict(quality=True))
        # Fix both independent load samples, including the actual router's admission gate.
        with patch.object(self.front.governor,"view",return_value={"analysis":48000, "gpu":{}}), \
             patch.object(self.model.manager,"sample",return_value={"free":16000,"cpu":5,"gpu":{}}):
            for i, message in enumerate((
                {"content":"Interner Entwurf.</think>"}, {"content":"Passwort geheim"},
                {"content":"OK", "tool_calls":[{"type":"function"}]},
                {"content":"OK", "function_call":{"name":"light"}})):
                # Exercise every invalid response on Strata independently of cooldown.
                self.model.manager.blocked.clear()
                self.up.message = message
                with self.assertRaises(ValueError):
                    await self.talk(f"Analysiere Variante {i}")
        self.assertEqual([r[0] for r in self.up.requests],["strata"]*4)
        self.assertFalse(self.h.dialog.windows or self.h.dialog.history or self.h.pending)

    async def test_missing_gpu_meter_never_overrides_an_analysis_block(self):
        await self.enable(["context","deep"])
        self.front.cache = (float("inf"), dict(quality=True))
        with patch.object(self.front.governor,"view",return_value={"analysis":48000, "gpu":{}}):
            self.model.manager.pause("analysis")
            await self.talk("Analysiere Variante eins")
            self.model.manager.blocked.clear()
            self.model.manager.review_due.add("analysis")
            await self.talk("Analysiere Variante zwei")
        self.assertEqual([r[0] for r in self.up.requests],["fast","fast"])

    async def test_short_turns_repeat_correct_pause_and_change_topic(self):
        await self.enable(["context","extended","expression"])
        self.up.message = {"content":"Entwurf.</think>Der Mond."}
        await self.talk("Welcher Himmelskörper begleitet die Erde?")
        self.assertEqual(await self.talk("Noch einmal", follow=self.token(), short=True), "Der Mond.")
        self.assertEqual(len(self.up.requests),1)
        self.up.message = {"content":"Die Venus."}
        await self.talk("Nein, ich meinte den Abendstern", follow=self.token())
        self.assertNotIn("Der Mond.", str(self.up.requests[-1]))
        self.assertNotIn("Der Mond.", str(self.h.dialog.history))
        await self.talk("Warum?", follow=self.token(), short=True)
        self.assertIn("Die Venus.", str(self.up.requests[-1]))
        self.assertEqual(await self.talk("Stopp", follow=self.token(), short=True),"")
        self.assertFalse(self.token())
        await self.talk("Anderes Thema, wie funktioniert ein Dynamo?")
        self.assertEqual(len(self.up.requests[-1][1]["messages"]),2)
        self.assertNotIn("Abendstern", str(self.h.dialog.history))

    async def test_two_ended_single_use_handoff_requires_new_identity(self):
        grants = ["context","handoff"]
        await self.enable(grants)
        await self.talk("Erkläre die Konstruktion Orion")
        await self.talk("Gespräch mitnehmen",follow=self.token())
        self.assertTrue(self.h.dialog.transfers)
        self.assertFalse(await self.talk("Gespräch fortsetzen",device=True,follow="invalid"))
        self.assertIn("übernommen", await self.talk("Gespräch hier fortsetzen",device=True))
        self.assertFalse(self.h.dialog.transfers)
        await self.talk("Wie groß ist es?",device=True,follow=self.h.dialog.token("device"))
        self.assertIn("Orion", str(self.up.requests[-1]))
        await self.talk("Wie geht es weiter?")
        self.assertNotIn("Orion", str(self.up.requests[-1]))
        self.assertIn("Keine offene", await self.talk("Setze das Gespräch hier fort"))

    async def test_denied_and_expired_handoff_never_reveal_the_origin(self):
        await self.enable(["context","handoff"])
        await self.talk("Erkläre Vega")
        await self.talk("Gespräch mitnehmen")
        self.h.sources.remove("browser")
        with self.assertRaises(ValueError):
            await self.talk("Gespräch fortsetzen",device=True)
        who = self.p,self.person
        self.h.dialog.transfers[who] = (0,*self.h.dialog.transfers[who][1:])
        self.h.expire()
        self.assertFalse(self.h.dialog.transfers)
        await self.talk("Und dann?",device=True)
        self.assertNotIn("Vega",str(self.up.requests[-1]))
        self.h.lock()
        self.assertFalse(self.h.dialog.history)

    async def test_tool_free_short_and_detailed_voice_with_plan_two(self):
        self.front.desk.set_policy(self.p,4,{"plan":2,"speakers":4})
        await self.enable(["context","deep"])
        self.front.cache=(float("inf"),dict(quality=True))
        self.qualified_selection()
        self.up.message={"content":"Eine klare Antwort."}
        with patch.object(self.front.governor,"view",return_value={"analysis":48000,"gpu":{"mode":"ready"}}):
            for question,tokens in (("Wie entsteht ein Regenbogen?",160),("Erkläre ausführlich die Optik.",260)):
                await self.talk(question)
                engine,payload=self.up.requests[-1]
                self.assertEqual((engine,payload["max_tokens"]),("strata",tokens))
                self.assertEqual([m["role"] for m in payload["messages"]],["system","user"])
                self.assertFalse({"tools","tool_choice","response_format"} & payload.keys())
        self.assertEqual(self.front.desk.policy.limit(self.p,"plan"),2)

    async def test_plan_two_cannot_replace_the_personal_voice_grant(self):
        self.front.desk.set_policy(self.p,4,{"plan":2,"speakers":4})
        await self.enable(["context"])
        self.front.cache=(float("inf"),dict(quality=True))
        self.qualified_selection()
        with patch.object(self.front.governor,"view",return_value={"analysis":48000,"gpu":{"mode":"ready"}}):
            await self.talk("Erkläre ausführlich die Optik.")
            await self.talk("Wie entsteht ein Regenbogen?")
        self.assertEqual([name for name,_ in self.up.requests],["fast","fast"])

    async def test_level_two_can_explicitly_grant_local_voice_only(self):
        data=dict(base.fields(),level=2,rights=["deep"])
        self.person=self.h.vault.enroll(self.p,profiles.details(data),base.references())
        self.cap(2)
        await self.arm()
        self.front.cache=(float("inf"),dict(quality=True))
        self.qualified_selection()
        with patch.object(self.front.governor,"view",return_value={"analysis":48000,"gpu":{"mode":"ready"}}):
            await self.talk("Analysiere den Verlauf des Mondes")
        self.assertEqual(self.up.requests[-1][0],"strata")
        self.assertNotIn("tools",self.up.requests[-1][1])
        _,old=profiles._legacy("family",{"browser":2},{"browser":["deep"]})
        self.assertNotIn("deep",old["rights"])

    async def test_sleeping_analysis_is_visible_without_starting_it(self):
        await self.enable(["context", "deep"])
        self.front.cache = (float("inf"), dict(quality=True))
        self.up.message = {"content": "Der Mond reflektiert Sonnenlicht."}
        ui = {}
        with patch.object(self.front.governor, "view", return_value={"analysis":48000, "gpu":{"mode":"idle"}}):
            reply = await self.talk("Analysiere den Verlauf des Mondes", ui=ui)
        self.assertEqual(reply, self.up.message["content"])
        self.assertEqual([x[0] for x in self.up.requests], ["fast"])
        self.assertEqual(ui["voiceRoute"], "fast")
        self.assertIs(ui["analysisIdle"], True)

    async def test_local_model_routing_has_no_agent_or_tool_transport(self):
        await self.enable(["context","deep"])
        self.front.cache = (float("inf"),dict(quality=True))
        self.up.message = {"content":"Entwurf.</think>Gut."}
        with patch.object(self.front.governor,"view",return_value={"analysis":48000, "gpu":{}}), \
             patch.object(self.model.manager,"sample",return_value={"free":16000,"cpu":5,"gpu":{}}):
            quick = {}
            await self.talk("Erzähl mir etwas über Orion", ui=quick)
            self.assertEqual(quick["voiceRoute"], "fast")
            self.assertNotIn("analysisIdle", quick)
            self.assertEqual(self.up.requests[-1][0],"fast")
            ui = {}
            self.assertEqual(await self.talk("Analysiere diese Architektur",ui=ui),"Gut.")
            self.assertEqual(ui["voiceRoute"],"deep")
            role, payload = self.up.requests[-1]
            self.assertEqual(role,"strata")
            self.assertEqual([x["role"] for x in payload["messages"]], ["system","user"])
            self.assertIn("Orion",str(payload["messages"]))
            self.assertNotIn("tools",payload)
            self.up.ready = False
            await self.talk("Analysiere den Schaltplan",ui=ui)
            self.assertEqual(self.up.requests[-1][0],"fast")
            self.assertEqual(ui["voiceRoute"],"fallback")
        with patch.object(self.front.governor,"view",return_value={"analysis":16000, "gpu":{}}):
            self.up.ready = True
            await self.talk("Analysiere den Stromkreis")
            self.assertEqual(self.up.requests[-1][0],"fast")

    async def test_delivery_is_scoped_and_quality_does_not_store_content(self):
        await self.enable(["context","expression"])
        self.up.message = {"content":"Hier ist die Erklärung."}
        saved = json.dumps(self.front.character.data)
        reply = await self.talk("Erkläre den Notfall im Beispiel Orion")
        self.assertNotIn(character.HEADER,self.h.speech_headers("device",reply))
        headers = self.h.speech_headers("browser/0",reply)
        self.assertLess(json.loads(headers[character.HEADER])["speed"],100)
        self.assertNotIn(character.HEADER,self.h.speech_headers("browser/0",reply))
        self.assertEqual(json.dumps(self.front.character.data),saved)
        self.up.message = {"content":"Entwurf.</think>"}
        self.text = "Und was bedeutet das?"
        res = await self.speak(24)
        self.assertEqual((await res.json())["answer"],"")
        state = await (await self.control("list")).json()
        q = state["quality"]
        self.assertEqual(q["answered"],1)
        self.assertEqual(q["counts"]["empty"],1)
        self.assertIsNotNone(q["p95"])
        self.assertNotIn("Orion", str(self.h.quality.rows))
        self.assertNotIn(self.person, str(q))
        self.assertEqual(self.h.quality.report("Anderes")["total"],0)
        for _ in range(125):
            self.h.quality.add(self.p,time.monotonic()-9,"answered","fallback")
        self.assertEqual(len(self.h.quality.rows[self.p]),120)
        self.assertTrue(self.h.quality.report(self.p)["hints"])

    async def test_room_continues_after_full_proof_and_cannot_dispatch_tools(self):
        rights = ["context","handoff","research"]
        data = dict(base.fields(), rights=rights)
        self.h.vault.enroll(self.p, profiles.details(data), base.references())
        await self.arm("browser","term/labor")
        await self.talk("Erkläre das Teleskop Orion")
        await self.talk("Gespräch mitnehmen")
        t = self.front.desk.world.displays
        r = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")
        self.startpatch(patch.object(t,"access",return_value=(view,None)))

        async def speak(text):
            self.number += 1
            self.text = text
            return await t.speak(r, base64.b64encode(base.block(self.number)).decode(),output=False)

        self.assertIn("übernommen",(await speak("Gespräch hier fortsetzen"))["text"])
        self.assertEqual((await speak("Wie ist es aufgebaut?"))["text"],"OK")
        self.assertIn("Orion", str(self.up.requests[-1]))
        with self.assertRaises(ValueError):
            await speak("Stelle einen Timer auf fünf Minuten")
        self.assertFalse(self.h.timers)
        with patch("app.webreports.report", AsyncMock(return_value=hits())) as fetch:
            await speak("Suche nach Teleskop")
            self.assertIn("240 EUR",(await speak("Welches Angebot ist günstiger?"))["text"])
            self.assertEqual(fetch.await_count,1)
            self.assertIn("240 EUR",(await speak("Was kostet ein Teleskop heute?"))["text"])
            self.assertEqual(fetch.await_count,2)
            fetch.assert_awaited_with(self.front,"aktueller Preis Teleskop")
        self.assertEqual(self.started.count("speaker"),8)
        t.release_wake(r)
        self.assertFalse(self.h.dialog.room_reports)
        with self.assertRaises(ValueError):
            await speak("Wie groß ist der Spiegel?")


class Facts(unittest.TestCase):
    def test_auto_is_narrow_and_never_uses_credentials(self):
        self.assertEqual(websearch.automatic("Welche Version von FreeCAD ist aktuell?"),"aktuelle Version FreeCAD")
        self.assertEqual(websearch.automatic("Wie wird das Wetter morgen in München?"),"Wetter morgen München")
        for text in ("Wie ist das Wetter?", "Was kostet mein Router aktuell?", "Was kostet 127.0.0.1 heute?",
                     "Welche Version von Passwort ist aktuell?", "Wetter heute in Bahnhofstraße 2",
                     "Aktuelle Nachrichten zu unserer Firma", "Was kostet es aktuell?", "Was kostet B1-Home heute?"):
            with self.subTest(text=text):
                self.assertFalse(websearch.automatic(text))

    def test_no_unsafe_comparison_and_no_invented_price(self):
        r = websearch.evaluate("Teleskop",hits())
        for text in ("Teleskop ab 100 EUR", "Teleskop 190 EUR oder 245 EUR", "Teleskop 329 USD",
                     "Teleskop 2.240 EUR", "Teleskop 20 EUR pro Monat"):
            r["sources"][0]["excerpt"] = text
            self.assertIn("fehlen",findings.answer(r,"cheaper"))
        r["sources"][0]["excerpt"] = "Preis 250,55 Euro"
        self.assertIn("10,55 EUR",findings.answer(r,"saving"))
        self.assertIn("Treffer",findings.answer(r,"row8"))
        for row,v in zip(r["sources"],["2.1.0", "2.0.4"],strict=True):
            row["values"]["Version"]=[v]
        self.assertIn("2.1.0", findings.answer(r, "version"))
        self.assertIn("weichen", findings.conclusion(r["sources"],"Version"))
        self.assertNotIn("Lieferbar", findings.conclusion(r["sources"],"Produkt"))

    def test_new_rights_require_explicit_dependencies_and_levels(self):
        for cap, rights in ((2,["research","autoWeb"]),(4,["offline1","research"]),
                            (4,["research","autoWeb","manualWeb"]),(4,["manualWeb"]),
                            (4,["extended"]),(1,["deep"]),(2,["semantic"]),(4,["handoff"]),(4,["summary"])):
            with self.subTest(rights=rights), self.assertRaises(ValueError):
                profiles.details(dict(base.fields(),level=cap,rights=rights))
        pairs=[("Die Person ist Elena.","Das Gerät heißt Orion.")] + [(str(i),"a"*480) for i in range(12)]
        self.assertIn(pairs[0],dialog.select(pairs,"Wofür benutzt Elena den Orion?"))
        self.assertIn(pairs[-1],dialog.select(pairs,"Wofür benutzt Elena den Orion?"))
