"""Fixed speech tests, independent of user commands. Only booleans and timing leave ASR."""
from math import ceil
import re
from statistics import median

MODELS = ("whisper", "nano", "2b")
# Six full anchors, each followed by a short reply. Stations use complete sentences.
PAIRS = (
    ("Wie entsteht ein Regenbogen am Himmel", "Ja", "Ja das ist eine kurze Antwort"),
    ("Welche Farbe hat die Blüte im Garten", "Nein", "Nein die Blüte ist nicht blau"),
    ("Der nächste Satz ist nur eine Probe", "Stopp", "Stopp bitte nichts buchen"),
    ("Auf dem Tisch liegen sieben Bücher", "Nur drei", "Auf dem Tisch liegen nur drei Bücher"),
    ("Heute scheint die Sonne über dem See", "Und morgen", "Und wie sieht es morgen aus"),
    ("Der Zug fährt um fünfzehn Uhr", "Nicht fünfzig", "Ich meinte fünfzehn und nicht fünfzig"),
)
BROWSER = tuple(q for a,b,_ in PAIRS for q in (a,b))
ROOM = tuple(q for a,_,c in PAIRS for q in (a,c))
CASES = BROWSER + ROOM
CRITICAL = {1, 3, 5, 6, 7, 10, 11}
NUMBERS = {"3":"drei", "7":"sieben", "15":"fünfzehn", "50":"fünfzig"}


def same(text, expected):
    def tokens(value):
        return [NUMBERS.get(w,w) for w in re.findall(r"\w+",value.casefold())]
    return tokens(text)==tokens(expected)


def validate(result):
    if not isinstance(result,dict) or "whisper" not in result or not result.keys() <= set(MODELS):
        raise ValueError()
    clean={}
    for name,item in result.items():
        if (not isinstance(item,dict) or set(item)!={"ok","ms"} or type(item["ok"]) is not bool
                or type(item["ms"]) is not int or not 0<=item["ms"]<=60000):
            raise ValueError()
        clean[name]=dict(item)
    return clean


def unpack(session, result):
    if isinstance(result,dict) and set(result)=={"revision","models"}:
        from .adaptive import revision
        current=revision(result["revision"])
        if session.setdefault("revision",current)!=current:
            raise ValueError("Modellwechsel während des Vergleichs")
        result=result["models"]
    return validate(result)


def speed(ms, fastest):
    """Treat small differences as equivalent on the same recording."""
    return 100 if ms-fastest < max(40, ms*.1) else round(100*fastest/ms)


def rating(*, known=None, understood=None, feedback=None, speed, stable):
    # Unobserved factors are neither praise nor a penalty.
    parts = [(35, known), (25, understood), (15, feedback), (15, speed), (10, stable)]
    seen = [(weight, value) for weight, value in parts if value is not None]
    return round(sum(w*v for w,v in seen)/sum(w for w,_ in seen), 2)


def score(rows, room=False):
    if len(rows)!=len(BROWSER):
        raise ValueError()
    stats={}
    for name in MODELS:
        samples=[row.get(name) for row in rows]
        times=sorted(item["ms"] for item in samples if item)
        if not times:
            continue
        hits=sum(bool(item and item["ok"]) for item in samples)
        critical=sum(not samples[i] or not samples[i]["ok"] for i in CRITICAL)
        brief=sum(bool(item and item["ok"]) for item in samples[1::2])
        p95=times[ceil(.95*len(times))-1]
        stats[name]=dict(count=len(times),passed=hits,short=None if room else brief,missed=critical,
                         median=round(median(times)),p95=p95,
                         qualified=len(times)==len(rows) and hits>=10 and not critical and p95<=4000)
    # Only complete, paired evidence can authorize a different decoder.
    ready=[name for name in stats if stats[name]["qualified"]]
    for name in ready:
        s=stats[name]
        pace=median(speed(row[name]["ms"],min(row[k]["ms"] for k in ready)) for row in rows)
        s["score"]=rating(known=100*s["passed"]/len(rows), speed=pace,
                          stable=100*max(1,s["median"])/max(1,s["p95"]))
    def rank(name):
        return stats[name]["passed"],stats[name]["score"],-stats[name]["p95"]
    top=max(map(rank,ready),default=None)
    leaders=[name for name in ready if rank(name)==top]
    return stats,leaders[0] if len(leaders)==1 else ""
