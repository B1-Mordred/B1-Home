"""Owner boundary for project tools. No model or document can call this dispatcher."""
import asyncio
import base64
import difflib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
from . import storage, model_status, model_control, public_lookup, manual
from .flows import SuggestionError
from .initiative import Initiative
from .delegation import Board
from .delegation.lessons import ComparisonFailed, LessonEnded
from .delegation.evidence import FactError
from . import inventory
from .partner import Lab
from .partner.twin import CadProblem
from .nodes.home import Home
from .nodes.infrared import Infrared
from .device_rights import Rights
from .world import device_panel
from .valetudo.control import Vacuums
from .valetudo.geometry import SurveyError
from .valetudo.protocol import ActionBlocked
from .wled.control import Lights
from .shelly.control import Shelly
from .tuya.control import Tuya
from .adapters.equipment import Equipment
from .cinema.control import Cinema
from .discovery.directory import Directory
from .adapters.manager import SensorWait, Workshop
from .automation import Center
from .world import World
from .life import Life
from .places.service import Locations, Problem as LocationProblem
from .standing.grammar import Problem as StandingProblem
import time

import aiohttp
from aiohttp import web
from . import authority, agenda, forge, knowledge, memory, planner, programs, reports, resources, shelf, workspace, webreports, operations, personal
from . import device_admin, dialog_detail, dialog_learning
from .cameras.situations import ROOM_ALERT
from .common import fail, send, sse_response

ERRORS=(*knowledge.UNAVAILABLE,*storage.ERRORS,IndexError,AttributeError,ArithmeticError,RecursionError)
COMMANDS=re.compile(r"^(?:/(wissen|auftrag|skill|werkzeug|vergiss)|"
                    r"(durchsuche meine unterlagen|im projektwissen|plane den auftrag|vergiss))[\s,:]+(.+)$",re.I|re.S)
APPS={"text":"Datei","browser":"Chromium","markdown":"Pandoc","statistics":"Zeilen, Wörter, Byte",
      "pdf":"PDF-Text"}
