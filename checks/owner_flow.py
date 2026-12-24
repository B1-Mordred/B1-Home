"""Disposable CI stack. Trigger the actual web worker and check reuse after a restart."""
import asyncio
import json
import subprocess
import sys
import aiohttp

from app.common import events, key
from app import skills


async def run(restart):
    base="http://127.0.0.1:8787"
    connector=aiohttp.UnixConnector(path="/socket/b1.sock")
    async with aiohttp.ClientSession(base_url=base,headers={"Origin":base},connector=connector,
            cookie_jar=aiohttp.CookieJar(unsafe=True),trust_env=False) as client:
        async def submit(endpoint,**data):
            async with client.post("/api/"+endpoint,json=data,allow_redirects=False) as res:
                res.raise_for_status()
                if endpoint=="chat":
                    records=[json.loads(s) async for s in events(res.content) if s!=b"[DONE]"]
                    return next(r["memory"] for r in records if "memory" in r)
                return await res.json()

        async def inspect():
            async with client.get("/api/knowledge") as res:
                res.raise_for_status()
                return await res.json()

        async def until(version):
            for _ in range(50):
                state=await inspect()
                if state["skills"] and state["skills"][0]["active"]==version and state["indexed"]>0:
                    return state["skills"][0]
                await asyncio.sleep(1)
            raise RuntimeError("Missing version or E5 index")

        await submit("login",code=key("login"))
        await submit("knowledge",action="settings",project="CI-Beispiel",private=False,voiceMemory=False)
        task={"prompt":"Prüfe den Einrichtungsstatus von Docker im Projekt Orion.","mode":"analysis"}
        async def desk(action,**items):
            return await submit("desk",action=action,project="CI-Beispiel",**items)

        async def consent(action,**items):
            preview=await desk(action,**items)
            return await desk("confirm",token=preview["token"])

        async def overview():
            async with client.get("/api/desk") as res:
                res.raise_for_status()
                return await res.json()

        if not restart:
            await consent("write",path="Quelle.md",body="Atlas nutzt Orion. Orion enthält Kupfer.")
            await consent("enable")
            await desk("scan")
            assert (await desk("find",term="Kupfer"))["refs"][0]["name"]=="Quelle.md"
            assert (await desk("tool",path="Quelle.md",app="markdown"))["text"]
            await consent("timer",kind="Hinweis",body="CI-Erinnerung",due=100,period=0)
            print("Owner CI: workspace, graph, application and schedule OK",flush=True)
            await consent("operate",kind="card",item={"kind":"task","title":"Montageplan","priority":3})
            assert "Montageplan" in (await desk("operate",kind="summary"))["text"]
            await consent("operate",kind="office",title="Baugruppe",body="Teil;Menge\nRing;2",
                          name="Teile",format="xlsx")
            assert "Ergebnisse/Teile.xlsx" in (await overview())["files"]
            log=(await overview())["organizer"]["activity"]
            await consent("operate",kind="revert",id=next(r["id"] for r in log if r["kind"]=="office" and r["reversible"]))
            assert "Ergebnisse/Teile.xlsx" not in (await overview())["files"]
            async def batch_undo(code=""):
                state=await overview()
                i=next(r["id"] for r in state["organizer"]["activity"] if r["kind"]=="flow" and r["reversible"])
                preview=await desk("operate",kind="revert",id=i)
                await desk("confirm",token=preview["token"],code=code)
            spec={"parts":[{"shape":"box","name":"Flansch","size":[80,60,8],
                            "holes":[{"diameter":5,"count":4,"radius":18}]}]}
            cad=dict(mode="cad",spec=spec,formats=["step","docx","xlsx","json"],name="Flansch")
            doc=dict(mode="document",format="docx",name="Technik",body="Prüfwerte\n{{bericht}}")
            await consent("operate",kind="flow",steps=[cad,doc])
            files=(await overview())["files"]
            assert all("Ergebnisse/"+path in files for path in ["Flansch.xlsx","Flansch.step","Technik.docx"])
            proposal=await desk("operate",kind="suggest",path="Ergebnisse/Flansch.json",
                                goal="Ändere die Bohrungen auf 6 mm und erstelle eine technische Dokumentation")
            assert proposal["steps"][0]["spec"]["parts"][0]["holes"][0]["diameter"]==6
            await batch_undo()
            assert "Ergebnisse/Flansch.step" not in (await overview())["files"]
            print("Phase 11 · CAD to Office, measurements, revised draft and group undo OK",flush=True)
            desktop=dict(mode="virtual",field="editor",events=[dict(op="focus",window="editor"),
                         dict(op="type",text="Orion")],name="Fenster")
            await consent("operate",kind="flow",steps=[desktop,doc])
            assert "Ergebnisse/Fenster.txt" in (await overview())["files"]
            await batch_undo()
            print("Phase 11 · virtual desktop to Office with group undo OK",flush=True)
            selected=["Quelle.md","src/teil.py","tests/test_teil.py"]
            dev=await desk("operate",kind="delegate",paths=selected,goal="Rechenregel prüfen")
            row=dev["step"]
            row.update(apply=True,changes={"src/teil.py":"a=7\n","tests/test_teil.py":
                 "import unittest\nfrom src.teil import a\nclass Case(unittest.TestCase):\n def test_value(self): self.assertEqual(a,7)\n"})
            preview=await desk("operate",kind="flow",steps=[row])
            assert preview["sensitive"]
            result=await desk("confirm",token=preview["token"],code=key("login"))
            assert "Ran 1 test" in result["text"] and "src/teil.py" in (await overview())["files"]
            await batch_undo(key("login"))
            assert "src/teil.py" not in (await overview())["files"]
            print("Phase 11 · multi-file development, tests, apply and rollback OK",flush=True)
            ticket=await desk("operate",kind="host",verb="code",service="editor",prompt="Synthetic task")
            reply=await desk("confirm",token=ticket["token"],code=key("login"))
            ident=reply["text"].split()[-1]
            def bridge(op,*args,body=b""):
                return subprocess.run([sys.executable,"-m","app.bridge",op,ident,*args],
                         input=body,capture_output=True,timeout=10)
            assert bridge("show").returncode==0
            assert bridge("claim").returncode==0 and bridge("claim").returncode!=0
            assert bridge("ok","result",body=b"Test reply").returncode==0
            result=(await overview())["organizer"]["results"][0]
            assert (await desk("operate",kind="result",id=result["id"]))["text"]=="Test reply"
            import base64
            eml=base64.b64encode(b"Subject: Orion\nFrom: a@example.org\n\nBitte die Zeichnung morgen schicken.").decode()
            await consent("operate",kind="importMail",files=[eml])
            hit=await desk("operate",kind="letters",term="Zeichnung")
            assert hit["hits"] and hit["hits"][0]["title"]=="Orion"
            assert (await desk("operate",kind="commitments"))["suggestions"]
            await consent("operate",kind="card",item=dict(kind="event",title="Orion",
                          due="2032-03-23T09:00",end="2032-03-23T10:00",
                          repeat="FREQ=WEEKLY;COUNT=3",skipDates=["2032-03-30"]))
            agenda=await desk("operate",kind="events",start="2032-03-22",days=19)
            assert len(agenda["events"])==2
            occurrence=agenda["events"][1]
            meeting=await desk("operate",kind="meeting",id=occurrence["id"],due=occurrence["due"])
            assert "Quelle.md" in meeting["text"] and "Mail #" in meeting["text"]
            assert "snapshot" in await desk("operate",kind="dayPlan")
            log=(await overview())["organizer"]["activity"]
            await consent("operate",kind="revert",id=next(r["id"] for r in log if r["kind"]=="card" and r["reversible"]))
            assert not (await desk("operate",kind="events",start="2032-03-22",days=19))["events"]
            print("Phase 12 · local recurrence, linked sources and planning OK",flush=True)
            log=(await overview())["organizer"]["activity"]
            await consent("operate",kind="revert",id=next(r["id"] for r in log if r["kind"]=="importMail" and r["reversible"]))
            assert not (await desk("operate",kind="letters",term="Zeichnung"))["hits"]
            print("Phase 12 · encrypted mailbox, owner preview and index rollback OK",flush=True)
            testpad=await desk("operate",kind="eyePad",editor="Orion")
            changed=await consent("operate",kind="eyeSteps",ref=testpad["ref"],
                                  steps=[dict(op="copy",target="notes",text="")])
            assert changed["texts"]["notes"]=="Orion" and changed["image"]!=testpad["image"]
            assert changed["previous"]==testpad["ref"]
            await desk("endVision")
            print("Phase 13 · isolated graphical action and postcondition OK",flush=True)
            print("JARVIS 3 · controlled Office export, digest check, undo and one-use editor handoff OK",flush=True)
            response=await submit("chat",**task)
            first=await until(1)
            plan=first["versions"][0]["plan"]
            correction=next(word for k,word in [
                ("table","Als Tabelle"),("example","Mit Beispiel"),("list","Nummerierte Liste"),
                ("brief","Kürzer"),("detail","Ausführlicher"),("units","Einheiten"),("fallback","Rollback")
            ] if skills.STEPS[k] not in plan)
            await submit("knowledge",action="feedback",job=response["job"],rating=-1,correction=correction)
            await until(2)
            print("Owner CI: automatic creation and correction in idle worker OK")
        else:
            assert (await overview())["organizer"]["cards"][0]["title"]=="Montageplan"
            assert (await inspect())["skills"][0]["active"]==2
            assert (await overview())["docs"] and (await overview())["alerts"]
            reply=await submit("chat",**task)
            assert reply["used"].endswith("v2")
            await submit("knowledge",action="feedback",job=reply["job"],rating=-1,correction="")
            assert (await inspect())["skills"][0]["active"]==1
            await desk("design",goal="Duplikate entfernen",name="CI-Test")
            prog=(await overview())["programs"][0]
            assert prog["status"]=="Geprüft"
            await consent("activate",id=prog["id"])
            await desk("run",id=prog["id"],body="a\na\nb")
            print("Owner CI: Python design, sandbox and approval OK",flush=True)
            goal=await desk("start",goal="Plane eine Inspektion und dann vergleiche zwei Verfahren",
                            criterion="geprüft")
            for _ in range(160):
                state=await desk("inspect",id=goal["id"])
                if state["status"] not in ("Wartet","Läuft"):
                    break
                await asyncio.sleep(1)
            assert state["status"]=="Abgeschlossen",state["status"]
            assert len(state["steps"])>=2 and "geprüft" in state["result"].lower()
            assert all(step["state"]=="Geprüft" for step in state["steps"])
            print("Owner CI: planner, steps and synthesis with required term OK",flush=True)
            preview=await desk("policy",level=3,tools={"files":3,"plan":3})
            await desk("confirm",token=preview["token"],code=key("login"))
            math=await desk("start",goal="Berechne 17 * 6",cap=3,format="xlsx")
            for _ in range(20):
                result=await desk("inspect",id=math["id"])
                if result["status"] not in ("Wartet","Läuft"):
                    break
                await asyncio.sleep(.2)
            assert result["artifact"].endswith(".xlsx") and "102" in result["result"],result["status"]
            await consent("undo",id=math["id"])
            assert not (await desk("inspect",id=math["id"]))["artifact"]
            print("Owner CI: project permissions, arithmetic, XLSX and undo OK",flush=True)
            erase=await submit("knowledge",action="wipe")
            await submit("knowledge",action="confirm",token=erase["token"])
            assert not (await inspect())["items"] and not (await inspect())["skills"]
            assert not (await overview())["docs"] and not (await overview())["programs"]
            assert not (await overview())["organizer"]["cards"] and not (await overview())["organizer"]["activity"]
            print("Owner CI: restart, application, rollback and project erasure OK")
        await submit("logout")


if __name__=="__main__":
    asyncio.run(run(sys.argv[1]=="restart"))
