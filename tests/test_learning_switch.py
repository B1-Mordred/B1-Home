"""Local synthetic project runs, browser grants and a global pause."""
import time
import unittest

from app import dialog_insights, dialog_learning
import test_dialog_learning as learning
import test_dialog_permissions as permissions
import test_self_help as help_tests
import test_speakers as speakers


class LearningSwitch(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    api = learning.DialogLearning.api
    chat = learning.DialogLearning.chat
    settings = learning.DialogLearning.settings
    start = learning.DialogLearning.start
    stored = learning.DialogLearning.stored
    change_project = permissions.BrowserLearning.change_project
    remember = permissions.BrowserLearning.remember
    say = help_tests.Help.say
    propose = help_tests.Help.propose

    async def switch(self, enabled, *, reject=False, **changes):
        master = (await self.api())["master"]
        body = dict(action="dialogLearning", verb="master", project=self.p, enabled=enabled,
                    revision=master["revision"], code=self.code, confirm=True) | changes
        response = await self.post("desk", **body)
        if reject:
            self.assertEqual(response.status, 422)
            await response.read()
            self.assertEqual((await self.api())["master"], master)
            return
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        result = await response.json()
        self.assertEqual(set(result), {"project", "master"})
        self.assertEqual(result["project"], self.p)
        self.assertEqual(set(result["master"]), {"enabled", "revision", "canManage"})
        self.assertIs(result["master"]["enabled"], enabled)
        self.assertNotEqual(result["master"]["revision"], master["revision"])
        return result["master"]

    async def test_only_confirmed_local_admin_can_change_current_revision(self):
        public = (await (await self.client.get("/api/status")).json())["dialogLearning"]
        revision = public["master"]["revision"]
        self.assertTrue(public["master"]["enabled"] and public["master"]["canManage"])
        self.assertFalse(public["active"] or public["projectActive"] or public["joined"])
        for change in (dict(confirm=False), dict(confirm=1), dict(code="falsch"), dict(code=None),
                       dict(project="Labor"), dict(revision="alt"), dict(run="")):
            with self.subTest(field=tuple(change)):
                await self.switch(False, reject=True, **change)
        await self.switch(0, reject=True)
        await self.switch(True, reject=True)
        await self.switch(False)
        await self.switch(True, reject=True, revision=revision)
        await self.switch(True)
        await self.switch(False, reject=True, revision=revision)
        self.assertEqual(self.stored(), [])
        self.assertFalse(self.front.browsers.has_learning(project=self.p))
        self.cap(3)
        self.assertFalse((await self.api())["master"]["canManage"])
        await self.switch(False, reject=True)

    async def test_pause_blocks_collection_details_and_standalone_review_without_erasing(self):
        state = await self.api("start", run="", duration=7200, code=self.code, review=True, autoText=True)
        run = state["run"]
        for _ in range(3):
            await self.chat(answer="")
        db = self.front.desk.db
        signals = dialog_insights.review(db, int(time.time()), 4)
        self.assertTrue(signals)
        before = self.stored()
        await self.switch(False)
        state = await self.api()
        self.assertTrue(state["projectActive"])
        self.assertFalse(state["active"] or state["joined"] or state["canRemember"] or state["count"])
        self.assertFalse(list(dialog_insights.eligible(db, int(time.time()), 4)))
        self.assertFalse(dialog_insights.review(db, int(time.time()), 4))
        await self.api("start", run=run, code=self.code, duration=0, reject=True)
        await self.api("join", run=run, code=self.code, reject=True)
        await self.api("remember", run=run, code=self.code, confirm=True, reject=True)
        await self.chat(answer="")
        self.assertEqual(self.stored(), before)
        await self.switch(True)
        self.assertEqual(dialog_insights.review(db, int(time.time()), 4), signals)
        self.assertEqual(self.stored(), before)
        await self.chat()
        self.assertEqual((await self.api())["currentCount"], 4)

    async def test_pause_survives_restart_and_each_browser_keeps_only_its_own_grant(self):
        run = await self.remember()
        disabled = await self.switch(False)
        self.front.sessions.pop(self.sid)
        self.front.desk.dialog_learning = dialog_learning.DialogLearning(self.front.desk)
        await self.login()
        st = await self.api()
        self.assertEqual(st["master"], disabled)
        self.assertTrue(st["projectActive"] and st["remembered"] and st["voice"])
        self.assertFalse(st["joined"] or st["active"])
        await self.switch(True)
        st = await self.api()
        self.assertEqual(st["run"], run)
        self.assertTrue(st["active"] and st["remembered"] and st["voice"] and st["joined"])
        await self.switch(False)
        self.client.session.cookie_jar.clear()
        await self.login()
        await self.switch(True)
        st = await self.api()
        self.assertTrue(st["active"])
        self.assertFalse(st["joined"] or st["remembered"] or st["voice"])

    async def test_other_project_pauses_too_and_disconnect_survives_resume(self):
        project = self.p
        first = await self.remember()
        await self.change_project("Labor")
        second = await self.remember()
        await self.change_project(project)
        await self.switch(False)
        st = await self.change_project("Labor")
        self.assertTrue(st["remembered"] and st["projectActive"])
        self.assertFalse(st["joined"] or st["active"])
        await self.api("disconnect", run=second)
        await self.change_project(project)
        await self.switch(True)
        st = await self.api()
        self.assertEqual(st["run"], first)
        self.assertTrue(st["joined"] and st["remembered"])
        st = await self.change_project("Labor")
        self.assertEqual(st["run"], second)
        self.assertFalse(st["joined"] or st["remembered"] or st["voice"])

    async def test_toggle_discards_late_events_rejections_and_queued_work(self):
        await self.remember()
        owner = self.front.desk.dialog_learning
        session = self.front.sessions[self.sid]
        turn = owner.begin(self.sid)
        voice = owner.begin(self.sid, voice=True)
        for key in ("dialogShadow", "dialogPrevious", "dialogJobs", "dialogAudio", "speechHint"):
            session[key] = {}
        session["busy"] = True
        await self.switch(False)
        session["busy"] = False
        self.assertIsNone(owner.begin(self.sid))
        self.assertIsNone(owner.begin(self.sid, voice=True))
        await self.switch(True)
        for key in ("dialogShadow", "dialogPrevious", "dialogJobs", "dialogAudio", "speechHint"):
            self.assertNotIn(key, session)
        turn.finish("failed")
        voice.rejection("short")
        self.assertFalse((await self.api())["events"])
        self.assertFalse(owner.db.execute("SELECT 1 FROM dialog_rejections").fetchone())
        current = owner.begin(self.sid)
        current.finish("failed")
        self.assertEqual((await self.api())["currentCount"], 1)

    async def test_stale_session_cannot_rejoin_with_pre_pause_references(self):
        run = await self.start()
        session = self.front.sessions[self.sid]
        session.pop("dialogConsent")
        session.update(dialogShadow={1: (run, 0, None)}, dialogAudio={"old": (run, 1, 0, False)},
                       dialogJobs={1: (run, 1)}, speechHint=(run, 0, []))
        await self.switch(False)
        await self.switch(True)
        self.assertFalse((await self.api())["joined"])
        await self.api("join", run=run, code=self.code)
        for key in ("dialogAudio", "dialogShadow", "dialogJobs", "speechHint"):
            self.assertNotIn(key, session)

    async def test_invalid_or_missing_switch_stays_closed_on_restart(self):
        st = await self.api("start", run="", duration=1800, code=self.code, review=True)
        desk = self.front.desk
        self.assertTrue(list(dialog_insights.eligible(desk.db, int(time.time()), 4)))
        for sql in ("UPDATE dialog_master SET revision='alt'", "DELETE FROM dialog_master"):
            with self.subTest(sql=sql):
                with desk.db:
                    desk.db.execute(sql)
                desk.dialog_learning = dialog_learning.DialogLearning(desk)
                state = await self.api()
                self.assertEqual(state["master"], dict(enabled=False, revision="", canManage=False))
                self.assertTrue(state["projectActive"])
                self.assertFalse(state["active"] or state["joined"])
                self.assertIsNone(desk.dialog_learning.begin(self.sid))
                self.assertFalse(list(dialog_insights.eligible(desk.db, int(time.time()), 4)))
                await self.switch(False, reject=True, revision="alt")
        await self.api("stop", run=st["run"])
        self.assertFalse((await self.api())["projectActive"])

    async def test_stop_erase_expiry_and_policy_revocation_are_final(self):
        run = await self.remember()
        await self.switch(False)
        await self.api("stop", run=run)
        await self.switch(True)
        self.assertFalse((await self.api())["active"])
        self.assertFalse(self.front.browsers.has_learning(project=self.p))
        run = await self.start(run=run)
        await self.switch(False)
        self.front.desk.dialog_learning.deadlines[self.p] = 0
        await self.switch(True)
        self.assertFalse((await self.api())["active"])
        run = await self.remember(run)
        await self.switch(False)
        self.cap(2)
        self.cap(4)
        await self.switch(True)
        st = await self.api()
        self.assertFalse(st["active"] or st["joined"] or st["remembered"])
        await self.switch(False)
        await self.api("erase", run=run, code=self.code)
        await self.switch(True)
        self.assertEqual(self.stored(), [])

    async def test_confirmed_spoken_stop_during_pause_and_emergency(self):
        self.h.selection.delay = .001
        self.bypass_signal()
        self.i = 0
        self.register(rights=["partner", "settings", "context"])
        await self.arm("browser")
        run = await self.start()
        await self.switch(False)
        self.assertIn("global pausiert", (await self.say("Ist dein Lernmodus aktiv?"))["answer"])
        phrase = await self.propose("Schalte den Lernmodus aus")
        self.assertTrue((await self.api())["projectActive"])
        self.assertIn("gestoppt", (await self.say(phrase))["answer"])
        await self.switch(True)
        self.assertFalse((await self.api())["active"])
        await self.start(run=run)
        await self.switch(False)
        self.assertEqual((await self.post("desk", action="emergency")).status, 200)
        await self.switch(True, reject=True)
        self.assertFalse((await self.api())["projectActive"])
