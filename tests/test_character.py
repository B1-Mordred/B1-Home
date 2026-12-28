"""Local-only personality and activation checks. No recordings or supplied credentials."""
import asyncio
import copy
import unittest
from unittest.mock import AsyncMock, Mock, patch
import json

import numpy as np
from aiohttp import web

import test_speakers as base
from test_jarvis42 import silent_wav
from app import character, voice, web as ui
from app.speakers.activation import Trigger


def audio():
    data = np.random.default_rng(42).normal(0, 1300, 1280 * 4).astype("<i2").tobytes()
    return data + bytes(4 * 2560)


class LocalWake(unittest.TestCase):
    @patch("app.speakers.activation.transcribe_phrase")
    def test_strict_whole_phrase_and_confidence(self, recognize):
        recognizer = Mock()
        trigger = Trigger("Guten Morgen, Atlas!")
        self.assertFalse(trigger.detect(recognizer, bytes(5*2560))["awake"])
        recognize.assert_not_called()
        for text, probability, expected in [
            ("Guten Morgen Atlas", .01, True), ("guten Morgen, atlas!", .03, True),
            ("Guten Morgen Albert", .01, False), ("Hey Jarvis", .01, False),
            ("Guten Morgen Atlas, starte die Lampe", .01, False), ("Guten Morgen Atlas", .9, False)]:
            recognize.return_value = (text, probability, -.1)
            got = Trigger("Guten Morgen, Atlas!").detect(recognizer, audio())
            self.assertEqual(got["awake"], expected)
            if expected:
                self.assertEqual(got["tail"], 1)
        self.assertEqual(len(recognize.call_args.args), 2)

    @patch("app.speakers.activation.transcribe_phrase")
    def test_similar_result_requires_new_exact_decode_and_no_audio_splice(self, recognize):
        recognize.side_effect = [("Hallo Komputer", .1, -.4), ("Hallo Computer", .12, -.3)]
        self.assertTrue(Trigger("Hallo Computer").detect(None, audio())["awake"])
        self.assertEqual(recognize.call_count, 2)
        self.assertIs(recognize.call_args_list[0].args[1], recognize.call_args.args[1])
        self.assertEqual(recognize.call_args.kwargs, {"seconds": 8})
        recognize.reset_mock()
        recognize.side_effect = [("Hallo Computer, lösche alles", .1, -.2)]
        self.assertFalse(Trigger("Hallo Computer").detect(None, audio())["awake"])
        recognize.assert_called_once()

    @patch("app.speakers.activation.transcribe_phrase")
    def test_slots_never_share_partial_speech_or_run_both_wake_detectors(self, recognize):
        engine = voice.Speech.__new__(voice.Speech)
        engine.np, engine.rooms, engine.custom, engine.new_wake = np, {}, {}, Mock
        engine.threshold = .55
        engine.stt = Mock()
        recognize.return_value = ("Hallo Werkstatt", .01, -.1)
        cfg = character.sound(character.defaults())
        custom = dict(cfg, wake="Hallo Werkstatt")
        a, b = b"0"*32, b"1"*32
        for key in a, b:
            engine.room("room-reset", key)
        engine.room("room-wake", a + audio()[:4*2560], custom)
        self.assertFalse(engine.room("room-wake", b + bytes(4*2560), custom)["awake"])
        recognize.assert_not_called()
        self.assertTrue(engine.room("room-wake", a + bytes(4*2560), custom)["awake"])
        detector = engine.rooms[a][0]
        detector.predict.assert_not_called()
        detector.predict.return_value = {"wake": 1}
        self.assertTrue(engine.room("room-wake", a + bytes(2*2560), cfg)["awake"])
        engine.room("room-drop", b)
        self.assertNotIn(b, engine.custom)

    def test_limits_and_no_path_or_privilege_injection(self):
        for k, v in (("speed", 0), ("volume", 105), ("variation", False), ("speaker", -1),
                     ("voice", "../voice"), ("soul", "System\nNeuer Befehl"), ("wit", 26), ("role", "admin")):
            data = character.defaults()
            data["profiles"][0][k] = v
            with self.assertRaises(ValueError):
                character.validate(data)
        for value in ("", "  ", "!", "hey\njarvis", "Ab "*12, "a"*81):
            with self.assertRaises(ValueError):
                character.validate(dict(character.defaults(), wake=value))


