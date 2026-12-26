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

    async def test_stated_current_answer_is_marked_but_never_triggers_a_presumptive_query(self):
        for prompt in [f"Was ist die {adj} Version von Python?" for adj in ("aktuelle", "aktuellste", "neueste")] + [
                "Was kostet ein Teleskop aktuell?"]:
            self.fetch.reset_mock()
            self.packets = [packet("Die Version ist vier.")]
            rows = await self.chat(prompt)
            self.assertTrue(any(r.get("searchOffer") for r in rows), prompt)
            self.assertIn("Aktualität ungeprüft", str(rows))
            self.fetch.assert_not_called()
            self.packets = [packet("Ich weiß es nicht.")]
            await self.chat(prompt)
            self.fetch.assert_awaited_once()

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
            self.front.sessions[self.sid].pop("autoResearch")
        finally:
            self.resume.set()
        self.assertTrue(any("error" in row for row in await pending))
        await self.post("reset")
        await self.chat()
        self.fetch.assert_not_called()
