"""Deterministic, local evidence collection. Reading a signal never starts a tool."""

from dataclasses import dataclass, asdict
from datetime import datetime
import shutil
import time

from .. import calendar12 as cal, dayplan, personal as pe
from ..cameras import situations
from .settings import DAY, DAYS, ROUTINES, tools

WATCH = {
    "summary": "morning",
    "dayPlan": "work",
    "risks": "risks",
    "meeting": "meeting",
    "reviewResult": "reports",
    "office": "custom",
    "comparison": "custom",
    "flow": "custom",
}
ACTIVITY = {
    "summary": "Tagesüberblick",
    "dayPlan": "Tagesplanung",
    "risks": "Fristenprüfung",
    "meeting": "Terminvorbereitung",
    "reviewResult": "Ergebnisprüfung",
    "office": "Office-Bericht",
    "comparison": "Quellenwerte mit XLSX-Ausgabe vergleichen",
    "flow": "Arbeitsablauf",
}
FAMILY = {
    "risk": "Arbeitszeit und Frist",
    "meeting": "Bevorstehender Termin",
    "habit": "Wiederkehrende Nutzung",
    "health": "Systemzustand",
    "goal": "Nächster Zielschritt",
    "routine": "Persönliche Routine",
    "review": "Auftragsprüfung",
}
LABELS = {"fast": "Kurzchat", "voice": "Sprache", "hermes": "Agent", "quality": "Analyse"}


@dataclass
class Proposal:
    token: str
    family: str
    title: str
    reason: str
    score: int
    effect: str = "notice"
    rule: int = 0
    card: dict | None = None
    suggestion: dict | None = None
    comparison: bool = False
    target: str = ""
    timer: int = 0
    advance: int | None = None
    meeting: int = 0
    due: int = 0

    def public(self):
        return {k: v for k, v in asdict(self).items() if k != "token"}


def local(stamp):
    return datetime.fromtimestamp(stamp, pe.ZONE)


def silence(q, now):
    return situations.quiet((q["quietFrom"], q["quietTo"]), local(now).hour)


def calendar_events(db, p, now):
    rows = db.execute("SELECT * FROM cards WHERE project=? AND kind='event' AND done=0 LIMIT 500", (p,))
    return cal.events([pe.unpack(r) for r in rows], now, now + 60)


def service_state(front):
    cache = getattr(front, "cache", (0, {}))
    if cache[0] + 60 < time.monotonic():
        return {}
    return {k: v for k, v in cache[1].items() if k in LABELS and type(v) is bool}


def free_space(root):
    try:
        return shutil.disk_usage(root).free // (1024 * 1024)
    except OSError:
        return None


def trend(samples):
    """Estimate time to 1 GiB reserve from a sustained drop over six or more hours."""
    if len(samples) < 4:
        return None
    first, last = samples[0], samples[-1]
    elapsed = last[0] - first[0]
    drop = first[1] - last[1]
    if (
        elapsed < 6
        or drop < 128
        or last[1] <= 1024
        or sum(a[1] > b[1] for a, b in zip(samples, samples[1:], strict=False)) < 3
    ):
        return None
    return max(1, round((last[1] - 1024) * elapsed / drop))


def repeated(db, p, now):
    groups = db.execute(
        """SELECT kind,hour,count(*) AS total FROM initiative_habits
        WHERE project=? AND stamp BETWEEN ? AND ? GROUP BY kind,hour HAVING count(*)>=3
        ORDER BY total DESC,kind,hour LIMIT 8""",
        (p, now - 28 * DAY, now),
    )
    for k, hour, n in groups:
        template = WATCH[k]
        clock = f"{hour:02d}:00"
        yield Proposal(
            f"habit/{k}/{hour}/{now // (7 * DAY)}",
            "habit",
            ACTIVITY[k],
            f"An {n} verschiedenen Tagen in vier Wochen um {hour} Uhr verwendet. "
            + (
                "Ich kann den Vergleich als Auftrag vorbereiten."
                if k == "comparison"
                else "Eine Routine könnte daran erinnern."
            ),
            32,
            comparison=k == "comparison",
            suggestion=dict(
                title=ACTIVITY[k],
                template=template,
                clock=clock,
                days="daily",
                device="",
                cap=2,
                effect="notice",
            ),
        )


