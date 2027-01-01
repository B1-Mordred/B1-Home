"""An ephemeral, project-scoped join over the original stores. Facts retain their provenance."""

import json
import re
import time
from datetime import datetime

from .. import worldlab
from ..delegation import spec
from ..initiative import signals
from ..nodes import catalog as c
from ..partner import coach, twin
from ..personal import ZONE
from ..speakers.profiles import normal

TABLES = ("world_items", "world_events", "world_lessons", "world_stations")
SCHEMA = """
CREATE TABLE IF NOT EXISTS world_stations(id INTEGER PRIMARY KEY,digest TEXT UNIQUE NOT NULL,project TEXT,name TEXT,room TEXT,
 profile TEXT,talk INTEGER,camera INTEGER,minutes INTEGER,epoch INTEGER,shared INTEGER DEFAULT 0,
 display_name TEXT NOT NULL DEFAULT '', settings_revision INTEGER NOT NULL DEFAULT 0,UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS world_items(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,kind TEXT,
 subject TEXT,relation TEXT,value TEXT,room TEXT,origin TEXT,stamp INTEGER,expires INTEGER,descriptor TEXT);
CREATE INDEX IF NOT EXISTS world_scope ON world_items(project,stamp);
CREATE TABLE IF NOT EXISTS world_events(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,stamp INTEGER,body TEXT);
CREATE TABLE IF NOT EXISTS world_lessons(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,name TEXT,
 version INTEGER,recipe TEXT,stamp INTEGER,active INTEGER,UNIQUE(project,name,version));
"""
KINDS = {
    "location": "zuletzt gesehen",
    "link": "Beziehung",
    "decision": "Entscheidung",
    "experience": "Erfahrung",
    "preference": "Vorliebe",
    "checkpoint": "Arbeitsschritt",
    "reference": "Bildreferenz",
}
MODES = {
    "assembly": ("Montage", ["brief", "parts", "drawing", "next", "inspect", "record"]),
    "design": ("Konstruktion", ["drawing", "parts", "brief", "next", "record"]),
    "electronics": ("Elektronik", ["drawing", "measure", "parts", "inspect", "next"]),
    "home": ("Wohnung", ["measure", "brief", "inspect"]),
    "repair": ("Fehlersuche", ["measure", "inspect", "brief", "next", "record"]),
    "day": ("Tagesplanung", ["brief", "next", "record"]),
}
HINTS = {
    "assembly": ("montierung", "montage", "aufbau", "teseek", "adapter", "baue"),
    "electronics": ("schaltung", "platine", "esp32", "esp8266", "elektronik", "gpio", "verdrahtung"),
    "design": ("cad", "modell", "konstruktion", "durchmesser", "zeichnung", "druck", "scad"),
    "repair": ("fehler", "problem", "ausfall", "diagnose", "reparatur"),
    "home": ("wohnung", "beleuchtung", "helligkeit", "lux", "temperatur", "licht", "lüfter"),
    "day": ("termine", "tagesplan", "prioritäten", "kalender", "aufgaben"),
}
RESUME = re.compile(
    r"^(?:jarvis )?(?:(?:lass uns |ich möchte (?:heute (?:abend )?)?)(?:an |mit )?(.{1,100}?) weiterarbeiten|(?:arbeitsplatz|arbeit) (?:für )?(.{1,100}?) vorbereiten)$"
)
WHERE = re.compile(
    r"^(?:jarvis )?wo (?:ist |liegt |habe ich )(?:der |den |die |das |meinen |meine |mein )?([\w ]{1,64}?)(?: hingelegt| abgelegt)?$"
)


LIGHT = re.compile(
    r"((?:jarvis )?(?:halte|regle|stelle) [a-zäöüß ]{1,84}?) "
    r"(?:zwischen ([0-9]{1,4}) und ([0-9]{1,4})|auf ([0-9]{1,4})) lux(?: ein)?",
    re.I,
)


