"""A small typed language compiled to standalone Python. Model strings are never Python source."""
import asyncio
import json
import re
import sys
import time

# Each operator has a documented purpose, a fixed code template and a reference implementation.
OPS={
 "clean": ("Leerzeichen am Rand und Leerzeilen entfernen",
           "rows = [x.strip() for x in rows if x.strip()]",r"leerzeil|bereinig|trim|säuber"),
 "unique": ("Doppelte Zeilen entfernen", "rows = list(dict.fromkeys(rows))",
            r"duplikat|doppel|eindeutig|unique"),
 "sort": ("Zeilen alphabetisch sortieren", "rows = sorted(rows, key=str.casefold)",r"sortier|alphabet"),
 "reverse": ("Reihenfolge umkehren","rows = rows[::-1]",r"umkehr|absteigend|rückwärts"),
 "upper": ("Großschreibung","rows = [x.upper() for x in rows]",r"großbuchstab|großschreib"),
 "lower": ("Kleinschreibung","rows = [x.lower() for x in rows]",r"kleinbuchstab|kleinschreib"),
 "column": ("Erste Spalte einer Semikolon-CSV","rows = [x.partition(';')[0] for x in rows]",r"erste spalte"),
 "numbers": ("Ganze Zahlen auslesen",r"rows = re.findall(r'[0-9]+', '\n'.join(rows))",r"zahlen (?:extrahier|ausles|heraus)"),
 "first": ("Erste zehn Zeilen","rows = rows[:10]",r"erste[n]? (?:zehn|10)"),
 "count": ("Zeilen zählen","rows = [str(len(rows))]",r"zähle|anzahl|wie viele"),
 "bullets": ("Aufzählung ausgeben","rows = ['- ' + x for x in rows]",r"aufzähl|stichpunkt"),
 "join": ("Durch Kommas trennen","rows = [', '.join(rows)]",r"kommagetrennt|durch komma"),
}
SCHEMA={"type":"object","properties":{"steps":{"type":"array","maxItems":7,
            "items":{"type":"string","enum":list(OPS)}}},"required":["steps"],"additionalProperties":False}
TABLES="""
CREATE TABLE IF NOT EXISTS programs(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,name TEXT,revision INTEGER,
 spec TEXT,sample TEXT,expected TEXT,status TEXT,tests INTEGER,runs INTEGER DEFAULT 0,
 failures INTEGER DEFAULT 0,ms INTEGER DEFAULT 0,parent INTEGER,
 UNIQUE(project,name,revision));
CREATE UNIQUE INDEX IF NOT EXISTS one_program ON programs(project,name) WHERE status='aktiv';
"""


def rules(goal):
    pairs=[(m.start(),k) for k,(_,__,pattern) in OPS.items() if (m:=re.search(pattern,goal,re.I))]
    return [k for _,k in sorted(pairs)][:7]


def validate(spec):
    if (not isinstance(spec,list) or not 1<=len(spec)<=7 or
            not all(isinstance(k,str) and k in OPS for k in spec) or len(set(spec))!=len(spec)):
        raise ValueError("Keine zulässige Folge")
    return spec


def source(spec):
    # No interpolation of program names, descriptions, queries, inputs, paths or model code.
    code=["import re, sys","rows = sys.stdin.read().splitlines()"]
    for k in validate(spec):
        code.append(OPS[k][1])
    return "\n".join(code+["sys.stdout.write('\\n'.join(rows))",""])


def reference(spec,text):
    if not isinstance(text,str) or len(text.encode())>48000:
        raise ValueError()
    rows=text.splitlines()
    for k in validate(spec):
        if k=="clean": rows=list(filter(bool,map(str.strip,rows)))
        if k=="unique":
            seen=set()
            rows=[s for s in rows if not (s in seen or seen.add(s))]
        if k=="sort": rows.sort(key=lambda t:t.casefold())
        if k=="reverse": rows.reverse()
        if k=="upper": rows=list(map(str.upper,rows))
        if k=="lower": rows=list(map(str.lower,rows))
        if k=="column": rows=[s.split(";",1)[0] for s in rows]
        if k=="numbers": rows=[n for s in rows for n in re.findall("[0-9]+",s)]
        if k=="first": del rows[10:]
        if k=="count": rows=[f"{len(rows)}"]
        if k=="bullets": rows=["- %s"%s for s in rows]
        if k=="join": rows=[", ".join(rows)]
    result="\n".join(rows)
    if len(result.encode())>120000:
        raise ValueError()
    return result


