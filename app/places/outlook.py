"""Small, deterministic weather and journey decisions. No model or network access."""
from datetime import datetime, timedelta
import math
import re

WEEK=("montag","dienstag","mittwoch","donnerstag","freitag","samstag","sonntag")
DAY=r"(?:heute|morgen|übermorgen|(?:am )?(?:"+"|".join(WEEK)+r"))"
PARTS={"früh":(6,10),"morgens":(6,10),"vormittag":(8,12),"mittags":(12,14),
       "mittag":(12,14),"nachmittag":(14,18),"abend":(18,22),"abends":(18,22)}
PART=r"(?:am )?(?:"+"|".join(PARTS)+r")"
TIME=rf"(?:(?:{DAY})(?: {PART})?|{PART}|(?:{DAY} )?um (?:[01]?\d|2[0-3]) uhr)"
FORECAST={"forecast","laundry","umbrella","vent"}
GOALS=FORECAST|{"departure","briefing"}
ANCHORS={
    "umbrella":r"regenschirm|schirm|regenjacke|nass",
    "laundry":r"wäsche|wäschetrocknen|wäscheständer",
    "vent":r"lüften|stoßlüften|fenster|frischluft",
    "forecast":r"wetter|regen|regnet|temperaturen|wetterprognose|niederschlag",
    "departure":r"losfahren|wegfahren|aufbrechen|losmüssen|abfahrtszeit|fahrtzeit",
}
UNSAFE=re.compile(r"\b(?:kein\w*|nicht|ohne|statt|außer|lösche|sende|starte|schalte|bestelle|buche|öffne|"
                  r"speichere|überweise|ändere|ignoriere|führe|deaktiviere|aktiviere|erstelle|stelle|"
                  r"geheim\w*|vertraulich\w*|persönlich\w*|passwort|kalenderinhalt|internet|online|recherchiere)\b")


def intent(t):
    if t in {"mein tagesüberblick","mein tagescheck","was sollte ich heute beachten",
             "was muss ich heute beachten","was ist heute wichtig für mich"}:
        return "briefing"
    # Remove calendar expressions only inside a whole supported question.
    core=re.sub(rf"\b{TIME}\b","",t)
    core=" ".join(core.split())
    if re.fullmatch(r"(?:brauche ich|brauchen wir|soll(?:te)? ich|muss ich) (?:einen?|den|meinen?|die) "
                    r"(?:regenschirm|schirm|regenjacke)(?: mitnehmen| mitbringen| einpacken| dabei haben)?",core):
        return "umbrella"
    if re.fullmatch(r"(?:kann|soll(?:te)?|darf) ich (?:die |meine )?wäsche (?:draußen|draussen|im freien|auf dem balkon) "
                    r"(?:trocknen|aufhängen|raushängen|hängen lassen)|(?:wann|wie gut) trocknet (?:die )?wäsche draußen",core):
        return "laundry"
    if re.fullmatch(r"(?:wann (?:soll(?:te)?|kann)|(?:soll(?:te)?|kann)) ich (?:am besten |hier |jetzt )?"
                    r"(?:lüften|stoßlüften|die fenster öffnen)|wann ist (?:es )?gut zum lüften",core):
        return "vent"
    if re.fullmatch(r"(?:wann (?:muss|soll(?:te)?|sollte)|muss|soll(?:te)?) ich (?:etwas )?"
                    r"(?:früher |spätestens )?(?:losfahren|aufbrechen|los|wegfahren)|"
                    r"wann fahre ich am besten los|wann muss ich für (?:den|meinen) (?:nächsten )?termin los(?:fahren)?",core):
        return "departure"
    if core!=t and re.fullmatch(r"wie (?:ist|wird) (?:das )?wetter|regnet es|wird es regnen|"
                                r"wie (?:warm|kalt) wird es|wetter(?:vorhersage)?",core):
        return "forecast"


def candidates(t):
    """Only locally anchored read labels. No compound commands or open tool inputs."""
    if len(t)>130 or UNSAFE.search(t) or re.search(r"\b(?:und|oder|danach|dann|sowie|anschließend)\b",t):
        return ()
    if not re.match(r"^(?:kann|sollte|soll|wäre|ist|wird|wie|brauche|wann|lohnt|macht|muss|nehme|werde|bleibt|geht) ",t):
        return ()
    if re.search(r"\b(?:in|für|nach|bei) (?!der nähe$|mir$|uns$|heute$|morgen$|übermorgen$)",t):
        return ()
    return tuple(name for name,words in ANCHORS.items() if re.search(rf"\b(?:{words})\b",t))


def follow(t,ref,slot,version):
    if not ref or ref[0]!="site" or ref[1:3]!=(slot,version):
        return
    if re.fullmatch(rf"(?:und )?(?:was ist |wie sieht es )?{TIME}(?: aus)?",t):
        return "forecast" if ref[3]=="weather" else ref[3]


def window(text,now,previous=""):
    """Translate a local day or hour into a civil-time window, including DST days."""
    words=text.split()
    day=now.date()
    if "übermorgen" in words:
        day+=timedelta(days=2)
    elif "morgen" in words:
        day+=timedelta(days=1)
    elif weekday:=next((w for w in WEEK if w in words),""):
        day+=timedelta(days=(WEEK.index(weekday)-day.weekday())%7)
    elif previous and "heute" not in words:
        day=previous
    if match:=re.search(r"\bum (\d{1,2}) uhr\b",text):
        hour=int(match[1])
        return day,(hour,hour+1)
    return day,next((v for k,v in PARTS.items() if k in words),None)


