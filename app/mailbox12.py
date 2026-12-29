"""Separate, project-scoped text and E5 index. No HTML rendering, attachments or remote lookups."""
from datetime import timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
import hashlib
import imaplib
import re
import ssl
import unicodedata
import numpy as np
from . import knowledge, memory, personal as pe, shelf

SCHEMA="""
CREATE TABLE IF NOT EXISTS letters(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,origin TEXT,title TEXT,sender TEXT,stamp INT,
 body TEXT,card INT,UNIQUE(project,origin));
CREATE INDEX IF NOT EXISTS letters_card ON letters(project,card);
CREATE INDEX IF NOT EXISTS letters_date ON letters(project,stamp DESC);
CREATE TABLE IF NOT EXISTS letter_parts(id INTEGER PRIMARY KEY AUTOINCREMENT,
 project TEXT,letter INT,body TEXT,vector BLOB);
CREATE INDEX IF NOT EXISTS mail_link ON letter_parts(project,letter);
CREATE INDEX IF NOT EXISTS pending_letter ON letter_parts(id) WHERE vector IS NULL;
CREATE VIRTUAL TABLE IF NOT EXISTS letter_text USING fts5(body);
CREATE TRIGGER IF NOT EXISTS letter_add AFTER INSERT ON letter_parts BEGIN
 INSERT INTO letter_text(rowid,body) VALUES(new.id,new.body); END;
CREATE TRIGGER IF NOT EXISTS letter_remove AFTER DELETE ON letter_parts BEGIN
 DELETE FROM letter_text WHERE rowid=old.id; END;
CREATE TRIGGER IF NOT EXISTS remove_parts AFTER DELETE ON letters BEGIN
 DELETE FROM letter_parts WHERE project=old.project AND letter=old.id; END;
CREATE TRIGGER IF NOT EXISTS remove_letters AFTER DELETE ON cards WHEN old.kind='inbox' BEGIN
 DELETE FROM letters WHERE project=old.project AND card=old.id; END;
CREATE TABLE IF NOT EXISTS mail_cursors(project TEXT,account TEXT,validity INT,position INT,
 PRIMARY KEY(project,account));
"""
MAX_RAW=8*1024**2
MAX_BODY=262144


def plain(value):
    return "".join(ch for ch in value if ch in "\n\t" or not unicodedata.category(ch).startswith("C")).strip()


def parse(raw):
    if not 0<len(raw)<=MAX_RAW:
        raise ValueError()
    try:
        msg=BytesParser(policy=policy.default).parsebytes(raw)
        part=msg.get_body(preferencelist=("plain","html"))
        if part is None or part.is_attachment():
            raise ValueError()
        text=part.get_content()
        if part.get_content_type()=="text/html":
            html=pe.Plain()
            html.feed(text)
            text="\n".join(html.parts)
        body=plain(text)
        if len(body)>MAX_BODY:
            raise ValueError("Text zu groß")
        title=plain(" ".join(str(msg.get("Subject","")).split()))[:360] or "Ohne Betreff"
        sender=plain(parseaddr(str(msg.get("From","")))[1])[:255]
        try:
            dt=parsedate_to_datetime(str(msg.get("Date","")))
            stamp=int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())
            if not 0<stamp<4102444800:
                stamp=0
        except (ValueError,TypeError,OverflowError,OSError):
            stamp=0
        return dict(title=title,sender=sender,stamp=stamp,body=body)
    except (RecursionError,LookupError,TypeError,AttributeError) as exc:
        raise ValueError("Ungültige Mail") from exc


def origin(m,folder):
    return hashlib.sha256((m["account"]+"\0"+m["imap"]+"\0"+folder).encode()).hexdigest()


def page(m,folder,validity,position,limit):
    if folder not in m.get("folders",["INBOX"]):
        raise ValueError()
    pe.integer(limit,1,25)
    pe.integer(position,0,4294967295)
    pe.integer(validity,0,4294967295)
    with imaplib.IMAP4_SSL(m["imap"],993,ssl_context=ssl.create_default_context(),timeout=12) as client:
        client.login(m["account"],m["password"])
        if client.select('"'+folder+'"',readonly=True)[0]!="OK":
            raise ValueError()
        current=int(client.response("UIDVALIDITY")[1][0])
        end=int(client.response("UIDNEXT")[1][0])-1
        if not current or validity and validity!=current:
            raise ValueError("UIDVALIDITY geändert. Abgleich prüfen und neu beginnen.")
        start=position+1
        items=[]
        skipped=0
        upper=min(end,start+9999)
        if start<=upper:
            status,out=client.uid("search",None,"UID",f"{start}:{upper}")
            if status!="OK":
                raise ValueError()
            uids=sorted(set(int(x) for x in out[0].split()))
            if any(not start<=n<=upper for n in uids):
                raise ValueError()
            size=0
            for uid in uids[:limit]:
                if size>1400000:
                    break
                status,rows=client.uid("fetch",str(uid),f"(UID BODY.PEEK[]<0.{MAX_RAW+1}>)")
                if status!="OK":
                    raise ValueError()
                raw=next((x[1] for x in rows if isinstance(x,tuple)),None)
                if raw is None:
                    raise ValueError()
                try:
                    record=parse(raw)
                    size+=len(record["body"].encode())
                    items.append(dict(uid=uid,letter=record))
                except ValueError:
                    skipped+=1
                position=uid
            if not uids or position==uids[-1]:
                position=upper
        return dict(items=items,position=position,validity=current,done=position>=end,skipped=skipped)