def routine_time(q, now):
    dt = local(now)
    if dt.weekday() not in DAYS[q["days"]]:
        return False
    hour, minute = map(int, q["clock"].split(":"))
    try:
        start = pe.wall(dt.replace(tzinfo=None, hour=hour, minute=minute, second=0, microsecond=0))
    except ValueError:
        return False
    return 0 <= now - start < 3600


class Context:
    def __init__(self, engine, p, cfg, now, level=2):
        self.engine, self.p, self.cfg, self.now = engine, p, cfg, now
        self.d = engine.d
        self.db = self.d.db
        self.day = local(now).date().isoformat()
        self.level = level
        self.rows = []
        self.events = []
        self.tasks = []
        self.risks = []
        self.work = None
        self.load = self.d.front.governor.view() if hasattr(self.d.front, "governor") else {}
        self.space = None
        self.forecast = None
        self.services = {}

    def prepare(self, rules):
        manage = self.cfg["agenda"] or any("tasks" in tools(k, q) for _, k, q, _ in rules)
        kinds = ("event", "task", "decision") if manage else ("event",)
        # No letters, contacts, message bodies, transcripts or recordings in the evidence.
        sql = (
            "SELECT * FROM cards WHERE project=? AND kind IN ("
            + ",".join("?" * len(kinds))
            + ") LIMIT 500"
        )
        for row in self.db.execute(sql, (self.p, *kinds)):
            item = pe.unpack(row)
            for k in ("body", "contact", "place"):
                item.pop(k, None)
            self.rows.append(item)
        self.events = cal.events(self.rows, self.now, self.now + DAY)
        if manage:
            self.work = dayplan.settings(self.db, self.p)
            self.tasks = pe.ordered(
                [c for c in self.rows if c["kind"] != "event" and not c["done"]], self.now
            )
            _, self.risks, _ = dayplan.workload(self.rows, self.now, self.work, 8)
        if self.cfg["health"]:
            self.space = free_space(self.d.files.root)
            self.services = service_state(self.d.front)
            hour = self.now // 3600
            samples = self.db.execute(
                """SELECT hour,mib FROM initiative_meter WHERE project=?
                AND hour>=? AND hour<? ORDER BY hour""",
                (self.p, hour - 72, hour),
            ).fetchall()
            if self.space is not None:
                self.forecast = trend([*samples, (hour, self.space)])

    def blocked(self, snooze):
        if snooze > self.now:
            return "Manuelle Pause bis " + pe.stamp(snooze)
        if silence(self.cfg, self.now):
            return "Ruhezeit"
        if any(e["due"] <= self.now < e["end"] and not e.get("allDay") for e in self.events):
            return "Laufender Termin"
        if self.load.get("priority") == "Sprache" or getattr(
            getattr(self.d.front, "speakers", None), "busy", False
        ):
            return "Sprachgespräch"
        if self.load.get("priority") in ("Akku", "Last"):
            return "Energie- oder Lastgrenze"
        return ""

    def system(self):
        severe = []
        if self.space is not None and self.space < 2048:
            severe.append(f"Nur {self.space} MiB frei im Arbeitsbereich")
        elif self.forecast and self.forecast <= 7 * 24:
            yield Proposal(
                "disk-trend/" + self.day,
                "health",
                "Speicherbedarf prüfen",
                f"Bei gleichem Verbrauch bleiben in etwa {self.forecast} Stunden nur noch 1 GiB frei. "
                "Schätzung aus lokalen Stundenwerten.",
                76,
            )
        missing = [
            LABELS[k] for k, v in self.services.items() if not v and k in self.engine.failed_twice
        ]
        if missing:
            severe.append("Bei zwei Statusabfragen nicht verfügbar · " + ", ".join(sorted(missing)))
        if severe:
            timer = self.cfg["timer"]
            if timer and self.engine.timer(self.p, timer) is None:
                timer = 0
            yield Proposal(
                "health/" + self.day,
                "health",
                "Systemprüfung",
                ". ".join(severe),
                99,
                "pause" if timer else "notice",
                timer=timer,
            )

    def reports(self):
        return self.db.execute(
            """SELECT id,status,review FROM plans WHERE project=? AND created>=?
            AND status NOT IN ('Wartet','Läuft','Abgebrochen') ORDER BY id DESC LIMIT 12""",
            (self.p, self.now - 7 * DAY),
        ).fetchall()

    def schedule(self):
        for r in self.risks[:4]:
            yield Proposal(
                f"risk/{r['id']}/{r['rev']}/{self.day}",
                "risk",
                r["title"][:120],
                dayplan.risk_text(r),
                91 if r["due"] <= self.now else 80,
            )
        for event in self.events:
            if self.now < event["due"] <= self.now + DAY:
                linked = sum(x["parent"] == event["id"] for x in self.tasks)
                yield Proposal(
                    f"meeting/{event['id']}/{event['due']}",
                    "meeting",
                    "Termin vorbereiten",
                    f"Termin #{event['id']} beginnt am {local(event['due']):%d.%m. um %H:%M} Uhr. "
                    f"{linked} verknüpfte Punkte sind noch offen.",
                    73 if event["due"] <= self.now + 3600 else 57,
                    meeting=event["id"],
                    due=event["due"],
                )
                break

    def digest(self, template):
        next_event = next((e for e in self.events if e["due"] > self.now), None)
        meeting = (
            f"Nächster Termin #{next_event['id']} um {local(next_event['due']):%H:%M} Uhr."
            if next_event
            else "Kein weiterer Termin in den nächsten 24 Stunden."
        )
        pending = (
            f"{len(self.tasks)} offene Aufgaben und Entscheidungen, {len(self.risks)} Fristrisiken."
        )
        if template == "morning":
            return meeting + " " + pending
        if template == "meeting":
            refs = [f"#{x['id']}" for x in self.tasks if next_event and x["parent"] == next_event["id"]]
            return meeting + (" Offene Punkte " + ", ".join(refs[:6]) if refs else "")
        if template == "work":
            slots = dayplan.slots(self.rows, self.now, self.work, 30)
            return pending + (" 30 Minuten frei ab " + pe.stamp(slots[0]["due"]) if slots else "")
        if template == "evening":
            return (
                f"{sum(x['done'] and x['kind'] != 'event' for x in self.rows)} Punkte insgesamt erledigt. "
                + pending
            )
        if template == "risks":
            return pending + " " + " ".join(f"#{r['id']} · {r['reason']}." for r in self.risks[:3])
        if template == "reports":
            return (
                " ".join(f"Auftrag #{i} · {state}." for i, state, _ in self.reports()[:4])
                or "Keine aktuellen Aufträge."
            )
        return "Vereinbarte Erinnerung."

    def routine(self, i, q):
        if not routine_time(q, self.now):
            return
        if q["device"] and not self.engine.room(self.p, q["device"], self.now):
            return
        detail = f"{ROUTINES[q['template']]} um {q['clock']} Uhr. " + self.digest(q["template"])
        card = None
        if q["effect"] == "task":
            card = dict(kind="task", title=q["title"], body=detail)
        yield Proposal(
            f"routine/{i}/{self.day}",
            "routine",
            q["title"],
            detail,
            62,
            q["effect"],
            i,
            card,
            target=q["device"],
        )

    def goal(self, i, q, step):
        if step >= len(q["steps"]):
            return
        name = q["steps"][step]
        prefix = f"Ziel #{i} · Schritt {step + 1} von {len(q['steps'])} · {name}. "
        if q["file"]:
            row = self.db.execute(
                """SELECT state FROM docs WHERE project=? AND name=? AND stamp<>'note'""",
                (self.p, q["file"]),
            ).fetchone()
            if not row or row[0] != "bereit":
                yield Proposal(
                    f"file/{i}/{self.day}",
                    "goal",
                    q["title"],
                    f"Die erwartete Datei {q['file']} fehlt im lokalen Index oder ist noch nicht bereit.",
                    86,
                    rule=i,
                )
                return
        token = f"goal/{i}/{step}"
        row = self.db.execute(
            "SELECT id,done FROM cards WHERE project=? AND origin=?", (self.p, "initiative/" + token)
        ).fetchone()
        remaining = (len(q["steps"]) - step) * q["minutes"]
        if row and row["done"]:
            if q["effect"] == "sequence":
                previous = pe.get(self.db, self.p, row["id"])
                expected = pe.card(
                    dict(
                        kind="task",
                        title=name,
                        minutes=q["minutes"],
                        body="Nächster Schritt für " + q["title"],
                        done=True,
                    )
                )
                if pe.card(previous) == expected:
                    yield Proposal(
                        f"done/{i}/{step}",
                        "goal",
                        q["title"],
                        prefix
                        + f"Zugehörige Aufgabe #{row['id']} unverändert abgehakt. "
                        + (
                            "Nächster Schritt · " + q["steps"][step + 1]
                            if step + 1 < len(q["steps"])
                            else "Ziel erreicht."
                        ),
                        75,
                        "advance",
                        i,
                        advance=step,
                    )
                    return
            yield Proposal(
                f"finish/{i}/{step}",
                "goal",
                q["title"],
                prefix + f"Eintrag #{row['id']} erledigt. Bitte den Schritt bestätigen.",
                74,
                rule=i,
            )
            return
        if q["due"] <= self.now:
            yield Proposal(
                f"due/{i}/{step}/{self.day}",
                "goal",
                q["title"],
                prefix + "Zieldatum überschritten. Planung überprüfen.",
                93,
                rule=i,
            )
            return
        if q["due"] - self.now < 8 * DAY:
            gaps, _ = dayplan.intervals(self.rows, self.now, self.work, 9)
            available = sum(max(0, min(b, q["due"]) - a) // 60 for a, b in gaps)
            if available < remaining:
                yield Proposal(
                    f"tight/{i}/{step}/{self.day}",
                    "goal",
                    q["title"],
                    prefix
                    + f"Noch {remaining} Minuten geplant, nur {available} freie Minuten bis zum Ziel.",
                    89,
                    rule=i,
                )
        # A manual deletion or undo must not cause another booking after log expiry.
        if (
            row
            or self.db.execute(
                "SELECT 1 FROM initiative_used WHERE project=? AND rule=? AND step=?", (self.p, i, step)
            ).fetchone()
        ):
            return
        card = None
        if q["effect"] in ("task", "sequence"):
            card = dict(
                kind="task", title=name, minutes=q["minutes"], body="Nächster Schritt für " + q["title"]
            )
        elif q["effect"] == "focus":
            gap = next(
                (
                    b
                    for b in dayplan.slots(self.rows, self.now, self.work, q["minutes"])
                    if b["end"] <= q["due"]
                ),
                None,
            )
            if not gap:
                yield Proposal(
                    f"gap/{i}/{step}/{self.day}",
                    "goal",
                    q["title"],
                    prefix + "Keine passende Fokuszeit in den nächsten 15 Tagen.",
                    84,
                    rule=i,
                )
                return
            card = dict(kind="event", title="Fokus · " + name, lead=0, **gap)
            prefix += (
                "Freies Zeitfenster " + pe.stamp(gap["due"]) + " bis " + pe.stamp(gap["end"]) + ". "
            )
        yield Proposal(
            token,
            "goal",
            q["title"],
            prefix + "Ziel bis " + pe.stamp(q["due"]),
            68,
            "task" if q["effect"] == "sequence" else q["effect"],
            i,
            card,
        )

    def candidates(self, rules):
        if self.cfg["health"]:
            yield from self.system()
        if self.cfg["agenda"]:
            yield from self.schedule()
        if self.cfg["jobs"]:
            for i, status, review in self.reports():
                if (
                    status != "Abgeschlossen"
                    or not review
                    or not review.startswith("ok")
                    or "Abweichende Quellenwerte" in review
                ):
                    yield Proposal(
                        f"job/{i}/{status}",
                        "review",
                        f"Auftrag #{i} kontrollieren",
                        f"Status {status}. "
                        + ("Prüfergebnis fehlt." if not review else "Prüfbericht durchsehen."),
                        65,
                    )
        if self.cfg["learn"]:
            existing = {
                (q["template"], q["clock"], q["title"] if q["template"] == "custom" else "")
                for _, k, q, _ in rules
                if k == "routine"
            }
            for prop in repeated(self.db, self.p, self.now):
                r = prop.suggestion
                if (
                    r["template"],
                    r["clock"],
                    r["title"] if r["template"] == "custom" else "",
                ) not in existing:
                    yield prop
        for i, k, q, step in rules:
            if k == "goal":
                yield from self.goal(i, q, step)
            else:
                yield from self.routine(i, q)
