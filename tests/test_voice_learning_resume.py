"""Verified browser turns and remembered learning on synthetic loopback services."""
import unittest

import test_dialog_learning as learning
import test_dialog_permissions as permissions
import test_jarvis140 as speech
import test_speakers as base
from app.speakers import adaptive


class VoiceLearningResume(base.Rig, unittest.IsolatedAsyncioTestCase):
    api = learning.DialogLearning.api
    remember = permissions.BrowserLearning.remember

    async def worker(self, op, body):
        result = await super().worker(op, body)
        if op == "stt" and adaptive.REQUEST.get():
            result.update(engine="whisper", comparison=speech.sample())
        return result

    async def microphone(self):
        headers = {**self.origin, "X-B1-Slot": "0", "X-B1-Input": speech.MIC}
        response = await self.client.post("/api/audio/acquire", headers=headers, data=b"")
        self.assertEqual(response.status, 200, await response.text())
        lease = await response.json()
        self.assertTrue(lease["verified"])
        cookies = self.client.session.cookie_jar.filter_cookies(self.site.make_url("/api/voice-command"))
        self.assertEqual(self.h.owner, cookies["b1home"].value)
        return {**headers, "X-B1-Voice": lease["serial"], "X-B1-Acoustic": speech.SCOPE}

    async def speak_full(self, headers, index, question, answer):
        self.text = question
        self.up.message = {"content": answer}
        self.started.clear()
        response = await self.client.post("/api/voice-command", data=base.block(index),
            headers={**headers, "X-B1-Turn": f"{index:032x}"})
        self.assertEqual(response.status, 200, await response.text())
        result = await response.json()
        self.assertEqual(result["answer"], answer)
        self.assertIn("speaker", self.started)
        self.assertIn("stt", self.started)
        self.assertNotIn("speaker-follow", self.started)
        return result

    async def test_remembered_microphone_resumes_learning_after_login_until_disconnect(self):
        self.bypass_signal()
        self.h.selection.delay = .001
        ident = self.register(rights=["context", "preferences", "deep"])
        self.assertEqual((await self.control("speechLevel", id=ident, level=4, consent=True)).status, 200)
        self.assertEqual((await self.control("remember", channels=["browser"], consent=True)).status, 200)
        run = await self.remember()
        self.assertEqual((await self.api())["currentCount"], 0)

        # Expiry preserves the separate browser grant. Explicit logout would revoke it.
        self.front.sessions[self.sid]["expiry"] = 0
        self.assertEqual((await self.client.get("/api/status")).status, 401)
        await self.login()
        state = await self.api()
        self.assertEqual((state["run"], state["duration"]), (run, 0))
        for flag in ("active", "joined", "remembered", "voice", "autoText", "review", "coaching", "detail", "shadow"):
            self.assertTrue(state[flag], flag)
        headers = await self.microphone()
        self.assertNotEqual(self.h.owner, self.sid)
        async def status():
            return (await (await self.client.get("/api/status")).json())["dialogLearning"]
        self.assertEqual((await status())["currentVoiceCount"], 0)
        turns = [(learning.QUESTION, learning.ANSWER),
                 ("Warum schwimmt Holz?", "Holz hat meist eine geringere Dichte als Wasser.")]
        for number, (question, answer) in enumerate(turns, 1):
            result = await self.speak_full(headers, number, question, answer)
            state = await self.api()
            self.assertEqual(state["currentCount"], number)
            self.assertEqual((await status())["currentVoiceCount"], number)
            event = state["events"][0]
            self.assertEqual((event["source"], event["action"], event["outcome"]), ("voice", "dialog", "answered"))
            pair = state["pairs"][0]
            self.assertEqual((pair["event"], pair["question"], pair["answer"]), (event["id"], question, answer))
            self.assertTrue(result["diagnosticTurn"])

        disconnected = await self.api("disconnect", run=run)
        self.assertTrue(disconnected["active"])
        self.assertFalse(disconnected["remembered"] or disconnected["joined"] or disconnected["voice"])
        self.assertNotIn("currentVoiceCount", await status())
        result = await self.speak_full(headers, 3, "Warum fällt Regen?", "Die Tropfen werden zu schwer.")
        self.assertNotIn("diagnosticTurn", result)
        state = await self.api("join", run=run, code=self.code)
        self.assertEqual(state["currentCount"], 2)
        self.assertEqual(len(state["pairs"]), 2)
