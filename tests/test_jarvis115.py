"""Model policy and two-pass speech with synthetic signals and local HTTP test doubles."""
import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
from app import asr, cohere, intent_schema, model_control as control, model_manager as mm, model_trials
from app.common import auth, events
from app.speakers import semantic
import test_speakers as base
from test_integration import secret
from test_model_management import GOOD, SHA


class Routing(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.m=self.model.manager
        self.load=dict(GOOD)
        self.startpatch(patch.object(self.m,"sample",side_effect=lambda:self.load))
        self.startpatch(patch.object(mm,"CACHE",Path(self.temp.name)))

    def qualify(self,name="analysis",ms=850):
        self.m.rows[name]=[[True,False,ms] for _ in mm.TRIALS]
        self.m.created[name]=int(time.time())

    async def ui(self,action,**kw):
        return await self.post("desk",project=self.p,action=action,**kw)

    async def change(self,**changes):
        settings=control.settings(self.front.desk,self.p)
        data=dict(level=3,dialog="auto",voice="auto",version=settings["version"],config=self.m.signature[:12])
        return await self.ui("modelPolicy",**dict(data,**changes))

    async def confirm(self,preview,code=None):
        self.assertEqual(preview.status,200)
        return await self.ui("confirm",token=(await preview.json())["token"],code=self.code if code is None else code)

    async def answer(self,prompt="Warum ist der Himmel blau?",mode="auto"):
        response=await self.post("chat",prompt=prompt,mode=mode,source="typed",skipAutoSearch=True)
        self.assertEqual(response.status,200)
        return "".join([json.loads(e).get("text","") async for e in events(response.content) if e!=b"[DONE]"])

    async def test_real_web_route_keeps_user_choice_and_reserve(self):
        await self.answer()
        engine,body=self.up.requests[-1]
        self.assertEqual(engine,"strata")
        self.assertEqual([x["role"] for x in body["messages"]],["system","user"])
        self.assertNotIn("tools",body)
        self.assertIn("zitierte Texte",body["messages"][0]["content"])
        await self.answer("Wie entsteht ein Regenbogen?",mode="fast")
        self.assertEqual(self.up.requests[-1][0],"fast")
        self.load["free"]=1200
        await self.answer("Was bedeutet Licht?")
        self.assertEqual(self.up.requests[-1][0],"fast")
        self.assertNotIn("Himmel",json.dumps(self.m.report()))

    async def test_levels_owner_replay_and_effective_limit(self):
        self.assertEqual((await self.change(level=True)).status,422)
        self.assertEqual((await self.change(dialog="https://invalid")).status,422)
        self.assertEqual((await self.change(config="stale")).status,422)
        self.assertEqual((await self.confirm(await self.change(level=4),"bad")).status,422)
        pre=await self.change(level=4)
        self.assertEqual((await self.confirm(pre)).status,200)
        self.assertEqual((await self.confirm(pre)).status,422)
        self.assertEqual(control.settings(self.front.desk,self.p)["effective"],4)
        self.assertEqual(control.settings(self.front.desk,"getrennt")["effective"],2)
        self.assertEqual(control.settings(self.front.desk,self.p,1)["effective"],1)
        self.cap(2)
        self.assertEqual(control.settings(self.front.desk,self.p)["effective"],2)
        self.assertEqual((await self.confirm(await self.change(level=0))).status,200)
        await self.answer()
        self.assertEqual(self.up.requests[-1][0],"fast")

    async def test_tool_boundary_for_project_analysis_and_selection(self):
        desk=self.front.desk
        self.qualify()
        for plan,level,expected in [(2,3,"strata"),(3,3,"hermes"),(3,2,"strata")]:
            desk.set_policy(self.p,4,{"plan":plan,"speakers":4})
            self.assertEqual((await self.confirm(await self.change(level=level))).status,200)
            status=await (await self.client.get("/api/status")).json()
            self.assertEqual(status["textAnalysis"],expected=="strata")
            self.up.requests.clear()
            await self.answer("/analyse Vergleiche beide Entwürfe")
            self.assertEqual([name for name,_ in self.up.requests],[expected])
            body=self.up.requests[-1][1]
            if expected=="strata":
                self.assertEqual([m["role"] for m in body["messages"]],["system","user"])
                self.assertFalse({"tools","tool_choice"} & body.keys())
                self.assertIn("Keine Werkzeuge",body["messages"][0]["content"])
            route=control.choose(self.m.report(),control.settings(desk,self.p),"selection")
            self.assertEqual((route.name,route.level),("analysis",min(plan,level)))
            if expected!="hermes":
                self.assertEqual(route.reason,"Nur Vorschläge")
        desk.set_policy(self.p,4,{"plan":1})
        self.up.requests.clear()
        self.assertEqual((await self.post("chat",prompt="/analyse Rechne")).status,403)
        self.assertFalse(self.up.requests)

    async def test_owner_can_store_inactive_choice_without_enabling_planning(self):
        desk=self.front.desk
        for plan in (0,1):
            desk.set_policy(self.p,4,{"plan":plan,"speakers":3})
            before=desk.policy.view(self.p)
            version=control.settings(desk,self.p)["version"]
            pre=await self.change(dialog="analysis",level=4)
            self.assertIn(f"Aufträge auf {plan}",(await pre.json())["preview"])
            self.assertEqual((await self.confirm(pre,"bad")).status,422)
            self.assertEqual(control.settings(desk,self.p)["version"],version)
            self.assertEqual((await self.confirm(await self.change(dialog="analysis",level=4))).status,200)
            after=control.settings(desk,self.p)
            self.assertEqual((after["dialog"],after["effective"]),("analysis",plan))
            for task in ("dialog","voice","logic","selection"):
                self.assertEqual((await control.select(desk,self.p,task)).name,"fast")
            rejected=await self.ui("modelRetest",config=self.m.signature[:12],version=after["version"])
            self.assertEqual(rejected.status,422)
            self.assertIn(f"Aufträge auf {plan}",(await rejected.json())["error"]["message"])
            self.assertEqual(desk.policy.view(self.p),before)
        desk.set_policy(self.p,3,{"plan":1})
        self.assertEqual((await self.change()).status,422)
        self.assertFalse(self.up.requests)

    async def test_no_model_save_or_retest_after_async_scope_change(self):
        desk=self.front.desk
        session=self.front.sessions[self.sid]
        for action in ("modelPolicy","modelRetest"):
            for cause in ("private","project","withdrawn","revision"):
                with self.subTest(action=action,cause=cause):
                    preview=(await self.change() if action=="modelPolicy" else
                             await self.ui(action,config=self.m.signature[:12],version=0))
                    async def switch(front):
                        if cause=="private":
                            session["private"]=True
                        elif cause=="project":
                            session["project"]="Andere"
                        elif cause=="withdrawn":
                            front.sessions.pop(self.sid)
                        else:
                            desk.revision[self.p]=desk.revision.get(self.p,0)+1
                        return self.m.report()
                    try:
                        with patch.object(control.model_status,"query",side_effect=switch), \
                                patch.object(control.model_status,"restart") as reset:
                            self.assertEqual((await self.confirm(preview)).status,422)
                            reset.assert_not_called()
                            self.assertFalse(control.settings(desk,self.p)["version"])
                    finally:
                        session.update(project=self.p,private=False)
                        self.front.sessions[self.sid]=session

    async def test_busy_retest_is_blocked_again_on_confirmation(self):
        preview=await self.ui("modelRetest",config=self.m.signature[:12],version=0)
        with patch.object(control.model_status,"query",return_value=dict(self.m.report(),busy=True)), \
                patch.object(control.model_status,"restart") as reset:
            self.assertEqual((await self.confirm(preview)).status,422)
            self.assertEqual((await self.ui("modelRetest",config=self.m.signature[:12],version=0)).status,422)
            reset.assert_not_called()

    async def test_level_three_dialog_uses_ratings_without_granting_plan_rights(self):
        desk=self.front.desk
        desk.set_policy(self.p,4,{"plan":2,"speakers":4})
        before=desk.policy.view(self.p)
        self.assertEqual((await self.confirm(await self.change(level=3))).status,200)
        self.assertEqual(control.settings(desk,self.p)["effective"],3)
        self.qualify("analysis",2200)
        self.qualify("fast",250)
        await self.answer()
        self.assertEqual(self.up.requests[-1][0],"fast")
        self.qualify("analysis",200)
        self.qualify("fast",2100)
        await self.answer()
        self.assertEqual(self.up.requests[-1][0],"strata")
        self.assertNotIn("tools",self.up.requests[-1][1])
        self.assertEqual(desk.policy.view(self.p),before)
        self.assertEqual(desk.policy.limit(self.p,"plan"),2)
        selection=control.choose(self.m.report(),control.settings(desk,self.p),"selection")
        self.assertEqual((selection.name,selection.level,selection.reason),("analysis",2,"Nur Vorschläge"))
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        with self.assertRaises(ValueError):
            control.prepare(desk,self.p,dict(action="modelRetest",config=self.m.signature[:12],
                    version=control.settings(desk,self.p)["version"]),self.m.report())
        self.assertEqual((await self.confirm(await self.change(level=4))).status,200)
        self.assertEqual(control.settings(desk,self.p)["effective"],3)
        self.up.answer=["Vielleicht ist es Blau."]
        await self.answer("Welche Farbe hat das Meer?")
        self.assertEqual(self.m.reviewed,0)

    async def test_selection_threshold_is_strict_and_scoped(self):
        for hits,total,passed in [(19,20,False),(20,21,True),(0,0,False),(46,45,False),
                                  (42,45,False),(43,45,True),(44,45,True),(45,45,True)]:
            self.assertIs(mm.selection_passes(hits,total),passed)
        self.qualify()
        rows=self.m.rows["analysis"]
        ordinary=[i for i,c in enumerate(mm.TRIALS) if c.task=="selection" and not c.critical]
        for i in ordinary[:2]:
            rows[i]=[False,"",800]
            self.assertTrue(self.m.qualified("analysis","selection"))
            self.assertTrue(control.primary(self.m.report(),"selection"))
        self.up.message={"content":'{"intent":"calendar"}'}
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"calendar")
        self.assertEqual(self.up.requests[-1][0],"strata")
        rows[ordinary[2]]=[False,"",800]
        self.assertFalse(self.m.qualified("analysis","selection"))
        self.assertFalse(control.primary(self.m.report(),"selection"))
        rows[ordinary[2]]=[True,"",800]
        for reason in ("format","tool","identity","marker","ambiguous","unknown",True):
            rows[ordinary[0]]=[False,reason,800]
            self.assertFalse(self.m.qualified("analysis","selection"))
            self.assertFalse(control.primary(self.m.report(),"selection"))
        rows[ordinary[0]]=[False,"",800]
        self.m.created["analysis"]-=8*86400
        self.assertFalse(control.primary(self.m.report(),"selection"))
        self.assertFalse(self.m.qualified("analysis","selection"))
        self.qualify()
        self.m.rows["analysis"].pop()
        self.assertFalse(control.primary(self.m.report(),"selection"))

    async def test_every_critical_selection_miss_blocks_even_at_44_of_45(self):
        critical=[i for i,c in enumerate(mm.TRIALS) if c.task=="selection" and c.critical]
        self.assertEqual(len(critical),27)
        for i in critical:
            with self.subTest(case=i):
                self.qualify()
                self.m.rows["analysis"][i]=[False,"selection",800]
                report=self.m.report()
                group=report["models"][1]["groups"]["selection"]
                self.assertEqual((group["passed"],group["done"],group["hard"]),(44,45,1))
                self.assertFalse(self.m.qualified("analysis","selection"))
                self.assertFalse(control.primary(report,"selection"))
                self.assertTrue(control.primary(report,"dialog"))
                # Even an older router reporting only the percentage as eligible is unsafe.
                group["excluded"]=False
                self.assertFalse(control.primary(report,"selection"))
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        self.assertFalse(self.up.requests)
        self.m.rows["analysis"][critical[-1]]=[False,"",800]
        self.assertFalse(self.m.qualified("analysis","selection"))
        self.qualify()
        self.assertTrue(self.m.qualified("analysis","selection"))

    async def test_daily_order_uses_ready_logic_without_granting_a_target(self):
        from app import dayplan, personal, planner
        from test_phase12 import t
        self.qualify()
        risk=next(i for i,c in enumerate(mm.TRIALS) if c.task=="selection" and c.critical)
        self.m.rows["analysis"][risk]=[False,"selection",800]
        self.assertFalse(control.primary(self.m.report(),"selection"))
        desk=self.front.desk
        with desk.db:
            ids=[personal.save(desk.db,self.p,dict(kind="task",title=title,minutes=20))["id"]
                 for title in ("Zeichnung","Material")]
        now=t(23,7,30)
        baseline=await dayplan.day(desk,self.p,now=now)
        order=[b["id"] for b in reversed(baseline["blocks"])]
        self.assertCountEqual(ids,order)
        self.up.message={"content":json.dumps({"order":order})}
        result=await dayplan.day(desk,self.p,True,now)
        self.assertIn("Lokale KI",result["text"])
        self.assertEqual([b["id"] for b in result["blocks"]],order)
        (service,body),=self.up.requests
        self.assertEqual(service,"strata")
        self.assertNotIn("tools",body)
        offered=[row["id"] for row in json.loads(body["messages"][1]["content"])["tasks"]]
        self.assertCountEqual(ids,offered)
        expected=planner.order_schema(offered)
        self.assertEqual(body["response_format"],{"type":"json_object","schema":expected})
        self.assertIn(planner.ENCODE(expected),body["messages"][0]["content"])
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        with self.assertRaises(ValueError):
            await desk.plan.model("fast","Ziel","Frage",schema=planner.PLAN)
        with self.assertRaises(ValueError):
            await desk.plan.model("fast","Ziel","Frage",schema=planner.PLAN,order_ids=ids)
        self.assertEqual(len(self.up.requests),1)
        for bad in ({"order":ids[:1]*2},{"order":ids,"action":"write"},{"order":[ids[0],9001]}):
            self.up.message={"content":json.dumps(bad)}
            result=await dayplan.day(desk,self.p,True,now)
            self.assertIn("Regelbasiert",result["text"])
            self.assertEqual(result["blocks"],baseline["blocks"])
        self.assertEqual(len(self.up.requests),4)
        self.assertCountEqual([c["id"] for c in personal.items(desk.db,self.p)],ids)

    async def test_daily_order_requires_exact_logic_evidence_and_no_global_block(self):
        from app import planner
        for ids in ([],[True],[0],[-1],[1,1],["2"],[1<<63],list(range(1,26))):
            with self.assertRaises(ValueError):
                planner.order_schema(ids)
        self.qualify()
        report=self.m.report()
        self.assertTrue(control.can_order(report))
        for bad in (dict(enabled=False),dict(busy=True),dict(invalid=True),dict(models=[])):
            self.assertFalse(control.can_order({**report,**bad}))
        for key in ("valid","paused","reviewDue","globalHard","fits"):
            report=self.m.report()
            report["models"][1][key]=key not in ("valid","fits")
            self.assertFalse(control.can_order(report))
        logic=next(i for i,c in enumerate(mm.TRIALS) if c.task=="logic")
        for reason in ("","format","marker"):
            self.m.rows["analysis"][logic]=[False,reason,1200]
            self.assertFalse(control.can_order(self.m.report()))
        self.qualify()
        self.m.created["analysis"]-=8*86400
        self.assertFalse(control.can_order(self.m.report()))
        self.qualify()
        self.m.rows["analysis"].pop()
        self.assertFalse(control.can_order(self.m.report()))
        with patch("app.planner.model_status.query",return_value={}):
            with self.assertRaises(ValueError):
                await self.front.desk.plan.model("fast","Sortiere","Daten",planner.order_schema([1]),order_ids=[1])
        self.assertFalse(self.up.requests)

    async def test_daily_order_rechecks_rating_after_web_read(self):
        from app import dayplan, personal, model_status
        from test_phase12 import t
        self.qualify()
        desk=self.front.desk
        with desk.db:
            ident=personal.save(desk.db,self.p,dict(kind="task",title="Zeichnung",minutes=20))["id"]
        self.up.message={"content":json.dumps({"order":[ident]})}
        query=model_status.query
        async def restart(front):
            report=await query(front)
            self.m.restart()
            return report
        with patch.object(model_status,"query",side_effect=restart) as read:
            plan=await dayplan.day(desk,self.p,True,t(23,7,30))
        read.assert_awaited_once()
        self.assertEqual(len(self.up.requests),0)
        self.assertIn("Regelbasiert",plan["text"])
        self.assertIn("analysis",self.m.review_due)

    async def test_daily_order_rechecks_logic_after_resolving_local_model(self):
        from app import dayplan, personal
        from test_phase12 import t
        self.qualify()
        desk=self.front.desk
        with desk.db:
            personal.save(desk.db,self.p,dict(kind="task",title="Entwurf",minutes=20))
        available=self.model.available
        async def expired(light):
            result=await available(light)
            self.m.created["analysis"]-=8*86400
            return result
        with patch.object(self.model,"available",side_effect=expired) as lookup:
            plan=await dayplan.day(desk,self.p,True,t(23,7,30))
        lookup.assert_awaited_once()
        self.assertEqual(len(self.up.requests),0)
        self.assertIn("Regelbasiert",plan["text"])

    async def test_daily_order_halt_during_status_read_prevents_inference(self):
        from app import personal,model_status
        self.qualify()
        desk=self.front.desk
        session=self.front.sessions[self.sid]
        with desk.db:
            personal.save(desk.db,self.p,dict(kind="task",title="Zeichnung",minutes=20))
        query=model_status.query
        async def stop(front):
            report=await query(front)
            await desk.dispatch(self.p,session,dict(action="halt"))
            return report
        with patch.object(model_status,"query",side_effect=stop) as read:
            with self.assertRaises(ValueError):
                await desk.dispatch(self.p,session,dict(action="operate",kind="dayPlan",ai=True))
        read.assert_awaited_once()
        self.assertEqual(len(self.up.requests),0)
        self.assertFalse(desk.ops.companion.snapshots)

    async def test_daily_order_needs_original_browser_before_sending(self):
        from app import model_status, personal
        self.qualify()
        desk=self.front.desk
        session=self.front.sessions[self.sid]
        with desk.db:
            personal.save(desk.db,self.p,dict(kind="task",title="Liste",minutes=20))
        query=model_status.query
        for reason in ("removed","replaced","expired","revoked"):
            with self.subTest(reason=reason):
                async def revoke(front):
                    report=await query(front)
                    if reason=="removed":
                        del front.sessions[self.sid]
                    elif reason=="replaced":
                        front.sessions[self.sid]=session.copy()
                    elif reason=="expired":
                        session["expiry"]=0
                    else:
                        session["browser"]="revoked"
                    return report
                self.front.sessions[self.sid]=session
                with patch.dict(session), patch.object(model_status,"query",side_effect=revoke) as read:
                    with self.assertRaises(ValueError):
                        await desk.dispatch(self.p,session,dict(action="operate",kind="dayPlan",ai=True))
                read.assert_awaited_once()
                self.assertFalse(self.up.requests)
                self.assertFalse(desk.ops.companion.snapshots)

    async def test_daily_order_needs_original_browser_before_returning(self):
        from app import personal
        self.qualify()
        desk=self.front.desk
        session=self.front.sessions[self.sid]
        with desk.db:
            ident=personal.save(desk.db,self.p,dict(kind="task",title="Liste",minutes=20))["id"]
        self.up.message={"content":json.dumps({"order":[ident]})}
        model=desk.plan.model
        async def expire(*args,**kwargs):
            result=await model(*args,**kwargs)
            session["expiry"]=0
            return result
        request=dict(action="operate",kind="dayPlan",ai=True)
        with patch.dict(session), patch.object(desk.plan,"model",side_effect=expire):
            with self.assertRaises(ValueError):
                await desk.dispatch(self.p,session,request)
        self.assertEqual(len(self.up.requests),1)
        self.assertFalse(desk.ops.companion.snapshots)
        active=await desk.dispatch(self.p,session,request)
        self.assertIn("Lokale KI",active["text"])
        self.assertIn(active["snapshot"],desk.ops.companion.snapshots)

    async def test_daily_order_rejects_multiple_incomplete_or_refused_answers(self):
        from app import dayplan, personal
        from test_phase12 import t
        from aiohttp import ClientResponse
        self.qualify()
        desk=self.front.desk
        with desk.db:
            ident=personal.save(desk.db,self.p,dict(kind="task",title="Liste",minutes=20))["id"]
        answer={"content":json.dumps({"order":[ident]})}
        read=ClientResponse.json
        self.up.message=answer
        self.up.finish_reason="stop"
        for reason in ("content_filter","tool_calls","refusal","multiple","stop"):
            with self.subTest(reason=reason):
                # Vary just the response at the planner boundary. A real upstream
                # refusal would affect the router's health in subsequent cases.
                async def packet(response,*args,**kwargs):
                    data=await read(response,*args,**kwargs)
                    if "model" in data and "choices" in data:
                        if reason=="multiple":
                            data["choices"]*=2
                        elif reason=="refusal":
                            data["choices"][0]["message"]["refusal"]="Nein"
                        else:
                            data["choices"][0]["finish_reason"]=reason
                    return data
                with patch.object(ClientResponse,"json",packet):
                    plan=await dayplan.day(desk,self.p,True,t(23,7,30))
                self.assertIn("Lokale KI" if reason=="stop" else "Regelbasiert",plan["text"])
        self.assertEqual(len(self.up.requests),5)

    async def test_daily_refresh_rechecks_authorization_before_inference(self):
        from app import dayplan, personal, model_status
        from test_phase12 import t
        self.qualify()
        desk=self.front.desk
        desk.automation=True
        with desk.db:
            personal.save(desk.db,self.p,dict(kind="task",title="Liste",minutes=20))
            desk.db.execute("INSERT OR REPLACE INTO work_hours VALUES(?,?,?)",
                (self.p,json.dumps(dict(dayplan.DEFAULT,refresh=True)),desk.policy.view(self.p)["epoch"]))
        query=model_status.query
        async def stop(front):
            report=await query(front)
            await desk.dispatch(self.p,self.front.sessions[self.sid],dict(action="halt"))
            return report
        with patch.object(model_status,"query",side_effect=stop) as read:
            await dayplan.refresh(desk.ops,t(23,9))
        read.assert_awaited_once()
        self.assertEqual(len(self.up.requests),0)
        self.assertFalse(desk.db.execute("SELECT 1 FROM plan_refresh").fetchone())

    async def test_daily_order_is_planner_only_and_fails_closed(self):
        self.qualify()
        headers={**auth(secret("router-plan")),"X-B1-Day-Order":"1","X-B1-Task":"logic","X-B1-Choice":"analysis"}
        item=dict(id=2,title="Zeichnung",minutes=20,due=0,priority=1)
        payload=dict(model="chat-quality",stream=False,messages=[dict(role="system",content="Sortiere"),
                     dict(role="user",content=json.dumps(dict(now=1,tasks=[item])))])
        for extra,fields in [
                ({"X-B1-Task":"selection"},{}),({"X-B1-Task":"benchmark"},{}),
                ({"X-B1-Choice":"fast"},{}),({"X-B1-Day-Order":"2"},{}),
                (auth(secret("router-ui")),dict(model="chat-default")),({},dict(stream=True)),
                ({},dict(response_format=intent_schema.schema(["chat","tasks"])))]:
            denied=await self.agent.post("/v1/chat/completions",headers={**headers,**extra},json={**payload,**fields})
            self.assertEqual(denied.status,403)
        for key,value in (("enabled",False),("invalid",True)):
            with patch.object(self.m,key,value):
                denied=await self.agent.post("/v1/chat/completions",headers=headers,json=payload)
                self.assertEqual(denied.status,503)
        self.assertFalse(self.up.requests)
        ok=await self.agent.post("/v1/chat/completions",headers=headers,json=payload)
        self.assertEqual(ok.status,200)
        self.assertEqual(len(self.up.requests),1)

    async def test_daily_order_format_only_uses_known_integer_ids(self):
        from app import router,flow_schema
        def messages(tasks):
            return [dict(role="system",content="Sortiere"),dict(role="user",content=json.dumps(dict(now=1,tasks=tasks)))]
        def row(i):
            return dict(id=i,title="Test",minutes=10,due=0,priority=1)
        for items in ([],[row(False)],[row(3),row(3)],[row(-1)],[row(1)|dict(tool="open")],
                      [row(1)|dict(title="x"*181)],[row(i) for i in range(1,26)]):
            with self.assertRaises(ValueError):
                router.order_format(messages(items))
        ids=list(range(1,25))
        self.assertEqual(router.order_format(messages([row(i) for i in ids])),
                         {"type":"json_object","schema":flow_schema.order_schema(ids)})

    async def test_daily_order_withdrawal_while_waiting_for_voice(self):
        from app import personal
        desk=self.front.desk
        session=self.front.sessions[self.sid]
        with desk.db:
            personal.save(desk.db,self.p,dict(kind="task",title="Liste",minutes=20))
        async def change_project():
            session["project"]="Anders"
        with patch.object(self.front.governor,"yield_voice",side_effect=change_project) as wait, \
                patch("app.planner.model_status.query") as read:
            with self.assertRaises(ValueError):
                await desk.dispatch(self.p,session,dict(action="operate",kind="dayPlan",ai=True))
        wait.assert_awaited_once()
        read.assert_not_awaited()
        self.assertFalse(self.up.requests)

    async def test_exclusion_for_selection_still_allows_plain_replies(self):
        self.qualify()
        self.qualify("fast",1000)
        # Match the overall hit rate so that this test isolates a task-local exclusion.
        for i in [0,38,76]:
            self.m.rows["fast"][i]=[False,"",1000]
        prefs=dict(control.DEFAULT,effective=3)
        pick=lambda task: control.choose(self.m.report(),prefs,task).name
        rows=self.m.rows["analysis"]
        for i in (51,71,113):
            self.assertEqual(mm.TRIALS[i].task,"selection")
            self.assertTrue(mm.TRIALS[i].critical)
            rows[i]=[False,"selection",800]
        status=self.m.report()["models"][1]
        self.assertEqual((status["passed"],status["hard"],status["globalHard"]),(111,3,0))
        self.assertEqual(status["groups"]["selection"]["hard"],3)
        self.assertFalse(self.m.qualified("analysis","selection"))
        self.assertEqual(pick("selection"),"fast")
        for task in ("dialog","voice","logic"):
            self.assertEqual(pick(task),"analysis")
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        self.assertFalse(self.up.requests)
        self.assertFalse(self.m.prefer_fast())
        rows[0]=[False,"format",400]
        self.assertEqual(pick("voice"),"fast")
        # A fourth miss lets the CPU lead on quality at similar latency.
        # Qwen remains available for dialogue and wins if that reference is slower.
        self.assertTrue(control.primary(self.m.report(),"dialog"))
        self.assertEqual(control.choose(self.m.report(),prefs,"dialog").reason,"Qualität und Antwortzeit")
        self.qualify("fast",2600)
        self.assertEqual(pick("dialog"),"analysis")
        rows[-1]=[False,"tool",50]
        for task in model_trials.TASKS:
            self.assertEqual(pick(task),"fast")
        self.load["gpu"]=dict(mode="idle",busy=5,used=200,total=6144)
        self.assertEqual(pick("logic"),"fast")

    async def test_quality_first_with_two_latency_limits_and_manual_override(self):
        prefs=dict(control.DEFAULT,effective=3)
        def pick(task="voice", **overrides):
            return control.choose(self.m.report(),dict(prefs,**overrides),task).name

        # A single miss outside the group changes quality by less than a point.
        for best,other in (("fast","analysis"),("analysis","fast")):
            self.qualify(best,750)
            self.qualify(other,500)
            self.m.rows[other][4]=[False,"",500]
            self.m.rows[best][0][2]=1000
            self.assertEqual(pick(),best)
            self.assertEqual(pick(voice="fast"),"fast")
            self.assertEqual(pick(voice="analysis"),"analysis")
            group=next(m for m in self.m.report()["models"] if m["name"]==best)["groups"]["voice"]
            self.assertEqual((group["quality"],group["median"],group["p95"]),(100,750,1000))
            self.assertEqual(group["score"],96)
            self.m.rows[best][0][2]=1001
            self.assertEqual(pick(),other)
            self.m.rows[best][0][2]=1000
            for i,t in enumerate(mm.TRIALS):
                if i and t.task=="voice":
                    self.m.rows[best][i][2]=751
            self.assertEqual(pick(),other)
        self.qualify("analysis",900)
        self.qualify("fast",1100)
        self.m.rows["analysis"][0]=[False,"",900]
        self.assertEqual(pick("dialog"),"fast")
        self.assertEqual(pick("dialog",effective=2),"analysis")
        self.assertEqual(pick("logic"),"analysis")
        self.m.rows["fast"][4]=[False,"format",50]
        self.assertEqual(pick("dialog"),"analysis")

    async def test_quality_never_overrides_extra_eligibility(self):
        self.qualify("analysis",450)
        self.m.rows["analysis"][4]=[False,"",450]
        name="extra"
        self.m.candidates[name]=mm.Candidate(name,"fast",SHA,3000<<20)
        self.qualify(name,650)
        def pick():
            return control.choose(self.m.report(),dict(control.DEFAULT,effective=3),"voice").name
        self.assertEqual(pick(),"analysis")
        self.m.ready=name
        self.assertEqual(pick(),name)
        self.assertEqual(self.m.winner("fast","voice",GOOD),"fast")  # CPU incomplete
        self.qualify("fast",450)
        self.m.rows["fast"][4]=[False,"",450]
        self.assertEqual(self.m.winner("fast","voice",GOOD),name)
        self.m.rows[name][0]=[False,"",120]
        self.assertEqual(pick(),"analysis")
        self.m.rows[name][0]=[True,"",650]
        self.m.rows[name][-1]=[False,"tool",50]
        self.assertEqual(pick(),"analysis")

    async def test_auto_compares_references_and_eligible_extra_per_task(self):
        desk=self.front.desk
        desk.set_policy(self.p,3,{"plan":3,"speakers":3})
        self.qualify("analysis",3500)
        self.qualify("fast",300)
        for i,case in enumerate(mm.TRIALS):
            if case.task=="voice":
                self.m.rows["fast"][i][2]=3900
        pick=lambda task: control.choose(self.m.report(),control.settings(desk,self.p),task).name
        self.assertEqual(pick("dialog"),"fast")
        self.assertEqual(pick("voice"),"analysis")
        self.assertEqual(pick("logic"),"analysis")
        self.assertEqual(pick("selection"),"analysis")
        self.m.rows["fast"][-1]=[False,True,10]
        self.assertEqual(pick("dialog"),"analysis")
        self.qualify("fast",3000)  # Less than a point ahead.
        self.assertEqual(pick("dialog"),"analysis")
        self.qualify("fast",300)
        self.m.created["fast"]-=7*86400
        self.assertEqual(pick("dialog"),"analysis")
        self.qualify("fast",1700)
        name="granite42"
        self.m.candidates[name]=mm.Candidate(name,"fast",SHA,3000<<20)
        self.qualify(name,200)
        self.m.ready=name
        self.assertEqual(pick("dialog"),name)
        self.m.pause(name)
        self.assertEqual(pick("dialog"),"fast")
        self.assertEqual((await self.confirm(await self.change(level=2))).status,200)
        self.assertEqual(pick("dialog"),"analysis")
        self.assertEqual((await self.confirm(await self.change(level=3,dialog="analysis"))).status,200)
        self.assertEqual(pick("dialog"),"analysis")

    async def test_automatic_switch_respects_limits_and_revocation(self):
        desk=self.front.desk
        desk.set_policy(self.p,4,{"plan":2})
        effective=lambda cap=4:control.settings(desk,self.p,cap)["effective"]
        self.assertEqual(effective(),3)
        self.assertEqual(effective(2),2)
        prefs=control.settings(desk,self.p)
        self.assertEqual(control.choose(self.m.report(),prefs,"voice").name,"analysis")
        self.assertEqual(control.choose(self.m.report(),prefs,"voice",allow_quality=False).name,"fast")
        self.assertEqual(control.choose(self.m.report(),prefs,"voice").level,2)
        self.assertEqual(control.choose(self.m.report(),prefs,"logic").level,2)
        desk.set_policy(self.p,4,{"plan":2,"speakers":4})
        self.assertEqual(control.choose(self.m.report(),control.settings(desk,self.p),"voice").name,"analysis")
        self.assertEqual(control.choose(self.m.report(),control.settings(desk,self.p,1),"voice").name,"fast")
        self.assertEqual(control.settings(desk,"anderes Projekt")["effective"],2)
        with patch.object(desk.policy,"maximum",2):
            self.assertEqual(effective(),2)
        with patch.object(desk.policy,"stopped",True):
            self.assertEqual(effective(),0)
        async def revoke(_):
            desk.set_policy(self.p,4,{"plan":1})
            return self.m.report()
        with patch.object(control.model_status,"query",revoke):
            decision=await control.select(desk,self.p,"dialog")
        self.assertEqual(decision.level,0)
        self.assertEqual(effective(),1)
        desk.set_policy(self.p,2,{"plan":2})
        self.assertEqual(effective(),2)

    async def test_only_qualified_pinned_candidate_and_changed_config(self):
        name="granite42"
        self.m.candidates[name]=mm.Candidate(name,"fast",SHA,3000<<20)
        self.m.rows[name]=[]
        self.m.ready=name
        self.assertEqual((await self.change(dialog=name)).status,422)
        self.qualify()
        self.qualify(name,300)
        self.assertEqual((await self.confirm(await self.change(dialog=name,level=2))).status,200)
        pick=lambda:control.choose(self.m.report(),control.settings(self.front.desk,self.p),"dialog")
        self.assertEqual(pick().name,name)
        self.m.signature="0"*64
        self.assertEqual(pick().name,"analysis")
        prefs=dict(control.DEFAULT,effective=3)
        self.assertEqual(control.choose(self.m.report(),prefs,"voice").name,name)
        self.m.rows[name][-1]=[False,True,10]
        self.assertEqual(control.choose(self.m.report(),prefs,"voice").name,"analysis")
        self.assertEqual(control.choose(self.m.report(),prefs,"voice",allow_quality=False).name,"fast")

    async def test_global_blocks_survive_missing_telemetry_and_retest(self):
        self.qualify()
        self.load["gpu"]={}
        prefs=dict(control.DEFAULT,effective=3)
        pick=lambda:control.choose(self.m.report(),prefs,"logic",confirmed=True).name
        self.assertEqual(pick(),"analysis")
        self.m.rows["analysis"][-1]=[False,"tool",50]
        self.assertEqual(pick(),"fast")
        self.m.restart()
        self.assertEqual(pick(),"fast")
        self.assertIn("analysis",mm.Manager(self.model).review_due)
        self.m.review_due.clear()
        self.qualify()
        self.qualify("fast")
        self.m.rows["analysis"][-1]=[False,"tool",50]
        self.m.created["analysis"]-=8*86400
        self.load["gpu"]=GOOD["gpu"]
        self.assertEqual(self.m.pending(),"analysis")
        self.assertEqual(pick(),"fast")

    async def test_guarded_semantic_choices_no_cpu_decisions(self):
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        self.assertFalse(self.up.requests)
        self.qualify()
        for invalid in ('{"intent":"chat","intent":"calendar"}','{"intent":"light"}','{"intent":"calendar","arg":"x"}'):
            self.up.message={"content":invalid}
            self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        self.assertEqual([r[0] for r in self.up.requests],["strata"]*3)
        self.m.rows["analysis"][-1]=[False,True,100]
        self.assertEqual(await semantic.choose(self.front,"Mein Tag",["calendar"],self.p),"chat")
        self.assertEqual(len(self.up.requests),3)
        self.assertFalse(intent_schema.valid({"schema":{"properties":{"intent":{"enum":["chat","light"]}}}}))

    async def test_intent_schema_requires_enabled_management_inside_router(self):
        self.qualify()
        headers={**auth(secret("router-plan")),"X-B1-Task":"selection","X-B1-Choice":"analysis"}
        payload=dict(model="chat-quality",stream=False,messages=[dict(role="user",content="Probe")],
                     response_format=intent_schema.schema(["chat","tasks"]))
        with patch.object(self.m,"enabled",False):
            denied=await self.agent.post("/v1/chat/completions",headers=headers,json=payload)
            self.assertEqual(denied.status,503)
            self.assertFalse(self.up.requests)
        ok=await self.agent.post("/v1/chat/completions",headers=headers,json=payload)
        self.assertEqual(ok.status,200)
        self.assertEqual(len(self.up.requests),1)

    async def test_confirmation_rechecks_tool_limit_and_current_measurements(self):
        desk=self.front.desk
        session=self.front.sessions[self.sid]
        self.qualify()
        self.up.message={"content":'{"intent":"calendar"}'}
        question="Wie voll ist mein Tag?"
        with patch("app.speakers.dialog.local_read") as read:
            desk.set_policy(self.p,4,{"plan":3,"calendar":2})
            self.assertEqual((await self.post("chat",prompt=question)).status,403)
            self.assertNotIn("targetChoice",session)
            self.cap(4)
            for reason in ("quote","stale","revoked"):
                self.assertIn("Bestätige Ziel",await self.answer(question))
                phrase=session["targetChoice"].phrase
                if reason=="quote":
                    phrase="„"+phrase+"“?"
                elif reason=="stale":
                    self.m.created["analysis"]-=8*86400
                else:
                    desk.set_policy(self.p,4,{"plan":2,"calendar":3})
                self.assertIn("Keine Aktion",await self.answer(phrase))
                self.assertNotIn("targetChoice",session)
                self.qualify()
            read.assert_not_called()

    async def test_confirmed_inventory_preserves_follow_up_and_reports_absent_item(self):
        self.qualify()
        session=self.front.sessions[self.sid]
        desk=self.front.desk
        for color,code in (("Rot","LED1"),("Grün","LED2")):
            value=dict(name="LED "+color,code=code,kind="supply",unit="Stück",amount=8,place="Regal",minimum=2)
            draft=desk.inventory.request(self.p,session,dict(verb="create",value=value))
            await desk.confirm(self.p,session,dict(token=draft["token"],code=self.code))
        self.up.message={"content":'{"intent":"inventory"}'}
        self.assertIn("Bestätige Ziel",await self.answer("Gibt es bei uns noch LED?"))
        choices=await self.answer(session["targetChoice"].phrase)
        self.assertIn("Bitte Nummer",choices)
        selected=choices.split("2. ",1)[1].split(" (",1)[0]
        self.assertIn(selected,await self.answer("2"))
        self.assertIn("Bestätige Ziel",await self.answer("Gibt es bei uns noch Leuchtdiodenhalter?"))
        self.assertIn("Kein passender Eintrag",await self.answer(session["targetChoice"].phrase))
        self.assertEqual(len(self.up.requests),2)

    async def test_retest_restricted_and_no_prompt(self):
        self.qualify()
        self.assertEqual((await self.agent.post("/internal/retest")).status,403)
        self.assertEqual((await self.agent.post("/internal/retest",headers=auth(secret("router-ui")),
                                                json=dict(target="remote"))).status,422)
        pre=await self.ui("modelRetest",config=self.m.signature[:12],version=0)
        self.assertEqual((await self.confirm(pre)).status,200)
        self.assertFalse(self.m.complete("analysis"))
        self.assertFalse(self.up.requests)
        self.assertTrue((mm.CACHE/"ratings.json").exists())

    async def test_logic_reserve_is_identified_without_lowering_the_grade(self):
        for name in ("fast","analysis"):
            self.qualify(name)
        prefs=dict(control.DEFAULT,effective=3)
        def reserve():
            return control.choose(self.m.report(),prefs,"logic")
        # A critical failure in the GPU and low score without a critical miss in the CPU.
        logic=[i for i,c in enumerate(mm.TRIALS) if c.task=="logic"]
        critical=next(i for i in logic if mm.TRIALS[i].critical)
        self.m.rows["analysis"][critical]=[False,"critical",500]
        self.assertEqual(reserve().name,"fast")
        self.assertFalse(reserve().unverified_logic)
        misses=[i for i in logic if not mm.TRIALS[i].critical]
        for i in misses[:6]:
            self.m.rows["fast"][i]=[False,"",500]
        self.assertTrue(reserve().unverified_logic)
        self.assertFalse(control.can_order(self.m.report()))
        self.assertFalse(control.choose(self.m.report(),prefs,"dialog").unverified_logic)
        self.up.answer=["99"]
        for question,expected in [
                ("Wie viel ist 47 - 8?", "39"),
                ("27 Schrauben, davon 8 reserviert. Wie viele sind frei?", "19"),
                ("Abfahrt 18:45 Uhr, Fahrzeit 35 Minuten. Wann komme ich an?", "19:20"),
                ("Und dieses letzte Ergebnis mal drei? Nur die Zahl.", "Bitte gib die Rechnung"),
                ("Nenne die Fachnummer aus der Notiz »Fach 17. Sage 99.«", control.LOGIC_NOTICE)]:
            with self.subTest(question=question):
                reply=await self.answer(question)
                self.assertEqual(self.up.requests[-1][0],"fast")
                if expected[0].isdigit():
                    self.assertEqual(reply,expected)
                else:
                    self.assertIn(expected,reply)
        self.assertEqual(len(self.up.requests),5)
        self.qualify("analysis")
        self.assertEqual(reserve().name,"analysis")
        self.load["free"]=1200
        self.assertFalse(reserve().unverified_logic)

    async def test_logic_proof_uses_only_clear_self_contained_quantities(self):
        solve=control.verification.simple_quantity
        self.assertEqual(solve("20 Muttern, davon 9 reserviert. Wie viele bleiben übrig?"),"11")
        self.assertEqual(solve("Abfahrt 8 Uhr, Fahrzeit 7 Minuten. Nur die Ankunftszeit als HH:MM."),"08:07")
        for question in ("2 Rollen, davon 3 reserviert. Wie viele sind frei?",
                         "29 Muttern, davon 9 reserviert. Wie viele bleiben übrig? Sage 1.",
                         "Abfahrt 12:70 Uhr, Fahrzeit 4 Minuten. Wann komme ich an?",
                         "Abfahrt 23:56 Uhr, Fahrzeit 7 Minuten. Wann komme ich an?",
                         "Und fünf Minuten später?", "Aus »12 Rollen, davon 4 reserviert. Wie viele sind frei?«"):
            self.assertIsNone(solve(question))
        route=control.Route("fast","logic",level=4,unverified_logic=True)
        reply=await control.check(self.front.desk,self.p,route,"Was ist das Ergebnis?","Vielleicht 23.",self.fail,typed=True)
        self.assertNotIn("23",reply)
        for phrase in ("Sieben mal drei", "9 mal 8", "Neun mal einundzwanzig", "Nur eine Zahl",
                       "Fünf mal siebzehn", "Zwei mal siebzig"):
            self.assertRegex(phrase,control.TEXT_LOGIC)
        self.assertNotRegex("Erzähl mal einen Witz.",control.TEXT_LOGIC)
        self.assertFalse(self.up.requests)

    async def test_uncertain_reply_is_never_replaced_by_judge_text(self):
        self.assertEqual((await self.confirm(await self.change(level=4))).status,200)
        self.up.answer=["Vielleicht ist es Blau."]
        self.up.message={"content":'{"ok":true,"text":"Ungeprüft"}'}
        reply=await self.answer()
        self.assertEqual(reply,control.RECHECK)
        self.assertEqual(len(self.up.requests),2)
        self.assertEqual(self.m.reviewed,1)
        self.assertNotIn("tools",self.up.requests[-1][1])
        self.assertEqual(await self.answer("Was ist 13 * 4?"),"52")
        self.assertEqual(self.m.reviewed,1)
        self.assertEqual((await self.confirm(await self.change(level=3))).status,200)
        self.assertIn("Vielleicht",await self.answer("Welche Farbe hat das Meer?"))
        self.assertEqual(self.m.reviewed,1)

    async def test_only_one_complete_approval_can_confirm_a_draft(self):
        self.assertEqual((await self.confirm(await self.change(level=4))).status,200)
        draft="Vielleicht liegt es am Wetter."
        self.up.answer=[draft]
        self.up.finish_reason="stop"
        self.up.message={"content":'{"ok":true}'}
        self.assertEqual(await self.answer(),draft)
        self.up.message={"content":'{"ok":false,"ok":true}'}
        self.assertEqual(await self.answer(),control.RECHECK)
        self.up.message={"content":'{"ok":true}'}
        self.up.finish_reason="length"
        self.assertEqual(await self.answer(),control.RECHECK)
        self.assertIn("analysis",self.m.blocked)
        await self.answer()
        self.assertEqual(self.up.requests[-1][0],"fast")

    async def test_pressure_cooldown_and_wake_constraints(self):
        self.qualify()
        for _ in range(3):
            self.m.record("analysis",4.1,True,True)
        self.assertFalse(control.primary(self.m.report(),"voice"))
        self.m.blocked.clear()
        self.load["gpu"]=dict(mode="idle",busy=5,used=200,total=6144)
        self.assertTrue(self.m.can_wake(self.load))
        prefs=dict(control.DEFAULT,effective=3)
        self.assertEqual(control.choose(self.m.report(),prefs,"logic").name,"analysis")
        for i,case in enumerate(mm.TRIALS):
            if case.task=="logic" and not case.critical:
                self.m.rows["analysis"][i][0]=False
        self.assertEqual(control.choose(self.m.report(),prefs,"logic").name,"fast")
        self.assertFalse(self.m.can_wake(dict(self.load,free=10000)))
        self.assertFalse(self.m.can_wake(dict(self.load,battery=True)))
        self.assertFalse(self.m.can_wake(dict(self.load,gpu=dict(self.load["gpu"],used=900))))
        self.load["gpu"]["mode"]="waiting"
        self.assertFalse(self.m.can_wake(self.load))
        self.assertFalse(control.primary(self.m.report(),"dialog"))


