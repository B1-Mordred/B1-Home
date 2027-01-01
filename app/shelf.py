"""Local evidence with per-project FTS, vectors and a source-backed relationship graph."""
import asyncio
import re
import secrets
import aiohttp
import numpy as np
from . import knowledge, memory, skills
from .workspace import check, digest
from .protected_text import DOCUMENT_SECRET as SENSITIVE

SCHEMA="""
CREATE TABLE IF NOT EXISTS shelves(project TEXT PRIMARY KEY,epoch TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS docs(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,name TEXT NOT NULL,stamp TEXT,
 hash TEXT,state TEXT, UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS parts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,doc INTEGER REFERENCES docs(id) ON DELETE CASCADE,
 location TEXT,body TEXT,vector BLOB);
CREATE INDEX IF NOT EXISTS parts_doc ON parts(doc);
CREATE INDEX IF NOT EXISTS parts_pending ON parts(id) WHERE vector IS NULL;
CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(body,tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS add_passage AFTER INSERT ON parts BEGIN
 INSERT INTO passages(rowid,body) VALUES(new.id,new.body); END;
CREATE TRIGGER IF NOT EXISTS remove_passage AFTER DELETE ON parts BEGIN
 DELETE FROM passages WHERE rowid=old.id; END;
CREATE TABLE IF NOT EXISTS edges(part INTEGER REFERENCES parts(id) ON DELETE CASCADE,
 subject TEXT, relation TEXT, object TEXT);
CREATE INDEX IF NOT EXISTS edges_part ON edges(part);
CREATE INDEX IF NOT EXISTS edges_from ON edges(subject);
CREATE INDEX IF NOT EXISTS edges_to ON edges(object);
"""
TRIPLE=re.compile(r"(?im)(?:^|[.!?]\s+)(?:Projekt\s+)?([\wÄÖÜäöüß+/-][\w .+/-]{0,55}?)\s+"
                  r"(verwendet|nutzt|ist teil von|gehört zu|benötigt|enthält|ist|hat|läuft auf|verantwortet|"
                  r"depends on|uses|requires|contains|->)\s+([^.;!?\n]{1,75})(?=[.;!?\n]|$)")


async def application(op,raw,term=""):
    async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path="/studio/app.sock"),
           trust_env=False,timeout=aiohttp.ClientTimeout(total=78 if op=="flow" else 48)) as client:
        async with client.post("http://local/"+op,params={"term":term},data=raw,allow_redirects=False) as res:
            if res.status!=200:
                raise ValueError("Datei oder Aktion nicht unterstützt")
            return await res.json()


def chunks(parts,omitted=None):
    """Keep provenance even when grouping small paragraphs or source code lines."""
    text=first=last=""
    for where,body in parts:
        if not isinstance(where,str) or not isinstance(body,str):
            raise ValueError()
        where=where[:96]
        if SENSITIVE.search(body):
            if omitted is not None:
                omitted.add(True)
            continue
        if text and (len(text)+len(body)>850 or not where.startswith(("Zeile ","Absatz "))):
            yield first+(" – "+last if last!=first else ""),text
            text=""
        if not text:
            first=where
        last=where
        if len(body)>900:
            for i in range(0,len(body),820):
                yield where,body[i:i+900]
        else:
            text=(text+"\n"+body).strip()
    if text:
        yield first+(" – "+last if last!=first else ""),text