def goal_and_range(text):
    # Parse this closed numeric phrase before the general IBAN detector sees a run of
    # letters, digits and spaces. Keep all free text under the normal content checks.
    if not isinstance(text, str) or len(text) > 200:
        raise ValueError()
    target = LIGHT.fullmatch(text.strip().rstrip(".!?"))
    if not target:
        return spec.clean(text, 200), None
    if target[4]:
        center = c.integer(int(target[4]), 1, 2500)
        low, high = max(1, center - 50), center + 50
    else:
        low = c.integer(int(target[2]), 1, 2500)
        high = c.integer(int(target[3]), low + 10, 3000)
    return spec.clean(f"{target[1]} · {low}–{high} Lux", 200), [low, high]


def intent(text):
    text = normal(text)
    if RESUME.fullmatch(text):
        return ("resume", text.removeprefix("jarvis "))
    if m := WHERE.fullmatch(text):
        return ("where", m[1])
    if m := re.fullmatch(r"(?:jarvis )?lerne (?:den )?ablauf ([\w ]{1,240})", text):
        return ("learn", m[1])
    if LIGHT.fullmatch(text):
        return ("resume", text)
    if text in (
        "arbeitsstand",
        "nächster arbeitsschritt",
        "was mache ich als nächstes",
        "arbeitsplatz anzeigen",
    ):
        return ("next", "")
    return None


def when(t):
    return datetime.fromtimestamp(t, ZONE).strftime("%d.%m.%Y um %H:%M")


def items(db, p, *, reference=False):
    for row in db.execute(
        "SELECT * FROM world_items WHERE project=? AND expires>? ORDER BY id DESC LIMIT 200",
        (p, int(time.time())),
    ):
        r = dict(row)
        descriptor = r.pop("descriptor")
        if reference:
            if descriptor:
                yield dict(r, descriptor=json.loads(descriptor))
        else:
            yield r


def access(d, p, *tools):
    return all(d.policy.manual_limit(p, t) >= 1 for t in tools)


