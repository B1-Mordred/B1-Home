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

ZONE=ZoneInfo("Europe/Berlin")
LABEL={"event":"Termin","task":"Aufgabe","decision":"Entscheidung","inbox":"Posteingang","draft":"E-Mail-Entwurf"}
SCHEMA="""
CREATE TABLE IF NOT EXISTS cards(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,kind TEXT,data TEXT,rev TEXT,due INT,done INT,
 origin TEXT DEFAULT '',notified INTEGER DEFAULT 0);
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
TABLES=("cards","morning","activity","tickets","delegations")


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


def wall(naive,zone=ZONE):
    choices={int(naive.replace(tzinfo=zone,fold=f).timestamp()) for f in (0,1)}
    valid=[t for t in choices if datetime.fromtimestamp(t,zone).replace(tzinfo=None)==naive]
    if len(valid)!=1:
        raise ValueError("Keine eindeutige Ortszeit")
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
    if kind=="event" and (not due or end<=due or end-due>31*86400):
        raise ValueError("Termin und Ende prüfen")
    contact=clean(data.get("contact",""),255,True)
    if kind=="draft" and contact:
        address(contact)
    return dict(kind=kind,title=title,body=body,due=due,end=end,contact=contact,
        lead=integer(data.get("lead",15),0,10080),priority=integer(data.get("priority",2),1,3),
        done=bool(integer(data.get("done",0),0,1)) if type(data.get("done"))!=bool else data["done"],
        parent=integer(data.get("parent",0)),place=clean(data.get("place",""),160,True))


def outlook(item):
    return "\n".join(filter(None,[LABEL[item["kind"]]+" · "+item["title"],
          (stamp(item["due"])+(" – "+stamp(item["end"]) if item["end"] else "")+" · Berlin") if item["due"] else "",
          item["place"],item["contact"],"Priorität "+str(item["priority"])+
          (f" · Erinnerung {item['lead']} Minuten vorher" if item["due"] else ""),
          f"Verknüpft mit #{item['parent']}" if item["parent"] else "",
          "Erledigt" if item["done"] else "",item["body"]]))


def unpack(r):
    return dict(json.loads(r["data"]),id=r["id"],rev=r["rev"])


def get(db,p,i):
    row=db.execute("SELECT * FROM cards WHERE project=? AND id=?",(p,integer(i,1))).fetchone()
    if not row:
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
    conflicts=[c["title"] for c in items(db,p) if c["kind"]=="event" and c["id"]!=i and not c["done"]
               and c["due"]<item["end"] and item["due"]<c["end"]]
    return "\nZeitüberschneidung · "+", ".join(conflicts[:6]) if conflicts else ""


def save(db,p,item,i=0,rev="",origin=""):
    item=card(item)
    validate(db,p,item,i)
    next_rev=secrets.token_hex(12)
    values=(item["kind"],json.dumps(item,ensure_ascii=False),next_rev,item["due"],int(item["done"]))
    if i:
        before=get(db,p,i)
        if before["kind"]!=item["kind"] or before["rev"]!=rev:
            raise ValueError()
        if db.execute("""UPDATE cards SET kind=?,data=?,rev=?,due=?,done=?,notified=0
               WHERE project=? AND id=? AND rev=?""",(*values,p,i,rev)).rowcount!=1:
            raise ValueError()
    else:
        before=None
        i=db.execute("""INSERT INTO cards(project,kind,data,rev,due,done,origin)
                      VALUES(?,?,?,?,?,?,?)""",(p,*values,origin)).lastrowid
    return dict(op="card",id=i,rev=next_rev,old=before)


def remove(db,p,i,rev):
    before=get(db,p,i)
    if before["rev"]!=rev or any(c["parent"]==i for c in items(db,p)):
        raise ValueError("Verknüpfungen zuerst lösen")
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


def summary(db,p,now=None,mode="heute",ident=0):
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
        lines+=["Vorbereitung",outlook(event)]
        rows.sort(key=lambda c:c["parent"]!=ident)
    elif mode not in ("heute",*headings):
        raise ValueError()
    for k in ("event","task","decision","inbox"):
        if mode in headings and headings[mode]!=k or event and k=="event":
            continue
        subset=[r for r in rows if r["kind"]==k]
        if k=="event":
            subset=sorted((r for r in subset if r["end"]>=now),key=lambda c:c["due"])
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
    """Deliberately narrow iCalendar import. Reject unsupported time or recurrence semantics."""
    if not 1<=len(blob)<=512000:
        raise ValueError()
    text=re.sub(r"\r?\n[ \t]","",blob.decode("utf-8-sig"))
    events=[]
    current=None
    for line in text.splitlines():
        if line.startswith("METHOD:") and line!="METHOD:PUBLISH":
            raise ValueError("Kalenderaktualisierungen nicht unterstützt")
        if line=="BEGIN:VEVENT":
            if current is not None or len(events)>=30:
                raise ValueError()
            current={}
        elif line=="END:VEVENT" and current is not None:
            current.setdefault("end",current["due"]+3600)
            events.append(card(dict(current,kind="event")))
            current=None
        elif current is not None:
            raw,_,v=line.partition(":")
            k,_,params=raw.partition(";")
            if k=="STATUS" and v=="CANCELLED":
                raise ValueError()
            if k in ("RRULE","EXRULE","EXDATE","RDATE","RECURRENCE-ID","BEGIN","ATTACH"):
                raise ValueError("Nur einfache Einzeltermine")
            if k in ("SUMMARY","DESCRIPTION","LOCATION"):
                current[{"SUMMARY":"title","DESCRIPTION":"body","LOCATION":"place"}[k]]=re.sub(
                      r"\\([\\,;nN])",lambda m:"\n" if m[1].lower()=="n" else m[1],v)
            if k in ("DTSTART","DTEND"):
                if params not in ("","TZID=Europe/Berlin","TZID=UTC"):
                    raise ValueError()
                dt=datetime.strptime(v.rstrip("Z"),"%Y%m%dT%H%M%S")
                current["due" if k=="DTSTART" else "end"]=wall(dt,timezone.utc if v.endswith("Z") or params=="TZID=UTC" else ZONE)
    if current is not None or not events:
        raise ValueError()
    return events


def ics(item):
    if item["kind"]!="event":
        raise ValueError()
    def utc(t):
        return datetime.fromtimestamp(t,timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    def esc(s):
        return s.replace("\\","\\\\").replace(",","\\,").replace(";","\\;").replace("\r","").replace("\n","\\n")
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//B1//Home//DE","BEGIN:VEVENT",
           f"UID:jarvis-{item['id']}@b1.invalid","DTSTAMP:"+utc(time.time()),"DTSTART:"+utc(item["due"]),
           "DTEND:"+utc(item["end"]),"SUMMARY:"+esc(item["title"]),"LOCATION:"+esc(item["place"]),
           "DESCRIPTION:"+esc(item["body"]),"END:VEVENT","END:VCALENDAR"]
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
