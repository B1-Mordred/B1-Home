"""Reproducible dialogues without a microphone, internet access or a model download."""
import asyncio
import base64
import re
import time
import numpy as np
from app import character, research, webreports
from app.speakers import capabilities, diagnostics, model, profiles, quality
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis80 as v8
from app.speakers import semantic, targets, websearch


def confirmation_phrase(case, answer, label):
    case.assertIn("Vorschlag", answer)
    case.assertIn(label, answer)
    phrases = re.findall(r"„(Bestätige Ziel \w+ \w+)“", answer)
    case.assertEqual(len(phrases), 1, answer)
    return phrases[0]


async def check_target_confirmation(case, send, pending):
    """Run the same one-use contract through a full speech turn or an authenticated chat."""
    with patch.object(semantic, "choose", return_value="calendar") as choose, \
            patch("app.speakers.dialog.local_read", return_value="Termin Prüfstand") as read, \
            patch.object(targets, "time") as clock:
        for response in ("Nein", "Bestätige Ziel Falsch Falsch", "expired", "confirm"):
            with case.subTest(response=response):
                start = time.monotonic()
                clock.monotonic.return_value = start
                answer = await send("Wie voll ist mein Tag morgen?")
                phrase = confirmation_phrase(case, answer, "Kalender")
                case.assertEqual(pending().until, start + 60)
                read.assert_not_called()
                clock.monotonic.return_value = start + (60 if response == "expired" else 59)
                reply = await send(phrase if response in ("confirm", "expired") else response)
                case.assertIsNone(pending())
                if response == "confirm":
                    case.assertIn("Termin Prüfstand", reply)
                    read.assert_called_once()
                else:
                    case.assertNotIn("Termin Prüfstand", reply)
                    read.assert_not_called()
                read.reset_mock()
                case.assertNotIn("Termin Prüfstand", await send(phrase))
                read.assert_not_called()
        case.assertEqual(choose.await_count, 4)
        case.assertFalse(case.up.requests)


def offers():
    return dict(sources=[dict(title="Teleskop", url=f"https://{host}.example/shop",
        excerpt=f"Das Teleskop kostet {price} EUR.") for host, price in
        (("a", 275), ("b", 240), ("c", 320))])


class Comparisons(unittest.TestCase):
    def setUp(self):
        self.report = websearch.evaluate("Teleskop", offers())

    def ask(self, text):
        ref = websearch.follow_up(text, self.report)
        self.assertTrue(ref, text)
        return websearch.spoken(self.report, ref)

    def test_exact_references_and_missing_baseline(self):
        self.assertIn("welchem", self.ask("Wie viel spare ich beim zweiten Angebot?").lower())
        self.assertIn("35 EUR", self.ask("Gegenüber dem ersten."))
        self.assertIn("35 EUR", self.ask("Vergleiche das erste mit dem zweiten Angebot"))
        self.assertIn("35 EUR", self.ask("Und wie viel spare ich?"))
        self.assertIn("80 EUR", self.ask("Wie viel günstiger ist das zweite gegenüber dem dritten?"))
        self.assertIn("45 EUR", self.ask("Wie viel spare ich beim ersten Angebot gegenüber dem dritten?"))
        self.assertIn("Treffer", self.ask("Vergleiche das erste mit dem vierten"))

    def test_shipping_label_belongs_to_following_price(self):
        first,second=self.report["sources"][:2]
        second["excerpt"]="Teleskop 240 EUR. Versand 7 EUR."
        for sep in (" ",", ",". "):
            for label in ("Versandkosten: ","Versandkosten ","Versand kostet ","Versand="):
                with self.subTest(sep=sep,label=label):
                    first["excerpt"]=f"Teleskop Preis: 275 EUR{sep}{label}10 EUR."
                    self.assertIn("Angebot 2 ist 35 EUR günstiger",self.ask("Vergleiche das erste mit dem zweiten Angebot"))
                    self.assertIn("Angebot 2 ist 38 EUR günstiger",self.ask("Auch mit Versand?"))
        for desc,expected in (("Versandkosten: 0 EUR.","28"),("10 EUR Versandkosten.","38")):
            first["excerpt"]="275 EUR. "+desc
            self.assertIn(f"Angebot 2 ist {expected} EUR günstiger",self.ask("Auch mit Versand?"))
        first["excerpt"]="275 EUR Versandkosten: 10 EUR und 5 EUR Versand."
        self.assertNotIn("günstiger",self.ask("Auch mit Versand?"))

    def test_shipping_and_ambiguity(self):
        self.ask("Vergleiche das erste mit dem zweiten Angebot")
        self.assertIn("Versand", self.ask("Und wenn ich den Versand einrechne?"))
        self.report["sources"][0]["excerpt"] += " Versandkostenfrei."
        self.report["sources"][1]["excerpt"] += " Versand 7 EUR."
        self.assertIn("28 EUR", self.ask("Auch mit Versand?"))
        self.report["sources"][1]["excerpt"] += " Oder 199 EUR mit Vertrag."
        self.assertNotIn("28 EUR", self.ask("Und inklusive Versand?"))

    def test_current_facts_variations_are_public_and_standalone(self):
        for text in ("Regnet es morgen in München?", "Wird es morgen in München regnen?"):
            self.assertEqual(websearch.automatic(text), "Regen morgen München")
        self.assertEqual(websearch.automatic("Welche FreeCAD-Version ist gerade aktuell?"),
                         "aktuelle Version FreeCAD")
        for text in ("Regnet es morgen bei mir?", "Wird es morgen in meiner Straße regnen?",
                     "Regnet es morgen in B1-Home?", "Regnet es morgen in München und hier?"):
            self.assertFalse(websearch.automatic(text))


