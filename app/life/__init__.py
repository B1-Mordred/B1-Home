"""JARVIS 7.5. Owner-only personal assistance with short-lived delegated authority."""

import asyncio
import os
import secrets
import time

from .. import authority
from ..cameras.situations import quiet
from ..nodes import catalog as c
from ..world import model
from . import context, daily, rooms, routines
from . import journal as j

QUESTIONS = {
    "wo waren wir stehen geblieben",
    "wie weit bin ich mit meinen zielen",
    "was steht in meinem wochenplan",
    "was sollte ich als nächstes tun",
    "was habe ich zuletzt gemacht",
    "welche gewohnheiten hast du erkannt",
}

ACTIONS = {
    "goal": "Ziel anlegen",
    "watch": "Tägliche Zielprüfung einschalten",
    "progress": "Nächsten Meilenstein abschließen",
    "reschedule": "Termin und Wochenbudget ändern",
    "episode": "Erlebnis speichern",
    "correct": "Erlebnis korrigieren",
    "forget": "Alle Versionen endgültig löschen",
    "restore": "Alten Stand als neue Version übernehmen",
    "profile": "Stil und Hinweisgrenze festlegen · Lernwerte zurücksetzen",
    "feedback": "Rückmeldung verarbeiten",
    "follow": "Projekt begleiten",
    "feed": "Messwerte im Raum freigeben",
    "repair": "Sensorausfall überwachen",
    "house": "Haushalt koordinieren",
}
FAIL = (KeyError, ValueError, TypeError, AttributeError, ArithmeticError, IndexError, OSError)
TITLE = daily.TITLE


def goal_labels(goals):
    # The number disambiguates even identical plans, independent of the last edit.
    labels = {}
    for number, goal in enumerate(sorted(goals, key=lambda g: (g["body"]["created"], g["ref"])), 1):
        b = goal["body"]
        done = len(b["done"])
        step = b["steps"][done] if done < len(b["steps"]) else "abgeschlossen"
        labels[goal["ref"]] = " · ".join((
            f"{number}. {b['title']}", b["room"] or "Projektweit", step, model.when(b["due"])
        ))
    return labels


