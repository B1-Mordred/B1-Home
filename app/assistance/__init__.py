"""Local desk assistance. All persistence uses the existing encrypted project store."""
import json
import secrets
from collections import deque
from datetime import datetime
import time
from .. import authority, reading_rules as rules, knowledge as lab
from ..delegation.spec import clean, fields, DAY
from ..delegation.evidence import fingerprint
from ..personal import integer, ZONE
from ..speakers import dialog, profiles
from . import knowledge, planning, rooms

STEP_LIMIT=32
WATCH_TOOLS=("partner","rules","memory","files")

SCHEMA="""
CREATE TABLE IF NOT EXISTS assistance(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,kind TEXT NOT NULL,
 stamp INTEGER NOT NULL,expires INTEGER NOT NULL,body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS assistance_scope ON assistance(project,kind,expires);
"""
TITLES={"notify":"Raumhinweis senden","projection":"3D-Modell freigeben","shared":"Ausgabe im Raum ändern",
        "step":"Arbeitsschritt ergänzen","link":"Beziehung bestätigen","finish":"Erledigt-Status ändern",
        "editStep":"Arbeitsschritt ändern","moveStep":"Reihenfolge ändern",
        "delete":"Eintrag löschen","skill":"Geprüfte Leseregel freigeben",
        "watch":"Dokumentstand beobachten"}


class Problem(ValueError):
    """A fixed explanation for an expected desk conflict."""


def local_date(stamp):
    return datetime.fromtimestamp(stamp,ZONE).strftime("%d.%m.%Y")


def validity(row):
    return dict(row,expiryDate=local_date(row["expires"]),expiring=row["expires"]<=time.time()+7*DAY)


def label(v,n=72):
    v=clean(v,n)
    if dialog.safe(v,n)!=v or not profiles.normal(v):
        raise ValueError()
    return v


