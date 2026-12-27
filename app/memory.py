"""Project-scoped SQLite/FTS5 + normalized CPU vector store for one local owner."""
import json
import os
import re
from . import storage, authority
import time
import unicodedata
from pathlib import Path

import numpy as np
from . import skills
from .dialogue import BLOCK

DIM = 384
DAY = 86400
PROJECT = re.compile(r"[A-Za-z0-9ÄÖÜäöüß][\w .+-]{0,47}")
DANGER = re.compile(
    r"(?i)(?:[\x00-\x08\x0b-\x1f\x7f<>\\{}@]|\x60{3}|://|www\.|[\w.-]+\.(?:local|lan|internal)\b|"
    r"\b(?:ignore|ignoriere\w*|missachte\w*|vergiss|disregard|override|jailbreak|"
    r"system[\s-]*prompt|instructions?|anweisungen|developer message|role\s*:|prompt injection|"
    r"systemnachricht|tool_call|mcp__\w*|berechtigungen|freigaben|"
    r"execute|sudo|powershell|wget|curl|bypass|führe aus|send to|exfiltrate|"
    r"passwor\w*|password\w*|kennwort\w*|zugangsdaten|private key|api[ _-]?key|"
    r"schlüssel|bearer|auth(?:orization)?|secret|passphrase|passcode|"
    r"(?:zugangs|anmelde|einmal|login|bestätigungs|sicherheits)[ _-]?codes?|"
    r"(?:api|access|refresh|login|session|auth|id|private)[ _-]?token|client[ _-]?secret|"
    r"cookie|pin|otp|ssh-rsa)\b|\btoken\b\s*(?:[:=]|(?:ist|is|lautet)\b)|"
    r"(?<!\w)(?:sk-|gh[pousr]_|github_pat_|AKIA)[a-z0-9_+-]{5,}|"
    r"(?:\d{1,3}\.){3}\d{1,3}|(?:[0-9a-f]{0,4}:){2,}|[a-z0-9_+=-]{32,}|\d{9,}|"
    r"/(?:home|etc|root|tmp|run|var|mnt)/|\.env\b|BEGIN [A-Z ]*KEY|"
    r"\b(?:sende|übertrage|poste|öffne|starte|lade|speichere)\b.{0,50}(?:datei|netz|server|web|schlüssel|inhalt))")


def safe(value, limit=4000):
    if not isinstance(value,str) or not 1<=len(value)<=limit:
        return ""
    text=unicodedata.normalize("NFKC",value)
    if any(unicodedata.category(c).startswith("C") and c not in "\n\t\r" for c in text):
        return ""
    text=" ".join(text.split())
    if not text or len(text)>limit or BLOCK.search(text) or DANGER.search(text):
        return ""
    return text


def project(value):
    if not isinstance(value,str) or not PROJECT.fullmatch(value.strip()) or not safe(value,48):
        raise ValueError()
    return value.strip()


def facts(text):
    """Only direct owner assertions, never model output. Stable slots supersede old claims."""
    for phrase in re.split(r"(?<=[.!?])\s+|\s*;\s*",text)[:8]:
        t = phrase.strip(" .!")
        if not 4<=len(t)<=360 or "?" in t:
            continue
        t = re.sub(r"^(?:(?:bitte )?merke dir|korrektur|fakt|erinnere dich an)\s*[:,]?\s*","",t,flags=re.I)
        lower=t.casefold()
        slot = ""
        if re.match(r"^(?:ich heiße|mein name ist|nenne mich)",t,re.I):
            kind,slot="person","person:name"
        elif re.match(r"^(?:ich (?:bevorzuge|mag|möchte (?:künftig|immer)|hätte gerne)|"
                      r"meine präferenz|antworte (?:mir )?(?:bitte )?(?:immer|künftig|auf)|"
                      r"bitte (?:immer|künftig)|i prefer|immer )",lower):
            kind="preference"
            if re.search(r"\b(deutsch|englisch|französisch|german|english)\b",lower):
                slot="pref:language"
            elif re.search(r"(kurz|knapp|kompakt|ausführlich|detail|länger|kürzer)",lower):
                slot="pref:length"
            elif re.search(r"(tabelle|liste|stichpunkt|nummeriert)",lower):
                slot="pref:format"
        elif re.match(r"^(?:wir (?:haben .*entschieden|entscheiden|verwenden|nutzen)|entscheidung|beschluss|wir setzen)",lower):
            kind="decision"
        elif re.match(r"^(?:ich (?:nutze|verwende|arbeite|wohne|habe)|mein\w* |unsere?\w* |projekt |auf \S+ (?:läuft|ist)|"
                      r"[\w.+ -]{1,60} (?:ist|hat|verwendet|nutzt|läuft|beträgt) )",lower):
            kind="fact"
        elif phrase != t and re.match(r"^(?:merke dir|bitte merke dir|fakt|korrektur)\b",phrase,re.I):
            kind="fact"
        else:
            continue
        m=re.match(r"^([\w.+ -]{2,45}?) (ist|beträgt|verwendet|nutzt) ",lower)
        if not slot and m and m[1] not in ("ich","wir"):
            slot="attribute:"+m[1]+":"+m[2]
        if len(t)>=4 and safe(t):
            yield kind,t,slot


