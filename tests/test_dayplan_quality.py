"""Syntactically valid model order must still pass the local calendar check."""
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import appointment, t
from app import personal as pe


class PlanQuality(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def test_unnecessary_delay_and_unavoidable_conflict(self):
        self.grant(4)
        for name,minutes,hour in (("Kurz",30,10),("Lang",180,17)):
            await self.act("card",item=dict(kind="task",title=name,minutes=minutes,due=t(23,hour)))
        late,early=[r["id"] for r in pe.items(self.db,self.p)]
        with patch("time.time",return_value=t(23,7,30)),patch.object(self.d.plan,"model") as model:
            for order in ([late,early],[early,late]):
                model.return_value=dict(order=order)
                plan=await self.ask("dayPlan",ai=True)
                self.assertEqual([b["id"] for b in plan["blocks"]],[early,late])
                self.assertFalse(plan["risks"])
                self.assertIn("100" if order[0]==late else "Lokale KI",plan["text"])
            await self.ask("reserve",indices=[0],snapshot=plan["snapshot"],cap=3,auto=True)
            await self.act("revert",id=self.undo_id("reserve"))
            self.assertEqual(len(pe.items(self.db,self.p)),2)
            await self.act("card",item=appointment(due=t(23,8),end=t(23,10)))
            with self.assertRaises(ValueError):
                await self.ask("reserve",indices=[0],snapshot=plan["snapshot"])
            blocked=await self.ask("dayPlan",ai=True)
            self.assertEqual(blocked["blocks"][0]["late"],40)
            self.assertIn("40 Min. nach Frist",blocked["text"])
            with self.assertRaises(ValueError):
                await self.ask("reserve",indices=[0],snapshot=blocked["snapshot"],cap=3,auto=True)
            preview=await self.ask("reserve",indices=[0],snapshot=blocked["snapshot"])
            self.assertIn("40 Min. nach Frist",preview["preview"])
            self.grant(0)
            with self.assertRaises(ValueError):
                await self.confirm(preview)
            self.assertEqual(len(pe.items(self.db,self.p)),3)