def graph(d, p, *, own_only=False):
    db = d.db
    now = int(time.time())
    edges = []

    def add(subject, relation, value, origin, stamp, confidence, until=0, room=""):
        edges.append(
            dict(
                subject=subject,
                relation=relation,
                value=value,
                origin=origin,
                stamp=stamp,
                confidence=confidence,
                expires=until,
                room=room,
            )
        )

    records = [
        r
        for r in items(db, p)
        if (r["kind"] != "reference" or access(d, p, "vision"))
        and (r["kind"] != "location" or access(d, p, "nodes", "home"))
    ]
    for r in records:
        add(
            r["subject"],
            r["relation"],
            r["value"],
            r["origin"],
            r["stamp"],
            "bestätigt",
            r["expires"],
            r["room"],
        )
    rooms = {}
    devices = []
    if access(d, p, "home", "nodes") and d.nodes.enabled:
        rooms = d.nodes.rooms(p)
        for name, room in rooms.items():
            add(name, "gehört zu", p, "Grundriss", now, "konfiguriert")
            for obj in room["objects"]:
                add(obj["name"], "steht in", name, "Grundriss", now, "konfiguriert", room=name)
        for r in d.nodes.devices(p):
            f = d.nodes.live.get(r["device"])
            age = time.monotonic() - f["stamp"] if f else 1e9
            valid = bool(
                age <= c.FRESH
                and r["state"] == "Bereit"
                and not f["faults"]
                and f["sample"]["version"] == r["active"]
            )
            devices.append(
                dict(
                    device=r["device"],
                    name=r["name"],
                    room=r["room"],
                    parts=r["spec"]["parts"],
                    state=r["state"],
                    valid=valid,
                    maximum=r["spec"]["maximum"],
                    level=d.nodes.level(p, r),
                    warnings=r["stats"]["warn"],
                    versions=[
                        dict(version=m["version"], tested=m["tested"]) for m in d.nodes.releases(r)
                    ]
                    if d.nodes.level(p, r, "firmware") >= 3
                    else [],
                    values=f["sample"]["values"] if valid else {},
                    levels=f["sample"]["levels"] if valid else {},
                    note=r["note"],
                )
            )
            add(
                r["name"],
                "installiert in",
                r["room"],
                "Geräteverwaltung",
                now,
                "konfiguriert",
                room=r["room"],
            )
            if valid:
                for k, v in f["sample"]["values"].items():
                    stamp = now - int(age)
                    add(
                        r["name"],
                        k,
                        f"{v} {c.MEASURES[k][2]}",
                        "Sensor",
                        stamp,
                        "gemessen",
                        stamp + c.FRESH,
                        r["room"],
                    )
    parts = []
    if d.partner.enabled and access(d, p, "partner"):
        rev, rows = twin.read(db, p)
        rows = d.inventory.project_rows(p, rows, own_only=own_only)
        stamp = db.execute(
            "SELECT stamp FROM partner_models WHERE id=? AND project=?", (rev, p)
        ).fetchone()
        for name, v in rows.items():
            parts.append({k: v.get(k, "") for k in ("name", "value", "unit", "stock", "need", "area", "central")})
            add(name, v["area"], v["value"] + " " + v["unit"], "Werkstatt", stamp[0], "bestätigt")
            for linked in twin.links(v):
                add(name, "verbunden mit", linked, "Werkstatt", stamp[0], "bestätigt")
        for r in coach.notes(db, p):
            if r["context"] and r["expires"] > now:
                add(r["topic"], r["kind"], r["value"], "Profil", r["stamp"], "bestätigt", r["expires"])
        for person in d.partner.people(p) if access(d, p, "speakers") else []:
            add(person["name"], "Profil für", p, "Stimmfreigabe", now, "zugeordnet")
    jobs = []
    if d.board.enabled and access(d, p, "delegation", "plan"):
        for r in db.execute("SELECT * FROM mandates WHERE project=? ORDER BY id DESC LIMIT 40", (p,)):
            q = json.loads(r["spec"])
            if r["state"] in spec.CLOSED or q["due"] <= now:
                continue
            remaining = [m for i, m in enumerate(q["milestones"]) if i not in json.loads(r["steps"])]
            jobs.append(
                dict(id=r["id"], title=q["title"], state=r["state"], due=q["due"], next=remaining[:5])
            )
            add(q["title"], "Auftrag in", p, "Kontrollzentrum", r["created"], "gespeichert", q["due"])
            if remaining:
                add(
                    q["title"],
                    "nächster Schritt",
                    remaining[0],
                    "Kontrollzentrum",
                    r["created"],
                    "offen",
                    q["due"],
                )
        for r in db.execute(
            "SELECT * FROM mandate_facts WHERE project=? AND kind<>'Verworfen' ORDER BY id DESC LIMIT 48",
            (p,),
        ):
            add(r["topic"], r["kind"], r["value"], "Projektwissen", r["stamp"], r["kind"])
    activities = []
    if access(d, p, "initiative"):
        for r in db.execute(
            "SELECT kind,created FROM activity WHERE project=? AND created>? ORDER BY id DESC LIMIT 12",
            (p, now - 3600),
        ):
            if r["kind"] not in signals.ACTIVITY:
                continue
            label = signals.ACTIVITY[r["kind"]]
            activities.append(label)
            add(
                p,
                "letzte Tätigkeit",
                label,
                "Aktivitätsprotokoll",
                r["created"],
                "protokolliert",
                r["created"] + 3600,
            )
    docs = []
    if d.policy.manual_limit(p, "files") >= 2 and d.shelf.epoch(p):
        docs = [
            dict(r)
            for r in db.execute(
                "SELECT id,name,state,hash FROM docs WHERE project=? ORDER BY id DESC LIMIT 60", (p,)
            )
        ]
        for r in docs:
            add(p, "enthält", r["name"], "Quellenindex", now, "indexiert")
    tasks = []
    if access(d, p, "calendar", "tasks"):
        for r in db.execute(
            "SELECT * FROM cards WHERE project=? AND done=0 AND kind IN ('task','event') AND (due>=? OR kind='task') ORDER BY due LIMIT 12",
            (p, now),
        ):
            title = json.loads(r["data"]).get("title", "")
            if title:
                tasks.append((when(r["due"]) + " · " if r["due"] else "") + title[:120])
                add(
                    title[:120],
                    "Termin" if r["kind"] == "event" else "Aufgabe",
                    p,
                    "Mein Tag",
                    now,
                    "geplant",
                )
    return dict(
        edges=edges,
        records=records,
        rooms=list(rooms),
        devices=devices,
        parts=parts,
        jobs=jobs,
        docs=docs,
        tasks=tasks,
        activities=activities,
    )


