"""Resumable read queue. Claims, decisions, notifications and audit entries live in the project DB."""
import asyncio
from contextlib import nullcontext
import json
import time
import aiohttp
from .. import personal, storage, webreports
from ..initiative import signals
from .grammar import Problem, phrase
from . import checks

SCHEMA="""
CREATE TABLE IF NOT EXISTS standing_jobs(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,actor TEXT NOT NULL,
 spec TEXT NOT NULL,kind TEXT NOT NULL,ref INTEGER,epoch INTEGER NOT NULL,created INTEGER NOT NULL,expires INTEGER NOT NULL,
 due INTEGER NOT NULL,state TEXT NOT NULL,rev INTEGER DEFAULT 1,baseline TEXT DEFAULT '{}',
 last INTEGER DEFAULT 0,runs INTEGER DEFAULT 0,failures INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS standing_pending ON standing_jobs(state,due);
CREATE INDEX IF NOT EXISTS standing_scope ON standing_jobs(project,actor);
CREATE TABLE IF NOT EXISTS standing_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,job INTEGER NOT NULL,stamp INTEGER NOT NULL,
 text TEXT NOT NULL,steps TEXT NOT NULL,unread INTEGER NOT NULL,until INTEGER NOT NULL,prompted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS standing_history ON standing_events(job,id);
CREATE TABLE IF NOT EXISTS standing_budget(project TEXT,job INTEGER,stamp INTEGER);
"""
ACTIVE={"Aktiv","Wiederholung","Läuft"}
ERRORS=(ValueError,TypeError,KeyError,AttributeError,OSError,TimeoutError,OverflowError,IndexError,aiohttp.ClientError,*storage.ERRORS)


def audit(db,row,text,steps=(),notice=False,until=0,stamp=None):
    """Only locally generated summaries and structured evidence, never retrieved prose."""
    silent=notice and json.loads(row["spec"])["quiet"]
    event=db.execute("""INSERT INTO standing_events(project,job,stamp,text,steps,unread,until,prompted)
        VALUES(?,?,?,?,?,?,?,?)""",(row["project"],row["id"],int(time.time()) if stamp is None else stamp,
            text[:500],json.dumps([s[:180] for s in steps[:20]]),int(notice),until,int(silent)))
    db.execute("""DELETE FROM standing_events WHERE job=? AND id NOT IN
        (SELECT id FROM standing_events WHERE job=? ORDER BY unread DESC,id DESC LIMIT 100)""",(row["id"],row["id"]))
    return event.lastrowid


