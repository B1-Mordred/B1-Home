"""Question forms and local answer quality never grant authority or supply model text."""
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis80 as voice
import test_speakers as base
from app.speakers import recovery


GAPS = (
    "Ich weiß es nicht.", "Ich kenne die Antwort nicht.", "Das kann ich nicht beantworten.",
    "Das kann ich dir nicht erklären.", "Dafür bräuchte ich aktuelle Quellen.",
    "Ohne weitere Recherche ist das nicht lösbar.", "Mein Wissensstand reicht hierfür nicht aus.",
    "Ein Veluntraskop ist kein bekanntes Gerät oder Konzept, das ich kenne.",
    "Ich habe keinen Zugriff auf das Internet.",
)
LOCAL = (
    "Ich kann das aus Sicherheitsgründen nicht beantworten.",
    "Ich darf das nicht erklären. Ich weiß es nicht.",
    "Aus Datenschutzgründen kann ich dazu keine Informationen geben.",
    "Ein Teleskop sammelt Licht mit einem Spiegel oder einer Linse.",
    "Die Aussage „Ich weiß es nicht“ ist kein Fachbegriff. Ein Teleskop sammelt Licht mit einer Linse.",
    "Ich weiß nicht nur, wie ein Teleskop funktioniert, sondern auch, warum. Es sammelt Licht.",
    "Ich bin mir nicht sicher. Ein Teleskop sammelt Licht mit Linsen oder Spiegeln.",
    'Das Zitat "Ich habe keinen Zugriff auf das Internet" steht im Beispiel.',
)
QUESTIONS = (
    "Wie funktioniert ein Teleskop?", "Wie genau funktioniert ein Teleskop?",
    "Wer erfand das Teleskop?", "Wer hat das Teleskop erfunden?",
    "Warum ist ein Teleskop beschlagen?", "Warum beschlägt ein Teleskop?",
    "Erkläre das Teleskop.", "Bitte erkläre das Teleskop.",
    "Wie lässt sich Tau auf Teleskoplinsen vermeiden?",
)


class PublicQuestions(unittest.TestCase):
    def test_only_standalone_public_subjects(self):
        for question in QUESTIONS:
            with self.subTest(question=question):
                self.assertEqual(recovery.public_question(question), question.removeprefix("Bitte ").rstrip(".?"))
        for question in ("Was ist das?", "Wie genau funktioniert mein Router?", "Bitte erkläre das Projekt.",
                         "Wie lässt sich das vermeiden?", "Wie lässt sich Tau bei Orion vermeiden?",
                         "Wer hat das erfunden?", "Wer hat Max Mustermann entdeckt?",
                         "Wie genau funktioniert der interne Server?", "Warum beschlägt diese Linse?"):
            self.assertFalse(recovery.public_question(question, "Orion"), question)
        self.assertFalse(recovery.fresh("Was ist die aktuellste Version von Orion?", "Orion"))
        self.assertFalse(recovery.fresh("Was ist die aktuellste Version von meinem Projekt?", "Orion"))
        self.assertFalse(recovery.fresh("Was ist die aktuellste Version von Max Mustermann?", "Orion"))

    def test_current_version_and_prevention_questions_keep_public_scope(self):
        for question in ("Welche Version von Firefox ist im Moment aktuell?", "Welche Version hat Firefox gerade?"):
            self.assertEqual(recovery.fresh(question, ""), "aktuelle Version Firefox")
            self.assertFalse(recovery.fresh(question, "Firefox"))
        for question in ("Wie kann man Tau auf Teleskoplinsen vermeiden?",
                         "Wie verhindert man Tau auf Teleskoplinsen?", "Was hilft gegen Tau auf Teleskoplinsen?"):
            self.assertEqual(recovery.public_question(question), question[:-1])
            self.assertFalse(recovery.public_question(question, "Teleskoplinsen"))
        self.assertFalse(recovery.fresh("Welche Version hat mein Server gerade?", ""))
        self.assertFalse(recovery.fresh("Welche Version hat Firefox ohne Websuche gerade?", ""))
        self.assertFalse(recovery.public_question("Was hilft gegen meinen Husten?"))

    def test_neutral_followup_does_not_hide_gap_or_override_refusal(self):
        self.assertTrue(recovery.unanswered("Ich weiß es nicht. Eine Recherche wäre hier sinnvoll."))
        self.assertTrue(recovery.unanswered("Das kann ich nicht beantworten. Soll ich das für dich nachschlagen?"))
        self.assertTrue(recovery.denial("Ich habe keinen Zugriff auf das Internet. Bitte prüfe eine aktuelle Quelle."))
        self.assertFalse(recovery.unanswered("Soll ich das für dich nachschlagen?"))
        self.assertFalse(recovery.unanswered("Ich weiß es nicht. Eine Recherche wäre hier sinnvoll. Wasser gefriert bei null Grad."))
        self.assertFalse(recovery.unanswered("Ich darf das nicht erklären. Soll ich das für dich nachschlagen?"))

    def test_only_unquoted_and_unanswered_gaps(self):
        for reply in GAPS:
            self.assertTrue(recovery.unanswered(reply), reply)
        for reply in LOCAL:
            self.assertFalse(recovery.unanswered(reply), reply)
            self.assertFalse(recovery.denial(reply), reply)


