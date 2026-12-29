"""Owner actions on synthetic goals and short-lived approvals."""

import unittest

import test_jarvis75 as base
from test_jarvis75 import FOLLOW, P, PLAN, PROFILE

from app.life import Life, daily, journal


class Goals(unittest.IsolatedAsyncioTestCase):
    setUp = base.Personal.setUp
    grant = base.Personal.grant
    document = base.Personal.document
    transport = base.Personal.transport
    pre = base.Personal.pre
    approve = base.Personal.approve
    confirm = base.Personal.confirm
    save = base.Personal.save
    req = base.Personal.req

    async def watch(self, title):
        ref = (await self.approve("goal", **dict(PLAN, title=title)))["ref"]
        await self.approve("watch", ref=ref, rev=1)
        return ref

    async def test_daily_preview_cancel_one_then_renew_profile(self):
        await self.approve("profile", **PROFILE)
        self.assertIn("die enden · 0", (await self.pre("profile", **PROFILE))["preview"])
        first = await self.watch("Rotor")
        second = await self.watch("Montierung")
        change = dict(kind="goal", ref=first, rev=1, weekly=60, days=8)
        pre = await self.pre("reschedule", **change)
        self.assertIn("die enden · 1", pre["preview"])
        self.assertIn("Rotor", pre["preview"])
        self.assertNotIn("Montierung", pre["preview"])
        await self.d.dispatch(P, self.s, dict(action="discard"))
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertEqual(set(daily.watches(Life(self.d), P)), {first, second})
        await self.approve("reschedule", **change)
        self.assertEqual(set(daily.watches(Life(self.d), P)), {second})
        await self.approve("watch", ref=first, rev=2)
        await self.approve("follow", **FOLLOW)
        pre = await self.pre("profile", **PROFILE)
        for text in ("unveränderten Einstellungen", "die enden · 2", "Rotor", "Montierung",
                     "Begleitung endet", "neu bestätigen"):
            self.assertIn(text, pre["preview"])
        await self.confirm(pre)
        self.assertFalse(self.l.follow)
        self.assertFalse(daily.watches(Life(self.d), P))
        self.assertEqual(len((await self.pre("view"))["goals"]), 2)
        await self.approve("watch", ref=second, rev=1)
        self.assertEqual(set(daily.watches(self.l, P)), {second})

    async def test_daily_preview_bound_to_watches_and_policy(self):
        await self.approve("profile", **PROFILE)
        ref = await self.watch("Rotor")
        pre = await self.pre("profile", **PROFILE)
        # Simulate a scheduler cancellation without a new desk revision.
        daily.cancel(self.db, P, ref)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.approve("watch", ref=ref, rev=1)
        pre = await self.pre("profile", **PROFILE)
        self.grant(3, plan=0)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertNotIn("Rotor", (await self.pre("profile", **PROFILE))["preview"])

    async def test_only_final_step_withdraws_watch(self):
        await self.approve("profile", **PROFILE)
        ref = await self.watch("Rotor")
        step = dict(kind="goal", ref=ref, detail="Prüfprotokoll")
        pre = await self.pre("progress", **step, rev=1)
        self.assertNotIn("die enden · 1", pre["preview"])
        await self.confirm(pre)
        self.assertIn(ref, daily.watches(self.l, P))
        pre = await self.pre("progress", **step, rev=2)
        self.assertIn("die enden · 1", pre["preview"])
        await self.confirm(pre)
        self.assertFalse(daily.watches(self.l, P))

    async def test_feedback_warns_before_revocation_and_never_extends_permissions(self):
        await self.approve("profile", **PROFILE)
        ref = await self.watch("Montierung")
        for index, vote in enumerate(("short", "long", "less", "more"), 1):
            await self.approve("follow", **FOLLOW)
            await self.save("session", **dict(base.GOAL, goal="Montierung"))
            pre = await self.pre("feedback", vote=vote)
            for text in ("Begleitung endet", "nicht mehr automatisch erfasst", "Wochenplanung endet",
                         "Tägliche Zielprüfungen bleiben", "Begleitung freigeben"):
                self.assertIn(text, pre["preview"])
            self.assertEqual(len((await self.pre("view"))["episodes"]), index)
            await self.confirm(pre)
            self.assertNotIn(P, self.l.follow)
            await self.save("session", **dict(base.GOAL, goal="Montierung"))
            state = await self.pre("view")
            self.assertEqual(len(state["episodes"]), index)
            self.assertEqual(set(state["watches"]), {ref})
            self.assertLessEqual(state["effective"]["rate"], PROFILE["rate"])

    async def test_expired_or_stopped_follow_invalidates_feedback_preview(self):
        await self.approve("profile", **PROFILE)
        for action in ("expire", "stop", "revoke"):
            await self.approve("follow", **FOLLOW)
            pre = await self.pre("feedback", vote="short")
            if action == "expire":
                self.l.follow[P]["end"] = 0
            elif action == "stop":
                self.l.halt(P)
            else:
                self.grant(1)
            with self.assertRaises(ValueError):
                await self.confirm(pre)
            self.l.tick()
            self.assertNotIn(P, self.l.follow)
            self.assertEqual((await self.pre("view"))["profile"]["brevity"], 0)

    async def test_realistic_budget_boundaries_and_new_plan_preview(self):
        ref = (await self.approve("goal", **dict(PLAN, weekly=90)))["ref"]
        goal = journal.get(self.db, P, "goal", ref)
        due = goal["body"]["due"]
        for minutes, required, available in (
            (10080, 90, 90), (1440, 630, 12), (378, 2400, 3), (377, None, 3),
            (60, None, 0), (1, None, 0), (0, None, 0), (-1440, None, 0),
        ):
            with self.subTest(minutes=minutes):
                now = due - minutes * 60
                result = journal.budget(goal["body"], now)
                self.assertEqual(result["overdue"], minutes <= 0)
                self.assertEqual(result["required"], required)
                self.assertEqual(result["available"], available)
                self.assertEqual(result["deficit"], 90 - available)
                self.assertEqual(result["earliest"], now + 378 * 60)
                self.assertEqual(result["finish"], now + 7 * journal.DAY)
        new = dict(kind="goal", ref=ref, rev=1, days=1, weekly=90)
        pre = await self.pre("reschedule", **new)
        self.assertIn("78 min fehlen", pre["preview"])
        self.assertEqual(journal.get(self.db, P, "goal", ref)["body"]["due"], due)
        await self.approve("reschedule", **dict(new, weekly=2400))
        for rev in (2, 3):
            await self.approve("progress", kind="goal", ref=ref, rev=rev, detail="Montiert")
        complete = (await self.pre("view"))["goals"][0]
        self.assertFalse(complete["next"])
        self.assertNotIn("required", complete)

    async def test_only_one_open_goal_links_without_rewriting_history(self):
        await self.approve("profile", **PROFILE)
        first = (await self.approve("goal", **dict(PLAN, steps=["Lager prüfen"])))["ref"]
        other = (await self.approve("goal", **dict(PLAN, steps=["Motor prüfen"])))["ref"]
        await self.approve("follow", **FOLLOW)

        async def begin():
            await self.save("session", **dict(base.GOAL, goal="MONTIERUNG"))
            return journal.records(self.db, P, "episode")[0]["body"]["goal"]

        self.assertEqual(await begin(), "")
        await self.approve("reschedule", kind="goal", ref=first, rev=1, weekly=180, days=8)
        self.assertEqual(await begin(), "")
        await self.approve("progress", kind="goal", ref=first, rev=2, detail="Vollständig")
        self.assertEqual(await begin(), other)
        await self.approve("forget", kind="goal", ref=other, rev=1)
        self.assertEqual(await begin(), "")
        history = [r["body"]["goal"] for r in journal.records(self.db, P, "episode")]
        self.assertEqual(history, ["", other, "", ""])

    async def test_capture_finish_never_inherits_a_replacement_goal(self):
        await self.approve("profile", **PROFILE)
        first = (await self.approve("goal", **PLAN))["ref"]
        record = journal.get(self.db, P, "goal", first)
        journal.put(self.db, "Anderes Projekt", "goal", record["body"], record["expires"])
        await self.approve("follow", **FOLLOW)
        await self.save("session", **dict(base.GOAL, goal=PLAN["title"]))
        await self.approve("forget", kind="goal", ref=first, rev=1)
        await self.approve("goal", **PLAN)
        await self.save("finish", kind="checkpoint", subject="Ring", value="Montage beendet")
        history = [r["body"]["goal"] for r in journal.records(self.db, P, "episode")]
        self.assertEqual(history, ["", first])

    async def test_manual_links_include_distinct_labels_for_identical_or_completed_goals(self):
        refs = [(await self.approve("goal", **PLAN))["ref"] for _ in range(2)]
        labels = {g["ref"]: g["label"] for g in (await self.pre("view"))["goals"]}
        self.assertEqual(len(set(labels.values())), 2)
        for ref in refs:
            pre = await self.pre("episode", **base.NOTE, goal=ref)
            self.assertIn(labels[ref], pre["preview"])
            self.assertIn(PLAN["steps"][0], labels[ref])
            self.assertIn("Projektweit", labels[ref])
        for rev in (1, 2):
            await self.approve("progress", kind="goal", ref=refs[0], rev=rev, detail="Geprüft")
        pre = await self.pre("episode", **base.NOTE, goal=refs[0])
        self.assertIn("abgeschlossen", pre["preview"])
        await self.confirm(pre)
        self.assertEqual(journal.records(self.db, P, "episode")[0]["body"]["goal"], refs[0])

    async def test_draft_scope_tracks_permission_and_stale_goal(self):
        ref = (await self.approve("goal", **PLAN))["ref"]
        before = await self.pre("view")
        self.assertTrue(before["planEdit"])
        await self.approve("reschedule", kind="goal", ref=ref, rev=1, weekly=180, days=8)
        with self.assertRaises(ValueError):
            await self.pre("progress", kind="goal", ref=ref, rev=1, detail="Alter Entwurf")
        self.grant(3, plan=1)
        after = await self.pre("view")
        self.assertNotEqual(before["policyEpoch"], after["policyEpoch"])
        self.assertFalse(after["planEdit"])
        self.assertEqual(after["goals"][0]["body"]["done"], [])
        self.grant(3, plan=0)
        self.assertFalse((await self.pre("view"))["goals"])