class Shelf:
    def __init__(self,db,files):
        self.db=db
        self.files=files
        self.db.executescript(SCHEMA)

    def epoch(self,p):
        row=self.db.execute("SELECT epoch FROM shelves WHERE project=?",(p,)).fetchone()
        return row[0] if row else None

    def enable(self,p):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO shelves VALUES(?,?)",(p,secrets.token_hex(16)))

    def drop(self,p):
        self.db.execute("DELETE FROM shelves WHERE project=?",(p,))
        self.db.execute("DELETE FROM docs WHERE project=?",(p,))

    def remove_note(self,ident):
        with self.db:
            self.db.execute("DELETE FROM docs WHERE name=?",("Notiz/"+ident,))

    def notes(self,p,ident,body):
        self.add(p,"Notiz/"+ident,"note",digest(body.encode()),[("Notiz",body)])

    def add(self,p,name,stamp,sha,parts):
        omitted=set()
        rows=list(chunks(parts,omitted))
        if len(rows)>1200:
            raise ValueError()
        with self.db:
            self.db.execute("DELETE FROM docs WHERE project=? AND name=?",(p,name))
            doc=self.db.execute("INSERT INTO docs(project,name,stamp,hash,state) VALUES(?,?,?,?,?)",
               (p,name,stamp,sha,"Gefiltert" if omitted else "bereit" if rows else "Kein lesbarer Text")).lastrowid
            for where,body in rows:
                n=self.db.execute("INSERT INTO parts(doc,location,body) VALUES(?,?,?)",
                                  (doc,where,body)).lastrowid
                self.db.executemany("INSERT INTO edges VALUES(?,?,?,?)",
                      [(n,s.strip(),r.casefold(),o.strip()) for s,r,o in TRIPLE.findall(body)][:16])

    def note_label(self,p,ident):
        # Only use passages already shared with this project, never the private notes table.
        row=self.db.execute("""SELECT
          (SELECT body FROM parts WHERE doc=d.id ORDER BY id LIMIT 1),
          (SELECT body FROM parts WHERE doc=d.id ORDER BY id DESC LIMIT 1)
          FROM docs d WHERE d.project=? AND d.id=? AND d.stamp='note'""",(p,ident)).fetchone()
        if not row:
            raise ValueError()
        first,last=(" ".join((s or "").split()) for s in row)
        title=first if first==last and len(first)<=100 else first[:58]+" … "+last[-36:]
        return f"Notiz #{ident} · "+(title or "Kein freigegebener Text")

    def summary(self,p):
        rows=self.db.execute("""SELECT d.id,d.name,d.state,d.stamp='note' AS note,count(t.id) chunks,
          count(t.vector) AS "indexed" FROM docs d LEFT JOIN parts t ON t.doc=d.id
          WHERE d.project=? GROUP BY d.id ORDER BY d.name LIMIT 500""",(p,))
        result=[]
        for row in rows:
            doc=dict(row)
            if doc.pop("note"):
                doc["label"]=self.note_label(p,doc["id"])
            result.append(doc)
        return result

    async def scan(self,p,limit=20,*,operator=None):
        def allowed():
            if operator is not None:
                # The operator only authorizes this pass. Background and vector
                # indexing continue to use the persistent SQL policy.
                return operator()
            return bool(self.db.execute("SELECT can_index(?)",(p,)).fetchone()[0])
        epoch=self.epoch(p)
        if not epoch or not allowed():
            return []
        from .workspace import ARTIFACTS
        inventory={k:v for k,v in (await asyncio.to_thread(self.files.files,p)).items() if check(k) not in ARTIFACTS
                   and not re.fullmatch(r"Ergebnisse/(?:Tagesplan-\d{4}-\d{2}-\d{2}\.txt|Projekt-\d+-[a-f0-9]{16}(?:-\d{1,2})?\.(?:txt|xlsx|docx|pdf|json|md))",k)}

        if not allowed() or epoch!=self.epoch(p):
            return []
        known={r[0]:r[1] for r in self.db.execute(
               "SELECT name,stamp FROM docs WHERE project=? AND stamp<>'note'",(p,))}
        if len(inventory)>500:
            raise ValueError("Höchstens 500 Dateien pro Projekt")
        changes=[n for n in known if known[n]!=inventory.get(n)]
        with self.db:
            self.db.executemany("DELETE FROM docs WHERE project=? AND name=?",[(p,n) for n in changes])
        todo=[n for n in inventory if known.get(n)!=inventory[n]]
        for name in todo[:limit]:
            if not allowed() or epoch!=self.epoch(p):
                break
            sha=""
            try:
                raw=await asyncio.to_thread(self.files.read,p,name)
                if not allowed() or epoch!=self.epoch(p):
                    break
                sha=digest(raw)
                ext=check(name)[1:]
                op=ext if ext in ("docx","xlsx","pdf","html","htm") else "text"
                parsed=await application(op,raw)
                if not allowed() or self.epoch(p)!=epoch:
                    break
                self.add(p,name,inventory[name],sha,parsed["parts"])
            except (OSError,ValueError,TypeError,KeyError,aiohttp.ClientError,TimeoutError):
                if allowed() and self.epoch(p)==epoch:
                    with self.db:
                        self.db.execute("""INSERT OR IGNORE INTO docs(project,name,stamp,hash,state)
                             VALUES(?,?,?,?,?)""",(p,name,inventory[name],sha,"Fehler beim Einlesen"))
            if name not in changes:
                changes.append(name)
        return changes

    async def embed_batch(self):
        rows=self.db.execute("SELECT t.id,t.body FROM parts t JOIN docs d ON d.id=t.doc WHERE t.vector IS NULL AND can_index(d.project) ORDER BY t.id LIMIT 8").fetchall()
        if rows:
            blob=await knowledge.embed([r[1] for r in rows],"passage")
            vs=memory.decode_vectors(blob,len(rows))
            with self.db:
                self.db.executemany("UPDATE parts SET vector=? WHERE id=? AND doc IN (SELECT id FROM docs WHERE can_index(project))",
                                    [(v.tobytes(),row[0]) for v,row in zip(vs,rows)])

    def graph(self,p,term=""):
        rows=self.db.execute("""SELECT e.subject,e.relation,e.object,d.name,t.location,t.id
          FROM edges e JOIN parts t ON t.id=e.part JOIN docs d ON d.id=t.doc
          WHERE d.project=? ORDER BY t.id DESC LIMIT 5000""",(p,)).fetchall()
        out=[]
        if not term:
            return [dict(r) for r in rows[:80]]
        keys={s for s in skills.tokens(term) if len(s)>2}
        for depth in (1,2):
            neighbors=set()
            for row in rows:
                tokens=set(skills.tokens(row[0]+" "+row[2]))
                if tokens & keys and dict(row) not in out:
                    out.append(dict(row))
                    neighbors|=tokens
                    if len(out)==40:
                        return out
            keys=neighbors
        return out

    def relevant(self,p,term):
        # Automatic look-up requires clear lexical evidence; explicit /wissen also uses vectors.
        words={w for w in skills.tokens(term) if len(w)>=4}
        if not words:
            return False
        return any(words.intersection(skills.tokens(row["body"])) for row in self.find(p,term,None,3))

    def find(self,p,term,vector=None,count=5):
        words=skills.tokens(term)[:20] or re.findall(r"\w+",term.casefold())[:8]
        score={}
        if words:
            match=" OR ".join('"'+w+'"' for w in words)
            rows=self.db.execute("""SELECT t.id FROM passages JOIN parts t ON passages.rowid=t.id
                JOIN docs d ON d.id=t.doc WHERE d.project=? AND passages MATCH ?
                ORDER BY bm25(passages),t.id LIMIT 100""",(p,match))
            score={r[0]:1/(1+i/10) for i,r in enumerate(rows)}
        if vector is not None:
            v=memory.decode_vectors(vector,1)[0]
            cursor=self.db.execute("""SELECT t.id,t.vector FROM parts t JOIN docs d ON t.doc=d.id
                        WHERE d.project=? AND t.vector IS NOT NULL""",(p,))
            while rows:=cursor.fetchmany(512):
                m=np.frombuffer(b"".join(row[1] for row in rows),dtype="<f4").reshape(len(rows),memory.DIM)
                sim=np.einsum("ij,j->i",m,v)
                for i in np.flatnonzero(sim>=.79):
                    k=rows[i][0]
                    score[k]=score.get(k,0)+5*(float(sim[i])-.75)
        for i,r in enumerate(self.graph(p,term)):
            score[r["id"]]=score.get(r["id"],0)+.38/(1+i)
        out=[]
        for i in sorted(score,key=score.get,reverse=True)[:count]:
            row=self.db.execute("""SELECT t.id,t.body,d.name,t.location,d.hash FROM parts t
                  JOIN docs d ON t.doc=d.id WHERE t.id=? AND d.project=?""",(i,p)).fetchone()
            if row:
                out.append(dict(row))
        return out