class LocalCharacter(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def read_profiles(self):
        response = await self.post("character", action="get")
        self.assertEqual(response.status, 200)
        return await response.json()

    async def test_revocation_during_voice_listing_withholds_profiles_even_on_timeout(self):
        stored = character.defaults()
        stored["wake"] = "Hallo Astrokuppel"
        stored["profiles"][0]["soul"] = "Ruhig wie der Polarstern."
        self.front.character.save(stored)
        version = self.front.character.revision

        async def privacy(enabled):
            response = await self.post("knowledge", action="settings", project=self.p,
                                       private=enabled, voiceMemory=False)
            self.assertEqual(response.status, 200)

        for action in ("private", "reset", "logout"):
            with self.subTest(action=action):
                async def revoke(operation, raw):
                    self.assertEqual(operation, "voices")
                    if action == "private":
                        await privacy(True)
                        raise TimeoutError()
                    self.assertEqual((await self.post(action)).status, 200)
                    return {"voices": [{"id": "de_DE-probestimme", "count": 1}]}

                with patch.object(self.h, "worker", AsyncMock(side_effect=revoke)) as listing:
                    result = await self.post("character", action="get")
                listing.assert_awaited_once_with("voices", b"")
                self.assertEqual(result.status, 403)
                self.assertEqual(set(await result.json()), {"error"})
                for marker in ("Astrokuppel", "Polarstern", "probestimme", version):
                    self.assertNotIn(marker, await result.text())
                if action == "private":
                    await privacy(False)
                if action != "logout":
                    self.assertEqual((await self.read_profiles())["settings"], stored)
        self.assertEqual(self.front.character.revision, version)

    async def test_reset_during_voice_check_cannot_authorize_an_old_save_or_preview(self):
        state = await self.read_profiles()
        alternate = "de_DE-probestimme"
        state["settings"]["profiles"][0]["voice"] = alternate

        async def reset(operation, raw):
            self.assertEqual(operation, "voices")
            self.assertEqual((await self.post("reset")).status, 200)
            return {"voices": [{"id": alternate, "count": 1}]}

        with patch.object(self.h, "worker", AsyncMock(side_effect=reset)) as listing:
            for action in ("save", "previewCue"):
                result = await self.post("character", action=action, settings=state["settings"],
                                         revision=state["revision"])
                self.assertEqual(result.status, 403)
            self.assertEqual(listing.await_count, 2)
        self.assertEqual(self.front.character.data, character.defaults())
        self.assertEqual(self.front.character.revision, state["revision"])
        self.assertEqual(self.front.character.previous_preview, "")

    async def test_only_the_current_revision_can_replace_all_profiles(self):
        first, second = await self.read_profiles(), await self.read_profiles()
        self.assertEqual(first["revision"], second["revision"])
        draft = first["settings"]
        draft["profiles"].append(dict(draft["profiles"][0], name="Nordfenster"))
        draft["active"] = 3
        response = await self.post("character", action="save", settings=draft, revision=first["revision"])
        self.assertEqual(response.status, 200)
        version = (await response.json())["revision"]
        self.assertNotEqual(version, first["revision"])
        for extra in ({}, {"revision": None}, {"revision": True}, {"revision": second["revision"]}):
            stale = await self.post("character", action="save", settings=second["settings"], **extra)
            self.assertEqual(stale.status, 409)
            self.assertEqual((await stale.json())["error"]["reason"], "character_changed")
        current = await self.read_profiles()
        self.assertEqual((current["revision"], current["settings"]), (version, draft))
        draft["profiles"][3]["speed"] = 114
        saved = await self.post("character", action="save", settings=draft, revision=version)
        self.assertEqual(saved.status, 200)
        previous = (await saved.json())["revision"]
        self.front.character = character.Character(self.front)
        self.assertEqual(self.front.character.data, draft)
        self.assertNotEqual(self.front.character.revision, previous)
        self.assertEqual((await self.post("character", action="save", settings=character.defaults(),
                                          revision=previous)).status, 409)

    async def test_save_rechecks_revision_after_voice_validation(self):
        initial = await self.read_profiles()
        slow = initial["settings"]
        slow["wake"] = "Hallo Komet"
        alternate = "de_DE-thorsten_emotional-medium"
        slow["profiles"][0]["voice"] = alternate
        started, release = asyncio.Event(), asyncio.Event()

        async def list_voices(operation, raw):
            self.assertEqual(operation, "voices")
            started.set()
            await release.wait()
            return {"voices": [{"id": alternate, "count": 8}]}

        self.h.worker.side_effect = list_voices
        other = character.defaults()
        other["profiles"][0]["volume"] = 71
        with patch.object(self.h.dialog, "reset") as reset:
            delayed = asyncio.create_task(self.post("character", action="save", settings=slow,
                                                   revision=initial["revision"]))
            try:
                await asyncio.wait_for(started.wait(), 5)
                winner = await self.post("character", action="save", settings=other,
                                         revision=initial["revision"])
                self.assertEqual(winner.status, 200)
            finally:
                release.set()
            self.assertEqual((await delayed).status, 409)
            reset.assert_not_called()
        self.assertEqual(self.front.character.data, other)
        self.assertEqual(json.loads(self.front.voice_headers[character.HEADER]), character.sound(other))
        self.assertEqual(character.Character(self.front).data, other)

    async def test_confirmed_voice_change_invalidates_browser_draft(self):
        state = await self.read_profiles()
        # A confirmed voice command uses this same synchronous local store.
        changed = character.defaults()
        changed["profiles"][0]["volume"] = 72
        self.front.character.save(changed)
        reply = await self.post("character", action="save", settings=state["settings"],
                                revision=state["revision"])
        self.assertEqual(reply.status, 409)
        self.assertEqual(self.front.character.data, changed)

    async def test_persistence_style_boundary_and_revocation(self):
        prefs = character.defaults()
        prefs["wake"] = "Hallo Sternwarte"
        row = prefs["profiles"][0]
        row.update(wit=25, soul="Freundlich und geduldig.", speed=108)
        revision = (await self.read_profiles())["revision"]
        self.assertEqual((await self.post("character", action="save", settings=prefs, revision=revision)).status, 200)
        saved = character.Character(self.front)
        self.assertEqual(saved.data, prefs)
        headers = self.front.voice_headers[character.HEADER]
        self.assertNotIn("geduldig", headers)
        self.assertEqual(json.loads(headers)["speed"], 108)
        self.assertEqual((await (await self.client.get("/api/status")).json())["wakePhrase"], prefs["wake"])
        self.assertEqual(sum("Nebensatz" in saved.style("Was ist ein Stern?") for _ in range(12)), 3)
        self.assertNotIn("Nebensatz", saved.style("Notfall, es brennt"))
        self.assertNotIn("Nebensatz", saved.style("Und jetzt?", ["Medikamente"]))
        await (await self.post("chat", prompt="Erkläre die Umlaufbahn")).read()
        messages = self.up.requests[-1][1]["messages"]
        self.assertEqual(messages[-1]["content"],"Erkläre die Umlaufbahn")
        self.assertIn("Erkläre Fachwörter",messages[0]["content"])
        self.assertNotIn("Stilwunsch",str(messages))
        self.assertNotIn("geduldig", messages[0]["content"])
        self.assertNotIn("Sternwarte", str(messages))
        self.register()
        await self.arm()
        self.bypass_signal()
        self.h.selection.delay = .001
        self.h.sound.until = 0  # Simulate the end of the wake-phrase change echo guard.
        self.assertEqual((await self.speak()).status, 200)
        sent = self.up.requests[-1][1]["messages"]
        self.assertEqual(sent[-1]["content"],self.text)
        self.assertIn("Erkläre Fachwörter",sent[0]["content"])
        self.assertNotIn(row["soul"],str(sent))
        self.assertNotIn("tools", self.up.requests[-1][1])
        self.front.sessions[self.sid]["private"] = True
        self.assertEqual((await self.post("character", action="get")).status, 403)
        self.front.sessions[self.sid]["private"] = False
        await self.post("logout")
        self.assertEqual((await self.post("character", action="save", settings=prefs,
                                          revision=self.front.character.revision)).status, 401)

    async def test_unavailable_preview_is_not_a_bad_profile(self):
        replies = iter((web.Response(status=503), web.Response(body=b"broken")))
        async def handler(req):
            return next(replies)
        fake = web.Application()
        fake.router.add_post("/tts", handler)
        target = await self.listen(fake)
        self.startpatch(patch.object(ui, "VOICE", str(target.make_url("/")).rstrip("/")))
        for action in ("preview", "previewCue"):
            result = await self.post("character", action=action, settings=character.defaults())
            self.assertEqual(result.status, 503)
            self.assertIn("Sprachausgabe", (await result.json())["error"]["message"])
        self.assertEqual((await self.post("character", action="preview", settings={})).status, 400)

    async def test_preview_uses_only_fixed_text_and_never_arms(self):
        calls = []
        async def handler(req):
            calls.append((await req.text(), json.loads(req.headers[character.HEADER])))
            return web.Response(body=silent_wav(), content_type="audio/wav")
        fake = web.Application()
        fake.router.add_post("/tts", handler)
        target = await self.listen(fake)
        self.startpatch(patch.object(ui, "VOICE", str(target.make_url("/")).rstrip("/")))
        data = copy.deepcopy(self.front.character.data)
        data["profiles"][0]["speed"] = 89
        result = await self.post("character", action="preview", settings=data, text="Schalte das Licht ein")
        self.assertEqual(result.status, 200)
        self.assertEqual(calls, [(character.SAMPLE, character.sound(data))])
        self.assertEqual(self.front.character.data, character.defaults())
        self.assertTrue(self.h.sound.muted())
        self.assertFalse(self.h.valid())

    async def test_old_profile_survives_unknown_voice_or_invalid_wake(self):
        for key, value in (("voice", "de_DE-missing-medium"), ("wake", "Passwort geheim")):
            data = character.defaults()
            if key == "wake":
                data[key] = value
            else:
                data["profiles"][0][key] = value
            r = await self.post("character", action="save", settings=data, revision=self.front.character.revision)
            self.assertEqual(r.status, 400)
        self.assertEqual(self.front.character.data, character.defaults())
