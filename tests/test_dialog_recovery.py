"""Interrupted turns must not withdraw a different answer. All inputs are synthetic."""
import base64
import time
import unittest
from unittest.mock import AsyncMock, patch

from app.speakers import commands
from test_speakers import Rig, block


FIRST = "In einer Schachtel sind vier rote Knöpfe. Welche Farbe haben sie?"
RED = "Die Knöpfe sind rot."
SECOND = "Wie viel Reis brauche ich pro Portion?"
RICE = "Fünfzig Gramm Reis."
EDIT = "Korrektur, es sind nur zwei Portionen. Wie viel Reis brauche ich?"
FIXED = "Einhundert Gramm Reis."


class DeliveryScope(unittest.TestCase):
    def test_scoped_removal_and_no_renewal(self):
        from types import SimpleNamespace
        from app.speakers.dialog import Dialogue, MissingReference
        store = Dialogue()

        def reserve(project, ident, channel):
            ctx = SimpleNamespace(project=project, ident=ident, channel=channel, check=lambda: None)
            store.reserve(ctx)
            return ctx

        first = reserve("demo", "one", "browser")
        repeat = reserve("demo", "one", "room")
        repeat.edit = "repeat"
        other = reserve("demo", "two", "room")
        project = reserve("second", "one", "browser")
        store.forget("demo", "one")
        for cancelled in (first, repeat):
            store.reserve(cancelled)
            with self.assertRaises(MissingReference):
                store.validate_delivery(cancelled)
        store.validate_delivery(other)
        store.validate_delivery(project)
        store.disconnect("room")
        with self.assertRaises(MissingReference):
            store.validate_delivery(other)
        newer = reserve("second", "one", "browser")
        with self.assertRaises(MissingReference):
            store.validate_delivery(project)
        store.validate_delivery(newer)
        store.reset()
        with self.assertRaises(MissingReference):
            store.validate_delivery(newer)
        self.assertFalse(store.deliveries)


