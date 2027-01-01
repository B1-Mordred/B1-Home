"""Local diagnostics have an explicit consent scope, independent of AI autonomy."""
import time
import unittest
from unittest.mock import patch

from app import authority, dialog_insights, dialog_learning, dialog_report
import test_device_admin as personal
import test_dialog_learning as local
import test_speakers as voices
import test_system_admin as system


class GlobalLearning(voices.Rig, unittest.IsolatedAsyncioTestCase):
    sign = system.SystemAdmin.sign
    api = system.SystemAdmin.api
    chat = local.DialogLearning.chat
    settings = local.DialogLearning.settings

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.cap(0)
        await self.sign()

    async def status(self, proof=None):
        reply = await self.api("status", proof)
        self.assertEqual(reply.status, 200)
        return (await reply.json())["dialogLearning"]

    async def change(self, verb, *, reject=False, proof=None, **extra):
        state = await self.status(proof)
        body = dict(action="dialogLearning", project=self.p, verb=verb, code=self.code,
                    revision=state["master"]["revision"], confirm=True)
        if verb in ("systemReport", "systemErase"):
            body["systemVersion"] = state.get("systemVersion", "")
        reply = await self.api("desk", proof, **(body | extra))
        if reject:
            self.assertEqual(reply.status, 422)
            self.assertEqual((await self.status(proof))["master"], state["master"])
            return
        self.assertEqual(reply.status, 200)
        self.assertEqual(reply.headers["Cache-Control"], "no-store")
        return await reply.json()

    def windows(self):
        return {run["project"]: len(events) for run, events in dialog_insights.eligible(
                self.d.db, int(time.time()), self.d.policy.maximum)}

    async def test_admin_controls_and_reports_at_each_level_without_changing_rights(self):
        for level in range(5):
            with self.subTest(level=level):
                self.cap(level)
                await self.sign()
                policy = self.d.policy.view(self.p)
                self.assertTrue((await self.status())["master"]["canManage"])
                enabled = await self.change("systemStartAll")
                self.assertTrue(enabled["active"] and enabled["allLevelsSince"])
                self.assertFalse(enabled["joined"] or self.s["voiceMemory"])
                await self.chat()
                state = await self.status()
                self.assertNotIn("pairs", state)
                self.assertEqual(state["currentCount"], 1)
                self.assertEqual(self.windows(), {self.p: 1})
                await self.change("systemReport", reject=True, code="wrong")
                report = await self.change("systemReport")
                self.assertEqual(report["pairs"][0]["question"], local.QUESTION)
                self.assertTrue(report["systemReport"])
                await self.change("systemErase")
                self.assertEqual(self.windows(), {})
                self.assertTrue((await self.status())["active"])
                await self.change("systemStop")
                await self.change("master", enabled=True)
                self.assertEqual(self.d.policy.view(self.p), policy)
                self.assertFalse(self.s["voiceMemory"] or self.s.get("dialogConsent"))

    async def test_independent_project_windows_and_local_counters_at_zero(self):
        self.d.policy.maximum = 0
        await self.change("systemStartAll")
        for _ in range(3):
            await self.chat(answer="")
        self.assertTrue(dialog_insights.review(self.d.db, int(time.time()), 0))
        other = "Zweites"
        self.d.set_policy(other, 0, dict.fromkeys(authority.TOOLS, 0))
        await self.settings(project=other)
        self.p = other
        await self.chat(prompt="Wie entsteht Morgentau?")
        self.assertEqual(self.windows(), {"Allgemein": 3, other: 1})
        self.assertFalse((await self.status(""))["master"]["canManage"])
        await self.change("systemReport", reject=True, proof="")
        reply = await self.post("personal", action="system", project=self.p, code=self.code)
        self.proof = (await reply.json())["deviceAdmin"]["proof"]
        report = await self.change("systemReport")
        self.assertEqual(report["count"], 1)
        self.assertNotIn(local.QUESTION, str(report))
        self.assertNotIn("Morgentau", str(dialog_insights.review(self.d.db, int(time.time()), 0)))
        totals = dialog_report.report(self.d.db, int(time.time()), 0, view="health",
                                      since=0, versions=None, event=None)
        self.assertEqual(len(totals["windows"]), 2)
        await self.change("systemErase")
        self.assertEqual(self.windows(), {"Allgemein": 3})
        await self.change("systemStop")
        self.assertFalse(self.windows())

    async def test_personal_run_and_model_permissions_do_not_follow_diagnostics(self):
        response = await self.api("desk", project=self.p, action="dialogLearning", verb="start",
                                  run="", duration=1800, code=self.code)
        self.assertEqual(response.status, 422)
        await self.change("systemStartAll")
        for level, tools in ((0, {}), (4, {"practice": 1}), (4, {"memory": 0}), (4, {"plan": 1})):
            self.d.set_policy(self.p, level, dict(dict.fromkeys(authority.TOOLS, 4), **tools))
            await self.sign()
            state = await self.status()
            self.assertTrue(state["active"])
            self.assertFalse(self.d.dialog_learning.allowed(self.p))
            self.assertTrue(state["shadowBlock"])
            await self.chat()
            self.assertFalse(self.s.get("dialogShadow"))
            self.assertFalse(self.d.dialog_learning.capture_state(self.p, self.s)["shadow"])
        self.assertEqual(self.windows(), {self.p: 4})
        self.assertFalse(self.d.db.execute("SELECT 1 FROM dialog_runs WHERE active=1").fetchone())

    async def test_explicit_scope_and_current_local_admin_required(self):
        with patch.object(self.front.mind, "learn", None):
            self.assertFalse((await self.status())["diagnosticsReady"])
            await self.change("systemStartAll", reject=True)
        for field in (dict(confirm=False), dict(confirm=1), dict(code="wrong"), dict(project="Andere"),
                      dict(revision="old"), dict(unknown=True), dict(proof="")):
            await self.change("systemStartAll", reject=True, **field)
        await self.change("systemExpand", reject=True)
        self.assertFalse((await self.status("")).get("system"))
        await self.change("systemStartAll")
        await self.change("systemExpand", reject=True)
        await self.chat()
        await self.api("personal", action="endDevices")
        state = await self.status()
        self.assertTrue(state["active"])
        self.assertFalse(state["master"]["canManage"])
        self.assertNotIn("currentCount", state)
        for verb in ("systemReport", "systemErase", "systemStop"):
            await self.change(verb, reject=True)
        self.assertEqual(self.windows(), {self.p: 1})

    async def test_project_stop_explains_the_continuing_run_and_cancels_pending_turns(self):
        await self.change("systemStartAll")
        draft = await self.d.dispatch(self.p, self.s, dict(action="policy", level=1,
                                     tools=dict.fromkeys(authority.TOOLS, 1)))
        self.assertIn("alle Projektstufen", draft["preview"])
        pending = self.d.dialog_learning.begin(self.sid)
        reply = await self.api("desk", project=self.p, action="halt")
        self.assertIn("systemweite Lernmodus bleibt aktiv", (await reply.json())["text"])
        pending.finish("failed")
        await self.chat()
        self.assertEqual(self.windows(), {self.p: 1})
        self.assertEqual(self.d.policy.view(self.p)["level"], 0)

    async def test_confirmed_personal_admin_may_manage_learning_without_starting_it_on_login(self):
        self.pin = personal.DeviceAdmin.pin
        self.ident = self.register(rights=[])
        self.assertEqual(await personal.DeviceAdmin.change(self, self.pin), 200)
        await personal.DeviceAdmin.unlock(self)
        initial = await self.status()
        self.assertTrue(initial["master"]["canManage"])
        self.assertFalse(initial["active"] or self.s["voiceMemory"])
        await self.change("systemStartAll", reject=True, code="wrong")
        await self.change("systemStartAll", reject=True, proof="")
        self.assertTrue((await self.change("systemStartAll"))["active"])
        await self.change("systemStop")
        await self.change("master", enabled=True)
        await self.api("personal", action="endDevices")
        self.assertFalse((await self.status())["master"]["canManage"])
        await self.change("master", enabled=False, reject=True)

    async def test_verified_browser_and_b1_speech_with_learning_tools_at_zero(self):
        self.d.set_policy(self.p, 2, {"speakers": 2, "plan": 0, "memory": 0, "practice": 0})
        await self.sign()
        self.register(rights=["context"])
        await self.change("systemStartAll")
        self.assertFalse(self.d.dialog_learning.allowed(self.p))
        await self.arm("browser", "device")
        self.bypass_signal()
        self.h.selection.delay = .001
        # The synthetic speech worker and the test browser use separate proofs.
        with patch.object(self, "proof", voices.measure()):
            for i, device in enumerate((True, False), 1):
                self.text = "Welche Werkzeuge hast du?" if device else "Was kannst du?"
                self.assertEqual((await self.speak(i, device=device)).status, 200)
        report = await self.change("systemReport")
        self.assertEqual(report["currentVoiceCount"], 2)
        self.assertEqual([r["entry"] for r in report["events"]], ["browser", "station"])
        self.assertEqual(len(report["pairs"]), 2)
        self.assertFalse(self.s["voiceMemory"])
        self.assertFalse(self.up.requests)

    async def test_no_voice_permission_or_classic_dictation_from_global_switch(self):
        await self.change("systemStartAll")
        await self.chat(source="paste")
        await self.chat(source="voice")
        self.register(rights=[])
        self.assertNotEqual((await self.control("arm", channels=["browser"])).status, 200)
        classic = await self.post("chat", prompt=local.QUESTION, source="voice", skipAutoSearch=True)
        self.assertEqual(classic.status, 403)
        self.assertEqual((await self.status())["currentCount"], 0)
        self.cap(2)
        await self.sign()
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        self.text = "Was kannst du?"
        with patch.object(self, "proof", voices.measure()):
            self.assertEqual((await self.speak()).status, 200)
        report = await self.change("systemReport")
        self.assertEqual(report["currentVoiceCount"], 0)
        self.assertFalse(report["pairs"])

    async def test_legacy_update_requires_confirmation_keeps_range_and_rejects_late_turns(self):
        self.cap(4)
        await self.sign()
        old = await self.change("systemStart")
        self.assertIsNone(old["allLevelsSince"])
        await self.chat()
        with self.d.db:
            self.d.db.execute("DROP TABLE dialog_system_scope")
        self.assertIsNone(dialog_insights.system_grant(self.d.db)["allLevelsSince"])
        self.d.dialog_learning = owner = dialog_learning.DialogLearning(self.d)
        self.assertEqual(self.windows(), {self.p: 1})
        self.assertIsNone((await self.status())["allLevelsSince"])
        other = "Labor"
        self.d.set_policy(other, 0, dict.fromkeys(authority.TOOLS, 0))
        self.assertFalse(owner.system_active(other))
        late = owner.begin(self.sid)
        await self.change("systemExpand", reject=True, confirm=False)
        await self.change("systemExpand", reject=True, code="wrong")
        self.assertFalse(owner.system_active(other))
        revised = await self.change("systemExpand")
        self.assertEqual(revised["started"], old["started"])
        self.assertNotEqual(revised["master"]["revision"], old["master"]["revision"])
        self.assertTrue(owner.system_active(other))
        late.finish("empty")
        await self.change("systemStop", reject=True, revision=old["master"]["revision"])
        self.d.dialog_learning = dialog_learning.DialogLearning(self.d)
        self.assertEqual(self.windows(), {self.p: 1})
        self.assertTrue(self.d.dialog_learning.system_active(other))
        self.assertEqual((await self.change("systemReport"))["count"], 1)
        await self.change("systemStop")
        self.assertFalse(self.d.db.execute("SELECT 1 FROM dialog_system_scope").fetchone())
        await self.change("systemStart")
        self.assertFalse(self.d.dialog_learning.system_active(other))

    async def test_legacy_low_project_can_extend_without_relaxing_its_policy(self):
        await self.change("systemStart")
        self.assertFalse((await self.status())["active"])
        await self.chat()
        self.assertFalse(self.windows())
        with self.d.db:
            self.d.db.execute("INSERT INTO dialog_system_scope VALUES(1, 'stale', 1)")
        self.assertFalse(self.d.dialog_learning.system_active(self.p))
        await self.change("systemExpand")
        await self.chat()
        self.assertEqual(self.windows(), {self.p: 1})
        self.assertEqual(self.d.policy.view(self.p)["level"], 0)

    async def test_private_mode_disabled_services_stop_and_rights_changes(self):
        await self.change("systemStartAll")
        owner = self.d.dialog_learning
        await self.chat()
        self.assertEqual(self.windows(), {self.p: 1})
        turn = owner.begin(self.sid)
        await self.settings(private=True)
        self.assertIsNone(owner.begin(self.sid))
        self.assertFalse(self.windows())
        await self.settings()
        turn.finish("failed")
        self.assertFalse(self.windows())
        for obj, attr, value in ((self.front.mind, "learn", None), (self.front, "remote", True)):
            with patch.object(obj, attr, value):
                self.assertFalse(owner.system_active(self.p))
                self.assertIsNone(owner.begin(self.sid))
        await self.sign()
        await self.chat()
        self.assertEqual(self.windows(), {self.p: 1})
        task = owner.begin(self.sid)
        old = await self.status()
        self.d.set_policy(self.p, 1, dict.fromkeys(authority.TOOLS, 1))
        task.finish("empty")
        self.assertFalse((await self.status())["master"]["canManage"])
        await self.sign()
        await self.change("systemReport", reject=True, systemVersion=old["systemVersion"])
        self.assertEqual(self.windows(), {self.p: 1})
        station = owner.begin_input(self.p, "station", lambda: None)
        self.d.initiative.emergency(self.p)
        station.finish("failed")
        self.assertFalse(self.windows())
        self.assertFalse(owner.system_active(self.p))
        self.assertFalse((await self.status())["master"]["canManage"])
        self.assertIsNone(owner.begin(self.sid))
        self.assertIsNotNone(dialog_insights.system_grant(self.d.db))
