"""Synthetic browser logins and project grants. No real voice or browser state."""
from pathlib import Path
import unittest
from aiohttp.test_utils import TestClient

from app import browser_access, dialog_learning
import test_dialog_learning as learning
import test_speakers as speakers


class BrowserLearning(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    api = learning.DialogLearning.api
    settings = learning.DialogLearning.settings
    chat = learning.DialogLearning.chat

    async def remember(self, run=""):
        state = await self.api("remember", run=run, confirm=True, code=self.code)
        self.assertTrue(all(state[k] for k in ("active", "joined", "voice", "remembered",
                                               "autoText", "review", "coaching", "detail", "shadow")))
        self.assertEqual(state["duration"], 0)
        return state["run"]

    async def change_project(self, project):
        await self.settings(project=project, voice=True)
        self.p = project
        return await self.api()

    async def test_confirmation_does_not_upgrade_old_run(self):
        for confirm, code in ((False, self.code), (1, self.code), (True, "falsch")):
            await self.api("remember", run="", code=code, confirm=confirm, reject=True)
        self.assertFalse((await self.api())["active"])
        st = await self.api("start", run="", code=self.code, duration=0, remember=True)
        self.assertFalse(st["remembered"] or st["canRemember"])
        await self.api("remember", run=st["run"], confirm=True, code=self.code, reject=True)
        await self.login()
        self.assertFalse((await self.api())["joined"])
        await self.api("stop", run=st["run"])
        run = await self.remember(st["run"])
        await self.api("disconnect", run=st["run"], reject=True)
        self.assertEqual((await self.api())["run"], run)

    async def test_restart_authentication_then_verified_speech(self):
        before = self.front.desk.policy.view(self.p)
        run = await self.remember()
        cookie, = [c for c in self.client.session.cookie_jar if c.key == browser_access.LEARNING_COOKIE]
        self.assertTrue(cookie["httponly"])
        self.assertEqual((cookie["path"], cookie["samesite"]), ("/api", "Strict"))
        raw = str(self.front.browsers.db.execute("SELECT * FROM learning").fetchall())
        for marker in (self.p, cookie.value, run, self.code):
            self.assertNotIn(repr(marker), raw)
        self.front.sessions.pop(self.sid)
        self.front.browsers.db.close()
        self.front.browsers = browser_access.Browsers(Path(self.temp.name), self.code)
        self.front.desk.dialog_learning = dialog_learning.DialogLearning(self.front.desk)
        self.assertEqual((await self.client.get("/api/status")).status, 401)
        await self.login()
        self.assertTrue((await self.api())["remembered"])
        self.assertEqual((await self.post("reset")).status, 200)
        self.assertTrue((await self.api())["voice"])
        self.assertEqual(before, self.front.desk.policy.view(self.p))
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay = .001
        self.text = learning.QUESTION
        self.up.message = {"content": learning.ANSWER}
        self.assertEqual((await (await self.speak()).json())["answer"], learning.ANSWER)
        state = await self.api()
        self.assertEqual((state["currentCount"], state["events"][0]["source"]), (1, "voice"))

    async def test_independent_browsers_and_replay_after_logout(self):
        run = await self.remember()
        jar = self.client.session.cookie_jar
        proof = {c.key: c.value for c in jar if c.key == browser_access.LEARNING_COOKIE}
        self.assertEqual(len(proof), 1)
        jar.clear()
        await self.login()
        st = await self.api()
        self.assertTrue(st["active"])
        self.assertFalse(st["joined"] or st["voice"] or st["remembered"])
        await self.remember(run)
        await self.api("disconnect", run=run)
        await self.login()
        self.assertFalse((await self.api())["joined"])
        jar.clear()
        jar.update_cookies(proof, self.site.make_url("/api/desk"))
        await self.login()
        self.assertTrue((await self.api())["remembered"])
        self.assertEqual((await self.post("logout")).status, 200)
        jar.update_cookies(proof, self.site.make_url("/api/desk"))
        await self.login()
        self.assertFalse((await self.api())["joined"])

    async def test_update_reopens_both_databases_and_preserves_a_stop(self):
        run = await self.remember()
        # Same browser address and state directory, brand new web application.
        host = self.site.make_url("/").host_port_subcomponent
        self.origin["Host"] = host
        for expected in (True, False):
            jar = self.client.session.cookie_jar
            await self.client.close()
            port = self.front.port
            self.front = type(self.front)(Path(self.temp.name), Path(self.temp.name, "progress.json"))
            self.front.port = port
            self.site = await self.listen(self.front.app())
            self.client = TestClient(self.site, cookie_jar=jar)
            self.addAsyncCleanup(self.client.close)
            self.assertEqual((await self.post("desk", action="dialogLearning", verb="status",
                                              project=self.p)).status, 401)
            await self.login()
            st = await self.api()
            self.assertEqual((st["remembered"], st["voice"], st["active"]), (expected,) * 3)
            self.assertEqual(st["run"], run)
            if expected:
                await self.api("stop", run=run)

    async def test_project_limits_warn_before_stopping_learning_and_forgetting_browser(self):
        desk = self.front.desk
        session = self.front.sessions[self.sid]
        desk.set_policy(self.p, 4, dict(desk.policy.view(self.p)["tools"], office=2))
        policy = desk.policy.view(self.p)
        await self.remember()

        async def preview(tools):
            return await desk.dispatch(self.p, session, dict(action="policy", level=policy["level"], tools=tools))

        same = await preview(policy["tools"])
        self.assertIn("bleiben erhalten", same["preview"])
        self.assertNotIn("Lernmodus endet", same["preview"])
        previous = dict(policy["tools"], office=3)
        retained = await preview(previous)
        self.assertIn("gültige Browserfreigaben bleiben erhalten", retained["preview"])
        self.assertNotIn("Lernmodus endet", retained["preview"])
        before = await self.api()
        await desk.dispatch(self.p, session, dict(action="confirm", token=retained["token"], code=self.code))
        after = await self.api()
        self.assertEqual(after["run"], before["run"])
        for flag in ("active", "voice", "joined", "remembered"):
            self.assertTrue(after[flag])
        self.assertEqual(desk.policy.view(self.p)["epoch"], policy["epoch"] + 1)
        # A real reduction still withdraws the browser grant, even if learning remains possible.
        tools = dict(previous, office=2)
        changed = await preview(tools)
        text = changed["preview"]
        self.assertLess(text.index("Lernmodus endet"), text.index("Obergrenzen"))
        self.assertIn("dauerhafte Lernfreigabe", text)
        self.assertIn("alle Browser", text)
        self.assertIn("Standort", text)
        await desk.dispatch(self.p, session, dict(action="discard"))
        self.assertTrue((await self.api())["active"])
        self.assertTrue(self.front.browsers.has_learning(project=self.p))
        changed = await preview(tools)
        await desk.dispatch(self.p, session, dict(action="confirm", token=changed["token"], code=self.code))
        self.assertTrue(desk.dialog_learning.allowed(self.p))
        self.assertFalse((await self.api())["active"])
        self.assertFalse(self.front.browsers.has_learning(project=self.p))

    async def test_same_run_survives_related_increases_without_new_shadow_rights(self):
        desk = self.front.desk
        session = self.front.sessions[self.sid]
        limits = dict(desk.policy.view(self.p)["tools"], memory=2, plan=2, practice=2, nodes=2, home=2)
        desk.set_policy(self.p, 4, limits)
        run = await self.remember()
        desk.automation = True
        before = await self.api()
        for change in (dict(home=3, nodes=3), dict(plan=3), dict(memory=3, practice=3)):
            limits.update(change)
            session["dialogShadow"] = {}
            proposal = await desk.dispatch(self.p, session, dict(action="policy", level=4, tools=limits))
            self.assertIn("gültige Browserfreigaben bleiben erhalten", proposal["preview"])
            await desk.dispatch(self.p, session, dict(action="confirm", token=proposal["token"], code=self.code))
            self.assertNotIn("dialogShadow", session)
            state = await self.api()
            self.assertEqual(state["run"], run)
            self.assertEqual(state["started"], before["started"])
            self.assertTrue(all(state[k] for k in ("active", "voice", "joined", "remembered")))
            self.assertEqual(state["shadowBlock"], "level")
        await self.login()
        self.assertTrue((await self.api())["remembered"])

    async def test_increase_does_not_extend_time_or_activate_shadow(self):
        desk = self.front.desk
        limits = dict(desk.policy.view(self.p)["tools"], plan=2, memory=2)
        desk.set_policy(self.p, 4, limits)
        initial = await self.api("start", run="", code=self.code, duration=1800)
        deadline = desk.dialog_learning.deadlines[self.p]
        desk.set_policy(self.p, 4, dict(limits, plan=3))
        state = await self.api()
        self.assertTrue(state["active"] and state["joined"])
        self.assertFalse(state["remembered"] or state["shadow"])
        self.assertEqual(state["run"], initial["run"])
        self.assertEqual(desk.dialog_learning.deadlines[self.p], deadline)

    async def test_new_voice_or_shadow_scope_requires_fresh_consent(self):
        desk = self.front.desk
        for tool in ("speakers", "plan"):
            with self.subTest(tool=tool):
                limits = dict(desk.policy.view(self.p)["tools"])
                limits[tool] = 3
                desk.set_policy(self.p, 4, limits)
                await self.remember((await self.api())["run"])
                limits[tool] = 4
                session = self.front.sessions[self.sid]
                proposal = await desk.dispatch(self.p, session, dict(action="policy", level=4, tools=limits))
                self.assertIn("Lernmodus endet", proposal["preview"])
                self.assertIn("Sprachrechte" if tool == "speakers" else "Schattenbewertung", proposal["preview"])
                await desk.dispatch(self.p, session, dict(action="confirm", token=proposal["token"], code=self.code))
                self.assertFalse((await self.api())["active"])
                self.assertFalse(self.front.browsers.has_learning(project=self.p))

    async def test_plan_four_preserves_run_without_shadow_and_rechecks_preview(self):
        desk = self.front.desk
        session = self.front.sessions[self.sid]
        limits = dict(desk.policy.view(self.p)["tools"], plan=3)
        desk.set_policy(self.p, 4, limits)
        run = (await self.api("start", run="", code=self.code, duration=1800))["run"]
        limits["plan"] = 4
        proposal = await desk.dispatch(self.p, session, dict(action="policy", level=4, tools=limits))
        self.assertIn("gültige Browserfreigaben bleiben erhalten", proposal["preview"])
        await self.api("stop", run=run)
        active = await self.api("start", run=run, code=self.code, duration=1800, autoText=True,
                                review=True, coaching=True, detail=True, shadow=True)
        self.assertTrue(active["shadow"])
        with self.assertRaisesRegex(ValueError, "erneut prüfen"):
            await desk.dispatch(self.p, session, dict(action="confirm", token=proposal["token"], code=self.code))
        self.assertEqual(desk.policy.limit(self.p, "plan"), 3)
        self.assertTrue((await self.api())["active"])
        await self.api("stop", run=active["run"])
        plain = await self.api("start", run=active["run"], code=self.code, duration=1800)
        desk.set_policy(self.p, 4, limits)
        state = await self.api()
        self.assertEqual(state["run"], plain["run"])
        self.assertTrue(state["active"])
        self.assertFalse(state["shadow"])

    async def test_increase_cannot_recover_expired_stale_or_withdrawn_consent(self):
        desk = self.front.desk
        for reason in ("expired", "stale", "withdrawn", "private", "mixed"):
            with self.subTest(reason=reason):
                desk.set_policy(self.p, 4, dict(desk.policy.view(self.p)["tools"], office=2, cad=3))
                run = await self.remember((await self.api())["run"])
                tools = dict(desk.policy.view(self.p)["tools"], office=3)
                if reason == "expired":
                    desk.db.execute("UPDATE dialog_runs SET duration=60,started=0 WHERE project=?", (self.p,))
                if reason == "stale":
                    desk.db.execute("UPDATE dialog_runs SET epoch=epoch-1 WHERE project=?", (self.p,))
                if reason == "withdrawn":
                    await self.api("stop", run=run)
                if reason == "private":
                    self.front.sessions["other"] = dict(project=self.p, private=True)
                if reason == "mixed":
                    tools["cad"] = 2
                desk.set_policy(self.p, 4, tools)
                self.front.sessions.pop("other", None)
                self.assertFalse(self.front.browsers.has_learning(project=self.p))
                state = await self.api()
                self.assertFalse(state["active"] or state["remembered"] or state["joined"])

    async def test_independent_change_does_not_transfer_a_grant(self):
        desk = self.front.desk
        desk.set_policy(self.p, 4, dict(desk.policy.view(self.p)["tools"], office=2))
        project = self.p
        run = await self.remember()
        await self.change_project("Labor")
        desk.set_policy(project, 4, dict(desk.policy.view(project)["tools"], office=3))
        state = await self.api()
        self.assertFalse(state["joined"] or state["remembered"] or state["voice"])
        self.assertEqual((await self.change_project(project))["run"], run)
        desk.initiative.emergency(project)
        self.assertFalse(self.front.browsers.has_learning(project=project))
        self.assertFalse(desk.dialog_learning.current(project).get("active"))

    async def test_each_project_needs_its_own_grant(self):
        original = self.p
        run = await self.remember()
        st = await self.change_project("Werkstatt")
        self.assertFalse(st["voice"] or st["joined"] or st["remembered"])
        other = await self.remember()
        self.assertNotEqual(run, other)
        self.assertTrue((await self.change_project(original))["remembered"])
        await self.api("stop", run=run)
        self.assertTrue((await self.change_project("Werkstatt"))["remembered"])
        self.assertFalse((await self.change_project(original))["joined"])

    async def test_voice_off_and_private_mode_withdraw(self):
        run = await self.remember()
        await self.settings(voice=False)
        await self.login()
        st = await self.api()
        self.assertFalse(st["voice"] or st["joined"])
        await self.remember(run)
        await self.settings(private=True)
        await self.settings()
        await self.login()
        st = await self.api()
        self.assertFalse(st["active"] or st["joined"] or st["voice"])

    async def test_revocation_blocks_pending_write_and_future_login(self):
        await self.remember()
        turn = self.front.desk.dialog_learning.begin(self.sid)
        self.assertIsNotNone(turn)
        self.cap(1)
        self.cap(4)
        turn.finish("failed")
        self.assertFalse(self.front.desk.db.execute("SELECT 1 FROM dialog_events").fetchone())
        await self.login()
        st = await self.api()
        self.assertFalse(st["voice"] or st["joined"] or st["active"])

    async def test_forget_browser_and_emergency(self):
        run = await self.remember()
        pending = self.front.desk.dialog_learning.begin(self.sid)
        self.front.browsers.forget()
        pending.finish("failed")
        st = await self.api()
        self.assertFalse(st["voice"] or st["joined"])
        await self.remember(run)
        self.assertEqual((await self.api())["currentCount"], 0)
        self.assertEqual((await self.post("desk", action="emergency")).status, 200)
        self.assertFalse(self.front.browsers.db.execute("SELECT 1 FROM learning").fetchone())
        await self.login()
        self.assertFalse((await self.api())["remembered"])

    async def test_rejoin_does_not_authorize_an_earlier_request(self):
        run = await self.remember()
        old = self.front.desk.dialog_learning.begin(self.sid)
        await self.api("disconnect", run=run)
        await self.remember(run)
        old.finish("failed")
        self.assertEqual((await self.api())["currentCount"], 0)
        await self.chat()
        self.assertEqual((await self.api())["currentCount"], 1)

    async def test_missing_cookie_never_rejoins(self):
        await self.remember()
        self.client.session.cookie_jar.clear(lambda c: c.key == browser_access.LEARNING_COOKIE)
        st = await self.api()
        self.assertFalse(st["voice"] or st["joined"])
        await self.login()
        self.assertFalse((await self.api())["remembered"])

    async def test_restore_needs_browser_grant_for_same_run(self):
        run = await self.remember()
        digest = self.front.sessions[self.sid]["learningBrowser"]
        await self.api("erase", run=run, code=self.code)
        self.assertFalse(self.front.browsers.remembers(digest, self.p, run))
        st = await self.api("start", run="", code=self.code, duration=0, autoText=True,
                            review=True, coaching=True, detail=True, shadow=True)
        self.assertNotEqual(st["run"], run)
        self.front.browsers.remember(digest, self.p, run)
        await self.login()
        self.assertFalse((await self.api())["joined"])

    async def test_trusted_login_still_requires_its_own_consent(self):
        label = (await (await self.post("browser", action="request")).json())["label"]
        self.front.browsers.approve(label)
        await self.post("browser", action="resume")
        self.assertFalse((await self.api())["remembered"])
        await self.remember()
        await self.post("browser", action="resume")
        self.assertTrue((await self.api())["remembered"])
        self.front.browsers.forget()
        self.assertEqual((await self.client.get("/api/status")).status, 401)
