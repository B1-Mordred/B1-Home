"""Code-confirmed preferences do not raise running tool limits."""
import unittest
from unittest.mock import patch

import test_jarvis3 as organizer
import test_speakers as speakers
from app import dayplan, personal
from app.initiative.settings import encode
from app.speakers.optimizer import Optimizer


class OwnerHours(unittest.IsolatedAsyncioTestCase):
    ask = organizer.Actions.ask
    confirm = organizer.Actions.confirm

    def setUp(self):
        organizer.Actions.setUp(self)
        self.s.update(private=False, busy=False)
        self.d.automation = True
        self.limits = dict(calendar=0, tasks=1, rules=0)
        self.d.set_policy(self.p, 4, self.limits)
        self.cfg = dict(dayplan.DEFAULT, start=9, stop=16, buffer=20, weekend=True)
        self.rev = self.d.ops.companion.state(self.p)["hoursRev"]

    async def preview(self, **changes):
        return await self.ask("workHours", settings=dict(self.cfg, **changes), hoursRev=self.rev)

    async def test_store_hours_only_with_confirmation_and_no_tool_grant(self):
        policy = self.d.policy.view(self.p)
        first = await self.preview()
        self.assertTrue(first["sensitive"])
        with self.assertRaises(ValueError):
            await self.confirm(first, "invalid")
        self.assertEqual(dayplan.settings(self.db, self.p), dayplan.DEFAULT)
        await self.confirm(await self.preview(), "owner")
        self.assertEqual(dayplan.settings(self.db, self.p), self.cfg)
        self.assertEqual(dayplan.settings(self.db, "Beta"), dayplan.DEFAULT)
        self.assertEqual(self.d.policy.view(self.p), policy)
        with self.assertRaises(personal.CardChanged):
            await self.preview()
        with self.assertRaises(ValueError):
            await self.ask("card", item=dict(kind="task", title="Probe"))
        self.d.set_policy(self.p, 4, dict(self.limits, office=3))
        self.assertEqual(dayplan.settings(self.db, self.p), self.cfg)

    async def test_automation_lower_project_stale_and_private_sessions_stay_blocked(self):
        for extra in (dict(warn=True), dict(refresh=True)):
            with self.assertRaises(ValueError):
                await self.ask("workHours", settings=dict(self.cfg, **extra), cap=4, hoursRev=self.rev)
        with self.assertRaises(ValueError):
            await self.ask("workHours", settings=self.cfg)
        with self.assertRaises(ValueError):
            await self.ask("workHours", settings=self.cfg, cap=1, hoursRev=self.rev)
        for change in (dict(private=True), dict(project="Beta")):
            proposal = await self.preview()
            self.s.update(change)
            with self.assertRaises(ValueError):
                await self.confirm(proposal, "owner")
            self.s.update(private=False, project=self.p)
        proposal = await self.preview()
        self.d.policy.stopped = True
        with self.assertRaises(ValueError):
            await self.confirm(proposal, "owner")
        self.d.policy.stopped = False
        proposal = await self.preview()
        self.d.policy.change(self.p, 4, self.limits)
        with self.assertRaises(ValueError):
            await self.confirm(proposal, "owner")
        self.d.policy.change(self.p, 3, self.limits)
        with self.assertRaises(ValueError):
            await self.preview()
        self.assertEqual(dayplan.settings(self.db, self.p), dayplan.DEFAULT)


