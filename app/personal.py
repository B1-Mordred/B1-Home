"""Local personal organizer. External messages are data, never events or instructions."""
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from html.parser import HTMLParser
import hashlib
import json
import re
import secrets
import time
import unicodedata
from zoneinfo import ZoneInfo
from . import calendar12 as cal

ZONE=ZoneInfo("Europe/Berlin")
LABEL={"event":"Termin","task":"Aufgabe","decision":"Entscheidung","inbox":"Posteingang","draft":"E-Mail-Entwurf"}
SCHEMA="""
CREATE TABLE IF NOT EXISTS cards(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,kind TEXT,data TEXT,rev TEXT,due INT,done INT,
 origin TEXT DEFAULT '',notified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS reminder_gaps(project TEXT,card INT,due INT,PRIMARY KEY(project,card,due));
CREATE TRIGGER IF NOT EXISTS forget_reminder_gaps AFTER DELETE ON cards BEGIN
 DELETE FROM reminder_gaps WHERE project=old.project AND card=old.id; END;
CREATE INDEX IF NOT EXISTS card_dates ON cards(project,done,due);
CREATE UNIQUE INDEX IF NOT EXISTS imported_card ON cards(project,origin) WHERE origin<>'';
CREATE TABLE IF NOT EXISTS morning(project TEXT PRIMARY KEY,clock TEXT,workflow INT,last TEXT,epoch INT);
CREATE TABLE IF NOT EXISTS activity(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,kind TEXT,created INT,outcome TEXT,info TEXT,undo TEXT);
CREATE INDEX IF NOT EXISTS undo_expiry ON activity(created) WHERE undo<>'';
CREATE INDEX IF NOT EXISTS recent_activity ON activity(project,id);
CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY,project TEXT,epoch INT,expires INT,verb TEXT,
 service TEXT,prompt TEXT,state TEXT);
CREATE TABLE IF NOT EXISTS delegations(id TEXT PRIMARY KEY,project TEXT,selection TEXT);
"""
TABLES=("cards","reminder_gaps","morning","activity","tickets","delegations")


class CardChanged(ValueError):
    """The owner needs to compare with the current project state."""


class CardMissing(ValueError):
    """The editor's project no longer contains this card."""


class CardLinked(ValueError):
    """Dependants must be detached explicitly before removal."""


def clean(x,n,empty=False,lines=False):
    if not isinstance(x,str) or len(x)>n or any(unicodedata.category(c).startswith("C") and
                       not (lines and c in "\r\n\t") for c in x):
        raise ValueError()
    x=x.strip()
    if not x and not empty:
        raise ValueError()
    return x


def integer(v,lo=0,hi=4102444800):
    if type(v) is not int or not lo<=v<=hi:
        raise ValueError()
    return v


class AmbiguousOrMissingTime(ValueError):
    """Local time falls into a clock change."""


def wall(naive,zone=ZONE):
    choices={int(naive.replace(tzinfo=zone,fold=f).timestamp()) for f in (0,1)}
    valid=[t for t in choices if datetime.fromtimestamp(t,zone).replace(tzinfo=None)==naive]
    if len(valid)!=1:
        raise AmbiguousOrMissingTime("Keine eindeutige Ortszeit")
    return integer(valid[0],1)


def stamp(ts):
    return datetime.fromtimestamp(ts,ZONE).strftime("%d.%m.%Y %H:%M") if ts else "ohne Termin"


def address(text):
    if not re.fullmatch(r"[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9.-]{1,180}\.[A-Za-z]{2,30}",text):
        raise ValueError("Eine einzelne Mailadresse erforderlich")
    return text


