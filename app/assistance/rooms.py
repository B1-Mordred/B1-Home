"""Short-lived, revocable grants for individual paired terminals. All grants are in memory."""
import time
from ..delegation.spec import fields
from ..partner import twin
from .. import assembly

MESSAGES=("Bitte zum B1 kommen.","Die Arbeitspause beginnt.","Das Essen ist fertig.","Der Arbeitsplatz ist frei.")
SHOW={"zeige mir die zeichnung","zeig mir die zeichnung","zeig mir noch mal die zeichnung dazu",
      "zeige mir noch einmal die zeichnung dazu","zeige mir die zeichnung dazu","öffne die zeichnung"}


def choices(d,p,s):
    w=d.world
    if w.level(p,"terminals")<3 or not w.displays.enabled:
        return [],[]
    stations=[v for v in w.displays.state(p) if v["online"] and (v["active"] or v["feed"])
              and any(r["s"] is s and r["p"]==p and r["name"]==v["name"] for r in w.displays.clients.values())]
    if not stations or w.level(p,"files","cad","partner","terminals")<3:
        return stations,[]
    _,parts=twin.read(d.db,p)
    return stations,sorted({r["path"] for r in parts.values() if r["path"]})


def proof(d,p,s,op,args):
    w=d.world
    fields(args,("name","value"))
    level=4 if op=="notify" else 3
    w.require(p,level,"terminals","partner")
    stations,files=choices(d,p,s)
    station,=[v for v in stations if v["name"]==args["name"]]
    r,=[r for r in w.displays.clients.values() if r["s"] is s and r["p"]==p and r["name"]==args["name"]]
    view,_=w.displays.access(r)
    value=args["value"]
    row=dict(name=r["name"],identity=r["identity"],value=value)
    if op=="notify":
        w.require(p,4,"rules")
        if not d.automation or value not in MESSAGES:
            raise ValueError()
        title=value+" · einmalig, 60 Sekunden"
    elif op=="shared":
        if type(value) is not bool:
            raise ValueError()
        title="Gemeinsame Nutzung · nur private Leseauskünfte" if value else "Einzelnutzung wiederherstellen"
    else:
        if not view or not station["talk"] or value not in files or r.get("shared"):
            raise ValueError()
        rev,_=twin.read(d.db,p)
        row.update(rev=rev,scene=w.active[p]["id"])
        model,_=twin.linked_model(d,p,dict(rev=rev,path=value))
        title=f'{value} · Stand {rev} · {len(model["parts"])} Teile · Draufsicht auf Sprachabruf, fünf Minuten'
    return row,r["room"]+" · "+r["name"]+" · "+title,0


def apply(d,p,op,row):
    r,=[r for r in d.world.displays.clients.values() if r["identity"]==row["identity"] and r["p"]==p]
    if op=="shared":
        if r.get("shared", False) != row["value"]:
            r["sharing_revision"] = r.get("sharing_revision", 0) + 1
        r["shared"]=row["value"]
        r.pop("projection",None)
    elif op=="notify":
        r["notice"]=(time.monotonic()+60,row["value"])
    else:
        r["projection"]=(time.monotonic()+300,row)


def notice(w,r):
    deadline,text=r.pop("notice",(0,""))
    if (deadline>time.monotonic() and w.d.automation and
            w.level(r["p"],"partner","terminals","rules")>=4):
        return dict(notice=text)
    return {}


def drawing(w,r,person):
    p=r["p"]
    w.require(p,3,"speakers","terminals","files","cad","partner")
    if (person.level<3 or not {"world","handoff","context","files","partner"}<=set(person.rights)
            or r.get("shared") or not w.displays.authorize(r)):
        raise ValueError()
    end,row=r.get("projection",(0,None))
    if (not row or end<=time.monotonic() or row["identity"]!=r["identity"]
            or row["scene"]!=w.active[p]["id"]):
        raise ValueError()
    data,_=twin.linked_model(w.d,p,dict(rev=row["rev"],path=row["value"]))
    return dict(rev=data["rev"],parts=[dict(name=part["name"],size=assembly.dimensions(part),
                round=part["shape"]=="cylinder",holes=part["holes"]) for part in data["parts"]])
