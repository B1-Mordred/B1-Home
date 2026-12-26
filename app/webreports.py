"""Public observations stay outside agent context, knowledge, and skill training."""
import base64
import hashlib
import json
import re
import time
from urllib.parse import urlsplit
from . import research, shelf, public_lookup

SCHEMA="""
CREATE TABLE IF NOT EXISTS monitors(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,term TEXT,mode TEXT,period INT,due INT,
 fingerprint TEXT DEFAULT '',last INT DEFAULT 0,enabled INT DEFAULT 1,UNIQUE(project,term,mode));
"""
PATTERNS={
    "Preis":re.compile(r"(?i)(?:\b\d{1,6}(?:[.,]\d{1,2})?\s*(?:€|EUR\b)|€\s*\d{1,6}(?:[.,]\d{1,2})?)"),
    "Version":re.compile(r"(?i)\bv?\d{1,4}\.\d{1,3}\.\d{1,4}(?:\.\d{1,4})?\b"),
    "Produkt":re.compile(r"(?i)\b(?:nicht verfügbar|verfügbar|lieferbar|ausverkauft|in stock|out of stock|auf lager)\b")
}


def compare(term,sources):
    now=time.gmtime().tm_year
    keywords=set(re.findall(r"\w{3,}",term.casefold()))
    for r in sources:
        excerpt=r["excerpt"]
        years=[int(y) for y in re.findall(r"\b20[12]\d\b",excerpt) if int(y)<=now]
        year=max(years,default=0)
        host=urlsplit(r["url"]).hostname
        match=len(keywords.intersection(re.findall(r"\w{3,}",excerpt.casefold())))
        branded=any(w==label for w in keywords for label in host.split("."))
        r.update(host=host,year=year,score=match+int(branded)+int(year>=now-1),
                 origin="Namensübereinstimmung" if branded else "Zuordnung offen")
        # Publication dates written as DD.MM.YYYY are not release identifiers.
        versions=re.sub(r"(?i)\b(?:stand|aktualisiert|veröffentlicht|updated|published)(?: am)?\s*[:.]?\s*"
                        r"\d{1,2}\.\d{1,2}\.\d{4}\b","",excerpt)
        r["values"]={k:sorted(set(regex.findall(versions if k=="Version" else excerpt)))[:8]
                     for k,regex in PATTERNS.items()}
    sources.sort(key=lambda r:(-r["score"],r["url"]))
    lines=[f"{len(sources)} Fundstellen · {len(set(r['host'] for r in sources))} Hosts · ungeprüfte öffentliche Angaben"]
    for k in PATTERNS:
        claims={}
        for i,r in enumerate(sources,1):
            for value in r["values"][k]:
                claims.setdefault(value,[]).append(f"[{i}]")
        if claims:
            lines.append(k+(" · unterschiedliche Angaben prüfen" if len(claims)>1 else "")+" · "+
                " / ".join(v+" "+"".join(nums) for v,nums in list(claims.items())[:10]))
    lines.extend(f"[{i}] {r['host']} · {r['origin']} · Jahresangabe {r['year'] or 'offen'}"
                 for i,r in enumerate(sources,1))
    return {"text":"\n".join(lines),"sources":sources}


class SearchUnavailable(ValueError):
    def __init__(self,status):
        self.status = status
        super().__init__("Webdienst nicht verfügbar")


class NoEvidence(ValueError):
    """A completed search without a usable answer. No remote text in diagnostics."""
    def __init__(self, partial=False, refined=False):
        self.refined = refined
        self.partial = partial
        super().__init__("Kein passender Beleg")


async def report(front,term):
    from .web import SEARCH
    if not front.research_enabled:
        raise ValueError()
    term=public_lookup.term(term)
    async with front.http.post(SEARCH+"/report",json={"query":term},headers=front.research_headers,
                               allow_redirects=False,timeout=48) as r:
        if r.status!=200:
            raise SearchUnavailable(r.status)
        data=await r.json()
    sources=[]
    for rec in data["sources"][:8]:
        try:
            url=research.target(rec["url"])
            title=research.visible(rec["title"],125)
            if "pdf" in rec:
                blob=base64.b64decode(rec["pdf"],validate=True)
                if len(blob)>3*1024**2 or not blob.startswith(b"%PDF-"):
                    continue
                pages=await shelf.application("pdf",blob)
                text="\n".join(t for _,t in pages["parts"])
                excerpt=research.passage(text,"text/plain",term)
                title="PDF · "+title
            else:
                excerpt=research.visible(rec["excerpt"],360)
            if title and excerpt:
                sources.append(dict(url=url,title=title,excerpt=excerpt))
        except research.WEB_ERRORS:
            continue
    refined=data.get("refined") is True
    if not sources:
        raise NoEvidence(refined=refined)
    result=compare(term,sources)
    result["refined"]=refined
    if refined:
        result["text"]="Gezielte Nachsuche durchgeführt. "+result["text"]
    return result


def monitor(db,p,data):
    phrase=public_lookup.term(data["term"],p)
    mode=data["mode"]
    period=data["period"]
    if (mode not in PATTERNS or type(period)!=int or not 3600<=period<=2592000 or
            db.execute("SELECT COUNT(*) FROM monitors WHERE project=?",(p,)).fetchone()[0]>=20):
        raise ValueError()
    return phrase,mode,period


async def tick(desk):
    if not desk.front.research_enabled or not desk.automation:
        return
    db=desk.db
    now=int(time.time())
    row=db.execute("SELECT * FROM monitors WHERE enabled=1 AND due<=? ORDER BY due LIMIT 1",(now,)).fetchone()
    if not row:
        return
    p,i,mode=row["project"],row["id"],row["mode"]
    with db:
        if min(desk.policy.limit(p,"research"),desk.policy.limit(p,"rules"))<2:
            db.execute("UPDATE monitors SET enabled=0 WHERE id=?",(i,))
            return
        db.execute("UPDATE monitors SET due=? WHERE id=?",(now+row["period"],i))
    try:
        data=await report(desk.front,public_lookup.term(row["term"],p))
    except research.WEB_ERRORS:
        data={"sources":[]}
    if (not desk.front.research_enabled or not desk.automation or
            min(desk.policy.limit(p,"research"),desk.policy.limit(p,"rules"))<2 or
            not db.execute("SELECT id FROM monitors WHERE id=? AND enabled=1",(i,)).fetchone()):
        return
    values=sorted({(s["host"],v) for s in data["sources"] for v in s["values"][mode]})
    if not values:
        desk.schedule.log(p,"Webbeobachtung "+str(i),"Keine vergleichbaren Angaben")
        return
    # An additional mirror is not a changed product. Old hashes included
    # hostnames, so seed the first value-only fingerprint without a false alert.
    def normalized(v):
        if mode=="Version":
            from .standing.releases import numeric
            return numeric(v)
        if mode=="Preis":
            return v.casefold().replace("eur","€").replace(" ","").replace(",",".")
        return v.casefold()
    unique=sorted({normalized(v) for _,v in values})
    stamp="v2:"+hashlib.sha256(json.dumps(unique).encode()).hexdigest()
    with db:
        db.execute("UPDATE monitors SET last=?,fingerprint=? WHERE id=?",(now,stamp,i))
    if stamp!=row["fingerprint"] and (not row["fingerprint"] or row["fingerprint"].startswith("v2:")):
        change="Änderung" if row["fingerprint"] else "Erststand"
        desk.schedule.notify(p,f"{change} · {mode} #{i}","Ungeprüfte Webangaben · "+
                            ", ".join(f"{host} {v}" for host,v in values[:12]))