PROGRAM_ACTIONS={"activate","pauseProgram","revert","deleteProgram"}
SEARCH_OPTIONS = ("autoDocs", "autoResearch")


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
        self.policy=front.mind.store.policy
        self.files=workspace.Workspace(root)
        self.shelf=shelf.Shelf(self.db,self.files)
        self.plan=planner.Planner(front,self.shelf,headers)
        self.schedule=agenda.Agenda(self.db,self.plan)
        self.schedule.policy=self.policy
        self.db.executescript(programs.TABLES+webreports.SCHEMA+resources.BENCH+model_control.TABLE)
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
        self.ops=operations.Operations(self)
        self.initiative=Initiative(self)
        self.board=Board(self)
        self.inventory=inventory.Inventory(self)
        self.partner=Lab(self)
        self.rights=Rights(self)
        self.nodes=Home(self)
        self.ir=Infrared(self.nodes)
        self.vacuum=Vacuums(self)
        self.wled=Lights(self)
        self.world=World(self)
        self.discovery=Directory(self)
        self.adapters=Workshop(self)
        self.house=Center(self)
        self.shelly=Shelly(self)
        self.tuya=Tuya(self)
        self.equipment=Equipment(self)
        self.cinema=Cinema(self)
        self.life=Life(self)
        self.locations=Locations(self)
        self.board.standing.connect_events()
        from .assistance import Assistance
        self.assistance=Assistance(self)
        self.dialog_learning=dialog_learning.DialogLearning(self)
        self.error=""
        if not self.python:
            with self.db:
                self.db.execute("UPDATE timers SET enabled=0 WHERE kind='Python'")

    def wipe(self,p):
        self.dialog_learning.revoke(p)
        dialog_learning.wipe(self.db,p)
        self.assistance.erase(p)
        inventory.erase_project(self.db, p)
        self.board.erase(p)
        self.partner.erase(p)
        self.life.erase(p)
        self.locations.erase(p)
        self.world.erase(p)
        self.rights.erase(p)
        self.vacuum.erase(p)
        self.cinema.erase(p)
        self.wled.erase(p)
        self.house.erase(p)
        self.adapters.erase(p)
        self.discovery.erase(p)
        self.nodes.erase(p)
        self.initiative.erase(p)
        if getattr(self.front, "speakers",None):
            self.front.speakers.optimizer.clear(p)
            self.front.speakers.vault.erase(p)
        self.revision[p]=self.revision.get(p,0)+1
        rights=self.policy.view(p)
        if rights["level"]>2 or any(v>2 for v in rights["tools"].values()):
            self.policy.change(p,min(2,rights["level"]),{k:min(2,v) for k,v in rights["tools"].items()})
        if p in self.plan.executing:
            self.plan.executing[p][1].cancel()
        self.ops.revoked(p)
        self.shelf.drop(p)
        for t in personal.TABLES+operations.companion.TABLES+operations.vision.store.TABLES+("model_preferences","programs","plans","timers","alerts","journal","past","summaries","monitors","gaps","lessons"):
            self.db.execute(f"DELETE FROM {t} WHERE project=?",(p,))
        self.pending.pop(p,None)

    def projects(self):
        return [r[0] for r in self.db.execute("""SELECT project FROM shelves UNION SELECT project FROM dialog_runs
           UNION SELECT project FROM dialog_events UNION SELECT project
           FROM model_preferences UNION SELECT project FROM plans UNION SELECT project FROM timers UNION SELECT project FROM programs
           UNION SELECT project FROM docs UNION SELECT project FROM journal UNION SELECT project FROM authority UNION SELECT project FROM cards
           UNION SELECT project FROM morning UNION SELECT project FROM activity UNION SELECT project FROM initiative UNION SELECT project FROM mandates
           UNION SELECT project FROM mandate_facts UNION SELECT project FROM mandate_lessons
           UNION SELECT project FROM inventory_items UNION SELECT project FROM inventory_grants UNION SELECT project FROM assistance
           UNION SELECT project FROM partner_models UNION SELECT project FROM partner_skills UNION SELECT project FROM partner_notes
           UNION SELECT project FROM house_data UNION SELECT project FROM house_events
           UNION SELECT project FROM adapter_docs UNION SELECT project FROM adapter_library
           UNION SELECT project FROM cinema_history UNION SELECT project FROM discovery_ack UNION SELECT project FROM discovery_labels UNION SELECT project FROM wled_lights UNION SELECT project FROM vacuums UNION SELECT project FROM vacuum_events
           UNION SELECT project FROM node_rooms UNION SELECT project FROM node_devices
           UNION SELECT project FROM world_items UNION SELECT project FROM world_events UNION SELECT project FROM world_lessons UNION SELECT project FROM world_stations
           UNION SELECT project FROM life_records UNION SELECT project FROM life_events UNION SELECT project FROM locations""")]

    def count(self,p):
        return self.db.execute("SELECT COUNT(*) FROM alerts WHERE project=? AND seen=0",(p,)).fetchone()[0]

    def console_signals(self,p):
        """Only flags for the current project. Never query a device or mark a notice read."""
        if self.front.remote or self.policy.stopped or self.initiative.private(p):
            return {}
        alarm = self.policy.limit(p,"cameras") >= 1 and self.db.execute(
            "SELECT 1 FROM alerts WHERE project=? AND title=? AND seen=0 LIMIT 1", (p,ROOM_ALERT)
        ).fetchone() is not None
        return dict(alarm=alarm, quiet=self.policy.limit(p,"initiative") >= 1 and self.life.quiet(p))

    async def lifecycle(self,_):
        if self.automation and not self.policy.stopped:
            self.plan.resume()
        await self.cinema.open()
        await self.world.displays.start()
        tasks=[asyncio.create_task(self.locations.loop()),asyncio.create_task(self.life.loop()),asyncio.create_task(self.vacuum.loop()),asyncio.create_task(self.world.loop()),asyncio.create_task(self.benchmark()),asyncio.create_task(self.observe()),asyncio.create_task(self.poll()),asyncio.create_task(self.indexer()),asyncio.create_task(self.board.loop()),asyncio.create_task(self.partner.loop()),asyncio.create_task(self.nodes.loop())]
        tasks.append(asyncio.create_task(self.wled.discovery.loop()))
        tasks.append(asyncio.create_task(self.discovery.loop()))
        tasks.append(asyncio.create_task(self.house.loop()))
        tasks.append(asyncio.create_task(self.shelly.loop()))
        tasks.append(asyncio.create_task(self.tuya.loop()))
        tasks.append(asyncio.create_task(self.tuya.discover()))
        tasks.extend(asyncio.create_task(job()) for job in (self.adapters.loop,self.adapters.builds))
        tasks.extend(asyncio.create_task(self.board.standing.loop(web)) for web in (True,False))
        try:
            yield
        finally:
            self.plan.closing=True
            with self.db:self.life.shutdown()
            await self.cinema.shutdown()
            await self.world.shutdown()
            await self.wled.shutdown()
            await self.vacuum.shutdown()
            await self.nodes.shutdown()
            tasks.extend(t for _,t in self.plan.executing.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)

    async def scan(self,p,limit=15):
        self.policy.manual_require(p,"files")
        async with self.scanning:
            epoch=self.shelf.epoch(p)
            if manual.active(self.policy, p):
                changes=await self.shelf.scan(p,limit,operator=lambda: manual.active(self.policy, p))
            else:
                changes=await self.shelf.scan(p,limit)
            if not epoch or self.shelf.epoch(p)!=epoch or self.policy.manual_limit(p,"files")<2:
                return []
            if changes and self.automation and min(self.policy.limit(p,t) for t in ("files","rules"))>=2:
                self.schedule.event(p,agenda.FILE_EVENT)
                self.schedule.notify(p,"Projektordner geändert",", ".join(changes[:8]))
            return changes

    async def indexer(self):
        tick=0
        while True:
            await asyncio.sleep(3)
            if not self.front.governor.idle():
                continue
            try:
                if time.monotonic()>tick and Path("/studio/app.sock").is_socket():
                    tick=time.monotonic()+35
                    for p, in self.db.execute("SELECT project FROM shelves WHERE can_index(project)").fetchall():
                        try:
                            await self.scan(p,5)
                        except ERRORS:
                            self.error="Projektindex prüfen. Dateigrenzen und Zugriff kontrollieren."
                if (self.pending and self.front.governor.idle() and
                        time.monotonic()-self.front.mind.last>=self.front.mind.idle):
                    p,(goal,spec)=self.pending.popitem()
                    if self.python and self.policy.limit(p,"python")>=2:
                        name="Automatisch "+" ".join(k.split(":")[0] for k in spec)[:25]
                        name+=" "+workspace.digest(json.dumps(spec).encode())[:8]
                        proposed=programs.successor(self.db,p,spec)
                        if proposed is None:
                            continue
                        name=proposed or name
                        previous=self.db.execute("SELECT * FROM programs WHERE project=? AND name=? ORDER BY id DESC LIMIT 1",
                                                 (p,name)).fetchone()
                        if not previous or previous["status"]=="aktiv" or previous["status"]=="Verworfen" and previous["failures"]>0:
                            if previous and previous["status"]=="Verworfen":
                                spec=await self.plan.design(goal)
                                if spec==json.loads(previous["spec"]):
                                    continue
                            self.policy.require(p,"python")
                            ident=programs.draft(self.db,p,name,spec)
                            await programs.test(self.db,p,ident)
                            if self.automation and self.policy.limit(p,"rules")>=2:
                                self.schedule.notify(p,"Neuer Skill geprüft",name+" wartet auf Freigabe.")
                if not any(s["busy"] for s in self.front.sessions.values()):
                    await operations.dayplan.refresh(self.ops)
                    await self.shelf.embed_batch()
                    await operations.mailbox12.embed_batch(self.db)
                    await operations.vision.store.embed_batch(self.db)
            except ERRORS:
                self.error="Hintergrundprüfung oder Vektorsuche verzögert."

    def learn(self,p,text):
        steps=programs.rules(text)
        if not (self.python and self.policy.limit(p,"memory")>=2 and self.policy.limit(p,"python")>=2 and memory.safe(text)):
            return
        if not steps:
            if not re.search(r"(?i)werkzeug|datei|tabelle|liste|spalte|auswert|transformier|formatier",text):
                return
            signature="Ungedeckt · "+" ".join(sorted(set(re.findall(r"(?i)\b\w{4,18}\b",text.casefold())))[:4])
        else:
            signature=" ".join(k.split(":")[0] for k in steps)
        with self.db:
            count=self.db.execute("""INSERT INTO gaps VALUES(?,?,1,?) ON CONFLICT(project,signature)
                  DO UPDATE SET count=count+1,last=excluded.last RETURNING count""",
                  (p,signature,int(time.time()))).fetchone()[0]
            self.db.execute("""DELETE FROM gaps WHERE project=? AND rowid NOT IN
                (SELECT rowid FROM gaps WHERE project=? ORDER BY last DESC LIMIT 100)""",(p,p))
        if steps and count>=2:
            self.pending[p]=(text,steps)
        elif not steps and count==2 and self.automation:
            self.schedule.notify(p,"Wiederholte Aufgabe ohne Werkzeug","Unter Python-Skills prüfen. Keine Rechte vergeben.")

    def trial_idle(self):
        return (self.automation and not self.front.remote and not self.policy.stopped
                and self.front.governor.idle() and not self.plan.executing
                and time.monotonic()-self.front.mind.last>=60)

    async def compare_models(self, *, short_due=False):
        # A foreground voice lease or emergency stop interrupts even an unfinished case.
        for _ in range(18):
            if not self.trial_idle():
                break
            result=await resources.while_idle(self.trial_idle,
                    model_status.query(self.front,step=True,short_due=short_due))
            if not result or not result.get("more"):
                return
            await asyncio.sleep(.25)

    async def benchmark(self):
        if not self.automation or not enabled("B1_AUTO_BENCH") or self.front.remote:
            return
        while True:
            await asyncio.sleep(90)
            if not self.trial_idle():
                continue
            try:
                governor=self.front.governor
                short_due=(governor.view()["gpu"].get("mode")=="idle"
                           and bool(governor.benchmark_due(self.plan,"analysis")))
                await self.compare_models(short_due=short_due)
            except ERRORS:
                pass
            for engine in ("fast","analysis"):
                if not self.trial_idle():
                    break
                try:
                    await self.front.governor.benchmark(self.plan,engine,idle=self.trial_idle)
                except ERRORS:
                    break
            try:
                from . import dialog_shadow
                if getattr(self,"speech_probe",None):
                    from .speakers import plausibility
                    await plausibility.tick(self)
                else:
                    await dialog_shadow.tick(self)
            except ERRORS:
                pass

    async def observe(self):
        while True:
            await asyncio.sleep(30)
            if self.front.governor.idle():
                try:
                    await webreports.tick(self)
                except ERRORS:
                    self.error="Öffentliche Beobachtung verzögert."

    async def poll(self):
        previous=None
        housekeeping=time.monotonic()+3600
        while True:
            await asyncio.sleep(4)
            try:
                if time.monotonic()>=housekeeping:
                    housekeeping=time.monotonic()+3600
                    self.dialog_learning.prune()
                for current in tuple(self.front.sessions.values()):
                    if current.get("practice60") and current["practice60"]["end"] <= time.monotonic():
                        current.pop("practice60",None)
                    if current.get("demo55") and current["demo55"]["end"] <= time.monotonic():
                        current.pop("demo55",None)
                    if current.get("deskPending") and current["deskPending"][2]<time.monotonic():
                        self.ops.discard(current,"Abgelaufen")
                for p,ident in tuple(self.last_state):
                    if self.plan.executing.get(p,(None,))[0]==ident:
                        continue
                    try:
                        status=self.plan.get(p,ident)["status"]
                    except ValueError:
                        self.last_state.discard((p,ident))
                        continue
                    if status in ("Wartet","Läuft"):
                        continue
                    self.last_state.discard((p,ident))
                    if self.automation and self.policy.limit(p,"rules")>=2:
                        self.schedule.notify(p,f"Auftrag {ident}",status)
                        self.schedule.event(p,"Auftrag beendet")
                if self.policy.stopped:
                    continue
                self.ops.tick()
                self.assistance.tick()
                if not self.automation:
                    continue
                await self.initiative.tick()
                await self.schedule.tick(heavy=self.front.governor.idle())
                self.last_state.update((p,t[0]) for p,t in self.plan.executing.items())
                if previous is None or time.monotonic()-previous[0]>45:
                    data=await self.front.state()
                    self.initiative.health(data)
                    online={key for key in ("fast","quality","voice","hermes") if data.get(key)}
                    if previous and previous[1]-online:
                        for p in self.projects():
                            if self.policy.limit(p,"rules")<2:
                                continue
                            self.schedule.event(p,"Dienst ausgefallen")
                            self.schedule.notify(p,"Dienst nicht erreichbar",", ".join(sorted(previous[1]-online)))
                    previous=(time.monotonic(),online)
            except ERRORS:
                self.error="Automatik prüfen."

    def page(self,p,kind,before=None):
        # Only the three projections already available in the authenticated project state.
        source={
            "plans":("plans","id,goal,status,created,cap,review",50),
            "alerts":("alerts","*",30),
            "log":("journal","*",30),
        }
        if not isinstance(kind,str) or kind not in source:
            raise ValueError()
        table,columns,size=source[kind]
        where="project=?"
        args=(p,)
        if before is not None:
            if type(before) is not int or not 0<before<2**63:
                raise ValueError()
            where+=" AND id<?"
            args+=(before,)
        rows=[dict(r) for r in self.db.execute(
            f"SELECT {columns} FROM {table} WHERE {where} ORDER BY id DESC LIMIT ?",(*args,size))]
        total=self.db.execute(f"SELECT count(*) FROM {table} WHERE {where}",args).fetchone()[0]
        return dict(rows=rows,remaining=max(0,total-len(rows)))

    def state(self,p,*,session=None):
        from .web import progress
        def rows(query):
            return [dict(r) for r in self.db.execute(query,(p,))]
        tools=rows("SELECT * FROM programs WHERE project=? ORDER BY id DESC LIMIT 100") if self.python else []
        for t in tools:
            t["rights"]=programs.rights(self.db,p,t["id"])
            trial=self.db.execute("SELECT * FROM trials WHERE program=?",(t["id"],)).fetchone()
            t["trial"]=dict(trial) if trial else None
            t["spec"]=json.loads(t["spec"])
            t["code"]=programs.source(t["spec"])
        files=[]
        if Path(self.files.root).is_dir():
            files=list(self.files.files(p))[:500]
        timers=rows("SELECT * FROM timers WHERE project=? ORDER BY id DESC")
        for timer in timers:
            issue=self.schedule.issue(p,timer["event"],timer["kind"],timer["program"])
            timer["suspended"]=issue if timer["enabled"] else ""
            timer["resumeIssue"]=issue if not timer["enabled"] and (timer["due"] or timer["event"]) else ""
        pages={k:self.page(p,k) for k in ("plans","alerts","log")}
        totals={k:len(v["rows"])+v["remaining"] for k,v in pages.items()}
        totals["unread"]=self.count(p)
        totals["running"],totals["waiting"]=self.db.execute(
            "SELECT count(*) FILTER(WHERE status='Läuft'),count(*) FILTER(WHERE status='Wartet') FROM plans WHERE project=?",(p,)).fetchone()
        return dict(project=p,files=files,watch=bool(self.shelf.epoch(p)),docs=self.shelf.summary(p),
            plans=pages["plans"]["rows"],totals=totals,
            programs=tools,python=self.python,automation=self.automation,writes=self.writes,github=self.repo,
            branch=self.base,alerts=pages["alerts"]["rows"],
            timers=timers,
            log=pages["log"]["rows"],
            tips=self.schedule.suggestions(p,progress(self.front.step).get("stage")) if self.automation else [],
            lessons=rows("SELECT * FROM lessons WHERE project=? ORDER BY last DESC LIMIT 12"),
            gaps=rows("SELECT signature,count FROM gaps WHERE project=? AND count>=2 ORDER BY count DESC LIMIT 10"),
            monitors=rows("SELECT * FROM monitors WHERE project=? ORDER BY id DESC"),
            load=self.front.governor.view(),config=self.front.governor.config(),
            benchmarks=[dict(r) for r in self.db.execute("SELECT * FROM benchmarks ORDER BY created DESC LIMIT 8")],
            cameras=bool(getattr(getattr(self.front,"rooms",None),"enabled",False)),
            policy=self.policy.view(p),toolNames=authority.TOOL_NAMES,organizer=self.ops.state(p),visual=self.ops.vision.state(p),
            initiative=self.initiative.state(p),control=self.board.state(p),partner=self.partner.state(p),
            deviceAdmin=device_admin.status(self,p,session),
            deviceSetup=self.device_setup_status(p,session),
            stationRequest=device_panel.pending(self,p,session),
            deviceWithdrawal=self.rights.can_withdraw(p,session) if not self.manual_setup_eligible(p,session) else False,
            nodes=self.nodes.state(p,setup=session),vacuum=self.vacuum.state(p,setup=session),
            wled=self.wled.state(p,setup=session),shelly=self.shelly.state(p,session),tuya=self.tuya.state(p,session),discovery=self.discovery.state(p,setup=session),
            adapters=self.adapters.state(p,setup=session),house=self.house.state(p, setup=session),
            facts=rows("SELECT id,body FROM items WHERE project=? AND kind<>'episode' ORDER BY created DESC LIMIT 200"),
            past=rows("SELECT slot,body,source,created,ended FROM past WHERE project=? ORDER BY ended DESC LIMIT 25"),
            shared=rows("""SELECT i.id,i.body,s.target FROM items i JOIN shared s ON i.id=s.item
                            WHERE i.project=? ORDER BY i.id LIMIT 100"""),
            briefing=self.briefing(p),warning=self.error,studio=Path("/studio/app.sock").is_socket())

    def briefing(self,p):
        summary=self.db.execute("SELECT body FROM summaries WHERE project=?",(p,)).fetchone()
        lines=[summary[0]] if summary else []
        for r in self.db.execute("SELECT id,status,goal FROM plans WHERE project=? ORDER BY id DESC LIMIT 5",(p,)):
            lines.append(f"#{r[0]} · {r[1]} · {r[2][:130]}")
        for subject,relation,objects in self.db.execute("""SELECT e.subject,e.relation,group_concat(DISTINCT e.object)
              FROM edges e JOIN parts t ON t.id=e.part JOIN docs d ON d.id=t.doc
              WHERE d.project=? AND lower(e.relation) IN ('ist','läuft auf','verantwortet')
              GROUP BY lower(e.subject),lower(e.relation) HAVING count(DISTINCT lower(e.object))>1 LIMIT 8""",(p,)):
            lines.append(f"Möglicher Widerspruch · {subject} {relation} {objects[:180]}")
        return "\n".join(lines)

    def require_owner_session(self,p,s):
        """Recheck the original local browser after reading input or awaiting status."""
        if (self.front.remote or s.get("private") or s.get("project")!=p
                or not any(sid!="device" and session is s for sid,session in self.front.sessions.items())
                or not self.front.session_valid(s)):
            raise ValueError()

    def owner_setup_eligible(self,p,s):
        """Local setup may request a code at level four. This is not a tool grant."""
        if (not s or "voice" in s or s is self.front.sessions.get("device")
                or not callable(getattr(self.front,"session_valid",None))
                or self.policy.view(p)["level"]!=4 or self.initiative.private(p)):
            return False
        try:
            self.require_owner_session(p,s)
        except (ValueError, KeyError):
            return False
        return True

    def device_admin(self, p, s):
        return device_admin.current(self, p, s)

    def manual_setup_eligible(self, p, s):
        """Local administration only. Background grants still require the project ceiling."""
        return device_admin.system(self, p, s) or self.owner_setup_eligible(p, s)

    def device_setup_eligible(self, p, s):
        """Both verified administrators and the existing short owner setup."""
        return self.manual_setup_eligible(p, s)

    def device_setup(self,p,s):
        grant=s.get("deviceGrant") if s else None
        if not grant or grant[:2] != (p,self.policy.view(p)["epoch"]) or grant[2] <= time.monotonic():
            return False
        admin = s.get("deviceAdmin")
        if admin and admin.setup is grant:
            return self.device_admin(p,s) is admin
        return self.owner_setup_eligible(p,s)

    @staticmethod
    def device_limit_note(cap,limit):
        if cap <= limit:
            return ""
        return (f"\nGerätegrenze {cap} speichern. Für KI und Automatik gilt hier höchstens Stufe {limit}. "
                f"Als bestätigter Admin kannst du das Gerät bis Stufe {cap} von Hand bedienen.")

    def device_rights_setup(self, p, s):
        """Grant management is manual. Adding rights still requires confirmation."""
        return self.device_setup(p, s)

    def device_setup_status(self,p,s):
        if not self.device_setup_eligible(p,s):
            return None
        seconds = max(0, int(s["deviceGrant"][2] - time.monotonic())) if self.device_setup(p,s) else 0
        return {"seconds": seconds, "rightsSeconds": seconds if self.device_rights_setup(p, s) else 0}

    def change_device_setup(self,p,s,a):
        if a["verb"]=="lock" and self.device_admin(p,s):
            device_admin.end(s)
            self.discard_device_preview(s)
            return self.device_setup_status(p,s)
        if not self.owner_setup_eligible(p,s):
            raise authority.Denied("Lokale Einrichtung erfordert ein aktives Projekt auf Stufe 4.")
        if a["verb"]=="unlock":
            try:
                authority.credentials(self.front,a.get("code",""))
            except ValueError as exc:
                raise authority.Denied("Lokalen Anmeldecode prüfen.") from exc
            device_admin.end(s)
            s["deviceGrant"]=(p,self.policy.view(p)["epoch"],time.monotonic()+300)
        elif a["verb"]=="lock":
            if s.get("deviceAdmin"):
                raise authority.Denied("Adminzugang im bestätigten Tab beenden.")
            s.pop("deviceGrant",None)
        else:
            raise ValueError()
        self.discard_device_preview(s)
        return self.device_setup_status(p,s)

    @staticmethod
    def discard_device_preview(s):
        pending = s.get("deskPending")
        if device_admin.device_preview(pending) or pending and pending[3] == "location":
            s.pop("deskPending")
        s.pop("adminPreview", None)

    def retained_settings(self,p,n,tools):
        if self.front.remote or self.initiative.private(p) or not self.policy.pure_increase(p,n,tools):
            return frozenset()
        epoch=self.policy.view(p)["epoch"]
        keep=self.ops.retained_routines(p,epoch)
        keep.add("locations")
        # A wider voice scope or newly possible shadow inference requires fresh consent.
        voice=min(n,tools.get("speakers",2))>self.policy.limit(p,"speakers")
        shadow=False
        if self.policy.limit(p,"plan")<4 and min(n,tools.get("plan",2))==4:
            row=self.db.execute("""SELECT project,run,coaching,review FROM dialog_runs
                    WHERE project=? AND epoch=? AND active=1""",(p,epoch)).fetchone()
            shadow=bool(row and dialog_detail.options(self.db,dict(row))[1])
        if not voice and not shadow:
            keep.add("learning")
        return frozenset(keep)

    def set_policy(self,p,n,tools,*,halt=False):
        if not halt and self.policy.unchanged(p,n,tools):
            return False
        targets={r[0] for r in self.db.execute("""SELECT DISTINCT target FROM shared
                JOIN items ON item=id WHERE project=?""",(p,))}
        old=self.policy.view(p)["epoch"]
        keep=frozenset() if halt else self.retained_settings(p,n,tools)
        learning="learning" in keep and self.dialog_learning.current(p).get("active")
        sites=self.locations.active_versions(p) if "locations" in keep else ()
        self.policy.change(p,n,tools)
        # Rebind only the existing run, never a browser, a token or a pending action.
        with self.db:
            self.dialog_learning.policy_changed(p,old)
            if learning:
                self.db.execute("UPDATE dialog_runs SET epoch=? WHERE project=? AND epoch=? AND active=1",
                                (old+1,p,old))
            else:
                self.dialog_learning.revoke(p)
            self.locations.revoke(p,keep_versions=sites)
        self.assistance.revoke(p)
        self.revision[p]=self.revision.get(p,0)+1
        self.pending.pop(p,None)
        for s in self.front.sessions.values():
            if s.get("project")==p or s.get("project") in targets:
                knowledge.reset(s)
                s["pending"]=None
                if s.get("project")==p:
                    s["dialogGeneration"]=s.get("dialogGeneration",0)+1
        if p in self.plan.executing:
            self.plan.executing[p][1].cancel()
        with self.db:
            self.board.stop(p)
            self.partner.abort(p)
            self.world.stop(p,"Rechte geändert")
            self.db.execute("DELETE FROM life_watch WHERE project=?",(p,))
            self.nodes.abort(p)
            self.vacuum.abort(p)
            self.wled.abort(p)
            self.discovery.clear(p)
            self.adapters.abort(p)
            self.house.abort(p)
            self.initiative.halt(p)
            self.ops.revoked(p,keep_hours=old if "hours" in keep else None,
                             keep_morning=old if "morning" in keep else None)
            self.db.execute("UPDATE plans SET status='Unterbrochen' WHERE project=? AND status='Wartet'",(p,))
            if min(self.policy.limit(p,"rules"),self.policy.limit(p,"research"))<2:
                self.db.execute("UPDATE monitors SET enabled=0 WHERE project=?",(p,))
            if min(self.policy.limit(p,"files"),self.policy.limit(p,"rules"))<2:
                self.schedule.discard_file_events(p)
            if self.policy.limit(p,"rules")<2:
                self.db.execute("UPDATE timers SET enabled=0 WHERE project=?",(p,))
        self.schedule.log(p,"Autonomie",str(n))
        return True

    def recipe(self,p,data):
        self.policy.manual_require(p,"files")
        path=data["path"]
        ext=workspace.check(path)
        op=data.get("app","text")
        if op not in APPS or ((op=="pdf" and ext!=".pdf") or (op!="pdf" and ext not in workspace.TEXT)
             or (op=="browser" and ext not in (".html",".htm")) or (op=="markdown" and ext!=".md")):
            raise ValueError("Unzulässige Kombination")
        ident=data.get("program")
        if ident:
            self.policy.manual_require(p,"python")
            programs.authorize(self.db,p,ident,"plans")
            if data.get("auto") is True:
                self.policy.manual_require(p,"python",4)
                programs.authorize(self.db,p,ident,"auto")
        if ident and (not self.python or programs.get(self.db,p,ident)["status"]!="aktiv"):
            raise ValueError()
        return dict(path=path,app=op,program=ident,auto=data.get("auto") is True,term=str(data.get("term",""))[:100])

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
            self.recipe(p,data)
            text=await programs.apply(self.db,p,cfg["program"],text)
            label+=" + Python #"+str(cfg["program"])
        return dict(text=text[:128000],truncated=len(text)>128000,links=links,label=label,bytes=len(raw),
                    hash=workspace.digest(raw),textFormat=workspace.text_format(raw) if op=="text" else None)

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

    def output(self,p,ident,fmt):
        row=self.plan.get(p,ident)
        if row["status"] not in ("Abgeschlossen","Prüfung offen") or not row["result"]:
            raise ValueError()
        return reports.render(row,fmt)

    def save_result(self,p,ident,fmt,automatic=False,expected=None):
        row=self.plan.get(p,ident)
        require = self.policy.require if automatic else self.policy.manual_require
        require(p,"files",3 if automatic else 2,row["cap"])
        if (row["artifact"] or not self.writes or automatic and
                (row["epoch"]!=self.policy.view(p)["epoch"] or not row["review"].startswith("ok · ")
                 or row["format"]!=fmt or row["status"]!="Abgeschlossen" or not self.automation)):
            raise ValueError()
        blob=self.output(p,ident,fmt)
        sha=workspace.digest(blob)
        if not automatic and sha!=expected:
            raise ValueError()
        name=f"Ergebnisse/Auftrag-{ident}-{secrets.token_hex(8)}.{fmt}"
        # Reserve a single fresh path before writing. A restart cannot duplicate this effect.
        with self.db:
            self.db.execute("UPDATE plans SET artifact=?,digest=? WHERE id=?",(name,sha,ident))
        try:
            self.files.upload(p,name,blob)
        except (OSError,ValueError):
            if self.files.current(p,name)!=blob:
                with self.db:
                    self.db.execute("UPDATE plans SET artifact='',digest='' WHERE id=?",(ident,))
            raise
        self.schedule.log(p,"Ergebnis erstellt",name)
        return name

    async def start(self,p,data):
        self.policy.require(p,"plan",1)
        goal=cap(data["goal"],900)
        limit=self.policy.limit(p,"plan",data.get("cap",2))
        if data.get("path") and data.get("auto") is True:
            self.policy.require(p,"files",4,limit)
            ext=workspace.check(data["path"])
            op="pdf" if ext==".pdf" else "markdown" if ext==".md" else "statistics" if re.search(
                r"(?i)Wörter|Zeilenanzahl|Statistik",goal) else "text"
            data=dict(data,app=op,program=None)
            if self.python and self.policy.limit(p,"python",limit)>=4:
                data["program"]=programs.choose(self.db,p,goal)
        recipe=self.recipe(p,data) if data.get("path") else {}
        if data.get("compare") is True:
            if recipe:
                raise ValueError()
            recipe={"compare":True}
        ident=self.plan.create(p,goal,data.get("criterion",""),data.get("grounded") is True,recipe,
                               limit,data.get("format",""))
        self.plan.start(p,ident)
        self.last_state.add((p,ident))
        return {"id":ident,"text":f"Auftrag {ident} angenommen. Details unter Projekte → Aufträge."}

    async def answer(self,req,p,text,*,automatic=None):
        if automatic is None:
            result=await self.plan.ask(p,text)
        else:
            try:
                result = await self.automatic_lookup(automatic, "autoDocs", self.plan.ask(p,text))
                if automatic["project"] != p or not self.front.session_valid(automatic):
                    raise ValueError()
            except ValueError:
                return fail(403, "Automatische Projektsuche nicht mehr freigegeben.")
        return await self.send_result(req,{"text":result["answer"],"refs":result["refs"]})

    @staticmethod
    async def automatic_lookup(session, option, request):
        """Only the child lookup is cancellable by the corresponding switch."""
        task = asyncio.create_task(request)
        session["autoLookup"] = (option, task)
        try:
            result = await task
            if not session.get(option):
                raise ValueError()
            return result
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            raise ValueError() from None
        finally:
            session.pop("autoLookup", None)

    async def command(self,req,session,match,source):
        if session["private"] or (source!="typed" and not (source=="voice" and session["voiceMemory"])):
            return fail(403,"Projektfunktion nur für freigegebene Eingaben verfügbar.")
        p=session["project"]
        op=(match[1] or match[2]).lower()
        if op in ("werkzeug","skill"):
            self.policy.check(p,"design" if op=="werkzeug" else "run")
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
            self.policy.check(p,"design")
            ident=programs.draft(self.db,p,"Werkzeug "+secrets.token_hex(3),spec)
            await programs.test(self.db,p,ident)
            data={"text":"Entwurf geprüft. Vor dem Einsatz unter Projekte → Python-Skills freigeben."}
        else:
            return await self.answer(req,p,text)
        return await self.send_result(req,data)

    async def send_result(self,req,data):
        out=sse_response(req)
        await out.prepare(req)
        await send(out,{"route":"desk"})
        await send(out,data)
        await send(out,b"[DONE]")
        return out

    def preview(self,p,s,data):
        action=data["action"]
        model_control.check_action(self,p,s,action)
        ident=data.get("id")
        detail=""
        payload={"id":ident}
        if action in ("modelPolicy","modelRetest"):
            payload,detail=model_control.prepare(self,p,data,data["report"],session=s)
        elif action=="policy":
            self.require_owner_session(p,s)
            n=data["level"]
            limits=self.policy.validate(n,data["tools"])
            epoch=self.policy.view(p)["epoch"]
            if "epoch" in data and (type(data["epoch"]) is not int or data["epoch"]!=epoch):
                raise authority.Denied("Projektgrenzen wurden inzwischen geändert. Bitte neu laden.")
            keep=self.retained_settings(p,n,limits)
            payload={"level":n,"tools":limits,"keep":keep,"epoch":epoch}
            if self.policy.unchanged(p,n,limits):
                effect="Grenzen unverändert. Arbeitszeiten und Freigaben bleiben erhalten."
            else:
                effect="\n".join((
                    "Aktiver Lernmodus und gültige Browserfreigaben bleiben erhalten." if "learning" in keep else
                    "Der Lernmodus endet in diesem Projekt. Die dauerhafte Lernfreigabe für alle Browser dieses "
                    "Projekts wird aufgehoben. Bereits gelernte Beispiele werden dadurch nicht gelöscht.",
                    "Gültige Standortoptionen bleiben erhalten." if "locations" in keep else
                    "Standorte bleiben gespeichert. Automatische Standortabrufe und Standortwarnungen werden "
                    "abgeschaltet. Präzise Nutzung und automatische Routen werden deaktiviert.",
                    "Gültige Arbeitszeiten und Planoptionen bleiben erhalten." if "hours" in keep else
                    "Arbeitszeiten, Warnungen und Planaktualisierung werden zurückgesetzt.",
                    "Gültige Morgenroutinen bleiben erhalten." if "morning" in keep else
                    "Morgenroutinen werden zurückgesetzt.",
                    "Hintergrundaufträge werden unterbrochen. Eigeninitiative und Stimmprüfung erneut aktivieren."))
                if keep:
                    if "learning" not in keep:
                        reason=("Erweiterte Sprachrechte" if min(n,limits["speakers"])>self.policy.limit(p,"speakers")
                                else "Aufträge auf 4 bei gewählter Schattenbewertung")
                        effect=reason+" erfordern eine neue Lernfreigabe.\n"+effect
                    effect=("Nur bereits gültige Einstellungen bleiben im bestätigten Umfang erhalten. "
                            "Gesperrte Standortoptionen werden deaktiviert.\n"+effect)
                if grant:=dialog_learning.system_grant(self.db):
                    effect=effect.replace("Aktiver Lernmodus","Aktiver persönlicher Lernmodus").replace(
                        "Der Lernmodus endet","Der persönliche Lernmodus endet").replace(
                        "eine neue Lernfreigabe","eine neue persönliche Lernfreigabe")
                    scope=("Die Erfassung gilt für alle Projektstufen, auch Stufe 0. Eingangsrechte bleiben wirksam."
                           if grant["allLevelsSince"] is not None else
                           "Die Erfassung folgt den neuen Projektgrenzen und den zugelassenen Eingängen.")
                    effect="Der systemweite Lernmodus bleibt eingeschaltet. "+scope+"\n"+effect
            labels=", ".join(f"{authority.TOOL_NAMES[k]} {v}" for k,v in limits.items())
            credential=("die zuvor eingegebene Admin-PIN oder den B1-Anmeldecode" if
                        isinstance(self.device_admin(p,s),device_admin.Admin) else "den zuvor eingegebenen Anmeldecode")
            detail=f"Autonomie {n}\n{effect}\nObergrenzen {labels}\nBeim Bestätigen prüft JARVIS {credential}."
        elif action in ("share","unshare"):
            target=memory.project(data["target"])
            row=self.db.execute("SELECT body FROM items WHERE project=? AND id=? AND kind<>'episode'",(p,ident)).fetchone()
            if not row or target==p:
                raise ValueError()
            payload.update(target=target,body=row[0])
            detail=("Lesefreigabe an " if action=="share" else "Lesefreigabe widerrufen für ")+target+"\n"+row[0]
        elif action=="monitor" and self.automation and self.front.research_enabled:
            self.policy.require(p,"rules")
            term,mode,period=webreports.monitor(self.db,p,data)
            payload.update(term=term,mode=mode,period=period)
            detail=f"Öffentliche Websuche alle {period//3600} Stunden · {mode}\n{term}\nInklusive Suchvarianten mit festen Zusätzen."
        elif action=="unwatch":
            r=self.db.execute("SELECT term FROM monitors WHERE id=? AND project=?",(ident,p)).fetchone()
            if not r:
                raise ValueError()
            detail="Öffentliche Beobachtung löschen · "+r[0]
        elif action=="clearPast":
            detail="Frühere Werte des Projektgedächtnisses löschen."
        elif action=="import":
            name=cap(data["path"],120)
            if (not self.writes or "/" in name or workspace.check(name) not in
                    (".pdf",".docx",".xlsx",".pptx",".txt",".md",".csv",".rst",".json")):
                raise ValueError()
            blob=base64.b64decode(data["data"],validate=True)
            if not 0<len(blob)<=workspace.LIMIT or self.files.current(p,name) is not None:
                raise ValueError()
            payload={"path":name,"blob":blob}
            detail=f"Neue Datei im Projektordner ablegen · {name} · {len(blob)} Byte\nSHA-256 {workspace.digest(blob)}"
        elif action in ("write","patch","publish"):
            name=cap(data["path"],400)
            body=data["body"]
            if not isinstance(body,str) or not body or "\0" in body:
                raise ValueError()
            if len(body.encode())>workspace.TEXT_LIMIT:
                raise workspace.EditorError("Text zu groß. Höchstens 128.000 UTF-8-Bytes speichern.")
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
                    raw=self.files.current(p,name)
                    if raw is None or workspace.digest(raw)!=data.get("sourceHash"):
                        raise workspace.EditorError("Patchquelle fehlt oder wurde geändert. Aktuellen Stand vergleichen, Entwurf als Kopie sichern und Quelle neu öffnen.")
                    old=raw.decode("utf-8")
                    body=workspace.editor_text(raw,body)
                    if old==body or len(old)>128000:
                        raise ValueError()
                    lines=difflib.unified_diff(old.splitlines(True),body.splitlines(True),
                                              fromfile="a/"+name,tofile="b/"+name)
                    body="".join(line if line.endswith("\n") else line+"\n\\ No newline at end of file\n"
                                 for line in lines)
                    if len(body.encode())>workspace.TEXT_LIMIT:
                        raise workspace.EditorError("Patch zu groß. Die gesamte Differenz darf höchstens 128.000 UTF-8-Bytes enthalten.")
                    name=name+".patch"
                workspace.check(name,True)
                old=self.files.current(p,name)
                if old is not None and len(old)>workspace.TEXT_LIMIT:
                    raise workspace.EditorError("Zieldatei größer als 128.000 Bytes. Kurze Kopie unter neuem Namen speichern.")
                expected=workspace.digest(old) if old is not None else None
                if data.get("expected") is not None and data["expected"]!=expected:
                    raise workspace.EditorError("Zieldatei fehlt oder wurde geändert. Aktuellen Stand vergleichen, Entwurf als Kopie sichern und Quelle neu öffnen.")
                if action=="write" and old is not None and data.get("expected") is not None:
                    body=workspace.editor_text(old,body)
                detail=("Neu anlegen" if old is None else "Vorhandene Datei ersetzen")+f" · {name}\n\n{body}"
                payload={"path":name,"body":body,"expected":expected}
                if action=="patch":
                    payload["source"]=(data["path"].strip(),data["sourceHash"])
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
            detail=("Verknüpfung im Projekt "+p+" lösen?\n"+self.shelf.note_label(p,ident)
                    +"\nDie ursprüngliche Notiz bleibt erhalten.")
        elif action=="permit" and self.python:
            if programs.get(self.db,p,ident)["status"]!="aktiv":
                raise ValueError()
            flags=[data[k] for k in ("plans","timers","auto")]
            if not all(type(v) is bool for v in flags) or flags[2] and not flags[0]:
                raise ValueError()
            payload["flags"]=flags
            detail=f"Python #{ident} · Aufträge {flags[0]} · Regeln {flags[1]} · automatische Auswahl {flags[2]}"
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
            if action=="resumeTimer":
                self.schedule.require_rule(p,row["event"],row["kind"],row["program"])
            detail={"pauseTimer":"Regel pausieren","resumeTimer":"Regel aktivieren",
                    "removeTimer":"Regel löschen"}[action]+" · "+row["body"]
        elif action in ("saveResult","undo"):
            if not self.writes:
                raise ValueError()
            row=self.plan.get(p,ident)
            if action=="undo":
                if not row["artifact"]:
                    raise ValueError()
                payload.update(path=row["artifact"],sha=row["digest"])
                detail="Unveränderte Ausgabe entfernen · "+row["artifact"]
            else:
                self.policy.manual_require(p,"files",2,row["cap"])
                blob=self.output(p,ident,data["format"])
                payload.update(format=data["format"],sha=workspace.digest(blob))
                detail=f"Neue {data['format']}-Datei im Projektordner Ergebnisse · {len(blob)} Byte\n"+row["result"]
        elif action=="deletePlan":
            detail="Auftrag und gespeicherte Ergebnisse löschen\n"+self.plan.get(p,ident)["goal"]
        elif action=="clearAlerts":
            alerts=self.db.execute("SELECT id,seen FROM alerts WHERE project=? ORDER BY id",(p,)).fetchall()
            payload["alerts"]=[row[0] for row in alerts]
            unread=sum(not row[1] for row in alerts)
            detail=(f"Hinweise im Projekt löschen · {len(alerts)} insgesamt, davon {unread} ungelesen. "
                    "Später eingehende Hinweise bleiben erhalten.")
        else:
            raise ValueError()
        token=secrets.token_hex(20)
        s["deskPending"]=(p,token,time.monotonic()+90,action,payload,self.revision.get(p,0))
        return {"token":token,"preview":p+"\n"+detail}

    async def test_program(self, p, ident):
        operator = manual.session(self, p)
        if not operator:
            return await programs.test(self.db,p,ident)

        def verify():
            if not manual.active(self.policy, p):
                raise authority.Denied("Adminzugang beendet. Bitte erneut prüfen.")

        return await programs.test(self.db,p,ident,verify=verify)

    async def confirm(self,p,s,data):
        saved=s.pop("deskPending",None)
        if not saved or saved[0]!=p or saved[1]!=data.get("token") or time.monotonic()>saved[2]:
            raise ValueError()
        _,_,_,action,a,_=saved
        admin_preview = s.pop("adminPreview", None)
        if admin_preview and admin_preview[0] is saved and self.device_admin(p, s) is not admin_preview[1]:
            raise authority.Denied("Adminzugang beendet. Bitte erneut prüfen.")
        if saved[5]!=self.revision.get(p,0):
            if action=="inventory":
                raise inventory.Changed("Inventarstand oder Freigabe geändert. Bitte erneut prüfen.")
            if action=="operate" and a["kind"] in ("card","purge") and a["id"]:
                self.ops.require(p,a)
                personal.get(self.db,p,a["id"],editing=True)
                raise personal.CardChanged()
            raise ValueError()
        if action=="location":
            return self.locations.commit(p,s,a,data)
        if action=="operate":
            return await self.ops.commit(p,a,data)
        if action=="initiative":
            return self.initiative.commit(p,s,a,data)
        if action=="mission":
            result=self.board.commit(p,s,a,data)
            return await result if asyncio.iscoroutine(result) else result
        if action=="assistance":
            return self.assistance.commit(p,s,a,data)
        if action=="inventory":
            return self.inventory.commit(p,s,a,data)
        if action=="life":
            return self.life.commit(p,s,a,data)
        if action=="world":
            return await self.world.commit(p,s,a,data)
        if action=="survey":
            return await self.vacuum.survey.commit(p,s,a,data)
        if action=="house":
            return self.house.commit(p,s,a,data)
        if action=="adapter":
            return await self.adapters.commit(p,s,a,data)
        if action=="discovery":
            return self.discovery.commit(p,s,a,data)
        if action=="equipment":
            return await self.equipment.commit(p,s,a,data)
        if action=="tuya":
            return await self.tuya.commit(p,s,a,data)
        if action=="shelly":
            return await self.shelly.commit(p,s,a,data)
        if action=="wled":
            return await self.wled.commit(p,s,a,data)
        if action=="vacuum":
            return await self.vacuum.commit(p,s,a,data)
        if action=="nodes":
            return await self.nodes.commit(p,s,a,data)
        if action=="partner":
            return await self.partner.commit(p,s,a,data)
        ident=a.get("id")
        result={"text":"Erledigt."}
        model_control.check_action(self,p,s,action)
        if action in ("modelPolicy","modelRetest"):
            return await model_control.commit(self,p,s,action,a,data.get("code",""))
        if action=="policy":
            self.require_owner_session(p,s)
            if any(other is not s and other.get("project")==p and other.get("busy")
                   for other in self.front.sessions.values()):
                raise ValueError()
            authority.credentials(self.front,data.get("code",""))
            if (self.policy.view(p)["epoch"]!=a["epoch"]
                    or self.retained_settings(p,a["level"],a["tools"])!=a["keep"]):
                raise authority.Denied("Projekt oder Freigaben geändert. Bitte erneut prüfen.")
            if not self.set_policy(p,a["level"],a["tools"]):
                return {"text":"Autonomie unverändert."}
            return {"text":"Autonomie aktualisiert."}
        if action in ("share","unshare"):
            if not self.db.execute("SELECT 1 FROM items WHERE project=? AND id=? AND body=? AND kind<>'episode'",
                                   (p,ident,a["body"])).fetchone():
                raise ValueError()
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO shared VALUES(?,?)" if action=="share" else
                                "DELETE FROM shared WHERE item=? AND target=?",(ident,a["target"]))
            for other in self.front.sessions.values():
                if other.get("project")==a["target"]:
                    knowledge.reset(other)
        elif action=="monitor" and self.automation and self.front.research_enabled:
            self.policy.require(p,"rules")
            with self.db:
                self.db.execute("INSERT INTO monitors(project,term,mode,period,due) VALUES(?,?,?,?,?)",
                                (p,*webreports.monitor(self.db,p,a),int(time.time())))
        elif action=="unwatch":
            with self.db:
                self.db.execute("DELETE FROM monitors WHERE project=? AND id=?",(p,ident))
        elif action=="clearPast":
            with self.db:
                self.db.execute("""DELETE FROM items WHERE project=? AND kind='episode' AND EXISTS
                      (SELECT 1 FROM past WHERE project=? AND
                      (instr(items.body,past.body)>0 OR instr(items.answer,past.body)>0))""",(p,p))
                self.db.execute("DELETE FROM past WHERE project=?",(p,))
        elif action=="import":
            sha=self.files.upload(p,a["path"],a["blob"])
            indexable=workspace.check(a["path"]) not in workspace.ARTIFACTS
            scan=indexable and bool(self.shelf.epoch(p))
            hint=("PPTX bleibt außerhalb des Suchindex." if not indexable else
                  "Der Index wird aktualisiert." if scan else
                  "Für die Suche unter „Wissen“ auf „Ordner freigeben“ klicken.")
            result={"text":"Datei importiert. "+hint,"hash":sha,"scan":scan}
        elif action in ("write","patch"):
            if action=="patch":
                source,digest=a["source"]
                raw=self.files.current(p,source)
                if raw is None or workspace.digest(raw)!=digest:
                    raise workspace.EditorError("Patchquelle seit der Vorschau geändert. Bitte neu öffnen und Änderungen abgleichen.")
            sha=self.files.write(p,a["path"],a["body"],a["expected"])
            result={"text":"Gespeichert und geprüft · "+a["path"],"hash":sha}
            if action=="write":
                result["textFormat"]=workspace.text_format(a["body"].encode())
        elif action=="publish":
            result=await self.github(a)
        elif action in ("enable","rescan"):
            if action=="enable":
                with self.files.directory(p,create=True):
                    pass
                if not self.shelf.epoch(p):
                    # Older installations may still have a due event from a removed index.
                    self.schedule.discard_file_events(p)
                self.shelf.enable(p)
            else:
                with self.db:
                    self.db.execute("DELETE FROM docs WHERE project=? AND state<>'bereit' AND stamp<>'note'",(p,))
            result={"text":"Ordner freigegeben. Der Index wird im Hintergrund aktualisiert."}
        elif action=="disable":
            for other in self.front.sessions.values():
                if other["project"]==p:
                    self.revoke_search(other, "autoDocs")
            with self.db:
                self.board.stop(p)
                self.schedule.discard_file_events(p)
                self.db.execute("DELETE FROM shelves WHERE project=?",(p,))
                self.db.execute("DELETE FROM docs WHERE project=? AND stamp<>'note'",(p,))
        elif action=="note":
            if not self.front.db.execute("SELECT 1 FROM notes WHERE id=? AND body=?",(ident,a["body"])).fetchone():
                raise ValueError()
            self.shelf.notes(p,ident,a["body"])
        elif action=="unlink":
            with self.db:
                self.db.execute("DELETE FROM docs WHERE project=? AND id=? AND stamp='note'",(p,ident))
        elif action=="permit" and self.python:
            if programs.get(self.db,p,ident)["status"]!="aktiv":
                raise ValueError()
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO program_rights VALUES(?,?,?,?)",(ident,*a["flags"]))
        elif action in PROGRAM_ACTIONS:
            if programs.get(self.db,p,ident)["status"]!=a["status"]:
                raise ValueError()
            if action=="activate":
                await self.test_program(p,ident)
            self.policy.manual_require(p,"python")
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
                    if action=="resumeTimer":
                        self.schedule.require_rule(p,t["event"],t["kind"],t["program"])
                    self.db.execute("UPDATE timers SET enabled=? WHERE project=? AND id=?",
                                    (int(action=="resumeTimer"),p,ident))
        elif action=="saveResult":
            result={"text":self.save_result(p,ident,a["format"],expected=a["sha"])}
        elif action=="undo":
            row=self.plan.get(p,ident)
            if not self.writes or a["path"]!=row["artifact"] or a["sha"]!=row["digest"]:
                raise ValueError()
            self.files.undo(p,row["artifact"],row["digest"])
            with self.db:
                self.db.execute("UPDATE plans SET artifact='',digest='' WHERE id=?",(ident,))
        elif action=="deletePlan":
            if self.plan.executing.get(p,(None,))[0]==ident:
                raise ValueError()
            with self.db:
                self.db.execute("DELETE FROM plans WHERE project=? AND id=?",(p,ident))
        elif action=="clearAlerts":
            with self.db:
                self.db.executemany("DELETE FROM alerts WHERE project=? AND id=?",
                                    [(p,i) for i in a["alerts"]])
        self.revision[p]=self.revision.get(p,0)+1
        self.schedule.log(p,action)
        return result

    @staticmethod
    def revoke_search(s, option):
        s.pop(option, None)
        s.get("searchVersions", {}).pop(option, None)
        current = s.get("autoLookup")
        if current and current[0] == option:
            current[1].cancel()

    def search_options(self, p, s):
        versions = s.setdefault("searchVersions", {})
        for option in SEARCH_OPTIONS:
            if option not in versions:
                versions[option] = secrets.token_hex(12)
        return dict(project=p, autoDocs=bool(s.get("autoDocs")),
                    autoResearch=bool(public_lookup.session_grant(self,p,s)),
                    searchVersions=versions, canResearch=public_lookup.enabled(self,p))

    def change_search(self, p, s, data):
        option, enabled = data["action"], data.get("enabled")
        if (data.get("project") != p or s["project"] != p or s["private"] or self.front.remote
                or not self.front.session_valid(s)):
            return fail(409, "Projekt oder Anmeldung geändert. Suchoptionen neu laden.")
        if type(enabled) is not bool:
            return fail(422, "Suchoption prüfen.")
        if enabled:
            # Concurrent grants are limited to a local find. A revoke always takes precedence,
            # including over a delayed enable sent with an older browser view.
            if s["busy"] and not s.get("finding"):
                return fail(409, "Erst die laufende Anfrage beenden.")
            if "version" in data and data["version"] != self.search_options(p, s)["searchVersions"][option]:
                return fail(409, "Suchoption wurde geändert. Bitte erneut prüfen.")
            if option == "autoResearch":
                if not self.search_options(p, s)["canResearch"]:
                    return fail(422, "Websuche und Recherche ab Stufe 2 prüfen.")
                s.pop("publicSearchOff",None)
                s[option] = (p, self.policy.view(p)["epoch"])
            else:
                self.policy.check(p, option)
                s[option] = True
            s.get("searchVersions", {}).pop(option, None)
        else:
            if option=="autoResearch":
                s["publicSearchOff"]=True
            self.revoke_search(s, option)
        value = "ein" if enabled else "aus"
        title = "Öffentliche Nachsuche" if option == "autoResearch" else "Automatische Projektsuche"
        return web.json_response(dict(self.search_options(p, s), text=f"{title} für dieses Gespräch {value}."))

    async def dispatch(self, p, s, a):
        selected = self.device_admin(p, s)
        previous = s.get("deskPending")
        direct = manual.direct(s, selected, a)
        with manual.controls(self, p, s, direct=direct):
            reply = await self._dispatch(p, s, a)
            if direct and self.device_admin(p, s) is not selected:
                # These completed writes deliberately reset every project
                # conversation, including the operator. Return just a receipt.
                if (a["action"] == "confirm" and previous and previous[3] == "partner"
                        and previous[4]["op"] in {"remember", "forget", "erase"}
                        and not s.get("deviceAdmin")):
                    return {"text": "Bestätigt. Bitte die Verwaltung erneut öffnen."}
                if s.get("deskPending") is not previous:
                    s.pop("deskPending", None)
                raise authority.Denied("Adminzugang beendet. Bitte erneut prüfen.")
        pending = s.get("deskPending")
        if pending and pending is not previous and (device_admin.device_preview(pending)
                or selected and (direct or device_admin.settings_preview(pending))):
            s.pop("adminPreview", None)
            if selected:
                if self.device_admin(p, s) is not selected:
                    s.pop("deskPending", None)
                    raise authority.Denied("Adminzugang beendet. Bitte erneut prüfen.")
                s["adminPreview"] = (pending, selected, direct)
        return reply

    async def _dispatch(self,p,s,a):
        op=a["action"]
        ident=a.get("id")
        if op=="stationDecision":
            return await device_panel.decide(self,p,s,a)
        if op=="deviceRights":
            return await self.rights.request(p,s,a)
        if op=="deviceSetup":
            return self.change_device_setup(p,s,a)
        if op=="older":
            self.policy.check(p,"inspect")
            if a.get("before") is None:
                raise ValueError()
            return self.page(p,a.get("list"),a["before"])
        if op=="location":
            return await self.locations.request(p,s,a)
        if op=="assistance":
            if a["verb"]=="trial":
                return await self.assistance.trial(p,s,a)
            return self.assistance.request(p,s,a)
        if op=="inventory":
            if a["verb"] in ("scan", "photo"):
                return await inventory.catalog.capture(self.inventory,p,s,a)
            return self.inventory.request(p,s,a)
        if op=="life":
            return await self.life.request(p,s,a)
        if op=="world":
            return await self.world.request(p,s,a)
        if op=="survey":
            return await self.vacuum.survey.request(p,s,a)
        if op=="house":
            return await self.house.request(p,s,a)
        if op=="adapter":
            return self.adapters.request(p,s,a)
        if op=="discovery":
            return self.discovery.request(p,s,a)
        if op=="equipment":
            return await self.equipment.request(p,s,a)
        if op=="tuya":
            return await self.tuya.request(p,s,a)
        if op=="shelly":
            return await self.shelly.request(p,s,a)
        if op=="wled":
            return await self.wled.request(p,s,a)
        if op=="vacuum":
            return await self.vacuum.request(p,s,a)
        if op=="nodes":
            return await self.nodes.request(p,s,a)
        if op=="partner":
            return await self.partner.request(p,s,a)
        if op=="mission":
            if a.get("verb")=="visual":
                from .delegation.visual import screen
                return await screen(self.board,p,s,a["value"])
            if a.get("verb")=="suggest":
                return await self.board.suggest(p,s,a["value"])
            return self.board.request(p,s,a)
        if op=="missionPause":
            return self.board.pause(p,s,a)
        if op=="emergency":
            return self.initiative.emergency(p)
        if op=="initiativePause":
            return self.initiative.pause(p,a.get("minutes"))
        if op=="initiative":
            return self.initiative.preview(p,s,a)
        if op=="endVision":
            session=s.pop("eyeSession",None)
            if session:
                self.ops.vision.stop(p,session)
                pending=s.get("deskPending")
                if pending and pending[3]=="operate" and pending[4]["kind"] in operations.vision.ALL:
                    self.ops.discard(s,"Verworfen")
            return {"text":"Bildverarbeitung gestoppt."}
        if op=="operate":
            return await self.ops.request(p,s,a)
        model_control.check_action(self,p,s,op)
        if op in ("modelPolicy","modelRetest"):
            report=await model_control.checked_report(self,p,s,op)
            return self.preview(p,s,dict(a,report=report))
        if op=="halt" and self.policy.stopped:
            return {"text":"Globaler Notstopp bereits aktiv."}
        if op=="halt":
            self.set_policy(p,0,self.policy.view(p)["tools"],halt=True)
            text="Projekt angehalten. Nur Beobachtung aktiv."
            if self.dialog_learning.system_active(p):
                text+=" Der systemweite Lernmodus bleibt aktiv. Zum Ausschalten die Verwaltung öffnen."
            return {"text":text}
        if op=="confirm":
            return await self.confirm(p,s,a)
        if op=="discard":
            self.ops.discard(s,"Verworfen")
            return {"text":"Verworfen."}
        if op=="scan":
            return {"changes":await self.scan(p,25)}
        if op=="find":
            term=str(a.get("term",""))[:300]
            return {"refs":await self.plan.evidence(p,term) if term else [],"edges":self.shelf.graph(p,term)}
        if op=="ask":
            return await self.plan.ask(p,cap(a["term"],900))
        if op=="start":
            result=await self.start(p,a)
            if a.get("compare") is True and a.get("format")=="xlsx" and not s.get("private") and s.get("project")==p:
                self.initiative.remember(p,"comparison")
            return result
        if op=="report":
            self.policy.manual_require(p,"research",2)
            result=await webreports.report(self.front,public_lookup.term(a["term"],p))
            self.policy.manual_require(p,"research",2)
            return result
        if op=="download":
            return {"blob":base64.b64encode(self.output(p,ident,a["format"])).decode()}
        if op=="inspect":
            return self.plan.get(p,ident)
        if op=="retry":
            self.plan.start(p,ident)
            self.last_state.add((p,ident))
            return {"text":"Auftrag erneut eingereiht."}
        if op=="cancel":
            row=self.plan.get(p,ident)
            if row["status"] not in ("Wartet","Läuft"):
                raise ValueError()
            with self.db:
                self.db.execute("UPDATE plans SET status='Abgebrochen' WHERE id=?",(ident,))
            if self.plan.executing.get(p,(None,))[0]==ident:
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
            frame=await operations.vision.sanitize(dict(image=a["png"]))
            if frame["risk"]:
                raise ValueError()
            return {"text":frame["ocr"][:4000],"label":f"Texterkennung · flüchtig · {frame['masked']} geschwärzt"}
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
            ids=a.get("ids")
            if (not isinstance(ids,list) or not 1<=len(ids)<=100
                    or any(type(i) is not int or not 0<i<2**63 for i in ids) or len(set(ids))!=len(ids)):
                raise ValueError()
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                present={r[0] for r in self.db.execute("SELECT id FROM alerts WHERE project=?",(p,))}
                if not set(ids)<=present:
                    raise ValueError()
                self.db.executemany("UPDATE alerts SET seen=1 WHERE project=? AND id=?",[(p,i) for i in ids])
            return {"text":"Gelesen"}
        if op in ("design","test","run"):
            if not self.python:
                raise ValueError()
            if op=="design":
                goal=cap(a["goal"],500)
                if not memory.safe(goal) or shelf.SENSITIVE.search(a.get("sample","")):
                    raise ValueError()
                # A manual draft can use deterministic blocks without enabling inference.
                if self.policy.limit(p,"python") >= 1:
                    spec=await self.plan.design(goal)
                else:
                    spec=programs.validate(programs.rules(goal))
                self.policy.check(p,"design",manual=True)
                ident=programs.draft(self.db,p,cap(a["name"],48),spec,a.get("sample",""),a.get("expected"))
            if op=="run":
                return {"text":await programs.apply(self.db,p,ident,a["body"])}
            row=await self.test_program(p,ident)
            return {"text":str(row["tests"])+" Tests bestanden. Freigabe erforderlich."}
        return self.preview(p,s,a)

    async def api(self, req, s):
        # A read of the operator's workspace must not change the stored policy
        # or the capabilities of a chat/voice request sharing the session.
        if req.method == "GET":
            project = s["project"]
            with manual.controls(self, project, s) as grant:
                response = await self._api(req, s)
                if grant and self.device_admin(project, s) is not grant:
                    return fail(403, "Adminzugang beendet. Bitte erneut prüfen.")
                return response
        return await self._api(req, s)

    async def _api(self,req,s):
        if req.method=="POST" and s["private"] and not self.front.remote:
            data=await req.json()
            if isinstance(data,dict) and data.get("action")=="emergency":
                return web.json_response(self.initiative.emergency(s["project"]))
        if s["private"] or self.front.remote:
            return fail(403,"Im privaten oder externen Modus gesperrt.")
        p=s["project"]
        if req.method=="GET":
            if "day" in req.query:
                # Navigation must not replace a pending approval from the editor.
                a=dict(kind="events",start=req.query["day"],days=1,cap=0)
                try:
                    if not a["start"]:
                        raise ValueError()
                    q=self.ops.intent(p,a,s)
                    result=await self.ops.read(p,q,a)
                    self.ops.require(p,q)
                except ERRORS:
                    return fail(422,"Kalendertag oder Freigabe prüfen.")
                return web.json_response(dict(project=p,epoch=q["epoch"],**result))
            options = self.search_options(p, s)
            if "apartment" in req.query:
                from . import apartment
                try:
                    result = await apartment.live(self,p,s,req.query)
                    return web.json_response(result,headers={"Cache-Control":"no-store"})
                except ERRORS:
                    return fail(403,"Wohnungsplan nicht verfügbar. Freigaben und Projekt prüfen.",reason="apartmentUnavailable")
            if req.query.get("house")=="1":
                return web.json_response({"project":p,"house":self.house.state(p, setup=s)})
            if req.query.get("discovery")=="1":
                admin = self.device_admin(p,s)
                if admin:
                    await self.adapters.manual_catalog(p,s)
                    if self.device_admin(p,s) is not admin:
                        return fail(403,"Adminzugang beendet. Bitte erneut prüfen.")
                return web.json_response({"project":p,"discovery":self.discovery.state(p,setup=s),"shelly":self.shelly.state(p,s),"tuya":self.tuya.state(p,s),"adapters":self.adapters.state(p,setup=s)})
            if req.query.get("wled")=="1":
                return web.json_response({"project":p,"wled":self.wled.state(p,setup=s)})
            if req.query.get("search") == "1":
                return web.json_response(options)
            try:
                report=await model_status.query(self.front)
                if report.get("enabled"):
                    prefs=model_control.settings(self,p)
                    report["policy"]=prefs
                    report["routes"]={task:vars(model_control.choose(report,prefs,task))
                                      for task in ("dialog","voice","logic","selection")}
                    if prefs["effective"]==1:
                        for task,route in report["routes"].items():
                            route["suggestion"]=model_control.choose(report,dict(prefs,effective=3),task).name
                    report["speech"]=await model_status.speech(self.front)
            except ERRORS:
                report={}
            return web.json_response({**self.state(p,session=s), **options, "modelManagement":report,
                                      "consoleSignals":self.console_signals(p)})
        data=await req.clone(client_max_size=12*1024*1024).json()
        if not isinstance(data,dict):
            raise ValueError()
        if data.get("project") == p:
            try:
                if data.get("action") in ("confirm", "dialogLearning", "deviceSetup", "deviceRights",
                                           "stationDecision", "location"):
                    await device_admin.confirm_pin(self, p, s, data)
                elif data.get("action") == "mission" and data.get("verb") in ("watchDetail", "watchRead"):
                    await device_admin.confirm_pin(self, p, s, data.get("value"))
            except ERRORS:
                return fail(403, "Eigene Admin-PIN und Freigabe prüfen. Nach fünf Fehlversuchen fünf Minuten warten.")
        if data.get("action")=="dialogLearning":
            try:
                return self.dialog_learning.response(req,p,s,data)
            except dialog_learning.ERRORS:
                return fail(422,"Lernmodus gesperrt. Bitte Projekt, Freigabe, Anmeldecode und Eingabe prüfen.")
        if data.get("action") in SEARCH_OPTIONS:
            # Do not acquire or release the busy flag of the original request.
            return self.change_search(p, s, data)
        if data.get("action")=="emergency":
            return web.json_response(self.initiative.emergency(p))
        if data.get("action")=="lifeStop" and data.get("project")==p:
            if "ref" in data:
                return web.json_response(self.life.unwatch(p,data["ref"]))
            return web.json_response(self.life.halt(p))
        if data.get("action")=="worldStop" and data.get("project")==p:
            try:
                return web.json_response(self.world.halt(p,data["verb"],data.get("name","")))
            except ERRORS:
                return fail(422,"Freigabe prüfen.")
        if data.get("action")=="wledStop" and data.get("project")==p:
            try:
                self.rights.browser(p,s,"wled",self.wled.get(p,data["device"]))
                return web.json_response(await self.wled.stop(p,data["device"]))
            except ERRORS:
                return fail(422,"WLED · Ausschalten nicht bestätigt. Bitte vor Ort prüfen.")
        if data.get("action")=="vacuumStop" and data.get("project")==p:
            try:
                return web.json_response(await self.vacuum.halt(p,data["device"]))
            except ERRORS:
                return fail(422,"Roboter prüfen. STOP unbestätigt.")
        if data.get("action")=="nodeStop" and data.get("project")==p:
            try:
                return web.json_response(self.nodes.stop(p,data["device"]))
            except ERRORS:
                return fail(422,"Gerät nicht verfügbar.")
        if data.get("project")!=p or s["busy"] and data.get("action") not in ("halt","endVision","initiativePause","missionPause"):
            return fail(409,"Projekt prüfen oder laufende Anfrage beenden.")
        if data.get("action")=="missionPause":
            try:
                return web.json_response(self.board.pause(p,s,data))
            except ERRORS:
                return fail(422,"Auftrag nicht verfügbar.")
        if data.get("action") in ("halt","endVision","initiativePause"):
            if data.get("action")=="initiativePause" and "minutes" in data and (
                    type(data["minutes"]) is not int or not 5<=data["minutes"]<=1440):
                return fail(422,"Ruhezeit prüfen.")
            return web.json_response(await self.dispatch(p,s,data))
        confirming=data.get("action") in ("confirm","stationDecision") or (data.get("action")=="operate" and data.get("auto") is True)
        if confirming and p in self.issuing:
            return fail(409,"Eine Freigabe läuft bereits.")
        pending=s.get("deskPending") if data.get("action")=="confirm" else None
        kind=(pending[4].get("kind") if pending and pending[3]=="operate"
              else data.get("kind") if data.get("action")=="operate" else None)
        from .assistance import Problem as AssistanceProblem
        s["busy"]=True
        if data.get("action") == "find":
            s["finding"] = True
        if confirming:
            self.issuing.add(p)
        try:
            return web.json_response(await self.dispatch(p,s,data))
        except workspace.EditorError as error:
            return fail(422,str(error))
        except inventory.CodeProblem as error:
            return fail(422,str(error),reason="articleCode")
        except inventory.Changed as error:
            return fail(422,str(error),reason="inventoryChanged")
        except personal.cal.EmptySeries as error:
            return fail(422,str(error))
        except personal.CardMissing:
            return fail(422,"Die Karte wurde gelöscht oder fehlt in diesem Projekt.",reason="cardMissing")
        except personal.CardLinked:
            return fail(422,"Verknüpfungen zuerst lösen. Bei den betroffenen Einträgen unter „Verknüpfen mit“ "
                            "die Auswahl „Keine Verknüpfung“ speichern.",reason="cardLinked")
        except personal.CardChanged:
            return fail(422,"Der Stand hat sich geändert. Aktuellen Stand vergleichen und erneut prüfen.",
                        reason="cardChanged")
        except SensorWait as error:
            return fail(429,str(error),reason="adapterWait")
        except CadProblem as error:
            return fail(422,str(error))
        except AssistanceProblem as error:
            return fail(422,str(error),reason="assistanceConflict")
        except LessonEnded as error:
            return fail(422,str(error),reason="lessonEnded")
        except (agenda.RuleBlocked, LocationProblem, StandingProblem, SurveyError, SuggestionError, inventory.Problem, ActionBlocked, ComparisonFailed) as error:
            return fail(422,str(error))
        except ERRORS as error:
            if data.get("action")=="confirm" and (not pending or pending[2]<time.monotonic()):
                # The short confirmation window can expire while a lesson is still valid.
                demo=s.get("demo55")
                expired=not demo or demo["end"]<=time.monotonic()
                return fail(422,"Vorschau abgelaufen. Bitte erneut prüfen.",reason="contextExpired" if expired else None)
            # A stopped lesson must also clear the old draft in the browser.
            mission=data.get("action")=="mission" or pending and pending[3]=="mission"
            if mission and not s.get("demo55") and (data.get("verb") in ("show","learn") or
                                                    pending and pending[4].get("op")=="learn"):
                detail=f" {error}" if isinstance(error,authority.Denied) else ""
                return fail(422,"Lernfreigabe abgelaufen oder widerrufen."+detail+
                            " Bitte Rechte prüfen und Lernen neu starten.",reason="lessonEnded")
            if isinstance(error,authority.Denied):
                return fail(422,str(error))
            if data.get("action")=="location" or pending and pending[3]=="location":
                return fail(422,"Standortangaben, Quellen, Anmeldecode und Freigaben prüfen.")
            if data.get("action")=="assistance" or pending and pending[3]=="assistance":
                return fail(422,"Projektassistenz · Bitte Zuordnungen, Freigaben, Anmeldecode und Stand prüfen.")
            if data.get("action")=="inventory" or pending and pending[3]=="inventory":
                return fail(422,"Inventar · Eingaben, Anmeldecode, Freigaben und Datenstand prüfen.")
            if data.get("action")=="survey" or pending and pending[3]=="survey":
                return fail(422,"Vermessung · Eingaben, Anmeldecode, Freigaben und Datenstand prüfen. Vergleich neu laden.")
            if data.get("action")=="life" or pending and pending[3]=="life":
                return fail(422,"Persönliche Autonomie · Eingaben, Anmeldecode, Projektfreigaben und Datenstand prüfen.")
            if data.get("action")=="world" or pending and pending[3]=="world":
                if (data.get("action")=="world" and data.get("verb")=="session"
                        and isinstance(error,ValueError) and error.args==("Tätigkeit auswählen",)):
                    return fail(422,"Bitte Tätigkeit auswählen oder das Ziel eindeutiger formulieren.",reason="worldMode")
                return fail(422,"Arbeitsplatz · Eingaben, Projektfreigaben, Anmeldecode, Messwerte und Dienststatus prüfen.")
            if data.get("action")=="house" or pending and pending[3]=="house":
                return fail(422,"Hausautomation · Geräte, Szenen, Anmeldecode, Zeitfenster und Freigaben prüfen.")
            if data.get("action")=="adapter" or pending and pending[3]=="adapter":
                return fail(422,"Adapter · Beschreibung, Freigabe, Kennung oder Messung ungültig. Keine neue Version aktiviert.")
            if data.get("action")=="discovery" or pending and pending[3]=="discovery":
                return fail(422,"Geräteverzeichnis · Gerät, Raum, Freigabe und Code prüfen.")
            if pending and pending[3]=="equipment":
                return fail(422,"Receiverbefehl nicht bestätigt. Bitte Status lesen, bevor du es erneut versuchst.")
            if data.get("action")=="equipment":
                return fail(422,"Gerätezugriff prüfen. Status nicht bestätigt. Bitte nach fünf Sekunden erneut versuchen.")
            if data.get("action")=="tuya" or pending and pending[3]=="tuya":
                return fail(422,"Tuya · Zuordnung, Erreichbarkeit, Local Key und Freigabe prüfen. Bei unklarer Rückmeldung zuerst Status lesen.")
            if data.get("action")=="shelly" or pending and pending[3]=="shelly":
                return fail(422,"Shelly · Gerätekennung, Erreichbarkeit, Passwort, Freigaben und Code prüfen. Bei unklarer Rückmeldung zuerst Status lesen.")
            if data.get("action")=="wled" or pending and pending[3]=="wled":
                return fail(422,"WLED · Gerät, Stufen, Grenzen, Code und Verbindung prüfen.")
            if data.get("action")=="vacuum" or pending and pending[3]=="vacuum":
                verb=pending[4].get("op") if pending else data.get("verb")
                if verb=="setup":
                    return fail(422,"Sauger · Fund, lokale Freigabe und Version des Valetudo-Dienstes prüfen.")
                if verb=="register":
                    return fail(422,"Sauger · Neuer Zugang nicht bestätigt. Kennung, Fund, Anmeldecode und "
                                "Freigabe prüfen. Bei unklarer Rückmeldung zuerst die Verbindung prüfen.")
                if verb=="checkPair":
                    return fail(422,"Sauger · Keine passende aktuelle Meldung. Fund, MQTT-Kennung, TLS und "
                                "Freigabe prüfen. Auf neuen Status warten und Verbindung erneut prüfen.")
                if verb=="pair":
                    return fail(422,"Sauger · Bindung nicht möglich. Vorhandene MQTT-Kennung, Freigabe und "
                                "Verbindung zum B1-Dienst prüfen. Es wurde kein Fahrbefehl gesendet.")
                return fail(422,"Sauger · Freigabe, Ziel, Anmeldecode und aktuellen Gerätestatus prüfen. Unbestätigte Befehle nicht wiederholen.")
            if data.get("action")=="nodes" or pending and pending[3]=="nodes":
                return fail(422,"Geräte · Eingaben, Stufen, Anmeldecode, USB-Anschluss und Rückmeldung prüfen.")
            if data.get("action")=="partner" or pending and pending[3]=="partner":
                return fail(422,"Werkstatt · Eingaben, Abhängigkeiten, Testwerte, Rechte und Anmeldecode prüfen.")
            if mission:
                if isinstance(error,FactError):
                    return fail(422,str(error))
                return fail(422,"Projektauftrag abgelehnt. Eingaben, Quellenstand, Frist, Ressourcen und Freigabe prüfen.")
            if isinstance(kind,str) and kind in operations.vision.ALL:
                return fail(422,"Bildauftrag abgelehnt oder abgelaufen. Vorschau, Berechtigungen, Anmeldecode, "
                                "Bildformat und lokalen Dienst prüfen.")
            if kind in ("davScan","davApply","davBatch"):
                return fail(422,"Kalenderabgleich nicht bestätigt. Profil und Freigabe prüfen. "
                                "Vor einer weiteren Änderung den Serverstand neu vergleichen.")
            if kind in ("archive","resetCursor"):
                return fail(422,"Abrufstand, Profil und Freigabe prüfen. Bereits archivierte Pakete bleiben erhalten. "
                                "Bei geänderten Serverkennungen zuerst das Postfach prüfen.")
            if kind in ("deliver","light","homeStatus"):
                return fail(422,"Ausführung nicht bestätigt. Freigabe und Verbindung prüfen. "
                                "Vor einer Wiederholung den Zustand des Geräts oder des Postfachs prüfen.")
            return fail(422,"Aktion abgelehnt. Projekt, Eingaben, Quelle, Freigabe und Dienststatus prüfen.")
        finally:
            s.pop("finding", None)
            s["busy"]=False
            if confirming:
                self.issuing.discard(p)
