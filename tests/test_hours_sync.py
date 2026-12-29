"""Work-hour revisions belong to one project and one policy epoch."""
import unittest

import test_jarvis3 as base
from app import dayplan, personal as pe


class Hours(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm

    async def test_stale_hours_never_replace_a_newer_schedule(self):
        def read(p):
            return self.d.ops.companion.state(p)["hoursRev"]
        first=dict(dayplan.DEFAULT,start=11,stop=19,weekend=True,buffer=23)
        await self.act("workHours",settings=first,hoursRev=read(self.p))
        old=read(self.p)
        new=dict(first,start=9,stop=15)
        await self.act("workHours",settings=new,hoursRev=old)
        with self.assertRaises(pe.CardChanged):
            await self.ask("workHours",settings=dict(first,buffer=30),hoursRev=old)
        self.assertEqual(dayplan.settings(self.db,self.p),new)
        preview=await self.ask("workHours",settings=dict(new,buffer=30),hoursRev=read(self.p))
        self.assertIn("Puffer · 23 → 30",preview["preview"])
        self.assertNotIn("Beginn ·",preview["preview"])
        await self.confirm(preview)
        self.assertEqual(dayplan.settings(self.db,self.p),dict(new,buffer=30))
        self.assertNotEqual(read(self.p),read("Beta"))

    async def test_change_during_preview_invalidates_confirmation(self):
        old=dayplan.settings(self.db,self.p)
        pending=await self.ask("workHours",settings=dict(old,start=12))
        other={"project":self.p}
        preview=await self.d.dispatch(self.p,other,dict(action="operate",kind="workHours",settings=dict(old,start=10)))
        await self.d.dispatch(self.p,other,dict(action="confirm",token=preview["token"]))
        with self.assertRaises(ValueError):
            await self.confirm(pending)
        self.assertEqual(dayplan.settings(self.db,self.p),dict(old,start=10))
