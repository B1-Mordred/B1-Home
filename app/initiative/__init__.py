"""JARVIS 5.0. Local owner API, separate from spoken read-only explanations."""

import json
import secrets
import time

from .. import authority, knowledge, personal as pe
from . import settings as cfg, signals
from .engine import CATEGORIES, Engine

WHY = {
    "warum hast du das gemacht",
    "warum hast du das getan",
    "warum dieser hinweis",
    "weshalb hast du das gemacht",
    "erkläre deinen letzten hinweis",
}
VERBS = {
    "configure": "Eigeninitiative einrichten",
    "goal": "Ziel anlegen",
    "routine": "Routine anlegen",
    "remove": "Regel entfernen",
    "next": "Zielschritt abschließen",
    "feedback": "Bewertung übernehmen",
    "erase": "Eigeninitiative löschen",
    "voice": "Sprachstil anpassen",
    "voiceStyle": "Persönliche Ansprache vormerken",
    "release": "Notstopp aufheben",
    "resume": "Ruhemodus beenden",
    "adopt": "Vorgeschlagene Routine übernehmen",
}


class Initiative(Engine):
    def emergency(self, p):
        """Latch before cancellation. Invalidate even previews belonging to other sessions."""
        d = self.d
        front = d.front
        projects = (
            set(d.projects()) | set(d.policy.rules) | set(d.plan.executing) | set(d.ops.running) | {p}
        )
        projects.update(
            row[0]
            for row in self.db.execute(
                """SELECT project FROM items UNION SELECT project FROM skills UNION SELECT project FROM jobs
            UNION SELECT project FROM monitors UNION SELECT project FROM standing_jobs UNION SELECT project FROM tickets"""
            )
        )
        for s in front.sessions.values():
            if s.get("project"):
                projects.add(s["project"])
            s.pop("dialogConsent",None)
            knowledge.reset(s)
            s["pending"] = None
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO emergency VALUES(1)")
            self.db.execute("UPDATE timers SET enabled=0")
            self.db.execute("UPDATE monitors SET enabled=0")
            self.db.execute("UPDATE initiative SET active=0")
            if getattr(d,"dialog_learning",None):
                self.db.execute("UPDATE dialog_runs SET active=0")
                d.dialog_learning.forget_all()
                d.dialog_learning.deadlines.clear()
            self.db.execute("DELETE FROM life_watch")
            self.db.execute("UPDATE plans SET status='Unterbrochen' WHERE status='Wartet'")
            for project in projects:
                _, limits, epoch = d.policy.rules.get(project, (2, {}, 0))
                self.db.execute(
                    "INSERT OR REPLACE INTO authority VALUES(?,?,?,?)",
                    (project, 0, cfg.encode(limits), epoch + 1),
                )
        d.policy.stopped = True
        d.pending.clear()
        if getattr(front, "rooms", None):
            front.rooms.revoke()
        if getattr(front, "speakers", None):
            front.speakers.lock()
        for project in projects:
            _, limits, epoch = d.policy.rules.get(project, (2, {}, 0))
            d.policy.rules[project] = (0, limits, epoch + 1)
            d.revision[project] = d.revision.get(project, 0) + 1
            if project in d.plan.executing:
                d.plan.executing[project][1].cancel()
            self.halt(project)
            with self.db:
                d.locations.revoke(project)
                d.board.stop(project)
                d.partner.abort(project)
                d.world.stop(project,"Globaler Notstopp")
                d.nodes.abort(project)
                d.vacuum.abort(project,"Globaler Notstopp",force=True)
                d.adapters.abort(project)
                d.house.abort(project)
                d.wled.abort(project,force=True)
                d.ops.revoked(project)
        d.schedule.log(p, "Globaler Notstopp")
        return {"text": "Notstopp aktiv. Projekte angehalten, Freigaben widerrufen."}

    def people(self, p):
        hub = getattr(self.d.front, "speakers", None)
        if not hub:
            return []
        rows = []
        for v in hub.vault.profiles(p):
            if "initiative" in v.rights and v.level >= 3:
                rows.append(dict(person=v.ident, name=v.name, level=v.level, style=self.personality(p, v.ident)))
        return rows

    def personality(self, p, ident):
        row = self.db.execute(
            "SELECT data FROM initiative_voice WHERE project=? AND person=?", (p, ident)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def drop_voice(self, p, ident):
        if hasattr(self.d,"life"):
            t=self.d.life.follow.get(p,{})
            if t.get("voice",{}).get("person")==ident:
                t.pop("voice")
        with self.db:
            self.db.execute("DELETE FROM initiative_voice WHERE project=? AND person=?", (p, ident))
            self.db.execute("DELETE FROM partner_notes WHERE project=? AND person=?", (p, ident))
        self.d.revision[p] = self.d.revision.get(p, 0) + 1

    def style(self, p, ctx=None):
        q, active, _ = self.config(p)
        if not active or q["simulate"] or not self.allowed(p, q):
            return ""
        if ctx:
            q = self.voice_settings(ctx)
            if not q:
                return ""
            if hasattr(self.d,"life"):
                personal=self.d.life.speaking(ctx)
                if personal:
                    return personal
        return cfg.prompt(q)

    def voice_settings(self, ctx):
        ctx.check()
        if not ctx.ident or "initiative" not in ctx.rights:
            return None
        p = ctx.project
        config, active, _ = self.config(p)
        if not active or not self.allowed(p, config):
            return None
        who = self.personality(p, ctx.ident)
        if (
            not who
            or min(
                ctx.cap,
                who["cap"],
                config["cap"],
                self.d.policy.limit(p, "speakers"),
                self.d.policy.limit(p, "initiative"),
                self.d.policy.limit(p, "rules"),
            )
            < 3
        ):
            return None
        return who

    def explain(self, p, ctx=None):
        q, active, _ = self.config(p)
        if ctx:
            from ..speakers import direct

            if ctx.project != p:
                raise ValueError()
            who = self.voice_settings(ctx)
            if not who and direct.allowed(ctx, "initiative") and not self.private(p):
                # Only a requested explanation. No change to scheduling, hints or style.
                if not active or not self.allowed(p, q):
                    return "Die Eigeninitiative ist pausiert."
                who = self.personality(p, ctx.ident)
                if not who or min(who["cap"], q["cap"]) < 2:
                    raise ValueError()
            if not who:
                raise ValueError()
        if not active:
            return "Die Eigeninitiative ist pausiert."
        row = self.db.execute(
            """SELECT * FROM initiative_log WHERE project=? AND simulation=?
                   ORDER BY id DESC LIMIT 1""",
            (p, int(q["simulate"])),
        ).fetchone()
        if not row:
            return "Für diese Betriebsart liegt noch keine Entscheidung vor."
        data = json.loads(row["payload"])
        if ctx:
            # No titles, room names, calendar entries, paths, or untrusted strings on speakers.
            if (
                row["level"] > min(ctx.cap, who["cap"], q["cap"])
                or data["epoch"] != self.d.policy.view(p)["epoch"]
            ):
                raise ValueError()
            rights = {"tasks", "calendar", "files", "reports"}
            need = rights.intersection(data["permissions"])
            if "plan" in data["permissions"]:
                need.add("reports")
            if not need.issubset(ctx.rights):
                raise ValueError()
            if data["target"] and (ctx.source != "cam/" + data["target"] or "scene" not in ctx.rights):
                raise ValueError()
            if ctx.stream and (
                not ctx.stream.scene.single_person() or "presence" not in ctx.stream.flags
            ):
                return "Die Erklärung ist unter Eigeninitiative auf B1 verfügbar."
            reason = "weil " + CATEGORIES[row["family"]]
            intro = (
                "Ich habe eine Aktion simuliert"
                if row["simulation"]
                else {
                    "task": "Ich habe eine Aufgabe angelegt",
                    "advance": "Ich habe einen Zielschritt abgeschlossen",
                    "pause": "Ich habe eine Analyseregel pausiert",
                    "focus": "Ich habe eine Fokuszeit reserviert",
                    "notice": "Ich habe einen Hinweis hinterlegt",
                }[data["effect"]]
            )
            return f"{intro}, {reason}. Grundlage war die Freigabe auf Stufe {row['level']}."
        return (
            f"{row['outcome']} · {pe.stamp(row['stamp'])}\n{data['title']}\n{data['reason']}\n"
            f"Stufe {row['level']} · " + ", ".join(f"{k} {v}" for k, v in data["permissions"].items())
        )

    def hint(self, ctx):
        if not ctx.stream or "initiative" not in ctx.rights or "presence" not in ctx.stream.flags:
            return ""
        who = self.voice_settings(ctx)
        if not who or not who["hints"] or not ctx.stream.scene.single_person():
            return ""
        p = ctx.project
        q, _, snooze = self.config(p)
        now = int(time.time())
        if q["simulate"] or snooze > now or signals.silence(q, now):
            return ""
        if signals.situations.quiet(ctx.stream.grant.quiet, signals.local(now).hour):
            return ""
        row = self.db.execute(
            """SELECT id,level,payload FROM initiative_log WHERE project=? AND simulation=0
               AND stamp>=? ORDER BY id DESC LIMIT 1""",
            (p, now - 600),
        ).fetchone()
        if not row or row["level"] > min(ctx.cap, who["cap"]):
            return ""
        data = json.loads(row["payload"])
        if data["epoch"] != self.d.policy.view(p)["epoch"] or data["target"]:
            return ""
        if self.recorded.get(p) == row["id"]:
            return ""
        if self.db.execute(
            "SELECT 1 FROM alerts WHERE project=? AND seen=0 AND title='Eigeninitiative'", (p,)
        ).fetchone():
            if not any(x["due"] <= now < x["end"] for x in signals.calendar_events(self.db, p, now)):
                self.recorded[p] = row["id"]
                return " Ein Hinweis wartet auf B1."
        return ""

    def state(self, p):
        q, active, snooze = self.config(p)
        rows = self.db.execute(
            """SELECT id,stamp,simulation,level,payload,outcome,vote
            FROM initiative_log WHERE project=? ORDER BY id DESC LIMIT 60""",
            (p,),
        )
        result = [
            dict(
                id=i,
                stamp=t,
                simulation=bool(sim),
                level=n,
                data=json.loads(raw),
                outcome=status,
                vote=v,
            )
            for i, t, sim, n, raw, status, v in rows
        ]
        return dict(
            config=q,
            active=active,
            available=self.available(),
            stopped=self.d.policy.stopped,
            learning=bool(self.d.front.mind.learn),
            snooze=snooze,
            status=self.status.get(p, ""),
            people=self.people(p),
            history=result,
            rules=[
                dict(
                    id=i,
                    kind=k,
                    data=r,
                    step=step,
                    description=cfg.describe_rule(k, r),
                    allowed=self.permitted(p, q, k, r),
                )
                for i, k, r, step in self.rules(p)
            ],
        )

    def preview(self, p, s, data):
        if self.d.front.remote or s.get("private") or s.get("project") != p:
            raise ValueError()
        op = data["verb"]
        now = int(time.time())
        if op == "why":
            return {"text": self.explain(p)}
        if op == "test":
            sample = cfg.configure(data.get("config", self.config(p)[0]))
            sample["simulate"] = True
            c, props = self.candidates(p, sample, now, manual=True)
            reason = c.blocked(self.config(p)[2]) or self.throttled(p, sample, now)
            fresh = self.fresh(p, sample, props, now)
            return dict(
                text="Test ohne Speicherung",
                blocked=reason,
                proposals=[v.public() for v in props[:12]],
                first=fresh.title if fresh and not reason else "",
            )
        if op not in VERBS:
            raise ValueError()
        obj = data.get("value", {})
        if not isinstance(obj, dict):
            raise ValueError()
        obj = json.loads(cfg.encode(obj))
        detail = self.validate(p, op, obj, now, session=s)
        token = secrets.token_hex(20)
        payload = dict(op=op, value=obj, detail=detail, epoch=self.d.policy.view(p)["epoch"])
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 90,
            "initiative",
            payload,
            self.d.revision.get(p, 0),
        )
        return dict(
            token=token, sensitive=op != "feedback", preview=p + "\n" + VERBS[op] + "\n" + detail
        )

    def rule_entry(self, p, i):
        j = pe.integer(i, 1)
        return next((r for r in self.rules(p) if r[0] == j), None)

    def event(self, p, i):
        row = self.db.execute(
            "SELECT * FROM initiative_log WHERE project=? AND id=?", (p, pe.integer(i, 1))
        ).fetchone()
        if not row:
            raise ValueError()
        return row

    def validate(self, p, op, obj, now, *, session=None):
        if op == "release" and self.d.policy.stopped:
            return "Die bisherigen Projekte bleiben auf Stufe 0. Geräte und Regeln bleiben gesperrt."
        if op == "erase":
            return "Löscht Ziele, Routinen, Bewertungen, Profileinstellungen und Verlauf dieses Projekts. Angelegte Aufgaben und Termine bleiben erhalten."
        if op == "voiceStyle":
            if not self.d.manual_setup_eligible(p, session) or set(obj) != {"person", "style"}:
                raise ValueError()
            person = next((v for v in self.people(p) if v["person"] == obj["person"]), None)
            style = cfg.voice(obj["style"])
            if not person or style["cap"] or style["hints"]:
                raise ValueError()
            # A dormant preference must never replace a separate voice grant.
            previous = person["style"]
            if previous and (previous["cap"] or previous["hints"]):
                raise ValueError()
            return (f"{person['name']} · Stufe 0\n" + cfg.prompt(style)
                    + "\nNur Stil speichern. Keine Aktivierung und keine Zusatzhinweise.")
        self.d.policy.manual_require(p, "initiative", 2)
        q, active, _ = self.config(p)
        rules = self.rules(p)
        if op == "configure":
            new = cfg.configure(obj)
            if not self.allowed(p, new) or new["timer"] and not self.timer(p, new["timer"]):
                raise ValueError()
            lines = [cfg.describe(new)]
            for v in self.people(p):
                if v["style"] and v["style"]["cap"]:
                    lines.append(
                        f"Stimmprofil {v['name']} · Stufe {v['style']['cap']}"
                    )
            for _, kind, r, step in rules:
                if kind == "goal" and step >= len(r["steps"]):
                    continue
                lines.append(
                    ("Aktiv · " if self.permitted(p, new, kind, r) else "Gesperrt · ")
                    + cfg.describe_rule(kind, r)
                )
            return "\n\n".join(lines)
        if op == "remove":
            row = self.rule_entry(p, obj["id"])
            if not row:
                raise ValueError()
            return cfg.describe_rule(row[1], row[2])
        if not active or not self.allowed(p, q):
            raise ValueError()
        if op == "resume":
            return "Manuelle Ruhepause beenden. Reguläre Ruhezeiten gelten weiter."
        if op in ("routine", "goal", "adopt"):
            if len(rules) >= 32:
                raise ValueError()
            kind = op
            if op == "adopt":
                event = self.event(p, obj["id"])
                if not q["learn"] or event["family"] != "habit" or event["vote"] < 0:
                    raise ValueError()
                obj = json.loads(event["payload"])["suggestion"]
                kind = "routine"
            spec = cfg.rule(kind, obj, now)
            if not self.permitted(p, q, kind, spec) or any(
                k == kind and r == spec for _, k, r, _ in rules
            ):
                raise ValueError()
            return cfg.describe_rule(kind, spec) + (
                "\nNur Simulation." if q["simulate"] else "\nIm Aktivbetrieb freigeben."
            )
        if op == "next":
            row = self.rule_entry(p, obj["id"])
            if not row or row[1] != "goal" or row[3] >= len(row[2]["steps"]):
                raise ValueError()
            r, n = row[2], row[3]
            if not self.permitted(p, q, "goal", r):
                raise ValueError()
            return (
                r["title"]
                + "\nErledigt · "
                + r["steps"][n]
                + ("\nDanach · " + r["steps"][n + 1] if n + 1 < len(r["steps"]) else "\nZiel erreicht.")
            )
        if op == "feedback" and q["learn"]:
            row = self.event(p, obj["id"])
            if pe.integer(obj["vote"], -1, 1) == 0 or row["vote"]:
                raise ValueError()
            return (
                signals.FAMILY[row["family"]]
                + " · "
                + ("Hilfreich" if obj["vote"] == 1 else "Weniger solche Hinweise")
            )
        if op == "voice":
            person = next((v for v in self.people(p) if v["person"] == obj["person"]), None)
            style = cfg.voice(obj["style"])
            if not person or style["cap"] > person["level"] or style["cap"] > q["cap"]:
                raise ValueError()
            return (
                f"{person['name']} · Stufe {style['cap']}\n"
                + cfg.prompt(style)
                + (
                    "\nNeutrale Hinweise bei direkter Ansprache"
                    if style["hints"]
                    else "\nKeine Zusatzhinweise"
                )
            )
        raise ValueError()

    def commit(self, p, s, a, data):
        op, obj = a["op"], a["value"]
        now = int(time.time())
        epoch = self.d.policy.view(p)["epoch"]
        if (
            s.get("project") != p
            or self.d.front.remote
            or s.get("private")
            or a["epoch"] != epoch
            or self.validate(p, op, obj, now, session=s) != a["detail"]
        ):
            raise ValueError()
        if op != "feedback":
            authority.credentials(self.d.front, data.get("code", ""))
        with self.db:
            if op == "release":
                self.db.execute("DELETE FROM emergency")
            elif op == "erase":
                self.erase(p)
            elif op == "configure":
                self.halt(p)
                q = cfg.configure(obj)
                self.db.execute(
                    """INSERT INTO initiative(project,active,epoch,config) VALUES(?,1,?,?)
                    ON CONFLICT(project) DO UPDATE SET active=1,epoch=excluded.epoch,config=excluded.config""",
                    (p, epoch, cfg.encode(q)),
                )
                if not q["learn"]:
                    self.db.execute("DELETE FROM initiative_habits WHERE project=?", (p,))
                    self.db.execute("UPDATE initiative_log SET vote=0 WHERE project=?", (p,))
                if not q["health"]:
                    self.db.execute("DELETE FROM initiative_meter WHERE project=?", (p,))
            elif op in ("goal", "routine", "adopt"):
                if op == "adopt":
                    obj = json.loads(self.event(p, obj["id"])["payload"])["suggestion"]
                    op = "routine"
                rule = cfg.rule(op, obj, now)
                self.db.execute(
                    "INSERT INTO initiative_rules(project,kind,data) VALUES(?,?,?)",
                    (p, op, cfg.encode(rule)),
                )
            elif op == "remove":
                self.db.execute("DELETE FROM initiative_rules WHERE project=? AND id=?", (p, obj["id"]))
            elif op == "next":
                self.db.execute(
                    "UPDATE initiative_rules SET step=step+1 WHERE project=? AND id=?", (p, obj["id"])
                )
            elif op == "feedback":
                self.db.execute(
                    "UPDATE initiative_log SET vote=? WHERE project=? AND id=?",
                    (obj["vote"], p, obj["id"]),
                )
            elif op in ("voice", "voiceStyle"):
                self.db.execute(
                    "INSERT OR REPLACE INTO initiative_voice VALUES(?,?,?)",
                    (p, obj["person"], cfg.encode(cfg.voice(obj["style"]))),
                )
            elif op == "resume":
                self.db.execute("UPDATE initiative SET snooze=0 WHERE project=?", (p,))
            else:
                raise ValueError()
        if op == "release":
            self.d.policy.stopped = False
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        self.d.schedule.log(p, "Eigeninitiative", VERBS[op])
        return {"text": VERBS[op] + " · bestätigt."}

    def pause(self, p, minutes):
        with self.db:
            if hasattr(self.d,"life"):
                self.d.life.halt(p)
            if minutes is None:
                self.halt(p)
                label = "Eigeninitiative pausiert"
            else:
                until = int(time.time()) + 60 * pe.integer(minutes, 5, 1440)
                self.db.execute("UPDATE initiative SET snooze=? WHERE project=?", (until, p))
                label = "Ruhe bis " + pe.stamp(until)
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        self.d.schedule.log(p, "Eigeninitiative", label)
        return {"text": label}
