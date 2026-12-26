"""Small bounded evaluations. Web calls are supplied by the lease holder."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from .. import inventory
from ..inventory import catalog, prices
from ..places import assistant, geo, outlook, queries
from .grammar import Problem, phrase
from . import releases


@dataclass
class Result:
    text: str
    steps: list
    baseline: dict
    delay: int
    notice: str = ""
    until: int = 0
    retry: bool = False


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
        rows.extend(assistant.appointments(d,p,local.date()+timedelta(days=i),local))
    events=[e for e in rows if assistant.matches(e.get("place"),cfg["target"])]
    if not events:
        return Result("Heute und morgen kein passender Termin.",steps,old,300)
    if (not queries.current(route,now) or not queries.current(weather,now)
            or not outlook.valid(weather["data"])):
        return Result("Fahrzeit oder Wetter fehlen oder sind veraltet.",steps+["Auf aktuelle Daten warten"],old,120)
    duration=route["data"].get("minutes")
    if type(duration) is not int or not 1<=duration<=1440:
        return Result("Fahrzeit unplausibel.",steps,old,300)
    for event in events:
        due=event["due"]
        leave=due-(duration+q["buffer"])*60
        if leave<=now or old.get("sent")==due:
            continue
        if sum(e["due"]==due for e in rows)>1:
            return Result("Zeitgleiche Termine. Abfahrt unklar.",steps,old,180)
        at=leave-q["lead"]*60
        when=datetime.fromtimestamp(leave,local.tzinfo)
        steps+=[f"{duration} Minuten ohne Live-Verkehr plus {q['buffer']} Minuten Puffer",
                f"Abfahrt {when:%d.%m. %H:%M} Uhr"]
        hour=next((v for v in weather["data"].get("hours",()) if v["at"]<=leave<v["at"]+3600),None)
        delay=max(1,min(300,at-now)) if at>now else min(60,leave-now)
        if not hour:
            return Result("Noch keine passenden Stundenwerte.",steps,old,delay)
        risk=hour["rain"]
        steps.append(f"Niederschlagsrisiko {risk:g} %")
        if at>now:
            return Result("Erinnerungszeit noch nicht erreicht.",steps,old,delay)
        if risk<50:
            return Result("Unter 50 % Regenrisiko. Bis zur Abfahrt erneut prüfen.",steps,old,delay)
        text=f"Nimm einen Schirm mit. Bei der geschätzten Abfahrt um {when:%H:%M} Uhr liegt das Regenrisiko bei {risk:g} %."
        return Result(text,steps,dict(sent=due),60,text,leave)
    return Result("Keine weitere Abfahrt im Zeitfenster.",steps,old,180)


def devices(d,rows,old,once):
    failures=[]
    for r in rows:
        try:
            d.nodes.ready(r)
        except (ValueError,KeyError):
            failures.append(r["device"])
    prior=old.get("suspect",[])
    confirmed=[key for key in failures if key in prior]
    previous=old.get("down",[])
    healthy=len(rows)-len(failures)
    steps=[f"{healthy} von {len(rows)} Knoten mit aktuellen, fehlerfreien Messungen"]
    state=dict(suspect=failures,down=confirmed)
    if failures and not confirmed:
        if once:
            return Result("Auffällige Einzelmessung. Für eine Bestätigung bitte erneut prüfen.",steps,state,60)
        return Result("Auffällige Messung. Kontrollmessung steht aus.",steps,state,60)
    if confirmed:
        steps+=["Prüfen · "+r["name"] for r in rows if r["device"] in confirmed]
        text=f"{len(confirmed)} von {len(rows)} Sensorknoten melden wiederholt Fehler oder keine aktuellen Daten."
        return Result(text,steps,state,180,text if confirmed!=previous else "")
    text="Die überwachten Sensorknoten liefern wieder aktuelle Werte." if previous else "Alle geprüften Sensorknoten sind bereit."
    return Result(text,steps,state,300,text if previous else "")


async def inventory_check(d,p,q,r,old,fetch):
    free=max(0,r["stock"]-r["reserved"])
    short=max(0,r["minimum"]-free)
    days=r.get("days")
    low=short>0 or free==0 or days is not None and days<=7
    steps=[f"Frei {free} {r['unit']} · Mindestbestand {r['minimum']}"]
    if days is not None:
        steps.append(f"Reichweite etwa {days} Tage aus 30 Tagen Verbrauch")
    if not low:
        return Result("Der freie Vorrat reicht voraussichtlich aus.",steps,{},1800)
    text=f"{r['name']} · "+("kein freier Vorrat." if not free else
        f"{short} {r['unit']} fehlen zum Mindestbestand." if short else f"noch etwa {days} Tage Vorrat.")
    state=dict(risk="empty" if free==0 else "low" if short else "soon")
    if q["kind"]=="offers":
        qty=max(short,1)
        entries=(r["id"],r["rev"],qty,q["public"],q["query"])
        rows=await fetch()
        latest=current(d,p,q)
        if any(latest.get(k)!=r.get(k) for k in ("rev","stock","reserved","minimum","days","properties")):
            return Result("Bestand inzwischen geändert. Angebote verworfen.",steps,old,60)
        if rows is None:
            text+=" Angebotsuche derzeit nicht erreichbar."
            changed=state["risk"]!=old.get("risk")
            return Result(text,steps,state if changed else old,60,text if changed else "",retry=True)
        offers,_=prices.compare_offers(entries,rows,r.get("properties",{}))
        steps.append(f"{len(offers)} vergleichbare Angebote mit Versand")
        if offers:
            total,_,source=offers[0]
            text+=f" Für {qty} Stück inklusive Versand ab {total:.2f} € bei {source['host']}."
            state.update(cents=int(total*100),qty=qty)
        else:
            text+=" Kein belastbarer Gesamtpreis gefunden."
    changed=(state["risk"]!=old.get("risk") or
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
        return devices(d,inputs,old,q["cap"]==3)
    return await inventory_check(d,p,q,inputs,old,fetch)
