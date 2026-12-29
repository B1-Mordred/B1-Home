"""A reservation alone cannot confirm progress or create extra work."""
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import t
from app import operations, personal as pe


class Progress(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def start(self):
        self.grant(4)
        await self.act("card",item=dict(kind="task",title="Probe",minutes=60))
        plan=await self.ask("dayPlan")
        await self.ask("reserve",indices=[0],snapshot=plan["snapshot"],cap=3,auto=True)
        event,task=pe.items(self.db,self.p)
        return task,dict(id=event["id"],rev=event["rev"])

    async def test_no_rebooking_or_elapsed_credit_and_confirmed_remaining_after_restart(self):
        with patch("time.time",return_value=t(23,7,30)) as now:
            task,ref=await self.start()
            for hour,minute in ((7,34),(8,30),(9,0),(12,0)):
                now.return_value=t(23,hour,minute)
                plan=await self.ask("dayPlan")
                self.assertFalse(plan["blocks"])
                self.assertEqual(len(plan["progress"]),int(hour>=9))
                self.assertEqual(pe.get(self.db,self.p,task["id"]),task)
                if hour==8:
                    self.assertIn("Fokus läuft",plan["text"])
                    with self.assertRaises(ValueError):
                        await self.ask("card",id=task["id"],rev=task["rev"],item=task,
                                       focusReport=dict(ref,state="missed"))
            preview=await self.ask("card",id=task["id"],rev=task["rev"],item=dict(task,minutes=20),
                                   focusReport=dict(ref,state="remaining"))
            self.assertIn("Restaufwand gemeldet",preview["preview"])
            self.assertEqual(pe.get(self.db,self.p,task["id"])["minutes"],60)
            await self.confirm(preview)
            self.d.ops=operations.Operations(self.d)
            plan=await self.ask("dayPlan")
            self.assertFalse(plan["progress"])
            self.assertEqual(plan["blocks"][0]["end"]-plan["blocks"][0]["due"],20*60)
            self.assertEqual(len(pe.items(self.db,self.p)),2)

    async def test_preview_and_automatic_reservation_recheck_first_block_start(self):
        with patch("time.time",return_value=t(23,7,30)) as now:
            task,ref=await self.start()
            await self.act("card",id=task["id"],rev=task["rev"],item=dict(task,minutes=90))
            now.return_value=t(23,7,59)
            plan=await self.ask("dayPlan")
            args=dict(indices=[0],snapshot=plan["snapshot"])
            preview=await self.ask("reserve",**args)
            now.return_value=t(23,8,1)
            with self.assertRaises(ValueError):
                await self.confirm(preview)
            with self.assertRaises(ValueError):
                await self.ask("reserve",**args,cap=3,auto=True)
            self.assertFalse((await self.ask("dayPlan"))["blocks"])
            self.assertEqual(len(pe.items(self.db,self.p)),2)

    async def test_missed_and_completed_require_an_explicit_decision(self):
        with patch("time.time",return_value=t(23,7,30)) as now:
            task,ref=await self.start()
            now.return_value=t(23,9)
            await self.act("card",id=task["id"],rev=task["rev"],item=task,focusReport=dict(ref,state="missed"))
            slot=(await self.ask("dayPlan"))["blocks"][0]
            self.assertEqual(slot["end"]-slot["due"],3600)
            await self.act("revert",id=self.undo_id("card"))
            task=pe.get(self.db,self.p,task["id"])
            self.assertTrue((await self.ask("dayPlan"))["progress"])
            await self.act("card",id=task["id"],rev=task["rev"],item=dict(task,done=True),
                           focusReport=dict(ref,state="done"))
            plan=await self.ask("dayPlan")
            self.assertFalse(plan["progress"])
            self.assertFalse(plan["blocks"])
            self.assertTrue(pe.get(self.db,self.p,task["id"])["done"])
