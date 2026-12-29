import json
import unittest
from types import SimpleNamespace

import test_jarvis3 as base
from app import dayplan


class ProjectLimits(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        base.Actions.setUp(self)
        self.s.update(private=False,busy=False)
        self.f.session_valid=lambda session: session is self.s and not session.get("expired")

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

    async def test_only_valid_options_survive_an_independent_increase(self):
        desk,p=self.d,self.p
        desk.automation=True
        limits=dict(calendar=4,tasks=4,plan=4,rules=4,location=4,research=4,office=2)
        desk.set_policy(p,4,limits)
        before=desk.policy.view(p)
        old=before["epoch"]
        hours=dict(dayplan.DEFAULT,start=9,warn=True,refresh=True)
        self.db.execute("INSERT INTO work_hours VALUES(?,?,?)",(p,json.dumps(hours),old))
        self.db.execute("INSERT INTO plan_refresh VALUES(?,?,?)",(p,"ready",12))
        self.db.execute("INSERT INTO risk_marks VALUES(?,?,?,?)",(p,1,"r","due"))
        self.db.execute("INSERT INTO morning VALUES(?,?,?,?,?)",(p,"08:30",0,"2026-01-02",old))
        cfg=dict(mode="auto",alerts=["weather"],precise=True,autoRoute=True,feeds=["weather"])
        desk.locations.store(p,"home",cfg)
        desk.locations.store(p,"term/test",cfg)
        self.db.execute("UPDATE locations SET epoch=epoch-1 WHERE project=? AND slot='term/test'",(p,))
        ver=desk.locations.get(p,"home")[0]
        desk.locations.requests[p,"home"]=(ver,False,0)
        desk.ops.companion.snapshots["draft"]=(p,None,0)
        limits["office"]=3
        preview=await self.preview(4,limits)
        self.assertIn("Standortoptionen bleiben erhalten",preview["preview"])
        await self.confirm(preview,"owner")
        after=desk.policy.view(p)
        self.assertEqual(after["tools"],dict(before["tools"],office=3))
        self.assertEqual(after["epoch"],old+1)
        self.assertNotIn((p,"home"),desk.locations.requests)
        self.assertNotIn("draft",desk.ops.companion.snapshots)
        new,epoch,actual=desk.locations.get(p,"home")
        self.assertNotEqual(ver,new)
        self.assertEqual((epoch,actual),(old+1,cfg))
        self.assertEqual(desk.locations.get(p,"term/test")[2]["mode"],"local")
        self.assertEqual(dayplan.settings(self.db,p),hours)
        self.assertEqual(tuple(self.db.execute("SELECT last,epoch FROM morning").fetchone()),("2026-01-02",old+1))
        self.assertEqual(self.db.execute("SELECT epoch FROM work_hours").fetchone()[0],old+1)
        for t in ("risk_marks","plan_refresh"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0],1)
        desk.set_policy(p,4,dict(limits,office=2))
        self.assertEqual(dayplan.settings(self.db,p),dayplan.DEFAULT)
        self.assertFalse(self.db.execute("SELECT 1 FROM morning").fetchone())
        desk.set_policy(p,4,limits)
        site=desk.locations.get(p,"home")[2]
        self.assertEqual(site["mode"],"local")
        self.assertFalse(site["alerts"] or site["precise"] or site["autoRoute"])

    async def test_stale_form_and_changed_privacy_reject_confirmation(self):
        before=self.d.policy.view(self.p)
        msg=await self.preview(2,{"office":3})
        self.f.sessions["second"]=dict(project=self.p,private=True)
        with self.assertRaises(ValueError):
            await self.confirm(msg,"owner")
        self.assertEqual(self.d.policy.view(self.p),before)
        self.f.sessions.pop("second")
        self.d.set_policy(self.p,2,{"cad":3})
        with self.assertRaisesRegex(ValueError,"neu laden"):
            await self.d.dispatch(self.p,self.s,dict(action="policy",level=2,tools={},epoch=before["epoch"]))
        self.assertEqual(self.d.policy.view(self.p)["tools"]["cad"],3)

    async def test_confirmation_during_session_replacement_is_rejected(self):
        original=self.d.policy.view(self.p)
        for cause in ("reset","logout","private","expired","switch","device","unchanged"):
            with self.subTest(cause=cause):
                self.p="Test-"+cause
                self.s.update(project=self.p,private=False,busy=False,expired=False)
                self.f.sessions={"sid":self.s}
                proposed=await self.preview(2,{"office":3})

                async def body():
                    if cause=="reset":
                        self.f.sessions["sid"]=dict(self.s)
                    elif cause=="logout":
                        self.f.sessions.clear()
                    elif cause=="private":
                        self.s["private"]=True
                    elif cause=="expired":
                        self.s["expired"]=True
                    elif cause=="switch":
                        self.s["project"]="Beta"
                    elif cause=="device":
                        self.f.sessions={"device":self.s}
                    return dict(project=self.p,action="confirm",token=proposed["token"],code="owner")

                req=SimpleNamespace(method="POST",json=body)
                req.clone=lambda **kwargs: req
                result=await self.d.api(req,self.s)
                if cause=="unchanged":
                    self.assertEqual(result.status,200)
                    self.assertEqual(self.d.policy.view(self.p)["tools"]["office"],3)
                else:
                    self.assertEqual(result.status,422)
                    self.assertEqual(self.d.policy.view(self.p),original)
                    self.assertNotIn("deskPending",self.s)

    def test_only_increases_at_same_stored_project_level_qualify(self):
        keep=self.d.retained_settings
        for changes in (dict(office=3),dict(memory=3),dict(rules=3),dict(research=3,files=3)):
            self.assertEqual(keep(self.p,2,changes),{"learning","locations","hours","morning"})
        self.assertFalse(keep(self.p,2,{"office":3,"cad":1}))
        self.assertFalse(keep(self.p,2,{}))
        self.d.policy.change(self.p,4,{})
        self.d.policy.maximum=2
        self.assertFalse(keep(self.p,2,{"office":3}))

    async def test_related_increases_keep_only_selected_options(self):
        d,p=self.d,self.p
        d.automation=True
        limits=dict(location=4,research=4,rules=4)
        d.set_policy(p,4,limits)
        old=d.policy.view(p)["epoch"]
        hours=dict(dayplan.DEFAULT,start=7,warn=True,refresh=False)
        self.db.execute("INSERT INTO work_hours VALUES(?,?,?)",(p,json.dumps(hours),old))
        self.db.execute("INSERT INTO morning VALUES(?,?,?,?,?)",(p,"07:30",0,"2026-01-02",old))
        cfg=dict(mode="auto",alerts=["weather"],precise=True,autoRoute=False,feeds=["weather"])
        d.locations.store(p,"home",cfg)
        limits.update(plan=3,calendar=3,mail=3,files=3)
        msg=await self.preview(4,limits)
        for group in ("Standortoptionen","Arbeitszeiten und Planoptionen","Morgenroutinen"):
            self.assertIn(group+" bleiben erhalten",msg["preview"])
        await self.confirm(msg,"owner")
        self.assertEqual(d.locations.get(p,"home")[1:],(old+1,cfg))
        self.assertEqual(dayplan.settings(self.db,p),hours)
        self.assertEqual(self.db.execute("SELECT epoch FROM work_hours").fetchone()[0],old+1)
        self.assertEqual(tuple(self.db.execute("SELECT * FROM morning").fetchone()),
                         (p,"07:30",0,"2026-01-02",old+1))

    async def test_higher_limits_cannot_activate_dormant_settings(self):
        d,p=self.d,self.p
        d.automation=True
        limits=dict(calendar=4,tasks=4,rules=4,mail=4,location=4,research=2,plan=3,files=3)
        d.set_policy(p,4,limits)
        old=d.policy.view(p)["epoch"]
        # Same epoch, but these options require a permission previously unavailable.
        hours=dict(dayplan.DEFAULT,start=7,refresh=True)
        self.db.execute("INSERT INTO work_hours VALUES(?,?,?)",(p,json.dumps(hours),old))
        self.db.execute("INSERT INTO morning VALUES(?,?,?,?,?)",(p,"07:30",1,"",old))
        cfg=dict(mode="manual",alerts=[],precise=False,autoRoute=False,feeds=["weather"])
        d.locations.store(p,"home",cfg)
        d.locations.store(p,"term/test",dict(cfg,mode="auto",alerts=["weather"],precise=True))
        msg=await self.preview(4,dict(limits,research=4,plan=4,files=4))
        self.assertIn("Morgenroutinen werden zurückgesetzt",msg["preview"])
        await self.confirm(msg,"owner")
        self.assertEqual(d.locations.get(p,"home")[1:],(old+1,cfg))
        site=d.locations.get(p,"term/test")[2]
        self.assertEqual(site["mode"],"local")
        self.assertFalse(site["alerts"] or site["precise"])
        self.assertEqual(dayplan.settings(self.db,p),dayplan.DEFAULT)
        self.assertFalse(self.db.execute("SELECT 1 FROM morning").fetchone())

    async def test_confirmation_keeps_authorized_options_and_drops_pending_requests(self):
        d,p=self.d,self.p
        d.automation=True
        limits=dict(location=4,research=4,rules=4,nodes=3,home=3)
        d.set_policy(p,4,limits)
        before=d.policy.view(p)
        hours=dict(dayplan.DEFAULT,start=7,warn=True)
        self.db.execute("INSERT INTO work_hours VALUES(?,?,?)",(p,json.dumps(hours),before["epoch"]))
        cfg=dict(mode="auto",alerts=["weather"],precise=True,autoRoute=False,feeds=["weather"])
        d.locations.store(p,"home",cfg)
        old=d.locations.get(p,"home")[0]
        d.locations.requests[p,"home"]=(old,False,0)
        await self.confirm(await self.preview(4,dict(limits,plan=3)),"owner")
        version,epoch,current=d.locations.get(p,"home")
        self.assertNotEqual(version,old)
        self.assertNotIn((p,"home"),d.locations.requests)
        self.assertEqual((dayplan.settings(self.db,p),current,epoch),(hours,cfg,before["epoch"]+1))
        self.assertEqual(d.policy.view(p)["tools"],dict(before["tools"],plan=3))

    def test_hours_from_before_plan_updates_keep_times_and_warnings(self):
        d,p=self.d,self.p
        d.automation=True
        d.set_policy(p,4,{})
        epoch=d.policy.view(p)["epoch"]
        legacy=dict(start=7,stop=16,buffer=15,weekend=False,warn=True)
        raw=json.dumps(legacy)
        self.db.execute("INSERT INTO work_hours VALUES(?,?,?)",(p,raw,epoch))
        self.db.execute("INSERT INTO risk_marks VALUES(?,?,?,?)",(p,1,"r","due"))
        expected=dict(legacy,refresh=False)
        self.assertEqual(dayplan.settings(self.db,p),expected)
        for level in (3,4):
            self.assertTrue(d.set_policy(p,4,dict(plan=level)))
            epoch+=1
            self.assertEqual(dayplan.settings(self.db,p),expected)
            self.assertEqual(tuple(self.db.execute("SELECT settings,epoch FROM work_hours").fetchone()),
                             (raw,epoch))
            self.assertEqual(self.db.execute("SELECT count(*) FROM risk_marks").fetchone()[0],1)
        for invalid in (dict(legacy,start=-1),dict(legacy,warn=1),dict(legacy,extra=True),
                        {k:v for k,v in legacy.items() if k!="warn"}):
            self.assertFalse(d.ops.companion.hours_allowed(p,json.dumps(invalid)))

    async def test_policy_preview_explains_when_the_supplied_code_is_checked(self):
        before=self.d.policy.view(self.p)
        msg=await self.preview(2,dict(office=3))
        self.assertIn("Beim Bestätigen prüft JARVIS den zuvor eingegebenen Anmeldecode.",msg["preview"])
        self.assertNotIn("Anmeldecode erneut eingeben",msg["preview"])
        with self.assertRaises(ValueError):
            await self.confirm(msg,"wrong")
        self.assertEqual(self.d.policy.view(self.p),before)
        await self.confirm(await self.preview(2,dict(office=3)),"owner")
        self.assertEqual(self.d.policy.view(self.p)["tools"]["office"],3)

    def test_invalid_refresh_flag_is_not_a_level_four_consent(self):
        d,p=self.d,self.p
        limits=dict(calendar=4,tasks=4,rules=4,plan=3)
        d.set_policy(p,4,limits)
        raw=json.dumps(dict(dayplan.DEFAULT,start=7,refresh=1))
        self.db.execute("INSERT INTO work_hours VALUES(?,?,?)",(p,raw,d.policy.view(p)["epoch"]))
        d.set_policy(p,4,dict(limits,plan=4))
        self.assertEqual(dayplan.settings(self.db,p),dayplan.DEFAULT)

    def test_stale_routines_stay_revoked_when_limits_rise(self):
        d,p=self.d,self.p
        d.set_policy(p,4,{})
        hours=dict(dayplan.DEFAULT,start=7,warn=True)
        self.db.execute("INSERT INTO work_hours VALUES(?,?,0)",(p,json.dumps(hours)))
        self.db.execute("INSERT INTO morning VALUES(?,?,?,?,0)",(p,"07:30",0,""))
        d.set_policy(p,4,dict(rules=3))
        self.assertEqual(dayplan.settings(self.db,p),dayplan.DEFAULT)
        self.assertFalse(self.db.execute("SELECT 1 FROM morning").fetchone())

    def test_comparison_respects_stored_level_and_global_stop(self):
        self.d.policy.change(self.p,4,{})
        self.d.policy.maximum=2
        self.assertFalse(self.d.policy.unchanged(self.p,2,{}))
        self.d.policy.stopped=True
        with self.assertRaises(ValueError):
            self.d.set_policy("Beta",2,{})