class Life:
    def __init__(self, d):
        self.d, self.db, self.h, self.w = d, d.db, d.nodes, d.world
        self.db.executescript(j.SCHEMA)
        self.enabled = os.getenv("B1_LIFE_ENABLED", "true") == "true"
        self.follow = {}
        self.house = {}
        self.testing = {}
        self.repairs = {}
        self.next_clean = 0

    def level(self, p, *tools):
        return self.w.level(p, "journey", *tools) if self.enabled else 0

    def valid(self, p, lease):
        return (
            self.level(p) >= 3
            and self.w.valid(p, lease["s"])
            and self.d.automation
            and self.w.epoch(p) == lease["epoch"]
            and time.monotonic() < lease["end"]
        )

    def quiet(self, p):
        cfg, _, snooze = self.d.initiative.config(p)
        now = time.time()
        return now < snooze or quiet((cfg["quietFrom"], cfg["quietTo"]), j.date(now).hour)

    def voices(self, p):
        hub = getattr(self.d.front, "speakers", None)
        if self.level(p, "speakers", "initiative", "habits") < 3 or not getattr(hub, "vault", None):
            return []
        return [
            dict(person=r["person"], name=r["name"], level=r["level"])
            for r in self.d.initiative.people(p)
            if r["style"] and r["style"]["cap"] >= 3
        ]

    def speaking(self, ctx):
        # Called only after Initiative.voice_settings has rechecked the recognized speaker and policy.
        p = ctx.project
        t = self.follow.get(p)
        if (
            not t
            or not t.get("voice")
            or not self.valid(p, t)
            or self.level(p, "speakers", "initiative", "habits") < 3
            or t["voice"]["person"] != ctx.ident
            or "initiative" not in ctx.rights
            or ctx.cap < 3
        ):
            return ""
        return self.style(p, t["s"])

    def style(self, p, s):
        if self.level(p, "habits") < 2 or not self.w.valid(p, s):
            return ""
        return j.STYLES[j.effective(j.profile(self.db, p))["style"]]

    def summary(self, p):
        goals = j.records(self.db, p, "goal") if self.level(p, "plan") else []
        labels = goal_labels(goals)
        numbers = {ref: i for i, ref in enumerate(labels, 1)}
        for goal in goals:
            goal["label"] = labels[goal["ref"]]
            goal["number"] = numbers[goal["ref"]]
        episodes = j.records(self.db, p, "episode")
        profile = j.profile(self.db, p) if self.level(p, "habits") else j.DEFAULT
        patterns = j.habits(episodes) if profile["learn"] and self.d.front.mind.learn else []
        graph = model.graph(self.d, p)
        if self.d.inventory.level(p):
            supply = list(self.d.inventory.items(p))
            graph["shortages"] = [f"{r['name']} · {r['buy']} {r['unit']}" for r in supply if r["buy"]]
        suggestions = j.forecast(
            goals, episodes, graph, int(time.time()), self.level(p, "habits") >= 4, patterns
        )
        if self.d.inventory.level(p):
            suggestions.extend([r["name"] + " · " + note for r in supply for note in r["advice"]][:4])
        return dict(
            goals=goals,
            watches=daily.watches(self, p) if self.level(p, "plan") else {},
            episodes=episodes,
            advice=suggestions,
            profile=profile,
            patterns=patterns,
            effective=j.effective(profile),
            rooms=graph["rooms"],
            docs=graph["docs"],
        )

    def answer(self, p, s, question):
        if not self.w.valid(p, s) or not self.level(p, "plan") or question not in QUESTIONS:
            raise ValueError()
        state = self.summary(p)
        if question == "welche gewohnheiten hast du erkannt":
            self.w.require(p, 1, "habits")
            rows = [
                f"{v['title']} · {v['room']} ab {v['hour']} Uhr an {v['days']} Tagen"
                for v in state["patterns"]
            ]
            return "\n".join(rows[:4]) or "Keine bestätigte Gewohnheit im aktuellen Projekt."
        if question in ("wo waren wir stehen geblieben", "was habe ich zuletzt gemacht"):
            rows = sorted((r["body"] for r in state["episodes"]), key=lambda e: e["when"], reverse=True)
            if not rows:
                return "Im aktuellen Projekt ist noch kein Erlebnis gespeichert."
            last = rows[0]
            text = model.when(last["when"]) + " · " + last["title"] + " · " + last["detail"]
            target = next((g for g in state["goals"] if g["ref"] == last["goal"]), None)
            if target and target["next"]:
                text += "\nNächster Schritt · " + target["next"]
            return text
        if question == "was sollte ich als nächstes tun":
            return "\n".join(state["advice"][:3]) or "Keine offene Empfehlung."
        rows = []
        for g in sorted(state["goals"], key=lambda x: x["body"]["due"]):
            b = g["body"]
            line = f"{b['title']} · {g['completed']}/{len(b['steps'])}"
            if g["next"]:
                line += f" · {g['next']} · {g['block']} min · bis " + model.when(b["due"])
                if g["late"]:
                    line += " · Zeitbudget knapp"
            rows.append(line)
        return "\n".join(rows[:8]) or "Keine Ziele im aktuellen Projekt."

    def state(self, p, s):
        state = self.summary(p)
        h = self.h
        v = self.d.vacuum
        devices = []
        for r in h.devices(p):
            level = h.level(p, r)
            if not level:
                continue
            try:
                h.ready(r)
            except ValueError:
                continue
            devices.append(
                dict(
                    device=r["device"],
                    name=r["name"],
                    room=r["room"],
                    level=level,
                    sensor=not c.outputs(r["spec"]),
                    active=r["device"] in self.repairs,
                    wh=round(r["stats"]["wh"], 2),
                )
            )

        def left(row):
            return max(0, round(row["end"] - time.monotonic())) if row else 0

        waiting = self.house.get(p)
        return dict(
            state,
            level=self.level(p),
            followLevel=self.level(p, "initiative", "habits", "plan"),
            policyEpoch=self.w.epoch(p),
            planEdit=self.level(p, "plan") >= 2,
            devices=devices,
            quiet=self.quiet(p),
            events=j.history(self.db, p),
            preference=j.get(self.db, p, "profile", "owner") if self.level(p, "habits") else None,
            following=left(self.follow.get(p)),
            voices=self.voices(p),
            house=waiting
            and dict(room=waiting["config"]["room"], state=waiting["state"], seconds=left(waiting)),
            repairs=[
                dict(name=t["name"], seconds=left(t), testing=dev in self.testing)
                for dev, t in list(self.repairs.items()) + list(self.testing.items())
                if t["p"] == p
            ],
            terminals=self.w.displays.state(p) if self.level(p, "roomnet", "terminals") >= 3 else [],
            vacuum=[
                dict(
                    name=r["device"],
                    armed=r["device"] in v.arms,
                    busy=r["device"] in v.jobs,
                    blocked=not v.idle(r),
                )
                for r in v.rows(p)
                if v.level(p, r) and self.level(p, "household")
            ],
            diagnostic=routines.diagnostics(self, p) if self.level(p, "repairs") else [],
        )

    def withdrawals(self, p, op, out):
        # Use the same scope for preview, confirmation proof and actual cancellation.
        profile = out["kind"] == "profile"
        goal = out["kind"] == "goal" and out["ref"] is not None
        complete = goal and len(out["body"]["steps"]) == len(out["body"]["done"])
        out["cancel_watches"] = (profile and op != "feedback") or (goal and (op != "progress" or complete))
        lines = []
        if op == "profile" and out["previous"]:
            old = j.profile(self.db, p)
            if all(old[k] == out["body"][k] for k in ("style", "learn", "rate", "days")):
                lines.append("Profil mit unveränderten Einstellungen erneuern.")
        if out["cancel_watches"]:
            active = daily.watches(self, p)
            refs = sorted(ref for ref in active if profile or ref == out["ref"])
            out["ending_watches"] = {ref: active[ref]["end"] for ref in refs}
            lines.append(f"Tägliche Prüfungen, die enden · {len(refs)}")
            if refs and self.level(p, "plan"):
                goals = goal_labels(j.records(self.db, p, "goal"))
                lines.extend("· " + goals.get(ref, "Ziel nicht mehr verfügbar") for ref in refs)
            if refs and op != "forget" and not complete:
                lines.append("Danach für jedes offene Ziel „Täglich prüfen“ neu bestätigen.")
        if profile and p in self.follow and self.valid(p, self.follow[p]):
            lease = self.follow[p]
            out["ending_follow"] = lease["end"]
            lines.append("Die laufende Begleitung endet.")
            if lease["capture"]:
                lines.append("Arbeitsbeginn und Abschluss werden dann nicht mehr automatisch erfasst.")
            if lease["optimize"]:
                lines.append("Auch die automatische Wochenplanung endet.")
            if lease.get("voice"):
                lines.append("Der Gesprächsstil gilt nicht mehr für das freigegebene Stimmprofil.")
            if op == "feedback":
                lines.append("Tägliche Zielprüfungen bleiben unverändert.")
            if op != "forget":
                lines.append("Bei Bedarf Dauer und Optionen neu prüfen und „Begleitung freigeben“ wählen.")
        return "".join("\n" + line for line in lines)

    def proof(self, p, s, op, a, now):
        if not self.w.valid(p, s) or self.level(p) < 2 or op not in ACTIONS:
            raise ValueError()
        if op in ("follow", "repair", "house") and (not self.d.automation or self.level(p) < 3):
            raise ValueError()
        if op == "feed":
            _, out = rooms.proof(self, p, s, a)
            detail = (
                out["room"]
                + " · "
                + a["name"]
                + "\n"
                + "\n".join(
                    row["name"] + " · " + ", ".join(rooms.LABELS[k] for k in row["fields"])
                    for row in out["selected"].values()
                )
            )
            detail += "\n" + (
                "Bewegungsabhängige Begrüßung und Hinweise" if out["hints"] else "Keine Begrüßung"
            )
            detail += " · bis zum Ende der Kopplung. Keine privaten Inhalte oder Gerätebefehle."
        elif op == "watch":
            out = daily.preview(self, p, a)
            if out["end"] <= int(time.time()):
                raise ValueError()
            detail = (
                out["title"]
                + " · bis "
                + model.when(out["end"])
                + f"\nEine lokale Prüfung pro Tag, auch nach Neustart. Bis zu {out['rate']} Hinweise pro Tag im Projekt. Keine Geräte, kein automatisches Lernen."
            )
        elif op == "follow":
            if not self.d.initiative.available():
                raise ValueError()
            self.w.require(p, 3, "initiative", "habits", "plan")
            c.fields(a, ("minutes", "capture", "optimize", "person"))
            out = dict(
                minutes=c.integer(a["minutes"], 5, 240),
                capture=c.flag(a["capture"]),
                optimize=c.flag(a["optimize"]),
            )
            if a.get("person"):
                (out["voice"],) = [r for r in self.voices(p) if r["person"] == a["person"]]
            if out["optimize"]:
                self.w.require(p, 4, "journey", "initiative", "habits", "plan")
            q = j.profile(self.db, p)
            if p in self.follow or not j.get(self.db, p, "profile", "owner"):
                raise ValueError()
            out["profile"] = q
            preview = self.summary(p)["advice"]
            detail = (
                (
                    "Stil auch für "
                    + out["voice"]["name"]
                    + " · Stufe "
                    + str(out["voice"]["level"])
                    + "\n"
                )
                if out.get("voice")
                else ""
            )
            detail += f"{out['minutes']} min · bis {j.effective(q)['rate']} Hinweise pro Tag · 30 min Abstand\n"
            detail += (
                "Arbeitsbeginn und Abschluss für " + str(q["days"]) + " Tage merken. "
                if out["capture"]
                else "Keine automatische Speicherung. "
            )
            detail += "Wochenaufteilung im Budget optimieren." if out["optimize"] else "Nur Hinweise."
            detail += "\nSimulation · " + (preview[0] if preview else "kein aktueller Hinweis")
        elif op == "repair":
            out = routines.repair(self, p, a)
            detail = f"{out['name']} · {out['room']} · {out['minutes']} min\nNur bei Verbindungsausfall. Ein Selbsttest der bereits geprüften Sensor-Firmware. Keine Ausgänge, kein Flashen."
        elif op == "house":
            out = routines.prepare(self, p, a)
            if out["minutes"] * 60 <= out["config"]["seconds"]:
                raise ValueError()
            detail = (
                out["detail"]
                + f"\nEinmalig innerhalb von {out['minutes']} min bei Belegung und Bedarf. Ruhezeit und Reinigung haben Vorrang. Kein Saugerstart."
            )
        else:
            out = j.prepare(
                self.db, p, op, a, self.h.rooms(p) if self.level(p, "nodes", "home") else {}, now
            )
            if out["kind"] == "profile":
                self.w.require(p, 2, "habits")
                if out["body"]["learn"] and op != "forget" and not self.d.front.mind.learn:
                    raise ValueError()
            if out["kind"] == "goal" or out["body"].get("goal"):
                self.w.require(p, 2, "plan")
            if out["end"] <= int(time.time()):
                raise ValueError()
            b = out["body"]
            if out["kind"] == "goal":
                detail = (
                    b["title"]
                    + " · "
                    + b["room"]
                    + " · "
                    + model.when(b["due"])
                    + f"\n{b['weekly']} min/Woche · {b['minutes']} min je Schritt\n"
                    + "\n".join(
                        ("✓ " if i < len(b["done"]) else "· ") + line
                        for i, line in enumerate(b["steps"])
                    )
                )
                if b["done"]:
                    detail += "\nLetzter Nachweis · " + b["done"][-1]["evidence"]
                if op in ("goal", "reschedule") and len(b["done"]) < len(b["steps"]):
                    plan = j.budget(b, now)
                    detail += f"\nNoch {plan['remaining']} min · bis zur Frist {plan['available']} min verfügbar"
                    if plan["late"]:
                        detail += f" · {plan['deficit']} min fehlen"
                    detail += "\nPrognose · " + model.when(plan["finish"])
            elif out["kind"] == "episode":
                detail = b["title"] + " · " + b["room"] + "\n" + b["detail"]
                if b["goal"]:
                    label = goal_labels(j.records(self.db, p, "goal")).get(b["goal"])
                    if label:
                        detail += "\nZiel · " + label
            else:
                eff = j.effective(b)
                detail = f"Stil {eff['style']} · maximal {eff['rate']} Hinweise/Tag · Lernen " + (
                    "an" if b["learn"] else "aus"
                )
            if op != "forget":
                detail += "\nAufbewahrung bis " + model.when(out["end"])
            detail += self.withdrawals(p, op, out)
        return out, detail, c.digest([p, self.w.epoch(p), op, a, out, detail])

    async def request(self, p, s, data):
        op = data["verb"]
        if not self.w.valid(p, s) or not self.level(p):
            if op == "view":
                return dict(level=0)
            raise ValueError()
        a = data.get("value", {})
        if not isinstance(a, dict) or len(c.dump(a)) > 10000:
            raise ValueError()
        if op == "view":
            return self.state(p, s)
        if op == "compare":
            return await context.compare(self, p, s, a)
        now = int(time.time())
        _, detail, proof = self.proof(p, s, op, a, now)
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 90,
            "life",
            dict(op=op, args=a, now=now, proof=proof),
            self.d.revision.get(p, 0),
        )
        return dict(preview=p + "\n" + ACTIONS[op] + "\n" + detail, token=token, sensitive=True)

    def commit(self, p, s, saved, data):
        op, a = saved["op"], saved["args"]
        out, _, proof = self.proof(p, s, op, a, saved["now"])
        if proof != saved["proof"]:
            raise ValueError()
        authority.credentials(self.d.front, data.get("code", ""))
        result = dict(text=ACTIONS[op] + " · bestätigt")
        with self.db:
            if op == "feed":
                client, checked = rooms.proof(self, p, s, a)
                rooms.grant(client, checked)
            elif op == "watch":
                self.db.execute(
                    "INSERT OR REPLACE INTO life_watch VALUES(?,?,?,?,0,?)",
                    (p, out["ref"], self.w.epoch(p), out["end"], "Erste Prüfung ausstehend"),
                )
            elif op in ("follow", "house", "repair"):
                t = dict(
                    out, p=p, s=s, epoch=self.w.epoch(p), end=time.monotonic() + out["minutes"] * 60
                )
                if op == "follow":
                    self.follow[p] = dict(t, next=0, steps=0)
                elif op == "house":
                    self.house[p] = dict(t, state="Freigegeben · warte auf Bedarf")
                else:
                    self.repairs[out["device"]] = t
            else:
                if out["kind"] == "profile":
                    self.follow.pop(p, None)
                    if "ending_follow" in out:
                        result["text"] += " · Begleitung beendet"
                if out["cancel_watches"]:
                    daily.cancel(self.db, p, out["ref"] if out["kind"] == "goal" else None)
                    if out["ending_watches"]:
                        result["text"] += f" · Tägliche Prüfungen beendet · {len(out['ending_watches'])}"
                if op == "forget":
                    self.db.execute(
                        "DELETE FROM life_records WHERE project=? AND ref=?", (p, out["ref"])
                    )
                else:
                    result["ref"] = j.put(self.db, p, out["kind"], out["body"], out["end"], out["ref"])
            detail = "Eigentümer bestätigt · " + str(
                out.get("name", a.get("name", j.KINDS.get(out.get("kind"), "B1")))
            )
            j.event(self.db, p, ACTIONS[op], detail)
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return result

    def capture(self, p, s, op, plan, note=None):
        t = self.follow.get(p)
        if (
            not t
            or t["s"] is not s
            or not t["capture"]
            or not self.valid(p, t)
            or self.level(p, "habits", "plan", "initiative") < 3
            or not j.get(self.db, p, "profile", "owner")
            or not plan
        ):
            return
        now = int(time.time())
        e = dict(
            when=now,
            room=plan.get("room", ""),
            title=plan["goal"],
            origin="Arbeitsplatz",
            detail=note["value"] if note else "Begonnen · " + plan["context"]["title"],
            goal="",
        )
        matches = [
            row["ref"] for row in j.records(self.db, p, "goal")
            if row["body"]["title"].casefold() == e["title"].casefold()
            and len(row["body"]["done"]) < len(row["body"]["steps"])
        ]
        candidate = matches[0] if len(matches) == 1 else ""
        session = self.w.active.get(p, {}).get("id")
        if op == "session":
            t["capture_goal"] = (session, candidate)
            e["goal"] = candidate
        elif session and t.get("capture_goal") == (session, candidate):
            # A finish must never migrate to a different goal after deletion or completion.
            e["goal"] = candidate
        j.put(self.db, p, "episode", e, now + t["profile"]["days"] * j.DAY)

    def review(self, p, t):
        needed = 4 if t["optimize"] else 3
        if (
            not self.valid(p, t)
            or self.level(p, "initiative", "habits", "plan") < needed
            or not j.get(self.db, p, "profile", "owner")
        ):
            raise ValueError()
        now = int(time.time())
        if t["next"] > now or self.quiet(p) or p in self.d.issuing:
            return
        t["next"] = now + 60
        if not self.d.front.governor.idle():
            return
        state = self.summary(p)
        if t["optimize"] and t["steps"] < 4:
            for g in sorted(state["goals"], key=lambda x: x["body"]["due"]):
                b = g["body"]
                if not g["next"]:
                    continue
                # Pull the next work block forward only within the approved weekly capacity.
                completed = sum(b["minutes"] for v in b["done"] if v["when"] > now - 7 * j.DAY)
                remaining = max(0, b["weekly"] - completed)
                minutes = min(remaining, g["block"])
                if not minutes:
                    continue
                hour = next(
                    (
                        x["hour"]
                        for x in state["patterns"]
                        if x["title"] == b["title"] and x["room"] == b["room"]
                    ),
                    None,
                )
                plan = dict(minutes=minutes, hour=hour, step=g["completed"], risk=g["late"])
                if b.get("allocation") != plan:
                    b.update(allocation=plan)
                    j.put(self.db, p, "goal", b, g["expires"], g["ref"])
                    j.event(
                        self.db,
                        p,
                        "Wochenplan",
                        f"{minutes} min für Schritt {g['completed'] + 1} · {remaining} min verfügbar · "
                        + ("Terminrisiko" if g["late"] else "im Zeitplan"),
                    )
                    t["steps"] += 1
                    self.d.revision[p] = self.d.revision.get(p, 0) + 1
                    break
        daily.notice(
            self.db,
            p,
            now,
            state["effective"]["rate"],
            state["advice"],
            "Offene Aufgaben, Fristen und Messwerte geprüft · Details in Persönliche Autonomie",
        )

    def disarm(self, p):
        t = self.house.pop(p, None)
        if t and t.get("run") and self.w.control.runs.get(p, {}).get("id") == t["run"]:
            self.w.control.stop(p, "Haushaltsfreigabe beendet")

    def end_test(self, dev, t):
        self.testing.pop(dev, None)
        if self.h.trials.get(dev) is t["trial"]:
            self.h.pause(self.h.get(t["p"], dev), "Reparatur beendet")

    def stop(self, p, *, preserve_rooms=False):
        self.follow.pop(p, None)
        self.disarm(p)
        for dev, t in list(self.repairs.items()):
            if t["p"] == p:
                self.repairs.pop(dev)
        for dev, t in list(self.testing.items()):
            if t["p"] == p:
                self.end_test(dev, t)
        for r in self.w.displays.clients.values():
            if r["p"] == p and not preserve_rooms:
                r.pop("feed", None)
        for s in self.d.front.sessions.values():
            if s.get("deskPending") and s["deskPending"][0] == p and s["deskPending"][3] == "life":
                s.pop("deskPending", None)

    def unwatch(self, p, ref):
        with self.db:
            daily.cancel(self.db, p, c.token(ref, 24))
            self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return dict(text="Tägliche Prüfung beendet.")

    def halt(self, p):
        with self.db:
            self.stop(p)
            daily.cancel(self.db, p)
            self.d.revision[p] = self.d.revision.get(p, 0) + 1
            if self.level(p) >= 2:
                j.event(self.db, p, "Stopp", "Begleitung, Raumdaten und Freigaben beendet")
        return dict(text="Persönliche Assistenz beendet. Separate Geräteaufträge bleiben bestehen.")

    def erase(self, p):
        self.stop(p)
        for table in j.TABLES:
            self.db.execute(f"DELETE FROM {table} WHERE project=?", (p,))
        self.db.execute("DELETE FROM alerts WHERE project=? AND title=?", (p, TITLE))

    def tick(self):
        if time.monotonic() >= self.next_clean:
            j.prune(self.db, int(time.time()))
            daily.check(self, int(time.time()))
            self.next_clean = time.monotonic() + 60
        for p, t in list(self.house.items()):
            try:
                routines.supervise(self, p, t)
            except FAIL:
                self.disarm(p)
                j.event(self.db, p, "Haushalt", "Beendet · Zeit, Geräte, Belegung oder Freigabe prüfen")
        for dev, t in list(self.repairs.items()):
            try:
                routines.recover(self, t["p"], dev, t)
            except FAIL:
                self.repairs.pop(dev, None)
                j.event(
                    self.db, t["p"], "Reparatur", "Sperre bleibt bestehen oder Überwachung abgelaufen"
                )
        for dev, t in list(self.testing.items()):
            try:
                r = self.h.get(t["p"], dev)
                if self.h.trials.get(dev) is not t["trial"]:
                    self.testing.pop(dev)
                    ok = r["state"] == "Bereit" and t["generation"] == r["generation"]
                    j.event(self.db, t["p"], "Selbsttest", "Erfolgreich" if ok else "Nicht bestätigt")
                elif not self.valid(t["p"], t):
                    self.end_test(dev, t)
            except FAIL:
                self.testing.pop(dev, None)
        for p, t in list(self.follow.items()):
            try:
                self.review(p, t)
            except FAIL:
                self.follow.pop(p, None)
        for r in list(self.w.displays.clients.values()):
            if "feed" in r and time.monotonic() - r["last"] > 12:
                r.pop("feed", None)

    def shutdown(self):
        for p in (
            set(self.follow)
            | set(self.house)
            | {r["p"] for t in (self.repairs, self.testing) for r in t.values()}
        ):
            self.stop(p)

    async def loop(self):
        while self.enabled:
            await asyncio.sleep(2)
            try:
                with self.db:
                    self.tick()
            except Exception:
                # A failed scheduler must not leave unattended authority alive.
                self.shutdown()
                raise