def relevant(value, query):
    terms = {
        w
        for w in normal(query).split()
        if len(w) > 3
        and w
        not in {
            "heute",
            "meiner",
            "einer",
            "bitte",
            "weiterarbeiten",
            "nachher",
            "einen",
            "morgen",
            "möchte",
            "arbeiten",
        }
    }
    return sum(word in normal(value) for word in terms)


def context(g, p, goal, room="", mode="auto"):
    # Activity is an explicit hypothesis, never authority to run a task.
    scores = {k: 0 for k in MODES}
    evidence = []
    sources = [(goal, 5, "Wunsch"), (p, 2, "Projekt")]
    sources.extend((job["title"], 2, "Auftrag") for job in g["jobs"][:3])
    sources.extend(
        (r["value"], 1, "Arbeitsschritt") for r in g["records"][:4] if r["kind"] == "checkpoint"
    )
    if any(v["valid"] and v["room"] == room and v["values"].get("motion") == 1 for v in g["devices"]):
        evidence.append("Bewegung im ausgewählten Raum")
    if any(v["state"] == "Pausiert" and v["room"] == room for v in g["devices"]):
        scores["repair"] += 1
        evidence.append("Gerät pausiert")
    if g["tasks"]:
        scores["day"] += 1
    sources.extend((label, 1, "Aktivität") for label in g.get("activities", [])[:2])
    if room:
        recent = [r for r in g["records"] if r["room"] == room and r["stamp"] > time.time() - 7200]
        sources.extend((r["subject"], 1, "Raum") for r in recent[:3])
    for text, weight, origin in sources:
        for k, words in HINTS.items():
            matches = [w for w in words if w in text.casefold()]
            if matches:
                scores[k] += weight
                evidence.append(origin + " · " + matches[0])
    order = sorted(scores, key=lambda k: -scores[k])
    picked = order[0] if mode == "auto" else mode
    if picked not in MODES:
        raise ValueError()
    return dict(
        mode=picked,
        title=MODES[picked][0],
        unclear=mode == "auto" and scores[order[0]] == scores[order[1]],
        reasons=list(dict.fromkeys(evidence))[:6],
        explicit=mode != "auto",
    )


