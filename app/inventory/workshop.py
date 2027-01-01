"""Combine authorized project needs, current stock and calendar availability on B1."""
from datetime import datetime, timedelta
import time

from .. import calendar12, personal
from ..partner import twin
from . import Problem, planning


def parts(inv,p,rows):
    """Candidates are owner-reviewed suggestions, never implicit substitutions."""
    rev,model=twin.read(inv.db,p)
    links=inv.links(p)
    items={r["id"]:r for r in rows if not r["archived"]}
    spare={i:max(0,r["planned"]-max(r["need"],r["mine"])) for i,r in items.items()}
    lines=[]
    for name,node in model.items():
        need=node["need"]
        if not need:
            continue
        row=items.get(links.get(name))
        if not row:
            lines.append(dict(name=name,need=need,id=None))
            continue
        gap=max(0,need-row["planned"])
        remaining=gap
        substitutes=[]
        for i in row.get("alternatives",[]):
            alt=items.get(i)
            if not alt or not alt["own"] or alt["unit"]!=row["unit"]:
                continue
            qty=min(remaining,spare[i])
            if qty:
                substitutes.append(dict(name=alt["name"],code=alt["code"],amount=qty))
                spare[i]-=qty
                remaining-=qty
        lines.append(dict(name=row["name"],id=row["id"],code=row["code"],need=need,
                          planned=row["planned"],held=row["mine"],other=row["reserved"]-row["mine"],
                          gap=gap,alternatives=substitutes))
    return rev,lines


def summary(lines,alternatives=False):
    if not lines:
        raise Problem("Für das aktive Projekt ist noch kein Materialbedarf erfasst.")
    missing=[f"{v['gap']} Stück {v['name']}" for v in lines if v.get("gap")]
    absent=sum(r["id"] is None for r in lines)
    held=[f"{v['other']} Stück {v['name']}" for v in lines if v.get("other")]
    options=[f"{a['amount']} × {a['name']} ({a['code']}) für {v['name']}"
             for v in lines for a in v.get("alternatives",[])]
    if alternatives:
        return ("Möglicher Ersatz zur Prüfung. "+", ".join(options)+"."
                if options else "Keine hinterlegten Ersatzartikel mit freiem Bestand für die Fehlmengen.")
    result=[]
    if missing:
        result.append("Es fehlen "+", ".join(missing)+".")
    elif not absent:
        result.append("Der zugeordnete Bedarf ist gedeckt.")
    if absent:
        result.append(f"{absent} Positionen ohne prüfbaren Inventarbestand.")
    if held:
        result.append("Für andere Projekte reserviert sind "+", ".join(held)+".")
    if missing:
        result.append("Die Fehlmengen stehen auf der Einkaufsliste.")
    if options:
        result.append("Möglicher Ersatz zur Prüfung. "+", ".join(options)+".")
    return " ".join(result)


def weekend(desk,p,now=None,*,slots=None):
    """Largest continuous free slot within local 09–18 h, no event titles or remote feeds."""
    desk.policy.manual_require(p,"calendar",1)
    stamp=int(time.time()) if now is None else now
    today=datetime.fromtimestamp(stamp,personal.ZONE)
    saturday=today+timedelta(days=(5-today.weekday() if today.weekday()!=6 else -1))
    start=saturday.replace(hour=9,minute=0,second=0,microsecond=0)
    if today >= start+timedelta(days=1,hours=9):
        start+=timedelta(days=7)
    rows=personal.items(desk.db,p)
    events=calendar12.events(rows,int(start.timestamp()),int((start+timedelta(days=1,hours=9)).timestamp()))
    result=[]
    for index,name in enumerate(("Samstag","Sonntag")):
        day=start+timedelta(days=index)
        lo=max(int(day.timestamp()),((stamp+59)//60)*60)
        hi=int((day+timedelta(hours=9)).timestamp())
        if hi<=lo:
            continue
        blocks=[]
        for ev in events:
            if ev["end"]<=lo or ev["due"]>=hi:
                continue
            end=ev["due"]//60*60
            if end>lo:
                blocks.append((lo,end))
            lo=max(lo,(ev["end"]+59)//60*60)
        if lo<hi:
            blocks.append((lo,hi))
        if slots is not None:
            slots.extend(blocks)
        a,b=max(blocks,key=lambda pair:pair[1]-pair[0],default=(0,0))
        def clock(ts):
            return datetime.fromtimestamp(ts,personal.ZONE).strftime("%H:%M")
        slot=f"{clock(a)} bis {clock(b)} Uhr frei" if b>a else "kein freier Zeitraum"
        result.append(f"{name}, {day:%d.%m.} {slot}")
    return "Laut lokalem Kalender zwischen 9 und 18 Uhr. "+". ".join(result)+"."


def proposal(inv,p,voice):
    """Snapshot every relevant part under the same gates used by a single reservation."""
    inv.d.partner.ensure(p,3 if voice else 2)
    rows={r["id"]:r for r in inv.items(p)}
    rev,lines=parts(inv,p,rows.values())
    if not lines or any(v["id"] is None for v in lines):
        raise Problem("Zuerst die Stückliste vollständig mit dem Inventar verbinden.")
    changes=[]
    for line in lines:
        row=rows[line["id"]]
        amount=min(row["planned"],line["need"])
        if amount<=row["mine"]:
            continue
        args=dict(id=row["id"],rev=row["rev"],amount=amount)
        proof=inv.prepare(p,"reserve",args,voice=voice)
        changes.append((args,proof))
    if not changes:
        raise Problem("Keine zusätzliche Menge für die Stückliste reservierbar.")
    details=" · ".join(proof[1] for _,proof in changes)
    remaining=sum(v["gap"]>0 for v in lines)
    return (rev,lines,changes),f"Stückliste · {details}. Danach bleiben {remaining} Positionen offen"


def post(db,p,value,voice):
    """Called only inside Inventory.post's write transaction after a second full check."""
    for args,proof in value[2]:
        ident,rev=args["id"],args["rev"]+1
        planning.write(db,p,ident,"reserve",args["amount"],rev)
        cur=db.execute("UPDATE inventory_items SET rev=? WHERE id=? AND rev=?", (rev,ident,rev-1))
        if cur.rowcount!=1:
            raise Problem("Bestand geändert. Bitte neu prüfen.")
        db.execute("""INSERT INTO inventory_events(item,rev,stamp,source,detail,stock)
                      SELECT item,?,?,?, ?,stock FROM inventory_events WHERE item=? AND rev=?""",
                   (rev,int(time.time()),"Sprache" if voice else "Oberfläche",proof[1],ident,rev-1))
        if db.execute("SELECT changes()").fetchone()[0]!=1:
            raise Problem("Das Bestandsjournal ist unvollständig.")