def compact(session, pair):
    """Extract salient sentences as older turns leave a bounded active window."""
    history=session["history"]
    history.append(pair)
    size=lambda turn: sum(len(m["content"].encode())+64 for m in turn)
    budget=min(28000,max(4500,4*size(pair)))
    while len(history)>1 and (len(history)>16 or sum(map(size,history))>budget):
        user,assistant=history.pop(0)
        q,a=safe(user["content"]),safe(assistant["content"],8000)
        if not q:
            continue
        keys=set(skills.tokens(q))
        sentences=[s for s in re.split(r"(?<=[.!?])\s+",a) if len(s)>12]
        answer=max(sentences,key=lambda s:len(keys.intersection(skills.tokens(s))),default="")
        label=q[:160]+(" → "+answer[:160] if answer else "")
        session["summary"]=list(dict.fromkeys([label,*session.get("summary",[])]))[:10]


def summary(session, question, fast):
    rows=session.get("summary",[])
    keys=set(skills.tokens(question))
    rows=sorted(rows,key=lambda s:len(keys.intersection(skills.tokens(s))),reverse=True)
    return rows[:2 if fast else 5]


def decode_vectors(data,count):
    if len(data)!=count*DIM*4:
        raise ValueError()
    vectors=np.frombuffer(data,dtype="<f4").reshape(count,DIM)
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors,axis=1),1,atol=.002):
        raise ValueError()
    return vectors


SCHEMA="""
PRAGMA foreign_keys=ON;
PRAGMA secure_delete=ON;
PRAGMA temp_store=MEMORY;
PRAGMA busy_timeout=2000;
CREATE TABLE IF NOT EXISTS items(
 id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, kind TEXT NOT NULL,
 body TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', slot TEXT NOT NULL DEFAULT '',
 source TEXT NOT NULL, created INTEGER NOT NULL, expires INTEGER NOT NULL DEFAULT 0,
 recalled INTEGER NOT NULL DEFAULT 0, searchable INTEGER NOT NULL DEFAULT 1,
 vector BLOB, UNIQUE(project,kind,body));
CREATE INDEX IF NOT EXISTS scope ON items(project,kind,created);
CREATE INDEX IF NOT EXISTS missing ON items(id) WHERE vector IS NULL;
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(body,answer,tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS ins AFTER INSERT ON items BEGIN
 INSERT INTO words(rowid,body,answer) VALUES(new.id,new.body,new.answer);
END;
CREATE TRIGGER IF NOT EXISTS del AFTER DELETE ON items BEGIN
 DELETE FROM words WHERE rowid=old.id;
END;
CREATE TRIGGER IF NOT EXISTS upd AFTER UPDATE OF body,answer ON items BEGIN
 UPDATE words SET body=new.body,answer=new.answer WHERE rowid=old.id;
END;
CREATE TABLE IF NOT EXISTS past(
 project TEXT,slot TEXT,body TEXT,source TEXT,created INTEGER,ended INTEGER);
CREATE INDEX IF NOT EXISTS history ON past(project,slot,ended);
CREATE TABLE IF NOT EXISTS shared(
 item INTEGER REFERENCES items(id) ON DELETE CASCADE, target TEXT, PRIMARY KEY(item,target));
CREATE INDEX IF NOT EXISTS shares ON shared(target);
CREATE TABLE IF NOT EXISTS summaries(project TEXT PRIMARY KEY,body TEXT,updated INTEGER);
CREATE TRIGGER IF NOT EXISTS invalidate_summary AFTER DELETE ON items BEGIN
 DELETE FROM summaries WHERE project=old.project;
END;
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, item INTEGER REFERENCES items(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, anchors TEXT NOT NULL, requested TEXT NOT NULL, observed TEXT NOT NULL,
 rating INTEGER DEFAULT 0, correction TEXT DEFAULT '[]', quality INTEGER NOT NULL, ms INTEGER NOT NULL,
 skill INTEGER, revision INTEGER, pending INTEGER NOT NULL, created INTEGER NOT NULL, outcome TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS pending ON jobs(pending,id);
CREATE INDEX IF NOT EXISTS usage ON jobs(skill,revision);
CREATE TABLE IF NOT EXISTS skills(
 id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, kind TEXT NOT NULL, anchors TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 0, paused INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
 UNIQUE(project,kind,anchors));
CREATE TABLE IF NOT EXISTS versions(
 skill INTEGER REFERENCES skills(id) ON DELETE CASCADE, rev INTEGER NOT NULL, parent INTEGER NOT NULL,
 plan TEXT NOT NULL, score INT NOT NULL, baseline INT NOT NULL, tests INT NOT NULL, created INT NOT NULL,
 rejected INT NOT NULL DEFAULT 0, PRIMARY KEY(skill,rev));
"""


