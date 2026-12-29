"""Small bounded evaluations. Web calls are supplied by the lease holder."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from .. import inventory, personal
from ..inventory import catalog, prices
from ..places import assistant, geo, outlook, queries
from .grammar import Problem, phrase
from . import releases


@dataclass
class Departure:
    due: int
    leave: int
    text: str
    steps: list


@dataclass
class Result:
    text: str
    steps: list
    baseline: dict
    delay: int
    notice: str = ""
    until: int = 0
    retry: bool = False
    departures: tuple[Departure,...] = ()
    replenished: bool = False


def bind(d,p,q):
    """Pin inputs at preview. Replacements and changes of destination need new consent."""
    kind=q["kind"]
    if kind in ("stock","offers"):
        key=inventory.key(q["subject"])
        options=[r for r in d.inventory.items(p) if r["own"] and r["kind"]=="supply"]
        exact=[r for r in options if key in (inventory.key(r["name"]),inventory.key(r["code"]))]
        rows=exact or [r for r in options if " "+key+" " in " "+inventory.key(r["name"])+" "]
        if len(rows)!=1:
            raise Problem("Bitte einen eindeutigen eigenen Verbrauchsartikel über Name oder Artikelcode angeben.")
        r=rows[0]
        q.update(item=r["id"],label=r["name"],unit=r["unit"])
        if kind=="offers":
            term=catalog.public_term(d.inventory,p,r)
            if r["unit"]!="Stück" or not term:
                raise Problem("Angebote benötigen einen Stückartikel mit freigegebenem öffentlichem Suchbegriff.")
            q["public"]=term
    elif kind=="rain":
        version,epoch,cfg=d.locations.get(p,"home")
        if (not cfg or not cfg["target"] or not {"route","weather"}<=set(cfg["feeds"])
                or cfg["mode"]=="local" or not d.locations.active(p,epoch,cfg)):
            raise Problem("Bitte am Hauptstandort Wetter, Zielort und Fahrzeit einrichten.")
        q["site"]=version
    elif kind=="devices":
        if not d.nodes.available(p):
            raise Problem("Lokale Sensorknoten sind nicht aktiv.")
        devices=[r["device"] for r in d.nodes.devices(p) if r["state"]=="Bereit"
                 and d.nodes.level(p,r)>=q["cap"]]
        if not 1<=len(devices)<=64:
            raise Problem("Ein bis 64 bereite, freigegebene Sensorknoten erforderlich.")
        q["devices"]=sorted(devices)
    q["query"]=phrase(p,q)


def current(d,p,q):
    """Recheck the bound objects. Never silently add newly installed devices."""
    if "item" in q:
        try:
            row=d.inventory.get(p,q["item"])
        except inventory.Problem as exc:
            raise Problem("Artikel nicht mehr verfügbar.") from exc
        if (not row["own"] or row["name"]!=q["label"] or row["unit"]!=q["unit"]
                or row["kind"]!="supply" or "public" in q and catalog.public_term(d.inventory,p,row)!=q["public"]):
            raise Problem("Artikel oder öffentlicher Suchbegriff geändert.")
        return row
    if "site" in q:
        version,epoch,cfg=d.locations.get(p,"home")
        if not cfg or version!=q["site"] or not d.locations.active(p,epoch,cfg):
            raise Problem("Standortfreigabe geändert.")
        return cfg
    if "devices" in q:
        available={r["device"]:r for r in d.nodes.devices(p) if d.nodes.level(p,r)>=q["cap"]}
        if not d.nodes.available(p) or not set(q["devices"])<=available.keys():
            raise Problem("Gerätegruppe oder Freigabe geändert.")
        return [available[k] for k in q["devices"]]


async def release(q,old,fetch):
    rows=await fetch()
    found=releases.consensus(rows,q)
    steps=[f"{len(rows)} Auszüge geprüft"]
    if not found:
        return Result("Keine übereinstimmende stabile Version aus zwei Quellen. Stand bleibt erhalten.",
                      steps+["Belege fehlen oder widersprechen sich"],old,6*3600)
    version,hosts=found
    steps+=["Quelle "+h for h in hosts]
    product=q["subject"]+(" für Linux" if q["linux"] else "")
    last=old.get("version")
    if last and releases.numeric(version)<=releases.numeric(last):
        return Result(f"{product} · keine neuere stabile Version als {last}.",
                      steps+[f"Gefunden {version}"],old,86400)
    state=dict(version=version)
    if not last:
        return Result(f"{product} · Erststand {version}.",steps+["Ausgangswert erfasst"],state,86400)
    text=f"{product} ist in einer neuen stabilen Version erschienen. Von {last} auf {version}."
    return Result(text,steps+["Numerisch höhere Version"],state,86400,text)


def rain(d,p,q,cfg,now,old):
    local=datetime.fromtimestamp(now,geo.zone(cfg["zone"]))
    cache=d.locations.cache(p,"home")
    route,weather=(cache.get(k) for k in ("route","weather"))
    steps=["Hauptstandort und lokale Termine"]
    rows=[]
    for i in range(2):
        day=local.date()+timedelta(days=i)
        # A meeting crossing midnight appears in both windows. Count its start day only.
        rows.extend(e for e in assistant.appointments(d,p,day,local)
                    if datetime.fromtimestamp(e["due"],local.tzinfo).date()==day)
    events=[e for e in rows if assistant.matches(e.get("place"),cfg["target"])]
    if not events:
        return Result("Heute und morgen kein passender Termin.",steps,old,300)
    if (not queries.current(route,now) or not queries.current(weather,now)
            or not outlook.valid(weather["data"])):
        return Result("Fahrzeit oder Wetter fehlen oder sind veraltet.",steps+["Auf aktuelle Daten warten"],old,120)
    duration=route["data"].get("minutes")
    if type(duration) is not int or not 1<=duration<=1440:
        return Result("Fahrzeit unplausibel.",steps,old,300)
    counts=Counter(e["due"] for e in rows)
    warnings=[]
    result=None
    for event in sorted(events,key=lambda e:e["due"]):
        due=event["due"]
        leave=due-(duration+q["buffer"])*60
        if leave<=now:
            continue
        at=leave-q["lead"]*60
        when=datetime.fromtimestamp(leave,local.tzinfo)
        detail=steps+[f"{duration} Minuten ohne Live-Verkehr plus {q['buffer']} Minuten Puffer",
                      f"Abfahrt {when:%d.%m. %H:%M} Uhr"]
        hour=next((v for v in weather["data"].get("hours",()) if v["at"]<=leave<v["at"]+3600),None)
        delay=min(300,at-now) if at>now else min(60,leave-now)
        if counts[due]>1:
            text="Zeitgleiche Termine. Abfahrt unklar."
        elif not hour:
            text="Noch keine passenden Stundenwerte."
        elif at>now:
            text="Erinnerungszeit noch nicht erreicht."
        else:
            risk=hour["rain"]
            detail.append(f"Niederschlagsrisiko {risk:g} %")
            text="Unter 50 % Regenrisiko. Bis zur Abfahrt erneut prüfen."
            if risk>=50:
                text=f"Nimm einen Schirm mit. Bei der geschätzten Abfahrt um {when:%H:%M} Uhr liegt das Regenrisiko bei {risk:g} %."
                warnings.append(Departure(due,leave,text,detail))
        if result is None:
            result=Result(text,detail,old,delay)
        else:
            result.delay=min(result.delay,delay)
        # All subsequent reminders are later. Keep the existing per-job history bound.
        if at>now or len(warnings)>=100:
            break
    if result is None:
        return Result("Keine weitere Abfahrt im Zeitfenster.",steps,old,180)
    result.departures=tuple(warnings)
    return result


def next_device_day(created,now):
    """Keep the original local time, including after a delayed run or a DST jump."""
    clock=datetime.fromtimestamp(created,personal.ZONE).time().replace(fold=0)
    tomorrow=datetime.fromtimestamp(now,personal.ZONE).date()+timedelta(days=1)
    # fold=0 picks the first repeated time and moves a missing time forward by the gap.
    return int(datetime.combine(tomorrow,clock,personal.ZONE).timestamp())


def devices(d,rows,old,once,daily=False):
    failures=[]
    for r in rows:
        try:
            d.nodes.ready(r)
        except (ValueError,KeyError):
            failures.append(r["device"])
    prior=old.get("suspect",[])
    confirmed=[key for key in failures if key in prior]
    previous=old.get("down",[])
    # A new suspect can outlive a different node's confirmed outage.
    # Acknowledge the latter only after the whole group is healthy again.
    outstanding=bool(previous or old.get("outage"))
    healthy=len(rows)-len(failures)
    steps=[f"{healthy} von {len(rows)} Knoten mit aktuellen, fehlerfreien Messungen"]
    steps+=["Wieder bereit · "+r["name"] for r in rows if r["device"] in prior and r["device"] not in failures]
    if not once:
        steps+=["Kontrolle ausstehend · "+r["name"] for r in rows
                if r["device"] in failures and r["device"] not in confirmed]
    state=dict(suspect=failures,down=confirmed,outage=bool(confirmed or (outstanding and failures)))
    if failures and not confirmed:
        if once:
            return Result("Auffällige Einzelmessung. Für eine Bestätigung bitte erneut prüfen.",steps,state,60)
        if daily:
            return Result("Auffällige Messung. Kontrolle bei der nächsten Tagesprüfung.",steps,state,60)
        return Result("Auffällige Messung. Kontrollmessung steht aus.",steps,state,60)
    if confirmed:
        steps+=["Prüfen · "+r["name"] for r in rows if r["device"] in confirmed]
        text=f"{len(confirmed)} von {len(rows)} Sensorknoten melden wiederholt Fehler oder keine aktuellen Daten."
        return Result(text,steps,state,180,text if confirmed!=previous else "")
    text="Die überwachten Sensorknoten liefern wieder aktuelle Werte." if outstanding else "Alle geprüften Sensorknoten sind bereit."
    return Result(text,steps,state,300,text if outstanding else "")


def stock_status(r):
    """Local only. Use the same free balance at evaluation and at delivery."""
    free=max(0,r["stock"]-r["reserved"])
    short=max(0,r["minimum"]-free)
    days=r.get("days")
    low=short>0 or free==0 or days is not None and days<=7
    steps=[f"Frei {free} {r['unit']} · Mindestbestand {r['minimum']} {r['unit']}"]
    if days is not None:
        steps.append(f"Reichweite etwa {days} Tage aus 30 Tagen Verbrauch")
    if not low:
        return "Der freie Vorrat reicht voraussichtlich aus.",steps,{}
    text=f"{r['name']} · "+("kein freier Vorrat." if not free else
        f"{short} {r['unit']} fehlen zum Mindestbestand." if short else f"noch etwa {days} Tage Vorrat.")
    state=dict(risk="empty" if free==0 else "low" if short else "soon",free=free,minimum=r["minimum"])
    if state["risk"]=="soon":
        state["days"]=days
    return text+" "+steps[0]+".",steps,state


async def inventory_check(d,p,q,r,old,fetch):
    text,steps,state=stock_status(r)
    if not state:
        return Result(text,steps,{},1800,replenished=True)
    changed=any(old.get(k)!=v for k,v in state.items())
    if q["kind"]=="offers":
        qty=max(state["minimum"]-state["free"],1)
        entries=(r["id"],r["rev"],qty,q["public"],q["query"])
        rows=await fetch()
        latest=current(d,p,q)
        if any(latest.get(k)!=r.get(k) for k in ("rev","stock","reserved","minimum","days","properties")):
            return Result("Bestand inzwischen geändert. Angebote verworfen.",steps,old,60)
        if rows is None:
            text+=" Angebotsuche derzeit nicht erreichbar."
            return Result(text,steps,state if changed else old,60,text if changed else "",retry=True)
        offers,_=prices.compare_offers(entries,rows,r.get("properties",{}))
        steps.append(f"{len(offers)} vergleichbare Angebote mit Versand")
        if offers:
            total,_,source=offers[0]
            text+=f" Für {qty} Stück inklusive Versand ab {total:.2f} € bei {source['host']}."
            state.update(cents=int(total*100),qty=qty)
        else:
            text+=" Kein belastbarer Gesamtpreis gefunden."
    changed=(changed or
             "cents" in state and ("cents" not in old or
             state["qty"]==old.get("qty") and state["cents"]<old["cents"]))
    return Result(text,steps,state,86400 if q["kind"]=="offers" else 1800,text if changed else "")


async def evaluate(d,p,q,old,now,fetch):
    inputs=current(d,p,q)
    if q["kind"]=="release":
        return await release(q,old,fetch)
    if q["kind"]=="rain":
        return rain(d,p,q,inputs,now,old)
    if q["kind"]=="devices":
        return devices(d,inputs,old,q["cap"]==3,q.get("cadence")=="daily")
    return await inventory_check(d,p,q,inputs,old,fetch)
