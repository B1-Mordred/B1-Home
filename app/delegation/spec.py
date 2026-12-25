"""Closed policy and consent contract for delegated work. Text is never a capability."""

from datetime import datetime
import json
import re
from .. import authority, personal as pe, pixels, workspace, shelf

DAY = 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS mandates(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,spec TEXT NOT NULL,epoch INTEGER,
 state TEXT,rev INTEGER DEFAULT 1,created INTEGER,used INTEGER DEFAULT 0,failures INTEGER DEFAULT 0,
 after INTEGER DEFAULT 0,seen TEXT DEFAULT '',last TEXT DEFAULT '',steps TEXT DEFAULT '[]');
CREATE INDEX IF NOT EXISTS mandates_scope ON mandates(project,state);
CREATE TABLE IF NOT EXISTS mandate_runs(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,job INTEGER,stamp INTEGER,status TEXT,
 report TEXT,hashes TEXT,files TEXT,actions INTEGER,token TEXT,UNIQUE(project,job,token));
CREATE INDEX IF NOT EXISTS mandate_result ON mandate_runs(project,job);
CREATE TABLE IF NOT EXISTS mandate_log(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,job INTEGER,stamp INTEGER,detail TEXT);
CREATE TABLE IF NOT EXISTS mandate_lessons(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,name TEXT,spec TEXT,sample TEXT,stamp INTEGER,
 UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS mandate_facts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,topic TEXT,value TEXT,kind TEXT,
 reason TEXT,source TEXT,sha TEXT,location TEXT,links TEXT,stamp INTEGER);
