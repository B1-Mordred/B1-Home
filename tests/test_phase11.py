"""Owner boundary and all-or-nothing publication for Phase 11."""
import asyncio
from copy import deepcopy
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis3 as base
from app import assembly, authority, bridge, flows, forge, interaction, workspace

PLATE={"parts":[{"shape":"box","size":[80,60,8],"holes":[{"diameter":5,"count":4,"radius":18}]}]}
ORDER={"mode":"organize","by":"type","target":"Ablage"}
CAD={"mode":"cad","name":"Flansch","spec":PLATE,"formats":["json","docx","step"]}
SAMPLE = {"parts": [
    dict(name="Grundplatte", shape="box", size=[90, 80, 6],
         holes=[dict(diameter=6, radius=29, count=4, angle=45)],
         cuts=[dict(shape="box", size=[12, 10, 9], at=[0, 0, -1])]),
    dict(name="Klemmring", shape="cylinder", diameter=40, height=20, at=[0, 0, 6],
         holes=[dict(diameter=30)]),
]}
GENERAL = ("Analysiere die CAD-Konstruktion. Ändere die Bohrungen der Grundplatte auf 6,5 mm "
           "und erstelle eine technische Dokumentation mit Stückliste.")
PRECISE = ("Verändere ausschließlich die vier Bohrdurchmesser in der Grundplatte von 6 auf 6,5 mm. "
           "Übernimm alle Teile, ihre Koordinaten und sämtliche Ausschnitte unverändert. "
           "Liefere den CAD-Schritt mit den Formaten json, step, xlsx und docx.")


