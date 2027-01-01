"""JARVIS 7.0. Only an authenticated local owner can turn a suggestion into a grant."""

import asyncio
import json
import os
import secrets
import time

from .. import authority, shelf, worldlab, manual, storage
from ..delegation import spec
from ..nodes import catalog as c
from ..nodes.home import manifest
from ..speakers.profiles import normal
from . import model, objects, stations
from .regulation import Regulator
from .terminal import Displays

LABEL = {
    "correct": "Eintrag korrigieren",
    "portable": "USB-Paket für Terminal ausgeben",
    "installed": "USB-Rückmeldung am Gerät prüfen",
    "session": "Arbeitsplatz vorbereiten",
    "remember": "Eintrag speichern",
    "forget": "Eintrag entfernen",
    "teach": "Geprüfte Vorführung übernehmen",
    "restore": "Frühere Vorführung wieder aktivieren",
    "retire": "Vorführung löschen",
    "control": "Zielregelung starten",
    "pair": "Terminal koppeln",
    "station": "Festgerät bearbeiten",
    "transfer": "Arbeitsstand weitergeben",
    "finish": "Fortschritt speichern und Arbeit beenden",
    "repair": "Lokale Zuordnungen reparieren",
}


class World:
    def __init__(self, d):
        self.d, self.db = d, d.db
        self.enabled = os.getenv("B1_WORLD_ENABLED", "true") == "true" and not d.front.remote
        self.db.executescript(model.SCHEMA)
        stations.migrate(self.db)
        self.active = {}
        self.control = Regulator(self)
        self.displays = Displays(self)
        self.lastcheck = 0
        self.requests = asyncio.Lock()

    def epoch(self, p):
        return self.d.policy.view(p)["epoch"]

    def level(self, p, *tools):
        if (
            not self.enabled
            or self.d.front.remote
            or self.d.policy.stopped
            or self.d.initiative.private(p)
        ):
            return 0
        # Passive views must not advertise speaker, room sharing or automatic
        # operation rights on the basis of an interactive login.
        automated = {"rules", "initiative", "speakers", "roomnet", "regulation"}
        # A temporary terminal is itself a separate user of the project.
        # Fixed registration and a manual USB export have their own checks.
        delegated = tools == ("terminals",) or automated.intersection(tools)
        limit = self.d.policy.limit if delegated else self.d.policy.manual_limit
        return min(limit(p, t) for t in ("world", "memory", *tools))

    def valid(self, p, s):
        return bool(
            self.level(p)
            and s.get("project") == p
            and not s.get("private")
            and s.get("expiry", float("inf")) > time.monotonic()
            and ("browser" not in s or self.d.front.session_valid(s))
            and any(row is s for row in self.d.front.sessions.values())
        )

    def require(self, p, n, *tools):
        if self.level(p, *tools) < n:
            raise ValueError("Keine Freigabe")

    def log(self, p, body):
        self.db.execute(
            "INSERT INTO world_events(project,stamp,body) VALUES(?,?,?)",
            (p, int(time.time()), body[:240]),
        )
        self.db.execute(
            "DELETE FROM world_events WHERE project=? AND id NOT IN (SELECT id FROM world_events WHERE project=? ORDER BY id DESC LIMIT 100)",
            (p, p),
        )

    def stop(self, p, reason="Arbeitsplatz gestoppt", *, preserve_rooms=False):
        if hasattr(self.d, "life"):
            self.d.life.stop(p, preserve_rooms=preserve_rooms)
        self.control.stop(p, reason)
        self.active.pop(p, None)
        self.displays.drop(p, preserve_rooms=preserve_rooms)
        for s in self.d.front.sessions.values():
            if s.get("project") == p:
                for k in ("worldDraft", "worldScan", "worldDemo", "worldKit", "worldInstruction"):
                    s.pop(k, None)
                if s.get("deskPending") and s["deskPending"][3] == "world":
                    s.pop("deskPending", None)
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return dict(text=reason + " · Übergaben und Regelung beendet.")

    def erase(self, p):
        self.stop(p)
        self.control.last.pop(p, None)
        for t in model.TABLES:
            self.db.execute(f"DELETE FROM {t} WHERE project=?", (p,))

    def references(self, p):
        self.require(p, 1, "vision")
        return list(model.items(self.db, p, reference=True))

    def lessons(self, p):
        if not self.level(p, "practice"):
            return []
        return [
            dict(id=i, name=n, version=v, recipe=json.loads(s), stamp=t, active=bool(active))
            for i, n, v, s, t, active in self.db.execute(
                "SELECT id,name,version,recipe,stamp,active FROM world_lessons WHERE project=? ORDER BY id DESC",
                (p,),
            )
        ]

    def retained(self, p, row):
        """Check the lifetime of a tab's workspace without giving the loop access."""
        admin = row.get("operator")
        if not admin:
            return bool(self.scene(p))
        if row["end"] <= time.monotonic() or row["epoch"] != self.epoch(p):
            return False
        try:
            admin.verify(self.d, p, row["session"])
        except (ValueError, KeyError, TypeError, *storage.ERRORS):
            return False
        return True

    def scene(self, p, g=None, *, preview=False):
        r = self.active.get(p)
        if (
            not r
            or (r.get("operator") and self.d.device_admin(p, r["session"]) is not r["operator"])
            or not self.valid(p, r["session"])
            or r["end"] <= time.monotonic()
            or r["epoch"] != self.epoch(p)
        ):
            return None
        # Reconstruct the view only from the current authorized sources. A change to
        # any step already handed off requires a new transfer.
        try:
            fresh = self.draft(p, r["args"], g)
        except (ValueError, TypeError, KeyError):
            return None
        if preview:
            return fresh
        if fresh["next"] != r["plan"]["next"]:
            self.displays.focus.pop(p, None)
        fresh["context"]["explicit"] = r["plan"]["context"]["explicit"]
        r["plan"] = fresh
        return fresh

    def draft(self, p, a, g=None):
        self.require(p, 1, "plan")
        c.fields(a, ("goal", "room", "mode", "minutes", "lesson"))
        goal, light = model.goal_and_range(a["goal"])
        room = a.get("room", "")
        minutes = c.integer(a.get("minutes", 30), 2, 180)
        lesson = c.integer(a.get("lesson", 0), 0, 2**31 - 1)
        cards = None
        if lesson:
            self.require(p, 2, "practice")
            (item,) = [r for r in self.lessons(p) if r["id"] == lesson and r["active"]]
            cards = worldlab.validate(item["recipe"]["cards"])
        plan = model.plan(g or model.graph(self.d, p), p, goal, room, a.get("mode", "auto"), cards)
        plan.update(minutes=minutes, lesson=lesson, light=light, request=a["goal"])
        return plan

    def issues(self, p):
        now = int(time.time())
        stale = self.db.execute(
            "SELECT COUNT(*) FROM world_items WHERE project=? AND expires<=?", (p, now)
        ).fetchone()[0]
        rooms = self.d.nodes.rooms(p)
        invalid = []
        if self.d.nodes.enabled and self.level(p, "home", "nodes"):
            invalid = [
                i
                for i, name in self.db.execute(
                    "SELECT id,room FROM world_items WHERE project=? AND room<>'' AND expires>?",
                    (p, now),
                )
                if name not in rooms
            ]
        return dict(expired=stale, unlinked=invalid)

    def state(self, p, s):
        level = self.level(p)
        setup = stations.can_configure(self, p, s)
        if not level or not self.valid(p, s):
            if setup:
                return dict(enabled=True, level=0, terminalSetup=True, **stations.panel(self, p, s))
            return dict(enabled=self.enabled, level=0)
        g = model.graph(self.d, p)
        issues = self.issues(p)
        plan = self.scene(p, g)
        return dict(
            enabled=True,
            level=level,
            terminalSetup=setup,
            manual=manual.active(self.d.policy, p),
            regulationLevel=self.level(p, "regulation"),
            graph=g,
            labels=worldlab.CARDS,
            modes={k: v[0] for k, v in model.MODES.items()},
            kinds=model.KINDS,
            plan=plan,
            draft=s.get("worldDraft"),
            instruction=s.pop("worldInstruction", {}).get("text"),
            regulation=self.control.view(p),
            lessons=self.lessons(p),
            **stations.panel(self, p, s),
            remaining=max(0, int(self.active[p]["end"] - time.monotonic())) if plan else 0,
            diagnostic=model.diagnostic(self.d, p, g),
            issues=issues,
            events=[
                dict(stamp=t, text=b)
                for t, b in self.db.execute(
                    "SELECT stamp,body FROM world_events WHERE project=? ORDER BY id DESC LIMIT 20", (p,)
                )
            ],
        )

    def query(self, p, parsed, s=None, ctx=None):
        from ..speakers import direct

        self.require(p, 1)
        op, arg = parsed
        personal = False
        if ctx:
            if "world" not in ctx.rights or ctx.previous or ctx.overlap or ctx.cap < 3:
                raise ValueError()
            ctx.check()
            personal = direct.allowed(ctx, "world")
            if personal and (ctx.project != p or (ctx.intent.arg, ctx.intent.value) != parsed):
                raise ValueError()
            self.require(p, 2 if personal else 3, "speakers")
        if op == "learn":
            self.require(p, 3 if ctx else 1, "practice")
            if (
                not s
                or not self.valid(p, s)
                or ctx
                and (ctx.source != "browser" or "partner" not in ctx.rights)
            ):
                raise ValueError()
            text = spec.clean(arg, 240)
            cards = worldlab.validate(worldlab.explain(text))
            s["worldInstruction"] = dict(text=text, end=time.monotonic() + 180)
            return (
                "Entwurf · "
                + " · ".join(worldlab.CARDS[k] for k in cards)
                + ". Bitte am B1 prüfen und testen."
            )
        if op == "where":
            self.require(p, 1, "nodes", "home")
            if personal:
                self.require(p, 2, "vision")
                for tool in ("home", "nodes"):
                    self.d.policy.require(p, tool, 3)
            elif ctx:
                self.require(p, 3, "vision", "nodes", "home")
            rows = [
                r
                for r in model.items(self.db, p)
                if r["kind"] == "location" and r["room"] and normal(r["subject"]) == normal(arg)
            ]
            if not rows:
                return "Kein bestätigter Ablageort im aktuellen Projekt."
            r = rows[0]
            if (
                ctx
                and ctx.stream
                and (
                    ctx.stream.grant.room != r["room"]
                    or not self.d.nodes.rooms(p).get(r["room"], {}).get("voice")
                )
            ):
                raise ValueError()
            return f"{r['subject']} · zuletzt bestätigt am {model.when(r['stamp'])} · {r['room']} {r['value']}. Der aktuelle Ort ist offen."
        if ctx and (ctx.stream or "delegation" not in ctx.rights):
            raise ValueError()
        if personal:
            self.require(p, 2, "plan", "delegation")
            if self.d.policy.limit(p, "delegation") < 3 and not direct.verified(ctx, "delegation"):
                raise ValueError()
        elif ctx:
            self.require(p, 3, "delegation", "plan")
        # A filtered voice preview must not change the active display or
        # reveal stock through a linked item from another project.
        graph = model.graph(self.d, p, own_only=True) if personal else None
        plan = self.scene(p, graph, preview=personal) if op == "next" else None
        q = None
        if not plan:
            q = dict(goal=arg or "Arbeitsstand", mode="auto")
            plan = self.draft(p, q, graph)
        if ctx:
            required = set(plan["step_tools"][0]) if plan["step_tools"] else set()
            if plan["context"]["mode"] == "day":
                required.update(("tasks", "calendar"))
            if not required.issubset(ctx.rights):
                raise ValueError()
            if personal:
                for tool in required:
                    if self.d.policy.limit(p, tool) < 3 and not direct.verified(ctx, tool):
                        raise ValueError()
            else:
                self.require(p, 3, *required)
        if s is not None and q and not personal:
            s["worldDraft"] = q
        overview = plan["context"]["title"] + " · " + p + ". "
        if plan["context"]["unclear"]:
            overview += "Tätigkeit bitte prüfen. "
        return (
            overview
            + (plan["next"] or ["Kein offener Auftragsschritt hinterlegt."])[0]
            + ". Vorschau im Arbeitsplatz. Geräte bleiben unverändert."
        )

    def note(self, p, s, a, correction=False):
        c.fields(a, ("subject", "kind", "value", "room", "days", "scan", "relation"))
        kind = a["kind"]
        if kind not in model.KINDS:
            raise ValueError()
        room = a.get("room", "")
        if room and (not self.level(p, "home", "nodes") or room not in self.d.nodes.rooms(p)):
            raise ValueError()
        subject = spec.clean(a["subject"], 62)
        value = spec.clean(a["value"], 260)
        days = c.integer(a.get("days", 30), 1, 730)
        relation = spec.clean(a["relation"], 52) if kind == "link" else model.KINDS[kind]
        if kind == "location":
            self.require(p, 2, "home", "nodes")
            if not room:
                raise ValueError()
        origin = "Besitzer"
        descriptor = None
        if kind == "reference" or a.get("scan"):
            self.require(p, 2, "vision")
            scan = s["worldScan"]
            if (
                scan["p"] != p
                or scan["end"] <= time.monotonic()
                or scan["id"] != a["scan"]
                or scan["epoch"] != self.epoch(p)
            ):
                raise ValueError()
            if kind == "reference":
                if len(self.references(p)) >= 40:
                    raise ValueError()
                descriptor = scan["descriptor"]
                origin = "Markierter Ausschnitt"
            elif kind == "location" and scan["candidate"] == subject:
                origin = "Bestätigter Bildvergleich"
            else:
                raise ValueError()
        if (
            not correction
            and self.db.execute("SELECT count(*) FROM world_items WHERE project=?", (p,)).fetchone()[0]
            >= 200
        ):
            raise ValueError()
        return dict(
            kind=kind,
            subject=subject,
            relation=relation,
            value=value,
            room=room,
            origin=origin,
            days=days,
            descriptor=descriptor,
        )

    def preview(self, p, s, op, a):
        setup = (op in ("station", "pair") and stations.can_configure(self, p, s))
        if op not in LABEL or not (setup or self.valid(p, s)):
            raise ValueError()
        if not setup:
            self.require(p, 2)
        if op == "session":
            self.require(p, 2, "plan")
            plan = self.draft(p, a)
            if plan["context"]["unclear"]:
                raise ValueError("Tätigkeit auswählen")
            # Bind to documents, milestones and evidence. Telemetry is always re-read.
            result = dict(
                plan=plan,
                detail=f"{plan['goal']} · {plan['context']['title']} · {plan['minutes']} min\n"
                + "\n".join(
                    f"{r['title']} · " + (" / ".join(r["lines"]) or "keine Daten")
                    for r in plan["phases"]
                )
                + "\nNur Arbeitsansicht. Eine laufende Übergabe endet. Geräte und Dateien bleiben unverändert.",
            )
        elif op in ("remember", "finish", "correct"):
            old = None
            if op == "correct":
                c.fields(a, ("id", "note"))
                (old,) = [
                    r for r in model.items(self.db, p) if r["id"] == c.integer(a["id"], 1, 2**31 - 1)
                ]
                if old["kind"] == "reference":
                    self.require(p, 2, "vision")
                if old["kind"] == "location":
                    self.require(p, 2, "home", "nodes")
                value = self.note(p, s, a["note"], True)
            else:
                value = self.note(p, s, a)
            if op == "finish" and (not self.scene(p) or value["kind"] != "checkpoint"):
                raise ValueError()
            result = dict(
                note=value,
                detail=("Vorher · " + c.dump(old) + "\nDanach · " if old else "")
                + c.dump({k: v for k, v in value.items() if k != "descriptor"})
                + ("\nNur Bildmerkmale speichern." if value["descriptor"] else ""),
            )
        elif op == "forget":
            c.fields(a, ("id",))
            row = self.db.execute(
                "SELECT subject,value FROM world_items WHERE project=? AND id=?",
                (p, c.integer(a["id"], 1, 2**31 - 1)),
            ).fetchone()
            if not row:
                raise ValueError()
            result = dict(detail=row[0] + " · " + row[1])
        elif op in ("teach", "restore", "retire"):
            self.require(p, 2, "practice")
            if op == "teach":
                c.fields(a, ("trial",))
                trial = s["worldDemo"]
                if (
                    trial["id"] != a["trial"]
                    or trial["end"] <= time.monotonic()
                    or trial["p"] != p
                    or trial["epoch"] != self.epoch(p)
                ):
                    raise ValueError()
                if len(self.lessons(p)) >= 60:
                    raise ValueError()
                result = dict(
                    name=trial["name"],
                    recipe=trial["recipe"],
                    detail=trial["name"] + " · " + c.dump(trial["recipe"]),
                )
            else:
                c.fields(a, ("id",))
                (row,) = [r for r in self.lessons(p) if r["id"] == c.integer(a["id"], 1, 2**31 - 1)]
                result = dict(
                    name=row["name"],
                    recipe=row["recipe"],
                    detail=row["name"] + " v" + str(row["version"]) + " · " + c.dump(row["recipe"]),
                )
        elif op in ("portable", "installed"):
            c.fields(a, ("device", "checked", "version", "receipt"))
            self.require(p, 3, "terminals", "firmware")
            h = self.d.nodes
            r = h.get(p, a["device"])
            dev = r["device"]
            h.require(p, 3, r, "firmware")
            if (
                not c.flag(a["checked"])
                or r["rule"]
                or h.usb
                or dev in h.lease
                or dev in h.trials
                or dev in h.jobs
                or self.control.reserved(p, dev)
            ):
                raise ValueError()
            m = h.release(r, a["version"])
            info = f"{r['name']} · {dev} · {m['version']} · SHA-256 {m['sha']}"
            if op == "installed":
                kit = s["worldKit"]
                if (
                    kit["p"] != p
                    or kit["epoch"] != self.epoch(p)
                    or kit["generation"] != r["generation"]
                    or kit["version"] != a["version"]
                    or kit["end"] <= time.monotonic()
                    or not secrets.compare_digest(
                        c.digest(c.token(a["receipt"], 24).encode()), kit["receipt"]
                    )
                ):
                    raise ValueError()
                info += "\nGerät bleibt bis zum erfolgreichen Rückmeldetest gesperrt."
            else:
                info += "\nFirmware enthält WLAN- und Geräteschlüssel. Nur auf einem vertrauenswürdigen Terminal verwenden. Paket mit Code ist offline nicht widerrufbar. Gerät wird pausiert."
            result = dict(release=manifest(m), generation=r["generation"], detail=info)
        elif op == "control":
            result = self.control.preview(p, a)
        elif op == "station":
            result = stations.preview(self, p, s, a)
        elif op in ("pair", "transfer"):
            result = self.displays.validate(p, s, op, a)
        elif op == "repair":
            c.fields(a, ())
            issues = self.issues(p)
            result = dict(
                issues=issues,
                detail="Abgelaufene Einträge entfernen und ungültige Raumverweise lösen · "
                + c.dump(issues),
            )
        else:
            raise ValueError()
        return result

    def signature(self, p, op, a, result):
        if op == "control":
            result = {k: result[k] for k in ("config", "proof")}
        if op == "session":
            plan = result["plan"]
            result = dict(plan, phases=[r for r in plan["phases"] if r["key"] != "measure"])
        return c.digest([p, op, a, result, self.epoch(p)])

    async def request(self, p, s, data):
        if not self.valid(p, s):
            if data.get("verb") in ("view", "pulse", "pair", "station", "stationRevoke") and stations.can_configure(self, p, s):
                if data["verb"] in ("view", "pulse"):
                    return self.state(p, s)
            elif data.get("verb") == "view":
                return dict(level=0, enabled=self.enabled)
            else:
                raise ValueError()
        op = data["verb"]
        a = data.get("value", {})
        if op == "view":
            return self.state(p, s)
        if op == "stationRevoke":
            return stations.revoke(self, p, s, a)
        if op == "pulse":
            return dict(
                regulation=self.control.view(p),
                **stations.panel(self, p, s),
                active=bool(self.scene(p)),
            )
        if op == "image":
            self.require(p, 1, "vision")
            c.fields(a, ("image",))
            stamp = self.d.revision.get(p, 0)
            if self.requests.locked():
                raise ValueError()
            async with self.requests:
                descriptor, res = await objects.inspect(a["image"], self.references(p))
            if not self.valid(p, s) or self.d.revision.get(p, 0) != stamp:
                raise ValueError()
            self.require(p, 1, "vision")
            old = s.get("worldScan")
            if old and old["p"] == p and old["end"] > time.monotonic():
                res["change"] = 100 - objects.compare(old["descriptor"], descriptor)
                res["regions"] = objects.changes(old["descriptor"], descriptor)
            scan = secrets.token_urlsafe(18)
            s["worldScan"] = dict(
                id=scan,
                p=p,
                epoch=self.epoch(p),
                end=time.monotonic() + 180,
                descriptor=descriptor,
                candidate=res["candidate"],
            )
            return dict(res, scan=scan)
        if not isinstance(a, dict) or len(c.dump(a)) > 10000:
            raise ValueError()
        if op == "open":
            self.require(p, 2, "files")
            c.fields(a, ("id", "hash"))
            name, stamp, sha = self.db.execute(
                "SELECT name,stamp,hash FROM docs WHERE project=? AND id=?",
                (p, c.integer(a["id"], 1, 2**31 - 1)),
            ).fetchone()
            if not self.d.shelf.epoch(p) or sha != c.token(a["hash"], 64):
                raise ValueError()
            if stamp != "note":
                rev = self.d.revision.get(p, 0)
                data = await asyncio.to_thread(self.d.files.read, p, name)
                if rev != self.d.revision.get(p, 0) or not self.valid(p, s) or shelf.digest(data) != sha:
                    raise ValueError()
                self.require(p, 2, "files")
            rows = [
                dict(r)
                for r in self.db.execute(
                    "SELECT location,body FROM parts WHERE doc=? ORDER BY id LIMIT 6", (a["id"],)
                )
            ]
            if not rows:
                raise ValueError()
            return dict(name=name, rows=rows)
        if op == "design":
            plan = self.draft(p, a)
            s["worldDraft"] = a
            return dict(plan=plan)
        if op == "find":
            return dict(text=self.query(p, ("where", spec.clean(a["subject"], 62))))
        if op == "simulate":
            result = self.control.preview(p, a, True)
            return dict(text="Simulation ohne Gerätebefehl\n" + result["detail"] + "\n" + result["now"])
        if op == "trial":
            self.require(p, 1, "practice")
            c.fields(a, ("name", "cards", "description"))
            name = c.label(a["name"])
            description = spec.clean(a.get("description", ""), 360, True)
            cards = worldlab.validate(a["cards"] or worldlab.explain(description))
            if description and a["cards"] and worldlab.explain(description) != cards:
                raise ValueError("Ablauf weicht von der Vorführung ab")
            recipe = dict(cards=cards, description=description)
            stamp = self.d.revision.get(p, 0)
            s.pop("worldDemo", None)
            cases = await self.test(cards)
            if not self.valid(p, s) or self.d.revision.get(p, 0) != stamp:
                raise ValueError()
            code = secrets.token_urlsafe(18)
            s["worldDemo"] = dict(
                p=p, id=code, epoch=self.epoch(p), name=name, recipe=recipe, end=time.monotonic() + 300
            )
            return dict(trial=code, cases=cases, cards=cards)
        result = self.preview(p, s, op, a)
        token = secrets.token_urlsafe(24)
        payload = dict(op=op, args=a, proof=self.signature(p, op, a, result))
        s["deskPending"] = (p, token, time.monotonic() + 90, "world", payload, self.d.revision.get(p, 0))
        return dict(token=token, sensitive=True, preview=p + "\n" + LABEL[op] + "\n" + result["detail"])

    async def test(self, cards):
        if self.requests.locked():
            raise ValueError()
        job = dict(cards=cards, expected=cards)
        expected = worldlab.replay(job)
        async with self.requests, asyncio.timeout(25):
            actual = await shelf.application("world", c.dump(job).encode())
        if actual != expected:
            raise ValueError()
        return actual["cases"]

    async def commit(self, p, s, payload, data):
        op, a = payload["op"], payload["args"]
        result = self.preview(p, s, op, a)
        if payload["proof"] != self.signature(p, op, a, result):
            raise ValueError()
        authority.credentials(self.d.front, data.get("code", ""))
        rev = self.d.revision.get(p, 0)
        if op == "portable":
            resultKit = await self.d.nodes.call("build", "portable", **result["release"])
            if (
                self.d.revision.get(p, 0) != rev
                or self.signature(p, op, a, self.preview(p, s, op, a)) != payload["proof"]
            ):
                raise ValueError()
            file = c.token(resultKit["file"].removesuffix(".b1"), 24) + ".b1"
            code = c.token(resultKit["code"], 64)
            receipt = c.token(resultKit["receipt"], 64)
            ttl = c.integer(resultKit["expires"] - int(time.time()), 1, 600)
        if op in ("restore", "teach"):
            await self.test(result["recipe"]["cards"])
            if (
                self.d.revision.get(p, 0) != rev
                or self.signature(p, op, a, self.preview(p, s, op, a)) != payload["proof"]
            ):
                raise ValueError()
        now = int(time.time())
        self.d.revision[p] = rev + 1
        response = dict(text=LABEL[op] + " · bestätigt")
        with self.db:
            if op == "session":
                self.displays.focus.pop(p, None)
                self.active[p] = dict(
                    id=secrets.token_hex(16),
                    session=s,
                    operator=self.d.device_admin(p, s) if any(
                        self.d.policy.limit(p, t) < 2 for t in ("world", "memory", "plan")) else None,
                    args=dict(a, mode=result["plan"]["context"]["mode"]),
                    plan=result["plan"],
                    epoch=self.epoch(p),
                    end=time.monotonic() + result["plan"]["minutes"] * 60,
                )
                with manual.controls(self.d, p, s, direct=False):
                    self.d.life.capture(p, s, op, result["plan"])
                s.pop("worldDraft", None)
            elif op in ("remember", "finish", "correct"):
                if op == "correct":
                    self.db.execute("DELETE FROM world_items WHERE project=? AND id=?", (p, a["id"]))
                    self.displays.drop(p)
                r = result["note"]
                self.db.execute(
                    """INSERT INTO world_items(project,kind,subject,relation,value,room,origin,stamp,expires,descriptor)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        p,
                        r["kind"],
                        r["subject"],
                        r["relation"],
                        r["value"],
                        r["room"],
                        r["origin"],
                        now,
                        now + r["days"] * 86400,
                        c.dump(r["descriptor"]) if r["descriptor"] else "",
                    ),
                )
                s.pop("worldScan", None)
                if op == "finish":
                    with manual.controls(self.d, p, s, direct=False):
                        self.d.life.capture(p, s, op, self.active.get(p, {}).get("plan"), r)
                    self.stop(p, "Fortschritt gesichert", preserve_rooms=True)
            elif op == "forget":
                self.db.execute("DELETE FROM world_items WHERE project=? AND id=?", (p, a["id"]))
                self.stop(p, "Kontext widerrufen")
            elif op in ("teach", "restore", "retire"):
                name = result["name"]
                if op == "retire":
                    self.db.execute("DELETE FROM world_lessons WHERE project=? AND id=?", (p, a["id"]))
                else:
                    self.db.execute(
                        "UPDATE world_lessons SET active=0 WHERE project=? AND name=?", (p, name)
                    )
                    if op == "teach":
                        version = self.db.execute(
                            "SELECT COALESCE(max(version),0)+1 FROM world_lessons WHERE project=? AND name=?",
                            (p, name),
                        ).fetchone()[0]
                        self.db.execute(
                            "INSERT INTO world_lessons(project,name,version,recipe,stamp,active) VALUES(?,?,?,?,?,1)",
                            (p, name, version, c.dump(result["recipe"]), now),
                        )
                        s.pop("worldDemo", None)
                    else:
                        self.db.execute(
                            "UPDATE world_lessons SET active=1 WHERE project=? AND id=?", (p, a["id"])
                        )
                if self.active.get(p, {}).get("plan", {}).get("lesson"):
                    self.stop(p, "Vorführung geändert")
            elif op in ("portable", "installed"):
                h = self.d.nodes
                r = h.get(p, a["device"])
                if op == "portable":
                    h.pause(r, "USB-Übergabe · Rückmeldung ausstehend")
                    s["worldKit"] = dict(
                        p=p,
                        epoch=self.epoch(p),
                        end=time.monotonic() + ttl,
                        version=a["version"],
                        generation=r["generation"],
                        receipt=receipt,
                    )
                    response.update(file=file, kit=code, seconds=ttl)
                else:
                    s.pop("worldKit", None)
                    h.trial(r, a["version"], None)
            elif op == "control":
                self.control.start(p, s, result)
                response["text"] = "Freigabe erteilt. Messwert und Wirkung werden geprüft."
            elif op == "station":
                stations.apply(self, p, a, result)
            elif op in ("pair", "transfer"):
                response = self.displays.commit(p, s, op, a, result)
            elif op == "repair":
                self.db.execute("DELETE FROM world_items WHERE project=? AND expires<=?", (p, now))
                for i in result["issues"]["unlinked"]:
                    self.db.execute("UPDATE world_items SET room='' WHERE project=? AND id=?", (p, i))
                self.active.pop(p, None)
                self.displays.focus.pop(p, None)
            self.log(p, LABEL[op])
        return response

    def halt(self, p, kind, name=""):
        with self.db:
            if kind == "stop":
                self.displays.revoke(p)
                return self.stop(p)
            if kind == "off":
                self.d.life.disarm(p)
                self.control.stop(p, "Manuell beendet")
            elif kind == "disconnect":
                self.displays.revoke(p, name or None)
            else:
                raise ValueError()
            self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return dict(text="Freigabe widerrufen.")

    async def loop(self):
        if not self.enabled:
            return
        while True:
            await asyncio.sleep(2)
            now = time.monotonic()
            self.displays.prune()
            with self.db:
                for p in list(self.active):
                    if not self.retained(p, self.active[p]):
                        self.active.pop(p, None)
                        self.displays.focus.pop(p, None)
                for p, r in list(self.control.runs.items()):
                    if not self.valid(p, r["session"]) or now - r["last"] > 10 or now >= r["end"]:
                        self.control.stop(p, "Freigabe abgelaufen oder Überwachung fehlt")
                for s in self.d.front.sessions.values():
                    for k in ("worldScan", "worldDemo", "worldKit", "worldInstruction"):
                        if k in s and s[k]["end"] < now:
                            s.pop(k)
                if now - self.lastcheck >= 60:
                    self.lastcheck = now
                    self.db.execute("DELETE FROM world_items WHERE expires<=?", (int(time.time()),))

    async def shutdown(self):
        with self.db:
            for p in list(self.control.runs):
                self.control.stop(p, "B1 beendet")
        self.active.clear()
        await self.displays.close()
