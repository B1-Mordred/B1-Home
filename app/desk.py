"""Owner boundary for project tools. No model or document can call this dispatcher."""
import asyncio
import base64
import difflib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
from . import storage
import time

import aiohttp
from aiohttp import web
from . import agenda, forge, knowledge, memory, planner, programs, shelf, workspace
from .common import fail, send, sse_response

ERRORS=(*knowledge.UNAVAILABLE,*storage.ERRORS,IndexError,AttributeError)
COMMANDS=re.compile(r"^(?:/(wissen|auftrag|skill|werkzeug|vergiss)|"
                    r"(durchsuche meine unterlagen|im projektwissen|plane den auftrag|vergiss))[\s,:]+(.+)$",re.I|re.S)
APPS={"text":"Datei","browser":"Chromium","markdown":"Pandoc","statistics":"Zeilen, Wörter, Byte",
      "pdf":"PDF-Text"}
PROGRAM_ACTIONS={"activate","pauseProgram","revert","deleteProgram"}


def enabled(name):
    return os.getenv(name,"true")=="true"


def cap(text,n=4000):
    if not isinstance(text,str) or not text.strip() or len(text)>n:
        raise ValueError()
    return text.strip()


class Desk:
    def __init__(self,front,headers,root="/work"):
        self.front=front
        self.db=front.mind.store.db
        self.files=workspace.Workspace(root)
        self.shelf=shelf.Shelf(self.db,self.files)
        self.plan=planner.Planner(front,self.shelf,headers)
        self.schedule=agenda.Agenda(self.db,self.plan)
        self.db.executescript(programs.TABLES)
        self.python=enabled("B1_PYTHON_ENABLED") and bool(front.mind.learn)
        self.automation=enabled("B1_AUTOMATION_ENABLED")
        self.writes=enabled("B1_FILE_WRITES")
        self.repo=os.getenv("B1_GITHUB_REPO","") if os.getenv("B1_GITHUB_ENABLED")=="true" else ""
        self.base=os.getenv("B1_GITHUB_BRANCH","main")
        self.scanning=asyncio.Lock()
        self.pending={}
        self.last_state=set()
        self.revision={}
        self.issuing=set()
        self.error=""
        if not self.python:
            with self.db:
                self.db.execute("UPDATE timers SET enabled=0 WHERE kind='Python'")

    def wipe(self,p):
        self.revision[p]=self.revision.get(p,0)+1
        if p in self.plan.executing:
            self.plan.executing[p][1].cancel()
        self.shelf.drop(p)
        for t in ("programs","plans","timers","alerts","journal"):
            self.db.execute(f"DELETE FROM {t} WHERE project=?",(p,))
        self.pending.pop(p,None)

    def projects(self):
        return [r[0] for r in self.db.execute("""SELECT project FROM shelves UNION SELECT project
           FROM plans UNION SELECT project FROM timers UNION SELECT project FROM programs
           UNION SELECT project FROM docs UNION SELECT project FROM journal""")]

    def count(self,p):
        return self.db.execute("SELECT COUNT(*) FROM alerts WHERE project=? AND seen=0",(p,)).fetchone()[0]

    async def lifecycle(self,_):
        tasks=[asyncio.create_task(self.poll()),asyncio.create_task(self.indexer())]
        try:
            yield
        finally:
            tasks.extend(t for _,t in self.plan.executing.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)

    async def scan(self,p,limit=15):
        async with self.scanning:
            changes=await self.shelf.scan(p,limit)
            if changes and self.shelf.epoch(p) and self.automation:
                self.schedule.event(p,"Dateiänderung")
                self.schedule.notify(p,"Projektordner geändert",", ".join(changes[:8]))
            return changes

    async def indexer(self):
        tick=0
        while True:
            await asyncio.sleep(3)
            try:
                if time.monotonic()>tick and Path("/studio/app.sock").is_socket():
                    tick=time.monotonic()+35
                    for p, in self.db.execute("SELECT project FROM shelves").fetchall():
                        try:
                            await self.scan(p,5)
                        except ERRORS:
                            self.error="Projektindex prüfen. Dateigrenzen und Zugriff kontrollieren."
                if self.pending and not any(s["busy"] for s in self.front.sessions.values()):
                    p,(goal,spec)=self.pending.popitem()
                    if self.python:
                        name="Automatisch · "+" ".join(spec)
                        name=name.replace(" · "," ")[:48]
                        if not self.db.execute("SELECT 1 FROM programs WHERE project=? AND name=?",(p,name)).fetchone():
                            ident=programs.draft(self.db,p,name,spec)
                            await programs.test(self.db,p,ident)
                            if self.automation:
                                self.schedule.notify(p,"Neuer Skill geprüft",name+" wartet auf Freigabe.")
                if not any(s["busy"] for s in self.front.sessions.values()):
                    await self.shelf.embed_batch()
            except ERRORS:
                self.error="Hintergrundprüfung oder Vektorsuche verzögert."

    def learn(self,p,text):
        steps=programs.rules(text)
        if self.python and len(steps)>=2 and memory.safe(text):
            self.pending[p]=(text,steps)

    async def poll(self):
        previous=None
        while True:
            await asyncio.sleep(4)
            try:
                for current in tuple(self.front.sessions.values()):
                    if current.get("deskPending") and current["deskPending"][2]<time.monotonic():
                        current.pop("deskPending",None)
                for p,ident in tuple(self.last_state):
                    if p in self.plan.executing:
                        continue
                    self.last_state.discard((p,ident))
                    try:
                        status=self.plan.get(p,ident)["status"]
                    except ValueError:
                        continue
                    if self.automation:
                        self.schedule.notify(p,f"Auftrag {ident}",status)
                        self.schedule.event(p,"Auftrag beendet")
                if not self.automation:
                    continue
                await self.schedule.tick()
                self.last_state.update((p,t[0]) for p,t in self.plan.executing.items())
                if previous is None or time.monotonic()-previous[0]>45:
                    data=await self.front.state()
                    online={key for key in ("fast","quality","voice","hermes") if data.get(key)}
                    if previous and previous[1]-online:
                        for p in self.projects():
                            self.schedule.event(p,"Dienst ausgefallen")
                            self.schedule.notify(p,"Dienst nicht erreichbar",", ".join(sorted(previous[1]-online)))
                    previous=(time.monotonic(),online)
            except ERRORS:
                self.error="Automatik prüfen."

    def state(self,p):
        from .web import progress
        def rows(query):
            return [dict(r) for r in self.db.execute(query,(p,))]
        tools=rows("SELECT * FROM programs WHERE project=? ORDER BY id DESC LIMIT 100") if self.python else []
        for t in tools:
            t["spec"]=json.loads(t["spec"])
            t["code"]=programs.source(t["spec"])
        files=[]
        if Path(self.files.root).is_dir():
            files=list(self.files.files(p))[:500]
        return dict(project=p,files=files,watch=bool(self.shelf.epoch(p)),docs=self.shelf.summary(p),
            plans=rows("SELECT id,goal,status,created FROM plans WHERE project=? ORDER BY id DESC LIMIT 50"),
            programs=tools,python=self.python,automation=self.automation,writes=self.writes,github=self.repo,
            branch=self.base,alerts=rows("SELECT * FROM alerts WHERE project=? ORDER BY id DESC LIMIT 30"),
            timers=rows("SELECT * FROM timers WHERE project=? ORDER BY id DESC"),
            log=rows("SELECT * FROM journal WHERE project=? ORDER BY id DESC LIMIT 30"),
            tips=self.schedule.suggestions(p,progress(self.front.step).get("stage")) if self.automation else [],
            warning=self.error,studio=Path("/studio/app.sock").is_socket())

    def recipe(self,p,data):
        path=data["path"]
        ext=workspace.check(path)
        op=data.get("app","text")
        if op not in APPS or ((op=="pdf" and ext!=".pdf") or (op!="pdf" and ext not in workspace.TEXT)
             or (op=="browser" and ext not in (".html",".htm")) or (op=="markdown" and ext!=".md")):
            raise ValueError("Unzulässige Kombination")
        ident=data.get("program")
        if ident and (not self.python or programs.get(self.db,p,ident)["status"]!="aktiv"):
            raise ValueError()
        return dict(path=path,app=op,program=ident,term=str(data.get("term",""))[:100])

    async def tool(self,p,data):
        cfg=self.recipe(p,data)
        op,path=cfg["app"],cfg["path"]
        raw=await asyncio.to_thread(self.files.read,p,path)
        links=[]
        if op=="text":
            text=raw.decode("utf-8-sig")
        else:
            result=await shelf.application(op,raw,cfg["term"])
            if op=="browser":
                text=result["text"]
                for href in result["links"]:
                    dest=str(PurePosixPath(path).parent/href)
                    try:
                        if workspace.check(dest) in (".htm",".html"):
                            links.append(dest)
                    except ValueError:
                        pass
            else:
                text="\n".join(f"{k} · {s}" for k,s in result["parts"])
        label=APPS[op]
        if cfg["program"]:
            text=await programs.apply(self.db,p,cfg["program"],text)
            label+=" + Python #"+str(cfg["program"])
        return dict(text=text[:128000],truncated=len(text)>128000,links=links,label=label,
                    hash=workspace.digest(raw))

    async def github(self,args):
        if not self.repo:
            raise ValueError()
        forge.coordinates(self.repo,self.base)
        async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path="/forge/github.sock"),
                  timeout=aiohttp.ClientTimeout(total=70),trust_env=False) as http:
            async with http.post("http://local/github",json=dict(args,repo=self.repo,base=self.base),
                                 allow_redirects=False) as reply:
                if reply.status!=200:
                    raise ValueError()
                return await reply.json()

    async def start(self,p,data):
        if self.plan.executing:
            raise ValueError()
        goal=cap(data["goal"],900)
        recipe=self.recipe(p,data) if data.get("path") else {}
        ident=self.plan.create(p,goal,data.get("criterion",""),data.get("grounded") is True,recipe)
        self.plan.start(p,ident)
        self.last_state.add((p,ident))
        return {"id":ident,"text":f"Auftrag {ident} läuft. Details unter Arbeit → Aufträge."}

    async def answer(self,req,p,text):
        result=await self.plan.ask(p,text)
        return await self.send_result(req,{"text":result["answer"],"refs":result["refs"]})

    async def command(self,req,session,match,source):
        if session["private"] or (source!="typed" and not (source=="voice" and session["voiceMemory"])):
            return fail(403,"Projektfunktion nur für freigegebene Eingaben verfügbar.")
        p=session["project"]
        op=(match[1] or match[2]).lower()
        text=cap(match[3],900)
        data={}
        if op in ("auftrag","plane den auftrag"):
            if source!="typed":
                return fail(403,"Aufträge bitte tippen.")
            data=await self.start(p,{"goal":text})
        elif op=="vergiss":
            data={"text":"Bitte den passenden Eintrag unter Gedächtnis & Skills prüfen und das Löschen bestätigen.",
                  "forget":text[:200]}
        elif op=="skill":
            name,_,body=text.partition(":")
            row=self.db.execute("SELECT id FROM programs WHERE project=? AND name=? AND status='aktiv'",
                                (p,name.strip())).fetchone()
            if not self.python or not row:
                return fail(404,"Kein aktiver Python-Skill mit diesem Namen.")
            data={"text":await programs.apply(self.db,p,row[0],cap(body))}
        elif op=="werkzeug":
            if not self.python or source!="typed":
                return fail(403,"Erstellung gesperrt.")
            spec=await self.plan.design(text)
            ident=programs.draft(self.db,p,"Werkzeug "+secrets.token_hex(3),spec)
            await programs.test(self.db,p,ident)
            data={"text":"Entwurf geprüft. Vor dem Einsatz unter Arbeit → Python-Skills freigeben."}
        else:
            return await self.answer(req,p,text)
        return await self.send_result(req,data)

    async def send_result(self,req,data):
        out=sse_response()
        await out.prepare(req)
        await send(out,{"route":"desk"})
        await send(out,data)
        await send(out,b"[DONE]")
        return out

    def preview(self,p,s,data):
        action=data["action"]
        ident=data.get("id")
        detail=""
        payload={"id":ident}
        if action=="import":
            name=cap(data["path"],120)
            if (not self.writes or "/" in name or workspace.check(name) not in
                    (".pdf",".docx",".xlsx",".txt",".md",".csv",".rst",".json")):
                raise ValueError()
            blob=base64.b64decode(data["data"],validate=True)
            if not 0<len(blob)<=workspace.LIMIT or self.files.current(p,name) is not None:
                raise ValueError()
            payload={"path":name,"blob":blob}
            detail=f"Neue Datei im Projektordner ablegen · {name} · {len(blob)} Byte\nSHA-256 {workspace.digest(blob)}"
        elif action in ("write","patch","publish"):
            name=cap(data["path"],400)
            body=data["body"]
            if not isinstance(body,str) or not 1<=len(body.encode())<=128000 or "\0" in body:
                raise ValueError()
            if action=="publish":
                if not self.repo or len(body.encode())>64000 or shelf.SENSITIVE.search(body):
                    raise ValueError()
                target=forge.export_name(name)
                branch="b1-home/"+secrets.token_hex(12)
                detail=f"Extern auf GitHub veröffentlichen\n{self.repo} · Basis {self.base}\n{branch}/{target}\n\n{body}"
                payload={"op":"publish","name":name,"branch":branch,"body":body}
            else:
                if not self.writes:
                    raise ValueError()
                if action=="patch":
                    workspace.check(name)
                    if '"' in name or " " in name:
                        raise ValueError()
                    old=self.files.read(p,name).decode("utf-8-sig")
                    if old==body or len(old)>128000:
                        raise ValueError()
                    lines=difflib.unified_diff(old.splitlines(True),body.splitlines(True),
                                              fromfile="a/"+name,tofile="b/"+name)
                    body="".join(line if line.endswith("\n") else line+"\n\\ No newline at end of file\n"
                                 for line in lines)
                    name=name+".patch"
                workspace.check(name,True)
                old=self.files.current(p,name)
                if old is not None and len(old)>128000:
                    raise ValueError()
                expected=workspace.digest(old) if old is not None else None
                if data.get("expected") is not None and data["expected"]!=expected:
                    raise ValueError()
                detail=("Neu anlegen" if old is None else "Vorhandene Datei ersetzen")+f" · {name}\n\n{body}"
                payload={"path":name,"body":body,"expected":expected}
        elif action in ("enable","disable","rescan"):
            detail={"enable":"Ordner für den lokalen Index und die Änderungsüberwachung freigeben",
                    "disable":"Ordnerüberwachung beenden und Dateiindex entfernen",
                    "rescan":"Quellen erneut prüfen und Fehler neu einlesen"}[action]+f"\n.local/workspace/{p}/"
        elif action=="note":
            note=self.front.db.execute("SELECT body FROM notes WHERE id=?",(ident,)).fetchone()
            if not note or shelf.SENSITIVE.search(note[0]):
                raise ValueError()
            payload["body"]=note[0]
            detail="Notiz für dieses Projekt als Quelle freigeben\n"+note[0]
        elif action=="unlink":
            row=self.db.execute("SELECT name FROM docs WHERE id=? AND project=? AND stamp='note'",(ident,p)).fetchone()
            if not row:
                raise ValueError()
            detail="Notiz aus dem Index entfernen · "+row[0]
        elif action in PROGRAM_ACTIONS:
            if not self.python:
                raise ValueError()
            row=programs.get(self.db,p,ident)
            payload["status"]=row["status"]
            text={"activate":"Aktivieren","revert":"Version verwerfen und Vorgänger wiederherstellen",
                  "pauseProgram":"Pausieren","deleteProgram":"Alle Versionen dieser Funktion löschen"}[action]
            detail=(f"{text} · {row['name']} v{row['revision']}\nNur Text hinein und heraus. Keine weiteren Rechte.\n"
                    +programs.source(json.loads(row["spec"])))
        elif action=="timer" and self.automation:
            self.schedule.validate(p,data)
            payload={k:data[k] for k in ("kind","body","period","due","event","program") if k in data}
            detail=("Automatik lokal aktivieren\n"+payload["kind"]+" · "+
                    (payload.get("event") or time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime(payload["due"])))+
                    ((" · alle "+str(payload["period"]//60)+" Minuten") if payload["period"] else "")+
                    (f" · Python #{payload['program']}" if payload.get("program") else "")+"\n"+payload["body"])
        elif action in ("pauseTimer","resumeTimer","removeTimer"):
            row=self.db.execute("SELECT * FROM timers WHERE id=? AND project=?",(ident,p)).fetchone()
            if not row:
                raise ValueError()
            detail={"pauseTimer":"Regel pausieren","resumeTimer":"Regel aktivieren",
                    "removeTimer":"Regel löschen"}[action]+" · "+row["body"]
        elif action=="deletePlan":
            detail="Auftrag und gespeicherte Ergebnisse löschen\n"+self.plan.get(p,ident)["goal"]
        elif action=="clearAlerts":
            detail="Alle Hinweise in diesem Projekt löschen"
        else:
            raise ValueError()
        token=secrets.token_hex(20)
        s["deskPending"]=(p,token,time.monotonic()+90,action,payload,self.revision.get(p,0))
        return {"token":token,"preview":p+"\n"+detail}

    async def confirm(self,p,s,data):
        saved=s.pop("deskPending",None)
        if (not saved or saved[0]!=p or saved[1]!=data.get("token") or time.monotonic()>saved[2]
                or saved[5]!=self.revision.get(p,0)):
            raise ValueError()
        _,_,_,action,a,_=saved
        ident=a.get("id")
        result={"text":"Erledigt."}
        if action=="import":
            sha=self.files.upload(p,a["path"],a["blob"])
            result={"text":"Datei importiert. Für die Suche den Ordner freigeben.","hash":sha}
        elif action in ("write","patch"):
            sha=self.files.write(p,a["path"],a["body"],a["expected"])
            result={"text":"Gespeichert und geprüft · "+a["path"],"hash":sha}
        elif action=="publish":
            result=await self.github(a)
        elif action in ("enable","rescan"):
            if action=="enable":
                with self.files.directory(p,create=True):
                    pass
                self.shelf.enable(p)
            else:
                with self.db:
                    self.db.execute("DELETE FROM docs WHERE project=? AND state<>'bereit' AND stamp<>'note'",(p,))
            result={"text":"Ordner freigegeben. Der Index wird im Hintergrund aktualisiert."}
        elif action=="disable":
            for other in self.front.sessions.values():
                if other["project"]==p:
                    other.pop("autoDocs",None)
            with self.db:
                self.db.execute("DELETE FROM shelves WHERE project=?",(p,))
                self.db.execute("DELETE FROM docs WHERE project=? AND stamp<>'note'",(p,))
        elif action=="note":
            if not self.front.db.execute("SELECT 1 FROM notes WHERE id=? AND body=?",(ident,a["body"])).fetchone():
                raise ValueError()
            self.shelf.notes(p,ident,a["body"])
        elif action=="unlink":
            with self.db:
                self.db.execute("DELETE FROM docs WHERE project=? AND id=? AND stamp='note'",(p,ident))
        elif action in PROGRAM_ACTIONS:
            if programs.get(self.db,p,ident)["status"]!=a["status"]:
                raise ValueError()
            if action=="activate":
                await programs.test(self.db,p,ident)
            programs.change(self.db,p,ident,action)
        elif action=="timer":
            self.schedule.add(p,a)
        elif action in ("pauseTimer","resumeTimer","removeTimer"):
            with self.db:
                if action=="removeTimer":
                    self.db.execute("DELETE FROM timers WHERE project=? AND id=?",(p,ident))
                else:
                    t=self.db.execute("SELECT * FROM timers WHERE project=? AND id=?",(p,ident)).fetchone()
                    if not t or action=="resumeTimer" and (not self.automation or
                           t["kind"]=="Python" and not self.python or not t["event"] and not t["due"]):
                        raise ValueError()
                    self.db.execute("UPDATE timers SET enabled=? WHERE project=? AND id=?",
                                    (int(action=="resumeTimer"),p,ident))
        elif action=="deletePlan":
            if self.plan.executing.get(p,(None,))[0]==ident:
                raise ValueError()
            with self.db:
                self.db.execute("DELETE FROM plans WHERE project=? AND id=?",(p,ident))
        elif action=="clearAlerts":
            with self.db:
                self.db.execute("DELETE FROM alerts WHERE project=?",(p,))
        self.revision[p]=self.revision.get(p,0)+1
        self.schedule.log(p,action)
        return result

    async def dispatch(self,p,s,a):
        op=a["action"]
        ident=a.get("id")
        if op=="confirm":
            return await self.confirm(p,s,a)
        if op=="discard":
            s.pop("deskPending",None)
            return {"text":"Verworfen."}
        if op=="autoDocs":
            if type(a["enabled"]) is not bool:
                raise ValueError()
            s["autoDocs"]=a["enabled"]
            return {"text":"Suchoption für das aktuelle Gespräch aktualisiert."}
        if op=="scan":
            return {"changes":await self.scan(p,25)}
        if op=="find":
            term=str(a.get("term",""))[:300]
            return {"refs":await self.plan.evidence(p,term) if term else [],"edges":self.shelf.graph(p,term)}
        if op=="ask":
            return await self.plan.ask(p,cap(a["term"],900))
        if op=="start":
            return await self.start(p,a)
        if op=="inspect":
            return self.plan.get(p,ident)
        if op=="retry":
            self.plan.start(p,ident)
            self.last_state.add((p,ident))
            return {"text":"Auftrag erneut gestartet."}
        if op=="cancel":
            if self.plan.executing.get(p,(None,))[0]!=ident:
                raise ValueError()
            self.plan.executing[p][1].cancel()
            return {"text":"Abbruch angefordert."}
        if op=="tool":
            result=await self.tool(p,a)
            self.schedule.log(p,result["label"])
            return result
        if op=="screen":
            raw=base64.b64decode(a["png"],validate=True)
            if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw)>2800000:
                raise ValueError()
            parts=(await shelf.application("ocr",raw))["parts"]
            text="\n".join(r[1] for r in parts)[:4000]
            return {"text":text,"label":"Texterkennung · flüchtig"}
        if op=="context":
            text=cap(a["body"],4000)
            if shelf.SENSITIVE.search(text):
                raise ValueError()
            answer,mode=await self.plan.answer("fast","Was ist der aktuelle Stand? Empfiehl den nächsten sicheren Schritt.",
                   [],context=[text])
            return {"text":answer,"label":mode}
        if op=="github":
            return await self.github({"op":"read","path":a["path"]})
        if op=="seen":
            with self.db:
                self.db.execute("UPDATE alerts SET seen=1 WHERE project=?",(p,))
            return {"text":"Gelesen"}
        if op in ("design","test","run"):
            if not self.python:
                raise ValueError()
            if op=="design":
                goal=cap(a["goal"],500)
                if not memory.safe(goal) or shelf.SENSITIVE.search(a.get("sample","")):
                    raise ValueError()
                spec=await self.plan.design(goal)
                ident=programs.draft(self.db,p,cap(a["name"],48),spec,a.get("sample",""),a.get("expected"))
            if op=="run":
                return {"text":await programs.apply(self.db,p,ident,a["body"])}
            row=await programs.test(self.db,p,ident)
            return {"text":str(row["tests"])+" Tests bestanden. Freigabe erforderlich."}
        return self.preview(p,s,a)

    async def api(self,req,s):
        if s["private"] or self.front.remote:
            return fail(403,"Im privaten oder externen Modus gesperrt.")
        p=s["project"]
        if req.method=="GET":
            return web.json_response(dict(self.state(p),autoDocs=bool(s.get("autoDocs"))))
        data=await req.clone(client_max_size=12*1024*1024).json()
        if not isinstance(data,dict):
            raise ValueError()
        if data.get("project")!=p or s["busy"]:
            return fail(409,"Projekt prüfen oder laufende Anfrage beenden.")
        if data.get("action")=="confirm" and p in self.issuing:
            return fail(409,"Eine Freigabe läuft bereits.")
        s["busy"]=True
        confirming=data.get("action")=="confirm"
        if confirming:
            self.issuing.add(p)
        try:
            return web.json_response(await self.dispatch(p,s,data))
        except ERRORS:
            return fail(422,"Aktion abgelehnt. Projekt, Eingaben, Quelle, Freigabe und Dienststatus prüfen.")
        finally:
            s["busy"]=False
            if confirming:
                self.issuing.discard(p)
