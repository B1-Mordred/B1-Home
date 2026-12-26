from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_speakers as base
from app.speakers import transcript


class Recognition(unittest.TestCase):
    def test_synthetic_terms_and_word_scores(self):
        for term, score, expected in (("Polarlicht", .95, False), ("Polarlicht", .35, True),
                                      ("Bullerlicht", .49, True), ("Polarlich", .51, True),
                                      ("Bullerlicht", .95, False), ("Beispiel", float("nan"), True)):
            text = "Suche im Internet nach " + term + "."
            words = [SimpleNamespace(word="Suche", probability=.93),
                     SimpleNamespace(word=term, probability=score)]
            worker = Mock()
            worker.transcribe.return_value = (iter([SimpleNamespace(text=text, words=words)]), None)
            result = transcript.decode(worker, b"")
            self.assertEqual(result, dict(text=text, uncertain=expected))
            self.assertTrue(worker.transcribe.call_args.kwargs["word_timestamps"])


class SpeechClarity(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def test_uncertain_speech_cannot_reach_reader_or_model(self):
        self.bypass_signal()
        self.register(rights=["research","autoWeb"])
        await self.arm("browser")

        async def low_score(op, body):
            if op == "stt":
                return dict(text=self.text,uncertain=True)
            return await self.worker(op,body)

        self.h.worker.side_effect = low_score
        with patch("app.speakers.websearch.answer") as reader:
            for i,text in enumerate(("Suche im Internet nach Bullerlicht.",
                                     "Wie ist das Wetter heute in Berlin?",
                                     "Suche im Inventar nach M3.",
                                     "Buche vier M3-Schrauben aus.",
                                     "Ich bestätige die Buchung.",
                                     "Meine Anfrage lautet, suche im Internet nach Polarlich."),1):
                self.text = text
                result = await self.speak(i)
                self.assertEqual(result.status,200)
                self.assertEqual((await result.json())["answer"],transcript.REPEAT)
            reader.assert_not_awaited()
            self.assertFalse(self.up.requests)
