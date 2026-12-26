"""Small deterministic read path. Never send these records to an LLM or a tool."""
from datetime import datetime, timedelta
import re
from . import geo, outlook
from .feeds import INTERVAL

PATTERNS = {
    "private": r"(?:(?:wie (?:ist|lautet)|zeig mir|kennst du) (?:meine|unsere|deine|die) (?:genaue )?(?:adresse|wohnadresse|gps koordinaten|koordinaten)|wo wohne ich|wo wohnen wir)",
    "site": r"wo (?:genau )?(?:bist du|ist jarvis|befindest du dich|befindet sich jarvis|sind wir)(?: gerade| jetzt| genau)?|(?:wo ist|was ist|kennst du|wie lautet|zeig mir) (?:dein|deinen|unser|unseren|der) (?:genauer? |genauen |aktuellen? )?standort|standort",
    "sun": r"wann geht (?:hier )?die sonne(?: heute| morgen)? (?:auf|unter)|wie (?:lange ist es hell|viel tageslicht (?:gibt es|haben wir))|sonnen(?:aufgang|untergang|zeiten)|tageslicht",
    "weather": r"(?:wie (?:ist|wird) (?:das |heute das |morgen das )?|zeig mir das |was macht das )?wetter(?:vorhersage|bericht)?|wie (?:warm|heiß|kalt) (?:ist|wird) es|(?:regnet es|wird es(?: heute| morgen)? regnen|gibt es(?: heute| morgen)? (?:regen|frost))|(?:wie hoch ist der )?uv index|temperatur",
    "air": r"(?:wie (?:ist|wird) (?:die |der )?|zeig mir (?:die |den )?)?(?:luftqualität|pollenflug|pollenbelastung|feinstaub|luftgüte)|welche pollen fliegen",
    "news": r"(?:(?:zeig|sag|lies) mir (?:die )?|was gibt es für )?(?:lokale |regionale |lokalen |regionalen )nachrichten(?: vor)?|lokalnachrichten|welche nachrichten gibt es (?:hier|vor ort|bei uns)|was gibt es neues (?:vor ort|in der nähe|bei uns)",
    "warnings": r"(?:gibt es (?:aktuelle |lokale )?|welche )?(?:warnmeldungen|warnungen|unwetterwarnungen)(?: gibt es)?",
    "traffic": r"(?:wie ist (?:der |die )?)?(?:verkehr|verkehrslage)|gibt es stau(?:s)?",
    "transit": r"(?:wann (?:kommt|fährt) (?:die nächste (?:bahn|s bahn|tram)|der nächste (?:zug|bus))(?: ab)?|(?:nächste |die nächsten )?abfahrten|fahrplan|öpnv)",
    "nearby": r"umgebung(?:ssuche)?|was (?:gibt es|ist) (?:hier )?(?:in der nähe|in der umgebung|in meiner nähe|in meiner umgebung)",
    "route": r"(?:wie weit ist es|wie (?:lange|lang) (?:fahre ich|brauche ich))(?: (?:bis )?zum ziel(?:ort)?)?|(?:fahrzeit|fahrstrecke|entfernung|luftlinie)(?: zum ziel(?:ort)?)?",
}
LOCAL = {"private","site","sun"}


def normalize(text):
    return " ".join(re.sub(r"[^\wäöüß]+"," ",text.lower()).split())


def intent(text,cfg,*,allow_unset=False):
    t=normalize(text).removeprefix("hey ").removeprefix("jarvis ").removeprefix("bitte ")
    t=t.removesuffix(" bitte")
    if len(t)>130:
        return None
    if cfg:
        t=t.removesuffix(" in "+normalize(cfg["city"]))
        if cfg["target"] and t.endswith(" nach "+normalize(cfg["target"])):
            route=t.removesuffix(" nach "+normalize(cfg["target"]))
            return "route" if re.fullmatch(PATTERNS["route"],route) else None
    if cfg and cfg["nearby"] and t in ("wo gibt es "+normalize(cfg["nearby"])+" in der nähe",
                                      normalize(cfg["nearby"])+" in der nähe"):
        return "nearby"
    for kind,pattern in PATTERNS.items():
        suffix=r" hier| bei uns| bei mir| vor ort| jetzt| gerade| heute| aktuell| in der nähe"
        if kind in ("sun","weather"):
            suffix+=r"| morgen| für morgen| für heute"
        if re.fullmatch(f"(?:{pattern})(?:{suffix}){{0,3}}",t):
            if kind in ("private","site") or cfg or allow_unset:
                return kind
    return outlook.intent(t)


def current(row,now):
    if not row or not 0<=now-row["at"]<INTERVAL[row["kind"]] or not row["data"]:
        return False
    if row["kind"] in ("weather","air"):
        return -1800 <= now-row["data"]["at"] < (3600 if row["kind"]=="weather" else 7200)
    return True