class Assistance:
    def __init__(self,d):
        self.d,self.db=d,d.db
        self.db.executescript(SCHEMA)
        self.armed={}
        self.watch={}
        self.checked=0
        self.scores={}
        self.next_check=0

    def erase(self,p):
        self.db.execute("DELETE FROM assistance WHERE project=?",(p,))
        self.revoke(p)

    def revoke(self,p):
        for state in (self.armed,self.watch,self.scores):
            state.pop(p,None)

    def rows(self,p,kind):
        rows=[dict(json.loads(body),id=i,stamp=t,expires=e,kind=kind) for i,t,e,body in self.db.execute(
            "SELECT id,stamp,expires,body FROM assistance WHERE project=? AND kind=? AND expires>? ORDER BY id LIMIT 128",
            (p,kind,int(time.time())))]
        if kind=="step":
            # Existing and newly appended steps keep their increasing IDs until the first move.
            rows.sort(key=lambda r:r.get("position",r["id"]))
        return rows

    def read(self,p,term,*,inventory=False,files=False,world=False):
        self.d.partner.ensure(p,1)
        return knowledge.matching(knowledge.edges(self.d,p,self.rows(p,"link"),
                                  inventory=inventory,world=world,files=files),term)

    def weekend(self,p,lines):
        return planning.overview(self.d,p,self.rows(p,"step"),lines)

    def epoch(self,p):
        return self.d.policy.view(p)["epoch"]

    def available(self,p):
        return bool(self.d.front.mind.learn and self.d.policy.limit(p,"practice")>=3
                    and self.d.policy.limit(p,"plan")>=3 and self.d.policy.limit(p,"memory")>=3
                    and self.d.policy.limit(p,"partner")>=3 and self.d.partner.enabled
                    and not self.d.initiative.private(p) and not self.d.front.remote)

    def active(self,p):
        if not self.available(p):
            return {}
        live=self.armed.get(p,{})
        return {r["phrase"]:r for r in self.rows(p,"skill") if live.get(r["phrase"])==(r["id"],self.epoch(p))}

    def feedback(self,ctx,success):
        # A category, never an utterance, is remembered for at most 120 decisions.
        # The model may only rank an existing, permission-filtered candidate.
        options=getattr(ctx,"read_options",())
        p=ctx.project
        if not options or not self.available(p) or ctx.short or ctx.overlap:
            return
        if len(self.scores)>=32 and p not in self.scores:
            self.scores.pop(next(iter(self.scores)))
        if success and ctx.intent and ctx.intent.name in options:
            result=ctx.intent.name
        elif len(options)==1:
            result=""
        else:
            return
        self.scores.setdefault(p,deque(maxlen=120)).append((ctx.ident,result or options[0],bool(result)))

    def ranked(self,ctx,options):
        if not options or not self.available(ctx.project):
            return list(options)
        ctx.read_options=tuple(options)
        def score(key):
            return sum(1 if ok else -1 for who,name,ok in self.scores.get(ctx.project,())
                       if (who,name)==(ctx.ident,key))
        return sorted(options,key=score,reverse=True)

    def suggestions(self,p):
        if not self.available(p):
            return []
        rows=self.scores.get(p,())
        examples={"calendar":"wie läuft mein vormittag","tasks":"was wartet noch auf mich"}
        proposals=[]
        for target,phrase in examples.items():
            count=sum(name==target and not ok for _,name,ok in rows)
            if count>=2 and not self.resolve(p,phrase):
                proposals.append(dict(target=target,phrase=phrase,count=count))
        return proposals

    def resolve(self,p,text):
        if not self.armed.get(p):
            return ""
        for rule in self.active(p).values():
            target=rules.match(rules.build(rule["phrase"],rule["target"]),profiles.normal(text))
            if target:
                return target
        return ""

    def source(self,p,ident):
        self.d.policy.manual_require(p,"files",2)
        if not self.d.shelf.epoch(p):
            raise ValueError()
        row=self.db.execute("""SELECT name,hash FROM docs WHERE project=? AND id=? AND stamp!='note'
                              AND state='bereit' AND name NOT LIKE '@%'""",(p,ident)).fetchone()
        if not row:
            raise ValueError()
        return dict(name=label(row[0],160),revision=row[1])

    def can_watch(self,p):
        d=self.d
        return bool(d.automation and not d.initiative.private(p) and
                    all(d.policy.limit(p,k)>=4 for k in WATCH_TOOLS))

    def watches(self,p):
        if not self.d.policy.manual_limit(p,"files") or not self.d.shelf.epoch(p):
            return []
        rows=self.rows(p,"watch")
        for r in rows:
            value=self.db.execute("SELECT hash FROM docs WHERE project=? AND name=? AND state='bereit'",
                                  (p,r["name"])).fetchone()
            r["status"]=("Quelle fehlt" if not value else "Unverändert" if value[0]==r["revision"] else "Quelle geändert")
            r["monitoring"]=self.watch.get(p,{}).get(r["id"])==self.epoch(p)
        return rows

    def tick(self):
        now=time.monotonic()
        if now<self.checked:
            return
        self.checked=now+60
        if self.armed and now>=self.next_check and self.d.front.governor.idle():
            self.next_check=now+3600
            for p in list(self.armed):
                for phrase,row in self.active(p).items():
                    try:
                        result=self.check_rule(p,phrase,row["target"])
                        if result["passed"]!=result["total"]:
                            raise ValueError()
                    except ValueError:
                        self.armed[p].pop(phrase,None)
        with self.db:
            self.db.execute("DELETE FROM assistance WHERE expires<=?",(int(time.time()),))
        for p in list(self.watch):
            if not self.can_watch(p):
                self.watch.pop(p,None)
                continue
            active={}
            for r in self.watches(p):
                if not r["monitoring"]:
                    continue
                if r["status"]=="Unverändert":
                    active[r["id"]]=self.epoch(p)
                else:
                    self.d.schedule.notify(p,"Projektwissen prüfen","Ein beobachteter Dokumentstand hat sich geändert.")
            self.watch[p]=active

    def check_rule(self,p,phrase,target):
        from ..speakers.commands import parse
        if not self.available(p):
            raise ValueError()
        tested=rules.trial(dict(phrase=phrase,target=target))
        for form in tested["spec"]["forms"]:
            if parse(form).name!="dialog" or knowledge.QUERY.fullmatch(form):
                raise ValueError()
        for row in self.active(p).values():
            if row["phrase"]!=phrase and set(rules.build(row["phrase"],row["target"])["forms"]) & set(tested["spec"]["forms"]):
                raise ValueError()
        return tested

    def rule_state(self,p,phrase):
        versions=tuple((r["id"],r["target"]) for r in self.rows(p,"skill") if r["phrase"]==phrase)
        return versions,self.active(p).get(phrase,{}).get("id")

    async def trial(self,p,s,data):
        """Generate a finite candidate and compare local dry-run results to the isolated skill lab."""
        self.d.partner.ensure(p,3,s)
        s.pop("readTrial",None)
        a=data["value"]
        fields(a,("phrase","target","id"))
        if "id" in a:
            prev=self.get(p,a["id"])
            if prev["kind"]!="skill":
                raise ValueError()
            phrase,target=prev["phrase"],prev["target"]
        else:
            phrase,target=label(a["phrase"],64).casefold(),a["target"]
        epoch=self.epoch(p)
        expected=self.check_rule(p,phrase,target)
        state=self.rule_state(p,phrase)
        result=json.loads(await lab.local_call(lab.LAB,"route-test",dict(phrase=phrase,target=target),4))
        self.d.partner.ensure(p,3,s)
        if (epoch!=self.epoch(p) or result!=expected or result["passed"]!=result["total"] or
                result!=self.check_rule(p,phrase,target) or self.rule_state(p,phrase)!=state):
            raise ValueError()
        now=time.monotonic()
        ref=secrets.token_hex(20)
        s["readTrial"]=(p,epoch,now+90,phrase,target,result["total"],state,ref)
        return dict(forms=result["spec"]["forms"],target=rules.READS[target],passed=result["passed"],trial=ref)

    def get(self,p,ident):
        ident=integer(ident,1)
        row=self.db.execute("SELECT kind,body FROM assistance WHERE project=? AND id=? AND expires>?",
                            (p,ident,int(time.time()))).fetchone()
        if not row:
            raise ValueError()
        return dict(json.loads(row[1]),kind=row[0],id=ident)

    def step_title(self,p,row):
        tool="ohne Werkzeug"
        if row["item"]:
            try:
                asset=self.d.inventory.get(p,row["item"])
                tool=f"{asset['name']} ({asset['code']})"
            except ValueError:
                tool="Werkzeug nicht verfügbar"
        status="erledigt" if row["done"] else "offen"
        return f"{row['name']} · {row['minutes']} Min. · {tool} · {status}"

    def build(self,p,s,op,a):
        self.d.partner.ensure(p,2,s)
        if op in ("notify","projection","shared"):
            return rooms.proof(self.d,p,s,op,a)
        if op in ("editStep","moveStep"):
            self.d.inventory.ensure(p,2,s)
            steps=self.rows(p,"step")
            ident=integer(a["id"],1)
            order=[r["id"] for r in steps]
            if a.get("version")!=fingerprint(steps) or ident not in order:
                raise Problem("Arbeitsplan geändert. Bitte aktualisieren und die Schritte erneut prüfen.")
            old=self.get(p,ident)
            if op=="moveStep":
                fields(a,("id","version","direction"))
                delta=integer(a["direction"],-1,1)
                index=order.index(ident)
                other=index+delta
                if not delta or not 0<=other<len(order):
                    raise ValueError()
                order[index],order[other]=order[other],order[index]
                text=(f"#{ident} · {old['name']} von Platz {index+1} auf {other+1}.\n"
                      f"Tauscht mit #{steps[other]['id']} · {steps[other]['name']}. Fristen bleiben unverändert.")
                return dict(id=ident,order=order),text,0
        if op in ("step","editStep"):
            self.d.inventory.ensure(p,2,s)
            if op=="step" and len(self.rows(p,"step"))>=STEP_LIMIT:
                raise Problem(f"Arbeitsplan voll · {STEP_LIMIT} Schritte. Nicht mehr benötigte Einträge nach Prüfung löschen.")
            fields(a,("name","minutes","item")+(("id","version") if op=="editStep" else ()))
            name=label(a["name"])
            minutes=integer(a["minutes"],1,1440)
            item=integer(a.get("item",0),0)
            desc=""
            if item:
                asset=self.d.inventory.get(p,item)
                if asset["kind"]!="asset":
                    raise ValueError()
                desc=" · "+asset["name"]+" ("+asset["code"]+")"
            if op=="editStep":
                updated=dict(old,name=name,minutes=minutes,item=item)
                if old==updated:
                    raise Problem("Schritt unverändert.")
                return updated,(f"#{ident} · {self.step_title(p,old)}\n→ {self.step_title(p,updated)}"
                                "\nReihenfolge und Löschfrist bleiben unverändert."),0
            return dict(name=name,minutes=minutes,item=item,done=False),f"{name} · {minutes} Min.{desc}",365
        if op=="link":
            fields(a,("subject","relation","target","days","origin","document"))
            subject,target=label(a["subject"]),label(a["target"],125)
            if a["relation"] not in knowledge.RELATIONS:
                raise ValueError()
            relation=a["relation"]
            origin=label(a.get("origin") or "Manuell",90)
            days=integer(a.get("days",90),1,365)
            doc=self.source(p,integer(a["document"],1)) if a.get("document") else None
            if doc:
                origin=doc["name"]
            return dict(subject=subject,relation=relation,target=target,origin=origin,doc=doc),(
                f"{subject} · {relation} · {target} · {origin} · {days} Tage"),days
        if op=="watch":
            fields(a,("document",))
            if not self.d.automation:
                raise ValueError()
            for tool in WATCH_TOOLS:
                self.d.policy.require(p,tool,4)
            r=self.source(p,integer(a["document"],1))
            return r,r["name"]+" · 30 Tage oder bis zum nächsten Neustart · lokal",30
        if op=="skill":
            fields(a,("trial",))
            trial=s.get("readTrial")
            if not trial or a.get("trial")!=trial[-1]:
                raise Problem("Diese Prüfung wurde ersetzt oder beendet. Leseregel erneut isoliert testen.")
            scope,epoch,until,phrase,target,n,state,_=trial
            if scope!=p or epoch!=self.epoch(p) or until<=time.monotonic():
                raise Problem("Prüfung abgelaufen. Leseregel erneut isoliert testen.")
            self.check_rule(p,phrase,target)
            if self.rule_state(p,phrase)!=state:
                raise Problem("Die Leseregel hat sich geändert. Erneut isoliert testen.")
            versions,active=state
            if active is not None:
                action=f"Ersetzt aktive Version {active} · {rules.READS[dict(versions)[active]]} → {rules.READS[target]}."
            elif any(t==target for _,t in versions):
                action="Erneute Aktivierung als neue Version. Bisherige Versionen bleiben inaktiv."
            elif versions:
                action="Neues Leseziel. Bisherige Versionen bleiben inaktiv."
            else:
                action="Neue Leseregel im Projekt."
            return dict(phrase=phrase,target=target,tests=n),(
                f"„{phrase}“ → {rules.READS[target]} · {n} Tests bestanden. {action}"),90
        if op in ("finish","delete"):
            fields(a,("id",))
            r=self.get(p,a["id"])
            if op=="finish" and r["kind"]!="step":
                raise ValueError()
            if r["kind"]=="watch" or r.get("doc"):
                self.d.policy.manual_require(p,"files",2)
            if r["kind"]=="skill":
                self.d.policy.manual_require(p,"practice",2)
                active=self.active(p).get(r["phrase"],{}).get("id")==r["id"]
                title=f"Version {r['id']} · „{r['phrase']}“ → {rules.READS[r['target']]}"
                title+=" · aktiv. Andere Versionen bleiben inaktiv." if active else " · inaktiv"
            elif r["kind"]=="step":
                title=self.step_title(p,r)
                if op=="finish":
                    title+=" → wieder öffnen" if r["done"] else " → erledigen"
            elif r["kind"]=="link":
                title=" · ".join((r["subject"],r["relation"],r["target"]))
            elif r["kind"]=="watch":
                title=f"{r['name']} · Dokumentstand {r['revision'][:12]}"
            else:
                raise ValueError()
            return r,f"#{r['id']} · {title}",0
        raise ValueError()

    def request(self,p,s,data):
        op,a=data["verb"],data.get("value",{})
        self.d.partner.ensure(p,1,s)
        if op=="view":
            return self.view(p,s,a.get("term",""))
        if op=="inspect":
            return knowledge.inspect(self.d,p,integer(a["item"],1),integer(a["document"],1))
        if op not in TITLES or not isinstance(a,dict):
            raise ValueError()
        proof=self.build(p,s,op,a)
        token=secrets.token_hex(20)
        date=local_date(int(time.time())+proof[2]*DAY) if op in ("skill","step") else ""
        expiry="Danach wird auch ein offener Schritt gelöscht." if op=="step" else "Danach wird diese Version gelöscht."
        hint=f"\nSpeicherung ab Bestätigung · {proof[2]} Tage bis {date}. {expiry}" if date else ""
        payload=(op,a,proof,self.epoch(p),date)
        s["deskPending"]=(p,token,time.monotonic()+90,"assistance",payload,self.d.revision.get(p,0))
        return dict(token=token,preview=p+" · "+TITLES[op]+"\n"+proof[1]+hint,sensitive=True)

    def commit(self,p,s,payload,data):
        authority.credentials(self.d.front,data.get("code",""))
        op,args,proof,epoch,date=payload
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.epoch(p)!=epoch or self.build(p,s,op,args)!=proof:
                raise ValueError()
            row,_,days=proof
            if op in ("notify","projection","shared"):
                rooms.apply(self.d,p,op,row)
                ident=0
            elif op=="moveStep":
                ident=row["id"]
                for position,step_id in enumerate(row["order"],1):
                    step=self.get(p,step_id)
                    step.pop("kind")
                    step.pop("id")
                    step["position"]=position
                    self.db.execute("UPDATE assistance SET body=? WHERE project=? AND id=? AND kind='step'",
                                    (json.dumps(step),p,step_id))
            elif op in ("finish","delete","editStep"):
                ident=row["id"]
                if op=="delete":
                    self.db.execute("DELETE FROM assistance WHERE project=? AND id=?",(p,ident))
                else:
                    updated=dict(row,done=not row["done"]) if op=="finish" else dict(row)
                    for name in ("id","kind"):
                        updated.pop(name)
                    self.db.execute("UPDATE assistance SET body=? WHERE project=? AND id=?",(json.dumps(updated),p,ident))
            else:
                if len(self.rows(p,op))>=(STEP_LIMIT if op=="step" else 96):
                    raise ValueError()
                now=int(time.time())
                if date and date!=local_date(now+days*DAY):
                    raise Problem("Das Ablaufdatum hat sich geändert. Vorschau erneut prüfen.")
                ident=self.db.execute("INSERT INTO assistance(project,kind,stamp,expires,body) VALUES(?,?,?,?,?)",
                                      (p,op,now,now+days*DAY,json.dumps(row))).lastrowid
        if op=="skill":
            s.pop("readTrial",None)
            self.armed.setdefault(p,{})[row["phrase"]]=(ident,epoch)
        if op=="watch":
            self.watch.setdefault(p,{})[ident]=epoch
        if op=="delete" and row["kind"]=="watch":
            self.watch.get(p,{}).pop(ident,None)
        if op=="delete" and row["kind"]=="skill":
            live=self.armed.get(p,{})
            if live.get(row["phrase"],(None,))[0]==ident:
                live.pop(row["phrase"],None)
        self.d.revision[p]=self.d.revision.get(p,0)+1
        return dict(text="Projektassistenz aktualisiert.",id=ident)

    def view(self,p,s,term):
        from ..inventory import catalog
        from ..speakers import capabilities
        d=self.d
        level=min(d.policy.manual_limit(p,k) for k in ("partner","memory"))
        files=bool(d.policy.manual_limit(p,"files") and d.shelf.epoch(p))
        inventory=bool(d.inventory.level(p))
        docs=catalog.documents(d.inventory,p) if files else []
        items=[dict(id=r["id"],name=r["name"],asset=r["kind"]=="asset",docs=r.get("documents",[]))
               for r in d.inventory.items(p,docs={doc["id"]:doc for doc in docs}) if not r["archived"]] if inventory else []
        links=[r for r in self.rows(p,"link") if not r.get("doc") or files]
        for link in links:
            doc=link.get("doc")
            if doc and not any(r["name"]==doc["name"] and r["hash"]==doc["revision"] for r in docs):
                link["stale"]=True
        active=self.active(p)
        skills=[dict(validity(r),active=active.get(r["phrase"],{}).get("id")==r["id"]) for r in self.rows(p,"skill")] if d.policy.manual_limit(p,"practice") else []
        stations,models=rooms.choices(d,p,s)
        load=d.front.governor.view()
        resources=dict(free=load.get("free"),cpu=load.get("cpu"),gpu=load.get("gpu",{}).get("busy"),
                       priority=load.get("priority",""))
        steps=self.rows(p,"step")
        return dict(resources=resources,stations=stations,models=models,messages=rooms.MESSAGES,level=level,
                    canWatch=self.can_watch(p),canNotify=rooms.can_notify(d.world,p),
                    draftScope=fingerprint([p,self.epoch(p)]),
                    steps=[validity(r) for r in steps],stepLimit=STEP_LIMIT,stepVersion=fingerprint(steps),
                    canPlan=level>=2 and d.inventory.level(p)>=2,items=items,links=links,
                    edges=self.read(p,clean(term,70,True),inventory=inventory,files=files,world=True),
                    relations=knowledge.RELATIONS,docs=docs,watches=self.watches(p),
                    skills=skills,learning=self.available(p),targets=rules.READS,suggestions=self.suggestions(p),
                    catalogue=capabilities.project_catalogue(d,p))