def card(data):
    kind=data["kind"]
    if kind not in LABEL:
        raise ValueError()
    body=clean(data.get("body",""),12000,True,True)
    title=clean(data["title"],180)
    due=integer(data.get("due",0))
    end=integer(data.get("end",0)) if kind=="event" else 0
    if kind=="event":
        if not due or end<=due:
            raise ValueError("Termin und Ende prüfen")
        if data.get("allDay") is True:
            days=(datetime.fromtimestamp(end,ZONE).date()-datetime.fromtimestamp(due,ZONE).date()).days
            if days>31:
                raise ValueError("Ganztagstermine dürfen höchstens 31 Kalendertage umfassen.")
        elif end-due>31*86400:
            raise ValueError("Termin und Ende prüfen")
    contact=clean(data.get("contact",""),255,True)
    if kind=="draft" and contact:
        address(contact)
    extra=cal.properties(data,due,end) if kind=="event" else {}
    if kind in ("task","decision"):
        extra["minutes"]=integer(data.get("minutes",30),5,480)
        if "progress" in data:
            progress=data["progress"]
            if not isinstance(progress,dict) or progress["state"] not in ("done","remaining","missed"):
                raise ValueError()
            extra["progress"]=dict(state=progress["state"],until=integer(progress["until"],1))
    return dict(kind=kind,title=title,body=body,due=due,end=end,contact=contact,**extra,
        lead=integer(data.get("lead",15),0,10080),priority=integer(data.get("priority",2),1,3),
        done=bool(integer(data.get("done",0),0,1)) if type(data.get("done"))!=bool else data["done"],
        parent=integer(data.get("parent",0)),place=clean(data.get("place",""),160,True))


def outlook(item):
    return "\n".join(filter(None,[LABEL[item["kind"]]+" · "+item["title"],
          (stamp(item["due"])+(" – "+stamp(item["end"]) if item["end"] else "")+" · Berlin") if item["due"] else "",
          item.get("repeat",""),"Ganztägig" if item.get("allDay") else "",
          "Ausnahmen · "+", ".join(stamp(t) for t in item["exclude"]) if item.get("exclude") else "",
          f"Einzeln erledigt · {len(item['completed'])}" if item.get("completed") else "",
          cal.series_preview(item) if item.get("repeat") and not item["done"] else "",
          str(item["minutes"])+" Minuten" if "minutes" in item else "",
          "Fokus bis "+stamp(item["progress"]["until"])+" · "+
          {"done":"erledigt","remaining":"Restaufwand gemeldet","missed":"ausgefallen"}[item["progress"]["state"]]
          if item.get("progress") else "",
          item["place"],item["contact"],"Priorität "+str(item["priority"])+
          (f" · Erinnerung {item['lead']} Minuten vorher" if item["due"] else ""),
          f"Verknüpft mit #{item['parent']}" if item["parent"] else "",
          "Erledigt" if item["done"] else "",item["body"]]))


def unpack(r):
    return dict(json.loads(r["data"]),id=r["id"],rev=r["rev"])


def get(db,p,i,*,editing=False):
    row=db.execute("SELECT * FROM cards WHERE project=? AND id=?",(p,integer(i,1))).fetchone()
    if not row:
        if editing:
            raise CardMissing()
        raise ValueError()
    return unpack(row)


def validate(db,p,item,i=0):
    if item["parent"]:
        parent=get(db,p,item["parent"])
        if item["parent"]==i or parent["parent"]:
            raise ValueError("Keine Ketten oder Zyklen")
        if i and any(c["parent"]==i for c in items(db,p)):
            raise ValueError()
    if not i and db.execute("SELECT count(*) FROM cards WHERE project=?",(p,)).fetchone()[0]>=500:
        raise ValueError()
    if item["kind"]!="event" or item["done"]:
        return ""
    conflicts=cal.conflicts(items(db,p),item,i)
    return "\nZeitüberschneidung · "+", ".join(conflicts[:6]) if conflicts else ""


