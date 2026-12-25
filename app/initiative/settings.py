"""JARVIS 5.0. All unattended actions are closed choices. No model or text can add one."""

import json
import re
from datetime import datetime

from .. import authority, memory, personal as pe, workspace

DAY = 86400
CAP = {"notice": 2, "task": 3, "focus": 4, "sequence": 4}
EFFECT = {
    "notice": "Hinweis",
    "task": "Lokale Aufgabe",
    "focus": "Freie Fokuszeit buchen",
    "sequence": "Aufgabenfolge nach Erledigung fortsetzen",
}
ROUTINES = {
    "morning": "Morgenüberblick",
    "work": "Arbeitsbeginn",
    "evening": "Tagesabschluss",
    "risks": "Fristen prüfen",
    "meeting": "Nächsten Termin vorbereiten",
    "reports": "Auftragsergebnisse prüfen",
    "custom": "Eigene Erinnerung",
}
DAYS = {"daily": range(7), "workdays": range(5), "weekend": range(5, 7)}
TONE = {
    "direct": "Antworte sachlich und direkt.",
    "warm": "Antworte freundlich und zugewandt.",
    "formal": "Verwende eine formelle Anrede.",
}
DETAIL = {
    "short": "Fasse dich besonders kurz.",
    "standard": "Nenne das Wichtigste zuerst.",
    "full": "Erkläre bei Bedarf die wesentlichen Schritte.",
}
DEFAULT = dict(
    cap=2,
    simulate=True,
    agenda=False,
    health=False,
    jobs=False,
    learn=False,
    quietFrom=22,
    quietTo=7,
    limit=4,
    gap=30,
    timer=0,
    tone="direct",
    detail="standard",
    humor=False,
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS initiative(
 project TEXT PRIMARY KEY, active INTEGER, epoch INTEGER, config TEXT, snooze INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS initiative_rules(
 id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, kind TEXT, data TEXT, step INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS initiative_scope ON initiative_rules(project,kind);
CREATE TABLE IF NOT EXISTS initiative_log(
 id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, stamp INTEGER, token TEXT, family TEXT,
 simulation INTEGER, level INTEGER, payload TEXT, outcome TEXT, vote INTEGER DEFAULT 0,
 UNIQUE(project,token,simulation));
CREATE INDEX IF NOT EXISTS initiative_recent ON initiative_log(project,stamp);
CREATE TABLE IF NOT EXISTS initiative_used(
 project TEXT, rule INTEGER, step INTEGER, PRIMARY KEY(project,rule,step));
CREATE TRIGGER IF NOT EXISTS initiative_remove AFTER DELETE ON initiative_rules BEGIN
 DELETE FROM initiative_used WHERE project=old.project AND rule=old.id; END;
CREATE TABLE IF NOT EXISTS initiative_habits(
 project TEXT, kind TEXT, day TEXT, hour INTEGER, stamp INTEGER, PRIMARY KEY(project,kind,day));
CREATE TABLE IF NOT EXISTS initiative_meter(project TEXT,hour INTEGER,mib INTEGER,
 PRIMARY KEY(project,hour));
CREATE TABLE IF NOT EXISTS initiative_voice(
 project TEXT, person TEXT, data TEXT, PRIMARY KEY(project,person));
"""
TABLES = (
    "initiative",
    "initiative_rules",
    "initiative_log",
    "initiative_habits",
    "initiative_used",
    "initiative_meter",
    "initiative_voice",
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def label(s, size=90):
    v = memory.safe(s, size)
    if not v:
        raise ValueError()
    return v


def fields(obj, allowed):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError()
    return obj


def style(q):
    if q["tone"] not in TONE or q["detail"] not in DETAIL or type(q["humor"]) is not bool:
        raise ValueError()
    return dict(tone=q["tone"], detail=q["detail"], humor=q["humor"])


def prompt(q):
    return " ".join(
        (
            TONE[q["tone"]],
            DETAIL[q["detail"]],
            "Dezenter Humor nur bei unkritischen Themen." if q["humor"] else "Keine Scherze.",
        )
    )


def configure(data):
    q = {**DEFAULT, **fields(data, DEFAULT)}
    style(q)
    for k in ("simulate", "agenda", "health", "jobs", "learn"):
        if type(q[k]) is not bool:
            raise ValueError()
    pe.integer(q["cap"], 2, 4)
    pe.integer(q["limit"], 1, 12)
    pe.integer(q["gap"], 5, 720)
    for k in ("quietFrom", "quietTo"):
        pe.integer(q[k], 0, 23)
    if pe.integer(q["timer"]) and (not q["health"] or q["cap"] < 4):
        raise ValueError()
    return q


def voice(data):
    fields(data, ("cap", "tone", "detail", "humor", "hints"))
    q = style(data)
    if type(data["hints"]) is not bool:
        raise ValueError()
    return dict(q, cap=authority.level(data["cap"]), hints=data["hints"])


def rule(kind, data, now):
    if kind not in ("goal", "routine"):
        raise ValueError()
    effect = data.get("effect", "notice")
    cap = authority.level(data.get("cap", 2))
    if effect not in CAP or cap < CAP[effect]:
        raise ValueError()
    q = dict(title=label(data["title"]), effect=effect, cap=cap)
    if kind == "goal":
        fields(data, (*q, "due", "steps", "minutes", "file"))
        due = data["due"]
        if isinstance(due, str):
            due = pe.wall(datetime.strptime(due, "%Y-%m-%dT%H:%M"))
        pe.integer(due, now + 60, now + 366 * DAY)
        steps = data["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 16:
            raise ValueError()
        file = pe.clean(data.get("file", ""), 240, True)
        if file:
            if workspace.check(file) in workspace.ARTIFACTS:
                raise ValueError()
        return dict(
            q,
            steps=[label(s, 100) for s in steps],
            due=due,
            file=file,
            minutes=pe.integer(data.get("minutes", 30), 5, 480),
        )
    fields(data, (*q, "template", "days", "clock", "device"))
    device = pe.clean(data.get("device", ""), 31, True)
    if device and (cap != 4 or effect != "notice" or not re.fullmatch("[a-z][a-z0-9_-]*", device)):
        raise ValueError()
    clock = pe.clean(data["clock"], 5)
    if (
        not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock)
        or data["days"] not in DAYS
        or data["template"] not in ROUTINES
        or effect in ("focus", "sequence")
    ):
        raise ValueError()
    return dict(q, clock=clock, template=data["template"], days=data["days"], device=device)


def tools(kind, q):
    need = {"initiative", "rules", "calendar"}
    if kind == "goal" or q.get("template") not in ("custom", "reports") or q["effect"] == "task":
        need.add("tasks")
    if q.get("file"):
        need.add("files")
    if q.get("template") == "reports":
        need.add("plan")
    if q.get("device"):
        need.update(("cameras", "vision", "speakers"))
    return sorted(need)


def config_tools(q):
    need = {"initiative", "rules", "calendar"}
    if q["agenda"]:
        need.add("tasks")
    if q["jobs"] or q["timer"]:
        need.add("plan")
    if q["health"]:
        need.add("desktop")
    if q["learn"]:
        need.add("memory")
    return sorted(need)


def describe(q):
    topics = [
        name
        for key, name in (
            ("agenda", "Fristen und Termine"),
            ("health", "Systemzustand"),
            ("jobs", "Auftragsprüfung"),
            ("learn", "Nutzungsmuster und Rückmeldungen"),
        )
        if q[key]
    ]
    return "\n".join(
        [
            "Simulation. Keine Zustellung oder Ausführung."
            if q["simulate"]
            else "Aktivbetrieb mit allen unten genannten Regeln und Zielen.",
            "Projektweit bis zum Widerruf, auch nach Abmeldung oder Neustart. Keine Geräteaktivierung.",
            f"Stufe {q['cap']} · Ruhezeit {q['quietFrom']} bis {q['quietTo']} Uhr",
            f"Bis zu {q['limit']} Entscheidungen pro Tag mit mindestens {q['gap']} Minuten Abstand.",
            "Termine unterbrechen die Zustellung. " + ", ".join(topics),
            prompt(q),
            f"Bei Systemengpass die Analyseregel #{q['timer']} pausieren." if q["timer"] else "",
        ]
    )


def describe_rule(kind, q):
    parts = [q["title"], f"Stufe {q['cap']} · {EFFECT[q['effect']]}"]
    if kind == "goal":
        parts += ["Ziel bis " + pe.stamp(q["due"]), f"{q['minutes']} Minuten je Schritt", *q["steps"]]
        if q["file"]:
            parts.append("Im freigegebenen Index erwartet · " + q["file"])
    else:
        days = {"daily": "täglich", "workdays": "Mo bis Fr", "weekend": "Sa und So"}
        parts.append(f"{ROUTINES[q['template']]} · {days[q['days']]} um {q['clock']} Uhr")
        if q["device"]:
            parts.append("Nur bei Einzelbelegung und freigegebenem Raumsignal · " + q["device"])
    return "\n".join(parts)
