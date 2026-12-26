import json
import unittest

import test_jarvis3 as base
from app import dayplan


class ProjectLimits(unittest.IsolatedAsyncioTestCase):
    setUp=base.Actions.setUp
    confirm=base.Actions.confirm

    async def preview(self,n,tools):
        return await self.d.dispatch(self.p,self.s,dict(action="policy",level=n,tools=tools))

    async def test_equivalent_limits_preserve_epoch_hours_and_permissions(self):
        cfg=dict(dayplan.DEFAULT,start=9,stop=17,buffer=15,warn=True,refresh=True)
        for project in (self.p,"Beta"):
            self.db.execute("INSERT INTO work_hours VALUES(?,?,0)",(project,json.dumps(cfg)))
        before=self.d.policy.view(self.p)
        with self.assertRaises(ValueError):
            await self.confirm(await self.preview(2,{}),"wrong")
        for limits in ({},dict(reversed(before["tools"].items()))):
            msg=await self.preview(2,limits)
            self.assertIn("bleiben erhalten",msg["preview"])
            self.assertIn("unverändert",(await self.confirm(msg,"owner"))["text"])
            self.assertEqual(self.d.policy.view(self.p),before)
            self.assertEqual(dayplan.settings(self.db,self.p),cfg)
        for n,tools in [(3,{}),(3,{"plan":1}),(0,{})]:
            epoch=self.d.policy.view(self.p)["epoch"]
            self.db.execute("INSERT OR REPLACE INTO work_hours VALUES(?,?,?)",(self.p,json.dumps(cfg),epoch))
            msg=await self.preview(n,tools)
            self.assertIn("zurückgesetzt",msg["preview"])
            await self.confirm(msg,"owner")
            self.assertEqual(self.d.policy.view(self.p)["epoch"],epoch+1)
            self.assertEqual(dayplan.settings(self.db,self.p),dayplan.DEFAULT)
            self.assertEqual(dayplan.settings(self.db,"Beta"),cfg)
        await self.d.dispatch(self.p,self.s,dict(action="halt"))
        self.assertEqual(self.d.policy.view(self.p)["epoch"],epoch+2)

    def test_comparison_respects_stored_level_and_global_stop(self):
        self.d.policy.change(self.p,4,{})
        self.d.policy.maximum=2
        self.assertFalse(self.d.policy.unchanged(self.p,2,{}))
        self.d.policy.stopped=True
        with self.assertRaises(ValueError):
            self.d.set_policy("Beta",2,{})