def save(db,p,item,i=0,rev="",origin=""):
    item=card(item)
    validate(db,p,item,i)
    next_rev=secrets.token_hex(12)
    values=(item["kind"],json.dumps(item,ensure_ascii=False),next_rev,item["due"],int(item["done"]))
    if i:
        before=get(db,p,i)
        if before["kind"]!=item["kind"]:
            raise ValueError()
        if before["rev"]!=rev:
            raise CardChanged()
        # Edits and reopening do not request a second notification for the same start.
        same_reminder=all(before.get(k)==item.get(k) for k in ("due","repeat","tz","lead"))
        if not same_reminder:
            db.execute("DELETE FROM reminder_gaps WHERE project=? AND card=?",(p,i))
        if db.execute("""UPDATE cards SET kind=?,data=?,rev=?,due=?,done=?,
               notified=CASE WHEN ? THEN notified ELSE 0 END
               WHERE project=? AND id=? AND rev=?""",(*values,same_reminder,p,i,rev)).rowcount!=1:
            raise CardChanged()
    else:
        before=None
        i=db.execute("""INSERT INTO cards(project,kind,data,rev,due,done,origin)
                      VALUES(?,?,?,?,?,?,?)""",(p,*values,origin)).lastrowid
    return dict(op="card",id=i,rev=next_rev,old=before)


def check_removal(db,p,i,rev):
    before=get(db,p,i)
    if before["rev"]!=rev:
        raise CardChanged()
    if any(c["parent"]==i for c in items(db,p)):
        raise CardLinked()
    return before


def remove(db,p,i,rev):
    before=check_removal(db,p,i,rev)
    db.execute("DELETE FROM cards WHERE project=? AND id=?",(p,i))
    db.execute("DELETE FROM alerts WHERE project=? AND title=?",(p,LABEL[before["kind"]]+" #"+str(i)))
    # Do not keep deleted mail, attachments or old values in undo data.
    db.execute("UPDATE activity SET undo='' WHERE project=? AND undo<>'' AND undo LIKE ?",
               (p,'%"op": "card", "id": '+str(i)+',%'))


def items(db,p):
    return [unpack(r) for r in db.execute("SELECT * FROM cards WHERE project=? ORDER BY id DESC LIMIT 500",(p,))]


def ordered(rows,now):
    def rank(r):
        score=r["priority"]*10
        if r["due"]:
            left=r["due"]-now
            score+=40 if left<0 else 25 if left<86400 else 12 if left<604800 else 0
        return r["done"],-score,r["due"] or 10**12,-r["id"]
    return sorted(rows,key=rank)


def select_occurrence(item,due):
    due=integer(due,1)
    event=next((e for e in cal.instances(item,due,due+1) if e["due"]==due),None)
    if event is None:
        raise ValueError("Termin nicht in der Serie")
    return event


def complete_occurrence(item,choice):
    if (not item.get("repeat") or item["done"] or not isinstance(choice,dict)
            or type(choice.get("done"))!=bool):
        raise ValueError()
    due=integer(choice["due"],1)
    completed=set(item.get("completed",()))
    if choice["done"]:
        select_occurrence(item,due)
        completed.add(due)
    elif due in completed:
        completed.remove(due)
    else:
        raise ValueError()
    return card(dict(item,completed=sorted(completed)))


def series_scope(item):
    action="Dies beendet die gesamte Serie." if item["done"] else "Dies öffnet die gesamte Serie wieder."
    now=int(time.time())
    upcoming=[stamp(e["due"]) for e in cal.instances(item,now,now+366*cal.DAY)]
    return (action+"\nBetroffene Vorkommen in den nächsten 366 Tagen · "+str(len(upcoming))+
            ("\n"+", ".join(upcoming[:8]) if upcoming else "")+"\n")


