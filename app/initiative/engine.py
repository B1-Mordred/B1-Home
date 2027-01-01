"""CPU-only project loop. Select at most one bounded, reversible action per pass."""

import asyncio
import json
import os
import time

from .. import personal as pe, storage
from ..cameras import situations
from . import signals
from .settings import DEFAULT, SCHEMA, DAY, TABLES, CAP, tools, config_tools, encode

UNAVAILABLE = (ValueError, KeyError, TypeError, OSError, IndexError, OverflowError, *storage.ERRORS)
ACTIONS = {
    "notice": "Hinweis zugestellt",
    "task": "Aufgabe angelegt",
    "focus": "Fokuszeit eingetragen",
    "pause": "Analyseregel pausiert",
    "advance": "Zielschritt abgeschlossen",
}
CATEGORIES = {
    "meeting": "ein Termin bevorsteht",
    "risk": "die Zeit bis zu einer Frist knapp ist",
    "routine": "eine vereinbarte Routine fällig war",
    "goal": "ein Zielschritt anstand",
    "health": "eine lokale Systemprüfung auffällig war",
    "habit": "sich ein Ablauf wiederholt hat",
    "review": "ein Auftrag geprüft werden sollte",
}


class Engine:
    def __init__(self, desk):
        self.d, self.db = desk, desk.db
        self.db.executescript(SCHEMA)
        self.enabled = os.getenv("B1_INITIATIVE_ENABLED", "true") == "true"
        self.last = 0
        self.cleaned = 0
        self.after = ""
        self.previous = set()
        self.failed_twice = set()
        self.status = {}
        self.recorded = {}
        self.playing = {}
        if not self.enabled or not desk.automation or desk.front.remote or desk.policy.stopped:
            with self.db:
                self.db.execute("UPDATE initiative SET active=0")

    def health(self, snapshot):
        failed = {k for k in signals.LABELS if snapshot.get(k) is False}
        self.failed_twice = self.previous & failed
        self.previous = failed

    def halt(self, p):
        self.db.execute("UPDATE initiative SET active=0 WHERE project=?", (p,))
        self.status.pop(p, None)
        self.recorded.pop(p, None)
        t = self.playing.pop(p, None)
        if t and not t.done():
            t.cancel()

    def erase(self, p):
        self.halt(p)
        for table in TABLES:
            self.db.execute(f"DELETE FROM {table} WHERE project=?", (p,))
        self.db.execute("DELETE FROM alerts WHERE project=? AND title='Eigeninitiative'", (p,))

    def config(self, p):
        r = self.db.execute("SELECT * FROM initiative WHERE project=?", (p,)).fetchone()
        if not r:
            return dict(DEFAULT), False, 0
        return (
            json.loads(r["config"]),
            bool(r["active"] and r["epoch"] == self.d.policy.view(p)["epoch"]),
            r["snooze"],
        )

    def rules(self, p):
        return [
            (i, k, json.loads(raw), step)
            for i, k, raw, step in self.db.execute(
                "SELECT id,kind,data,step FROM initiative_rules WHERE project=? ORDER BY id", (p,)
            )
        ]

    def private(self, p):
        return any(
            s.get("private")
            and s.get("project") == p
            and s.get("expiry", float("inf")) > time.monotonic()
            for s in self.d.front.sessions.values()
        )

    def available(self):
        return (
            self.enabled and not self.d.front.remote and self.d.automation and not self.d.policy.stopped
        )

    def allowed(self, p, cfg, manual=False):
        if not self.available() or self.private(p):
            return False
        # Only the one-off preview is manual. Scheduled simulations need normal grants.
        preview = manual and cfg["simulate"]
        limit = self.d.policy.manual_limit if preview else self.d.policy.limit
        for key in config_tools(cfg):
            n = 1 if manual else cfg["cap"] if key in ("initiative", "rules") else 2
            if limit(p, key) < n:
                return False
        if cfg["learn"] and not self.d.front.mind.learn:
            return False
        if cfg["timer"] and self.d.policy.limit(p, "plan") < 4:
            return False
        return True

    def permitted(self, p, cfg, k, q):
        return (
            q["cap"] <= cfg["cap"]
            and all(self.d.policy.limit(p, t) >= q["cap"] for t in tools(k, q))
            and (not q.get("file") or bool(self.d.shelf.epoch(p)))
        )

    def timer(self, p, i):
        return self.db.execute(
            """SELECT id,kind FROM timers WHERE project=? AND id=? AND enabled=1
           AND kind IN ('Analyse','Projektfrage') AND (event<>'' OR period>0)""",
            (p, i),
        ).fetchone()

    def room(self, p, device, now):
        """Read an existing level-4 grant only. Never open a stream or request an identity."""
        h = getattr(self.d.front, "rooms", None)
        if not h or not h.enabled:
            return None
        for stream in tuple(h.live):
            g = stream.grant
            if g.scope.project != p or g.device != device or g.cap != 4:
                continue
            try:
                stream.check("chime")
                if not stream.scene.single_person() or situations.quiet(
                    g.quiet, signals.local(now).hour
                ):
                    continue
                voices = h.front.speakers
                if voices.busy or voices.sound.muted() or stream.ptt > time.monotonic():
                    continue
                if stream.ear and (stream.ear.processing or stream.ear.recording):
                    continue
                return stream
            except ValueError:
                continue
        return None

    def remember(self, p, kind, now=None):
        # Only successful explicit owner commands, never automatic, voice or pasted inputs.
        if kind not in signals.WATCH:
            return
        try:
            cfg, active, _ = self.config(p)
            if not active or not cfg["learn"] or not self.allowed(p, cfg):
                return
            now = int(time.time()) if now is None else now
            dt = signals.local(now)
            with self.db:
                self.db.execute(
                    "INSERT OR IGNORE INTO initiative_habits VALUES(?,?,?,?,?)",
                    (p, kind, dt.date().isoformat(), dt.hour, now),
                )
        except UNAVAILABLE:
            # Do not signal failure (and invite a repeat) after a successful manual operation.
            self.d.error = "Nutzungsmuster konnten nicht gespeichert werden."

    def candidates(self, p, cfg, now, manual=False):
        if not self.allowed(p, cfg, manual):
            raise ValueError()
        rules = [r for r in self.rules(p) if self.permitted(p, cfg, r[1], r[2])]
        context = signals.Context(self, p, cfg, now)
        context.prepare(rules)
        props = list(context.candidates(rules))
        # Votes affect the ranking only. They cannot enable a rule or upgrade a grant.
        scores = {}
        if cfg["learn"]:
            scores = {
                family: score
                for family, score in self.db.execute(
                    """SELECT family,sum(vote)
                FROM initiative_log WHERE project=? AND stamp>=? AND simulation=? GROUP BY family""",
                    (p, now - 28 * DAY, int(cfg["simulate"])),
                )
            }
        for item in props:
            if item.effect == "notice" and item.family not in ("risk", "health"):
                item.score += max(-12, min(12, 4 * scores.get(item.family, 0)))
        return context, sorted(props, key=lambda r: -r.score)

    def throttled(self, p, cfg, now):
        midnight = int(signals.local(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        count, last = self.db.execute(
            """SELECT sum(stamp>=?),max(stamp) FROM initiative_log
               WHERE project=? AND simulation=?""",
            (midnight, p, int(cfg["simulate"])),
        ).fetchone()
        if (count or 0) >= cfg["limit"]:
            return "Tagesgrenze erreicht"
        if last and now - last < cfg["gap"] * 60:
            return "Mindestabstand bis " + pe.stamp(last + cfg["gap"] * 60)
        return ""

    def fresh(self, p, cfg, props, now):
        seen = {
            r[0]
            for r in self.db.execute(
                "SELECT token FROM initiative_log WHERE project=? AND simulation=?",
                (p, int(cfg["simulate"])),
            )
        }
        muted = (
            {
                r[0]
                for r in self.db.execute(
                    """SELECT family FROM initiative_log WHERE project=?
            AND stamp>=? AND vote=-1 AND simulation=?""",
                    (p, now - 7 * DAY, int(cfg["simulate"])),
                )
            }
            if cfg["learn"]
            else set()
        )
        return next(
            (
                v
                for v in props
                if v.token not in seen
                and not (
                    v.family in muted and v.family not in ("health", "risk") and v.effect == "notice"
                )
            ),
            None,
        )

    def review(self, p, now, entry, cfg):
        q = entry.public()
        grant = next(((k, r) for i, k, r, _ in self.rules(p) if i == entry.rule), None)
        level = grant[1]["cap"] if grant else 4 if entry.timer else 2
        keys = (
            tools(*grant)
            if grant
            else config_tools(
                {
                    "agenda": entry.family in ("risk", "meeting"),
                    "jobs": entry.family == "review",
                    "health": entry.family == "health",
                    "timer": entry.timer,
                    "learn": entry.family == "habit",
                }
            )
        )
        # Recheck at commitment. There is no await between validation and the atomic local write.
        if (
            not self.allowed(p, cfg)
            or level > cfg["cap"]
            or (grant and not self.permitted(p, cfg, *grant))
        ):
            raise ValueError()
        if entry.rule and not grant:
            raise ValueError()
        if grant and grant[1]["effect"] == "sequence" and entry.effect in ("task", "advance"):
            step, = self.db.execute(
                "SELECT step FROM initiative_rules WHERE project=? AND id=?", (p, entry.rule)
            ).fetchone()
            if (entry.effect == "task" and entry.token != f"goal/{entry.rule}/{step}"
                    or entry.effect == "advance" and entry.advance != step
                    or signals.incomplete_step(self.db, p, entry.rule, step + int(entry.effect == "advance"))):
                raise ValueError()
        if (
            (entry.card is not None) != (entry.effect in ("task", "focus"))
            or bool(entry.timer) != (entry.effect == "pause")
            or (entry.advance is not None) != (entry.effect == "advance")
            or entry.target
            and (not grant or grant[1].get("device") != entry.target)
        ):
            raise ValueError()
        if entry.effect in ("task", "focus"):
            if (
                not grant
                or not entry.card
                or grant[1]["effect"]
                not in (("task", "sequence") if entry.effect == "task" else ("focus",))
                or level < CAP[entry.effect]
                or entry.card["kind"] != ("task" if entry.effect == "task" else "event")
            ):
                raise ValueError()
            card = pe.card(entry.card)
            if pe.validate(self.db, p, card) or card["kind"] == "event" and card["due"] <= now:
                raise ValueError()
        elif entry.effect == "advance":
            if not grant or grant[1]["effect"] != "sequence" or level != 4 or entry.advance is None:
                raise ValueError()
        elif entry.effect == "pause":
            if level != 4 or entry.timer != cfg["timer"] or not self.timer(p, entry.timer):
                raise ValueError()
        elif entry.effect != "notice":
            raise ValueError()
        q["permissions"] = {k: self.d.policy.limit(p, k, level) for k in keys}
        q["epoch"] = self.d.policy.view(p)["epoch"]
        q["level"] = level
        return q

    def apply(self, p, entry):
        """Inside the log transaction. No arbitrary paths, shell, sends or device commands."""
        if entry.advance is not None:
            if (
                self.db.execute(
                    """UPDATE initiative_rules SET step=step+1 WHERE project=? AND id=?
                                  AND step=? AND kind='goal'""",
                    (p, entry.rule, entry.advance),
                ).rowcount
                != 1
            ):
                raise ValueError()
            return ""
        if entry.card:
            if entry.family == "goal":
                self.db.execute(
                    """INSERT INTO initiative_used SELECT project,id,step FROM initiative_rules
                    WHERE project=? AND id=? AND kind='goal'""",
                    (p, entry.rule),
                )
            card = pe.card(entry.card)
            u = pe.save(self.db, p, card, origin="initiative/" + entry.token)
            stored = pe.get(self.db, p, u["id"])
            if pe.card(stored) != card or stored["rev"] != u["rev"]:
                raise ValueError()
            u["tools"] = ["tasks" if card["kind"] == "task" else "calendar"]
            self.d.ops.audit(p, "card", "Eigeninitiative", f"#{u['id']} · {entry.title}", u)
            return " · geprüft #" + str(u["id"])
        if entry.timer:
            if (
                self.db.execute(
                    """UPDATE timers SET enabled=0 WHERE project=? AND id=? AND enabled=1
                AND kind IN ('Analyse','Projektfrage')""",
                    (p, entry.timer),
                ).rowcount
                != 1
            ):
                raise ValueError()
            return " · #" + str(entry.timer)
        return ""

    async def evaluate(self, p, now):
        cfg, active, snooze = self.config(p)
        if not active or not self.allowed(p, cfg):
            self.status[p] = "Pausiert oder Freigabe fehlt"
            return
        if p in self.d.issuing or any(
            s.get("busy") and s.get("project") == p for s in self.d.front.sessions.values()
        ):
            self.status[p] = "Laufende Bedienung"
            return
        began = time.monotonic()
        context, props = self.candidates(p, cfg, now)
        sim = int(cfg["simulate"])
        with self.db:
            if context.space is not None:
                self.db.execute(
                    "INSERT OR IGNORE INTO initiative_meter VALUES(?,?,?)",
                    (p, now // 3600, context.space),
                )
        reason = context.blocked(snooze) or self.throttled(p, cfg, now)
        if reason:
            self.status[p] = reason
            return
        item = self.fresh(p, cfg, props, now)
        if not item:
            self.status[p] = "Keine neue Entscheidung"
            return
        q = self.review(p, now, item, cfg)
        if time.monotonic() - began > 0.35:
            self.status[p] = "Zeitgrenze erreicht. Nächsten Durchlauf abwarten."
            return
        outcome = "Simulation" if sim else ACTIONS[item.effect]
        stream = self.room(p, item.target, now) if item.target else None
        if item.target and not stream:
            return
        with self.db:
            if (
                self.db.execute(
                    """INSERT OR IGNORE INTO initiative_log
                (project,stamp,token,family,simulation,level,payload,outcome) VALUES(?,?,?,?,?,?,?,?)""",
                    (p, now, item.token, item.family, sim, q["level"], encode(q), outcome),
                ).rowcount
                != 1
            ):
                return
            if not sim:
                outcome += self.apply(p, item)
                self.db.execute(
                    "UPDATE initiative_log SET outcome=? WHERE project=? AND token=? AND simulation=0",
                    (outcome, p, item.token),
                )
                self.db.execute(
                    """INSERT INTO alerts(project,created,title,body) VALUES(?,?,'Eigeninitiative',?)""",
                    (p, now, "Ein neuer Hinweis liegt unter Projekte → Eigeninitiative vor."),
                )
                self.db.execute(
                    """DELETE FROM alerts WHERE project=? AND id NOT IN
                    (SELECT id FROM alerts WHERE project=? ORDER BY id DESC LIMIT 100)""",
                    (p, p),
                )
        self.status[p] = outcome
        if not sim:
            self.d.revision[p] = self.d.revision.get(p, 0) + 1
        if stream and not sim:
            await stream.say("Ein persönlicher Hinweis liegt auf B1 vor.")
            if stream.tts:
                self.playing[p] = stream.tts

    async def tick(self, now=None):
        now = int(time.time()) if now is None else now
        if now - self.cleaned >= 3600:
            with self.db:
                self.db.execute("DELETE FROM initiative_log WHERE stamp<?", (now - 30 * DAY,))
                self.db.execute("DELETE FROM initiative_habits WHERE stamp<?", (now - 28 * DAY,))
                self.db.execute("DELETE FROM initiative_meter WHERE hour<?", (now // 3600 - 72,))
            self.cleaned = now
        if not self.available() or 0 <= now - self.last < 15:
            return
        self.last = now
        rows = self.db.execute(
            """SELECT project FROM initiative WHERE active=1
            ORDER BY project<=?,project LIMIT 4""",
            (self.after,),
        ).fetchall()
        for (p,) in rows:
            self.after = p
            await asyncio.sleep(0)
            try:
                await self.evaluate(p, now)
            except UNAVAILABLE:
                self.status[p] = "Prüfung fehlgeschlagen. Einstellungen und Quellen kontrollieren."
                self.d.error = "Eigeninitiative prüfen."
