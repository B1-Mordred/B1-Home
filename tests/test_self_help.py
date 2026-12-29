"""Local JARVIS answers, view selection, and independently verified voice changes."""
import json
import re
import unittest
from dataclasses import replace
from unittest.mock import patch

from app import character, model_control, model_status
from app.common import events
from app.speakers import profiles, self_help, voice_settings
import test_dialog_learning as learning
import test_speakers as base


class Grammar(unittest.TestCase):
    def test_questions_and_screen_commands(self):
        for topic, phrases in {
            "identity":["Wer bist du?", "Was weißt du über dich selbst?", "Erzähl mir etwas über dich.",
                        "Was kannst du mir über dich selbst erzählen?"],
            "version":["Welche Version hast du?", "Wie lautet deine Version?"],
            "learning":["Wie funktioniert dein Lernmodus?", "Ist der Lernmodus gerade aktiv?",
                        "Kannst du mir erklären, wie dein Lernmodus funktioniert?"],
            "models":["Welches KI-Modell nutzt du gerade?", "Wie funktioniert deine Modellwahl?"],
            "rights":["Welche Berechtigungen habe ich?", "Welche Rechte hast du?"],
            "speech":["Wie funktioniert die automatische Spracherkennung?",
                      "Wie läuft der Auto Spracherkennungsvergleich und Aktivierung ab?"],
        }.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(self_help.parse(phrase), ("ask", topic, ""))
        for phrase, target in [
            ("Zeige mir die Einstellungen für die Spracherkennung auf dem Bildschirm!", "speech"),
            ("Kannst du mir bitte die Lernmodus-Einstellungen auf dem Screen zeigen?", "learning"),
            ("Zeig mir auf dem Screen bitte die Einstellung zur Spracherkennung", "speech"),
            ("Öffne die Modellwahl", "models"), ("Zeig mir auf dem Display deine Persönlichkeit", "character"),
            ("Zeig mir meine Berechtigungen", "rights"), ("Blende die Einstellungen ein", "settings"),
            ("Öffne die Einstellungen für das Mikrofon", "audio"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertEqual(self_help.parse(phrase), ("show", target, ""))

    def test_no_embedded_commands_or_approximate_writes(self):
        for text in ("Erkläre die Spracherkennung von Windows", "Welche Version von Python ist aktuell?",
                     "Zeig mir die Lautstärke und schalte das Licht ein", "Zitat: Stelle die Lautstärke auf 75",
                     "Stelle die Lautstärke nicht auf 75", "Öffne das Modell vom Kunden",
                     "Wenn ich sage zeig mir die Modellwahl", "/web Wer bist du", "„Stelle den Tonfall auf direkt“"):
            self.assertIsNone(self_help.parse(text), text)
            self.assertIsNone(voice_settings.parse(text), text)
        for text in ("Stelle die Lautstärke auf -50", "Stelle die Lautstärke auf 99 und mehr",
                     "Stelle das Sprechtempo auf 170 Prozent", "Setze den Sarkasmus auf 35 Prozent"):
            self.assertEqual(voice_settings.parse(text).kind, "invalid")
        self.assertEqual(voice_settings.parse("Stelle das Sprechtempo auf einhundertfünf Prozent").value, "105")
        self.assertEqual(voice_settings.parse("Setze die Lautstärke auf fünfundsiebzig").value, "75")
        self.assertEqual(voice_settings.parse("Setze die Sprachoptimierung auf Stufe drei").value, "3")
        with self.assertRaises(ValueError):
            profiles.details(dict(role="admin", name="Test", level=4, rights=["settings"]))


class Help(base.Rig, unittest.IsolatedAsyncioTestCase):
    api = learning.DialogLearning.api
    start = learning.DialogLearning.start

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = .001
        self.bypass_signal()
        self.i = 0

    async def chat(self, prompt, source="typed"):
        resp = await self.post("chat", prompt=prompt, source=source)
        self.assertEqual(resp.status, 200)
        rows = [json.loads(e) async for e in events(resp.content) if e != b"[DONE]"]
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["route"], "local")
        return rows[0]

    async def say(self, text, device=False):
        self.text = text
        self.i += 1
        response = await self.speak(self.i, device=device)
        self.assertEqual(response.status, 200, await response.text())
        return await response.json()

    async def propose(self, command):
        result = await self.say(command)
        self.assertNotIn("characterChanged", result)
        self.assertIn("Bestätige Einstellung", result["answer"])
        return re.search("„(.+?)“", result["answer"])[1]

    async def test_local_status_never_triggers_web_inference_or_learning_consent(self):
        self.qualified_selection()
        with patch("app.webreports.report") as web:
            for question, word in [
                ("Was weißt du über dich?", "JARVIS 14.5"), ("Was kannst du alles?", "Projekten"),
                ("Welche Rechte habe ich?", "Stufe 4"), ("Welches Modell nutzt du?", "Qwen4"),
                ("Wie funktioniert deine Spracherkennung?", "zwölf"), ("Ist dein Lernmodus aktiv?", "ausgeschaltet"),
            ]:
                with self.subTest(question=question):
                    row = await self.chat(question)
                    self.assertIn(word, row["text"])
                    self.assertNotIn("setting", row)
            row = await self.chat("Zeig mir die Einstellungen für den Lernmodus auf dem Screen")
            self.assertEqual(row["setting"], dict(topic="learning", project=self.p))
            self.assertFalse((await self.api())["active"])
            await self.start()
            self.assertIn("hier aktiv", (await self.chat("Lernst du gerade?"))["text"])
            self.front.sessions[self.sid].pop("dialogConsent", None)
            self.assertIn("pausiert", (await self.chat("Bist du im Lernmodus?"))["text"])
            self.assertFalse(self.up.requests)
            web.assert_not_called()

    async def test_supply_is_a_local_snapshot_not_a_live_route(self):
        with patch.object(model_status, "supply", return_value={"models":{"Whisper":"ready","Cohere Nano":"missing"}}):
            row = await self.chat("Welche Modelle fehlen auf B1?")
            self.assertIn("Whisper", row["text"])
            self.assertIn("Bitte prüfen · Cohere Nano", row["text"])
            self.assertEqual((await self.chat("Zeig mir das"))["setting"]["topic"], "supply")
        with patch.object(model_status, "supply", return_value={}):
            self.assertIn("fehlt", (await self.chat("Welche Modelle sind installiert?"))["text"])
        self.assertFalse(self.up.requests)

    async def test_model_unavailable_and_revoke_while_reading(self):
        with patch.object(model_status, "query", return_value={}):
            self.assertIn("nicht prüfen", (await self.chat("Welches Modell nutzt du?"))["text"])
        async def revoke(_):
            self.cap(2)
            return {}
        with patch.object(model_status, "query", side_effect=revoke):
            reply = await self.post("chat", prompt="Welches Modell nutzt du?", source="typed")
            self.assertEqual(reply.status, 403)

    async def test_no_asr_candidates_and_no_retained_confirmation_after_yes(self):
        with patch.object(model_status, "speech", return_value={"mode":"whisper", "available":[]}):
            self.assertIn("kein zusätzlicher", (await self.chat("Welche Spracherkennung verwendest du?"))["text"])
        self.register(rights=["partner", "settings"])
        await self.arm("browser")
        phrase = await self.propose("Stelle die Antwortlänge auf ausführlich")
        self.assertIn("Nichts geändert", (await self.say("Ja"))["answer"])
        self.assertNotIn("characterChanged", await self.say(phrase))
        self.assertEqual(self.front.character.data, character.defaults())

    async def test_unverified_or_private_session_never_acts(self):
        for source in ("typed", "voice"):
            row = await self.chat("Stelle die Lautstärke auf 50 Prozent", source)
            self.assertNotIn("setting", row)
            self.assertIn("Nichts geändert", row["text"])
        self.assertNotIn("setting", await self.chat("Zeig mir die Berechtigungen", "voice"))
        self.front.sessions[self.sid]["private"] = True
        self.assertNotIn("setting", await self.chat("Zeig mir die Modellwahl"))
        self.assertNotIn("Stufe 4", (await self.chat("Welche Rechte habe ich?"))["text"])
        self.assertEqual(self.front.character.data, character.defaults())

    async def test_low_level_rights_no_screen_or_global_edit(self):
        self.register("family", rights=["context", "preferences", "calendar"])
        await self.arm()
        result = await self.say("Welche Rechte habe ich?")
        self.assertIn("Kalender", result["answer"])
        self.assertNotIn("Projektwissen", result["answer"])
        self.assertNotIn("setting", await self.say("Zeig mir meine Berechtigungen"))
        self.assertIn("Stufe 4", (await self.say("Stelle den Tonfall auf trocken"))["answer"])
        self.assertIn("kurze antworten", (await self.say("Antworte mir kurz"))["answer"])
        self.assertEqual(self.front.character.data, character.defaults())
        self.assertFalse(self.h.dialog.settings or self.up.requests)

    async def test_show_and_review_only(self):
        ident = self.register(rights=["partner", "context", "settings"])
        await self.arm()
        speech = await self.say("Zeig mir die Spracherkennung")
        self.assertEqual(speech["setting"], dict(topic="speech", project=self.p, profile=ident))
        self.assertIn("Stufe 3", (await self.say("Wie funktioniert deine Spracherkennung?"))["answer"])
        self.assertNotIn("setting", await self.say("Zeig mir die Modellwahl", device=True))
        before = model_control.settings(self.front.desk, self.p)
        model = await self.say("Stelle das Textmodell auf Qwen4")
        self.assertEqual(model["setting"]["proposal"], "dialog/analysis")
        opt = await self.say("Stelle die Sprachoptimierung auf Stufe 2")
        self.assertEqual(opt["setting"]["proposal"], "2")
        self.assertEqual(model_control.settings(self.front.desk, self.p), before)
        self.assertFalse(self.h.vault.db.execute("SELECT * FROM voice_optimization").fetchall())
        self.assertNotIn("setting", await self.say("Erhöhe meine Berechtigungen auf Stufe 4"))
        self.assertFalse(self.h.dialog.settings or self.up.requests)

    async def test_show_that_consumes_only_this_project_and_speaker_topic(self):
        await self.chat("Wie funktioniert deine Spracherkennung?")
        self.assertEqual((await self.chat("Zeig mir das"))["setting"]["topic"], "speech")
        self.assertNotIn("setting", await self.chat("Zeig mir das"))
        await self.chat("Welche Modelle verwendest du?")
        self.cap(3)
        self.assertNotIn("setting", await self.chat("Zeig mir das"))
        self.register(rights=["partner", "context"])
        await self.arm("browser")
        await self.say("Ist dein Lernmodus aktiv?")
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        self.text = "Zeig mir das auf dem Bildschirm"
        response = await self.client.post("/api/voice-command", data=base.block(30),
            headers={**self.origin, "X-B1-Voice":self.h.serial, "X-B1-Follow":token})
        self.assertEqual((await response.json())["setting"]["topic"], "learning")
        self.assertNotIn("setting", await self.say("Öffne das"))
        self.assertFalse(self.h.dialog.history or self.up.requests)

    async def test_other_speaker_cannot_use_confirmation_or_help_reference(self):
        self.register(rights=["partner", "settings", "context"])
        self.h.vault.enroll(self.p, profiles.details(dict(base.fields(), name="Zwei",
            rights=["partner", "settings", "context"])), base.references(1))
        await self.arm("browser")
        phrase = await self.propose("Stelle die Lautstärke auf 72 Prozent")
        self.proof = base.measure(1)
        self.assertNotIn("characterChanged", await self.say(phrase))
        await self.say("Wie funktioniert dein Lernmodus?")
        self.proof = base.measure(0)
        self.assertNotIn("setting", await self.say("Zeig mir das"))
        self.assertEqual(self.front.character.data, character.defaults())

    async def test_ambiguous_audio_consumes_confirmation_and_revocation_cancels(self):
        self.register(rights=["partner", "settings"])
        await self.arm("browser")
        phrase = await self.propose("Stelle den Tonfall auf natürlich")
        with patch.object(self.h.optimizer, "hear", return_value={"text":phrase, "uncertain":True}):
            response = await self.speak(28)
            self.assertNotIn("characterChanged", await response.json())
        self.assertFalse(self.h.dialog.settings)
        self.assertNotIn("characterChanged", await self.say(phrase))
        await self.propose("Stelle den Tonfall auf trocken")
        self.cap(2)
        self.assertFalse(self.h.dialog.settings)
        self.assertEqual(self.front.character.data, character.defaults())

    async def test_level_four_explicit_right_and_one_shot(self):
        self.register(rights=["partner", "settings"])
        await self.arm("browser")
        phrase = await self.propose("Stelle die Lautstärke auf siebzig Prozent")
        self.assertEqual(self.front.character.data, character.defaults())
        done = await self.say(phrase)
        self.assertEqual(done["characterChanged"], ["volume", 70])
        self.assertEqual(character.Character(self.front).data["profiles"][0]["volume"], 70)
        self.assertFalse(self.h.dialog.settings)
        self.h.last_words.clear()
        self.assertNotIn("characterChanged", await self.say(phrase))
        self.assertFalse(self.up.requests)

    async def test_expiry_interruption_draft_change_and_denial(self):
        self.register(rights=["partner", "settings"])
        await self.arm()
        phrase = await self.propose("Stelle den Tonfall auf direkt")
        key, pending = next(iter(self.h.dialog.settings.items()))
        self.h.dialog.settings[key] = replace(pending, until=0)
        self.assertNotIn("characterChanged", await self.say(phrase))
        phrase = await self.propose("Setze die Antwortlänge auf kurz")
        await self.say("Welche Version hast du?")
        self.assertNotIn("characterChanged", await self.say(phrase))
        phrase = await self.propose("Stelle das Sprechtempo auf 110 Prozent")
        self.front.character.save(character.defaults())
        self.assertNotIn("characterChanged", await self.say(phrase))
        phrase = await self.propose("Stelle die Lautstärke auf 60")
        self.assertNotIn("characterChanged", await self.say(phrase, device=True))
        self.assertEqual(self.front.character.data, character.defaults())
        self.cap(3)
        self.assertFalse(self.h.dialog.settings)

    async def limited_profile(self, **ceilings):
        desk = self.front.desk
        desk.set_policy(self.p, 4, dict(desk.policy.view(self.p)["tools"], **ceilings))
        self.register(rights=["partner", "settings", "context", "preferences", "nodes", "calendar"])
        await self.arm("browser")

    async def test_project_ceilings_explain_checked_rights_without_granting_actions(self):
        await self.limited_profile(partner=2, memory=2, calendar=2, nodes=2, home=2)
        before = model_control.settings(self.front.desk, self.p)
        page = await self.say("Zeig mir die Modellwahl")
        self.assertEqual(page["setting"], dict(topic="models", project=self.p))
        self.assertEqual((await self.say("Zeig mir die Autonomie"))["setting"],
                         dict(topic="autonomy", project=self.p))
        self.assertNotIn("setting", await self.say("Stelle das Textmodell auf Qwen4"))
        self.assertEqual(model_control.settings(self.front.desk, self.p), before)
        view = await self.say("Zeig mir die Spracherkennung")
        self.assertNotIn("setting", view)
        self.assertIn("Stufe 3", view["answer"])
        change = await self.say("Stelle die Lautstärke auf siebzig Prozent")
        self.assertIn("Stufe 4", change["answer"])
        self.assertNotIn("characterChanged", change)
        for response in (view, change):
            self.assertIn("Werkstatt auf 2", response["answer"])
            self.assertIn("Gedächtnis auf 2", response["answer"])
        self.assertFalse(self.h.dialog.settings)
        self.assertIn("setting", await self.chat("Zeig mir die Modellwahl"))
        response = await self.control("list")
        self.assertEqual(response.status, 200)
        info = " ".join((await response.json())["profiles"][0]["access"])
        for name in ("Kalender", "Smart Home", "Geräte und Räume", "Werkstatt", "Gedächtnis"):
            self.assertIn(name + " auf 2", info)
        self.assertIn("B1-Einstellungen per Sprache", info)
        self.assertFalse(self.up.requests)

    async def test_combined_limits_in_profile_distinguish_project_and_global_caps(self):
        desk = self.front.desk
        desk.set_policy(self.p, 2, dict(desk.policy.view(self.p)["tools"], partner=2, memory=2))
        self.register(rights=["partner", "settings", "context", "preferences"])
        for maximum in (4, 2):
            with patch.object(desk.policy, "maximum", maximum):
                response = await self.control("list")
                self.assertEqual(response.status, 200)
                rows = (await response.json())["profiles"][0]["access"]
                for label in ("Navigation", "Antwortvorlieben"):
                    line = next(s for s in rows if label in s and "Gesperrt" in s)
                    self.assertIn("Gedächtnis auf 2", line)
                    self.assertIn("Stufe 3", line)
                    self.assertEqual("Werkstatt auf 2" in line, label == "Navigation")
                    self.assertEqual("Projektstufe auf 2" in line, maximum == 4)
                    self.assertEqual("globale Obergrenze auf 2" in line, maximum == 2)

    async def test_view_only_needs_navigation_and_respects_withdrawn_tool(self):
        await self.limited_profile(partner=2, memory=1)
        view = await self.say("Zeig mir die Modellwahl")
        self.assertNotIn("setting", view)
        self.assertIn("Gedächtnis auf 1", view["answer"])
        self.assertNotIn("Werkstatt auf 2", view["answer"])
        self.assertNotIn("setting", await self.say("Zeig mir die Autonomie"))
        self.assertFalse(self.h.dialog.settings or self.up.requests)

    async def test_view_only_without_personal_grant_hides_limits(self):
        self.register(rights=["context"])
        await self.arm("browser")
        view = await self.say("Zeig mir die Modellwahl")
        self.assertNotIn("setting", view)
        self.assertNotIn("Gedächtnis auf", view["answer"])

    async def test_personal_preference_needs_memory_but_not_workshop(self):
        await self.limited_profile(partner=2, memory=2)
        reply = (await self.say("Antworte mir kurz"))["answer"]
        self.assertIn("Gedächtnis auf 2", reply)
        self.assertIn("Stufe 3", reply)
        self.assertNotIn("Werkstatt", reply)

    async def test_browser_only_setting_limit_distinguishes_navigation_and_change(self):
        await self.limited_profile(partner=3, memory=4)
        self.assertIn("setting", await self.say("Zeig mir die Modellwahl"))
        result = await self.say("Stelle die Lautstärke auf siebzig Prozent")
        self.assertIn("Werkstatt auf 3", result["answer"])
        self.assertNotIn("Gedächtnis", result["answer"])
        self.assertNotIn("Bestätige Einstellung", result["answer"])
        self.assertFalse(self.h.dialog.settings)

    async def test_profile_without_setting_right_does_not_learn_project_limits(self):
        desk = self.front.desk
        desk.set_policy(self.p, 4, dict(desk.policy.view(self.p)["tools"], memory=2))
        self.register(rights=["partner"])
        await self.arm("browser")
        result = await self.say("Stelle die Lautstärke auf siebzig Prozent")
        self.assertEqual(result["answer"], voice_settings.DENIED)
        self.assertNotIn("Gedächtnis", result["answer"])
        self.assertFalse(self.h.dialog.settings)

    async def test_no_implicit_grant_at_four(self):
        self.register(rights=["partner"])
        await self.arm("browser")
        self.assertIn("Unverändert", (await self.say("Stelle das Sprechtempo auf 95"))["answer"])
        self.assertFalse(self.h.dialog.settings)
        self.assertNotIn("setting", await self.say("Aktiviere den Lernmodus"))

    async def test_learning_start_needs_code_and_stop_needs_confirmed_run(self):
        self.register(rights=["partner", "settings"])
        await self.arm("browser")
        self.assertEqual((await self.say("Aktiviere den Lernmodus"))["setting"]["topic"], "learning")
        self.assertFalse((await self.api())["active"])
        await self.start()
        phrase = await self.propose("Schalte den Lernmodus aus")
        self.assertTrue((await self.api())["active"])
        self.assertIn("gestoppt", (await self.say(phrase))["answer"])
        self.assertFalse((await self.api())["active"])