async def execute(spec,text):
    # Only called in skill-lab, with a networkless, read-only filesystem and a per-process ceiling.
    expected=reference(spec,text)
    limit=("import resource\nresource.setrlimit(resource.RLIMIT_CPU,(1,1))\n"
           "resource.setrlimit(resource.RLIMIT_AS,(96*1024**2,96*1024**2))\n"
           "resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))\n")
    proc=await asyncio.create_subprocess_exec(sys.executable,"-ISB","-c",limit+source(spec),
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,cwd="/tmp",env={"LANG":"C.UTF-8"})
    try:
        data,_=await asyncio.wait_for(proc.communicate(text.encode()),3)
        if proc.returncode or data.decode()!=expected:
            raise ValueError("Prüfung fehlgeschlagen")
        return expected
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def run(spec,text):
    from .knowledge import LAB
    import aiohttp
    expected=reference(spec,text)
    async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=LAB),trust_env=False,
                        timeout=aiohttp.ClientTimeout(total=6)) as client:
        async with client.post("http://local/run",json={"steps":spec,"text":text},allow_redirects=False) as r:
            if r.status!=200 or await r.json()!={"result":expected}:
                raise ValueError("Prüfung fehlgeschlagen")
    return expected


def draft(db,p,name,spec,sample="",expected=None):
    if not re.fullmatch(r"[\wÄÖÜäöüß][\w .-]{0,47}",name):
        raise ValueError()
    validate(spec)
    if len(sample)>3000:
        raise ValueError()
    prediction=reference(spec,sample)
    if expected is not None and prediction!=expected:
        raise ValueError("Beispiel nicht bestanden")
    with db:
        seq=db.execute("SELECT coalesce(max(revision),0)+1 FROM programs WHERE project=? AND name=?",
                       (p,name)).fetchone()[0]
        if seq>30:
            raise ValueError("Versionsgrenze")
        return db.execute("""INSERT INTO programs(project,name,revision,spec,sample,expected,status,tests)
                VALUES(?,?,?,?,?,?,'Entwurf',0)""",
                (p,name,seq,json.dumps(spec),sample,prediction)).lastrowid


def get(db,p,ident):
    row=db.execute("SELECT * FROM programs WHERE project=? AND id=?",(p,ident)).fetchone()
    if not row:
        raise ValueError()
    return row


async def test(db,p,ident):
    row=get(db,p,ident)
    if row["status"] not in ("Entwurf","Pausiert","Geprüft"):
        raise ValueError()
    spec=json.loads(row["spec"])
    cases=[(" \nb\nA\nb\nÄ\n 3;7\n",None),("",None),("0\n0\n9\n2\n" * 10,None),
           ("__import__('os')\n$HOME\nhttps://example.invalid",None)]
    cases.extend(db.execute("""SELECT sample,expected FROM programs WHERE project=? AND name=?
              AND sample<>'' AND (id=? OR status IN ('aktiv','Archiv','Pausiert'))""",
              (p,row["name"],ident)))
    for sample,expected in cases:
        out=await run(spec,sample)
        if expected is not None and out!=expected:
            raise ValueError("Früheres Beispiel nicht mehr erfüllt")
    with db:
        db.execute("""UPDATE programs SET tests=?,status='Geprüft' WHERE id=? AND status=?""",
                (len(cases),ident,row["status"]))
    return get(db,p,ident)


def change(db,p,ident,action):
    row=get(db,p,ident)
    with db:
        if action=="activate" and row["status"]=="Geprüft" and row["tests"]>=4:
            old=db.execute("""UPDATE programs SET status='Archiv' WHERE project=? AND name=?
                           AND status='aktiv' RETURNING id""",(p,row["name"])).fetchone()
            db.execute("UPDATE programs SET status='aktiv',parent=? WHERE id=?",(old[0] if old else None,ident))
        elif action=="pauseProgram" and row["status"]=="aktiv":
            db.execute("UPDATE programs SET status='Pausiert' WHERE id=?",(ident,))
        elif action=="revert" and row["status"]=="aktiv":
            db.execute("UPDATE programs SET status='Verworfen' WHERE id=?",(ident,))
            db.execute("UPDATE programs SET status='aktiv' WHERE id=? AND project=? AND status='Archiv'",
                       (row["parent"],p))
        elif action=="deleteProgram":
            db.execute("DELETE FROM programs WHERE project=? AND name=?",(p,row["name"]))
        else:
            raise ValueError()


async def apply(db,p,ident,text):
    row=get(db,p,ident)
    if row["status"]!="aktiv":
        raise ValueError()
    spec=json.loads(row["spec"])
    reference(spec,text)  # Reject out-of-range input without penalizing a version.
    start=time.monotonic()
    try:
        result=await run(spec,text)
    except ValueError:
        with db:
            db.execute("UPDATE programs SET failures=failures+1 WHERE id=?",(ident,))
        if get(db,p,ident)["status"]=="aktiv":
            change(db,p,ident,"revert")
        raise
    if get(db,p,ident)["status"]!="aktiv":
        raise ValueError()
    with db:
        db.execute("UPDATE programs SET runs=runs+1, ms=? WHERE id=?",
                   (int(1000*(time.monotonic()-start)),ident))
    return result