def condition(code):
    if code in (0,1,2,3):
        return ("klar","überwiegend klar","teils bewölkt","bedeckt")[int(code)]
    if code in (45,48):
        return "Nebel"
    if code in (56,57,66,67):
        return "gefrierender Niederschlag"
    if 51<=code<=65 or 80<=code<=82:
        return "Regen"
    if 71<=code<=77 or code in (85,86):
        return "Schnee"
    if code in (95,96,99):
        return "Gewitter"
    return "Wetterlage nicht verfügbar"


def display(kind,data,now,tomorrow=False):
    """Fixed units. External text is reported as a quotation only."""
    def clock(stamp):
        return datetime.fromtimestamp(stamp,now.tzinfo).strftime("%H:%M")
    if kind in ("center","target"):
        return data["city"]+" · "+data["zone"]
    if kind=="weather":
        if not outlook.valid(data):
            return "Die Wetterwerte sind widersprüchlich. Bitte die Quelle aktualisieren."
        date=(now.date()+timedelta(days=int(tomorrow))).isoformat()
        desc="" if tomorrow else (f"Um {clock(data['at'])} Uhr {condition(data['code'])}, {data['temp']:g} °C, gefühlt {data['feels']:g} °C, "
                                  f"Wind {data['wind']:g} km/h, Luftfeuchte {data['humidity']:g} %, "
                                  f"Niederschlag {data['rain']:g} mm. ")
        day=next((x for x in data["days"] if x["day"]==date),None)
        if not day:
            return desc+"Keine Tagesprognose verfügbar."
        return desc+("Morgen" if tomorrow else "Heute")+(
            f" {day['low']:g} bis {day['high']:g} °C, Niederschlagswahrscheinlichkeit bis {day['rain']:g} %, "
            f"UV-Index bis {day['uv']:g}.")
    if kind=="air":
        pollen=", ".join(f"{n} {v:g}" for n,v in data["pollen"].items())
        return (f"Um {clock(data['at'])} Uhr EU-Luftqualitätsindex {data['aqi']:g}, PM2,5 {data['pm']:g} µg/m³. "+
                ("Pollen pro m³ · "+pollen if pollen else "Keine Pollendaten."))
    if kind=="route":
        return f"Mit dem Auto etwa {data['km']:g} km und {data['minutes']} Minuten ohne Live-Verkehr."
    lines=[]
    for item in data["items"]:
        if kind=="transit":
            if item["at"]<now.timestamp()-60:
                continue
            lines.append(clock(item["at"])+" Uhr · "+item["text"]+(" · fällt aus" if item["cancelled"] else ""))
        elif kind=="news":
            if now.timestamp()-item["at"]<259200:
                lines.append(datetime.fromtimestamp(item["at"],now.tzinfo).strftime("%d.%m. ")+item["text"])
        elif kind=="warnings":
            if not item["expires"] or item["expires"]>now.timestamp():
                lines.append(item["text"])
        elif kind=="nearby":
            lines.append(item["text"]+" ("+item["domain"]+")")
        else:
            lines.append(item["text"])
    if not lines:
        return "Keine passenden Meldungen der Quelle." if kind!="transit" else "Keine kommenden Abfahrten in der Auskunft."
    return "\n".join(lines[:5])


def coordinate(cfg,cache):
    if cfg["lat"] is not None:
        return cfg["lat"],cfg["lon"]
    row=cache.get("center")
    if row and row["data"]:
        return row["data"]["lat"],row["data"]["lon"]


def render(kind,cfg,cache,now,tomorrow=False,history=False):
    if kind=="site":
        return f"Mein hinterlegter Standort ist {cfg['city']} ({cfg['country']})."
    if kind=="sun":
        pos=coordinate(cfg,cache)
        if not pos:
            return "Für Sonnenzeiten fehlen Koordinaten oder eine eindeutige Ortsmitte."
        return geo.sun(*pos,now+timedelta(days=int(tomorrow)))
    prefix=""
    if kind=="route" and all(cache.get(k,{}).get("data") for k in ("center","target")):
        a,b=[cache[k]["data"] for k in ("center","target")]
        km=geo.distance((a["lat"],a["lon"]),(b["lat"],b["lon"]))
        prefix=f"Nach {cfg['target']} etwa {km:.1f} km Luftlinie zwischen den Ortsmitten. "
    if kind not in ("center","target") and kind not in cfg["feeds"]:
        return prefix or "Diese Quelle ist für den Standort nicht eingerichtet."
    row=cache.get(kind)
    if row and row["data"] and (history or current(row,now.timestamp())):
        body=display(kind,row["data"],now,tomorrow)
        if history and kind=="weather" and len(row["data"]["days"])>1:
            body+="\n"+display(kind,row["data"],now,True)
        return prefix+body
    if row and row["data"]:
        return prefix+"Die Daten sind veraltet. Den letzten Stand findest du unter Standort."
    if row and row["error"]:
        return prefix+row["error"]
    if kind=="route":
        return prefix+("Fahrzeit noch ausstehend." if cfg.get("autoRoute") else
                       "Fahrzeit unter Standort einmalig abrufen.")
    return "Noch keine Daten. Bitte den Standort aktualisieren."
