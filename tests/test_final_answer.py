"""Reproduce the LFM3 close-only marker through the local model double."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import ClientSession, web

import test_speakers as base
from app import listener, planner, web as ui
from app.common import auth, events
from app.dialogue import NoFinalAnswer, Visible, spoken
from app.speakers import commands, profiles
from test_cues import cue_wav
from test_integration import chunk, secret
from test_short_speech import clip


HISTORY = [
    {"role": "user", "content": "Was ist zwei plus zwei?"},
    {"role": "assistant", "content": "Zwei plus zwei ergibt vier."},
]
QUESTION = "Und drei plus vier?"
SEVEN = "Drei plus vier ergibt sieben."
BANANAS = "Bananen wachsen an Stauden. Beim Reifen wird Stärke in Zucker umgewandelt."
CREDIT = "Ich bin ein LFM von Liquid AI, aber das hat nichts mit Bananen zu tun."


class Markup(unittest.TestCase):
    def test_paired_nested_and_unpaired_closes(self):
        repeat = "Ja, ja. Sehr, sehr gut. Genau. Genau."
        for raw, expected in (
            (SEVEN, SEVEN), (repeat, repeat), ("Entwurf.</think>" + repeat, repeat),
            ("A<think>eins<think>zwei</think>drei</think>B", "AB"),
            ("A<THINKING>eins<reasoning>zwei</reasoning></THINKING>B", "AB"),
            ("A<tool_call><function=name>intern</function></tool_call>B", "AB"),
            ("A<tool_response>intern</tool_response>B", "AB"),
            ("A<think>eins</reasoning>zwei</think>B", "AB"),
            ("A<think><reasoning>x</think>y</reasoning>z", "A"),
            ("A<think>intern</think>B</THINK >C<thinking>intern</thinking>D", "CD"),
            ("A</think>B</thinking>C</reasoning>D", "D"),
            ("Entwurf.</think>Ein <b>echtes</b> Wort.", "Ein <b>echtes</b> Wort."),
            ("2 < 3 <think>intern</think>und 4 > 3", "2 < 3 und 4 > 3"),
            ("<th\x00ink>intern</think>Be\x07reit", "Bereit"),
            ("<think>offen", ""), ("Nur hier.<think>offen", "Nur hier."),
            ("A</think><reasoning>offen", ""), ("Text <thi", "Text"),
            ("Text <think hidden", "Text"), ("Text <tool_ca", "Text"),
            ("Entwurf.</think>  ", ""), ("<think>intern</think>", ""),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(Visible.complete(raw), expected)
        self.assertEqual(spoken("Falsch.</think>**Ja**, ja. Noch einmal. Noch einmal."),
                         "Ja, ja. Noch einmal. Noch einmal.")
        for raw in ("Entwurf</thi", "Entwurf</think", "Entwurf.</reasoning ", "Daten</tool_call>"):
            with self.subTest(raw=raw), self.assertRaises(NoFinalAnswer):
                Visible.complete(raw)

    def test_every_split_preserves_boundaries_and_discards_only_drafts(self):
        raw = ("Entwurf <think>intern</think> eins.</think>Zwei.</reasoning>"
               "Ja, <thinking>versteckt<tool_call>a</tool_call></thinking>ja. Ja.")
        for chunks in [[raw[:i], raw[i:]] for i in range(len(raw)+1)] + [list(raw)]:
            parser = Visible()
            parts = []
            for value in chunks:
                piece = parser.push(value)
                if parser.restart:
                    parts.clear()
                parts.append(piece)
            self.assertEqual("".join(parts) + parser.finish(), "Ja, ja. Ja.")


class FinalAnswer(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def test_exact_echo_duplicate_and_unsolicited_credits(self):
        question = "Welche Farbe hat der mittlere Becher?"
        result = "Der mittlere Becher ist blau."
        for suffix in (question, result, "Ich bin ein Sprachmodell von Beispielwerke.",
                       "Ich bin ein KI-Assistent, entwickelt von Beispielwerke.",
                       "Ich wurde von Beispielwerke entwickelt."):
            raw = result + " " + suffix
            self.up.message = {"content": raw}
            self.assertEqual(await commands.conversation(self.front, question), result)
            self.up.answer = list(raw)
            response = await self.post("chat", prompt=question, mode="fast")
            rows = [json.loads(d) async for d in events(response.content) if d != b"[DONE]"]
            self.assertEqual("".join(r.get("text", "") for r in rows), result)
            self.assertEqual(self.front.sessions[self.sid]["history"][-1][1]["content"], result)

    async def test_one_spoken_reply_per_question_after_credit_and_echo_filter(self):
        self.h.selection.delay = .001
        self.bypass_signal()
        self.register(rights=["context"])
        await self.arm("browser")
        said = await self.record_speech()
        headers = {**self.origin, "X-B1-Voice": self.h.serial}
        result = "Der mittlere Becher ist blau."
        for i, (prompt, suffix) in enumerate((
            ("Welche Farbe hat der mittlere Becher?", "Welche Farbe hat der mittlere Becher?"),
            ("Wie sieht der mittlere Becher aus?", result),
            ("Welcher Becher ist blau?", "Ich bin ein Sprachmodell von Beispielwerke."),
            ("Was ist mit dem Becher in der Mitte?", "Ich wurde von Beispielwerke entwickelt."),
        ), 1):
            self.text = prompt
            self.up.message = {"content": result + " " + suffix}
            response = await self.client.post("/api/voice-command", data=base.block(i), headers=headers)
            self.assertEqual((await response.json())["answer"], result)
            self.assertEqual(len(self.up.requests), i)
            playback = await self.client.post("/api/audio/tts", headers=headers, json={"text":result})
            self.assertEqual(await playback.read(), cue_wav())
            self.h.sound.until = 0
            self.assertEqual(said, [result]*i)

    async def test_intended_repetition_and_unrelated_questions_are_retained(self):
        from app.dialogue import direct_answer
        question = "Wie sieht das aus?"
        for prompt, raw in (
            (question, "Genau. Genau."), (question, "Er ist blau. Was noch?"),
            (question, "Der Becher ist blau. Der Becher ist grün."),
            (question, "Das Modell wurde von Beispielwerke entwickelt."),
            (question, "Ich bin ein Assistent von Beruf und müde."),
            (question, "Die Aussage lautet „Ich bin eine KI von Beispielwerke.“"),
            ("Wiederhole die Farbe zweimal?", "Er ist blau. Er ist blau."),
            ("Wer hat dich entwickelt?", "Ich wurde von Beispielwerke entwickelt."),
            ("Übersetze diese Aussage.", "Ich bin ein Modell von Beispielwerke."),
        ):
            self.assertEqual(direct_answer(prompt, raw), raw)

    async def test_unrelated_banana_postscript_in_voice_and_split_fast_stream(self):
        question = "Was weißt du über Bananen?"
        raw = BANANAS + " " + CREDIT
        self.up.message = {"content": raw.rstrip(".")}
        self.assertEqual(await commands.conversation(self.front, question), BANANAS)
        self.up.answer = list(raw)
        response = await self.post("chat", prompt=question, mode="fast")
        rows = [json.loads(d) async for d in events(response.content) if d != b"[DONE]"]
        self.assertEqual("".join(r.get("text", "") for r in rows), BANANAS)
        self.assertEqual(self.front.sessions[self.sid]["history"][-1][1]["content"], BANANAS)

    async def test_unasked_model_introductions_do_not_displace_the_answer(self):
        long = "Drei plus vier. " * 32
        for raw, expected in (
            ("Ich bin eine KI von Liquid AI. " + SEVEN, SEVEN),
            ("Ich bin JARVIS, ein von LiquidAI entwickelter KI-Assistent. " + SEVEN, SEVEN),
            ("Ich basiere auf einer KI von Liquid. " + long, long[:380].rstrip()),
            ("Hintergrund.</think>Ich bin ein Sprachmodell, das von Liquid AI entwickelt wurde. " + SEVEN, SEVEN),
            ("Sehr, sehr gut. Ich wurde von Liquid AI trainiert. Weiter. Weiter.", "Sehr, sehr gut. Weiter. Weiter."),
            ("Als KI von Liquid AI kann ich dir sagen, dass es sieben sind.",
             "Ich kann dir sagen, dass es sieben sind."),
            (SEVEN + " Ich bin ein LFM von Liquid AI. Das hat aber nichts mit der Rechnung zu tun.", SEVEN),
            ("Ich bin ein LFM von Liquid AI, aber Bananen wachsen an Stauden.", "Bananen wachsen an Stauden."),
            ("Ich bin ein LFM von Liquid AI. Das hat nichts mit Bananen zu tun. " + BANANAS, BANANAS),
            ("Das hat nichts mit Bananen zu tun. " + SEVEN, "Das hat nichts mit Bananen zu tun. " + SEVEN),
            (SEVEN + " Ich bin ein KI-Modell von Liquid AI.", SEVEN),
            ("Ich bin eine KI von Liquid AI.", "Dazu habe ich keine passende Antwort."),
        ):
            with self.subTest(raw=raw):
                self.up.message = {"content": raw}
                self.assertEqual(await commands.conversation(self.front, QUESTION, HISTORY), expected)
        prompt = self.up.requests[-1][1]["messages"][0]["content"]
        self.assertIn("nur auf ausdrückliche Nachfrage", prompt)
        self.assertNotIn("Liquid", prompt)

    async def test_explicit_questions_quotes_and_real_subjects_stay_intact(self):
        intro = "Ich bin eine KI von Liquid AI."
        for question, raw in (
            ("Auf welchem Modell basierst du?", intro),
            ("Bist du ein LFM von Liquid AI?", "Ich bin ein LFM von Liquid AI."),
            ("Zitiere die Antwort zu den Bananen.", BANANAS + " " + CREDIT),
            ("Wer hat dich entwickelt?", "Ich wurde von Liquid AI entwickelt."),
            ("Was ist Liquid AI?", "Liquid AI entwickelt Sprachmodelle."),
            ("Übersetze ins Deutsche", intro),
            (QUESTION, "Das Zitat lautet „Ich bin eine KI von Liquid AI.“"),
            (QUESTION, "Ich bin mit dem Liquid zufrieden. Ich habe eine Frage zu Liquid AI."),
            (QUESTION, "Ich bin ein Assistent in dieser Geschichte. " + SEVEN),
        ):
            with self.subTest(question=question, raw=raw):
                self.up.message = {"content": raw}
                self.assertEqual(await commands.conversation(self.front, question), raw)
        for message in ({"content": intro+" Passwort geheim"}, {"content":intro, "tool_calls":[{}]}):
            self.up.message = message
            with self.assertRaises(ValueError):
                await commands.conversation(self.front, QUESTION)

    async def test_provider_intro_split_across_chat_chunks_is_never_sent_or_remembered(self):
        self.up.answer = ["Entwurf.</th", "ink>Ich bin ein KI-", "Assistent von Li", "quid AI. ", SEVEN]
        response = await self.post("chat", prompt=QUESTION, mode="fast")
        rows = [json.loads(d) async for d in events(response.content) if d != b"[DONE]"]
        self.assertEqual("".join(r.get("text", "") for r in rows), SEVEN)
        self.assertEqual(self.front.sessions[self.sid]["history"][-1][1]["content"], SEVEN)
        self.up.answer = ["Acht."]
        await (await self.post("chat", prompt="Und vier plus vier?", mode="fast")).read()
        messages = self.up.requests[-1][1]["messages"]
        self.assertIn("nur auf ausdrückliche Nachfrage", messages[0]["content"])
        self.assertNotIn("Liquid", str(messages))

    async def test_model_followup_returns_only_final_answer(self):
        for raw, expected in (
            (SEVEN + "</think>" + SEVEN, SEVEN),
            ("Vorläufiger Entwurf.</think>Die Antwort ist sieben.", "Die Antwort ist sieben."),
            ("<think>Verborgener Abschnitt</think>Die Antwort ist sieben.", "Die Antwort ist sieben."),
        ):
            with self.subTest(raw=raw):
                self.up.message = {"content": raw}
                answer = await commands.conversation(self.front, QUESTION, HISTORY)
                self.assertEqual(answer, expected)
                payload = self.up.requests[-1][1]
                self.assertEqual(payload["messages"][1:3], HISTORY)
                self.assertEqual(payload["model"], "chat-default")
                self.assertEqual(payload["temperature"], .2)
                self.assertEqual(payload["max_tokens"], 160)
                self.assertFalse(payload["stream"])
                self.assertFalse(payload["chat_template_kwargs"]["enable_thinking"])

    async def test_limit_applies_to_final_speech_only_and_guards_remain(self):
        long = "Drei plus vier. " * 50
        self.up.message = {"content": "Vorläufig. " * 800 + "</think>" + long}
        self.assertEqual(await commands.conversation(self.front, QUESTION), long[:380].rstrip())
        for message in (
            {"content": SEVEN, "tool_calls": [{"type":"function"}]},
            {"content": SEVEN, "function_call": {"name":"write"}},
            {"content": "Entwurf.</think>Passwort geheim"},
            {"content": "Entwurf.</thi"}, {"content": "Entwurf.</think>https://example.invalid"},
        ):
            self.up.message = message
            with self.subTest(message=message), self.assertRaises(ValueError):
                await commands.conversation(self.front, QUESTION)
        for content in (None, "", "Entwurf.</think>  ", "<think>intern"):
            self.up.message = {"content": content, "reasoning_content": "intern"}
            with self.subTest(content=content), self.assertRaises(NoFinalAnswer):
                await commands.conversation(self.front, QUESTION)

    async def record_speech(self):
        said = []

        async def synthesize(req):
            said.append(await req.text())
            return web.Response(body=cue_wav(), content_type="audio/wav")

        service = web.Application()
        service.router.add_post("/tts", synthesize)
        server = await self.listen(service)
        self.startpatch(patch.object(ui, "VOICE", str(server.make_url("/")).rstrip("/")))
        return said

    async def test_verified_followups_use_the_same_text_everywhere(self):
        self.h.selection.delay = .001
        self.bypass_signal()
        person = self.h.vault.enroll(self.p, profiles.details(dict(
            base.fields(), rights=["context"])), base.references())
        await self.arm()
        said = await self.record_speech()
        headers = {**self.origin, "X-B1-Voice": self.h.serial}
        answers = []
        for i, (question, raw, expected) in enumerate((
            (HISTORY[0]["content"], HISTORY[1]["content"], HISTORY[1]["content"]),
            (QUESTION, SEVEN + "</think>" + SEVEN, SEVEN),
            ("Und vier plus vier?", "Entwurf.</think>Ich bin eine KI von Liquid AI. **Acht.** Acht.", "Acht. Acht."),
            ("Und fünf plus fünf?", "<think>intern</think>Zehn.", "Zehn."),
        ), 1):
            self.text = question
            self.up.message = {"content": raw, "reasoning_content": "intern"}
            follow = self.h.dialog.token("browser/0")
            self.assertEqual(bool(follow), i > 1)
            response = await self.client.post("/api/voice-command", data=base.block(i),
                                              headers={**headers, "X-B1-Follow": follow})
            result = await response.json()
            self.assertEqual(result, {"answer": expected, "voiceRoute": "fast"})
            previous = [m["content"] for m in self.up.requests[-1][1]["messages"] if m["role"]=="assistant"]
            self.assertEqual(previous, answers[-3:])
            answers.append(expected)
            saved = self.h.dialog.history[(self.p, person, "browser/0")][1]
            self.assertEqual([a for _, a in saved], answers[-3:])
            r = await self.client.post("/api/audio/tts", headers=headers, json={"text":result["answer"]})
            self.assertEqual(await r.read(), cue_wav())
            self.assertEqual(said, answers)
            self.assertTrue(self.h.sound.muted())
            self.assertIsNotNone(self.h.sound.playing)
            self.h.sound.until = 0  # End simulated playback before the next synthetic input.
        self.assertEqual(self.started.count("speaker"), 4)
        self.assertEqual(self.started.count("stt"), 4)
        self.text = "Und sechs plus sechs?"
        self.up.message = {"content": "Vertraulicher Entwurf.</think> "}
        follow = self.h.dialog.token("browser/0")
        res = await self.client.post("/api/voice-command", data=base.block(10),
                                     headers={**headers, "X-B1-Follow":follow})
        failure = await res.json()
        self.assertEqual(failure["answer"], "")
        self.assertIn("retry", failure)
        self.assertNotIn("Entwurf", str(failure))
        self.assertEqual([a for _, a in saved], answers[-3:])
        self.assertFalse(self.h.dialog.token("browser/0"))
        empty = await self.client.post("/api/audio/tts", headers=headers, json={"text":"Entwurf.</think>"})
        self.assertEqual(empty.status, 422)
        self.assertEqual(said, answers)

    async def test_verified_listener_plays_one_answer_and_blocks_echo(self):
        person = self.h.vault.enroll(self.p, profiles.details(dict(
            base.fields(), rights=["context"])), base.references())
        await self.arm()
        self.text = QUESTION
        self.up.message = {"content": "Entwurf.</think>" + SEVEN}
        said = await self.record_speech()
        self.startpatch(patch.object(listener, "URL", str(self.site.make_url("/api/"))))
        with patch.object(listener, "output", AsyncMock()) as playback:
            async with ClientSession(headers=auth(secret("device"))) as http:
                await listener.answer(http, clip(100), self.h.serial)
                self.assertTrue(self.h.sound.muted())
                await listener.answer(http, clip(100, 11), self.h.serial)
            playback.assert_awaited_once()
        self.assertEqual(self.started.count("speaker"), 1)
        self.assertEqual(said, [SEVEN])
        self.assertEqual(list(self.h.dialog.history[(self.p, person, "device")][1]), [(QUESTION, SEVEN)])

    async def test_classic_listener_drops_failed_and_interrupted_streams(self):
        async def transcribe(req):
            return web.json_response({"text": QUESTION})

        async def chat(req):
            return web.Response(body=body, content_type="text/event-stream")

        service = web.Application()
        service.router.add_post("/audio/stt", transcribe)
        service.router.add_post("/chat", chat)
        server = await self.listen(service)
        self.startpatch(patch.object(listener, "URL", str(server.make_url("/"))))
        done = b"data: [DONE]\n\n"
        for tail, expected in ((done, SEVEN), (b"", None), (b'data: {"error":"aborted"}\n\n'+done, None)):
            body = b'data: {"text":"Drei plus vier ergibt sieben."}\n\n' + tail
            with self.subTest(tail=tail):
                self.assertEqual(await listener.classic(self.front.http, clip(100)), expected)

    async def test_planner_text_json_and_tool_rejection(self):
        plan = self.front.desk.plan
        self.up.message = {"content": "Entwurf.</think>Hier <think>intern</think>ist das Ergebnis."}
        self.assertEqual(await plan.model("fast", "system", "question"), "Hier ist das Ergebnis.")
        self.assertEqual(await plan.model("analysis", "system", "question"), "Hier ist das Ergebnis.")
        obj = {"steps": [{"question": "Vergleiche 2 < 3", "needs": [], "model": "fast"}]}
        self.up.message = {"content": "Entwurf.</think>" + json.dumps(obj)}
        before = len(self.up.requests)
        with self.assertRaises(ValueError):
            await plan.model("fast", "system", "question", planner.PLAN)
        self.assertEqual(await plan.decompose(QUESTION), planner.split(QUESTION))
        self.assertEqual(len(self.up.requests), before)
        self.qualified_selection()
        self.assertEqual(await plan.model("fast", "system", "question", planner.PLAN), obj)
        self.assertEqual(self.up.requests[-1][0], "strata")
        for message in ({"content": "Entwurf.</think>"}, {"content": "<think>intern"},
                        {"content": SEVEN, "tool_calls": [{"type":"function"}]}):
            self.up.message = message
            with self.assertRaises(ValueError):
                await plan.model("fast", "system", "question")

    async def test_fast_sse_never_sends_or_saves_a_provisional_prefix(self):
        for chunks, expected in (
            (["Entwurf. ", "</th", "ink>", SEVEN, "</thin", "k>", "Drei plus ", "vier ergibt sieben."], SEVEN),
            (list("A<think>intern<reasoning>x</reasoning></think>B"), "AB"),
            (["Sehr, ", "sehr gut. ", "Sehr, sehr gut."], "Sehr, sehr gut. Sehr, sehr gut."),
            (["Entwurf.", "</think>"], ""),
            (["Entwurf.", "</thi"], ""),
            (["<thin", "k>intern"], ""),
        ):
            self.up.answer = chunks
            before = list(self.front.sessions[self.sid]["history"])
            response = await self.post("chat", prompt=QUESTION, mode="fast")
            records = [d async for d in events(response.content)]
            self.assertEqual(records[-1], b"[DONE]")
            rows = [json.loads(d) for d in records[:-1]]
            self.assertEqual(rows[0], {"route":"fast"})
            self.assertEqual("".join(r.get("text", "") for r in rows), expected)
            self.assertEqual(any("error" in r for r in rows), not expected)
            saved = self.front.sessions[self.sid]["history"]
            if expected:
                self.assertEqual(saved[-1][1]["content"], expected)
            else:
                self.assertEqual(before, saved)

    async def test_analysis_still_streams_and_late_orphan_does_not_commit(self):
        release = asyncio.Event()

        async def stream(req):
            response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await response.prepare(req)
            for value in ("<thi","nk>intern</thi","nk>Erster Satz."):
                await response.write(chunk({"content": value}))
            await release.wait()
            for value in ("</th", "ink>Zweiter Satz."):
                await response.write(chunk({"content": value}))
            await response.write(b"data: [DONE]\n\n")
            return response

        server = web.Application()
        server.router.add_post("/v1/chat/completions", stream)
        target = await self.listen(server)
        self.front.cache = (float("inf"), dict(hermes=True, quality=True))
        with patch.object(ui, "HERMES", str(target.make_url("/")).rstrip("/")):
            response = await self.post("chat", prompt=QUESTION, mode="analysis")
            rows = events(response.content)
            try:
                self.assertEqual(json.loads(await anext(rows)), {"route":"analysis"})
                piece = await asyncio.wait_for(anext(rows), 3)
                self.assertEqual(json.loads(piece), {"text":"Erster Satz."})
            finally:
                release.set()
            rest = [r async for r in rows]
            self.assertEqual(rest[-1], b"[DONE]")
            self.assertIn("error", json.loads(rest[0]))
            self.assertNotIn(b"Zweiter", b"".join(rest))
            self.assertFalse(self.front.sessions[self.sid]["history"])