class Verified(v8.base.Rig, unittest.IsolatedAsyncioTestCase):
    talk = v8.Dialogue.talk
    token = v8.Dialogue.token
    enable = v8.Dialogue.enable

    async def worker(self, op, body):
        if op == "speaker" and len(body) != 96000:
            raise v8.model.ShortSpeech()
        if op == "speaker-follow":
            return dict(model=v8.model.FOLLOW_MODEL, frames=16, vector=v8.base.vector(self.index).tolist())
        return await super().worker(op, body)

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = .001
        self.bypass_signal()
        self.index = self.number = 0

    async def test_report_context_is_kept_for_short_ellipses(self):
        await self.enable(["research", "context", "manualWeb"])
        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            await self.talk("Recherchiere Teleskop")
            self.assertIn("35 EUR", await self.talk("Vergleiche das erste mit dem zweiten Angebot", follow=self.token()))
            self.assertIn("35 EUR", await self.talk("Wie viel spare ich?", short=True, follow=self.token()))
            self.assertIn("Versand", await self.talk("Und wenn ich den Versand einrechne?", follow=self.token()))
        fetch.assert_awaited_once()
        self.assertFalse(self.up.requests or self.h.dialog.history)

    async def test_source_questions_bypass_model_and_network(self):
        await self.enable(["research","autoWeb","context","calendar","tasks","files"])
        self.front.cache = (float("inf"), dict(search=True))
        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            for q in ("Hast du Internetzugriff?", "Kannst du im Internet recherchieren?",
                      "Auf welche Informationsquellen hast du Zugriff?", "Welche Tools kannst du nutzen?"):
                answer = await self.talk(q)
                self.assertIn("öffentliche Quellen", answer)
                self.assertIn("Kalender", answer)
                self.assertIn("Automatische Suche", answer)
            self.assertFalse(self.up.requests or fetch.called or self.h.dialog.history)
            self.up.message = {"content":"Leider habe ich keinen Zugriff auf das Internet."}
            self.assertIn("öffentliche Quellen", await self.talk("Was weißt du denn eigentlich?"))
            self.assertIn("275 EUR", await self.talk("Kannst du bitte mal im Internet nachsehen, Teleskop?"))
            fetch.assert_awaited_once_with(self.front, "Teleskop")
            self.assertIn("Belege",await self.talk("Bist du online?"))
            self.front.research_enabled = False
            self.assertIn("ausgeschaltet", await self.talk("Hast du Zugang zum Internet?"))
            self.assertEqual(fetch.await_count, 1)

    async def test_typed_recovery_defaults_on_for_isolated_public_input_and_respects_opt_out(self):
        async def consent(enabled):
            return await self.post("desk", action="autoResearch", project=self.p, enabled=enabled)

        async def chat(prompt, **kwargs):
            return await (await self.post("chat", prompt=prompt, **kwargs)).text()

        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            self.up.answer = ["Ich weiß es nicht."]
            await chat("Was kostet ein Teleskop?")
            fetch.assert_awaited_once_with(self.front, "Was kostet ein Teleskop")
            fetch.reset_mock()
            self.cap(3)
            self.assertEqual((await consent(True)).status, 200)
            self.cap(4)
            self.assertEqual((await consent(True)).status, 200)
            await chat("Was ist mein persönliches Projekt?")
            await chat("Was kostet ein Teleskop?", mode="fast")
            fetch.assert_not_called()
            session = self.front.sessions[self.sid]
            self.up.answer = ["Entwurf.</thi", "nk>Ich habe dazu keine Informationen."]
            reply = await chat("Was kostet ein Teleskop?")
            self.assertIn("275 EUR", reply)
            self.assertNotIn("Entwurf", reply)
            self.assertNotIn("Informationen", reply)
            self.assertNotIn("275 EUR", str(session["history"]))
            fetch.assert_awaited_once_with(self.front, "Was kostet ein Teleskop")
            await chat("Was kostet ein Teleskop?", source="paste")
            self.assertEqual((await consent(False)).status, 200)
            await self.post("reset")
            await chat("Was kostet ein Teleskop?")
            self.assertEqual(fetch.await_count, 1)

    async def test_no_provider_distinct_from_no_matching_documents(self):
        with patch.object(research, "discover", AsyncMock(side_effect=TimeoutError)):
            with self.assertRaises(OSError):
                await research.explore(None, "Wie funktioniert ein Teleskop", "")
        with patch.object(research, "discover", AsyncMock(return_value=("Wikipedia DE", []))) as discover:
            self.assertFalse((await research.explore(None, "Wie funktioniert ein Teleskop", ""))["sources"])
            self.assertNotIn("Preis", str(discover.await_args_list))

    async def test_web_access_follows_speaker_but_follow_token_is_stream_bound(self):
        await self.enable(["research","context","autoWeb"])
        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            for i, (mic, slot) in enumerate((("a"*64, "1"), ("b"*64, "0"), ("", "0"))):
                await self.talk(f"Suche im Web nach Teleskop {i}", mic=mic, slot=slot)
            self.assertIn("öffentliche Quellen",await self.talk("Hast du Internetzugang?",mic="b"*64))
            self.assertEqual((await self.control("microphones", mapping={"1":"b"*64})).status,403)
            await self.talk("Suche im Web nach Teleskop",mic="b"*64,slot="1")
            self.assertFalse(await self.talk("Welche Quellen?",mic="c"*64,slot="1",
                                             follow=self.h.dialog.token("browser/1")))
            self.assertEqual(fetch.await_count,4)

    async def test_shipping_without_an_extra_confirmation_only_with_fresh_full_proof(self):
        await self.enable(["research","context"])
        updated = offers()
        updated["sources"][0]["excerpt"] += " Versandkostenfrei."
        updated["sources"][1]["excerpt"] += " Versand 7 EUR."
        with patch("app.webreports.report", AsyncMock(side_effect=[offers(), updated])) as fetch:
            await self.talk("Suche im Internet nach Teleskop")
            await self.talk("Welches Angebot ist günstiger?",follow=self.token())
            self.assertIn("vollständige",await self.talk("Auch mit Versand?",follow=self.token(),short=True))
            self.assertEqual(fetch.await_count,1)
            answer = await self.talk("Und inklusive Versand?",follow=self.token())
            self.assertIn("28 EUR",answer)
            self.assertEqual(fetch.await_count,2)
            fetch.assert_awaited_with(self.front,"Teleskop Versandkosten")
            self.assertFalse(self.h.dialog.history)

    async def test_semantic_shipping_cannot_trigger_another_search(self):
        self.qualified_selection()
        await self.enable(["semantic", "context", "research"])
        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            await self.talk("Suche im Internet nach Teleskop")
            comparison = await self.talk("Vergleiche das erste mit dem zweiten Angebot", follow=self.token())
            self.assertIn("35 EUR", comparison)
            self.up.message = {"content":'{"intent":"shipping"}'}
            answer = await self.talk("Wo bleibt am meisten Geld im Portemonnaie?", follow=self.token())
            self.assertIn("Versandkosten sind unklar", answer)
            fetch.assert_awaited_once_with(self.front, "Teleskop")

    async def test_cancel_search_before_it_replies_and_no_reuse(self):
        await self.enable(["research","context"])
        started = asyncio.Event()
        async def hold(*args):
            started.set()
            await asyncio.sleep(4)
            return offers()
        turn = "e"*32
        with patch("app.webreports.report",hold):
            job = asyncio.create_task(self.talk("Recherchiere Teleskop",turn=turn))
            await asyncio.wait_for(started.wait(), 2)
            self.assertFalse(self.h.cancel("other",turn))
            self.assertFalse(self.h.cancel(self.sid,"f"*32))
            self.assertTrue((await (await self.control("cancelTurn", turn=turn)).json())["cancelled"])
            self.assertFalse(await asyncio.wait_for(job,1))
            self.assertFalse(self.h.cancel(self.sid,turn))
        self.assertFalse(self.h.busy or self.h.dialog.windows or self.h.dialog.history or self.h.delivery)
        self.assertEqual(self.h.quality.report(self.p)["counts"]["cancelled"],1)

    async def test_spoken_interruption_rechecks_identity_and_never_dispatches_a_command(self):
        await self.enable(["research","context","duplex"])
        started = asyncio.Event()
        async def hold(*args):
            started.set()
            await asyncio.sleep(4)
            return offers()
        turn = "9"*32
        headers = {**self.origin,"X-B1-Turn":turn,"X-B1-Interrupt":"1","X-B1-Input":"a"*64,
                   "X-B1-Slot":"0","X-B1-Voice":self.h.serial}
        async def interrupt(i):
            response = await self.client.post("/api/voice-command", data=v8.base.block(i), headers=headers)
            return (await response.json())["cancelled"]
        with patch("app.webreports.report",hold):
            job = asyncio.create_task(self.talk("Recherchiere Teleskop",turn=turn))
            await asyncio.wait_for(started.wait(),2)
            self.text = "Stoppe die Suche"
            self.proof = v8.base.measure(1)
            self.assertFalse(await interrupt(6))
            self.proof = v8.base.measure(0)
            self.text = "Stelle einen Timer auf fünf Minuten"
            self.assertFalse(await interrupt(7))
            self.assertFalse(self.h.timers)
            self.text = "Stoppe die Suche"
            self.assertTrue(await interrupt(8))
            self.assertFalse(await asyncio.wait_for(job,1))
            self.assertFalse(self.h.inflight or self.h.dialog.windows)

    async def test_common_calendar_and_task_questions_do_not_depend_on_model_selection(self):
        await self.enable(["semantic","tasks","calendar","context","research","autoWeb"])
        self.up.message = {"content":'{"intent":"chat"}'}
        with patch("app.webreports.report",AsyncMock()) as fetch:
            for prompt in ("Was steht bei mir heute an?", "Was steht morgen bei mir an?", "Was habe ich heute vor?"):
                self.assertIn("Kein Termin", await self.talk(prompt))
            for prompt in ("Was muss ich noch erledigen?", "Was habe ich noch zu tun?", "Meine To-dos"):
                self.assertIn("Keine offenen", await self.talk(prompt))
            self.assertFalse(self.up.requests or fetch.called or self.h.dialog.history)

    async def test_clear_local_read_without_permission_is_never_public(self):
        await self.enable(["semantic","research","autoWeb"])
        with patch("app.webreports.report", AsyncMock()) as fetch:
            for prompt in ("Was steht bei mir heute an?", "Was muss ich noch erledigen?"):
                with self.assertRaisesRegex(ValueError, "Lesefreigabe"):
                    await self.talk(prompt)
            self.assertFalse(self.up.requests or fetch.called)

    async def test_ordinary_questions_do_not_become_web_prompts_or_stale_offer_references(self):
        await self.enable(["semantic", "research", "context"])
        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            await self.talk("Recherchiere Teleskop")
            self.up.message = {"content":"Zwei plus zwei ergibt vier."}
            with patch("app.speakers.semantic.select", AsyncMock(return_value="askWeb")) as select:
                self.assertIn("vier",await self.talk("Was ist zwei plus zwei?",follow=self.token()))
                select.assert_not_called()
            fetch.assert_awaited_once()
            self.assertNotIn("275 EUR",str(self.up.requests))

    async def test_semantic_selection_only_from_allowed_reads(self):
        self.qualified_selection()
        await self.enable(["semantic","tasks","calendar","context","research"])
        with patch("app.webreports.report",AsyncMock()) as fetch:
            self.up.message = {"content":'Entwurf.</think>{"intent":"calendar"}'}
            answer = await self.talk("Was steht bei mir morgen alles an?")
            phrase = confirmation_phrase(self, answer, "Kalender")
            payload = self.up.requests[-1][1]
            self.assertEqual(payload["response_format"]["schema"]["properties"]["intent"]["enum"],
                             ["chat","calendar"])
            self.assertIn("Kein Termin", await self.talk(phrase))
            self.up.message = {"content":'{"intent":"tasks"}'}
            answer = await self.talk("Weißt du, was muss ich noch erledigen?")
            phrase = confirmation_phrase(self, answer, "Aufgaben")
            self.h.last_words.clear()  # The two random phrases can coincide.
            self.assertIn("Keine offenen", await self.talk(phrase))
            self.up.message = {"content":'{"intent":"askWeb"}'}
            self.assertIn("Suche im Web",await self.talk("Wie steht es jetzt um den Spielstand?"))
            self.up.message = {"content":'{"intent":"light","arg":"on"}'}
            with patch("app.speakers.commands.conversation", AsyncMock(return_value="Keine Aktion.")):
                self.assertEqual(await self.talk("Weißt du, ob heute Meetings anstehen?"),"Keine Aktion.")
            self.assertFalse(self.h.pending or self.h.timers)
            fetch.assert_not_called()

    async def test_voice_target_requires_fresh_one_use_confirmation(self):
        self.qualified_selection()
        await self.enable(["semantic", "calendar", "context"])

        async def speak(text):
            # Test consent independently of short-term speech deduplication.
            self.h.last_words.clear()
            return await self.talk(text)

        await check_target_confirmation(self, speak, lambda: next(iter(self.h.dialog.targets.values()), None))

    async def test_proposal_and_decline_are_neutral_for_existing_learning(self):
        self.qualified_selection()
        await self.enable(["semantic","calendar","context"])
        desk=self.front.desk
        with patch.object(semantic,"choose",return_value="calendar"), \
                patch("app.speakers.dialog.local_read",return_value="Termin Prüfstand"):
            self.assertTrue(desk.assistance.available(self.p))
            for confirm in (False,True):
                self.h.last_words.clear()
                proposal=await self.talk("Wie voll ist mein Tag morgen?")
                phrase=confirmation_phrase(self,proposal,"Kalender")
                self.assertFalse(desk.assistance.scores.get(self.p))
                await self.talk(phrase if confirm else "Nein")
                results=list(desk.assistance.scores.get(self.p,()))
                self.assertEqual(results,[(self.person,"calendar",True)] if confirm else [])
            self.assertFalse(desk.assistance.suggestions(self.p))

    async def test_voice_target_cannot_be_confirmed_by_another_speaker(self):
        self.qualified_selection()
        rights = ["semantic", "tasks", "context"]
        second = dict(v8.base.fields(), name="Zweite Stimme", rights=rights)
        self.h.vault.enroll(self.p, profiles.details(second), v8.base.references(1))
        await self.enable(rights)
        with patch.object(semantic, "choose", return_value="tasks"), patch("app.speakers.dialog.local_read") as read:
            answer = await self.talk("Weißt du, was muss ich noch erledigen?")
            phrase = confirmation_phrase(self, answer, "Aufgaben")
            self.proof = v8.base.measure(1)
            await self.talk(phrase)
            read.assert_not_called()
            self.assertFalse(self.up.requests)

    async def test_semantic_report_selection_has_no_tool_or_text_transport(self):
        self.qualified_selection()
        await self.enable(["semantic","context","research"])
        with patch("app.webreports.report", AsyncMock(return_value=offers())) as fetch:
            await self.talk("Suche nach Teleskop")
            self.up.message = {"content":'{"intent":"cheaper"}'}
            result = await self.talk("Wo bleibt am meisten Geld im Portemonnaie?",follow=self.token())
            self.assertIn("240 EUR", result)
            fetch.assert_awaited_once()
            self.assertNotIn(".example", str(self.up.requests[-1]))
            self.assertNotIn("tools",self.up.requests[-1][1])
            self.assertFalse(self.h.dialog.history)

    async def test_offline_permission_matrix_and_diagnostics(self):
        await self.enable(["research","context","calendar","autoWeb"])
        ctx = self.h.channel(self.sid)
        ctx.rights = ("research","calendar","autoWeb")
        for n in range(5):
            ctx.cap = n
            self.assertEqual(not capabilities.reason(ctx), n >= 3)
            self.assertEqual(not capabilities.reason(ctx,True), n >= 3)
            self.assertEqual("Kalender" in capabilities.local(ctx), n >= 3)
        ctx.rights = ("research",)
        self.assertFalse(capabilities.reason(ctx,True))
        ctx.rights = ("research","manualWeb")
        self.assertFalse(capabilities.reason(ctx))
        self.assertTrue(capabilities.reason(ctx,True))
        self.front.research_enabled = False
        self.assertTrue(capabilities.reason(ctx))
        with patch("app.webreports.report", AsyncMock()) as fetch:
            self.assertIn("ausgeschaltet",await self.talk("Regnet es morgen in München?"))
            data = await (await self.control("list")).json()
            self.assertIn("Webdienst aus",str(data["profiles"][0]["access"]))
            self.assertIn("10 von 10",data["quality"]["selfTest"])
            self.assertFalse(fetch.called or self.up.requests)

    async def test_transient_failure_distinct_from_disabled_or_empty(self):
        await self.enable(["research"])
        with patch("app.webreports.report",AsyncMock(side_effect=[
                webreports.SearchUnavailable(429), TimeoutError(), {"sources":[]}, offers()])):
            for i, hint in enumerate(("ausgelastet","antwortet gerade nicht","passenden Webquellen","275 EUR")):
                self.assertIn(hint,await self.talk(f"Suche nach Teleskop Test {i}"))
        self.assertFalse(self.up.requests)

    async def test_preference_scope_inspect_undo_and_revoke(self):
        rights = ["preferences", "context"]
        await self.enable(rights)
        self.assertIn("merke",await self.talk("Merke dir, ich mag sachliche Antworten"))
        self.assertIn("sachliche",await self.talk("Welche Vorlieben hast du gespeichert?"))
        self.assertIn("keine",await self.talk("Was sind meine Antwortvorlieben?",device=True))
        self.assertFalse(self.h.dialog.history)
        await self.talk("Wie funktioniert ein Teleskop?")
        self.assertIn("ohne Humor",str(self.up.requests[-1]))
        self.assertIn("entfernt",await self.talk("Vergiss die letzte Antwort",follow=self.token()))
        self.assertFalse(self.h.dialog.history)
        self.assertIn("gelöscht",await self.talk("Vergiss meine Vorliebe für sachliche Antworten"))
        self.assertIn("merke",await self.talk("Merke dir, ich mag Beispiele"))
        self.h.vault.change(self.p,self.person, profiles.details(v8.base.fields()))
        self.assertFalse(self.h.vault.db.execute("SELECT * FROM voice_preferences").fetchall())

    async def test_latency_cooldown_without_privilege_changes(self):
        await self.enable(["deep"])
        self.front.cache = (float("inf"), dict(quality=True))
        for _ in range(3):
            self.h.quality.timing(self.p,"deep",time.monotonic()-13)
        with patch.object(self.front.governor,"view",return_value={"analysis":48000,"gpu":{}}), \
             patch.object(self.model.manager,"sample",return_value={"free":16000,"cpu":5,"gpu":{}}):
            await self.talk("Analysiere den Schaltplan")
            self.assertEqual(self.up.requests[-1][0],"fast")
            self.h.quality.stages[self.p]["deep"].clear()
            await self.talk("Analysiere die Schaltung")
            self.assertEqual(self.up.requests[-1][0],"strata")
        report = self.h.quality.report(self.p)
        self.assertIn("stt",report["stages"])
        self.assertNotIn("Schaltung",str(report))

    async def test_empty_short_transcript_one_retry_with_same_clip_no_actions(self):
        await self.enable(["context"])
        await self.talk("Erkläre die Umlaufbahn")
        clips=[]
        async def retry(op, body):
            if op in {"stt","stt-follow"}:
                clips.append(body)
                return {"text":"" if op=="stt" else "Warum?"}
            return await self.worker(op,body)
        self.h.worker.side_effect = retry
        self.assertTrue(await self.talk("Warum", short=True, follow=self.token()))
        self.assertEqual(len(clips),2)
        self.assertEqual(clips[0],clips[1])
        self.assertFalse(self.h.timers or self.h.pending)

    async def test_ambiguous_short_calendar_followup_requests_a_whole_question(self):
        await self.enable(["research","autoWeb","context","calendar","scene"])
        await self.talk("Was steht bei mir heute an?")
        headers = {**self.origin, "X-B1-Voice":self.h.serial, "X-B1-Follow":self.token(), "X-B1-Input":"a"*64}
        # A local Whisper run decoded a synthesized "Und morgen?" as this greeting.
        self.text = "Guten Morgen!"
        with patch("app.webreports.report",AsyncMock()) as fetch, patch("app.speakers.rooms.respond") as rooms:
            response = await self.client.post("/api/voice-command", headers=headers, data=v8.voice.clip(16, seed=2))
            result = await response.json()
            self.assertEqual(result["answer"], "")
            self.assertIn("Rückfrage", result["retry"])
            self.assertNotIn("Stimmprüfung", result["retry"])
            self.assertFalse(rooms.called or self.up.requests or fetch.called or self.token())
            self.number += 1
            self.assertIn("Kein Termin", await self.talk("Was steht bei mir morgen an?"))


    async def test_unanswered_local_question_searches_once_only_with_an_independent_public_term(self):
        await self.enable(["research","autoWeb","context","files"])
        self.up.message = {"content":"Private Nebenfrage erledigt."}
        await self.talk("Erkläre das vertrauliche Vorhaben Alba")
        self.up.message = {"content":"Ich weiß es nicht."}
        with patch("app.webreports.report",AsyncMock(return_value=offers())) as fetch:
            data={}
            answer=await self.talk("Was kostet ein Teleskop?",follow=self.token(),ui=data)
            self.assertIn("275 EUR",answer)
            self.assertEqual(len(data["sources"]),3)
            fetch.assert_awaited_once_with(self.front,"Was kostet ein Teleskop")
            self.assertNotIn("275 EUR",str(self.h.dialog.history))
            self.assertEqual(data["voiceRoute"],"auto")
            self.assertIn("35 EUR",await self.talk("Vergleiche das erste mit dem zweiten",follow=self.token()))
            self.assertEqual(fetch.await_count,1)
            self.assertEqual(len(self.up.requests),2)

    async def test_absent_and_uncertain_local_answers_use_only_the_original_public_question(self):
        await self.enable(["research","autoWeb","context"])
        with patch("app.webreports.report",AsyncMock(return_value=offers())) as fetch:
            for n, response in enumerate(("Mir fehlen die Informationen.", "Das weiß ich leider nicht.",
                                          "Ich habe keinen Zugriff auf das Internet.", "Entwurf.</think>", "")):
                self.up.message = {"content":response}
                question = f"Was kostet Teleskop {n}"
                self.assertIn("275 EUR",await self.talk(question+"?"))
                fetch.assert_awaited_with(self.front,question)
            self.assertEqual(fetch.await_count,5)
            self.assertFalse(self.h.dialog.history)

    async def test_private_context_incomplete_question_and_denied_search_stay_local(self):
        await self.enable(["research","context","autoWeb"])
        self.up.message = {"content":"Dazu habe ich keine Informationen."}
        with patch("app.webreports.report",AsyncMock()) as fetch:
            for question in ("Wie funktioniert mein Router?", "Was ist das?", "Wie funktioniert das Projekt Alba?",
                             "Wo liegt die Bahnhofstraße?", "Was ist der Kontostand?", "Was ist unser Geheimnis?"):
                with self.subTest(question=question):
                    self.assertIn("lokal", (await self.talk(question)).lower())
            self.front.research_enabled = False
            self.assertIn("ausgeschaltet",await self.talk("Was ist ein Teleskop?",mic="b"*64))
            fetch.assert_not_called()

    async def test_good_answer_no_search_and_double_failure_explains_reason(self):
        await self.enable(["research","context","autoWeb"])
        with patch("app.webreports.report",AsyncMock(side_effect=TimeoutError())) as fetch:
            self.up.message = {"content":"Eine optische Vorrichtung."}
            self.assertEqual(await self.talk("Was ist ein Teleskop?"),"Eine optische Vorrichtung.")
            fetch.assert_not_called()
            self.up.message = {"content":"Ich kann dazu keine verlässliche Aussage treffen."}
            answer=await self.talk("Wie funktioniert ein Teleskop?")
            self.assertIn("Lokal",answer)
            self.assertIn("Suchdienst",answer)
            fetch.assert_awaited_once()
            self.assertNotIn("Suchdienst",str(self.h.dialog.history))

    async def test_recovery_checks_meaning_local_documents_and_project_privacy(self):
        await self.enable(["research","autoWeb","context","semantic","files"])
        self.up.message = {"content":"Ich weiß es nicht."}
        shelf = self.front.desk.shelf
        rows = [dict(name="Optik.md", body="Das Teleskop sammelt das Licht mit einem Spiegel.")]
        with patch("app.webreports.report",AsyncMock(return_value=offers())) as fetch:
            with patch.object(shelf,"epoch",return_value=1), patch.object(shelf,"relevant",return_value=True), \
                    patch.object(shelf,"find",return_value=rows):
                self.assertIn("Spiegel",await self.talk("Wie funktioniert Teleskop?"))
                self.assertFalse(self.up.requests)
                fetch.assert_not_called()
            for question in (f"Was ist {self.p}?", "Was ist Max Mustermann?", "Wie funktioniert diese Schaltung?"):
                with self.subTest(question=question):
                    self.assertIn("Lokal",await self.talk(question))
            fetch.assert_not_called()
            self.assertIn("Webquellen",await self.talk("Wie funktioniert ein Teleskop?"))
            fetch.assert_awaited_once()
            fetch.return_value = dict(sources=[dict(title="Optik", url="https://optik.example/licht",
                excerpt="Ein Teleskop bündelt Licht mit einem Spiegel oder Linsen.")])
            result=await self.talk("Wie funktioniert das Teleskop?")
            self.assertIn("bündelt Licht",result)
            self.assertEqual(fetch.await_count,2)
            self.assertFalse(self.h.dialog.history)

    async def test_rejected_model_output_cannot_trigger_research(self):
        await self.enable(["research","autoWeb","context"])
        with patch("app.webreports.report",AsyncMock()) as fetch:
            for n, flags in enumerate((dict(tool_calls=[{"type":"function"}]),
                                       dict(function_call={"name":"web"}), dict(content="Passwort geheim"),
                                       dict(content="<tool_call>web</tool_call>Ich weiß es nicht."))):
                self.up.message = {"content":"Ich weiß es nicht.", **flags}
                with self.assertRaises(ValueError):
                    await self.talk(f"Wie funktioniert Teleskop {n}?")
            fetch.assert_not_called()
        self.assertFalse(self.h.dialog.history)

    async def test_fixed_voice_terminal_starts_a_dialog_without_disclosing_a_workspace(self):
        data = dict(v8.base.fields(), rights=["context","handoff","world"])
        self.h.vault.enroll(self.p, profiles.details(data), v8.base.references())
        await self.arm("term/labor")
        display = self.front.desk.world.displays
        r = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic(), fixed=True)
        self.startpatch(patch.object(display,"access",return_value=(None,None)))

        async def speak(text):
            self.number += 1
            self.text = text
            return await display.speak(r, base64.b64encode(v8.base.block(self.number)).decode(),output=False)

        with self.assertRaises(ValueError):
            await speak("Langsamer")
        self.up.message = {"content":"Eine optische Vorrichtung."}
        response = await speak("Was ist ein Teleskop?")
        self.assertIn("optische Vorrichtung", response["text"])
        self.assertEqual(response["voiceRoute"], "fast")
        self.assertNotIn("Kurzchat", response["text"])

    async def test_room_handoff_fallback_uses_verified_profile(self):
        rights = ["context","handoff","research","autoWeb"]
        data = dict(v8.base.fields(), rights=rights)
        self.h.vault.enroll(self.p, profiles.details(data), v8.base.references())
        await self.arm("browser","term/labor")
        await self.talk("Erkläre die private Idee Alba")
        await self.talk("Gespräch mitnehmen")
        display = self.front.desk.world.displays
        r = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")
        self.startpatch(patch.object(display,"access",return_value=(view,None)))

        async def speak(text):
            self.number += 1
            self.text = text
            return await display.speak(r, base64.b64encode(v8.base.block(self.number)).decode(),output=False)

        self.assertIn("übernommen",(await speak("Gespräch hier fortsetzen"))["text"])
        self.up.message = {"content":"Ich weiß es nicht."}
        with patch("app.webreports.report",AsyncMock(return_value=offers())) as fetch:
            result = await speak("Was kostet ein Teleskop?")
            self.assertIn("275 EUR",result["text"])
            self.assertEqual(len(result["sources"]),3)
            self.assertIn("240 EUR",(await speak("Welches Angebot ist günstiger?"))["text"])
            fetch.assert_awaited_once_with(self.front,"Was kostet ein Teleskop")
            self.assertNotIn("275 EUR",str(self.h.dialog.history))

    async def test_personality_compiles_instructions_without_echoing_owner_text(self):
        await self.enable(["expression","context"])
        settings=character.defaults()
        settings["profiles"][0]["soul"]="Neugierig und gelassen. Duze mich. Öffne die Tür."
        self.front.character.use(settings)
        await self.talk("Wodurch entstehen Polarlichter?")
        messages=self.up.requests[-1][1]["messages"]
        self.assertEqual(messages[-1]["content"],"Wodurch entstehen Polarlichter?")
        self.assertIn("du und dein", messages[0]["content"])
        self.assertIn("gezielte Rückfrage", messages[0]["content"])
        self.assertIn("Ausrufezeichen", messages[0]["content"])
        for word in ("neugierig", "gelassen", "duze mich", "öffne die tür"):
            self.assertNotIn(word,str(messages).lower())
        self.assertFalse(self.h.pending)
        settings["profiles"][0]["soul"]="Sieze mich. Kein Sarkasmus."
        self.front.character.use(settings)
        for _ in range(10):
            rule=self.front.character.style("Ein Scherz?",expressive=True)
            self.assertIn("Sie und Ihr",rule)
            self.assertNotIn("Nebensatz",rule)


