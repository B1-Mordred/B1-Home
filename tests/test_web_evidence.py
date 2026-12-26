"""Synthetic report reader, checked speech and typed recovery. No provider or real voice."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web

import test_jarvis80 as voice
from app import research, web as ui, webreports
from app.speakers import websearch


QUESTION = "Wie funktioniert ein Teleskop"
NEXT = "Teleskop Funktionsweise"
REQUEST = "Suche im Internet nach " + NEXT
HOURS = "Heute bleibt das Museum bis achtzehn Uhr geöffnet."
PRICE = "Das Teleskop kostet 240 EUR."
COLOUR = "Das Teleskop ist in verschiedenen Farben erhältlich."
OPTICS = "Ein Teleskop sammelt Licht mit einer Linse oder einem Spiegel."
URL = "https://quelle.example/optik"


def sources(body, title="Teleskop"):
    return {"sources": [dict(title=title, url=URL, excerpt=body)] if body else []}


class Evidence(unittest.IsolatedAsyncioTestCase):
    def test_title_and_unrelated_sentence_cannot_be_a_claim(self):
        for title, body in (("Teleskop", HOURS), ("Öffnungszeiten", HOURS), ("Teleskop", COLOUR),
                            ("Teleskop", PRICE + " " + HOURS), ("Teleskop", ""),
                            ("Teleskop", "Ein Museum sammelt Kunst aus vielen Ländern.")):
            with self.subTest(body=body), self.assertRaises(webreports.NoEvidence):
                websearch.evaluate(QUESTION, sources(body, title))
        for body in (OPTICS, HOURS + " " + OPTICS, "Ein Fernrohr sammelt Licht mit einer Linse.",
                     "Das Teleskop ist ein optisches Gerät. Es sammelt Licht mit einem Spiegel."):
            result = websearch.evaluate(QUESTION, sources(body))
            self.assertIn("sammelt Licht", result["sources"][0]["claim"])
        self.assertFalse(research.passage(HOURS, "text/plain", QUESTION))
        self.assertEqual(research.passage(COLOUR + "\n" + OPTICS, "text/plain", QUESTION), OPTICS)
        precise = "Wie genau funktioniert ein Teleskop?"
        with self.assertRaises(webreports.NoEvidence):
            websearch.evaluate(precise, sources(COLOUR))
        self.assertIn("sammelt Licht", websearch.evaluate(precise, sources(OPTICS))["sources"][0]["claim"])

    async def test_offer_does_not_store_a_permission_or_reuse_web_input(self):
        front = SimpleNamespace(remote=False, research_enabled=True)
        for body in ("", PRICE, COLOUR, HOURS):
            with self.subTest(body=body), patch.object(webreports, "report", AsyncMock(return_value=sources(body))) as fetch:
                reply, report = await websearch.answer(front, QUESTION, lambda: None, automatic=True, refine=True)
                self.assertIsNone(report)
                self.assertIn("bleibt offen", reply)
                self.assertIn(REQUEST, reply)
                self.assertNotIn(body or URL, reply)
                self.assertFalse(websearch.follow_up("Ja", report))
                self.assertFalse(websearch.follow_up("Nein", report))
                fetch.assert_awaited_once_with(front, QUESTION)
        self.assertNotIn(REQUEST, websearch.gap(NEXT, False))
        self.assertNotIn("Suche im Internet", websearch.gap("Wie funktioniert mein Router", False))

    async def test_no_proposal_after_revocation_unavailability_or_success(self):
        front = SimpleNamespace(remote=False, research_enabled=False)
        with patch.object(webreports, "report", AsyncMock(return_value=sources(OPTICS))) as fetch:
            reply, _ = await websearch.answer(front, QUESTION, lambda: None)
            self.assertNotIn(REQUEST, reply)
            fetch.assert_not_called()
            front.research_enabled = True
            reply, report = await websearch.answer(front, QUESTION, lambda: None, automatic=True)
            self.assertTrue(report)
            self.assertNotIn(REQUEST, reply)
            fetch.side_effect = webreports.SearchUnavailable(503)
            reply, _ = await websearch.answer(front, QUESTION, lambda: None)
            self.assertIn("Suchdienst", reply)
            self.assertNotIn(REQUEST, reply)
            fetch.side_effect = webreports.NoEvidence()
            checks = iter((True, False))

            def authorize():
                if not next(checks):
                    raise ValueError("widerrufen")

            with self.assertRaisesRegex(ValueError, "widerrufen"):
                await websearch.answer(front, QUESTION, authorize)
            self.assertEqual(fetch.await_count, 3)

    async def test_followup_uses_one_fixed_query_and_no_extra_references(self):
        html = "<p>" + OPTICS + '</p><a href="/datenblatt.pdf">Weiter</a>'
        with patch.object(research, "discover", AsyncMock(return_value=("Test", [(URL, "Optik")] * 2))) as find, \
             patch.object(research, "download", AsyncMock(return_value=(URL, html, "text/html"))) as download:
            result = await research.explore(None, NEXT, "")
            find.assert_awaited_once_with(None, NEXT, "")
            download.assert_awaited_once()
            self.assertEqual(result["queries"], [NEXT])
            self.assertIn("sammelt Licht", websearch.evaluate(NEXT, result)["sources"][0]["claim"])


class Channels(voice.base.Rig, unittest.IsolatedAsyncioTestCase):
    talk = voice.Dialogue.talk
    enable = voice.Dialogue.enable

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = .001
        self.bypass_signal()
        self.index = self.number = 0
        await self.enable(["research", "autoWeb", "context", "refine"])
        self.up.message = {"content": "Ich weiß es nicht."}
        self.up.answer = ["Ich weiß es nicht."]
        self.assertEqual((await self.post("desk", action="autoResearch", project=self.p, enabled=True)).status, 200)
        self.queries = []

        async def handler(req):
            query = (await req.json())["query"]
            self.queries.append(query)
            return web.json_response(await research.explore(None, query, ""))

        service = web.Application()
        service.router.add_post("/report", handler)
        server = await self.listen(service)
        self.startpatch(patch.object(ui, "SEARCH", str(server.make_url("/")).rstrip("/")))

    async def test_typing_and_checked_speech_use_the_same_evidence_boundary(self):
        questions = (QUESTION, "Wie funktioniert das Teleskop")
        for question, body in zip(questions, (COLOUR, OPTICS)):
            with patch.object(research, "discover", AsyncMock(return_value=("Test", [(URL, "Teleskop")]))) as find, \
                 patch.object(research, "download", AsyncMock(return_value=(URL, body, "text/plain"))) as read:
                voice_reply = await self.talk(question + "?")
                chat_reply = await (await self.post("chat", prompt=question + "?")).text()
                for reply in (voice_reply, chat_reply):
                    self.assertEqual("sammelt Licht" in reply, body == OPTICS)
                    self.assertEqual(REQUEST in reply, body == COLOUR)
                    self.assertNotIn("Farben", reply)
                self.assertEqual(find.await_count, 6)
                self.assertEqual(read.await_count, 2)
        self.assertEqual(self.queries, [questions[0]] * 2 + [questions[1]] * 2)

    async def test_empty_report_then_new_complete_search_only(self):
        async def find(_, query, token):
            return "Test", [(URL, "Optik")] if query == NEXT else []

        with patch.object(research, "discover", AsyncMock(side_effect=find)) as lookup, \
             patch.object(research, "download", AsyncMock(return_value=(URL, OPTICS, "text/plain"))) as read:
            self.assertIn(REQUEST, await self.talk(QUESTION + "?"))
            self.assertEqual(self.queries, [QUESTION])
            read.assert_not_called()
            self.assertIn("sammelt Licht", await self.talk(REQUEST))
            self.assertEqual(self.queries, [QUESTION, NEXT])
            self.assertEqual([x.args[1] for x in lookup.await_args_list],
                             [QUESTION, QUESTION + " Erklärung", QUESTION + " Grundlagen", NEXT])
            read.assert_awaited_once()
