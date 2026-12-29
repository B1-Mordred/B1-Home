"""A local occurrence status never becomes an iCalendar exception."""
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import appointment, t
from app import caldav, personal as pe


class SeriesCompletion(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def create(self):
        item=appointment(repeat="FREQ=DAILY;COUNT=4",exclude=[t(24)])
        await self.act("card",item=item)
        return pe.items(self.db,self.p)[0]

    async def starts(self):
        result=await self.ask("events",start="2026-03-23",days=5)
        return [r["due"] for r in result["events"]]

    async def change(self,row,due,done=True):
        return await self.ask("card",id=row["id"],rev=row["rev"],item=row,occurrence=dict(due=due,done=done))

    async def test_first_notice_on_reopening_before_a_later_notified_occurrence(self):
        await self.act("card",item=appointment(repeat="FREQ=DAILY;COUNT=4",lead=2880))
        row=pe.items(self.db,self.p)[0]
        await self.confirm(await self.change(row,t(23)))
        self.d.ops.tick(t(22))
        self.assertEqual(self.d.count(self.p),1)
        await self.confirm(await self.change(pe.get(self.db,self.p,row["id"]),t(23),False))
        self.d.ops.tick(t(22,9,1))
        self.assertEqual(self.d.count(self.p),2)
        self.d.ops.tick(t(22,9,2))
        self.assertEqual(self.d.count(self.p),2)
        await self.confirm(await self.change(pe.get(self.db,self.p,row["id"]),t(23)))
        await self.confirm(await self.change(pe.get(self.db,self.p,row["id"]),t(23),False))
        self.d.ops.tick(t(22,9,3))
        self.assertEqual(self.d.count(self.p),2)

    async def test_cancel_complete_series_close_and_reopen(self):
        row=await self.create()
        preview=await self.change(row,t(26))
        self.assertIn("Nur diesen Termin erledigen · 26.03.2026 09:00",preview["preview"])
        await self.d.dispatch(self.p,self.s,dict(action="discard"))
        self.assertEqual(await self.starts(),[t(23),t(25),t(26)])
        await self.confirm(await self.change(row,t(26)))
        changed=pe.get(self.db,self.p,row["id"])
        self.assertEqual(changed["completed"],[t(26)])
        self.assertEqual(changed["exclude"],[t(24)])
        self.assertEqual(await self.starts(),[t(23),t(25)])
        self.assertEqual(caldav.digest(changed),caldav.digest(row))
        self.assertEqual(pe.calendar(pe.ics(changed))[0],pe.card(row))
        with patch("time.time",return_value=t(23,8)):
            close=await self.ask("card",id=row["id"],rev=changed["rev"],item=dict(changed,done=True))
            self.assertIn("Dies beendet die gesamte Serie.",close["preview"])
            self.assertIn("366 Tagen · 2",close["preview"])
            await self.confirm(close)
            self.assertEqual(await self.starts(),[])
            await self.act("revert",id=self.undo_id("card"))
        self.assertEqual(await self.starts(),[t(23),t(25)])
        await self.confirm(await self.change(pe.get(self.db,self.p,row["id"]),t(26),False))
        self.assertEqual(await self.starts(),[t(23),t(25),t(26)])

    async def test_invalid_skipped_stale_and_revoked_occurrences(self):
        row=await self.create()
        for due in (t(24),t(27),t(23,9,1)):
            with self.assertRaises(ValueError):
                await self.change(row,due)
        await self.confirm(await self.change(row,t(23)))
        self.d.ops.tick(t(23,8,50))
        self.assertEqual(self.d.count(self.p),0)
        with self.assertRaises(pe.CardChanged):
            await self.change(row,t(25))
        current=pe.get(self.db,self.p,row["id"])
        with self.assertRaises(ValueError):
            await self.ask("card",id=row["id"],rev=current["rev"],item=dict(current,due=t(25),end=t(25,10)))
        preview=await self.change(current,t(25))
        self.grant(0)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertEqual(await self.starts(),[t(25),t(26)])
