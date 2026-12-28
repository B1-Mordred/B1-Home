"""Synthetic activation acknowledgements. No real voices, microphones or credentials."""
import asyncio
import base64
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
import wave

import aiohttp
from aiohttp import web
import test_integration as integration
import test_speakers as base
from app import character, listener, web as ui
from app.cameras import speech
from app.common import auth


def cue_wav():
    with io.BytesIO() as data:
        with wave.open(data, "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", ""))
            file.writeframes(bytes(2560))
        return data.getvalue()


class Preferences(unittest.TestCase):
    def test_choice_silence_repeat_and_wake_collision(self):
        prefs = character.defaults()
        row = prefs["profiles"][0]
        row["cues"] = ["Ja?", "Bitte?", "Natürlich.", "Hey, Jarvis!"]
        with patch("app.character.secrets.choice", side_effect=lambda values: values[-1]) as pick:
            self.assertEqual(character.choose_cue(prefs, "Bitte?"), "Natürlich.")
            pick.assert_called_once_with(["Ja?", "Natürlich."])
        row["cues"] = ["Ja?"]
        self.assertEqual(character.choose_cue(prefs, "Ja?"), "Ja?")
        prefs["wake"] = "ja"
        self.assertFalse(character.choose_cue(prefs))
        row["cues"] = []
        self.assertFalse(character.choose_cue(prefs))
        self.assertEqual(character.validate(prefs), prefs)

    def test_old_profile_and_bounds(self):
        prefs = character.defaults()
        row = prefs["profiles"][0]
        del row["cues"]
        row.update(name="Privat", speed=113)
        self.assertEqual(character.validate(prefs)["profiles"][0]["cues"], list(character.DEFAULT_CUES))
        self.assertEqual((row["name"], row["speed"]), ("Privat", 113))
        for value in (None, {}, "Ja?", [""], [1], ["!!"], ["Ok", "ok?"], ["x"*49], ["a b c d e f"],
                      ["<speak>Ja</speak>"], ["Ja\nNein"], ["A"*i for i in range(1,18)]):
            row["cues"] = value
            with self.assertRaises(ValueError):
                character.validate(prefs)


