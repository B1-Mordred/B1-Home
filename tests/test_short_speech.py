"""Synthetic PCM and test vectors. No microphones or production profiles."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

import test_integration as integration
import test_speakers as base
from app import voice, web
from app.speakers import commands, hub, model, profiles, sound


def clip(count, seed=10, quiet=50):
    samples = np.random.default_rng(seed).normal(0, 2000, count * 320).astype("<i2")
    return samples.tobytes() + bytes(quiet * 640)


class Duration(unittest.TestCase):
    def test_silence_does_not_count_or_change_command_threshold(self):
        for n in (25, 30, 40, 47):
            with self.assertRaises(model.ShortSpeech):
                model.speech(clip(n))
            self.assertEqual(model.speech(clip(n), public_only=True)[1], n)
        self.assertEqual(model.speech(clip(48))[1], 48)
        with self.assertRaises(model.ShortSpeech):
            model.speech(clip(24), public_only=True)
        for raw in (bytes(64000), clip(26)[:-1], b"\xff\x7f" * 16000):
            with self.assertRaises(ValueError):
                model.speech(raw, public_only=True)

    def test_public_measurement_cannot_become_identity_or_enrollment(self):
        extractor = model.Extractor.__new__(model.Extractor)
        extractor.classify = Mock(return_value=False)
        extractor.vector = Mock(return_value=base.vector())
        with self.assertRaises(ValueError):
            extractor.public_sample(clip(32))
        extractor.vector.assert_not_called()
        extractor.classify.return_value = True
        proof = extractor.public_sample(clip(32))
        for enroll in (True, False):
            with self.assertRaises(ValueError):
                profiles.measurement(dict(proof, frames=100, segments=[]), enroll)
        for frames in (47, True, float("nan")):
            with self.assertRaises(ValueError):
                profiles.measurement(dict(base.measure(), frames=frames))
        with self.assertRaises(ValueError):
            profiles.measurement(dict(base.measure(), frames=84), True)
        with self.assertRaises(ValueError):
            extractor.public_sample(clip(48))

    def test_wake_returns_only_count_of_unprocessed_blocks(self):
        engine = voice.Speech.__new__(voice.Speech)
        engine.rooms, engine.np, engine.threshold = {}, np, 0.55
        detector = Mock()
        detector.predict.return_value = {"wake": 0.9}
        engine.new_wake = lambda: detector
        key = b"0" * 32
        engine.room("room-reset", key)
        self.assertFalse(engine.room("room-wake", key + bytes(2560))["awake"])
        self.assertEqual(engine.room("room-wake", key + bytes(2560 * 3)), {"awake": True, "tail": 2})
        self.assertEqual(detector.predict.call_count, 2)


class BrowserInput(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.register()
        await self.arm()
        self.h.selection.delay = 0.001
        # Exercise the real speech filter, HTTP status mapping, ranking, replay
        # protection and dispatch. Only the neural inference and ASR are doubles.
        self.extractor = model.Extractor.__new__(model.Extractor)
        self.extractor.classify = Mock(return_value=True)
        self.extractor.vector = Mock(return_value=base.vector())
        engine = voice.Speech.__new__(voice.Speech)
        engine.extractor = self.extractor
        with patch.object(voice, "key", integration.secret):
            service = voice.Worker(engine)
        self.addCleanup(service.verifier.shutdown)
        self.addCleanup(service.pool.shutdown)
        target = await self.listen(service.app())
        self.startpatch(patch.object(web, "VOICE", str(target.make_url("/")).rstrip("/")))

        async def route(op, body):
            if op == "stt":
                return await self.worker(op, body)
            self.started.append(op)
            return await hub.Speakers.worker(self.h, op, body)

        self.h.worker.side_effect = route

    async def send_clip(self, raw, slot="0", follow=""):
        headers = {**self.origin, "X-B1-Voice": self.h.serial,
                   "X-B1-Slot": slot, "X-B1-Follow": follow}
        return await self.client.post("/api/voice-command", data=raw, headers=headers)

    async def test_short_status_and_time_with_real_gate_and_no_private_context(self):
        self.text = "Status!"
        raw = clip(30)
        with patch.object(commands, "dispatch", side_effect=AssertionError):
            res = await self.send_clip(raw, "3")
            self.assertIn("lokal", (await res.json())["answer"])
            self.assertEqual(self.started[-3:], ["speaker", "speaker-public", "stt"])
            self.assertFalse(self.h.dialog.windows or self.h.dialog.history or self.up.requests)
            self.h.sound = sound.Sound()
            self.h.last_words.clear()
            self.assertFalse((await (await self.send_clip(raw)).json())["answer"])
            self.assertEqual(self.started.count("stt"), 1)
            self.h.sound = sound.Sound()
            self.text = "Uhrzeit"
            self.assertIn("Uhr", (await (await self.send_clip(clip(26, 42, 9))).json())["answer"])

    async def test_short_personal_commands_and_actions_have_no_effect(self):
        for i, words in enumerate(("Meine Termine", "Timer zwei Minuten", "Kamera links",
                                   "Status und Licht an", "Weiter", "Neue Aufgabe Paket abholen")):
            self.h.sound = sound.Sound()
            self.text = words
            data = await (await self.send_clip(clip(38, i))).json()
            self.assertEqual(data, {"answer": "", "retry": hub.RETRY})
        self.assertFalse(self.h.pending or self.h.timers or self.h.last_words or self.up.requests)
        self.assertFalse(self.h.dialog.windows or self.h.dialog.history)

    async def test_short_retry_requires_full_new_proof_and_deduplicates(self):
        self.text = "Timer zwei Minuten"
        self.assertIn("retry", await (await self.send_clip(clip(20))).json())
        self.assertNotIn("stt", self.started)
        self.text = "Meine Anfrage lautet: Timer zwei Minuten."
        self.assertIn("2 Minuten", (await (await self.send_clip(clip(76, 80))).json())["answer"])
        self.h.sound = sound.Sound()
        self.text = "Timer zwei Minuten"
        self.assertFalse((await (await self.send_clip(clip(71, 81))).json())["answer"])
        self.assertEqual(len(self.h.timers), 1)
        self.assertEqual(self.started.count("speaker"), 2)

    async def test_no_retry_downgrade_on_spoof_or_worker_failure(self):
        self.text = "Status"
        self.extractor.classify.return_value = False
        self.assertEqual((await self.send_clip(clip(52))).status, 403)
        self.assertNotIn("speaker-public", self.started)
        self.h.sound = sound.Sound()
        self.assertEqual((await self.send_clip(clip(27))).status, 403)
        self.assertNotIn("stt", self.started)
        self.h.sound = sound.Sound()
        self.h.worker.side_effect = ValueError()
        self.assertEqual((await self.send_clip(clip(46))).status, 403)

    async def test_unknown_or_profile_disabled_does_not_get_a_short_answer(self):
        self.text = "Status"
        self.extractor.vector.return_value = base.vector(1)
        self.assertIn("retry", await (await self.send_clip(clip(29))).json())
        self.h.sound = sound.Sound()
        self.h.vault.enroll(self.p, profiles.details(dict(base.fields(), name="Other", level=0, rights=[])), base.references(1))
        self.assertIn("retry", await (await self.send_clip(clip(39))).json())
        self.assertNotIn("stt", self.started)

    async def test_no_public_reply_on_follow_up_or_non_browser(self):
        self.startpatch(patch.object(self.h.dialog, "token", return_value="reply"))
        self.assertIn("retry", await (await self.send_clip(clip(32), follow="reply")).json())
        self.h.sound = sound.Sound()
        with self.assertRaises(model.ShortSpeech):
            await self.h.hear("device", clip(29), self.h.serial)
        self.assertNotIn("speaker-public", self.started)
        self.assertNotIn("stt", self.started)

    async def test_no_late_public_reply_after_playback_starts(self):
        async def playback(op, body):
            if op == "speaker":
                raise model.ShortSpeech()
            if op == "speaker-public":
                self.h.sound.output(2)
                return self.extractor.public_sample(body)
            raise AssertionError(op)

        self.h.worker.side_effect = playback
        self.assertEqual((await self.send_clip(clip(38))).status, 403)
