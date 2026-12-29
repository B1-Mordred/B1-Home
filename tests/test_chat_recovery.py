"""Loopback-only text chat. No live model or public lookup."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web
import test_speakers as base
from app import web as ui
from app.common import events
from app.dialogue import route


QUESTION = "Wie funktioniert ein Teleskop?"


def packet(content, reason="stop", **extra):
    return {"choices":[{"index":0, "delta":{"content":content, **extra}, "finish_reason":reason}]}


class Routing(unittest.TestCase):
    def test_definitions_and_versions_are_not_programming_tasks(self):
        for name in ("Python", "Java", "SQL", "Firefox"):
            for prompt in (f"Was ist {name}?", f"Was ist die aktuellste Version von {name}?",
                           f"Welche Version von {name} ist aktuell?"):
                self.assertEqual(route(prompt), ("fast", prompt))
                self.assertEqual(route(prompt, "analysis")[0], "analysis")
        for prompt in ("Schreibe ein Skript in Python", "Analysiere Python", "Vergleiche SQL und Python",
                       "Was ist Python und vergleiche Java?", "/analyse Was ist Python?"):
            self.assertEqual(route(prompt)[0], "analysis")
        self.assertEqual(route("/web Python aktuelle Version"), ("web", "Python aktuelle Version"))
        self.assertEqual(route("/analyse sudo reboot")[0], "blocked")


class Recovery(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.front.cache = (float("inf"), dict(hermes=True, quality=True))
        self.assertEqual((await self.post("desk", action="autoResearch", project=self.p, enabled=True)).status, 200)
        self.fetch = AsyncMock(return_value={"sources":[]})
        self.startpatch(patch("app.webreports.report", self.fetch))
        self.status, self.done, self.calls = 200, True, 0
        self.packets = []
        self.start, self.resume = asyncio.Event(), asyncio.Event()
        self.resume.set()

        async def stream(req):
            self.calls += 1
            self.start.set()
            await self.resume.wait()
            if self.status != 200:
                return web.Response(status=self.status)
            data = [x if isinstance(x, bytes) else json.dumps(x).encode() for x in self.packets]
            if self.done:
                data.append(b"[DONE]")
            return web.Response(body=b"".join(b"data: " + x + b"\n\n" for x in data),
                                content_type="text/event-stream")

        server = web.Application()
        server.router.add_post("/v1/chat/completions", stream)
        target = await self.listen(server)
        self.startpatch(patch.object(ui, "ROUTER", str(target.make_url("/v1"))))

    async def chat(self, prompt=QUESTION, **options):
        response = await self.post("chat", prompt=prompt, **({"source":"typed", "mode":"auto"} | options))
        self.assertEqual(response.status, 200)
        rows = [x async for x in events(response.content)]
        self.assertEqual(rows.pop(), b"[DONE]")
        return [json.loads(x) for x in rows]

    async def test_default_public_research_without_visiting_the_settings_panel(self):
        await self.post("reset")
        self.cap(2)
        self.packets=[packet("Ich weiß es nicht.")]
        await self.chat("Wie funktioniert ein Teleskop?")
        self.fetch.assert_awaited_once_with(self.front,"Wie funktioniert ein Teleskop")
        self.fetch.reset_mock()
        await self.chat("Was ist die aktuelle Version von Firefox?",skipAutoSearch=True)
        await self.chat("Was ist die aktuelle Version von Firefox?",source="paste")
        await self.chat("Was ist die aktuelle Version von Firefox?",mode="fast")
        self.cap(1)
        await self.chat("Was ist die aktuelle Version von Firefox?")
        self.fetch.assert_not_called()
        for prompt in ("/web Polarlichter","/recherche Polarlichter"):
            self.assertIn((await self.post("chat",prompt=prompt)).status,(403,422))
        self.fetch.assert_not_called()

    async def test_search_status_uses_current_project_and_confirmed_session(self):
        from app import authority
        self.front.cache = (float("inf"), dict(search=True))
        self.front.desk.set_policy(self.p, 4, {**dict.fromkeys(authority.TOOLS, 4), "research": 1})
        for query in ("Ist die Websuche aktiviert?", "Kannst du auf das Internet zugreifen?",
                      "Ist die automatische Websuche aktiv?"):
            self.assertIn("im Projekt gesperrt", str(await self.chat(query)))
        self.assertEqual((await self.post("chat", prompt="Suche nach Polarlicht")).status, 403)
        self.cap(4)
        self.packets = [packet("Eine lokale Antwort.")]
        for enabled in (True, False, True):
            response = await self.post("desk", action="autoResearch", project=self.p, enabled=enabled)
            self.assertEqual(response.status, 200)
            result = str(await self.chat("Ist die automatische Websuche aktiv?"))
            self.assertIn("Automatische Websuche im Textchat ist " + ("aktiv" if enabled else "aus"), result)
            self.fetch.assert_not_called()
            await self.chat("Was ist die aktuelle Version von Firefox?")
            self.assertEqual(self.fetch.await_count, int(enabled))
            self.fetch.reset_mock()
        self.front.research_enabled = False
        self.assertIn("ausgeschaltet", str(await self.chat("Ist die Websuche aktiviert?")))

    async def test_no_project_content_in_explicit_search_routes(self):
        for prompt in ("/web ","/recherche ","Suche im Web nach "):
            for term in (self.p+" Umsatz","mein Kalender","Teststraße 32"):
                with self.subTest(prompt=prompt,term=term):
                    self.assertEqual((await self.post("chat",prompt=prompt+term)).status,422)
        self.fetch.assert_not_called()

    async def test_complete_empty_truncated_and_transient_failures(self):
        for i, (status, content, reason) in enumerate((
                (200, "", "stop"), (200, "   ", "stop"), (200, "<think>Entwurf</think>", "stop"),
                (200, "abgeschnittener Satz auf", "length"), (200, "", "length"),
                (200, "Ich weiß es nicht.", "stop"), (429, "", ""), (503, "", ""), (504, "", "")), 1):
            self.status, self.packets = status, [packet(content, reason)]
            self.fetch.reset_mock()
            rows = await self.chat()
            self.assertEqual([x["route"] for x in rows if "route" in x], ["fast", "web"])
            self.fetch.assert_awaited_once_with(self.front, QUESTION.rstrip("?"))
            self.assertNotIn("abgeschnittener", str(rows))
            self.assertEqual(self.calls, i)
            self.assertFalse(self.front.sessions[self.sid]["history"])
        self.status, self.packets = 200, [packet("Eine Linse sammelt Licht.")]
        self.fetch.reset_mock()
        self.assertIn("Eine Linse", str(await self.chat()))
        self.fetch.assert_not_called()

    async def test_rejected_filtered_or_malformed_stream_never_searches(self):
        for packets in ([], [b"bad"], [{}], [packet("", "content_filter")], [packet("", "tool_calls")],
                        [packet("", "function_call")], [packet("", refusal="abgelehnt")],
                        [packet("", tool_calls=[{}])], [packet("<tool_", None), packet("call>web</tool_call>")],
                        [packet("", "other")], [packet(27)], [packet(""), packet("")], [packet("", invalid=True)],
                        [packet("Ich weiß es nicht.", None), {"error":{"message":"aborted"}}]):
            self.packets = packets
            self.assertTrue(any("error" in row for row in await self.chat()), packets)
        self.packets, self.done = [packet("Ich weiß es nicht.")], False
        self.assertTrue(any("error" in row for row in await self.chat()))
        self.status = 502
        self.assertEqual((await self.post("chat", prompt=QUESTION, source="typed")).status, 503)
        self.fetch.assert_not_called()
        self.assertFalse(self.front.sessions[self.sid]["history"])

    async def test_fresh_public_questions_go_directly_to_evidence_unless_disabled(self):
        self.packets = [packet("Die Version ist vier.")]
        for prompt in [f"Was ist die {adj} Version von Python?" for adj in ("aktuelle", "aktuellste", "neueste")] + [
                "Was kostet ein Teleskop aktuell?"]:
            self.fetch.reset_mock()
            rows = await self.chat(prompt)
            self.assertEqual([r["route"] for r in rows if "route" in r], ["web"])
            self.fetch.assert_awaited_once_with(self.front, "aktueller Preis Teleskop" if "Teleskop" in prompt
                                                else "aktuelle Version Python")
            self.assertNotIn("vier",str(rows))
        self.assertEqual(self.calls,0)
        self.fetch.reset_mock()
        self.assertEqual((await self.option("autoResearch",False)).status,200)
        rows = await self.chat("Was ist die aktuelle Version von Python?")
        self.assertTrue(any(r.get("searchOffer") for r in rows))
        self.assertIn("Aktualität ungeprüft", str(rows))
        self.fetch.assert_not_called()

    async def test_safety_refusal_is_not_a_knowledge_gap(self):
        for reply in ("Ich kann das aus Sicherheitsgründen nicht beantworten.",
                      "Ich darf das nicht sagen. Ich weiß es nicht.",
                      "Ich kann das aus Datenschutzgründen nicht beantworten."):
            self.packets = [packet(reply)]
            await self.chat("Wie genau funktioniert ein Teleskop?")
            self.fetch.assert_not_awaited()

    async def test_analysis_suggests_only_an_empty_manual_search(self):
        self.up.answer = ["Ich weiß es nicht."]
        rows = await self.chat("Vergleiche aktuelle Preise für Teleskope und Ferngläser.")
        self.assertEqual(rows[0], {"route":"analysis"})
        self.assertTrue(any(r.get("searchOffer") for r in rows))
        self.assertNotIn("Teleskope", str(rows))
        self.assertNotIn("/web", str(self.front.sessions[self.sid]["history"]))
        self.fetch.assert_not_called()

    async def test_disconnected_client_cannot_initiate_a_lookup(self):
        class Closed(dict):
            transport = None

        session = self.front.sessions[self.sid]
        out = AsyncMock()
        await self.front.recover_typed(Closed({ui.SID:self.sid}), session, session["autoResearch"], QUESTION, out)
        self.fetch.assert_not_called()
        self.assertIn(b'"error"', out.write.await_args_list[0].args[0])

    async def test_definition_pair_only_recovers_after_a_real_knowledge_gap(self):
        for topic in ("Python", "Java"):
            self.fetch.reset_mock()
            self.packets = [packet("Ich weiß es nicht.")]
            rows = await self.chat(f"Was ist {topic}?")
            self.assertEqual([x["route"] for x in rows if "route" in x], ["fast", "web"])
            self.fetch.assert_awaited_once_with(self.front, f"Was ist {topic}")

    async def test_explicit_mode_paste_reset_and_revocation_while_streaming(self):
        self.packets = [packet("Fragment", "length")]
        for options in (dict(mode="fast"), dict(source="paste"), dict(source="voice")):
            rows = await self.chat(**options)
            self.assertTrue(any("error" in r for r in rows))
            self.assertNotIn("Fragment", str(rows))
        # Switching to an input without memory rights clears the previous grant.
        self.assertNotIn("autoResearch",self.front.sessions[self.sid])
        await self.chat("Was ist mein persönliches Projekt?")
        self.assertEqual((await self.post("desk", action="autoResearch", project=self.p, enabled=True)).status,200)
        self.assertIn("autoResearch",self.front.sessions[self.sid])
        self.start.clear()
        self.resume.clear()
        pending = asyncio.create_task(self.chat())
        try:
            await asyncio.wait_for(self.start.wait(), 3)
            self.assertEqual((await self.option("autoResearch", False)).status, 200)
            self.assertTrue(self.front.sessions[self.sid]["busy"])
            self.assertEqual((await self.option("autoResearch", True)).status, 409)
        finally:
            self.resume.set()
        self.assertTrue(any("error" in row for row in await pending))
        await self.post("reset")
        await self.chat()
        self.fetch.assert_not_called()

    async def option(self, name, value, **extra):
        return await self.post("desk", action=name, project=self.p, enabled=value, **extra)

    async def options(self):
        return await (await self.client.get("/api/desk?search=1")).json()

    async def test_both_search_settings_can_change_during_find_without_releasing_its_lock(self):
        started, finish = asyncio.Event(), asyncio.Event()

        async def hold(*args):
            started.set()
            await finish.wait()
            return []

        session = self.front.sessions[self.sid]
        with patch.object(self.front.desk.plan, "evidence", side_effect=hold) as lookup:
            pending = asyncio.create_task(self.post("desk", action="find", project=self.p, term="Optik"))
            try:
                await asyncio.wait_for(started.wait(), 3)
                for name in ("autoDocs", "autoResearch"):
                    for target in (True, False):
                        before = (await self.options())["searchVersions"][name]
                        result = await self.option(name, target, version=before)
                        self.assertEqual(result.status, 200)
                        self.assertIs((await result.json())[name], target)
                        state = await self.options()
                        self.assertIs(state[name], target)
                        self.assertNotEqual(before, state["searchVersions"][name])
                        self.assertTrue(session["busy"])
                    self.assertEqual((await self.option(name, True, version=before)).status, 409)
                self.assertEqual((await self.post("desk", action="ask", project=self.p, term="Optik")).status, 409)
                self.assertEqual((await self.post("chat", prompt=QUESTION)).status, 409)
            finally:
                finish.set()
            self.assertEqual((await pending).status, 200)
            lookup.assert_awaited_once()
        self.assertFalse(session["busy"])
        self.assertNotIn("finding", session)
        self.packets = [packet("Ich weiß es nicht.")]
        self.assertNotIn("sources", str(await self.chat()))
        self.fetch.assert_not_called()

    async def test_lost_confirmation_suppresses_both_automatic_lookups_for_one_turn(self):
        self.assertEqual((await self.option("autoDocs", True)).status, 200)
        self.packets = [packet("Ich weiß es nicht.")]
        with patch.object(self.front.desk.shelf, "relevant", return_value=False) as local:
            await self.chat(skipAutoSearch=True)
            local.assert_not_called()
            self.fetch.assert_not_called()
            await self.chat()
            local.assert_called_once()
            self.fetch.assert_awaited_once()

    async def test_withdraw_running_search_cancels_only_its_own_task(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def hold(*args):
            try:
                started.set()
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        self.fetch.side_effect = hold
        self.packets = [packet("Ich weiß es nicht.")]
        pending = asyncio.create_task(self.chat())
        await asyncio.wait_for(started.wait(), 3)
        self.assertEqual((await self.option("autoDocs", False)).status, 200)
        self.assertFalse(cancelled.is_set())
        self.assertEqual((await self.option("autoResearch", False)).status, 200)
        await asyncio.wait_for(cancelled.wait(), 3)
        rows = await asyncio.wait_for(pending, 3)
        self.assertTrue(any("error" in row for row in rows))
        self.assertFalse(any("sources" in row for row in rows))
        await self.chat()
        self.fetch.assert_awaited_once()
        self.assertNotIn("autoLookup", self.front.sessions[self.sid])

    async def test_revoked_automatic_document_search_never_returns_its_passages(self):
        self.assertEqual((await self.option("autoDocs", True)).status, 200)
        started = asyncio.Event()

        async def delayed(*args):
            started.set()
            await asyncio.Event().wait()

        with patch.object(self.front.desk.shelf, "relevant", return_value=True), \
             patch.object(self.front.desk.plan, "ask", side_effect=delayed):
            pending = asyncio.create_task(self.post("chat", prompt=QUESTION))
            await asyncio.wait_for(started.wait(), 3)
            self.assertEqual((await self.option("autoDocs", False)).status, 200)
            response = await asyncio.wait_for(pending, 3)
        self.assertEqual(response.status, 403)
        self.assertNotIn("refs", await response.text())
        self.fetch.assert_not_called()

    async def test_stale_project_conversation_and_permission_cannot_grant_access(self):
        previous = await self.options()
        self.assertNotIn("docs", previous)
        self.assertTrue(previous["autoResearch"])
        self.assertEqual((await self.option("autoResearch", False)).status, 200)
        self.assertEqual((await self.post("reset")).status, 200)
        for name in ("autoDocs", "autoResearch"):
            self.assertEqual((await self.option(name, True, version=previous["searchVersions"][name])).status, 409)
            self.assertEqual((await self.post("desk", action=name, project="Fremd", enabled=True)).status, 409)
            self.assertEqual((await self.option(name, 1)).status, 422)
            self.assertFalse((await self.options())[name])
        self.cap(1)
        self.assertEqual((await self.option("autoResearch", True)).status, 422)
        self.assertEqual((await self.option("autoResearch", False)).status, 200)