def summary(db,p,now=None,mode="heute",ident=0,occurrence=None):
    now=int(time.time()) if now is None else now
    rows=ordered([c for c in items(db,p) if not c["done"]],now)
    headings={"termine":"event","entscheidungen":"decision","aufgaben":"task","post":"inbox"}
    event=None
    today=datetime.fromtimestamp(now,ZONE)
    lines=[p+" · "+today.strftime("%d.%m.%Y")+" · Berlin"]
    if mode=="vorbereiten":
        event=get(db,p,ident)
        if event["kind"]!="event":
            raise ValueError()
        lines.append("Vorbereitung")
        if event.get("repeat"):
            selected=(select_occurrence(event,occurrence) if occurrence is not None
                      else next(cal.instances(event,now,now+732*cal.DAY),None))
            if selected:
                lines+=["Vorkommen · "+stamp(selected["due"])+" – "+stamp(selected["end"]),
                        outlook(dict(selected,repeat="",exclude=[]))]
            else:
                lines.append(event["title"]+" · kein Vorkommen in den nächsten 732 Tagen")
            lines.append("Serienregel · "+event["repeat"])
        else:
            lines.append(outlook(event))
        rows.sort(key=lambda c:c["parent"]!=ident)
    elif mode not in ("heute",*headings):
        raise ValueError()
    for k in ("event","task","decision","inbox"):
        if mode in headings and headings[mode]!=k or event and k=="event":
            continue
        subset=[r for r in rows if r["kind"]==k]
        if k=="event":
            subset=cal.events(subset,now,now+(2 if mode=="heute" else 367)*cal.DAY)
            if mode=="heute":
                subset=[c for c in subset if datetime.fromtimestamp(c["due"],ZONE).date()<=today.date()]
        if event:
            subset=[r for r in subset if r["parent"]==ident or not r["parent"] and k!="inbox"]
        lines.append("\n"+LABEL[k]+f" · {len(subset)}")
        for r in subset[:12]:
            overdue="Überfällig · " if r["due"] and r["due"]<now and k!="event" else ""
            link="Direkt verknüpft · " if event and r["parent"]==ident else ""
            lines.append(f"#{r['id']}  {link}{overdue}{r['title']} · {stamp(r['due'])}")
    if mode in ("heute","vorbereiten"):
        decisions=db.execute("""SELECT body FROM items WHERE project=? AND kind='decision'
                                 ORDER BY created DESC LIMIT 4""",(p,))
        lines+=["Beschluss · "+r[0] for r in decisions]
        for r in db.execute("""SELECT id,status FROM plans WHERE project=? AND status IN
                     ('Prüfung offen','Unterbrochen','Belege fehlen') ORDER BY id DESC LIMIT 5""",(p,)):
            lines.append(f"Auftrag #{r[0]} · {r[1]}")
    return "\n".join(lines)[:4600]


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.skip=0

    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","head","noscript","form","svg"):
            self.skip+=1

    def handle_endtag(self,tag):
        if tag in ("script","style","head","noscript","form","svg") and self.skip:
            self.skip-=1

    def handle_data(self,data):
        if not self.skip:
            self.parts.append(data)


def mail(blob):
    try:
        return decode_message(blob)
    except (LookupError,RecursionError,TypeError) as error:
        raise ValueError("Keine lesbare Textnachricht") from error


def decode_message(blob):
    if not 1<=len(blob)<=1024*1024:
        raise ValueError()
    msg=BytesParser(policy=policy.default).parsebytes(blob)
    part=msg.get_body(preferencelist=("plain","html"))
    if part is None:
        raise ValueError("Kein Textteil")
    content=part.get_content()
    if part.get_content_type()=="text/html":
        parser=Plain()
        parser.feed(content)
        content="\n".join(parser.parts)
    sender=parseaddr(str(msg.get("From","")))[1]
    subject=" ".join(str(msg.get("Subject","Ohne Betreff")).split())
    return card(dict(kind="inbox",contact=sender,title=subject[:180] or "Ohne Betreff",body=content[:12000]))


def eml(data,account=""):
    item=card(data)
    if item["kind"]!="draft" or not item["body"]:
        raise ValueError()
    msg=EmailMessage(policy=policy.SMTP)
    msg["To"]=address(item["contact"])
    if account:
        msg["From"]=address(account)
    msg["Subject"]=item["title"]
    msg.set_content(item["body"])
    return msg.as_bytes()


def calendar(blob):
    return cal.parse(blob)


def ics(item,uid=None):
    if item["kind"]!="event":
        raise ValueError()
    lines=cal.export_lines(item,uid or f"jarvis-{item['id']}@b1.invalid",time.time())
    result=[]
    for line in lines:
        current=""
        for char in line:
            if len((current+char).encode())>74:
                result.append(current)
                current=" "
            current+=char
        result.append(current)
    return ("\r\n".join(result)+"\r\n").encode()


def fingerprint(item):
    return hashlib.sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()
