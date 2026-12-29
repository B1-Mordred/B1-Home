"""Owner-approved standing reads embedded in the existing project control center."""
import json
import secrets
import time
from .. import authority, personal
from ..initiative import signals
from .grammar import LABELS, PLANS, TOOLS, Problem, parse, phrase
from . import checks
from .worker import Worker, ACTIVE, SCHEMA, audit

VERBS={"watchCreate","watchPreview","watchResume","watchPause","watchDelete","watchDetail","watchRead"}
DAY=86400


def integer(value,lo=1,hi=2**63-1):
    if type(value) is not int or not lo<=value<=hi:
        raise Problem("Zahl außerhalb des erlaubten Bereichs.")
    return value


def tools(q):
    return ("delegation","memory","rules","plan",*TOOLS[q["kind"]],*(("speakers",) if q.get("actor") else ()))


def device_schedule(q,created=None):
    if q["kind"]!="devices":
        return ""
    if q["cap"]==3:
        return "Einmalige Prüfung ohne Kontrollmessung."
    if q.get("cadence")=="daily":
        clock="zur Uhrzeit der Freigabe" if created is None else "um "+personal.stamp(created)[-5:]+" Uhr"
        return (f"Erstprüfung bei Freigabe, dann täglich {clock} (Europe/Berlin). "
                "Kontrolle bei Auffälligkeiten erst am Folgetag.")
    # Older approvals did not distinguish daily requests. Keep their original schedule.
    return "Alle 5 Minuten. Kontrolle bei Verdacht nach 1 Minute, bei bestätigter Störung nach 3 Minuten."


def explain(q,created=None):
    plan=PLANS[q["kind"]]
    if q["kind"]=="devices" and q["cap"]==3:
        plan=plan[:2]
    lines=[LABELS[q["kind"]]+(" · "+q.get("label",q.get("subject","")) if q.get("subject") else ""),
           " → ".join(plan)]
    if q["kind"]=="release":
        lines.append("Zwei übereinstimmende Websites. Erststand still, danach nur höhere stabile Versionen. Prüfung täglich.")
    if q["kind"]=="rain":
        lines.append(f"Hauptstandort · {q['buffer']} Minuten Puffer · {q['lead']} Minuten vor Abfahrt ab 50 % Regenrisiko.")
    if "item" in q:
        lines.append("Mindestbestand unterschritten, leer oder voraussichtlich höchstens sieben Tage Vorrat.")
    if "devices" in q:
        lines.append(f"{len(q['devices'])} lokale Sensorknoten. Nur Zustandsdaten lesen.")
        lines.append(device_schedule(q,created))
    if q.get("query"):
        lines.append("Öffentliche Webrecherche einschließlich fester Suchvarianten · "+q["query"])
    run=("einmal prüfen" if q["cap"]==3 else f"wiederkehrend für {q['days']} Tage")
    lines+=[f"Stufe {q['cap']} · {run} · Priorität {q['priority']} von 3",
            "Nach Neustart weiterarbeiten" if q["restart"] else "Bei Neustart pausieren",
            "Meldungen nur im Postfach" if q["quiet"] else "Postfach und neutraler Hinweis außerhalb der Ruhezeit",
            "Benötigt · "+", ".join(tools(q)), "Keine Käufe, Buchungen, Installationen oder Gerätebefehle."]
    return "\n".join(lines)


