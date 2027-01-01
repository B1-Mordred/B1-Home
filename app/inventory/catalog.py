"""Private owner metadata, references to approved local documents and isolated image capture."""
import json
from datetime import date

from .. import public_lookup, shelf, vision
from ..delegation.spec import dump, fields
from ..personal import integer
from . import Problem, code, label

SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory_public(
 item INTEGER NOT NULL, project TEXT NOT NULL, term TEXT NOT NULL, PRIMARY KEY(item,project));
CREATE TABLE IF NOT EXISTS inventory_catalog(
 item INTEGER PRIMARY KEY, data TEXT NOT NULL DEFAULT '{}', photo TEXT NOT NULL DEFAULT '');
"""


def public_term(inv,p,row):
    if row["own"]:
        return row.get("publicTerm")
    grant = inv.db.execute("""SELECT i.project,a.term FROM inventory_public a
                JOIN inventory_items i ON a.item=i.id JOIN inventory_grants g ON g.item=i.id
                AND g.project=a.project WHERE a.item=? AND a.project=? AND i.archived=0""",
                (row["id"],p)).fetchone()
    if grant and inv.d.policy.limit(grant[0],"research")>=3 and inv.level(grant[0])>=3:
        return grant[1]


def documents(inv, p):
    if not inv.d.policy.manual_limit(p,"files") or not inv.d.shelf.epoch(p):
        return []
    return [dict(row) for row in inv.db.execute("""SELECT id,name,hash FROM docs WHERE project=?
            AND stamp<>'note' AND state='bereit' AND hash<>'' AND name NOT LIKE '@%'
            ORDER BY name LIMIT 500""", (p,))]


def prepare(inv, p, row, a):
    fields(a, ("id","rev","serial","aliases","properties","documents","due","publicTerm","alternatives"))
    serial = label(a["serial"], 48) if a["serial"] else ""
    if serial:
        if row["kind"] != "asset":
            raise Problem("Seriennummern sind für Einzelgegenstände vorgesehen.")
        for raw, in inv.db.execute("""SELECT c.data FROM inventory_catalog c JOIN inventory_items i
                ON c.item=i.id WHERE i.project=? AND i.id<>?""", (p,row["id"])):
            if serial.casefold() == json.loads(raw).get("serial", "").casefold():
                raise Problem("Diese Seriennummer ist schon vergeben.")
    aliases, props, ids = a["aliases"], a["properties"], a["documents"]
    if (not isinstance(aliases,list) or len(aliases)>8 or not isinstance(props,dict) or len(props)>20
            or not isinstance(ids,list) or len(ids)>10):
        raise Problem("Maximal 8 alternative Namen, 20 Eigenschaften und 10 Dokumente.")
    aliases = [label(v) for v in aliases]
    props = {label(k,36):label(v,100) for k,v in props.items()}
    if len(set(map(str.casefold,aliases)))!=len(aliases) or len(props)!=len(a["properties"]):
        raise Problem("Bitte doppelte Angaben entfernen.")
    current = {v["id"]:v for v in documents(inv,p)}
    refs = []
    for ident in ids:
        doc = current.get(integer(ident,1))
        if not doc or any(v["id"]==ident for v in refs):
            raise Problem("Bitte Dokumente und Projektfreigabe prüfen.")
        refs.append(dict(id=ident,hash=doc["hash"]))
    due = date.fromisoformat(a["due"]).isoformat() if a["due"] else ""
    term = ""
    if a["publicTerm"]:
        term = public_lookup.term(label(a["publicTerm"],60),p)
    alternatives=a.get("alternatives",[])
    if not isinstance(alternatives,list) or len(alternatives)>6:
        raise Problem("Höchstens sechs gleichartige Ersatzartikel auswählen.")
    names=[]
    for ident in alternatives:
        alt=inv.get(p,integer(ident,1))
        if (alt["id"]==row["id"] or not alt["own"] or alt["unit"]!=row["unit"]
                or alt["kind"]!=row["kind"] or alternatives.count(ident)!=1):
            raise Problem("Ersatz muss ein anderer eigener Artikel derselben Art und Einheit sein.")
        names.append(alt["name"]+" ("+alt["code"]+")")
    meta = dict(alternatives=alternatives, serial=serial, aliases=aliases, properties=props, documents=refs, due=due, publicTerm=term)
    detail = "Artikeldaten ersetzen · " + " · ".join([
        "Seriennummer " + (serial or "–"), "Weitere Namen " + (", ".join(aliases) or "–"),
        "Eigenschaften " + (", ".join(k+" = "+v for k,v in sorted(props.items())) or "–"),
        "Vorgeschlagener Ersatz " + (", ".join(names) or "–"), f"{len(refs)} Dokumente", "Wartung " + (due or "–"), "Öffentlicher Suchbegriff " + (term or "–")])
    return dump(meta), detail


def decorate(row, data, docs, photo):
    if not row["own"]:
        return
    meta = json.loads(data or "{}")
    row.update(meta)
    row["photo"] = bool(photo)
    row["documents"] = [docs[d["id"]] for d in meta.get("documents",[])
                        if d["id"] in docs and docs[d["id"]]["hash"]==d["hash"]]


def vision_access(inv,p):
    return vision.enabled() and inv.d.policy.manual_limit(p, "vision") >= 2


def picture(inv,p,a,photo):
    fields(a, ("id","rev"))
    if photo is None or not vision_access(inv,p):
        raise ValueError()
    return photo, "Artikelbild ersetzen" if photo else "Artikelbild entfernen"


async def capture(inv,p,s,data):
    a = data["value"]
    mode = data["verb"]
    fields(a, ("image","source") if mode=="scan" else ("image","source","id","rev"))
    epoch = inv.d.policy.view(p)["epoch"]

    def check():
        inv.ensure(p,1 if mode=="scan" else 2,s)
        if (not vision_access(inv,p) or epoch != inv.d.policy.view(p)["epoch"]
                or a["source"] not in ("file","camera")
                or a["source"]=="camera" and not inv.d.ops.vision.state(p)["camera"]):
            raise Problem("Bitte die lokalen Bild- und Kamerafreigaben prüfen.")
    check()
    if not isinstance(a["image"],str) or not 1<=len(a["image"])<=7_000_000:
        raise Problem("Bitte ein kleineres Bild verwenden.")
    if mode=="photo" and not inv.get(p,a["id"])["own"]:
        raise ValueError()
    try:
        result = await shelf.application("barcode" if mode=="scan" else "article", dump({"image":a["image"]}).encode())
    except (ValueError, KeyError) as exc:
        raise Problem("Einzelnen Artikelcode scharf aufnehmen oder Bildformat prüfen.") from exc
    check()
    if mode=="scan":
        value = code(result["code"])
        found = [r["id"] for r in inv.items(p, archived=True) if r["code"]==value]
        if len(found)>1:
            raise Problem("Code mehrdeutig. Bitte Artikel manuell auswählen.")
        return dict(code=value,id=found[0] if found else None)
    if not result["image"] or len(result["image"])>900000:
        raise ValueError()
    return inv.request(p,s,dict(verb="picture", value={"id":a["id"],"rev":a["rev"]}), photo=result["image"])