class Worker:
    def transaction(self):
        # Revocation and project erasure may already be inside a larger transaction.
        return nullcontext() if self.db.in_transaction else self.db

    def connect_events(self):
        # Install only after all three source modules created their tables.
        # The triggers only move the next check forward in the same transaction.
        for table,changes,target in (
                ("cards",("INSERT","UPDATE","DELETE"),"kind='rain' AND src.kind='event'"),
                ("inventory_items",("UPDATE",),"ref=src.id AND kind IN ('offers','stock')"),
                ("location_cache",("INSERT","UPDATE"),"kind='rain' AND src.slot='home' AND src.kind IN ('weather','route')")):
            for op in changes:
                condition=target.replace("src.","OLD." if op=="DELETE" else "NEW.")
                project="OLD.project" if op=="DELETE" else "NEW.project"
                self.db.execute(f"""CREATE TRIGGER IF NOT EXISTS standing_{table}_{op}
                    AFTER {op} ON {table} BEGIN
                    UPDATE standing_jobs SET due=min(due,CAST(strftime('%s','now') AS INTEGER))
                    WHERE state='Aktiv' AND project={project} AND {condition};
                    END""")

    def cancel(self,ident):
        task=self.running.get(ident)
        if task and not task.done() and task is not asyncio.current_task():
            task.cancel()

    def pause(self,r,reason,*,state="Pausiert"):
        self.cancel(r["id"])
        if r["state"] in ACTIVE:
            with self.transaction():
                self.db.execute("UPDATE standing_jobs SET state=?,rev=rev+1 WHERE id=?",(state,r["id"]))
                audit(self.db,r,reason,notice=state=="Prüfen")

    def stop(self,p,actor=None):
        for k,r in list(self.drafts.items()):
            if r[0]==p and (actor is None or actor==r[1]):
                self.drafts.pop(k,None)
        for r in self.db.execute("SELECT * FROM standing_jobs WHERE project=?",(p,)).fetchall():
            if actor is None or r["actor"]==actor:
                self.pause(r,"Angehalten. Vor der Fortsetzung Freigaben prüfen.")

    def erase(self,p,actor=None):
        with self.transaction():
            self.stop(p,actor)
            if actor is None:
                for table in ("standing_jobs","standing_events","standing_budget"):
                    self.db.execute(f"DELETE FROM {table} WHERE project=?",(p,))
                self.db.execute("DELETE FROM alerts WHERE project=? AND title='Daueraufträge'",(p,))
            else:
                self.db.execute("""DELETE FROM standing_events WHERE project=? AND job IN
                    (SELECT id FROM standing_jobs WHERE project=? AND actor=?)""",(p,p,actor))
                self.db.execute("DELETE FROM standing_jobs WHERE project=? AND actor=?",(p,actor))

    def history(self,r):
        return [dict(id=i,stamp=t,text=text,steps=json.loads(steps),unread=bool(unread),until=until)
                for i,t,text,steps,unread,until in self.db.execute("""SELECT id,stamp,text,steps,unread,until
                FROM standing_events WHERE project=? AND job=? ORDER BY id DESC LIMIT 100""",(r["project"],r["id"]))]

    def ready_notice(self,r,q,now):
        if q["quiet"] or r["state"] in {"Pausiert","Abgelaufen"} or now>=r["expires"]:
            return False
        cfg,_,snooze=self.d.initiative.config(r["project"])
        if snooze>now or signals.silence(cfg,now):
            return False
        return True

    def update_departures(self,r,result,now):
        """Bind this job's outstanding reminders to appointments, independently of forecast wording."""
        job=r["id"]
        pending={i:(text,until) for i,text,until in self.db.execute(
            "SELECT id,text,until FROM standing_events WHERE job=? AND unread=1 AND until>0 ORDER BY id DESC",(job,))}
        old=result.baseline.get("departures",{})
        if sent:=result.baseline.get("sent"):
            # Previous versions tracked a single appointment. Never replay a receipt.
            old={str(sent):next(iter(pending),0)}
        # A receipt is remembered until the appointment, even through a dry spell.
        tracked={due:0 for due,i in old.items() if int(due)>now and i not in pending}
        changed=False
        for warning in result.departures:
            key=str(warning.due)
            if key in tracked or warning.leave<=now:
                continue
            i=old.get(key)
            if i in pending:
                tracked[key]=i
                if pending.pop(i)==(warning.text,warning.leave):
                    continue
                # Keep the same receipt and neutral-prompt status on updates.
                self.db.execute("""UPDATE standing_events SET stamp=?,text=?,steps=?,until=?
                    WHERE id=? AND job=? AND unread=1""",
                    (now,warning.text,json.dumps(warning.steps),warning.leave,i,job))
            else:
                tracked[key]=audit(self.db,r,warning.text,warning.steps,True,warning.leave,now)
            changed=True
        self.db.executemany("""UPDATE standing_events SET until=min(until,?),unread=0
                              WHERE id=? AND job=?""",[(now,i,job) for i in pending])
        result.baseline=dict(departures=tracked)
        if not changed:
            audit(self.db,r,result.text,result.steps,stamp=now)

    def record_stock(self,r,result,now):
        if result.notice or result.replenished:
            # Keep historical observations, including old prices. Service failures
            # have no observation steps and require a separate acknowledgement.
            self.db.execute("""UPDATE standing_events SET unread=0,until=?
                WHERE unread=1 AND steps<>'[]' AND job IN
                    (SELECT id FROM standing_jobs WHERE project=? AND actor=? AND ref=?
                     AND kind IN ('stock','offers') AND epoch=?)""",
                (now,r["project"],r["actor"],r["ref"],r["epoch"]))
        audit(self.db,r,result.text,result.steps,bool(result.notice),stamp=now)

    def inbox(self,p,actor,now,hints=False,*,only=None):
        forecasts={}
        stock_seen=set()
        rows=self.db.execute("""SELECT e.id,e.text,j.id,e.until,e.stamp,e.steps FROM standing_events e
            JOIN standing_jobs j ON j.id=e.job AND e.project=j.project
            WHERE e.project=? AND j.actor=? AND e.unread=1 AND (e.until=0 OR e.until>?)
            AND (?=0 OR e.prompted=0) AND (? IS NULL OR e.job=?)
            ORDER BY e.id DESC LIMIT 100""",(p,actor,now,int(hints),only,only)).fetchall()
        for i,text,job,until,stamp,steps in rows:
            r=self.get(p,job)
            q=json.loads(r["spec"])
            try:
                if r["epoch"]!=self.d.policy.view(p)["epoch"]:
                    continue
                self.allowed(p,q)
                inputs=checks.current(self.d,p,q)
                if hints and not self.ready_notice(r,q,now):
                    continue
                if "item" in q and steps!="[]":
                    body,_,balance=checks.stock_status(inputs)
                    if not balance or q["item"] in stock_seen:
                        continue
                    stock_seen.add(q["item"])
                    if q["kind"]=="offers" and "€" in text and text.startswith(body):
                        text=body+" Preisstand vom "+personal.stamp(stamp)+"."+text[len(body):]
                    else:
                        text=body
                if until and q["kind"]=="rain":
                    # Check again right before delivery. A cancelled event or
                    # a changed forecast invalidates a reminder already queued.
                    if job not in forecasts:
                        live=checks.rain(self.d,p,q,inputs,now,{})
                        old=json.loads(r["baseline"])
                        tracked=old.get("departures",{})
                        if sent:=old.get("sent"):
                            tracked={str(sent):i}
                        forecasts[job]={tracked.get(str(w.due)):w.text for w in live.departures}
                    if i not in forecasts[job]:
                        continue
                    text=forecasts[job][i]
            except ERRORS:
                continue
            yield i,text,job

    def notify(self,now):
        # The shared project feed gets only a neutral prompt for owner jobs.
        for (p,) in self.db.execute("""SELECT DISTINCT j.project FROM standing_events e
                JOIN standing_jobs j ON j.id=e.job WHERE j.actor='' AND e.unread=1 AND j.expires>?
                AND j.state NOT IN ('Pausiert','Abgelaufen') AND e.prompted=0
                AND (e.until=0 OR e.until>?)""",(now,now)).fetchall():
            messages=list(self.inbox(p,"",now,True))
            if not messages:
                continue
            with self.db:
                self.db.executemany("UPDATE standing_events SET prompted=1 WHERE id=?",[(i,) for i,_,_ in messages])
                self.d.schedule.notify(p,"Daueraufträge","Neue Hinweise im Kontrollzentrum.")

    def leased(self,r,q,now):
        p=r["project"]
        current=self.get(p,r["id"])
        if (current["rev"]!=r["rev"] or current["state"]!="Läuft" or now>=current["expires"]
                or self.d.policy.view(p)["epoch"]!=r["epoch"]):
            raise Problem("Auftrag oder Freigabe inzwischen geändert.")
        self.allowed(p,q)
        checks.current(self.d,p,q)

    def spend(self,r,now):
        self.db.execute("DELETE FROM standing_budget WHERE stamp<=?",(now-86400,))
        n,total=self.db.execute("SELECT count(CASE WHEN job=? THEN 1 END),count(*) FROM standing_budget WHERE project=?",
                                (r["id"],r["project"])).fetchone()
        if n>=8 or total>=32:
            return False
        self.db.execute("INSERT INTO standing_budget VALUES(?,?,?)",(r["project"],r["id"],now))
        return True

    def failure(self,r,now,local=None):
        latest=self.get(r["project"],r["id"])
        if latest["rev"]!=r["rev"] or latest["state"]!="Läuft":
            return
        failures=r["failures"]+1
        review=failures>=3
        delay=60 if failures==1 else 300
        with self.db:
            if local:
                self.db.execute("UPDATE standing_jobs SET baseline=? WHERE id=?",(json.dumps(local.baseline),r["id"]))
                self.record_stock(r,local,now)
            self.db.execute("""UPDATE standing_jobs SET state=?,rev=rev+1,failures=?,last=?,due=? WHERE id=?""",
                ("Prüfen" if review else "Wiederholung",failures,now,now+delay,r["id"]))
            detail=("Drei Prüfungen fehlgeschlagen. Bitte Dienste prüfen und erneut freigeben." if review else
                    f"Datenquelle nicht erreichbar. Erneute Leseprüfung in {delay//60} Minuten.")
            audit(self.db,r,detail,notice=review,stamp=now)

    async def run(self,row,now,clock):
        p,i=row["project"],row["id"]
        q=json.loads(row["spec"])
        with self.db:
            claim=self.db.execute("""UPDATE standing_jobs SET state='Läuft',rev=rev+1 WHERE id=? AND rev=?
                AND state IN ('Aktiv','Wiederholung') AND due<=?""",(i,row["rev"],now))
            if not claim.rowcount:
                return
        r=self.get(p,i)
        self.running[i]=asyncio.current_task()

        async def fetch():
            self.leased(r,q,clock())
            query=phrase(p,q)
            if not query or query!=q["query"]:
                raise Problem("Öffentliche Suchfreigabe geändert.")
            with self.db:
                if not self.spend(r,clock()):
                    raise Budget()
            try:
                async with asyncio.timeout(50):
                    data=await webreports.report(self.d.front,query)
            except webreports.NoEvidence:
                data={"sources":[]}
            except ERRORS:
                if q["kind"]!="offers":
                    raise
                # The local shortage is still real when the public service is down.
                data={"sources":None}
            self.leased(r,q,clock())
            return data["sources"]

        try:
            self.leased(r,q,clock())
            result=await checks.evaluate(self.d,p,q,json.loads(r["baseline"]),now,fetch)
            end=clock()
            self.leased(r,q,end)
            if result.retry:
                self.failure(r,end,result)
                return
            state="Erledigt" if q["cap"]==3 else "Aktiv"
            due=(checks.next_device_day(r["created"],end) if q.get("cadence")=="daily"
                 else end+max(1,int(result.delay)))
            with self.db:
                if q["kind"]=="rain":
                    self.update_departures(r,result,end)
                elif "item" in q:
                    self.record_stock(r,result,end)
                else:
                    audit(self.db,r,result.text,result.steps,bool(result.notice),result.until,end)
                self.db.execute("""UPDATE standing_jobs SET state=?,rev=rev+1,baseline=?,runs=runs+1,
                    failures=0,last=?,due=? WHERE id=? AND rev=?""",
                    (state,json.dumps(result.baseline),end,due,i,r["rev"]))
        except asyncio.CancelledError:
            if self.db.execute("SELECT 1 FROM standing_jobs WHERE id=? AND rev=?",(i,r["rev"])).fetchone():
                with self.db:
                    self.db.execute("UPDATE standing_jobs SET state='Wiederholung',rev=rev+1 WHERE id=?",(i,))
            raise
        except Budget:
            with self.db:
                self.db.execute("UPDATE standing_jobs SET state='Wiederholung',due=?,rev=rev+1 WHERE id=?",(now+3600,i))
                audit(self.db,r,"Webbudget erreicht. Prüfung in einer Stunde.",stamp=now)
        except Problem:
            if self.db.execute("SELECT 1 FROM standing_jobs WHERE id=? AND rev=?",(i,r["rev"])).fetchone():
                self.pause(r,"Quellen, Frist oder Freigaben geändert. Bitte prüfen.")
        except ERRORS:
            try:
                self.leased(r,q,clock())
            except ERRORS:
                if self.db.execute("SELECT 1 FROM standing_jobs WHERE id=? AND rev=?",(i,r["rev"])).fetchone():
                    self.pause(r,"Freigabe während der Prüfung entzogen.")
            else:
                self.failure(r,clock())
        finally:
            self.running.pop(i,None)

    def busy(self):
        front=self.d.front
        return (not front.governor.idle() or self.d.plan.executing or self.d.issuing or self.board.running
                or getattr(getattr(front,"speakers",None),"busy",False))

    async def tick(self,now=None,*,web=None):
        clock=(lambda:int(time.time())) if now is None else lambda:now
        now=clock()
        if not self.board.enabled or not self.d.automation or self.d.front.remote or self.d.policy.stopped:
            return
        ready=[]
        for r in self.db.execute("""SELECT * FROM standing_jobs WHERE state IN ('Aktiv','Wiederholung','Läuft')""").fetchall():
            if r["expires"]<=now:
                self.pause(r,"Frist abgelaufen.",state="Abgelaufen")
                continue
            if r["state"]=="Läuft" or r["due"]>now or self.d.initiative.private(r["project"]):
                continue
            q=json.loads(r["spec"])
            if web is not None and web!=bool(q["query"]):
                continue
            # A due departure is urgent. Waiting jobs age into the next priority band.
            score=10*q["priority"]+min(50,(now-r["due"])//30)+(25 if q["kind"]=="rain" else 0)
            ready.append((-score,r["due"],r["id"],r))
        self.notify(now)
        if not ready or self.busy():
            return
        r=min(ready)[-1]
        job=asyncio.create_task(self.run(r,now,clock))
        try:
            await job
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
        self.notify(clock())

    async def loop(self,web):
        while True:
            await asyncio.sleep(15)
            try:
                await self.tick(web=web)
            except ERRORS:
                self.d.error="Dauerauftrag im Kontrollzentrum prüfen."


class Budget(Exception):
    pass