def add(db,p,letter,key=None,card=None):
    if key is None:
        key="local:"+pe.fingerprint(letter)
    if db.execute("SELECT 1 FROM letters WHERE project=? AND origin=?",(p,key)).fetchone():
        return None
    title=pe.clean(letter["title"],360)
    sender=pe.clean(letter["sender"],255,True)
    stamp=pe.integer(letter["stamp"])
    body=pe.clean(letter["body"],MAX_BODY,True,True)
    i=db.execute("INSERT INTO letters(project,origin,title,sender,stamp,body,card) VALUES(?,?,?,?,?,?,?)",
                 (p,key,title,sender,stamp,body,card)).lastrowid
    chunks=[title+" "+sender+"\n"+body[:760]]
    chunks.extend(body[a:a+1000] for a in range(720,len(body),920) if len(body)>760)
    db.executemany("INSERT INTO letter_parts(project,letter,body) VALUES(?,?,?)",
                   [(p,i,s) for s in chunks])
    return i


def from_card(db,p,card,letter=None):
    item=pe.get(db,p,card)
    if item["kind"]!="inbox":
        raise ValueError()
    return add(db,p,letter or dict(title=item["title"],sender=item["contact"],stamp=0,body=item["body"]),
               "card:"+str(card),card)


def get(db,p,i):
    row=db.execute("SELECT id,title,sender,stamp,body,card FROM letters WHERE project=? AND id=?",
                   (p,pe.integer(i,1))).fetchone()
    if not row:
        raise ValueError()
    return dict(row)


def stats(db,p):
    count=db.execute("SELECT count(*) FROM letters WHERE project=?",(p,)).fetchone()[0]
    parts,done=db.execute("SELECT count(*),count(vector) FROM letter_parts WHERE project=?",(p,)).fetchone()
    return dict(count=count,parts=parts,embedded=done)


async def embed_batch(db):
    rows=db.execute("""SELECT id,body FROM letter_parts WHERE vector IS NULL AND mail_allowed(project)
                        ORDER BY id LIMIT 8""").fetchall()
    if not rows:
        return
    blob=await knowledge.embed([r[1] for r in rows],"passage")
    vectors=memory.decode_vectors(blob,len(rows))
    with db:
        db.executemany("UPDATE letter_parts SET vector=? WHERE id=? AND mail_allowed(project)",
                       [(v.tobytes(),row[0]) for v,row in zip(vectors,rows)])


def find(db,p,term,vector=None,count=15):
    term=pe.clean(term,320,True)
    scores={}
    def remember(i,letter,value):
        if value>scores.get(letter,(-1,None))[0]:
            scores[letter]=(value,i)
    words=re.findall(r"\w+",term.casefold())[:16]
    if words:
        match=" OR ".join('"'+w+'"' for w in words)
        for pos,(i,letter) in enumerate(db.execute("""SELECT t.id,t.letter FROM letter_text
                 JOIN letter_parts t ON t.id=letter_text.rowid WHERE t.project=? AND letter_text MATCH ?
                 ORDER BY bm25(letter_text),t.id DESC LIMIT 150""",(p,match))):
            remember(i,letter,1/(1+pos*.05))
    if vector is not None:
        v=memory.decode_vectors(vector,1)[0]
        cur=db.execute("SELECT id,letter,vector FROM letter_parts WHERE project=? AND vector IS NOT NULL",(p,))
        while rows:=cur.fetchmany(512):
            matrix=np.frombuffer(b"".join(row[2] for row in rows),dtype="<f4").reshape(len(rows),memory.DIM)
            sim=np.einsum("ij,j->i",matrix,v)
            for k in np.flatnonzero(sim>=.79):
                i,letter=rows[k][0],rows[k][1]
                remember(i,letter,(float(sim[k])-.75)*5)
    if not term:
        for i,letter in db.execute("""SELECT min(t.id),l.id FROM letters l JOIN letter_parts t ON t.letter=l.id
              WHERE l.project=? GROUP BY l.id ORDER BY l.stamp DESC,l.id DESC LIMIT ?""",(p,count)):
            remember(i,letter,1)
    out=[]
    for letter,(_,i) in sorted(scores.items(),key=lambda x:-x[1][0])[:count]:
        row=db.execute("""SELECT l.id,l.sender,l.stamp,l.title,substr(t.body,1,700) AS excerpt,l.card
                  FROM letters l JOIN letter_parts t ON t.letter=l.id WHERE l.project=? AND l.id=? AND t.id=?""",
                  (p,letter,i)).fetchone()
        if row:
            out.append(dict(row))
    return out


async def search(desk,p,term,count=15,*,check):
    term=pe.clean(term,320,True)
    vector=None
    if term and not shelf.SENSITIVE.search(term) and hasattr(desk.front.mind,"vector"):
        vector=await desk.front.mind.vector(term)
    check()
    return dict(hits=find(desk.db,p,term,vector,count),semantic=vector is not None)