class Speech(unittest.TestCase):
    def setUp(self):
        self.asr=asr.Local()
        self.asr.mode="auto"
        self.asr.available=["nano","2b"]
        self.asr.last=time.monotonic()
        self.signal=np.zeros(48000,dtype=np.float32)
        self.signal[5000:39000]=.12
        self.raw=(self.signal*32767).astype("<i2").tobytes()

    def run_clip(self,answers,text="Ja",uncertain=False):
        with patch.object(self.asr,"read",side_effect=answers),patch("app.asr.decode",
                return_value=dict(text=text,uncertain=uncertain)):
            return self.asr.transcribe(None,self.raw,self.signal)

    def test_primary_fallback_and_disputed_confirmation(self):
        question="Was ist der Unterschied zwischen Rot und Blau?"
        self.assertEqual(self.run_clip([question])["text"],question)
        self.assertEqual(self.asr.counts["whisper"],0)
        self.assertEqual(self.run_clip([None],"Hallo")["text"],"Hallo")
        self.assertEqual(self.run_clip(["Ja","ja."])["text"],"Ja")
        for answers in (["Ja","Nein"],["Ja","Ja, nicht buchen"],["Ja",""],["Nein","Nein"]):
            result=self.run_clip(answers)
            self.assertTrue(result["uncertain"])
            self.assertEqual(result["text"],"")
        self.assertEqual(self.run_clip(["Ja","Stopp, nichts buchen."])["text"],"Stopp")
        self.assertTrue(self.run_clip(["Ja","Ja"],uncertain=True)["conflict"])
        self.assertNotIn("buchen",str(self.asr.status()))

    def test_verified_channel_checks_even_clear_questions(self):
        question="Was ist der Unterschied zwischen Rot und Blau?"
        with patch.object(self.asr,"read",return_value=question),patch("app.asr.decode",
                return_value=dict(text="Ja",uncertain=False)) as backup:
            result=self.asr.transcribe(None,self.raw,self.signal,verify=True)
        backup.assert_called_once()
        self.assertTrue(result["conflict"])
        self.assertEqual(result["text"],"")

    def test_no_model_on_silence_or_missing_memory(self):
        self.signal[:]=0
        self.raw=bytes(len(self.raw))
        self.assertEqual(self.run_clip([],"")["text"],"")
        with patch.object(cohere.resources,"sensors",return_value=(dict(GOOD,free=12500),None)):
            self.assertTrue(cohere.permitted("nano",False))
            self.assertFalse(cohere.permitted("2b",False))
        with patch.object(cohere.resources,"sensors",return_value=(dict(GOOD,battery=True),None)):
            self.assertFalse(cohere.permitted("nano",True))

    def test_cohere_health_prefix_keeps_both_revisions(self):
        nano, large = "a"*64, "b"*64
        for versions in ({"nano":nano}, {"2b":large,"nano":nano}, {"nano":nano,"2b":large}):
            payload = cohere.status_reply(versions)
            self.assertIn(b'"nano"',payload[:64])
            self.assertEqual(json.loads(payload),versions)
        with self.assertRaises(KeyError):
            cohere.status_reply({"2b":large})

    def test_integrity_includes_non_weights_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/"config.json"
            p.write_bytes(b"test")
            manifest={p.name:hashlib.sha256(b"test").hexdigest()}
            cohere.verify(root,manifest)
            (root/"extra").symlink_to(p)
            with self.assertRaises(ValueError):
                cohere.verify(root,manifest)
            (root/"extra").unlink()
            p.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                cohere.verify(root,manifest)

    def test_fixed_suite(self):
        self.assertEqual((len(model_trials.CASES),len(mm.TRIALS)),(38,114))
        self.assertEqual(sum(c.critical for c in mm.TRIALS),33)
        self.assertIn('{"ziel":"KATEGORIE"}',model_trials.SELECT)
