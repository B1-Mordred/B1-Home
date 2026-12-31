"""Phase 12 dispatcher. Each draft and reconciliation snapshot is local, scoped and short-lived."""
import asyncio
import base64
import json
import secrets
import time
from datetime import datetime, timedelta
from . import caldav, calendar12 as cal, connections, dayplan, mailbox12 as mail, personal as pe

READ={"events","risks","letters","letter","commitments"}
DRAFT={"dayPlan","slots","meeting","extract"}
SECRET={"davScan","davApply","davBatch","archive","resetCursor","eraseLetter","homeStatus","clearArchive"}
TOOLS={
    "events":["calendar"],"slots":["calendar"],"risks":["calendar","tasks"],
    "dayPlan":["calendar","tasks","plan"],"reserve":["calendar","tasks","plan"],
    "workHours":["calendar","tasks","rules"],"meeting":["calendar","tasks","files","memory","mail","plan"],
    "extract":["tasks"],"letters":["mail"],"letter":["mail"],"commitments":["tasks","mail"],
    "dismissLead":["tasks","mail"],"importMail":["mail"],"eraseLetter":["mail"],"clearArchive":["mail"],
    "archive":["mail"],"resetCursor":["mail"],"davScan":["calendar"],"davApply":["calendar"],"davBatch":["calendar"],"homeStatus":["home"]}
TABLES=("letters","letter_parts","mail_cursors","leads","lead_cards","focus_blocks","dav_links","work_hours","risk_marks","plan_refresh")
NETWORK={"davScan","davApply","davBatch","archive","resetCursor","homeStatus"}


def local_hours(settings):
    return settings.get("warn") is False and settings.get("refresh") is False


def permissions(a,n):
    k=a["kind"]
    tools=list(TOOLS[k])
    if k=="extract":
        if a.get("letter"):
            tools.append("mail")
        if a.get("doc"):
            tools.append("files")
        if a.get("ai"):
            tools.append("plan")
    if k=="workHours" and a["settings"].get("refresh") is True:
        tools.append("plan")
        n=4
    if k=="reserve" and a.get("auto") is True:
        n=4 if len(a["indices"])>1 else 3
    return tools,n


def undo(db,p,u):
    if u["op"]=="davBatch":
        for row in reversed(u["changes"]):
            caldav.undo_pull(db,p,row)
    elif u["op"]=="dav":
        caldav.undo_pull(db,p,u)
    elif u["op"]=="letters":
        for ident in u["ids"]:
            if db.execute("DELETE FROM letters WHERE project=? AND id=? AND card IS NULL",(p,ident)).rowcount!=1:
                raise ValueError()
        if u.get("cursor"):
            key,validity,after,before=u["cursor"]
            if db.execute("UPDATE mail_cursors SET position=? WHERE project=? AND account=? AND validity=? AND position=?",
                          (before,p,key,validity,after)).rowcount!=1:
                raise ValueError()


def occurrence(row,now):
    if not row.get("repeat") or row["done"]:
        return row
    if row["due"]>now and row["due"] not in cal.inactive_starts(row):
        return row
    upcoming=next(cal.instances(row,now,max(now,row["due"])+cal.DAY*732),None)
    return upcoming or dict(row,finished=True)


