"""Goal capacity, task ordering and evidence with a synthetic local clock."""
import unittest
from unittest.mock import patch

import test_jarvis50 as base
from app import dayplan, personal as pe
from app.initiative import Initiative

P = base.P


class Goals(unittest.IsolatedAsyncioTestCase):
    grant = base.Assist.grant
    request = base.Assist.request
    confirm = base.Assist.confirm
    save = base.Assist.save
    start = base.Assist.start
    history = base.Assist.history
    add = base.Assist.add

    def setUp(self):
        base.Assist.setUp(self)
        self.enterContext(patch("time.time", return_value=self.now))

    def candidates(self, offset):
        return self.e.candidates(P, self.e.config(P)[0], self.now + offset)[1]

    def change(self, ident, **fields):
        card = pe.get(self.db, P, ident)
        with self.db:
            pe.save(self.db, P, dict(card, **fields), ident, card["rev"])

    async def test_pending_focus_matches_day_plan_until_progress_confirmed(self):
        from app.initiative.signals import Context
        task = self.add(kind="task", title="Eilig", due=self.now + 18000, minutes=30)
        event = self.add(kind="event", title="Fokus · Eilig", due=self.now - 3600,
                         end=self.now - 1800, parent=task["id"])
        with self.db:
            self.db.execute("INSERT INTO focus_blocks VALUES(?,?,?)", (P, event["id"], event["rev"]))
        await self.start(cap=4, simulate=False, agenda=True)
        for pending in (True, False):
            context = Context(self.e, P, self.e.config(P)[0], self.now)
            context.prepare([])
            expected = dayplan.risks(self.db, P, self.now)
            self.assertEqual(bool(expected), pending)
            self.assertEqual(context.risks, expected)
            self.assertTrue(all("body" not in row for row in context.rows))
            if pending:
                self.change(task["id"], progress=dict(state="missed", until=self.now - 1800))

    async def test_focus_preserves_earlier_task_deadline_and_buffer(self):
        task = self.add(kind="task", title="Eilig", due=self.now + 7200, minutes=30, priority=3)
        await self.start(cap=4, simulate=False, agenda=True)
        await self.save("goal", base.goal("focus", 4, minutes=100, steps=["Später"],
                                          due=self.now + 3 * base.DAY))
        await self.e.evaluate(P, self.now)
        focus, = [c for c in pe.items(self.db, P) if c["kind"] == "event"]
        self.assertEqual(focus["due"], self.now + 55 * 60)
        self.assertEqual(focus["end"], self.now + 155 * 60)
        plan, risks, _ = dayplan.workload(pe.items(self.db, P), self.now + 300,
                                           dayplan.settings(self.db, P), 8)
        self.assertFalse(risks)
        self.assertEqual(next(b["end"] for b in plan if b["id"] == task["id"]), self.now + 45 * 60)

    async def test_short_reserve_and_no_safe_slot_require_a_decision(self):
        self.add(kind="task", title="Eilig", due=self.now + 3600, minutes=30, priority=3)
        await self.start(cap=4, simulate=False)
        await self.save("goal", base.goal("focus", 4, minutes=40, steps=["Prüfung"],
                                          due=self.now + 80 * 60))
        await self.e.evaluate(P, self.now)
        self.assertIn("Aufgabenfrist", self.history()[0]["data"]["reason"])
        self.assertEqual(len(pe.items(self.db, P)), 1)
        self.grant(4, tasks=0)
        await self.e.evaluate(P, self.now + 360)
        self.assertEqual(len(pe.items(self.db, P)), 1)

    async def test_earlier_focus_goal_goes_first_and_keeps_fixed_meeting(self):
        self.add(kind="event", title="Termin", due=self.now + 1800, end=self.now + 3600)
        await self.start(cap=4, simulate=False)
        for step, days in (("Später", 3), ("Früher", 1)):
            await self.save("goal", base.goal("focus", 4, steps=[step], due=self.now + days * base.DAY))
        await self.e.evaluate(P, self.now)
        focus, = [c for c in pe.items(self.db, P) if c["title"].startswith("Fokus")]
        self.assertEqual(focus["title"], "Fokus · Früher")
        self.assertEqual(focus["due"], self.now + 4200)

    async def test_reopened_prerequisite_blocks_followup_and_final_success(self):
        await self.start(cap=4, simulate=False, limit=12)
        await self.save("goal", base.goal("sequence", 4, due=self.now + 130 * 60))
        await self.e.evaluate(P, self.now)
        first, = pe.items(self.db, P)
        self.change(first["id"], done=True)
        self.change(first["id"], done=False)
        await self.e.evaluate(P, self.now + 310)
        self.assertEqual(self.e.rules(P)[0][3], 0)
        self.change(first["id"], done=True)
        await self.e.evaluate(P, self.now + 330)
        self.assertEqual(self.e.rules(P)[0][3], 1)
        stale, = self.candidates(700)
        self.change(first["id"], done=False)
        self.e = Initiative(self.d)
        with self.assertRaises(ValueError):
            self.e.review(P, self.now + 700, stale, self.e.config(P)[0])
        await self.e.evaluate(P, self.now + 700)
        self.assertIn("wieder offen", self.history()[0]["data"]["reason"])
        self.assertEqual(len(pe.items(self.db, P)), 1)
        self.change(first["id"], done=True)
        await self.e.evaluate(P, self.now + 1100)
        second = next(c for c in pe.items(self.db, P) if c["id"] != first["id"])
        self.change(second["id"], done=True)
        self.change(first["id"], done=False)
        await self.e.evaluate(P, self.now + 1450)
        self.assertEqual(self.e.rules(P)[0][3], 1)
        self.assertNotIn("Ziel erreicht", str(self.history()))
        self.change(first["id"], done=True)
        await self.e.evaluate(P, self.now + 1800)
        self.assertEqual(self.e.rules(P)[0][3], 2)
        self.assertIn("Ziel erreicht", self.history()[0]["data"]["reason"])
        # A closed goal is absent from the next configuration approval.
        self.change(first["id"], done=False)
        self.assertFalse(self.candidates(2200))

    async def test_deleted_automatic_task_is_not_recreated_after_log_expiry(self):
        await self.start(cap=4, simulate=False)
        await self.save("goal", base.goal("sequence", 4, due=self.now + 60 * base.DAY))
        await self.e.evaluate(P, self.now)
        first, = pe.items(self.db, P)
        self.change(first["id"], done=True)
        await self.e.evaluate(P, self.now + 310)
        current = pe.get(self.db, P, first["id"])
        with self.db:
            pe.remove(self.db, P, current["id"], current["rev"])
        await Initiative(self.d).tick(self.now + 32 * base.DAY)
        self.assertFalse(pe.items(self.db, P))
        self.assertIn("nicht mehr vorhanden", self.history()[0]["data"]["reason"])

    async def test_manually_completed_step_without_automatic_task_is_respected(self):
        await self.start(cap=4, simulate=False)
        await self.save("goal", base.goal("sequence", 4))
        await self.save("next", dict(id=self.e.rules(P)[0][0]))
        await self.e.evaluate(P, self.now)
        entry, = pe.items(self.db, P)
        self.assertEqual(entry["title"], "Test vorbereiten")

    async def test_focus_capacity_follows_only_this_booking_before_deadline(self):
        await self.start(cap=4, simulate=False)
        await self.save("goal", base.goal("focus", 4, steps=["Prüfung"], due=self.now + 3600))
        await self.e.evaluate(P, self.now)
        entry, = pe.items(self.db, P)
        self.assertEqual((entry["due"], entry["end"]), (self.now + 900, self.now + 2700))
        await self.e.evaluate(P, self.now + 300)
        self.assertEqual(len(self.history()), 1)
        self.assertFalse(self.candidates(300))
        self.assertEqual(self.e.rules(P)[0][3], 0)
        self.change(entry["id"], due=self.now + 1500, end=self.now + 2100)
        proposal, = self.candidates(300)
        self.assertIn("10 Minuten für diesen Schritt reserviert", proposal.reason)
        self.change(entry["id"], due=self.now + 3600, end=self.now + 5400)
        proposal, = self.candidates(1800)
        self.assertIn("0 Minuten für diesen Schritt reserviert", proposal.reason)
        current = pe.get(self.db, P, entry["id"])
        with self.db:
            pe.remove(self.db, P, current["id"], current["rev"])
        self.add(kind="event", title=entry["title"], due=entry["due"], end=entry["end"])
        proposal, = self.candidates(300)
        self.assertIn("0 Minuten für diesen Schritt reserviert", proposal.reason)
        self.assertIsNone(proposal.card)
        self.assertIn("überschritten", self.candidates(3600)[0].reason)

    async def test_missing_file_holds_task_without_masking_deadline(self):
        self.d.shelf.enable(P)
        await self.start(cap=3, simulate=False)
        await self.save("goal", base.goal("task", 3, file="Test.pdf", due=self.now + 300))
        await self.e.evaluate(P, self.now)
        self.assertIn("Frist gefährdet", self.history()[0]["data"]["reason"])
        self.assertIn("fehlt", self.history()[0]["data"]["reason"])
        with self.db:
            self.db.execute("INSERT INTO docs(project,name,stamp,state) VALUES(?,?,?,?)",
                            (P, "Test.pdf", "abc", "in Arbeit"))
        await self.e.evaluate(P, self.now + 900)
        await self.e.evaluate(P, self.now + 1300)
        self.assertEqual(len(self.history()), 2)
        self.assertIn("Zieldatum überschritten", self.history()[0]["data"]["reason"])
        self.assertIn("nicht bereit", self.history()[0]["data"]["reason"])
        with self.db:
            self.db.execute("UPDATE docs SET state='bereit' WHERE project=?", (P,))
        self.assertIn("Zieldatum überschritten", self.candidates(1500)[0].reason)
        self.assertFalse(pe.items(self.db, P))
        self.d.shelf.drop(P)
        self.assertFalse(self.candidates(1600))
