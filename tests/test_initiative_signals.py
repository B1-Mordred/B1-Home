"""Calendar boundaries and fresh proposals under the existing project limits."""
from datetime import datetime
import unittest

import test_jarvis50 as base
from app import personal as pe
from app.initiative import Initiative, signals

P = base.P


class CalendarSignals(unittest.IsolatedAsyncioTestCase):
    setUp = base.Assist.setUp
    grant = base.Assist.grant
    request = base.Assist.request
    confirm = base.Assist.confirm
    save = base.Assist.save
    start = base.Assist.start
    history = base.Assist.history
    add = base.Assist.add

    async def test_connected_meetings_prepared_before_first_without_interrupting(self):
        first = self.add(kind="event", title="Termin A", due=self.now + 3600, end=self.now + 7200)
        second = self.add(kind="event", title="Termin B", due=self.now + 7200, end=self.now + 10800)
        self.add(kind="task", title="Vertraulicher Punkt", parent=second["id"])
        await self.start(agenda=True, simulate=False, limit=12)
        for minute in (0, 5, 59, 60, 90, 119, 120, 179, 180, 181):
            await self.e.evaluate(P, self.now + minute * 60)
            if 60 <= minute < 180:
                self.assertEqual(self.e.status[P], "Laufender Termin")
        entry, = self.history()
        data = entry["data"]
        self.assertEqual(data["meeting"], second["id"])
        self.assertEqual(data["due"], self.now + 7200)
        self.assertIn(f"Termin #{first['id']}", data["reason"])
        self.assertIn(f"Termin #{second['id']}", data["reason"])
        self.assertIn("Punkte · 1", data["reason"])
        self.assertNotIn("Vertraulicher Punkt", str(data))
        self.assertNotIn("Termin B", str(data))

    async def test_overlap_and_gaps_leave_later_meetings_eligible(self):
        for start, end in ((60, 120), (90, 150), (155, 175), (195, 220)):
            self.add(kind="event", title="Termin", due=self.now + start * 60, end=self.now + end * 60)
        await self.start(agenda=True, simulate=False)
        for minute in (0, 5, 10, 15):
            await self.e.evaluate(P, self.now + minute * 60)
        self.assertEqual([r["data"]["title"] for r in reversed(self.history())],
                         ["Terminfolge vorbereiten", "Termin vorbereiten", "Termin vorbereiten"])
        self.grant(4, calendar=0)
        await self.e.evaluate(P, self.now + 1200)
        self.assertEqual(len(self.history()), 3)

    async def test_digest_identifies_local_day_without_titles(self):
        tomorrow = self.now + 23 * 3600
        self.add(kind="event", title="Beispieltitel", due=tomorrow, end=tomorrow + 1800)
        await self.start(simulate=False)
        await self.save("routine", base.routine())
        await self.e.evaluate(P, self.now)
        reason = self.history()[0]["data"]["reason"]
        self.assertIn("morgen um 08:00 Uhr", reason)
        self.assertNotIn("Beispieltitel", reason)
        now = pe.wall(datetime(2026, 3, 29, 0, 15))
        context = signals.Context(self.e, P, self.e.config(P)[0], now)
        for date, all_day, expected in (
            (datetime(2026, 3, 29, 14), False, "heute um 14:00 Uhr"),
            (datetime(2026, 3, 30), False, "morgen um 00:00 Uhr"),
            (datetime(2026, 3, 30), True, "morgen ganztägig"),
        ):
            context.events = [dict(id=1, due=pe.wall(date), allDay=all_day)]
            for template in ("morning", "meeting"):
                self.assertIn(expected, context.digest(template))

    async def test_all_deadline_risks_reach_selection_within_budget(self):
        tasks = [self.add(kind="task", title=f"Punkt {n}", minutes=30, due=self.now - n * 300)
                 for n in range(1, 7)]
        await self.start(agenda=True, simulate=False, limit=3)
        for n in range(5):
            await self.e.evaluate(P, self.now + n * 360)
        self.assertEqual(len(self.history()), 3)
        self.assertEqual(self.e.status[P], "Tagesgrenze erreicht")
        self.assertEqual(self.history()[-1]["data"]["title"], "Punkt 6")
        await self.start(agenda=True, simulate=False, limit=12)
        self.e = Initiative(self.d)
        for n in range(5, 10):
            await self.e.evaluate(P, self.now + n * 360)
        history = self.history()
        self.assertEqual(len(history), len(tasks))
        self.assertEqual({row["data"]["title"] for row in history}, {f"Punkt {n}" for n in range(1, 7)})
        self.assertEqual(self.e.status[P], "Keine neue Entscheidung")
        self.grant(4, tasks=0)
        await self.e.evaluate(P, self.now + 86400)
        self.assertEqual(len(self.history()), 6)

    async def test_friday_catch_up_after_midnight_runs_once(self):
        start = pe.wall(datetime(2026, 3, 27, 23, 45))
        spec = base.routine("task", 3, clock="23:45", days="workdays")
        await self.start(cap=3, simulate=False)
        await self.save("routine", spec)
        for minute in (0, 14, 15, 20, 45, 59):
            self.assertEqual(signals.routine_time(spec, start + minute * 60), start)
        self.assertFalse(signals.routine_time(spec, start + 3600))
        self.assertFalse(signals.routine_time(dict(spec, days="weekend"), start + 1200))
        await self.e.evaluate(P, start + 1200)
        await Initiative(self.d).evaluate(P, start + 3000)
        self.assertEqual(len(pe.items(self.db, P)), 1)
        self.assertEqual(len(self.history()), 1)
        self.assertTrue(self.db.execute("SELECT token FROM initiative_log").fetchone()[0].endswith("/2026-03-27"))

    async def test_new_year_catch_up_obeys_quiet_time_and_revocation(self):
        start = pe.wall(datetime(2026, 12, 31, 23, 45))
        await self.start(cap=3, quietFrom=0, quietTo=1, simulate=False)
        await self.save("routine", base.routine("task", 3, clock="23:45"))
        await self.e.evaluate(P, start + 1200)
        self.assertEqual(self.e.status[P], "Ruhezeit")
        await self.start(cap=3, simulate=True)
        await self.e.evaluate(P, start + 1500)
        self.assertTrue(self.history()[0]["simulation"])
        self.assertFalse(pe.items(self.db, P))
        await self.start(cap=3, simulate=False)
        self.grant(3, calendar=0)
        await self.e.evaluate(P, start + 2400)
        self.assertFalse(pe.items(self.db, P))