def plan(g, p, goal, room="", mode="auto", cards=None):
    if room and room not in g["rooms"]:
        raise ValueError()
    ctx = context(g, p, goal, room, mode)
    keys = list(cards or MODES[ctx["mode"]][1])
    if (
        not cards
        and room
        and ctx["mode"] in ("assembly", "design")
        and any(d["room"] == room for d in g["devices"])
    ):
        keys.insert(1, "measure")
    priority = lambda r: -relevant(r["title"], goal)
    jobs = sorted(g["jobs"], key=priority)
    docs = sorted(g["docs"], key=lambda x: -relevant(x["name"], goal))
    entries = [r for r in g["records"] if not room or not r["room"] or r["room"] == room]
    brief = [
        r["subject"] + " · " + r["value"]
        for r in entries
        if r["kind"] in ("checkpoint", "decision", "experience", "preference")
    ][:4]
    brief += [r["title"] + " · " + r["state"] for r in jobs[:4]]
    brief += [
        r["subject"] + " · " + r["value"]
        for r in g["edges"]
        if r["origin"] in ("Profil", "Projektwissen")
    ][:4]
    parts = [
        f"{v['name']} · Inventar nicht verfügbar" if v["stock"] is None else
        f"{v['name']} · Bestand {v['stock']} / Bedarf {v['need']}"
        + (" · fehlt" if v["stock"] < v["need"] else "")
        for v in g["parts"]
        if v["stock"] or v["need"] or v.get("central")
    ]
    parts.extend(r["subject"] + " · " + r["value"] for r in entries if r["kind"] in ("link", "location"))
    drawing = [v["name"] + " · " + v["value"] + " " + v["unit"] for v in g["parts"][:6]]
    drawing.extend(v["name"] for v in docs[:6])
    notes = [
        r["subject"] + " · " + r["value"] + " · " + when(r["stamp"])
        for r in entries
        if r["kind"] in ("location", "reference")
    ]
    sensors = [
        v["name"]
        + " · "
        + (" / ".join(f"{n} {x} {c.MEASURES[n][2]}" for n, x in v["values"].items()) or v["state"])
        for v in g["devices"]
        if not room or room == v["room"]
    ]
    upcoming = [job["title"] + " · " + s for job in jobs for s in job["next"]]
    step_tools = [["delegation"]] * len(upcoming)
    if ctx["mode"] == "day":
        upcoming = g["tasks"] + upcoming
        step_tools = [["tasks", "calendar"]] * len(g["tasks"]) + step_tools
    leader = next((job for job in jobs if job["next"] and job["state"] != "Läuft"), None)
    if (
        ctx["mode"] == "day"
        or not leader
        or not upcoming
        or upcoming[0] != leader["title"] + " · " + leader["next"][0]
    ):
        leader = None
    if not upcoming:
        for v in g["parts"]:
            if v["stock"] is not None and v["need"] > v["stock"]:
                upcoming.append("Material prüfen · " + v["name"])
                step_tools.append(["partner", "inventory"] if v.get("central") else ["partner"])
    if not upcoming:
        upcoming += [
            "Offener Punkt · " + r["value"]
            for r in g["edges"]
            if r["relation"] == "Offen" and r["origin"] == "Projektwissen"
        ]
        step_tools = [["delegation"]] * len(upcoming)
    phases = worldlab.evaluate(
        keys,
        dict(
            brief=brief,
            parts=parts,
            drawing=drawing,
            inspect=notes,
            measure=sensors,
            next=upcoming,
            record=["Ergebnis bestätigen und nächsten Schritt festhalten"],
        ),
    )
    return dict(
        goal=goal,
        room=room,
        context=ctx,
        phases=phases,
        docs=docs[:6],
        next=upcoming[:4],
        step_tools=step_tools[:4],
        job=leader["id"] if leader else 0,
        missing=[s["title"] for s in phases if s["missing"]],
        issues=[s for s in parts if " · fehlt" in s],
    )


def diagnostic(d, p, g):
    rows = []
    for name, value in signals.service_state(d.front).items():
        if not value:
            rows.append(
                signals.LABELS[name]
                + " · "
                + {
                    "fast": "Nur Arbeitsansicht verfügbar",
                    "quality": "Regelbasierten Plan verwenden",
                    "voice": "Texteingabe verwenden",
                    "hermes": "Lokale Aufgaben einzeln öffnen",
                }[name]
            )
    free = signals.free_space(d.files.root)
    if free is not None and free < 1024:
        rows.append(f"Projektlaufwerk · nur {free} MiB frei")
    if hasattr(d.front, "governor"):
        load = d.front.governor.view()
        if load.get("priority") in ("Akku", "Last", "Sprache"):
            rows.append("Auslastung · " + load["priority"] + " hat Vorrang")
    if d.nodes.enabled and not d.nodes.online:
        rows.append("Keine MQTT-Verbindung · Broker und Netz prüfen")
    for v in g["devices"]:
        rows.extend(v["name"] + " · " + warning for warning in v["warnings"])
        if not v["valid"]:
            rows.append(v["name"] + " · " + (v["note"] or v["state"]))
    return rows[:16]
