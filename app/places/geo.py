"""Private profile validation, local great-circle and solar geometry."""
from datetime import datetime, timedelta, timezone
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .. import research

TOPICS = {"Lebensmittel", "Apotheken", "Ärzte", "Tankstellen", "Ladesäulen", "Restaurants", "Veranstaltungen", "Freizeit"}
FEEDS = {"weather", "air", "news", "traffic", "transit", "warnings", "nearby", "route"}
LABELS = dict(center="Ortsmitte", weather="Wetter", air="Luft und Pollen", news="Nachrichten",
              traffic="Verkehr", transit="Abfahrten", warnings="Warnmeldungen", nearby="Umgebung",
              route="Fahrstrecke", target="Zielort", sun="Sonnenzeiten")
FIELDS = {"city","country","postal","address","lat","lon","zone","precise","mode","feeds",
          "alerts","target","road","district","station","nearby"}


def require(ok):
    if not ok:
        raise ValueError()


def point(lat,lon):
    for value,limit in ((lat,90),(lon,180)):
        require(type(value) in (float,int) and -limit <= value <= limit)
    return round(lat,6),round(lon,6)


def zone(value):
    require(isinstance(value,str) and re.fullmatch(r"[a-zA-Z/0-9_+-]{1,60}",value))
    try:
        return ZoneInfo(value)
    except ZoneInfoNotFoundError as e:
        raise ValueError() from e


def town(value):
    require(isinstance(value,str) and 2 <= len(value) <= 64 and
            re.fullmatch(r"[^\W\d_][^\W\d_ .'-]*(?:[ .'-][^\W\d_]+)*",value) and
            research.visible(research.query(value),64)==value)
    return value


def profile(data):
    require(isinstance(data,dict) and set(data)-{"autoRoute"}==FIELDS)
    d=dict({"autoRoute":False},**data)
    town(d["city"])
    require(d["mode"] in ("local","manual","auto") and type(d["precise"]) is bool)
    for k,pattern in (("country",r"[A-Z]{2}"), ("postal",r"[A-Z0-9 -]{0,12}"),
                      ("road",r"(?:A[1-9][0-9]{0,2})?"), ("district",r"(?:[0-9]{5})?"),
                      ("station",r"(?:[0-9]{6,9})?")):
        require(isinstance(d[k],str) and re.fullmatch(pattern,d[k]))
    require(isinstance(d["address"],str) and len(d["address"])<=100 and
            (not d["address"] or research.query(d["address"])==d["address"]))
    require(isinstance(d["nearby"],str) and d["nearby"] in TOPICS|{""})
    require(isinstance(d["target"],str))
    if d["target"]:
        town(d["target"])
    zone(d["zone"])
    if d["lat"] is not None or d["lon"] is not None:
        d["lat"],d["lon"]=point(d["lat"],d["lon"])
    for k,valid in (("feeds",FEEDS),("alerts",{"rain","frost","dark","warning"})):
        items=d[k]
        require(isinstance(items,list) and len(items)<=len(valid)
                and all(isinstance(s,str) and s in valid for s in items) and len(set(items))==len(items))
    selected=set(d["feeds"])
    require(type(d["autoRoute"]) is bool and
            (not d["autoRoute"] or d["mode"]=="auto" and "route" in selected))
    require(not d["precise"] or (d["lat"] is not None and d["mode"]!="local" and selected&{"weather","air"}))
    for k,v in (("traffic","road"),("warnings","district"),("transit","station"),
                ("nearby","nearby"),("route","target")):
        if k in selected and d["mode"]!="local":
            require(d[v] and (k in ("route","nearby") or d["country"]=="DE"))
    require(d["mode"]=="local" or selected or d["lat"] is not None and "dark" in d["alerts"])
    require(not d["alerts"] or d["mode"]=="auto")
    require("warning" not in d["alerts"] or "warnings" in selected)
    require(not set(d["alerts"])&{"rain","frost"} or "weather" in selected)
    return d


def choose(rows,cfg):
    matches=[r for r in rows if r["city"].casefold()==cfg["city"].casefold()]
    if cfg["postal"] and any(r["postal"] for r in matches):
        matches=[r for r in matches if cfg["postal"] in r["postal"]]
    if len(matches)>1 and cfg.get("lat") is not None:
        # Private coordinates may disambiguate locally, never as part of the place query.
        matches=[r for r in matches if distance((cfg["lat"],cfg["lon"]),(r["lat"],r["lon"]))<=15]
    require(len(matches)==1)
    return matches[0]


def distance(a,b):
    lat1,lon1,lat2,lon2=map(math.radians,(*a,*b))
    h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 12742*math.asin(math.sqrt(min(1,max(0,h))))


def events(lat,lon,now):
    """Approximate apparent sunrise and sunset at a flat horizon in the local civil day."""
    # Fractional year, equation of time and solar declination (NOAA approximation).
    n=now.timetuple().tm_yday
    g=2*math.pi*(n-1)/365
    c,s=math.cos,math.sin
    eq=229.18*(.000075+.001868*c(g)-.032077*s(g)-.014615*c(2*g)-.040849*s(2*g))
    dec=.006918-.399912*c(g)+.070257*s(g)-.006758*c(2*g)+.000907*s(2*g)-.002697*c(3*g)+.00148*s(3*g)
    phi=math.radians(lat)
    ha=(c(math.radians(90.833))-s(phi)*s(dec))/max(1e-12,c(phi)*c(dec))
    if ha<=-1 or ha>=1:
        return "Polartag" if ha<=-1 else "Polarnacht"
    delta=4*math.degrees(math.acos(ha))
    midnight=datetime(now.year,now.month,now.day,tzinfo=timezone.utc)
    noon=midnight+timedelta(minutes=720-4*lon-eq)
    noon+=timedelta(days=(now.date()-noon.astimezone(now.tzinfo).date()).days)
    return tuple((noon+timedelta(minutes=m)).astimezone(now.tzinfo) for m in (-delta,delta))


def sun(lat,lon,now):
    result=events(lat,lon,now)
    if isinstance(result,str):
        return result
    rise,setting=result
    minutes=round((setting.timestamp()-rise.timestamp())/60)
    return (f"Sonnenaufgang {rise:%H:%M} Uhr, Sonnenuntergang {setting:%H:%M} Uhr. "
            f"Tageslicht etwa {minutes//60} Stunden und {minutes%60} Minuten.")
