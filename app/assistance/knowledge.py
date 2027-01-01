"""Scoped projections over the existing project stores. Never assemble a global cross-user cache."""
import re
import time
from ..inventory import key
from ..speakers import dialog, evidence
from ..world import model

RELATIONS=("passt zu","verwendet","gehört zu","liegt in","bevorzugt","benötigt","gelöst durch",
           "ersetzt","hat entschieden","ist zuständig für","gelernt aus","hat Eigenschaft")
UNIQUE={"liegt in","ersetzt","ist zuständig für"}
QUERY=re.compile(r"(?:was weisst du im projekt über|was weiss das projekt über|was gehört zu|"
                 r"zeige (?:mir )?(?:die )?zusammenhänge (?:von|zu)|projektwissen über) (.{2,70})")


def edges(d,p,links,*,inventory=False,world=False,files=False):
    """Values are display-only. Access is checked on every projection including the second hop."""
    d.partner.ensure(p,1)
    now=int(time.time())
    def edge(a,b,c,origin,source,trust,stamp=0,expires=0):
        return dict(subject=dialog.safe(str(a),90),relation=dialog.safe(str(b),50),
                    target=dialog.safe(str(c),150),origin=dialog.safe(str(origin),96),source=source,
                    stamp=stamp,expires=expires,trust=trust)
    out=[]
    for r in links:
        if r.get("doc"):
            if not files or not d.policy.manual_limit(p,"files") or not d.shelf.epoch(p):
                continue
            doc=d.db.execute("SELECT hash FROM docs WHERE project=? AND name=? AND state='bereit'",
                             (p,r["doc"]["name"])).fetchone()
            if not doc or doc[0]!=r["doc"]["revision"]:
                continue
        out.append(edge(r["subject"],r["relation"],r["target"],r["origin"],"partner",
                        "bestätigt",r["stamp"],r["expires"]))
    if inventory and d.inventory.level(p):
        from ..inventory import catalog
        docs={doc["id"]:doc for doc in catalog.documents(d.inventory,p)} if files else {}
        for row in d.inventory.items(p,docs=docs):
            if row["archived"]:
                continue
            name=row["name"]
            origin="Inventar · "+row["code"]+" · Stand "+str(row["rev"])
            out.append(edge(name,"hat Bestand",str(row["stock"])+" "+row["unit"],origin,"inventory","live",now))
            for place,n in row["bins"].items():
                if n:
                    out.append(edge(name,"lagert in",place,origin,"inventory","live",now))
            for k,v in row.get("properties",{}).items():
                out.append(edge(name,k,v,origin,"inventory","bestätigt",now))
            for alias in row.get("aliases",[]):
                out.append(edge(alias,"bezeichnet",name,origin,"inventory","bestätigt",now))
            for link in row.get("documents",[]) if files else ():
                if link.get("name"):
                    out.append(edge(name,"Datenblatt",link["name"],origin,"files","verknüpft",now))
    if world and d.world.level(p):
        # The owner workspace is the only consumer of the complete world graph.
        for r in model.graph(d,p)["edges"][:300]:
            out.append(edge(r["subject"],r["relation"],r["value"],r["origin"],"world",
                            r["confidence"],r["stamp"],r.get("expires",0)))
    if files and d.policy.manual_limit(p,"files") and d.shelf.epoch(p):
        for a,b,c,name in d.db.execute("""SELECT e.subject,e.relation,e.object,d.name FROM edges e
            JOIN parts t ON t.id=e.part JOIN docs d ON d.id=t.doc
            WHERE d.project=? AND d.stamp!='note' AND d.name NOT LIKE '@%' AND d.state='bereit' ORDER BY t.id DESC LIMIT 150""",(p,)):
            out.append(edge(a,b,c,name,"files","Quellenaussage"))
    groups={}
    for e in out:
        if e["relation"] in UNIQUE:
            groups.setdefault((key(e["subject"]),e["relation"]),set()).add(key(e["target"]))
    for e in out:
        if len(groups.get((key(e["subject"]),e["relation"]),()))>1:
            e["trust"]="Widerspruch"
    return out


def matching(rows,term):
    term=key(term)
    if not term:
        return rows[:120]
    def ends(row):
        return [key(row["subject"]),key(row["target"])]
    hits=[r for r in rows if any(term in s.split() or s==term or (" "+term+" ") in (" "+s+" ") for s in ends(r))]
    neighbours={s for r in hits for s in ends(r) if len(s)>=4 and not s[0].isdigit()}
    return (hits+[r for r in rows if r not in hits and neighbours.intersection(ends(r))])[:60]


def reply(rows,term):
    found=matching(rows,term)
    if not found:
        return "Im freigegebenen Projektwissen finde ich dazu keinen belegten Zusammenhang."
    return " ".join(f"{r['subject']} {r['relation']} {r['target']} ({r['origin']}, {r['trust']})."
                    for r in found[:6])


def inspect(d,p,ident,doc):
    """Read only the attached local document revision and project-owned item properties."""
    from ..inventory import catalog
    d.partner.ensure(p,2)
    d.inventory.ensure(p,2)
    d.policy.manual_require(p,"files",2)
    if not d.shelf.epoch(p):
        raise ValueError()
    docs={r["id"]:r for r in catalog.documents(d.inventory,p)}
    row=d.inventory.get(p,ident,docs=docs)
    if doc not in docs or not row["own"] or not any(r["id"]==doc for r in row.get("documents",[])):
        raise ValueError("Dokumentzuordnung prüfen")
    parts=[dict(excerpt=dialog.safe(r[0],2500)) for r in d.db.execute(
        "SELECT body FROM parts WHERE doc=? ORDER BY id LIMIT 80",(doc,))]
    facts={}
    for part in parts:
        for field,values in evidence.facts(part["excerpt"]).items():
            facts.setdefault(field,set()).update(values)
    note,conflict=evidence.compare(parts,row.get("properties",{}))
    values=[f"{label} {', '.join(map(str,sorted(v)[:4]))} {unit}" for (label,unit),v in sorted(facts.items())]
    return dict(note=note or "Keine vergleichbaren Stammdaten.",conflict=conflict,
                values=values,source=docs[doc]["name"],item=row["name"])
