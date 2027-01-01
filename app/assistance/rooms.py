"""Short-lived, revocable grants for individual paired terminals. All grants are in memory."""
import secrets
import time
from ..delegation.spec import fields
from ..partner import twin
from .. import assembly, workspace

MESSAGES=("Bitte zum B1 kommen.","Die Arbeitspause beginnt.","Das Essen ist fertig.","Der Arbeitsplatz ist frei.")
SHOW={"zeige mir die zeichnung","zeig mir die zeichnung","zeig mir noch mal die zeichnung dazu",
      "zeige mir noch einmal die zeichnung dazu","zeige mir die zeichnung dazu","öffne die zeichnung",
      "zeig mir das modell","zeige mir das modell","zeige mir die baugruppe","zeig mir die baugruppe"}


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
        row["compact"]=r.get("profile")=="compact"
        detail="Name und Maße des ersten Bauteils" if row["compact"] else "3D-Geometrie und Bauteilnamen"
        title=f'{value} · Stand {rev} · {detail} auf Sprachabruf, fünf Minuten · je höchstens 30 Sekunden sichtbar'
    return row,r["room"]+" · "+r["name"]+" · "+title,0


def apply(d,p,op,row):
    r,=[r for r in d.world.displays.clients.values() if r["identity"]==row["identity"] and r["p"]==p]
    if op=="shared":
        if r.get("shared", False) != row["value"]:
            r["sharing_revision"] = r.get("sharing_revision", 0) + 1
        if r.get("fixed"):
            d.db.execute("UPDATE world_stations SET shared=? WHERE project=? AND name=?",
                         (row["value"], p, r["name"]))
        r["shared"]=row["value"]
        r.pop("projection",None)
        r.pop("projected",None)
    elif op=="notify":
        r["notice"]=(time.monotonic()+60,row["value"])
    else:
        r.pop("projected",None)
        r["projection"]=(time.monotonic()+300,row)


def can_notify(w,p):
    return bool(w.d.automation and w.level(p,"partner","terminals","rules")>=4)


def notice(w,r):
    deadline,text=r.pop("notice",(0,""))
    if deadline>time.monotonic() and can_notify(w,r["p"]):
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
    data,rows=twin.linked_model(w.d,p,dict(rev=row["rev"],path=row["value"]))
    # assembly.load normalizes every primitive, transformation, bore and cut.
    # No paths, source bytes, target dimensions or speaker details leave B1.
    digest=next(v["sha"] for v in rows.values() if v["path"]==row["value"])
    display=secrets.token_hex(8)
    now=time.monotonic()
    deadline=min(end,r["expires"],w.displays.focus[p].get("until",float("inf")))
    until=min(now+30,deadline)
    if until<=now:
        raise ValueError()
    hub=getattr(w.d.front,"speakers",None)
    r["projected"]=(display,until,digest,getattr(hub,"serial",None))
    parts=data["parts"]
    if row["compact"]:
        parts=[dict(name=parts[0]["name"],size=assembly.dimensions(parts[0]))]
    return dict(rev=data["rev"],parts=parts,display=display,seconds=min(30,deadline-now),compact=row["compact"])


def visible(w,r,view):
    """Only acknowledge an existing display. Polling never sends or prolongs geometry."""
    if "projected" not in r:
        return None
    display,until,digest,serial=r["projected"]
    end,row=r.get("projection",(0,None))
    p=r["p"]
    hub=getattr(w.d.front,"speakers",None)
    if (view and not r.get("shared") and row and time.monotonic()<min(end,until)
            and row["identity"]==r["identity"] and row["scene"]==w.active[p]["id"]
            and serial==getattr(hub,"serial",None)
            and w.level(p,"speakers","terminals","files","cad","partner")>=3):
        try:
            rev,_=twin.read(w.d.db,p)
            if rev==row["rev"] and digest==workspace.digest(w.d.files.read(p,row["value"])):
                return display
        except (ValueError,KeyError,OSError):
            pass
    r.pop("projected",None)
    return None