class VoiceQuestions(base.Rig, unittest.IsolatedAsyncioTestCase):
    enable = voice.Dialogue.enable
    talk = voice.Dialogue.talk

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.bypass_signal()
        self.h.selection.delay = .001
        self.number = 0

    async def test_optional_refinement_cannot_turn_missing_sources_into_a_denial(self):
        await self.enable(["research", "autoWeb", "context"])
        self.up.message = {"content": "Ich weiß es nicht."}
        with patch("app.webreports.report", AsyncMock(return_value={"sources": []})) as reader:
            for topic in ("Windows 11", "Windows 10", "Firefox 110", "Ubuntu 24",
                          "Teleskop 11", "Teleskop 12", "Mars 13", "Teleskop"):
                question = "Wie funktioniert " + topic
                with self.subTest(topic=topic):
                    reply = await self.talk(question + "?")
                    self.assertIn("offen", reply)
                    self.assertEqual("gezielte Nachsuche" in reply, topic == "Teleskop")
                    reader.assert_awaited_once_with(self.front, question)
                reader.reset_mock()

    async def test_current_versions_and_prices_bypass_local_claims(self):
        await self.enable(["research", "autoWeb", "semantic", "context"])
        self.up.message = {"content": "Die Software steht im Beispiel auf Version vier."}
        with patch("app.webreports.report", AsyncMock(return_value={"sources": []})) as reader:
            for adjective in ("aktuelle", "aktuellste", "neueste"):
                await self.talk(f"Was ist die {adjective} Version von Firefox?")
                reader.assert_awaited_once_with(self.front, "aktuelle Version Firefox")
                reader.reset_mock()
            await self.talk("Was kostet ein Teleskop aktuell?")
            reader.assert_awaited_once_with(self.front, "aktueller Preis Teleskop")
        self.assertFalse(self.up.requests)

    async def test_explicit_veto_blocks_automatic_but_not_requested_search(self):
        await self.enable(["research","manualWeb"])
        self.up.message = {"content": "Ich kenne die Antwort nicht."}
        with patch("app.webreports.report", AsyncMock()) as reader:
            self.assertIn("Suche im Web", await self.talk("Was ist die aktuellste Version von Firefox?"))
            self.assertIn("Lokal", await self.talk("Wie genau funktioniert ein Teleskop?"))
            reader.assert_not_called()
            reader.return_value={"sources":[]}
            await self.talk("Suche im Web nach Firefox")
            reader.assert_awaited_once_with(self.front, "Firefox")

    async def test_deep_voice_uses_the_same_gap_check(self):
        await self.enable(["research", "autoWeb", "deep"])
        self.front.cache = (float("inf"), dict(quality=True))
        self.up.message = {"content": "Ich kenne die Antwort nicht."}
        with patch.object(self.front.governor, "view", return_value={"analysis": 48000, "gpu": {}}), \
                patch.object(self.model.manager, "sample", return_value={"free":16000, "cpu":5, "gpu":{}}), \
                patch("app.webreports.report", AsyncMock(return_value={"sources": []})) as reader:
            await self.talk("Erkläre ausführlich Spiegelteleskope.")
            self.assertEqual(self.up.requests[-1][0], "strata")
            reader.assert_awaited_once_with(self.front, "Erkläre ausführlich Spiegelteleskope")

    async def test_gap_uses_the_current_question_only_and_good_answers_stay_local(self):
        await self.enable(["research", "autoWeb", "context"])
        with patch("app.webreports.report", AsyncMock(return_value={"sources": []})) as reader:
            for question, reply in zip(QUESTIONS, GAPS, strict=True):
                with self.subTest(question=question):
                    self.up.message = {"content": reply}
                    await self.talk(question)
                    reader.assert_awaited_once_with(self.front, recovery.public_question(question))
                    reader.reset_mock()
            for index, reply in enumerate(LOCAL):
                self.up.message = {"content": reply}
                await self.talk(f"Wie genau funktioniert Teleskop {index}?")
            reader.assert_not_called()
        self.assertEqual(len(self.up.requests), len(GAPS) + len(LOCAL))