class Playback(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.spoken = []
        fake = web.Application()

        async def service(req):
            if req.path == "/wake":
                return web.json_response({"awake": True})
            if req.path == "/acquire":
                return web.json_response({"ok": True})
            self.spoken.append((await req.text(), req.headers.get(character.HEADER)))
            return web.Response(body=cue_wav(), content_type="audio/wav")

        fake.router.add_post("/{op}", service)
        target = await self.listen(fake)
        self.startpatch(patch.object(ui, "VOICE", str(target.make_url("/")).rstrip("/")))

    async def wake(self, slot):
        headers = {**self.origin, "X-B1-Voice": self.h.serial, "X-B1-Slot": slot}
        self.assertEqual((await self.client.post("/api/audio/acquire", headers=headers)).status, 200)
        result = await self.client.post("/api/audio/wake", headers=headers, data=bytes(5120))
        return headers, await result.json()

    async def claim(self, headers, ticket):
        r = await self.client.post("/api/audio/cue", headers=headers, json={"cue": ticket})
        self.assertEqual(r.status, 200)
        return await r.json()

    async def test_only_one_output_for_multiple_microphones_and_no_text_or_authority(self):
        prefs = character.defaults()
        prefs["profiles"][0].update(cues=["Ich lausche.", "Ganz Ohr."], speed=111)
        revision = self.front.character.revision
        self.assertEqual((await self.post("character", action="save", settings=prefs, revision=revision)).status, 200)
        self.register()
        await self.arm()
        issued = [await self.wake(i) for i in ("0", "1")]
        first, second = issued[0][1]["cue"], issued[1][1]["cue"]
        a, b = [v[0] for v in issued]
        self.assertTrue((await self.claim(b, first))["skip"])
        self.assertTrue((await self.claim(a, "Schalte das Licht ein"))["skip"])
        results = await asyncio.gather(self.claim(a, first), self.claim(b, second))
        self.assertEqual(sum("audio" in r for r in results), 1)
        self.assertEqual(base64.b64decode(next(r["audio"] for r in results if "audio" in r)), cue_wav())
        self.assertTrue(self.h.sound.muted())
        self.assertFalse(self.h.sound.playing)
        self.assertFalse(self.h.dialog.windows)
        self.assertFalse(self.h.pending)
        self.assertEqual(len(self.spoken), 1)
        self.assertEqual(json.loads(self.spoken[0][1])["speed"], 111)
        self.assertNotIn("cues", self.spoken[0][1])
        self.assertTrue((await self.claim(a, first))["skip"])
        self.assertTrue((await self.claim(b, second))["skip"])
        self.assertFalse((await (await self.client.post("/api/audio/wake", headers=a, data=bytes(5120))).json())["awake"])
        self.assertNotIn("speaker", self.started)
        self.assertNotIn("stt", self.started)
        self.assertFalse(self.up.requests)
        for _ in range(2):
            self.h.sound.until = 0
            headers, hit = await self.wake("0")
            self.assertIn("audio", await self.claim(headers, hit["cue"]))
        self.assertEqual({phrase for phrase, _ in self.spoken}, {"Ich lausche.", "Ganz Ohr."})
        self.assertEqual(len(self.spoken), 2)  # third hit used the in-memory cache

    async def test_classic_preview_local_only_and_disable(self):
        prefs = character.defaults()
        prefs["profiles"][0]["cues"] = ["Lausche."]
        preview = await self.post("character", action="previewCue", settings=prefs, text="Falscher Text")
        self.assertEqual(await preview.read(), cue_wav())
        self.assertEqual(self.spoken[0][0], "Lausche.")
        self.assertNotEqual(prefs, self.front.character.data)
        self.h.sound.until = 0
        self.front.character.save(prefs)
        headers, hit = await self.wake("0")
        self.assertIn("audio", await self.claim(headers, hit["cue"]))
        prefs["profiles"][0]["cues"] = ["Passwort geheim"]
        revision = self.front.character.revision
        self.assertEqual((await self.post("character", action="save", settings=prefs, revision=revision)).status, 400)
        prefs["profiles"][0]["cues"] = []
        self.assertEqual((await self.post("character", action="save", settings=prefs, revision=revision)).status, 200)
        self.assertFalse(self.h.cues.cache)
        self.h.sound.until = 0
        self.assertNotIn("cue", (await self.wake("0"))[1])
        self.assertEqual(character.Character(self.front).data["profiles"][0]["cues"], [])

    async def test_late_revocation_release_expiry_and_failure(self):
        self.register()
        await self.arm()
        headers, hit = await self.wake("0")
        key = self.h.wakes[(self.sid, "0")][0]
        stamp = self.h.cues.pending[key]
        self.h.cues.pending[key] = (stamp[0], 0, *stamp[2:])
        self.assertTrue((await self.claim(headers, hit["cue"]))["skip"])
        headers, hit = await self.wake("0")
        await self.client.post("/api/audio/release", headers=headers)
        self.assertNotEqual((await self.client.post("/api/audio/cue", headers=headers, json={"cue": hit["cue"]})).status, 200)
        headers, hit = await self.wake("0")
        with patch.object(self.h.cues, "render", AsyncMock(side_effect=TimeoutError)):
            self.assertEqual(await self.claim(headers, hit["cue"]), {})
        headers, hit = await self.wake("0")

        async def revoke(phrase):
            self.h.lock()
            return cue_wav(), .08

        with patch.object(self.h.cues, "render", revoke):
            self.assertTrue((await self.claim(headers, hit["cue"]))["skip"])
        self.assertFalse(self.h.cues.cache)
        self.assertFalse(self.h.sound.muted())

    async def test_alsa_closes_capture_around_cue_and_keeps_direct_command(self):
        self.register()
        await self.arm()
        self.startpatch(patch.object(listener, "URL", str(self.site.make_url("/api/"))))
        silent = bytes(2560)
        spoken = b"\x00\x10" * 1280

        def source(frames):
            return SimpleNamespace(stdout=SimpleNamespace(readexactly=AsyncMock(side_effect=frames)))

        async def playback(*args):
            await asyncio.sleep(.08)

        sequence = [spoken] * 16 + [silent] * 13
        devices = [source([silent] * 5), source(sequence), source([silent] + sequence)]
        with patch.object(listener, "recorder", AsyncMock(side_effect=devices)), \
             patch.object(listener, "close_process", AsyncMock()) as close, \
             patch.object(listener, "output", AsyncMock(side_effect=playback)) as play, \
             patch.object(listener, "answer", AsyncMock()) as answer:
            async with aiohttp.ClientSession(headers=auth(integration.secret("device"))) as http:
                self.assertTrue(await listener.listen(http))
                self.assertTrue(await listener.listen(http))
            self.assertEqual(close.await_count, 3)
            self.assertEqual(play.await_count, 1)
            self.assertEqual(play.await_args.args[1], cue_wav())
            self.assertEqual(answer.await_count, 2)
            for call in answer.await_args_list:
                self.assertEqual(call.args[1], b"".join(sequence))

    async def test_camera_waits_for_backchannel_and_discards_echo(self):
        stream = SimpleNamespace(
            grant=SimpleNamespace(device="flur"), hub=self.front.rooms, tts=None, ptt=0,
            backend=SimpleNamespace(send_bytes=AsyncMock()), notice=AsyncMock(), check=Mock(),
            voice=AsyncMock(side_effect=lambda op, *a, **k: {"awake": op=="room-wake"}),
            flags={"listen", "talk", "wake", "answer"})
        ear = speech.RoomVoice(stream)
        task = asyncio.create_task(ear.run())
        try:
            for _ in range(5):
                ear.feed(bytes(2560))
                await asyncio.sleep(.01)
            async with asyncio.timeout(3):
                while not stream.backend.send_bytes.await_count:
                    await asyncio.sleep(.01)
                ear.feed(b"\x00\x10" * 1280)
                while ear.processing:
                    await asyncio.sleep(.01)
            stream.check.assert_any_call("answer")
            stream.check.assert_any_call("talk")
            self.assertEqual(ear.recording, [])
            self.assertEqual(ear.mark, self.h.sound.epoch)
            self.assertTrue(ear.pending.empty())
            self.assertTrue(all(call.args[0] != "stt" for call in stream.voice.await_args_list))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