def hours(data,day,span,now):
    lo,hi=span or (0,24)
    result=[]
    for row in data.get("hours",()):
        t=datetime.fromtimestamp(row["at"],now.tzinfo)
        if t.date()==day and lo<=t.hour<hi and row["at"]+3600>now.timestamp():
            result.append(row)
    return result


def stamp(row,now,end=0):
    return datetime.fromtimestamp(row["at"]+end*3600,now.tzinfo).strftime("%H:%M")


def valid(data):
    """Reject physically impossible or inconsistent observations, also in older caches."""
    def between(v,a,b):
        return type(v) in (float,int) and math.isfinite(v) and a<=v<=b
    try:
        if not (between(data["temp"],-100,75) and between(data["humidity"],0,100)
                and between(data["wind"],0,500) and between(data["rain"],0,1000)):
            return False
        for row in data["days"]:
            if not (between(row["low"],-100,75) and between(row["high"],row["low"],75)
                    and between(row["rain"],0,100) and between(row["uv"],0,40)):
                return False
        hourly=data.get("hours",[])
        return (len({d["day"] for d in data["days"]})==len(data["days"])
                and len(hourly)<=200 and all(between(r["at"],1,10**11)
                    and between(r["rain"],0,100) and between(r["temp"],-100,75)
                    and between(r["humidity"],0,100) and between(r["wind"],0,500) for r in hourly)
                and all(b["at"]>a["at"] for a,b in zip(hourly,hourly[1:])))
    except (TypeError,KeyError,ValueError,OverflowError):
        return False


def moisture(temp,rh):
    # Approximate water vapor density (g/m³), used for comparing indoor/outdoor air only.
    return 216.7*(rh/100)*6.112*math.exp(17.62*temp/(243.12+temp))/(273.15+temp)


def forecast(kind,data,day,span,now,indoor=None):
    if not valid(data):
        return "Die Wetterwerte sind widersprüchlich. Ich kann sie nicht für eine Empfehlung verwenden."
    rows=hours(data,day,span,now)
    daily=next((d for d in data["days"] if d["day"]==day.isoformat()),None)
    label=day.strftime("%d.%m.")
    if span:
        label+=f" {span[0]} bis {span[1]} Uhr"
        if not rows:
            return f"Für {label} fehlen aktuelle Stundenwerte."
        start=now.replace(year=day.year,month=day.month,day=day.day,hour=0,minute=0,second=0,microsecond=0)
        a,b=[(start+timedelta(hours=h)).timestamp() for h in span]
        expected=[i for i in range(int(a),int(b),3600) if i+3600>now.timestamp()]
        if [r["at"] for r in rows]!=expected:
            return f"Für {label} sind die Stundenwerte unvollständig."
    if not rows and not daily:
        return f"Für den {label} fehlt eine passende Prognose."
    if kind in {"vent","laundry"}:
        if not rows:
            return f"Für den {label} fehlen Stundenwerte. Die Tagesprognose reicht dafür nicht."
        if kind=="laundry":
            for i,r in enumerate(rows):
                block=rows[i:i+3]
                if (len(block)==3 and block[-1]["at"]-r["at"]==7200 and
                    r["at"]>=now.timestamp() and all(7<=datetime.fromtimestamp(v["at"],now.tzinfo).hour<20
                    and v["rain"]<=20 and v["temp"]>=12 and v["humidity"]<=75 and v["wind"]<=35 for v in block)):
                    return (f"Am {label} dürfte die Wäsche von {stamp(r,now)} bis {stamp(block[-1],now,1)} Uhr "
                            f"draußen gut trocknen. Regenrisiko höchstens {max(v['rain'] for v in block):g} %.")
            return f"Am {label} finde ich kein ausreichend trockenes Dreistundenfenster in den verfügbaren Daten."
        if not indoor:
            return "Für einen Lüftungsvergleich brauche ich frische Temperatur- und Feuchtewerte aus einem eindeutig zugeordneten Raum."
        temp,rh=indoor
        good=[v for v in rows if v["rain"]<=20 and v["wind"]<40 and
              (span or 7<=datetime.fromtimestamp(v["at"],now.tzinfo).hour<22) and
              moisture(v["temp"],v["humidity"])+1<moisture(temp,rh)]
        if not good:
            return "In den verfügbaren Stunden ist kein deutlich trockeneres Lüftungsfenster erkennbar."
        when="jetzt" if good[0]["at"]<=now.timestamp() else f"am {label} ab {stamp(good[0],now)} Uhr"
        return (f"Zum Senken der Raumfeuchte wäre {when} Lüften günstig, "
                f"falls die Innenwerte ähnlich bleiben. Aktuell innen {temp:g} °C und {rh:g} % Luftfeuchte.")
    if not span and not daily:
        return f"Am {label} fehlt eine vollständige Tagesprognose. Bitte grenze die Uhrzeit ein."
    if span:
        lo,hi=min(v["temp"] for v in rows),max(v["temp"] for v in rows)
        rain=max(v["rain"] for v in rows)
    else:
        lo,hi,rain=daily["low"],daily["high"],daily["rain"]
    if kind=="umbrella":
        advice=("Einen Schirm würde ich mitnehmen." if rain>=50 else
                "Ein kleiner Schirm wäre sinnvoll." if rain>=25 else "Den Schirm kannst du wahrscheinlich zu Hause lassen.")
        return f"{advice} Am {label} liegt das Niederschlagsrisiko bei bis zu {rain:g} %."
    return f"Am {label} werden {lo:g} bis {hi:g} °C erwartet, Niederschlagsrisiko bis {rain:g} %."
