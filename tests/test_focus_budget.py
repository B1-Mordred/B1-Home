"""Synthetic organizer scenarios without external services."""
from datetime import datetime
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import t
from app import dayplan, personal as pe


class Organizer(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def test_duplicate_focus_does_not_consume_the_remaining_hour(self):
        await self.act("card",item=dict(kind="task",title="Prototyp",minutes=120,due=t(23)))
        ident=pe.items(self.db,self.p)[0]["id"]
        event=dict(kind="event",title="Fokus · Prototyp",parent=ident,due=t(23,8),end=t(23))
        for duplicate in (False,True):
            await self.act("card",item=event)
            with patch("time.time",return_value=t(23,7,35)):
                plan=await self.ask("dayPlan")
            self.assertEqual([r["id"] for r in plan["risks"]],[ident])
            self.assertEqual(plan["focus"],[dict(id=ident,reserved=3600,remaining=3600,overlap=3600*duplicate)])
            self.assertEqual(plan["blocks"][0]["end"]-plan["blocks"][0]["due"],3600)
            if duplicate:
                self.assertIn("Überschneidung 60 Min.",plan["text"])
        await self.act("revert",id=self.undo_id("card"))
        self.assertEqual(len(pe.items(self.db,self.p)),2)
        self.assertTrue(dayplan.risks(self.db,self.p,t(23,7,35)))

    async def test_daily_plan_counts_future_weekly_reservations_before_deadline(self):
        await self.act("card",item=dict(kind="task",title="Prototyp",minutes=60,due=t(27,16)))
        ident=pe.items(self.db,self.p)[0]["id"]
        for day in (28,25):
            await self.act("card",item=dict(kind="event",title="Fokus · Prototyp",
                                             parent=ident,due=t(day,9),end=t(day,10)))
            plan=await dayplan.day(self.d,self.p,now=t(23,7,30))
            self.assertEqual(bool(plan["blocks"]),day==28)
        self.assertEqual(plan["focus"],[dict(id=ident,reserved=3600,remaining=0,overlap=0)])

    async def test_daily_plan_ends_at_berlin_midnight(self):
        for month,day in ((10,31),(3,28)):
            def when(hour,minute):
                return pe.wall(datetime(2027,month,day,hour,minute))
            for offset,label in ((0,"Abendprobe"),(1800,"Folgetag")):
                await self.act("card",item=dict(kind="event",title=label,
                    due=when(23,30)+offset,end=when(23,50)+offset))
            for minute in (0,30,31):
                plan=await dayplan.day(self.d,self.p,now=when(0,minute))
                self.assertIn("Abendprobe",plan["text"])
                self.assertNotIn("Folgetag",plan["text"])

    def test_partial_nested_adjacent_and_excluded_instances(self):
        task=dict(pe.card(dict(kind="task",title="Probe",minutes=120,due=t(23,10))),id=1,rev="one")
        def event(start,end,**options):
            return dict(pe.card(dict(kind="event",title="Fokus · Probe",parent=1,due=start,end=end,**options)),id=start)
        first=event(t(23,7),t(23,9))
        for other,reserved in ((event(t(23,8,15),t(23,8,25)),60),
                               (event(t(23,8,30),t(23,9,30)),90),
                               (event(t(23,9),t(23,11)),120),
                               (event(t(22,9),t(22,10),repeat="FREQ=DAILY;COUNT=3",exclude=[t(23,9)]),60)):
            focus=[]
            blocks,risks,_=dayplan.workload([task,other,first],t(23,8),dayplan.DEFAULT,focus=focus)
            self.assertEqual(focus[0]["reserved"],reserved*60)
            self.assertEqual(bool(blocks),reserved<120)
            self.assertEqual(bool(risks),reserved<120)