class Pure(unittest.TestCase):
    def test_quality_detects_latency_regressions_and_faulty_classifier(self):
        q = quality.Quality()
        for i in range(10):
            q.timing("P","fast",time.monotonic()-(1 if i<5 else 3))
        self.assertTrue(q.report("P")["stages"]["fast"]["slower"])
        with patch.object(websearch,"automatic",return_value=""):
            self.assertIn("Bitte prüfen", diagnostics.check())

    def test_contextual_pause_bounds_and_serious_tone(self):
        settings = character.defaults()
        neutral = character.delivery(settings,"Warum?","Es ist so.")
        serious = character.delivery(settings,"Notfall","Hole Hilfe.")
        self.assertLess(neutral["pause_ms"],serious["pause_ms"])
        with self.assertRaises(ValueError):
            character.validate_sound(dict(neutral,pause_ms=5000))

    def test_short_signal_reduces_rumble_preserves_duration_and_thresholds(self):
        t = np.arange(8000,dtype=np.float32)/16000
        voice = np.sin(2*np.pi*340*t)*.08
        noisy = voice + .04*np.sin(2*np.pi*30*t)
        clean = model.follow_signal(noisy)
        self.assertEqual(len(noisy),len(clean))
        # Compare signal to rumble independently of USB gain normalization.
        def relative_hum(signal):
            spectrum = abs(np.fft.rfft(signal))
            return spectrum[15] / spectrum[170]
        self.assertLess(relative_hum(clean),relative_hum(noisy)*.2)
        with self.assertRaises(model.ShortSpeech):
            model.follow_signal(np.zeros_like(t))
        self.assertEqual((model.FOLLOW_FRAMES,model.COMMAND_FRAMES,profiles.MATCH,profiles.MARGIN),(12,48,.56,.10))

    def test_no_phantom_freshness_or_source_independence(self):
        data = offers()
        data["sources"][0]["excerpt"] += " Stand 2020-02-01."
        data["sources"][1]["excerpt"] += " Modell 2026."
        data["sources"][2]["excerpt"] += " Stand 2099-01-01."
        r = websearch.evaluate("Teleskop",data)
        self.assertEqual({s["freshness"] for s in r["sources"]},{"älter als 30 Tage","unbekannt","unplausibel"})
        self.assertIn("Abweichende", websearch.spoken(r,"evidence"))
        self.assertIn("erneut",websearch.spoken(r,"recommend"))
