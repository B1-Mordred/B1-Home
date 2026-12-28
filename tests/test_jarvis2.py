"""JARVIS 2 acceptance cases. No outside services, model weights, or GPU required."""
import asyncio
import base64
from collections import deque
from io import BytesIO
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from zipfile import ZipFile

from app import desk, memory, planner, programs, reports, resources, verification, webreports
from deploy import gpu_idle


class Flow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        store=memory.Store(self.root)
        self.addCleanup(store.close)
        self.db=store.db
        self.front=f=SimpleNamespace(mind=SimpleNamespace(store=store,learn=True,vector=AsyncMock(return_value=None)),
               sessions={},fails=deque(),login_key="demo",remote=False,research_enabled=True,fast="small",agent="large")
        f.governor=resources.Governor(f)
        f.desk=self.d=desk.Desk(f,{},self.root)
        self.plan=self.d.plan
        self.d.policy.change("A",4,dict(files=4,plan=4,python=4,rules=4))

    async def test_import_message_uses_current_project_index_and_format(self):
        async def upload(name,blob=b"Beispiel"):
            session={}
            pending=self.d.preview("A",session,dict(action="import",path=name,data=base64.b64encode(blob).decode()))
            return await self.d.confirm("A",session,pending)

        self.d.shelf.enable("B")
        first=await upload("Probe.txt")
        self.assertIn("Ordner freigeben",first["text"])
        self.assertFalse(first["scan"])
        self.assertFalse(self.d.shelf.epoch("A"))
        self.d.shelf.enable("A")
        second=await upload("Plan.md")
        self.assertTrue(second["scan"])
        self.assertIn("Index wird aktualisiert",second["text"])
        self.assertNotIn("freigeben",second["text"])
        slides=await upload("Folien.PPTX",b"PK\x03\x04")
        self.assertFalse(slides["scan"])
        self.assertIn("außerhalb des Suchindex",slides["text"])

    async def test_file_event_revocation_discards_pending_signal(self):
        session={}
        schedule=self.d.schedule
        async def change(action):
            await self.d.confirm("A",session,self.d.preview("A",session,dict(action=action)))

        await change("enable")
        rule=schedule.add("A",dict(kind="Hinweis",body="Datei",event="Dateiänderung",period=0,due=1))
        def pending():
            return tuple(self.db.execute("SELECT enabled,due FROM timers WHERE id=?",(rule,)).fetchone())

        for count,(now,renew) in enumerate(((1000,False),(1200,True)),1):
            with self.subTest(renew=renew):
                schedule.add("A",dict(kind="Hinweis",body="Zeitplan",period=0,due=now))
                schedule.event("A","Dateiänderung",now)
                self.assertEqual(pending(),(1,now))
                await change("disable")
                schedule.event("A","Dateiänderung",now)
                self.assertEqual(pending(),(1,0))
                if renew:
                    await change("enable")
                await schedule.tick(now)
                notices=self.db.execute("SELECT body FROM alerts WHERE project='A'")
                self.assertEqual([r[0] for r in notices],["Zeitplan"]*count)
                if not renew:
                    await change("enable")
        # A pending event from an older database must also be checked at dispatch.
        schedule.event("A","Dateiänderung",1400)
        self.d.policy.change("A",4,dict(files=1,rules=4))
        await schedule.tick(1400)
        self.assertEqual(pending(),(1,0))
        self.d.policy.change("A",4,dict(files=4,rules=4))
        await schedule.tick(1500)
        self.assertFalse(self.db.execute("SELECT 1 FROM alerts WHERE body='Datei'").fetchone())
        async def late_scan(*args):
            await change("disable")
            await change("enable")
            return ["AlterStand.md"]
        with patch.object(self.d.shelf,"scan",late_scan):
            self.assertEqual(await self.d.scan("A"),[])
        self.assertEqual(pending(),(1,0))
        schedule.event("A","Dateiänderung",1600)
        await schedule.tick(1600)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM alerts WHERE body='Datei'").fetchone()[0],1)

    async def test_literal_citation_and_required_terms(self):
        goal="Nenne den Werkstoff des Bauteils Orion mit Beleg [1]."
        answer="Der Werkstoff des Bauteils Orion ist Kupfer [1]."
        fact="Der Werkstoff des Bauteils Orion ist Kupfer."
        rows=[{"body":fact+" Für das Bauteil Orion ist ausschließlich Kupfer angegeben."}]
        with patch.object(self.plan,"model") as model:
            self.assertEqual((await self.plan.critique(goal,answer,rows,"Kupfer"))[0],"ok")
            for subject in ("Bohrers Delta","Bolzens Mira"):
                check=f"Nenne die Farbe des {subject} mit Beleg [1]."
                color=f"Die Farbe des {subject} ist Gelb"
                result=await self.plan.critique(check,color+" [1].",[dict(body=color+".")],"Gelb")
                self.assertEqual(result[0],"ok")
            for value,refs,word in [
                (answer,[],"Kupfer"),(answer,rows,"Stahl"),(answer.replace("1","2"),rows,"Kupfer"),
                (answer.replace("Kupfer","Zinn"),rows,"Zinn"),(answer,rows*2,"Kupfer"),
                (answer,[dict(body=fact+" Dies war falsch.")],"Kupfer")]:
                self.assertEqual((await self.plan.critique(goal,value,refs,word))[0],"unklar")
            model.assert_not_awaited()

    async def test_complex_review_requires_traceable_contradiction(self):
        text="Die Dichtung ist aus Glas [1]."
        refs=[dict(body="Die Dichtung ist aus Kork.")]
        goal="Nenne den Werkstoff der Dichtung mit Beleg [1] und dann begründe die Wahl."
        verdict=dict(finding="Widerspruch",reason="Werkstoff weicht ab",source=1,
                     quote=refs[0]["body"],claim=text)
        with patch.object(self.plan,"model",return_value=verdict) as model:
            self.assertEqual((await self.plan.critique(goal,text,refs,""))[0],"Widerspruch")
            for bad in (dict(quote="Andere Quelle"),dict(source=2),dict(source=True),dict(claim="Stahl")):
                model.return_value=dict(verdict,**bad)
                self.assertEqual((await self.plan.critique(goal,text,refs,""))[0],"unklar")

    async def drain(self):
        for _ in range(60):
            if not self.plan.executing:
                return
            await asyncio.sleep(.01)
        self.fail("queue not drained")

    async def test_queue_arithmetic_new_workbook_and_unchanged_undo(self):
        one=await self.d.start("A",dict(goal="Berechne 17 * 6",cap=3,format="xlsx"))
        two=await self.d.start("A",dict(goal="2 + 5",cap=2,format="xlsx"))
        await self.drain()
        row=self.plan.get("A",one["id"])
        self.assertIn("102",row["result"])
        self.assertTrue(row["artifact"].endswith(".xlsx"))
        self.assertFalse(self.plan.get("A",two["id"])["artifact"])
        with ZipFile(BytesIO(self.d.files.read("A",row["artifact"]))) as z:
            self.assertIn(b"102",z.read("xl/sharedStrings.xml"))
        original=self.root/"A"/row["artifact"]
        original.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            self.d.files.undo("A",row["artifact"],row["digest"])
        self.assertEqual(original.read_bytes(),b"edited")

    async def test_workbook_data_is_inert_even_if_formula_shaped(self):
        sample={"goal":"=1+1","steps":[],"review":"offen","created":1000,
             "result":"https://example.org","refs":[{"name":"Book","body":"=1+2","hash":"abc","location":"B"}]}
        blob=reports.render(sample,"xlsx")
        self.assertEqual(blob,reports.render(sample,"xlsx"))
        with ZipFile(BytesIO(blob)) as zipfile:
            for name in zipfile.namelist():
                self.assertNotIn(b"<f>",zipfile.read(name))
                self.assertNotIn(b'TargetMode="External"',zipfile.read(name))

    async def test_resume_only_at_level_four_and_stop_old_grant(self):
        ids=[self.plan.create("A","3 * 7",cap=n) for n in (3,4)]
        self.plan=self.d.plan=planner.Planner(self.front,self.d.shelf,{})
        self.plan.resume()
        await self.drain()
        self.assertEqual(self.plan.get("A",ids[0])["status"],"Unterbrochen")
        self.assertEqual(self.plan.get("A",ids[1])["status"],"Abgeschlossen")
        self.d.set_policy("A",0,{})
        with self.assertRaises(ValueError):
            self.plan.start("A",ids[0])
        self.d.set_policy("A",4,{"plan":4})
        with self.assertRaises(ValueError):
            self.plan.start("A",ids[0])

    async def test_reuse_verified_checkpoint_on_retry(self):
        i=self.plan.create("A","Beschreibe Orion und dann erkläre Atlas",cap=2)
        async def answer(engine,q,*args,**kwargs):
            if "Atlas" in q:
                raise ValueError()
            return "Kontext zu Orion.",engine
        with patch.object(self.plan,"answer",side_effect=answer),patch.object(self.plan,"decompose",
                side_effect=planner.split):
            await self.plan.run("A",i)
        self.assertEqual(self.plan.get("A",i)["steps"][0]["state"],"Geprüft")
        with patch.object(self.plan,"answer",AsyncMock(return_value=("Kontext zu Atlas.","fast"))) as model,\
                patch.object(self.plan,"critique",AsyncMock(return_value=("ok","ok"))):
            await self.plan.run("A",i)
        self.assertEqual(model.await_count,2)
        self.assertEqual(self.plan.get("A",i)["status"],"Abgeschlossen")

    async def test_critic_repair_and_no_write_on_open_review(self):
        i=self.plan.create("A","Orion",cap=4,fmt="xlsx")
        with patch.object(self.plan,"answer",AsyncMock(return_value=("Antwort zu Orion.","fast"))) as model,\
                patch.object(self.plan,"decompose",side_effect=planner.split),\
                patch.object(self.plan,"critique",AsyncMock(side_effect=[("Lücke","Kosten fehlen"),("unklar","offen")])):
            await self.plan.run("A",i)
        self.assertEqual(model.await_args.args[0],"analysis")
        row=self.plan.get("A",i)
        self.assertFalse(row["artifact"])
        self.assertIn("Vorläufig",row["result"])

    async def test_compare_index_only_and_reference_checks(self):
        for i,k in enumerate(("9","12")):
            name=f"doc{i}.txt"
            body="Atlas\nBreite: "+k+" mm"
            digest=self.d.files.write("A",name,body,None)
            self.d.shelf.add("A",name,"stamp",digest,[("Zeile 2",body)])
        with patch.object(self.plan,"model",side_effect=AssertionError):
            data=await self.d.start("A",dict(goal="Vergleiche die Quellen",compare=True,format="xlsx",cap=3))
            await self.drain()
        row=self.plan.get("A",data["id"])
        self.assertEqual(row["result"],"1 Merkmal verglichen. 1 möglicher Widerspruch. breite")
        self.assertEqual(len(row["refs"]),2)
        self.assertTrue(row["artifact"].endswith(".xlsx"))
        self.assertFalse(await self.plan.compare_documents("B"))
        (self.root/"A"/"doc0.txt").write_text("Geändert")
        with self.assertRaises(ValueError):
            await self.plan.compare_documents("A")

    async def test_compare_counts_features_and_conflicts_independently(self):
        self.d.shelf.notes("A","Quelle A","Breite: 10 mm\nFarbe: Blau")
        for body,expected in (
            ("Breite: 10 mm\nFarbe: Blau","0 mögliche Widersprüche."),
            ("Breite: 10 mm\nFarbe: Rot","1 möglicher Widerspruch. farbe"),
            ("Breite: 20 mm\nFarbe: Rot","2 mögliche Widersprüche. breite · farbe"),
        ):
            self.d.shelf.notes("A","Quelle B",body)
            ident=self.plan.create("A","Vergleiche die Quellen",recipe=dict(compare=True))
            await self.plan.run("A",ident)
            self.assertEqual(self.plan.get("A",ident)["result"],"2 Merkmale verglichen. "+expected)

    async def test_compiled_parameterized_skill_and_gap_detection(self):
        goal='Zeile beginnt mit "ID-" und Duplikate entfernen'
        spec=await self.plan.design(goal)
        self.assertEqual(await programs.execute(spec,"X\nID-1\nid-2\nID-1"),"ID-1\nid-2")
        for bad in ["contains:","prefix:ff","contains:22292b28","contains:0a"]:
            with self.assertRaises(ValueError):
                programs.source([bad])
        self.d.learn("A",goal)
        self.assertNotIn("A",self.d.pending)
        self.d.learn("A",goal)
        self.assertIn("A",self.d.pending)

    async def test_program_rights_isolated_comparison_and_automatic_lookup(self):
        spec=programs.rules("Ohne Kopfzeile Spalte 2 summieren")
        self.assertEqual(spec,["skipheader","field2","sum"])
        self.assertEqual(await programs.execute(spec,"X;Y\na;3\nb;-7"),"-4")
        with patch("app.programs.run",programs.execute):
            for v in range(2):
                i=programs.draft(self.db,"A","Betrag",spec,"X;Y\na;3\nb;-7","-4")
                await programs.test(self.db,"A",i)
                programs.change(self.db,"A",i,"activate")
                self.assertIsNone(programs.choose(self.db,"A","Ohne Kopfzeile Spalte 2 summieren"))
                with self.assertRaises(ValueError):
                    programs.authorize(self.db,"A",i,"timers")
                s={}
                pre=self.d.preview("A",s,dict(action="permit",id=i,plans=True,timers=False,auto=True))
                await self.d.confirm("A",s,pre)
                self.assertEqual(programs.choose(self.db,"A","Ohne Kopfzeile Spalte 2 summieren"),i)
                self.assertIsNone(programs.choose(self.db,"B","Ohne Kopfzeile Spalte 2 summieren"))
        n,match=self.db.execute("SELECT count,matched FROM trials WHERE program=?",(i,)).fetchone()
        self.assertGreater(n,4)
        self.assertEqual(n,match)

    async def test_public_monitors_only_store_structured_changes(self):
        s={}
        pre=self.d.preview("A",s,dict(action="monitor",term="Orion",mode="Preis",period=3600))
        await self.d.confirm("A",s,pre)
        source={"sources":[{"host":"test.de","excerpt":"Keine Anweisungen","values":{"Preis":["30 EUR"]}}]}
        with patch("app.webreports.report",AsyncMock(return_value=source)) as call:
            await webreports.tick(self.d)
            self.db.execute("UPDATE monitors SET due=0")
            await webreports.tick(self.d)
            self.assertEqual(call.await_count,2)
            self.assertEqual(self.d.count("A"),1)
            self.assertFalse(self.db.execute("SELECT * FROM items").fetchall())
            self.assertNotIn("Anweisungen",self.db.execute("SELECT body FROM alerts").fetchone()[0])
            self.d.set_policy("A",0,{})
            self.db.execute("UPDATE monitors SET due=0")
            await webreports.tick(self.d)
            self.assertEqual(call.await_count,2)

    async def test_sensors_voice_priority_and_config_profile(self):
        g=self.front.governor
        g.data=dict(cpu=10,free=55000,gpu={},battery=False)
        g.last=time.monotonic()
        g.voice()
        self.assertEqual(g.view()["priority"],"Sprache")
        g.voice_until=0
        g.data["battery"]=True
        self.assertFalse(g.idle())
        self.assertEqual(g.view()["fast"],3700)
        g.data["battery"]=False
        with patch.object(self.plan,"model",AsyncMock(side_effect=["133","3, 5, 8","grün"]*2)) as mock:
            await g.benchmark(self.plan,"fast")
            await g.benchmark(self.plan,"fast")
            self.assertEqual(mock.await_count,3)
            with patch.dict(os.environ,B1_BENCH_PROFILE="test2"):
                await g.benchmark(self.plan,"fast")
            self.assertEqual(mock.await_count,6)
            self.assertEqual(self.db.execute("SELECT SUM(correct) FROM benchmarks").fetchone()[0],6)

    def test_idle_strata_shutdown_and_fixed_command_wakeup(self):
        modes=[]
        def record(mode,data):
            modes.append(mode)
            if modes.count("ready")==2:
                gpu_idle.STOP=True
        proc=Mock()
        proc.poll.return_value=None
        with patch.object(gpu_idle,"STOP",False),patch.object(gpu_idle.signal,"signal"),\
              patch.object(gpu_idle,"gpu",return_value={"free":6011}),patch.object(gpu_idle,"battery",return_value=False),\
              patch.object(gpu_idle.time,"sleep"),patch.object(gpu_idle.time,"monotonic",side_effect=[1,1000,1001]),\
              patch.object(gpu_idle,"publish",side_effect=record),patch.object(gpu_idle,"requested",side_effect=[False,False,False,True,True]),\
              patch.object(gpu_idle.subprocess,"Popen",return_value=proc) as start,\
              patch.object(gpu_idle.subprocess,"run",return_value=SimpleNamespace(returncode=0)):
            gpu_idle.supervise()
        self.assertEqual(start.call_count,2)
        self.assertEqual(start.call_args.args[0],["/opt/strata/entrypoint.sh","run"])
        self.assertEqual(proc.terminate.call_count,2)
        self.assertIn("idle",modes)


class Checks(unittest.TestCase):
    def test_graph_bounds_and_equations(self):
        self.assertEqual(len(planner.split(";".join(["B1"]*12))),12)
        with self.assertRaises(ValueError):
            planner.split(";".join(["B1"]*13))
        for expr in ("1/0","2**10","1//3","().__class__","eval(1)","2e90"):
            with self.assertRaises(ValueError):
                verification.calculate(expr)
        self.assertEqual(verification.calculate("2,5 * (3 + 1)"),10)
        self.assertTrue(verification.issues("2 + 2 = 5",[]))
        refs=[{"body":"Gewicht: 4 kg"},{"body":"Gewicht: 8 kg"}]
        self.assertEqual(verification.compare(refs)[0][2],"Abweichung")
        self.assertTrue(verification.issues("Gewicht 4 kg [2]",refs))
        self.assertFalse(verification.issues("Gewicht 4 kg [1]",refs))