class Workflow(unittest.IsolatedAsyncioTestCase):
    ask=base.Actions.ask
    grant=base.Actions.grant
    act=base.Actions.act
    confirm=base.Actions.confirm
    undo_id=base.Actions.undo_id

    def setUp(self):
        base.Actions.setUp(self)
        self.files=self.d.files
        self.d.writes=self.d.automation=True

    def save(self,path,body="Text"):
        self.files._commit(self.p,path,body.encode(),None)

    def ls(self):
        return list(self.files.files(self.p))

    async def test_sheet_formula_detected_before_approval_even_on_other_sheet(self):
        import io
        import xlsxwriter
        from app import worker11

        async def inspect(job):
            self.assertEqual(job["mode"],"checkWorkbook")
            return worker11.work(job,self.root)

        with patch.object(flows,"worker",side_effect=inspect):
            for formula in (True,False):
                name = "Formel.xlsx" if formula else "Werte.xlsx"
                raw=io.BytesIO()
                with xlsxwriter.Workbook(raw,{"in_memory":True}) as book:
                    for label in ("Stamm","Daten"):
                        sheet=book.add_worksheet(label)
                        sheet.write_column("B1",[16,15])
                        if formula and label=="Stamm":
                            sheet.write_formula("B3","=SUM(B1:B2)")
                        else:
                            sheet.write_number("B3",31)
                self.files._commit(self.p,name,raw.getvalue(),None)
                steps=[dict(mode="office",path=name,name="Ausgabe",pdf=True,
                            changes=[dict(sheet="Daten",cell="B1",value=-2.5),dict(sheet="Daten",cell="B2",value=20)])]
                if formula:
                    with self.assertRaisesRegex(flows.SuggestionError,"Formeln.*festen Werten"):
                        await self.ask("flow",steps=steps)
                    self.assertNotIn("deskPending",self.s)
                else:
                    preview=await self.ask("flow",steps=steps)
                    self.assertIn("Ausgabe.xlsx",preview["preview"])
                    self.assertIn("Ausgabe.pdf",preview["preview"])
                self.assertEqual(self.files.read(self.p,name),raw.getvalue())
                self.assertFalse(any(f.startswith("Ergebnisse/") for f in self.ls()))

    async def test_sort_collision_confirm_revert(self):
        for path in ["A/a.md","B/a.md","Ergebnisse/f.md"]:
            self.save(path,path)
        r=await self.ask("flow",steps=[ORDER])
        self.assertIn("A/a.md → Ablage/Texte/a.md",r["preview"])
        self.assertEqual(len(self.ls()),3)
        await self.confirm(r)
        self.assertEqual(len({x for x in self.ls() if x.startswith("Ablage/")}),2)
        with self.assertRaises(ValueError):
            await self.confirm(r)
        await self.act("revert",id=self.undo_id("flow"))
        self.assertEqual(self.ls(),["A/a.md","B/a.md","Ergebnisse/f.md"])
        self.assertEqual(self.files.read(self.p,"B/a.md"),b"B/a.md")

    async def test_large_tree_organize_in_bounded_batches(self):
        for i in range(515):
            self.save(f"Ordner{i%8}/Projekt/Datei{i:04}.md")
        self.grant(3)
        await self.ask("flow",steps=[dict(ORDER,limit=500)],auto=True,cap=3)
        self.assertEqual(sum(p.startswith("Ablage/") for p in self.ls()),500)
        await self.ask("flow",steps=[ORDER],auto=True,cap=3)
        self.assertEqual(sum(p.startswith("Ablage/") for p in self.ls()),515)
        await self.act("revert",id=self.undo_id("flow"))
        await self.act("revert",id=self.undo_id("flow"))
        self.assertEqual(sum(p.startswith("Ordner") for p in self.ls()),515)

    async def test_source_change_and_conflict_abort_whole_batch(self):
        self.save("A.md")
        self.save("B.md")
        r=await self.ask("flow",steps=[ORDER])
        self.files._commit(self.p,"B.md",b"new",workspace.digest(b"Text"))
        with self.assertRaises(ValueError):
            await self.confirm(r)
        self.assertEqual(self.ls(),["A.md","B.md"])
        await self.act("flow",steps=[ORDER])
        self.save("B.md","newer")
        with self.assertRaises(ValueError):
            await self.act("revert",id=self.undo_id("flow"))
        self.assertEqual(self.ls(),["Ablage/Texte/A.md","Ablage/Texte/B.md","B.md"])

    async def test_rollback_on_write_error(self):
        self.save("A.md")
        self.save("B.md")
        move=self.files.move
        def fail(p,path,*args):
            if path=="B.md":
                raise OSError()
            move(p,path,*args)
        with patch.object(self.files,"move",side_effect=fail),self.assertRaises(OSError):
            await self.act("flow",steps=[ORDER])
        self.assertEqual(self.ls(),["A.md","B.md"])

    async def test_caps_auto_one_shot(self):
        self.save("A.md")
        self.grant(1)
        self.assertTrue((await self.ask("suggest",goal="Sortiere nach Monaten"))["steps"])
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[ORDER],cap=4)
        self.grant(3)
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[CAD],cap=4,auto=True)
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[ORDER],cap=2,auto=True)
        self.d.automation=False
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[ORDER],cap=4,auto=True)
        self.d.automation=True
        await self.ask("flow",steps=[ORDER],auto=True,cap=3)
        self.assertEqual(self.ls(),["Ablage/Texte/A.md"])
        self.d.set_policy(self.p,4,{k:4 if k!="office" else 1 for k in authority.TOOLS})
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[CAD],cap=4,auto=True)

    async def test_goal_measurement_reuse_and_undo(self):
        self.save("Grundplatte.json",json.dumps(PLATE))
        self.grant(4)
        r=await self.ask("suggest",goal="Grundplatte.json Bohrungen auf 6 mm mit Dokumentation und Stückliste")
        job=r["steps"][0]
        self.assertEqual(len(job["spec"]["parts"][0]["holes"]),4)
        self.assertEqual(job["spec"]["parts"][0]["holes"][0]["diameter"],6)
        async def fake(job):
            return dict(report="4 Bohrungen",outputs={f:flows.encode(b"output") for f in job["formats"]})
        async def doc(_,data):
            self.assertEqual(json.loads(data)["body"],"Maße · 4 Bohrungen")
            return dict(extension="docx",data=flows.encode(b"doc"))
        with patch.object(flows,"worker",fake),patch.object(flows.shelf,"application",doc):
            out=await self.ask("flow",cap=4,auto=True,steps=[job,dict(mode="document",format="docx",
                                    body="Maße · {{bericht}}",name="Protokoll")])
        self.assertIn(out["modelPath"], self.ls())
        self.assertRegex(out["modelPath"], r"^Ergebnisse/Ausgabe\.(json|step|fcstd|scad|stl)$")
        self.assertIn("Ergebnisse/Protokoll.docx",self.ls())
        self.assertIn("Ergebnisse/Ausgabe.xlsx",self.ls())
        await self.act("revert",id=self.undo_id("flow"))
        self.assertEqual(self.ls(),["Grundplatte.json"])

    async def test_halt_during_render(self):
        self.grant(4)
        ready=asyncio.Event()
        async def pause(job):
            ready.set()
            await asyncio.sleep(10)
        with patch.object(flows,"worker",pause):
            task=asyncio.create_task(self.ask("flow",steps=[CAD],cap=4,auto=True))
            await asyncio.wait_for(ready.wait(),3)
            await self.d.dispatch(self.p,self.s,dict(action="halt"))
            with self.assertRaises(ValueError):
                await task
        self.assertEqual(self.ls(),[])

    async def test_multi_code_requires_consent_passing_tests_and_base(self):
        self.d.python=True
        self.save("src/calc.py","A=1\n")
        draft=await self.ask("delegate",paths=["src/calc.py","tests/test_calc.py"],goal="Ergänze Tests")
        self.assertEqual(draft["source"]["src/calc.py"],"A=1\n")
        step=draft["step"]
        step.update(apply=True,changes={"src/calc.py":"A=2\n","tests/test_calc.py":"pass\n"})
        self.grant(4)
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[step],auto=True,cap=4)
        with self.assertRaises(ValueError):
            await self.act("flow",steps=[step])
        with patch.object(flows,"worker",return_value=dict(outputs={},report="FAIL")):
            r=await self.confirm(await self.ask("flow",steps=[step]),"owner")
        self.assertTrue(r["failed"])
        self.assertEqual(self.ls(),["src/calc.py"])
        with patch.object(flows,"worker",return_value=dict(outputs=dict(patch="YQ==",bundle="Yg=="),report="OK")):
            r=await self.ask("flow",steps=[step])
            self.assertIn("+A=2",r["preview"])
            self.assertTrue(r["sensitive"])
            await self.confirm(r,"owner")
        self.assertIn("tests/test_calc.py",self.ls())
        self.assertEqual(self.files.read(self.p,"src/calc.py"),b"A=2\n")
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[dict(step,name="Other")])
        i=self.undo_id("flow")
        self.assertTrue(next(r for r in self.d.ops.history(self.p) if r["id"]==i)["publishable"])
        u,_=self.d.ops.undo_data(self.p,i)
        with patch.object(self.d,"github",return_value=dict(text="different")),self.assertRaises(ValueError):
            await flows.propose_pr(self.d,self.p,u)
        with patch.object(self.d,"github",return_value=dict(text="A=1\n",sha="f"*40)):
            req,_=await flows.propose_pr(self.d,self.p,u)
        self.assertEqual(len(req["changes"]),2)
        self.assertIsNone(req["changes"][1]["expected"])
        await self.confirm(await self.ask("revert",id=i),"owner")
        self.assertEqual(self.ls(),["src/calc.py"])
        self.assertEqual(self.files.read(self.p,"src/calc.py"),b"A=1\n")

    async def test_github_creates_draft_on_separate_ref_only_if_base_matches(self):
        msg=dict(op="multi",branch="b1-home/"+"a"*24,changes=[
            dict(path="src/x.py",expected="b"*40,body="n=1"),
            dict(path="tests/test_x.py",expected=None,body="pass")])
        api=[{"object":{"sha":"a"*40}},{"tree":{"sha":"f"*40}},{"truncated":False,"tree":[
            dict(path="src/x.py",type="blob",mode="100644",sha="b"*40)]},{"sha":"c"*40},
            {"sha":"d"*40},{"object":{"sha":"d"*40}},{"number":9}]
        with patch.object(forge,"request",side_effect=api) as mock:
            res=await forge.git(None,"org/project","main",msg)
            self.assertTrue(res["text"].endswith("/pull/9"))
            self.assertTrue(mock.call_args.args[-1]["draft"])
            self.assertEqual(mock.call_args_list[-2].args[-1]["ref"],"refs/heads/"+msg["branch"])
        msg["changes"][0]["expected"]=None
        with patch.object(forge,"request",side_effect=api) as mock:
            with self.assertRaises(ValueError):
                await forge.git(None,"org/project","main",msg)
            self.assertEqual(mock.call_count,3)

    async def test_result_is_bound_to_original_selection_and_project(self):
        self.save("src/a.py","a=1\n")
        selection=dict(paths=["src/a.py","tests/test_a.py"],goal="Mit Tests",name="Aenderung",
                       base=flows.fingerprint({"src/a.py":"a=1\n"}))
        request=await self.ask("host",verb="code",service="editor",selection=selection)
        self.assertIn("src/a.py",request["preview"])
        receipt=await self.confirm(request,"owner")
        i=receipt["text"].split()[-1]
        bridge.claim(self.db,i,True)
        response=json.dumps({"src/a.py":"a=2\n","tests/test_a.py":"# example\n"}).encode()
        bridge.finish(self.db,i,"ok",response)
        result=self.d.ops.state(self.p)["results"][0]
        self.assertTrue(result["tracked"])
        loaded=(await self.ask("acceptCode",id=result["id"]))["step"]
        self.assertEqual(loaded["changes"]["src/a.py"],"a=2\n")
        self.assertFalse(loaded["apply"])
        self.assertEqual(self.files.read(self.p,"src/a.py"),b"a=1\n")
        self.files._commit(self.p,"src/a.py",b"a=3\n",workspace.digest(b"a=1\n"))
        with self.assertRaises(ValueError):
            await self.ask("acceptCode",id=result["id"])
        with self.assertRaises(ValueError):
            await self.ask("host",verb="code",service="editor",selection=selection)

    async def test_local_model_can_only_propose_limited_steps(self):
        model=AsyncMock()
        self.grant(1)
        with patch.object(self.d.plan,"model",model):
            model.return_value={"steps":[dict(mode="cad",spec=PLATE,formats=["step","docx"])]}
            r=await self.ask("suggest",goal="Konstruktion entwerfen",name="Skizze",model=True)
            self.assertEqual(r["steps"][0]["name"],"Skizze")
            self.assertNotIn("deskPending",self.s)
            self.assertEqual(self.ls(),[])
            for bad in (dict(mode="host",verb="linux"),dict(mode="organize",by="year"),
                    dict(mode="document",body="test",format="docx",auto=True),
                    dict(mode="office",path="abc.docx",changes=[])):
                model.return_value={"steps":[bad]}
                with self.assertRaises(ValueError):
                    await self.ask("suggest",goal="Erstelle eine Datei",model=True)

    async def test_bore_edit_changes_only_requested_diameters_in_both_planning_modes(self):
        source = json.dumps(SAMPLE)
        path = "Aufnahme.json"
        self.save(path, source)
        expected = assembly.normalize(SAMPLE)
        holes = expected["parts"][0]["holes"]
        self.assertEqual(len(holes), 4)
        for hole in holes:
            hole["diameter"] = 6.5
        reordered = deepcopy(expected)
        reordered["parts"][0]["holes"].reverse()
        with patch.object(self.d.plan, "model", new_callable=AsyncMock) as model:
            for goal in (GENERAL, PRECISE):
                for answer in (None, {}, {"spec": reordered}):
                    with self.subTest(goal=goal, response=answer is not None, complete=bool(answer)):
                        if answer is not None:
                            model.return_value = {"steps": [dict(mode="cad", formats=["step"], **answer)]}
                        result = await self.ask("suggest", goal=goal, path=path, model=answer is not None)
                        step, = result["steps"]
                        self.assertEqual(step["spec"], expected)
                        self.assertTrue({"step", "xlsx", "docx"} <= set(step["formats"]))
                        self.assertIn("pdf" if goal == GENERAL else "json", step["formats"])
                        self.assertEqual(step["sourceSha"], workspace.digest(source.encode()))
            self.assertEqual(model.await_count, 4)
            for call in model.await_args_list:
                self.assertEqual(call.args[0], "analysis")
                self.assertEqual(set(json.loads(call.args[2])), {"goal", "extension"})
                self.assertEqual(call.kwargs["schema"]["properties"]["steps"]["maxItems"], 8)
        self.assertEqual(self.files.read(self.p, path), source.encode())
        self.assertEqual(self.ls(), [path])
        self.assertNotIn("deskPending", self.s)

    async def test_reject_model_drift_including_repositioned_holes_cuts_and_ring(self):
        source = deepcopy(SAMPLE)
        source["parts"][0]["add"] = [dict(shape="box", size=[4, 4, 2], at=[31, 0, 6])]
        path = "Probe.scad"
        raw = assembly.scad(assembly.normalize(source))
        self.save(path, raw)
        source["parts"][0]["holes"][0]["diameter"] = 6.5
        with patch.object(self.d.plan, "model", new_callable=AsyncMock) as model:
            for index, field, value in (
                (0, "holes", [dict(diameter=6.5, radius=29, count=4, angle=0)]),
                (0, "holes", [dict(diameter=6, radius=29, count=4, angle=45)]),
                (0, "cuts", []), (0, "add", []), (0, "size", [90, 80, 7]),
                (1, "at", [0, 0, 5]), (1, "rotate", [0, 0, 90]), (1, "diameter", 39),
                (1, "holes", [dict(diameter=6.5)]), (1, "name", "Falscher Ring"), (1, None, None),
            ):
                with self.subTest(index=index, field=field, value=value):
                    spec = deepcopy(source)
                    if field:
                        spec["parts"][index][field] = value
                    else:
                        spec["parts"].pop()
                    model.return_value = {"steps": [dict(mode="cad", spec=spec, formats=["json", "xlsx"])]}
                    with self.assertRaisesRegex(flows.SuggestionError, "weicht"):
                        await self.ask("suggest", goal=GENERAL, path=path, model=True)
                    self.assertNotIn("deskPending", self.s)
        self.assertEqual(self.files.read(self.p, path), raw.encode())
        self.assertEqual(self.ls(), [path])

    async def test_exact_part_target_and_folder_do_not_affect_other_parts_or_move_files(self):
        path = "Ordner/Teil.json"
        source = {"parts": [dict(PLATE["parts"][0], name=name) for name in ("Grundplatte", "Platte")]}
        self.save(path, json.dumps(source))
        for target in ("Platte", "Grundplatte"):
            result = await self.ask("suggest", goal=f"{path} Bohrungen der {target} auf 6 mm ändern")
            step, = result["steps"]
            self.assertEqual(step["mode"], "cad")
            for part in step["spec"]["parts"]:
                self.assertEqual({h["diameter"] for h in part["holes"]}, {6 if part["name"] == target else 5})
        for goal in ("Bohrungen der Rückplatte auf 6 mm", "Bohrungen auf 6 mm",
                     "Bohrung der Platte auf 6 mm", "Einen Bohrdurchmesser der Platte auf 6 mm",
                     "Zwei Bohrungen der Platte auf 6 mm", "Bohrungen der Platte von 7 auf 6 mm",
                     "Bohrungen der Platte auf 6 mm und der Grundplatte auf 8 mm"):
            with self.subTest(goal=goal), self.assertRaises(flows.SuggestionError):
                await self.ask("suggest", goal=goal, path=path)
        self.assertEqual(self.ls(), [path])

    async def test_cad_source_change_during_proposal_or_before_preview_requires_new_proposal(self):
        path = "Quelle.json"
        raw = json.dumps(SAMPLE).encode()
        self.save(path, raw.decode())
        draft = await self.ask("suggest", goal=GENERAL, path=path)

        async def change(*args, **kwargs):
            self.files._commit(self.p, path, json.dumps(PLATE).encode(), workspace.digest(raw))
            return {"steps": [dict(mode="cad", formats=["step"])]}

        with patch.object(self.d.plan, "model", side_effect=change), self.assertRaisesRegex(
                flows.SuggestionError, "Quelle wurde geändert"):
            await self.ask("suggest", goal=GENERAL, path=path, model=True)
        with self.assertRaisesRegex(flows.SuggestionError, "Quelle wurde geändert"):
            await self.ask("flow", steps=draft["steps"])
        self.assertNotIn("deskPending", self.s)
        self.assertEqual(json.loads(self.files.read(self.p, path)), PLATE)

    async def test_diameter_suggestion_cannot_skip_office_permission_or_add_other_steps(self):
        self.save("Probe.json", json.dumps(SAMPLE))
        cad = dict(mode="cad", formats=["step"])
        with patch.object(self.d.plan, "model", new_callable=AsyncMock) as model:
            for rows in ([cad, cad], [dict(mode="document", format="docx", body="Text")],
                         [dict(cad, sourceSha="a"*64)], [dict(cad, formats=[])], [dict(cad, spec=None)]):
                model.return_value = {"steps": rows}
                with self.assertRaises(flows.SuggestionError):
                    await self.ask("suggest", goal=GENERAL, path="Probe.json", model=True)
            self.d.set_policy(self.p, 2, {"office": 0})
            model.return_value = {"steps": [cad]}
            with self.assertRaises(ValueError):
                await self.ask("suggest", goal=GENERAL, path="Probe.json", model=True)
        self.assertNotIn("deskPending", self.s)
        self.assertEqual(self.ls(), ["Probe.json"])

    async def test_sort_moves_supply_no_report_but_a_form_does(self):
        self.save("Ordner/Text.md")
        self.save("Formular.html","<h1>Test</h1>")
        order=dict(ORDER,folder="Ordner",target="MeinManuellesZiel")
        report=dict(mode="document",format="docx",body="{{bericht}}",name="Bericht")
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[order,report])
        custom=await self.ask("flow",steps=[order,dict(report,body="Text zur Sortierung")])
        self.assertIn("MeinManuellesZiel/Texte/Text.md",custom["preview"])
        self.assertIn("Text zur Sortierung",custom["preview"])
        page=dict(mode="interactive",path="Formular.html",events=[],name="Seite")
        with_form=await self.ask("flow",steps=[page,order,report])
        self.assertIn("{{bericht}}",with_form["preview"])
        self.assertEqual(self.ls(),["Formular.html","Ordner/Text.md"])

    async def test_form_desktop_document_pipeline(self):
        self.save("Formular.html","<h1>Test</h1>")
        self.save("Werte.md","Eintrag")
        page=dict(mode="interactive",path="Formular.html",events=[dict(op="expect",target="Test")],name="Web")
        virtual=dict(mode="virtual",path="Werte.md",field="notes",name="Notiz",events=[dict(op="focus",window="notes")])
        doc=dict(mode="document",format="docx",body="Hinweis · {{bericht}}",name="Notizen")
        async def service(op,data):
            if op=="interact":
                self.assertEqual(json.loads(data)["url"],"https://offline.invalid/")
                return {"text":"Test"}
            if op=="flow":
                self.assertEqual(json.loads(data)["mode"],"desktop")
                return {"texts":{"notes":"Ausgabe"}}
            self.assertEqual(json.loads(data)["body"],"Hinweis · Ausgabe")
            return dict(extension="docx",data=flows.encode(b"doc"))
        with patch.object(flows.shelf,"application",service):
            await self.act("flow",steps=[page,virtual,doc])
        self.assertEqual(self.files.read(self.p,"Ergebnisse/Notiz.txt"),b"Ausgabe")
        self.assertEqual(self.files.read(self.p,"Ergebnisse/Notizen.docx"),b"doc")
        await self.act("revert",id=self.undo_id("flow"))
        self.assertEqual(self.ls(),["Formular.html","Werte.md"])
        with self.assertRaises(ValueError):
            await self.ask("flow",steps=[dict(page,url="https://invalid.invalid")])

    def test_scoped_host_and_input(self):
        with patch.dict(os.environ,B1_DOCKER_EXTRA="fast,container.archive",B1_USER_UNITS="local.service",
                        B1_X11_EDITORS="Mousepad,Terminal"):
            for action,target,prompt in [("recover","fast",""),("stats","container.archive",""),
                                          ("xkey","Mousepad","Down"),("linux","host",""),("repair","local.service","")]:
                bridge.validate(action,target,prompt)
            for args in [("restart","another",""),("xkey","Mousepad","Return"),("xtype","Terminal","text"),
                         ("repair","other.service",""),("xclick","Mousepad","9000 1")]:
                with self.assertRaises(ValueError):
                    bridge.validate(*args)
        for event in (dict(op="type", text="Probe"), dict(op="type", text="Probe", window="notes")):
            self.assertEqual(interaction.desktop_job({"events":[event]})["events"], [event])
        with self.assertRaises(ValueError):
            interaction.desktop_job({"events":[dict(op="type", window="fremd", text="Probe")]})
        with self.assertRaises(ValueError):
            interaction.desktop_job({"events":[dict(op="key",key="Ctrl+Alt+T")]})
        with self.assertRaises(ValueError):
            interaction.steps([dict(op="navigate",target="#x")])
        with self.assertRaises(ValueError):
            assembly.normalize({"parts":[dict(PLATE["parts"][0],script="x")]})
        with self.assertRaises(ValueError):
            assembly.normalize({"parts":[dict(PLATE["parts"][0],holes=[dict(diameter=100)])]})
        for invalid in (dict(holes={}), dict(holes=[None]), dict(add=[False]), dict(name=1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                assembly.normalize({"parts": [dict(PLATE["parts"][0], **invalid)]})