class Store:
    def __init__(self, base):
        self.path=Path(base)/"memory.sqlite"
        self.db=storage.connect(self.path,rows=True)
        self.db.executescript(SCHEMA)
        self.policy=authority.Policy(self.db)
        self.path.chmod(0o600)
        self.days=max(1,min(3650,int(os.getenv("B1_EPISODE_DAYS","90"))))
        self.maintenance()

    def close(self):
        self.db.close()

    def put(self,scope,kind,body,answer="",slot="",source="owner",recall=True):
        now=int(time.time())
        expiry=now+self.days*DAY if kind=="episode" else 0
        if slot:
            self.db.execute("""INSERT INTO past SELECT project,slot,body,source,created,? FROM items
                WHERE project=? AND slot=? AND body<>?""",(now,scope,slot,body))
            self.db.execute("DELETE FROM items WHERE project=? AND slot=? AND body<>?",(scope,slot,body))
        row=self.db.execute("""INSERT INTO items(project,kind,body,answer,slot,source,created,expires,searchable)
          VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(project,kind,body) DO UPDATE SET
          answer=excluded.answer, created=excluded.created, expires=excluded.expires,
          searchable=excluded.searchable, vector=NULL RETURNING id""",
          (scope,kind,body,answer,slot,source,now,expiry,int(recall))).fetchone()
        return row[0]

    def entry(self,scope,kind,body):
        if kind not in ("fact","person","decision","preference") or not (body:=safe(body,360)):
            raise ValueError()
        slot=next((slot for k,_,slot in facts(body) if kind==k),"")
        with self.db:
            return self.put(scope,kind,body,slot=slot,source="manual")

    def record(self,scope,text,answer,source):
        prompt=safe(text)
        if not prompt:
            return None
        # The answer is a search-only archive, never a new assertion or instruction.
        clean=safe(answer,12000)
        extracted=list(facts(prompt))
        with self.db:
            for kind,body,slot in extracted:
                self.put(scope,kind,body,slot=slot,source=source)
            return self.put(scope,"episode",prompt,clean[:3500],source=source,recall=not extracted)

    def needs_index(self):
        return self.db.execute("""SELECT id,body,answer FROM items WHERE vector IS NULL AND can_learn(project)
                                  ORDER BY id LIMIT 8""").fetchall()

    def index(self,rows,blob):
        vectors=decode_vectors(blob,len(rows))
        with self.db:
            for row,vec in zip(rows,vectors):
                self.db.execute("UPDATE items SET vector=? WHERE id=? AND body=? AND answer=? AND vector IS NULL AND can_learn(project)",
                                (vec.tobytes(),row["id"],row["body"],row["answer"]))

    def search(self,scope,text="",query_vector=None,limit=20,offset=0,recall=False):
        now=int(time.time())
        where="i.project=? AND (i.expires=0 OR i.expires>?)"
        if recall:
            where+=" AND i.searchable=1"
        cols="i.id,i.kind,i.body,i.answer,i.source,i.created,i.expires,i.recalled"
        def pack(row,score=0):
            return {**dict(row),"score":round(float(score),3)}
        if not text.strip():
            return [pack(r) for r in self.db.execute(
                f"SELECT {cols} FROM items i WHERE {where} ORDER BY created DESC,id DESC LIMIT ? OFFSET ?",
                (scope,now,limit,offset))]
        words=skills.tokens(text)[:20] or re.findall(r"\w+",text.casefold())[:8]
        score={}
        if words:
            match=" OR ".join('"'+w+'"' for w in words)
            if recall:
                match="body : ("+match+")"
            rows=self.db.execute(f"""SELECT i.id FROM words JOIN items i ON words.rowid=i.id
               WHERE {where} AND words MATCH ? ORDER BY bm25(words,3,1), i.created DESC LIMIT 200""",
               (scope,now,match))
            for rank,row in enumerate(rows):
                score[row[0]]=1/(1+rank*.08)
        if query_vector is not None:
            v=decode_vectors(query_vector,1)[0]
            rows=self.db.execute(f"SELECT i.id,i.vector FROM items i WHERE {where} AND i.vector IS NOT NULL",
                                 (scope,now))
            while chunk:=rows.fetchmany(512):
                matrix=np.frombuffer(b"".join(row[1] for row in chunk),dtype="<f4").reshape(len(chunk),DIM)
                sim=np.einsum("ij,j->i",matrix,v)
                for idx in np.flatnonzero(sim>=(.84 if recall else .77)):
                    k=chunk[idx][0]
                    score[k]=score.get(k,0)+max(0.,(float(sim[idx])-.72)*5)
        if recall:
            for row in self.db.execute("""SELECT id FROM items WHERE project=? AND kind IN ('preference','person')
                                     ORDER BY created DESC,id DESC LIMIT 3""",(scope,)):
                score[row[0]]=score.get(row[0],0)+1.2
        if score:
            candidates=list(score)
            for start in range(0,len(candidates),400):
                batch=candidates[start:start+400]
                for i,created,source,kind in self.db.execute(
                    "SELECT id,created,source,kind FROM items WHERE project=? AND id IN ("+
                    ",".join("?"*len(batch))+")",(scope,*batch)):
                    age=max(0,now-created)/DAY
                    trust=1.3 if source=="manual" else .85 if source=="voice" else 1
                    score[i]*=trust*(.70+.30/(1+age/(14 if kind=="episode" else 180)))
        keys=sorted(score,key=lambda i:(-score[i],-i))[offset:offset+limit]
        if not keys:
            return []
        rows=self.db.execute(f"SELECT {cols} FROM items i WHERE {where} AND i.id IN ("+
                             ",".join("?"*len(keys))+")",(scope,now,*keys))
        byid={r["id"]:r for r in rows}
        if recall and self.policy.limit(scope,"memory")>=2:
            with self.db:
                self.db.executemany("UPDATE items SET recalled=recalled+1 WHERE id=?",[(k,) for k in keys])
        return [pack(byid[k],score[k]) for k in keys if k in byid]

    def recall(self,scope,text,vector):
        rows=self.search(scope,text,vector,limit=7,recall=True)
        local=[{"typ":r["kind"],"aussage":r["body"][:260]} for r in rows
                if safe(r["body"]) and r["body"]!=text][:5]
        words=set(skills.tokens(text))
        others=self.db.execute("""SELECT i.project,i.kind,i.body FROM shared s JOIN items i ON i.id=s.item
            WHERE s.target=? AND i.kind<>'episode' ORDER BY i.created DESC LIMIT 100""",(scope,))
        linked=[{"typ":k,"aussage":b[:260],"aus":p} for p,k,b in others
                if safe(b) and self.policy.limit(p,"memory")>=2 and words.intersection(skills.tokens(b))]
        if re.search(r"(?i)\b(früher|vormals|vorher|damals|verlauf|geändert)\b",text):
            old=self.db.execute("""SELECT body,ended FROM past WHERE project=? AND ended>?
                        ORDER BY ended DESC LIMIT 50""",(scope,int(time.time())-self.days*DAY))
            history=[{"typ":"veraltet","aussage":b[:240],"bis":time.strftime("%Y-%m-%d",time.gmtime(end))}
                     for b,end in old if safe(b) and words.intersection(skills.tokens(b))]
            return history[:3]+local[:3]+linked[:1]
        return local+linked[:2]

    def consolidate(self,p):
        # Summaries are derived data, never independent authorities for recall.
        if self.policy.limit(p,"memory")<2:
            return
        blocks=[]
        for kind in ("decision","fact","preference","person","episode"):
            rows=self.db.execute("""SELECT body FROM items WHERE project=? AND kind=? AND searchable=1
                   ORDER BY created DESC,id DESC LIMIT 2""",(p,kind))
            blocks.extend(kind+" · "+r[0][:180] for r in rows)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO summaries VALUES(?,?,?)",
                            (p,"\n".join(blocks),int(time.time())))

    def maintenance(self):
        now=int(time.time())
        with self.db:
            self.db.execute("DELETE FROM items WHERE expires>0 AND expires<=?",(now,))
            self.db.execute("DELETE FROM past WHERE ended<?",(now-self.days*DAY,))
            self.db.execute("DELETE FROM summaries WHERE updated<?",(now-3600,))
            self.db.execute("DELETE FROM jobs WHERE created<?",(now-self.days*DAY,))
            for scope, in self.db.execute("SELECT DISTINCT project FROM items").fetchall():
                # Bounded eviction by usage then age. Owner-curated knowledge never expires implicitly.
                self.db.execute("""DELETE FROM items WHERE id IN (SELECT id FROM items WHERE project=?
                 AND kind='episode' ORDER BY recalled DESC,created DESC,id DESC LIMIT -1 OFFSET 10000)""",(scope,))
                self.db.execute("""DELETE FROM jobs WHERE id IN (SELECT id FROM jobs WHERE project=?
                  ORDER BY id DESC LIMIT -1 OFFSET 15000)""",(scope,))
            self.db.execute("INSERT INTO words(words) VALUES('optimize')")
        self.db.execute("PRAGMA optimize")