class Companion:
    def __init__(self,ops):
        self.ops=ops
        self.d=ops.d
        self.db=ops.db
        self.snapshots={}
        self.last=0
        self.db.executescript(mail.SCHEMA+caldav.SCHEMA+dayplan.SCHEMA)
        self.db.create_function("mail_allowed",1,lambda p:int(self.d.policy.limit(p,"mail")>=2))
        # Older archives can still contain completed or withdrawn proposals.
        self.db.create_function("lead_open",1,lambda phrase:int(not dayplan.lead_status(phrase)))
        with self.db:
            for p,i in self.db.execute("""SELECT project,id FROM cards c WHERE kind='inbox' AND mail_allowed(project)
                    AND NOT EXISTS(SELECT 1 FROM letters l WHERE l.project=c.project AND l.card=c.id)""").fetchall():
                dayplan.cache_leads(self.db,p,mail.from_card(self.db,p,i))

    def hours_allowed(self,p,raw):
        try:
            settings=json.loads(raw)
            if not isinstance(settings,dict):
                return False
            # The original five-field format predates automatic plan updates.
            settings.setdefault("refresh",False)
            dayplan.validate(settings)
        except (ValueError,TypeError):
            return False
        # A confirmed passive time window schedules no reminders or plan runs.
        if local_hours(settings):
            return True
        tools,n=permissions({"kind":"workHours","settings":settings},2)
        return all(self.d.policy.limit(p,t)>=n for t in tools)

    def drop(self,p,*,keep_hours=None):
        for k,r in tuple(self.snapshots.items()):
            if r[0]==p:
                del self.snapshots[k]
        if keep_hours is not None:
            row=self.db.execute("SELECT settings FROM work_hours WHERE project=? AND epoch=?",
                                (p,keep_hours)).fetchone()
            if row and self.hours_allowed(p,row[0]):
                self.db.execute("UPDATE work_hours SET epoch=? WHERE project=? AND epoch=?",
                                (keep_hours+1,p,keep_hours))
                return
        self.db.execute("DELETE FROM work_hours WHERE project=?",(p,))
        self.db.execute("DELETE FROM plan_refresh WHERE project=?",(p,))
        self.db.execute("DELETE FROM risk_marks WHERE project=?",(p,))

    def tick(self,now):
        for k,row in tuple(self.snapshots.items()):
            if row[2]<time.monotonic():
                del self.snapshots[k]
        if self.d.automation and not self.d.front.remote and not 0<=now-self.last<60:
            self.last=now
            dayplan.warn(self.ops,now)

    def store(self,p,kind,value):
        while len(self.snapshots)>=6:
            self.snapshots.pop(next(iter(self.snapshots)))
        key=secrets.token_urlsafe(24)
        self.snapshots[key]=(p,kind,time.monotonic()+300,self.d.revision.get(p,0)+int(kind=='dav'),value)
        return key

    def snapshot(self,p,kind,key):
        scope,op,until,revision,val=self.snapshots[key]
        if scope!=p or op!=kind or until<time.monotonic() or self.d.revision.get(p,0)!=revision:
            raise ValueError("Vorschlag abgelaufen. Neu laden.")
        return val

    def state(self,p):
        cfg=dayplan.settings(self.db,p)
        rev=pe.fingerprint([p,self.d.policy.view(p)["epoch"],cfg])
        return dict(hours=cfg,hoursRev=rev,archive=mail.stats(self.db,p),leads=self.db.execute(
            """SELECT count(*) FROM leads s WHERE s.project=? AND NOT EXISTS (
               SELECT 1 FROM lead_cards b WHERE b.project=s.project AND b.letter=s.letter AND b.phrase=s.phrase)
               AND lead_open(s.phrase)""",
            (p,)).fetchone()[0])

    async def read(self,p,q,a,check):
        k=q["kind"]
        now=int(time.time())
        if k=="events":
            days=pe.integer(a.get("days",30),1,92)
            if a.get("start"):
                day=datetime.strptime(a["start"],"%Y-%m-%d")
                start=pe.wall(day)
                # The exclusive boundary can lie beyond the last storable event in 2099.
                end=int((day+timedelta(days=days)).replace(tzinfo=pe.ZONE).timestamp())
            else:
                # Without a date this remains a rolling interval from the current instant.
                start,end=now,now+days*cal.DAY
            items=cal.events(pe.items(self.db,p),start,end)
            label="Termin" if len(items)==1 else "Termine"
            return dict(text=f"{len(items)} {label} · bis zu 250 angezeigt",total=len(items),
                        events=[dict(id=c["id"],title=c["title"],due=c["due"],end=c["end"],
                                     rev=c["rev"],allDay=c.get("allDay",False)) for c in items[:250]])
        if k=="slots":
            result=dayplan.slots(pe.items(self.db,p),now,dayplan.settings(self.db,p),a["minutes"])
            return dict(slots=result,text="Freie Zeitfenster für die nächsten 15 Tage")
        if k=="risks":
            risks=dayplan.risks(self.db,p,now)
            return dict(text="\n".join(dayplan.risk_text(r) for r in risks) or "Aktuell kein erkennbares Fristrisiko.")
        if k=="dayPlan":
            rev=self.d.revision.get(p,0)
            def current():
                check()
                if rev!=self.d.revision.get(p,0):
                    raise ValueError()
            result=await dayplan.day(self.d,p,a.get("ai") is True,now,check=current)
            current()
            result["snapshot"]=self.store(p,"plan",result["blocks"])
            return result
        if k=="meeting":
            c=pe.get(self.db,p,q["id"])
            if a.get("due"):
                c=pe.select_occurrence(c,a["due"])
            return await dayplan.packet(self.d,p,c,a.get("term",""),a.get("ai") is True,occurrence=a.get("due"),check=check)
        if k=="letters":
            return await mail.search(self.d,p,a["term"],check=check)
        if k=="letter":
            return mail.get(self.db,p,q["id"])
        if k=="extract":
            return await dayplan.extract(self.d,p,a,check=check)
        if k=="commitments":
            rows=self.db.execute("""SELECT l.id,l.title,l.stamp,s.phrase,s.kind,1 AS cached,
                (SELECT min(b.card) FROM lead_cards b WHERE b.project=s.project
                 AND b.letter=s.letter AND b.phrase=s.phrase) AS linked_id
                FROM leads s JOIN letters l ON l.id=s.letter AND l.project=s.project
                WHERE s.project=? ORDER BY lead_open(s.phrase) DESC,linked_id IS NULL DESC,l.id DESC LIMIT 100""",(p,))
            hints=[]
            for row in rows:
                hint=dict(row)
                hint["card"]=hint.pop("linked_id") or 0
                hint.update(dayplan.deadline(hint["phrase"],hint.pop("stamp")))
                hints.append(hint)
            return dayplan.review_leads(self.db,p,hints)
        raise ValueError()

    async def prepare(self,p,q,a):
        k=q["kind"]
        if k=="workHours":
            cfg=dayplan.validate(a["settings"])
            if (cfg["warn"] or cfg["refresh"]) and not self.d.automation:
                raise ValueError()
            old=dayplan.settings(self.db,p)
            rev=pe.fingerprint([p,q["epoch"],old])
            if ("hoursOwner" in q and "hoursRev" not in a) or a.get("hoursRev",rev)!=rev:
                raise pe.CardChanged()
            q.update(settings=cfg,before=old)
            labels=dict(start="Beginn",stop="Ende",buffer="Puffer",weekend="Wochenende",
                        warn="Fristwarnung",refresh="KI-Plan")
            def display(val):
                return ("an" if val else "aus") if type(val)==bool else str(val)
            changes=[f"{label} · {display(old[key])} → {display(cfg[key])}"
                     for key,label in labels.items() if old[key]!=cfg[key]]
            return (("Lokale Einrichtung mit Anmeldecode · keine Termin- oder Aufgabenfreigabe.\n"
                     if "hoursOwner" in q else "")+"\n".join(changes or ["Keine Änderung"])+"\n\n"+
                   f"Arbeitszeit Berlin · {cfg['start']} bis {cfg['stop']} Uhr · Puffer {cfg['buffer']} Minuten\n"
                   +("Jeden Tag" if cfg["weekend"] else "Montag bis Freitag")+
                   (" · Fristrisiken automatisch melden" if cfg["warn"] else " · Fristwarnung aus")+
                   ("\nLokale KI bei Änderungen im Leerlauf einplanen · nur Vorschläge" if cfg["refresh"] else ""))
        if k=="reserve":
            rows=self.snapshot(p,"plan",a["snapshot"])
            indices=a["indices"]
            if (not isinstance(indices,list) or not 1<=len(indices)<=30 or len(set(indices))!=len(indices)
                    or q["level"]>=3 and not self.d.automation):
                raise ValueError()
            q["cards"]=[]
            late=[]
            pending=dayplan.pending_focus(self.db,p,time.time())
            for n in indices:
                block=rows[pe.integer(n,0,len(rows)-1)]
                src=pe.get(self.db,p,block["id"])
                if (src["done"] or src["parent"] or not block["bookable"] or block["due"]<=time.time()
                        or pending.get(src["id"],{}).get("end",0)>src.get("progress",{}).get("until",0)):
                    raise ValueError()
                if block["late"]:
                    if q["level"]>=3:
                        raise ValueError("Für verspätete Blöcke die Vorschau verwenden.")
                    late.append(f"#{block['id']} · {block['late']} Min. nach Frist · {pe.stamp(src['due'])}")
                item=pe.card(dict(kind="event",title=("Fokus · "+src["title"])[:180],
                                  due=block["due"],end=block["end"],parent=src["id"],lead=5))
                if pe.validate(self.db,p,item):
                    raise ValueError()
                q["cards"].append(item)
            return "\n".join(late+["Lokal im Kalender eintragen",*map(pe.outlook,q["cards"])])
        if k=="dismissLead":
            q["phrase"]=pe.clean(a["phrase"],400)
            return "Vorschlag ausblenden · Mail #"+str(q["id"])+"\n"+q["phrase"]
        if k=="importMail":
            files=a["files"]
            if not isinstance(files,list) or not 1<=len(files)<=100:
                raise ValueError()
            q["letters"]=await asyncio.to_thread(lambda:[mail.parse(base64.b64decode(v,validate=True)) for v in files])
            return "Lokales Mailarchiv · Text ohne Anhänge indexieren\n"+"\n".join(
                    row["sender"]+" · "+row["title"] for row in q["letters"])
        if k=="eraseLetter":
            item=mail.get(self.db,p,q["id"])
            if item["card"]:
                raise ValueError("Posteingangseintrag direkt löschen")
            return "Dauerhaft aus dem Archiv entfernen · "+item["title"]
        if k=="clearArchive":
            size=self.db.execute("SELECT COUNT(*) FROM letters WHERE project=? AND card IS NULL",(p,)).fetchone()[0]
            return f"{size} selbstständige Archivnachrichten, Index und Abrufstände unwiderruflich löschen. Posteingangskarten bleiben erhalten."
        options=await connections.call(p,"options")
        q["options"]=options
        if k=="homeStatus" and options["entities"]:
            return "Gerätezustände lesen\n"+"\n".join(options["entities"])
        if k=="resetCursor":
            q["account"]=options["folders"][a["folder"]]
            cursor=self.db.execute("SELECT validity,position FROM mail_cursors WHERE project=? AND account=?",
                                   (p,q["account"])).fetchone()
            if not cursor:
                raise ValueError()
            q["cursor"]=tuple(cursor)
            return (f"Abrufstand zurücksetzen · {options['account']} / {a['folder']} · UID {cursor[1]}\n"
                    "Der nächste Abruf beginnt von vorn. Archivnachrichten bleiben erhalten. Bei geänderten "
                    "Serverkennungen können Dubletten entstehen. Kein Zugriff auf das Postfach bei diesem Schritt.")
        if k=="archive":
            folder=a["folder"]
            key=options["folders"][folder]
            q.update(folder=folder,account=key,limit=pe.integer(a.get("limit",250),1,5000))
            return (f"IMAP lesend · {options['account']} / {folder}\nBis zu {q['limit']} Nachrichten ab dem letzten Stand "
                    "lokal indexieren. Keine Anhänge öffnen, keine Lesemarkierung. Bei Abbruch bleiben abgeschlossene Pakete bestehen.")
        calendar=options["calendar"]
        if k=="davScan":
            return "CalDAV-Kalender lesend vergleichen · "+calendar["url"]
        if k in ("davApply","davBatch"):
            key,rows=self.snapshot(p,"dav",a["snapshot"])
            if key!=calendar["key"]:
                raise ValueError()
            if k=="davBatch":
                q["group"]=caldav.inbound(rows)
                if not q["group"]:
                    raise ValueError()
                return calendar["url"]+"\nNur lokal übernehmen · "+str(len(q["group"]))+"\n\n"+"\n\n".join(
                    caldav.prepare(self.db,p,row,"pull") for row in q["group"])+cal.overlaps(
                    row["server"]["item"] for row in q["group"])
            q.update(dav=rows[pe.integer(a["index"],0,len(rows)-1)],choice=a["choice"])
            return calendar["url"]+"\n"+caldav.prepare(self.db,p,q["dav"],q["choice"])
        raise ValueError()

    def save_mail(self,p,q,letters,cursor=None):
        ids=[]
        with self.db:
            for key,letter in letters:
                ident=mail.add(self.db,p,letter,key)
                if ident:
                    ids.append(ident)
                    dayplan.cache_leads(self.db,p,ident)
            if cursor:
                key,validity,position,_=cursor
                self.db.execute("INSERT OR REPLACE INTO mail_cursors VALUES(?,?,?,?)",(p,key,validity,position))
            u=dict(op="letters",ids=ids,tools=["mail"],cursor=cursor) if ids else None
            self.ops.audit(p,q["kind"],"Indexiert",str(len(ids)),u)
        return len(ids)

    async def archive(self,p,q):
        key=q["account"]
        saved=self.db.execute("SELECT validity,position FROM mail_cursors WHERE project=? AND account=?",(p,key)).fetchone()
        validity,pos=tuple(saved) if saved else (0,0)
        added=skipped=seen=0
        done=False
        for _ in range(250):
            self.ops.require(p,q)
            batch=await connections.call(p,"archive",folder=q["folder"],validity=validity,
                    position=pos,limit=min(25,q["limit"]-seen))
            self.ops.require(p,q)
            if (validity and validity!=batch["validity"] or batch["position"]<pos or
                    batch["position"]==pos and not batch["done"]):
                raise ValueError("Abrufstand prüfen")
            validity=batch["validity"]
            letters=[(f"imap:{key}:{validity}:{row['uid']}",row["letter"]) for row in batch["items"]]
            added+=self.save_mail(p,q,letters,[key,validity,batch["position"],pos])
            pos=batch["position"]
            skipped+=batch["skipped"]
            seen+=len(letters)+batch["skipped"]
            done=batch["done"]
            if done or seen>=q["limit"]:
                break
            await asyncio.sleep(.2)
        return {"text":f"Neu indexiert · {added} · nicht lesbar oder zu groß · {skipped} · UID {pos}\n"+
            ("Ordner bis zum aktuellen Stand geprüft." if done else "Weiterer Abruf ab dem gespeicherten Stand möglich.")}

    async def execute(self,p,q):
        k=q["kind"]
        if k in NETWORK:
            if await connections.call(p,"options")!=q["options"]:
                raise ValueError()
            self.ops.require(p,q)
            self.ops.log(p,k,"Freigegeben")
        if k=="homeStatus":
            return await connections.call(p,"homeStatus")
        if k=="archive":
            return await self.archive(p,q)
        if k=="davScan":
            result=await connections.call(p,"davScan")
            self.ops.require(p,q)
            key=q["options"]["calendar"]["key"]
            rows=caldav.compare(self.db,p,key,result)
            self.ops.log(p,k,"Verglichen",str(len(rows)))
            tag=self.store(p,"dav",(key,rows))
            return dict(text=f"{len(rows)} Unterschiede · {len(result['skipped'])} geschützte oder nicht unterstützte Einträge",
                        snapshot=tag,rows=caldav.summary(rows),batch=len(caldav.inbound(rows)))
        if k=="davBatch":
            return await caldav.pull_group(self.ops,p,q,connections.call)
        if k=="davApply":
            return await caldav.apply(self.ops,p,q,connections.call)
        if k=="importMail":
            total=self.save_mail(p,q,[(None,row) for row in q["letters"]])
            return {"text":f"{total} neue E-Mails lokal indexiert."}
        undo=None
        with self.db:
            if k=="workHours":
                if q["before"]!=dayplan.settings(self.db,p):
                    raise pe.CardChanged()
                self.db.execute("INSERT OR REPLACE INTO work_hours VALUES(?,?,?)",
                    (p,json.dumps(q["settings"]),q["epoch"]))
                self.db.execute("DELETE FROM risk_marks WHERE project=?",(p,))
            elif k=="dismissLead":
                if self.db.execute("DELETE FROM leads WHERE project=? AND letter=? AND phrase=?",
                                   (p,q["id"],q["phrase"])).rowcount!=1:
                    raise ValueError()
            elif k=="reserve":
                now=time.time()
                owners={c["id"] for c in dayplan.planning_rows(self.db,p,now)
                        if not c["done"] and not c.get("pendingFocus") and c["kind"] in ("task","decision")}
                if any(c["parent"] not in owners or c["due"]<=now or pe.validate(self.db,p,c) for c in q["cards"]):
                    raise ValueError("Zeitplan nicht mehr aktuell")
                undo=dict(op="import",items=[pe.save(self.db,p,c) for c in q["cards"]],tools=q["tools"])
                self.db.executemany("INSERT INTO focus_blocks VALUES(?,?,?)",
                                    [(p,row["id"],row["rev"]) for row in undo["items"]])
            elif k=="resetCursor":
                key=q["account"]
                if self.db.execute("""DELETE FROM mail_cursors WHERE project=? AND account=? AND validity=?
                        AND position=?""",(p,key,*q["cursor"])).rowcount!=1:
                    raise ValueError()
                # Pre-reset imports stay reversible without rewinding a later generation.
                for i,raw in self.db.execute("""SELECT id,undo FROM activity
                        WHERE project=? AND kind='archive' AND undo<>'' AND instr(undo,?)>0""",(p,key)).fetchall():
                    old=json.loads(raw)
                    if old.get("cursor") and old["cursor"][0]==key:
                        old["cursor"]=None
                        self.db.execute("UPDATE activity SET undo=? WHERE project=? AND id=?",(json.dumps(old),p,i))
            elif k=="eraseLetter":
                if self.db.execute("DELETE FROM letters WHERE project=? AND id=? AND card IS NULL",
                                   (p,q["id"])).rowcount!=1:
                    raise ValueError()
            elif k=="clearArchive":
                self.db.execute("DELETE FROM letters WHERE project=? AND card IS NULL",(p,))
                self.db.execute("DELETE FROM mail_cursors WHERE project=?",(p,))
                self.db.execute("UPDATE activity SET undo='' WHERE project=? AND kind IN ('archive','importMail')",(p,))
            else:
                raise ValueError()
            self.ops.audit(p,k,"Automatisch" if q["level"]>2 else "Freigegeben","",undo)
        return {"text":"Erledigt."}
