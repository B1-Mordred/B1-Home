"""Persistent delivery markers refer to times rather than editor revisions."""
import unittest

import test_jarvis3 as base
from test_phase12 import appointment, t
from app import personal as pe


class Reminders(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    undo_id = base.Actions.undo_id

    async def update(self, row, **fields):
        await self.act("card",id=row["id"],rev=row["rev"],item=dict(row,**fields))

    async def test_edit_once_and_series_reminders_survive_reopen_and_undo(self):
        for item in (dict(kind="task",title="Probe",due=t(23)),appointment(),appointment(repeat="FREQ=WEEKLY;COUNT=3")):
            await self.act("card",item=item)
        self.d.ops.tick(t(23,8,45))
        self.assertEqual(self.d.count(self.p),3)
        for row in pe.items(self.db,self.p):
            await self.update(row,title="Skizze",body="Notiz",priority=3)
        self.d.ops.last=0
        self.d.ops.tick(t(23,8,47))
        self.assertEqual(self.d.count(self.p),3)
        row=pe.items(self.db,self.p)[0]
        await self.update(row,done=True)
        await self.act("revert",id=self.undo_id("card"))
        self.d.ops.tick(t(23,8,49))
        self.assertEqual(self.d.count(self.p),3)
        for row in pe.items(self.db,self.p):
            await self.update(row,due=t(23,11),end=t(23,12) if row["kind"]=="event" else 0)
        self.d.ops.tick(t(23,10,44))
        self.assertEqual(self.d.count(self.p),3)
        self.d.ops.tick(t(23,10,45))
        self.assertEqual(self.d.count(self.p),6)

    async def test_lead_change_while_automation_disabled(self):
        await self.act("card",item=appointment())
        self.d.ops.tick(t(23,8,45))
        await self.update(pe.items(self.db,self.p)[0],lead=5)
        self.d.automation=False
        self.d.ops.tick(t(23,8,55))
        self.assertEqual(self.d.count(self.p),1)
        self.d.automation=True
        self.d.ops.tick(t(23,8,56))
        self.d.ops.tick(t(23,8,57))
        self.assertEqual(self.d.count(self.p),2)