class Recovery(Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = .001
        self.bypass_signal()
        self.person = self.register(rights=["context", "handoff", "research", "autoWeb"])
        await self.arm("browser", "device", "term/labor")
        self.key = self.p, self.person, "browser/0"
        self.i = 0

    async def turn(self, text, reply="OK", reason="stop", *, device=False):
        self.text = text
        self.i += 1
        # Simulate the six-second replay window between deliberately repeated questions.
        self.h.last_words = {key: when - 7 for key, when in self.h.last_words.items()}
        self.up.message = {"content": reply}
        self.up.finish_reason = reason
        response = await self.speak(self.i, device=device)
        self.assertEqual(response.status, 200)
        return await response.json()

    async def test_changed_departure_time_is_not_a_start_command(self):
        for phrase in ("Korrektur, er startet nur zehn Minuten später als geplant. Wann ist die Ankunft?",
                       "Ich meinte, der Bus startet 15 Minuten früher. Wann kommt er an?",
                       "Bitte Korrektur, er startet zehn Minuten später. Wann kommt er an?",
                       "Korrektur, sie startet eine Stunde später."):
            self.assertEqual(commands.parse(phrase).name, "dialog")
        for phrase in ("Startet den Rechner", "Korrektur, starte den Bus",
                       "Kor,rek,tur, er startet zehn Minuten später.",
                       "Korrektur, er startet den Rechner später",
                       "Korrektur, er startet zehn Minuten früher und schalte das Gerät ein",
                       "Korrektur, er startet 12 Minuten später. Starte die Anlage."):
            with self.assertRaises(ValueError):
                commands.parse(phrase)
        self.assertEqual(commands.parse("Starte einen Timer auf fünf Minuten").name, "timer")
        await self.turn("Der Zug fährt um neun. Die Fahrt dauert eine Stunde. Wann ist die Ankunft?", "Um zehn.")
        with (patch("app.speakers.semantic.classify", AsyncMock(side_effect=AssertionError("no selection"))),
              patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web")))):
            result = await self.turn("Korrektur, er startet nur zehn Minuten später. Wann kommt er an?", "Um zehn nach zehn.")
        self.assertEqual(result["answer"], "Um zehn nach zehn.")
        self.assertEqual(len(self.up.requests), 2)
        self.assertNotIn("tools", self.up.requests[-1][1])
        self.assertFalse(self.h.pending or self.h.timers)

    async def test_correction_after_success_replaces_only_the_right_pair(self):
        await self.turn(FIRST, RED)
        await self.turn(SECOND, RICE)
        self.assertEqual((await self.turn(EDIT, FIXED))["answer"], FIXED)
        prompt = [row["content"] for row in self.up.requests[-1][1]["messages"][1:]]
        self.assertEqual(prompt, [FIRST, RED, SECOND, "Die vorige Antwort wurde zurückgezogen.", EDIT])
        self.assertEqual(list(self.h.dialog.history[self.key][1]), [(FIRST, RED), (EDIT, FIXED)])

    async def check_gap(self, value, reason):
        await self.turn(FIRST, RED)
        until, saved = self.h.dialog.history[self.key]
        self.assertEqual((await self.turn(SECOND, value, reason))["answer"], "")
        before = len(self.up.requests)
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))) as fetch:
            for question in (EDIT, "Nein, ich meinte nur zwei Portionen.",
                             "Bitte Korrektur, er startet zehn Minuten später. Wann kommt er an?",
                             "Bitte, ich meinte drei Portionen.", "Bitte, nein, ich meinte vier Portionen."):
                body = await self.turn(question, FIXED)
                self.assertEqual(body["answer"], "")
                self.assertIn("vollständige Frage", body["retry"])
            fetch.assert_not_awaited()
        self.assertEqual(len(self.up.requests), before)
        self.assertEqual(self.h.dialog.history[self.key], (until, saved))
        self.assertEqual(list(saved), [(FIRST, RED)])
        self.assertNotIn(SECOND, str(self.h.dialog.history))
        self.assertEqual((await self.turn(SECOND, RICE))["answer"], RICE)
        prompt = [row["content"] for row in self.up.requests[-1][1]["messages"][1:]]
        self.assertEqual(prompt, [FIRST, RED, SECOND])
        self.assertEqual((await self.turn(EDIT, FIXED))["answer"], FIXED)
        self.assertEqual(list(self.h.dialog.history[self.key][1]), [(FIRST, RED), (EDIT, FIXED)])

    async def test_identical_immediate_replay_is_still_suppressed(self):
        await self.turn(SECOND, None)
        immediate = await self.speak(2)
        self.assertEqual((await immediate.json())["answer"], "")
        self.assertEqual(len(self.up.requests), 1)
        self.i = 2
        self.assertEqual((await self.turn(SECOND, RICE))["answer"], RICE)
        self.assertEqual(len(self.up.requests), 2)

    async def test_truncated(self):
        await self.check_gap(RICE, "length")

    async def test_missing(self):
        await self.check_gap(None, "stop")

    async def test_withheld(self):
        await self.check_gap("Das Kennwort lautet Platzhalter.", "stop")

    async def test_failed_first_turn_and_expired_pairs_have_no_replacement(self):
        await self.turn(FIRST, RED, "length")
        self.assertFalse(self.h.dialog.history)
        self.assertIn("vollständige Frage", (await self.turn(EDIT))["retry"])
        await self.turn(FIRST, RED)
        self.h.dialog.history[self.key] = (0, self.h.dialog.history[self.key][1])
        self.assertIn("vollständige Frage", (await self.turn(EDIT))["retry"])
        self.assertFalse(self.h.dialog.history)
        self.assertEqual(len(self.up.requests), 2)

    async def topic_during_removal(self, *, clear):
        await self.turn(SECOND, RICE)
        topic = "Anderes Thema, " + FIRST

        async def late(front, text, history, *args, **kwargs):
            self.assertEqual(history, [])
            self.assertEqual(text, FIRST)
            if clear:
                self.h.dialog.forget(self.p, self.person)
            else:
                self.h.dialog.history[self.key] = (0, self.h.dialog.history[self.key][1])
            return RED

        with (patch.object(self.h.optimizer, "feedback") as feedback,
              patch.object(commands, "conversation", late)):
            body = await self.turn(topic)
        if clear:
            self.assertFalse(body["answer"])
            self.assertFalse(self.h.dialog.history)
            feedback.assert_not_called()
        else:
            self.assertEqual(body["answer"], RED)
            self.assertEqual(list(self.h.dialog.history[self.key][1]), [(topic, RED)])
            feedback.assert_called_once()

    async def test_new_topic_survives_expiry_of_an_unused_pair(self):
        await self.topic_during_removal(clear=False)

    async def test_new_topic_still_respects_an_explicit_clear(self):
        await self.topic_during_removal(clear=True)

    async def test_expiry_during_correction_never_trains_the_optimizer(self):
        await self.turn(SECOND, RICE)

        async def late(*args, **kwargs):
            self.h.dialog.history[self.key] = (0, self.h.dialog.history[self.key][1])
            return FIXED

        with (patch.object(self.h.optimizer, "feedback") as feedback,
              patch.object(commands, "conversation", late)):
            body = await self.turn(EDIT, FIXED)
        self.assertIn("vollständige Frage", body["retry"])
        self.assertEqual(body["answer"], "")
        self.assertFalse(self.h.dialog.history)
        feedback.assert_not_called()
        await self.turn(SECOND, RICE)
        with patch.object(self.h.optimizer, "feedback") as feedback:
            self.assertEqual((await self.turn(EDIT, FIXED))["answer"], FIXED)
        feedback.assert_called_once()

    async def test_gap_is_local_and_does_not_survive_new_topic_or_revocation(self):
        await self.turn(FIRST, RED)
        await self.turn(SECOND, RICE, device=True)
        await self.turn(SECOND, RICE, "length")
        self.assertEqual((await self.turn(EDIT, FIXED, device=True))["answer"], FIXED)
        self.assertIn("vollständige Frage", (await self.turn(EDIT))["retry"])
        await self.turn("Neues Thema, wie hoch fliegt ein Ballon?", "Das hängt vom Ballon ab.")
        self.assertEqual(len(self.up.requests[-1][1]["messages"]), 2)
        self.assertNotIn(FIRST, str(self.h.dialog.history))
        await self.turn("Welche Farbe hat er?", "Rot.", "length")
        serial = self.h.serial
        await self.control("stop")
        self.assertFalse(self.h.dialog.history)
        await self.arm()
        self.text = EDIT
        self.assertEqual((await self.speak(9, serial=serial)).status, 403)
        self.assertFalse(self.h.dialog.history)

    async def room_delayed(self, *, clear):
        from aiohttp import web
        from app import web as ui

        await self.turn(SECOND, RICE)
        await self.turn("Gespräch mitnehmen")
        display = self.front.desk.world.displays
        room = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")
        self.startpatch(patch.object(display, "access", return_value=(view, None)))
        generated = []

        async def reject(request):
            generated.append(await request.text())
            if clear:
                self.h.dialog.forget(self.p, self.person)
                return web.Response(body=b"x" * 100)
            return web.Response(status=503)

        server = web.Application()
        server.router.add_post("/tts", reject)
        endpoint = await self.listen(server)
        self.startpatch(patch.object(ui, "VOICE", str(endpoint.make_url("/")).rstrip("/")))

        async def say(text, audio):
            self.i += 1
            self.text = text
            return (await display.speak(room, base64.b64encode(block(self.i)).decode(), output=audio))["text"]

        self.assertIn("übernommen", await say("Gespräch hier fortsetzen", False))
        self.up.message = {"content": FIXED}
        with patch.object(self.h.optimizer, "feedback") as feedback:
            with self.assertRaises(ValueError):
                await say(FIRST if clear else EDIT, True)
            self.assertEqual(generated, [FIXED])
            if clear:
                self.assertFalse(self.h.dialog.history)
            else:
                self.assertEqual(list(next(iter(self.h.dialog.history.values()))[1]), [(SECOND, RICE)])
                self.assertIn("vollständige Frage", await say("Ich meinte zwei Portionen.", False))
            feedback.assert_not_called()
        self.assertEqual(len(self.up.requests), 2)
        display.release_wake(room)

    async def test_room_synthesis_failure_does_not_commit_a_correction(self):
        await self.room_delayed(clear=False)

    async def test_room_clear_before_synthesis_ends(self):
        await self.room_delayed(clear=True)

    async def test_failed_correction_and_handoff_preserve_only_delivered_content(self):
        await self.turn(FIRST, RED)
        await self.turn(SECOND, RICE)
        await self.turn(EDIT, FIXED, "length")
        await self.turn("Gespräch mitnehmen")
        display = self.front.desk.world.displays
        room = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")
        self.startpatch(patch.object(display, "access", return_value=(view, None)))

        async def speak(text):
            self.i += 1
            self.text = text
            return (await display.speak(room, base64.b64encode(block(self.i)).decode(), output=False))["text"]

        self.assertIn("übernommen", await speak("Gespräch hier fortsetzen"))
        self.assertNotIn(self.key, self.h.dialog.history)
        self.assertIn("vollständige Frage", await speak("Ich meinte zwei Portionen."))
        self.assertEqual(len(self.up.requests), 3)
        self.assertEqual(list(next(iter(self.h.dialog.history.values()))[1]), [(FIRST, RED), (SECOND, RICE)])
        display.release_wake(room)
