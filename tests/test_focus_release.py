"""Only untouched, future planner reservations are eligible for release."""
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import t
from app import dayplan, personal as pe


class FocusRelease(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def reserve(self):
        plan=await self.ask("dayPlan")
        await self.ask("reserve",indices=[0],snapshot=plan["snapshot"],cap=3,auto=True)
        return pe.items(self.db,self.p)[0]

    async def preview(self,task,*release):
        return await self.ask("card",id=task["id"],rev=task["rev"],item=dict(task,done=True),
                              releaseFocus=[dict(id=r["id"],rev=r["rev"]) for r in release])

    async def test_preserve_default_explicit_release_and_atomic_undo(self):
        self.grant(4)
        with patch("time.time",return_value=t(23,7,30)):
            await self.act("card",item=dict(kind="task",title="Prototyp",minutes=60))
            task=pe.items(self.db,self.p)[0]
            block=await self.reserve()
            self.assertIn("Behalten · Fokus",(await self.preview(task))["preview"])
            preview=await self.preview(task,block)
            self.assertIn("Freigeben und abschließen",preview["preview"])
            self.assertIn("60 Min.",preview["preview"])
            await self.confirm(preview)
            self.assertTrue(all(c["done"] for c in pe.items(self.db,self.p)))
            self.assertEqual((await self.ask("slots",minutes=60))["slots"][0]["due"],t(23,8))
            self.d.ops.tick(t(23,7,55))
            self.assertEqual(self.d.count(self.p),0)
            await self.act("revert",id=self.undo_id("card"))
            self.assertFalse(any(c["done"] for c in pe.items(self.db,self.p)))
            self.assertIn(task["id"],dayplan.future_focus(self.db,self.p,t(23,7,30)))

    async def test_manual_edited_started_and_unauthorized_blocks_are_protected(self):
        self.grant(4)
        with patch("time.time",return_value=t(23,7,30)) as now:
            await self.act("card",item=dict(kind="task",title="Probe",minutes=60))
            task=pe.items(self.db,self.p)[0]
            first=await self.reserve()
            await self.act("card",id=task["id"],rev=task["rev"],item=dict(task,minutes=120))
            task=pe.get(self.db,self.p,task["id"])
            second=await self.reserve()
            both=await self.preview(task,first)
            self.assertIn("Behalten · Fokus",both["preview"])
            await self.act("card",id=second["id"],rev=second["rev"],item=dict(second,body="Geändert"))
            await self.act("card",item=dict(kind="event",title="Fokus · Probe",parent=task["id"],due=t(23,14),end=t(23,15)))
            for row in (pe.items(self.db,self.p)[0],pe.get(self.db,self.p,second["id"])):
                with self.assertRaises(ValueError):
                    await self.preview(task,row)
            pending=await self.preview(task,first)
            now.return_value=t(23,8)
            with self.assertRaises(ValueError):
                await self.confirm(pending)
            self.assertFalse(any(c["done"] for c in pe.items(self.db,self.p)))
            now.return_value=t(23,7,30)
            self.d.set_policy(self.p,2,{"calendar":1})
            with self.assertRaises(ValueError):
                await self.preview(task,first)
            await self.confirm(await self.preview(task))
            self.assertTrue(pe.get(self.db,self.p,task["id"])["done"])
            self.assertFalse(pe.get(self.db,self.p,first["id"])["done"])
