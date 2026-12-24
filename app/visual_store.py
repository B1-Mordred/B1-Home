"""Project-only SQLCipher gallery. Persist only masked JPEGs after a separate approval."""
import base64
import json
import re
import time
import numpy as np
from . import knowledge, memory, personal as pe

SCHEMA="""
CREATE TABLE IF NOT EXISTS frames(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,
 created INT NOT NULL,expires INT NOT NULL,title TEXT,category TEXT,image BLOB,signature BLOB,
 ocr TEXT,caption TEXT,vector BLOB);
CREATE INDEX IF NOT EXISTS project_frames ON frames(project,expires);
CREATE VIRTUAL TABLE IF NOT EXISTS frame_text USING fts5(title,ocr,caption);
CREATE TRIGGER IF NOT EXISTS frame_index AFTER INSERT ON frames BEGIN
 INSERT INTO frame_text(rowid,title,ocr,caption) VALUES(new.id,new.title,new.ocr,new.caption); END;
CREATE TRIGGER IF NOT EXISTS frame_remove AFTER DELETE ON frames BEGIN
 DELETE FROM frame_text WHERE rowid=old.id; END;
CREATE TABLE IF NOT EXISTS visual_reviews(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,
 category TEXT,variant INT,rating INT,stamp INT);
CREATE INDEX IF NOT EXISTS visual_profiles ON visual_reviews(project,category,id);
"""
TABLES=("frames","visual_reviews")
STRATEGIES=(
    ("Übersicht","Gib eine kurze strukturierte Einordnung, wichtige Details und offene Fragen an."),
    ("Detailprüfung","Prüfe systematisch von links oben nach rechts unten. Gib Position, Wert und Lesesicherheit jeweils getrennt an."),
    ("Gegenprüfung","Erstelle eine kompakte Tabelle mit sichtbarem Befund, möglicher Alternative und Prüfschritt. Kontrolliere Zahlen einzeln."))


def profile(db,p,category):
    # A bad review explores the least tested strategy. Positive evidence favours its reuse.
    votes=db.execute("""SELECT id,variant,rating FROM visual_reviews WHERE project=? AND category=?
                        ORDER BY id DESC LIMIT 60""",(p,category)).fetchall()
    counts=[[0,0] for _ in STRATEGIES]
    for _,v,r in votes:
        counts[v][0]+=int(r==1)
        counts[v][1]+=1
    choices=range(len(STRATEGIES))
    if votes and votes[0][2]<0:
        choices=[v for v in choices if v!=votes[0][1]]
    best=max(choices,key=lambda v:((counts[v][0]+1)/(2+counts[v][1]),-counts[v][1],-v))
    return dict(variant=best,label=STRATEGIES[best][0],version=votes[0][0] if votes else 0,
                evidence=counts)


def rate(db,p,category,variant,rating):
    db.execute("INSERT INTO visual_reviews(project,category,variant,rating,stamp) VALUES(?,?,?,?,?)",
               (p,category,variant,rating,int(time.time())))
    db.execute("""DELETE FROM visual_reviews WHERE project=? AND category=? AND id NOT IN
        (SELECT id FROM visual_reviews WHERE project=? AND category=? ORDER BY id DESC LIMIT 120)""",
               (p,category,p,category))
    return profile(db,p,category)


def save(db,p,f,title,days):
    now=int(time.time())
    jpg=base64.b64decode(f["image"],validate=True)
    total,size=db.execute("SELECT COUNT(*),coalesce(sum(length(image)),0) FROM frames WHERE project=?",(p,)).fetchone()
    if total>=2000 or size+len(jpg)>512*1024**2:
        raise ValueError("Bildspeicher voll")
    return db.execute("""INSERT INTO frames(project,created,expires,title,category,image,signature,ocr,caption)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
              (p,now,now+pe.integer(days,1,365)*86400,title,f["category"],jpg,
               base64.b64decode(f["signature"]),f["ocr"],f["caption"])).lastrowid


def detail(db,p,i):
    row=db.execute("""SELECT id,created,expires,title,category,image,ocr,caption,signature FROM frames
                      WHERE project=? AND id=? AND expires>?""",(p,pe.integer(i,1),int(time.time()))).fetchone()
    if not row:
        raise ValueError()
    return dict(dict(row),image=base64.b64encode(row["image"]).decode(),
                signature=base64.b64encode(row["signature"]).decode())


def expire(db):
    with db:
        db.execute("DELETE FROM frames WHERE expires<=?",(int(time.time()),))


async def embed_batch(db):
    rows=db.execute("""SELECT id,title,ocr,caption FROM frames WHERE vector IS NULL AND expires>?
                       AND vision_allowed(project) ORDER BY id LIMIT 6""",(int(time.time()),)).fetchall()
    if rows:
        vectors=memory.decode_vectors(await knowledge.embed(
                [r[1]+"\n"+r[3][:750]+"\n"+r[2][:360] for r in rows],"passage"),len(rows))
        with db:
            db.executemany("UPDATE frames SET vector=? WHERE id=? AND vision_allowed(project)",
                           [(v.tobytes(),row[0]) for v,row in zip(vectors,rows)])


def similarity(a,b):
    if len(a)!=768 or len(b)!=768:
        raise ValueError()
    diff=np.frombuffer(a,dtype=np.uint8).astype(float)-np.frombuffer(b,dtype=np.uint8)
    return 1-float(np.abs(diff).mean())/255


async def find(d,p,term,signature=None):
    db=d.db
    vector=None
    if term and hasattr(d.front.mind,"vector"):
        vector=await d.front.mind.vector(term)
    if vector:
        vector=memory.decode_vectors(vector,1)[0]
    now=int(time.time())
    scores={}
    def mark(i,score,method):
        if i not in scores or score>scores[i][0]:
            scores[i]=(score,method)
    words=re.findall(r"\w+",term)[:16]
    if words and not signature:
        match=" OR ".join('"'+w+'"' for w in words)
        for pos,(i,) in enumerate(db.execute("""SELECT f.id FROM frames f JOIN frame_text
                ON f.id=frame_text.rowid WHERE f.project=? AND f.expires>? AND frame_text MATCH ?
                ORDER BY bm25(frame_text,2,1,2) LIMIT 100""",(p,now,match))):
            mark(i,1/(1+pos*.05),"Volltext")
    if vector is not None or signature:
        for i,v,s in db.execute("SELECT id,vector,signature FROM frames WHERE project=? AND expires>?",(p,now)):
            if vector is not None and v:
                score=float(np.dot(vector,memory.decode_vectors(v,1)[0]))
                if score>=.79:
                    mark(i,(score-.75)*5 if not signature else min(.99,score),"Bedeutung")
            if signature:
                mark(i,similarity(s,signature),"Farbe und Anordnung")
    if not term and not signature:
        for i, in db.execute("SELECT id FROM frames WHERE project=? AND expires>? ORDER BY id DESC LIMIT 20",(p,now)):
            mark(i,i,"Zuletzt gespeichert")
    out=[]
    for i,(_,label) in sorted(scores.items(),key=lambda x:-x[1][0])[:20]:
        row=db.execute("SELECT id,title,category,expires,created FROM frames WHERE project=? AND id=?",(p,i)).fetchone()
        if row:
            out.append(dict(dict(row),method=label))
    return dict(hits=out,semantic=vector is not None,text=f"{len(out)} lokale Bildtreffer")