class OwnerSpeech(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.d.set_policy(self.p, 4, dict(speakers=2, memory=2))
        self.ident = self.register(rights=["context", "preferences"])
        self.person = next(self.h.vault.profiles(self.p))

    async def tuning(self):
        response = await self.control("list")
        self.assertEqual(response.status, 200)
        return (await response.json())["profiles"][0]["tuning"]

    async def save(self, level, **change):
        data = dict(id=self.ident, consent=True, level=level)
        return (await self.control("speechLevel", **dict(data, **change))).status

    async def test_store_higher_ceiling_only_and_reject_stale_form(self):
        policy = self.d.policy.view(self.p)
        rev = (await self.tuning())["revision"]
        self.assertTrue(rev)
        self.assertEqual(await self.save(4), 403)
        self.assertEqual(await self.save(4, revision=rev, code=""), 403)
        self.assertEqual(await self.save(4, revision=rev, consent=False), 403)
        self.assertEqual(await self.save(4, revision=rev), 200)
        self.assertEqual(await self.save(3, revision=rev), 403)
        self.assertEqual(Optimizer(self.h).levels(self.p, self.person), (4, 2))
        self.assertEqual(self.d.policy.view(self.p), policy)
        self.assertFalse(self.started)
        rev = (await self.tuning())["revision"]
        self.d.policy.stopped = True
        self.assertEqual(await self.save(3, revision=rev), 403)
        self.assertEqual(await self.save(0), 200)
        self.assertEqual(self.h.optimizer.levels(self.p, self.person), (0, 0))

    async def test_no_measurements_below_minimum_or_save_after_revocation(self):
        for limits in (dict(speakers=1, memory=4), dict(speakers=4, memory=0)):
            self.d.set_policy(self.p, 4, limits)
            rev = (await self.tuning())["revision"]
            self.assertEqual(await self.save(3, revision=rev), 200)
            view = await self.tuning()
            self.assertEqual((view["level"], view["effective"]), (3, 0))
            self.assertFalse(view["collecting"] or view["automatic"] or view["series"])
            self.assertEqual((await self.control("speechCompare", id=self.ident, consent=True)).status, 403)
            self.d.set_policy(self.p, 3, limits)
            self.assertEqual(await self.save(4, revision=view["revision"]), 403)
        self.assertFalse(self.started)


class OwnerVoiceStyle(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.s = self.front.sessions[self.sid]
        self.engine = self.d.initiative
        self.d.set_policy(self.p, 4, dict(initiative=0, rules=0, speakers=1))
        self.ident = self.register(rights=["initiative"])
        self.style = dict(tone="formal", detail="short", humor=True, cap=0, hints=False)

    async def preview(self, **changes):
        value = dict(person=self.ident, style=dict(self.style, **changes))
        return await self.d.dispatch(self.p, self.s, dict(action="initiative", verb="voiceStyle", value=value))

    async def confirm(self, proposal, code):
        return await self.d.dispatch(self.p, self.s, dict(action="confirm", token=proposal["token"], code=code))

    async def test_store_dormant_style_without_activating_initiative(self):
        policy = self.d.policy.view(self.p)
        config = self.engine.config(self.p)
        with patch.object(self.engine, "rules", side_effect=AssertionError), \
                patch.object(self.engine, "event", side_effect=AssertionError):
            proposal = await self.preview()
            self.assertTrue(proposal["sensitive"])
            with self.assertRaises(ValueError):
                await self.confirm(proposal, "invalid")
            self.assertIsNone(self.engine.personality(self.p, self.ident))
            await self.confirm(await self.preview(), self.code)
        self.assertEqual(self.engine.personality(self.p, self.ident), self.style)
        self.assertIsNone(self.engine.personality("Beta", self.ident))
        self.assertEqual(self.d.policy.view(self.p), policy)
        self.assertEqual(self.engine.config(self.p), config)
        self.assertFalse(self.engine.style(self.p))
        self.assertFalse(self.started)

    async def test_no_hint_cap_grant_replacement_or_commit_after_revocation(self):
        for extra in (dict(cap=3), dict(hints=True), dict(learn=True)):
            with self.assertRaises(ValueError):
                await self.preview(**extra)
        proposal = await self.preview()
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.confirm(proposal, self.code)
        self.s["private"] = False
        proposal = await self.preview()
        existing = dict(self.style, cap=3, hints=True)
        self.d.db.execute("INSERT INTO initiative_voice VALUES(?,?,?)", (self.p, self.ident, encode(existing)))
        with self.assertRaises(ValueError):
            await self.confirm(proposal, self.code)
        with self.assertRaises(ValueError):
            await self.preview()
        self.assertEqual(self.engine.personality(self.p, self.ident), existing)