"""
TABLES = ("mandates", "mandate_runs", "mandate_log", "mandate_lessons", "mandate_facts")
TRIGGERS = {
    "once": "Einmal",
    "change": "Erstprüfung und bei geänderten Quellen",
    "daily": "Täglich",
    "meeting": "Vor einem Termin",
    "service": "Bei einem Dienstausfall",
    "object": "Bei bestätigter Objektsichtung",
}
KINDS = {
    "routine": "Gelernter Arbeitsablauf",
    "report": "Prüfbericht",
    "compare": "Quellenvergleich mit XLSX",
    "sheet": "Gelernte Tabellenauswertung",
    "cad": "CAD-Variante mit STEP und Stückliste",
    "tests": "Isolierte Python-Tests",
}
FACTS = ("Bestätigt", "Annahme", "Entscheidung", "Verworfen", "Offen")
DEFAULTS = dict(
    cap=2,
    trigger="once",
    kind="report",
    paths=[],
    start=0,
    limit=1,
    seconds=60,
    cpu=80,
    gpu=85,
    ram=4096,
    reserve=2048,
    output=8,
    fromHour=0,
    toHour=0,
    restart=False,
    quiet=False,
    lesson=0,
    version=0,
    parameter="",
    device="",
    target="",
    alternatives=[],
    priority="balanced",
    changes=[],
    milestones=[],
    goal=0,
)
PRIORITIES = {
    "balanced": (1, 1, 1, 1),
    "time": (1, 3, 1, 1),
    "cost": (3, 1, 1, 1),
    "safe": (1, 1, 3, 1),
    "benefit": (1, 1, 1, 3),
}
ACTIVE = ("Bereit", "Wartet", "Läuft")
CLOSED = ("Abgebrochen", "Übernommen", "Abgelaufen", "Erledigt")


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) - set(keys):
        raise ValueError()
    return obj


def clean(value, n=160, blank=False):
    v = pe.clean(value, n, blank)
    if shelf.SENSITIVE.search(v) or pixels.SECRET.search(v) or pixels.INSTRUCTION.search(v):
        raise ValueError()
    return v


def lines(rows, n=12, length=120):
    if not isinstance(rows, list) or len(rows) > n:
        raise ValueError()
    result = [clean(r, length) for r in rows]
    if len(set(result)) != len(result):
        raise ValueError()
    return result


def path(v):
    ext = workspace.check(v)
    if v.casefold().startswith(("ergebnisse/", "notiz/")) or ext not in workspace.TEXT | {
        ".pdf",
        ".docx",
        ".xlsx",
        ".pptx",
        ".fcstd",
        ".scad",
    }:
        raise ValueError()
    return v


def stamp(value):
    if isinstance(value, str):
        return pe.wall(datetime.strptime(value, "%Y-%m-%dT%H:%M"))
    return pe.integer(value)


def variants(rows):
    if not isinstance(rows, list) or not 2 <= len(rows) <= 8:
        raise ValueError()
    out = []
    for row in rows:
        fields(row, ("name", "cost", "hours", "risk", "benefit"))
        out.append(
            dict(
                name=clean(row["name"], 64),
                cost=pe.integer(row["cost"], 0, 10**8),
                hours=pe.integer(row["hours"], 0, 100000),
                risk=pe.integer(row["risk"], 1, 10),
                benefit=pe.integer(row["benefit"], 1, 10),
            )
        )
    if len({r["name"].casefold() for r in out}) != len(out):
        raise ValueError()
    return out


def cost(q):
    # A report and every extra artifact, isolation job or CAD generation consume an action.
    if q["kind"] == "routine":
        return q.get("units", 2)
    return {"report": 1, "compare": 2, "sheet": 2, "tests": 2, "cad": 4}[q["kind"]]


def parse(data, now):
    q = {**DEFAULTS, **fields(data, (*DEFAULTS, "title", "criteria", "due"))}
    q["title"] = clean(q["title"], 240)
    q["criteria"] = lines(q["criteria"])
    q["milestones"] = lines(q["milestones"])
    q["paths"] = [path(s) for s in lines(q["paths"], 8, 225)]
    cap = authority.level(q["cap"])
    t, k = q["trigger"], q["kind"]
    if not cap or k not in KINDS or t not in TRIGGERS or not q["criteria"]:
        raise ValueError()
    q["start"], q["due"] = stamp(q["start"]), stamp(q["due"])
    if not now + 20 < q["due"] <= now + 366 * DAY or q["start"] >= q["due"]:
        raise ValueError()
    for name, lo, hi in (
        ("limit", 1, 100),
        ("seconds", 5, 180),
        ("cpu", 10, 95),
        ("gpu", 10, 95),
        ("ram", 1024, 131072),
        ("reserve", 1024, 524288),
        ("output", 1, 24),
        ("fromHour", 0, 23),
        ("toHour", 0, 23),
        ("goal", 0, 10**9),
    ):
        pe.integer(q[name], lo, hi)
    if type(q["restart"]) != bool or type(q["quiet"]) != bool or q["priority"] not in PRIORITIES:
        raise ValueError()
    if cap < 4 and (t != "once" or q["restart"] or k == "cad"):
        raise ValueError()
    if cap < 3 and (k == "tests" or q["start"] > now):
        raise ValueError()
    if k == "tests" and (t != "once" or q["restart"]):
        raise ValueError()
    if q["limit"] < cost(q):
        raise ValueError()
    if k == "routine":
        pe.integer(q["version"], 1)
        q["parameter"] = clean(q["parameter"], 180, True)
        if q["criteria"] != ["Funktionsprüfung"]:
            raise ValueError()
    elif pe.integer(q["version"]) or q["parameter"] != "":
        raise ValueError()
    if t == "change" and not q["paths"] and k != "routine":
        raise ValueError()
    if t == "object":
        q["device"] = clean(q["device"], 31)
        q["target"] = clean(q["target"], 60)
        if not re.fullmatch("[a-z][a-z0-9_-]*", q["device"]):
            raise ValueError()
    elif q["device"] != "" or q["target"] != "":
        raise ValueError()
    if q["alternatives"] != []:
        q["alternatives"] = variants(q["alternatives"])
    if k == "compare" and len(q["paths"]) < 2:
        raise ValueError()
    if k != "cad" and any(workspace.check(n) in workspace.ARTIFACTS for n in q["paths"]):
        raise ValueError()
    if k == "tests" and (
        not any(re.fullmatch(r"(?:\w+/)*test_\w+\.py", x) for x in q["paths"])
        or any(not x.endswith((".py", ".json", ".txt")) for x in q["paths"])
    ):
        raise ValueError()
    if k == "cad":
        if len(q["paths"]) != 1 or workspace.check(q["paths"][0]) not in (".json", ".fcstd", ".scad"):
            raise ValueError()
        if not isinstance(q["changes"], list) or len(q["changes"]) > 6:
            raise ValueError()
        for change in q["changes"]:
            fields(change, ("part", "field", "value"))
            pe.integer(change["part"], 1, 32)
            if (
                change["field"] not in ("x", "y", "z", "diameter", "height")
                or type(change["value"]) not in (int, float)
                or not 0.1 <= change["value"] <= 2000
            ):
                raise ValueError()
    elif q["changes"] != []:
        raise ValueError()
    if k == "sheet":
        pe.integer(q["lesson"], 1)
        if len(q["paths"]) != 1 or workspace.check(q["paths"][0]) != ".xlsx":
            raise ValueError()
    elif pe.integer(q["lesson"]):
        raise ValueError()
    return q


def tools(q):
    keys = {"delegation", "plan", "memory"}
    if q["cap"] >= 3 or q["paths"]:
        keys.add("files")
    if q["cap"] >= 3:
        keys.add("rules")
    if q["goal"]:
        keys.add("initiative")
    if q["kind"] in ("compare", "sheet", "cad"):
        keys.add("office")
    if q["kind"] == "cad":
        keys.add("cad")
    if q["kind"] == "routine":
        keys.update(("partner", "practice", *q["tools"]))
    if q["kind"] == "tests":
        keys.add("python")
    if q["trigger"] == "meeting":
        keys.add("calendar")
    if q["trigger"] == "service":
        keys.add("desktop")
    if q["trigger"] == "object":
        keys.update(("cameras", "vision"))
    return sorted(keys)


def description(q):
    return "\n".join(
        [
            q["title"],
            KINDS[q["kind"]] + " · " + TRIGGERS[q["trigger"]] + " · Stufe " + str(q["cap"]),
            ("Beginn " + pe.stamp(q["start"]) if q["start"] else "Ab Freigabe")
            + " · Ende "
            + pe.stamp(q["due"]),
            "Nach Neustart weiterarbeiten" if q["restart"] else "Nach Neustart pausieren",
            "Nur bei Problemen melden" if q["quiet"] else "Ergebnisse im Kontrollzentrum melden",
            "Quellen · " + (", ".join(q["paths"]) or "Projektwissen und manuelle Schritte"),
            "Erfolgskriterien · " + " / ".join(q["criteria"]),
            "Schritte · " + " → ".join(q["milestones"]),
            "Berechtigungen · " + ", ".join(tools(q)),
            f"Maximal {q['limit']} Aktionen insgesamt · {cost(q)} je Lauf · {q['seconds']} s je Lauf",
            f"CPU bis {q['cpu']} % · GPU bis {q['gpu']} % · mindestens {q['ram']} MiB RAM und {q['reserve']} MiB Speicher frei",
            f"Ausgabe bis {q['output']} MiB je Lauf · Zeitfenster {q['fromHour']} bis {q['toHour']} Uhr (gleich = ganztags)",
            "Details · "
            + dump(
                {
                    k: q[k]
                    for k in (
                        "device",
                        "target",
                        "goal",
                        "alternatives",
                        "priority",
                        "changes",
                        "lesson",
                        "version",
                        "parameter",
                        "routineName",
                    )
                    if q.get(k)
                }
            ),
            "Nur Bericht zur Prüfung."
            if q["cap"] <= 2
            else "Neue Dateien unter Ergebnisse. Originale bleiben erhalten.",
        ]
    )