class Standing(Worker):
    def __init__(self,board):
        self.board=board
        self.d,self.db=board.d,board.db
        self.drafts={}
        self.running={}
        self.db.executescript(SCHEMA)
        with self.db:
            for r in self.db.execute("SELECT * FROM standing_jobs WHERE state IN ('Aktiv','Wiederholung','Läuft')").fetchall():
                q=json.loads(r["spec"])
                if (q["cap"]!=4 or not q["restart"] or not self.board.enabled or not self.d.automation
                        or self.d.policy.stopped or r["epoch"]!=self.d.policy.view(r["project"])["epoch"]):
                    self.pause(r,"Nach Neustart erneut freigeben.")
                elif r["state"]=="Läuft":
                    self.db.execute("UPDATE standing_jobs SET state='Wiederholung',rev=rev+1 WHERE id=?",(r["id"],))
                    audit(self.db,r,"Neustart. Unterbrochene Leseprüfung neu einplanen.")

    def get(self,p,ident):
        r=self.db.execute("SELECT * FROM standing_jobs WHERE project=? AND id=?",(p,integer(ident))).fetchone()
        if not r:
            raise Problem("Dauerauftrag nicht vorhanden.")
        return r

    def person(self,p,q):
        actor=q.get("actor")
        if not actor:
            return "Lokaler Eigentümer"
        vault=getattr(getattr(self.d.front,"speakers",None),"vault",None)
        who=next((v for v in vault.profiles(p) if v.ident==actor),None) if vault else None
        required={"delegation",*set(TOOLS[q["kind"]])-{"home"}}
        if (not who or who.review or who.level<q["cap"] or not required<=set(who.rights)
                or q["kind"] in {"offers","release"} and "manualWeb" in who.rights):
            raise Problem("Stimmprofil oder persönliche Freigaben prüfen.")
        return who.name

    def allowed(self,p,q,minimum=None):
        if (not self.board.enabled or self.d.front.remote or self.d.policy.stopped
                or self.d.initiative.private(p) or not self.d.automation):
            raise Problem("Automatik, lokales Projekt, Privatmodus und Notstopp prüfen.")
        for tool in tools(q):
            if self.d.policy.limit(p,tool)<(minimum or q["cap"]):
                raise Problem("Freigabe fehlt für "+tool+".")
        if q["kind"] in {"release","offers","rain"} and not self.d.front.research_enabled:
            raise Problem("Webzugriff ist ausgeschaltet.")
        return self.person(p,q)

    def draft(self,p,text,actor=""):
        """A speech or chat turn can never enqueue work. Keep only parsed fields in RAM."""
        data=parse(text)
        self.allowed(p,dict(data,actor=actor,cap=3),3 if actor else 2)
        if data["kind"]=="release":
            phrase(p,data)
        self.purge()
        if len(self.drafts)>=32:
            self.drafts.pop(next(iter(self.drafts)))
        self.drafts[secrets.token_hex(16)]=(p,actor,time.monotonic()+600,self.d.policy.view(p)["epoch"],data)
        return ("Entwurf für "+LABELS[data["kind"]]+" im Kontrollzentrum. "
                "Bitte innerhalb von zehn Minuten prüfen und freigeben. Es läuft noch kein Auftrag.")

    def purge(self):
        for token,(p,_,end,epoch,_) in list(self.drafts.items()):
            if end<=time.monotonic() or epoch!=self.d.policy.view(p)["epoch"]:
                self.drafts.pop(token,None)

    def quiet_draft(self,p,actor=""):
        self.purge()
        matches=[data for project,person,_,_,data in self.drafts.values() if (project,person)==(p,actor)]
        if len(matches)!=1:
            return "Bitte im Kontrollzentrum genau einen Entwurf auswählen und dort nur das Postfach aktivieren."
        data=matches[0]
        self.allowed(p,dict(data,actor=actor,cap=3),3 if actor else 2)
        data["inboxOnly"]=True
        return "Für diesen Entwurf landen Hinweise nur im Postfach. Bitte im Kontrollzentrum freigeben."

    def build(self,p,a,dry=False):
        if not set(a)<={"text","draft","cap","days","priority","restart","quiet","buffer"}:
            raise Problem("Unerwartetes Eingabefeld.")
        actor=""
        if "draft" in a:
            self.purge()
            pending=self.drafts.get(a["draft"]) if isinstance(a["draft"],str) else None
            if not pending or pending[0]!=p or "text" in a:
                raise Problem("Entwurf abgelaufen. Bitte erneut anfragen.")
            _,actor,_,_,data=pending
        else:
            data=parse(a.get("text"))
        cap=integer(a.get("cap",4),3,4)
        q=dict(data,actor=actor,cap=cap,days=integer(a.get("days",30),1,90) if cap==4 else 1,
               priority=integer(a.get("priority",2),1,3),restart=a.get("restart",False),quiet=a.get("quiet",False))
        if type(q["restart"]) is not bool or type(q["quiet"]) is not bool or cap!=4 and q["restart"]:
            raise Problem("Automatische Fortsetzung ist nur auf Stufe 4 möglich.")
        if q.pop("inboxOnly",False):
            q["quiet"]=True
        if q["kind"]=="rain":
            q["buffer"]=integer(a.get("buffer",10),0,60)
        if q["kind"]=="devices" and cap==3:
            q["cadence"]="once"
        who=self.allowed(p,q,2 if dry else None)
        checks.bind(self.d,p,q)
        if not dry and self.db.execute("SELECT count(*) FROM standing_jobs WHERE project=?",(p,)).fetchone()[0]>=32:
            raise Problem("Höchstens 32 Daueraufträge. Bitte abgeschlossene Aufträge löschen.")
        return q,explain(q)+"\nEmpfänger · "+who

    def request(self,p,s,op,a):
        if op in {"watchPreview","watchCreate"}:
            q,description=self.build(p,a,op=="watchPreview")
            if op=="watchPreview":
                return dict(text="Vorschau ohne Ausführung\n"+description)
            payload=dict(spec=q,draft=a.get("draft"),input=a)
        else:
            r=self.get(p,a.get("id"))
            if op=="watchPause":
                self.pause(r,"Manuell pausiert.")
                return dict(text="Dauerauftrag pausiert.")
            q=json.loads(r["spec"])
            if op in {"watchDetail","watchRead"}:
                authority.credentials(self.d.front,a.get("code",""))
                self.allowed(p,q,1)
                checks.current(self.d,p,q)
                rows=self.history(r)
                if op=="watchRead":
                    with self.db:
                        self.db.execute("UPDATE standing_events SET unread=0 WHERE job=?",(r["id"],))
                return dict(text=explain(q,r["created"])+"\nEmpfänger · "+self.person(p,q),history=rows)
            if op=="watchResume":
                self.resumable(r,q)
                description="Wieder freigeben bis "+personal.stamp(r["expires"])+"\n"+explain(q,r["created"])+"\nEmpfänger · "+self.person(p,q)
            elif op=="watchDelete":
                description="Dauerauftrag und zugehörigen Verlauf löschen · "+LABELS[q["kind"]]
            else:
                raise ValueError()
            payload=dict(id=r["id"],rev=r["rev"])
        token=secrets.token_hex(20)
        payload.update(op=op,epoch=self.d.policy.view(p)["epoch"])
        s["deskPending"]=(p,token,time.monotonic()+90,"mission",json.loads(json.dumps(payload)),self.d.revision.get(p,0))
        return dict(token=token,preview=p+"\n"+description,sensitive=True)

    def resumable(self,r,q):
        self.allowed(r["project"],q)
        if (r["state"] not in {"Pausiert","Prüfen"} or r["expires"]<=time.time()
                or r["epoch"]!=self.d.policy.view(r["project"])["epoch"]):
            raise Problem("Abgelaufen oder Freigaben geändert. Bitte neu anlegen.")
        checks.current(self.d,r["project"],q)
        self.unique(r["project"],q)

    def unique(self,p,q):
        keys=("kind","query","item","actor","devices","site","lead","buffer")
        for other in self.db.execute("SELECT spec FROM standing_jobs WHERE project=? AND state IN ('Aktiv','Wiederholung','Läuft')",(p,)):
            item=json.loads(other[0])
            if all(item.get(k)==q.get(k) for k in keys):
                raise Problem("Dieser Dauerauftrag ist bereits aktiv.")

    def confirm(self,p,data):
        """Called only after Board.commit checked the one-use owner token, code and epoch."""
        now=int(time.time())
        op=data["op"]
        with self.db:
            if op=="watchCreate":
                q,_=self.build(p,data["input"])
                if q!=data["spec"]:
                    raise Problem("Quellen seit der Vorschau geändert.")
                self.unique(p,q)
                ident=self.db.execute("""INSERT INTO standing_jobs(project,actor,spec,kind,ref,epoch,created,expires,due,state)
                    VALUES(?,?,?,?,?,?,?,?,?,'Aktiv')""",(p,q["actor"],json.dumps(q),q["kind"],q.get("item"),
                    data["epoch"],now,now+q["days"]*DAY,now)).lastrowid
                self.drafts.pop(data.get("draft"),None)
                audit(self.db,self.get(p,ident),"Durch Eigentümer freigegeben.",PLANS[q["kind"]])
                text="Dauerauftrag freigegeben." if q["cap"]==4 else "Einmalige Prüfung freigegeben."
                return dict(id=ident,text=(text+" "+device_schedule(q,now)).strip())
            r=self.get(p,data["id"])
            if r["rev"]!=data["rev"]:
                raise Problem("Stand inzwischen geändert. Bitte erneut prüfen.")
            if op=="watchDelete":
                self.cancel(r["id"])
                self.db.execute("DELETE FROM standing_events WHERE job=?",(r["id"],))
                self.db.execute("DELETE FROM standing_jobs WHERE id=?",(r["id"],))
                return dict(text="Dauerauftrag und Verlauf gelöscht.")
            if op!="watchResume":
                raise ValueError()
            q=json.loads(r["spec"])
            self.resumable(r,q)
            due=max(now,r["due"]) if q.get("cadence")=="daily" else now
            self.db.execute("UPDATE standing_jobs SET state='Aktiv',failures=0,due=?,rev=rev+1 WHERE id=?",(due,r["id"]))
            audit(self.db,r,"Erneut freigegeben.")
            return dict(text="Fortsetzung freigegeben.")

    def state(self,p):
        result=dict(orders=[],drafts=[])
        if (not self.board.enabled or self.d.front.remote or self.d.initiative.private(p)
                or self.d.policy.limit(p,"delegation")<1 or self.d.policy.limit(p,"memory")<1):
            return result
        self.purge()
        now=int(time.time())
        clock=time.monotonic()
        for token,(project,actor,end,_,data) in self.drafts.items():
            if project!=p or end<=clock:
                continue
            kind=data["kind"]
            label=LABELS[kind]
            # Only owner-authored, validated public release terms may appear here.
            if not actor and kind=="release":
                try:
                    self.allowed(p,dict(data,actor="",cap=2))
                    phrase(p,data)
                except ValueError:
                    pass
                else:
                    label+=" · "+data["subject"]+(" für Linux" if data["linux"] else "")
            expires=now+round(end-clock)
            result["drafts"].append(dict(token=token,label=label,personal=bool(actor),departure=kind=="rain",
                quiet=data.get("inboxOnly",False),created=expires-600,expires=expires))
        for r in self.db.execute("SELECT * FROM standing_jobs WHERE project=? ORDER BY due,id",(p,)):
            q=json.loads(r["spec"])
            try:
                self.allowed(p,q,1)
            except ValueError:
                result["orders"].append(dict(id=r["id"],state="Gesperrt",label="Freigaben prüfen"))
                continue
            count=self.db.execute("SELECT count(*) FROM standing_events WHERE job=? AND unread=1 AND (until=0 OR until>?)",
                                  (r["id"],now)).fetchone()[0]
            if count and q["kind"] in {"rain","stock","offers"}:
                count=sum(1 for _ in self.inbox(p,r["actor"],now,only=r["id"]))
            result["orders"].append(dict(id=r["id"],state=r["state"],label=LABELS[q["kind"]],personal=bool(r["actor"]),
                active=r["state"] in ACTIVE,runs=r["runs"],last=r["last"],due=r["due"],expires=r["expires"],
                schedule=device_schedule(q,r["created"]),
                priority=q["priority"],cap=q["cap"],unread=count,restart=q["restart"],failures=r["failures"],
                resume=r["state"] in {"Pausiert","Prüfen"} and r["expires"]>now and r["epoch"]==self.d.policy.view(p)["epoch"]))
        return result

    def voice(self,ctx,op,text):
        p,actor=ctx.project,ctx.ident
        ctx.check()
        if op=="standing":
            return self.draft(p,text,actor)
        if op=="watchQuiet":
            return self.quiet_draft(p,actor)
        if op=="watchStop":
            self.stop(p,actor)
            return "Deine Daueraufträge sind pausiert."
        if ctx.source!="browser" or ctx.stream or ctx.short or ctx.overlap:
            raise Problem("Benutze deinen persönlichen Browser.")
        if op=="watchStatus":
            rows=self.db.execute("SELECT state FROM standing_jobs WHERE project=? AND actor=?",(p,actor)).fetchall()
            active=sum(r[0] in ACTIVE for r in rows)
            return f"Du hast {active} aktive Daueraufträge und {sum(1 for _ in self.inbox(p,actor,int(time.time())))} ungelesene Hinweise."
        if op!="watchInbox":
            raise ValueError()
        message=next(self.inbox(p,actor,int(time.time())),None)
        if not message:
            return "Du hast keine neuen Auftragshinweise."
        i,body,job=message
        ctx.check()
        with self.db:
            self.db.execute("UPDATE standing_events SET unread=0 WHERE id=? AND job=? AND project=?",(i,job,p))
        return f"Auftrag {job}. "+body[:330]

    def hint(self,ctx):
        if (ctx.source!="browser" or ctx.stream or ctx.short or ctx.overlap or not ctx.ident
                or "delegation" not in ctx.rights or "initiative" not in ctx.rights):
            return ""
        p=ctx.project
        cfg,active,_=self.d.initiative.config(p)
        if not active or cfg["simulate"] or cfg["cap"]<4 or ctx.cap<4:
            return ""
        who=self.d.initiative.voice_settings(ctx)
        if not who or not who["hints"] or who["cap"]<4:
            return ""
        now=int(time.time())
        if self.d.initiative.throttled(p,cfg,now) or self.d.life.quiet(p):
            return ""
        notice=next(self.inbox(p,ctx.ident,now,True),None)
        if not notice:
            return ""
        from ..places.assistant import permitted
        if permitted(self.d,p,ctx,"calendar") and any(e["due"]<=now<e["end"] and not e.get("allDay")
                for e in signals.calendar_events(self.db,p,now)):
            return ""
        item=signals.Proposal("standing-"+str(notice[0]),"routine","Auftragshinweis",
                              "Persönliches Postfach im Sprachdialog.",80)
        ctx.check()
        if not self.d.initiative.fresh(p,cfg,[item],now):
            return ""
        payload=self.d.initiative.review(p,now,item,cfg)
        payload["permissions"].update({k:self.d.policy.limit(p,k,ctx.cap) for k in ("delegation","speakers")})
        with self.db:
            changed=self.db.execute("""INSERT OR IGNORE INTO initiative_log
                (project,stamp,token,family,simulation,level,payload,outcome) VALUES(?,?,?,?,0,?,?,?)""",
                (p,now,item.token,item.family,payload["level"],json.dumps(payload),"Im Gespräch angeboten")).rowcount
            if not changed:
                return ""
            self.db.execute("UPDATE standing_events SET prompted=1 WHERE id=?",(notice[0],))
        return " Ein persönlicher Auftragshinweis liegt vor."
