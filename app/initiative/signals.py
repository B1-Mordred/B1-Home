"""Deterministic, local evidence collection. Reading a signal never starts a tool."""

from collections import Counter
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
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
    """Return the scheduled instant during its real one-hour window, including after midnight."""
    hour, minute = map(int, q["clock"].split(":"))
    today = local(now).replace(tzinfo=None, hour=hour, minute=minute, second=0, microsecond=0)
    for candidate in (today, today - timedelta(days=1)):
        if candidate.weekday() not in DAYS[q["days"]]:
            continue
        try:
            start = pe.wall(candidate)
        except ValueError:
            continue
        if 0 <= now - start < 3600:
            return start
    return None


def meeting_groups(events):
    """Adjacent timed appointments have no free moment for a second preparation."""
    groups = []
    current = []
    end = 0
    for event in events:
        if event.get("allDay"):
            groups.append([event])
            continue
        if not current or event["due"] > end:
            current = []
            groups.append(current)
        current.append(event)
        end = max(end, event["end"])
    return groups


def incomplete_step(db, project, rule, before):
    """Only automatically issued cards are prerequisites. A manual step may have none."""
    return db.execute(
        """SELECT u.step,c.rev FROM initiative_used u
           LEFT JOIN cards c ON c.project=u.project
             AND c.origin='initiative/goal/' || u.rule || '/' || u.step AND c.kind='task'
           WHERE u.project=? AND u.rule=? AND u.step<? AND (c.id IS NULL OR c.done=0)
           ORDER BY u.step LIMIT 1""",
        (project, rule, before),
    ).fetchone()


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
        self.focus_windows = None
        self.focus_trials = {}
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
            # Keep the already restricted evidence set. Match the planner's progress check.
            dayplan.planning_rows(self.db, self.p, self.now, self.rows)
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
        # Engine.fresh removes decisions already handled today. Truncation here
        # would let a few old notices permanently hide all following deadlines.
        for r in sorted(self.risks, key=lambda risk: risk["due"]):
            yield Proposal(
                f"risk/{r['id']}/{r['rev']}/{self.day}",
                "risk",
                r["title"][:120],
                dayplan.risk_text(r),
                91 if r["due"] <= self.now else 80,
            )
        linked = Counter(x["parent"] for x in self.tasks)
        upcoming = (e for e in self.events if self.now < e["due"] <= self.now + DAY)
        for group in meeting_groups(upcoming):
            target = next((e for e in group if linked[e["id"]]), group[0])
            details = []
            for event in group[:6]:
                count = linked[event["id"]]
                at = local(event["due"])
                clock = "ganztägig" if event.get("allDay") else f"um {at:%H:%M} Uhr"
                details.append(f"Termin #{event['id']} am {at:%d.%m.} {clock}. "
                               f"Offene verknüpfte Punkte · {count}.")
            if len(group) > 6:
                extra = sum(linked[e["id"]] for e in group[6:])
                details.append(f"{len(group) - 6} weitere Termine mit {extra} offenen Punkten.")
            yield Proposal(
                "meeting/" + "/".join(f"{e['id']}/{e['due']}" for e in group),
                "meeting",
                "Termin vorbereiten" if len(group) == 1 else "Terminfolge vorbereiten",
                " ".join(details),
                73 if group[0]["due"] <= self.now + 3600 else 57,
                meeting=target["id"],
                due=target["due"],
            )

    def digest(self, template):
        next_event = next((e for e in self.events if e["due"] > self.now), None)
        meeting = "Kein weiterer Termin in den nächsten 24 Stunden."
        if next_event:
            at = local(next_event["due"])
            days = (at.date() - local(self.now).date()).days
            day = {0: "heute", 1: "morgen"}.get(days, f"am {at:%d.%m.}")
            clock = "ganztägig" if next_event.get("allDay") else f"um {at:%H:%M} Uhr"
            meeting = f"Nächster Termin #{next_event['id']} {day} {clock}."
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
        start = routine_time(q, self.now)
        if start is None:
            return
        if q["device"] and not self.engine.room(self.p, q["device"], self.now):
            return
        detail = f"{ROUTINES[q['template']]} um {q['clock']} Uhr. " + self.digest(q["template"])
        card = None
        if q["effect"] == "task":
            card = dict(kind="task", title=q["title"], body=detail)
        yield Proposal(
            f"routine/{i}/{local(start).date().isoformat()}",
            "routine",
            q["title"],
            detail,
            62,
            q["effect"],
            i,
            card,
            target=q["device"],
        )

    def goal_capacity(self, q, step, row):
        gaps, events = dayplan.intervals(self.rows, self.now, self.work, 9)
        free = sum(max(0, min(b, q["due"]) - a) // 60 for a, b in gaps)
        if not row or q["effect"] != "focus":
            return free, 0
        # Only the booking with this step's origin can contribute, and only up
        # to one step's duration. A matching title alone is not evidence.
        booking = next((e for e in events if e["id"] == row["id"]), None)
        if (not booking or booking.get("repeat") or booking.get("allDay") or booking["parent"]
                or booking["title"] != "Fokus · " + q["steps"][step]):
            return free, 0
        start = max(self.now, booking["due"])
        end = min(q["due"], booking["end"])
        if any(e["id"] != row["id"] and e["due"] < end and start < e["end"] for e in events):
            return free, 0
        return free, min(q["minutes"], max(0, end - start) // 60)

    def focus_slot(self, q):
        """Try the start of each gap, then the ends of planned tasks including their buffer."""
        if self.focus_windows is None:
            self.focus_windows, _ = dayplan.intervals(self.rows, self.now, self.work, 15)
            plan, _, _ = dayplan.workload(self.rows, self.now, self.work, 15)
            # Preserve the planner's one-hour reserve where possible. Do not worsen
            # an already tight or late finish. Fully booked work is in the calendar.
            self.protected = {b["id"]: max(b["end"], b["deadline"] - 3600)
                              for b in plan if b["deadline"]}
            self.after_tasks = sorted({b["end"] + self.work["buffer"] * 60 for b in plan})
        duration = q["minutes"] * 60
        blocked = False
        for start, end in self.focus_windows:
            latest = min(end, q["due"]) - duration
            if latest < start:
                continue
            for at in [start, *(t for t in self.after_tasks if start < t <= latest)]:
                gap = dict(due=at, end=at + duration)
                key = (at, duration)
                if self.protected and key not in self.focus_trials:
                    trial = pe.card(dict(kind="event", title="Fokus · Probe", lead=0, **gap))
                    rows = [*self.rows, dict(trial, id=0, rev="")]
                    plan, _, _ = dayplan.workload(rows, self.now, self.work, 15)
                    finishes = {b["id"]: b["end"] for b in plan}
                    self.focus_trials[key] = all(
                        i in finishes and finishes[i] <= limit for i, limit in self.protected.items()
                    )
                if self.focus_trials.get(key, True):
                    return gap, ""
                blocked = True
        if blocked:
            return None, "Die Fokuszeit würde eine Aufgabenfrist gefährden. Bitte die Planung prüfen."
        return None, "Keine passende Fokuszeit in den nächsten 15 Tagen."

    def goal(self, i, q, step):
        if step >= len(q["steps"]):
            return
        if q["effect"] == "sequence" and step:
            missing = incomplete_step(self.db, self.p, i, step)
            if missing:
                previous, revision = missing
                reason = "wieder offen" if revision else "nicht mehr vorhanden"
                yield Proposal(
                    f"hold/{i}/{previous}/{revision or 'removed'}",
                    "goal",
                    q["title"],
                    f"Die Aufgabe zu Schritt {previous + 1} ist {reason}. "
                    "Die automatische Folge wartet. Bitte den Arbeitsstand prüfen.",
                    90,
                    rule=i,
                )
                return
        name = q["steps"][step]
        prefix = f"Ziel #{i} · Schritt {step + 1} von {len(q['steps'])} · {name}. "
        token = f"goal/{i}/{step}"
        row = self.db.execute(
            "SELECT id,done FROM cards WHERE project=? AND origin=?", (self.p, "initiative/" + token)
        ).fetchone()
        remaining = (len(q["steps"]) - step) * q["minutes"]
        overdue = q["due"] <= self.now
        tight = False
        if not overdue and q["due"] - self.now < 8 * DAY:
            free, reserved = self.goal_capacity(q, step, row)
            tight = free + reserved < remaining
        if q["file"]:
            document = self.db.execute(
                """SELECT state FROM docs WHERE project=? AND name=? AND stamp<>'note'""",
                (self.p, q["file"]),
            ).fetchone()
            if not document or document[0] != "bereit":
                stage = "due" if overdue else "tight" if tight else "waiting"
                timing = "Zieldatum überschritten. " if overdue else "Frist gefährdet. " if tight else ""
                yield Proposal(
                    f"file/{i}/{step}/{stage}/{self.day}",
                    "goal",
                    q["title"],
                    timing + f"Die erwartete Datei {q['file']} fehlt im lokalen Index oder ist noch nicht bereit.",
                    93 if overdue else 89 if tight else 86,
                    rule=i,
                )
                return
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
        if overdue:
            yield Proposal(
                f"due/{i}/{step}/{self.day}",
                "goal",
                q["title"],
                prefix + "Zieldatum überschritten. Planung überprüfen.",
                93,
                rule=i,
            )
            return
        if tight:
            yield Proposal(
                f"tight/{i}/{step}/{self.day}",
                "goal",
                q["title"],
                prefix
                + f"Noch {remaining} Minuten Arbeit. Bis zum Ziel sind {reserved} Minuten "
                  f"für diesen Schritt reserviert und {free} Minuten frei.",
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
            gap, reason = self.focus_slot(q)
            if not gap:
                yield Proposal(
                    f"gap/{i}/{step}/{self.day}",
                    "goal",
                    q["title"],
                    prefix + reason,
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
        # Competing focus rules share a score. Give the earlier deadline first
        # choice without changing the order of other categories.
        focus = iter(sorted((r for r in rules if r[2]["effect"] == "focus"), key=lambda r: r[2]["due"]))
        for i, k, q, step in rules:
            if q["effect"] == "focus":
                i, k, q, step = next(focus)
            if k == "goal":
                yield from self.goal(i, q, step)
            else:
                yield from self.routine(i, q)
