"""JARVIS 6.0. Only the authenticated project desk may commit a local change."""

import asyncio
from collections import defaultdict
import json
import os
import secrets
import time
from .. import authority, memory, personal as pe, workspace
from ..delegation import evidence as ev
from ..delegation.runner import ERRORS
from ..delegation.spec import DAY, clean, cost, dump, fields
from . import coach, practice, twin

NAMES = {
    "node": "Merkmal speichern",
    "remove": "Merkmal entfernen",
    "apply": "Variante übernehmen",
    "restore": "Modellstand wiederherstellen",
    "cad": "Baugruppe einlesen",
    "copyCad": "Baugruppe als Projekteingabe kopieren",
    "remember": "Erinnerung speichern",
    "forget": "Erinnerung löschen",
    "offer": "Änderungssignal anbieten",
    "accept": "Änderungssignal annehmen",
    "unlink": "Verknüpfung aufheben",
    "watch": "Projektbegleitung ändern",
    "learn": "Fähigkeit aktivieren",
    "activate": "Version erneut testen und aktivieren",
    "retire": "Version entfernen",
    "retest": "Aktive Version prüfen · bei Abweichung sperren und geprüften Vorgänger suchen",
    "vote": "Bewertung speichern",
    "erase": "Werkstattdaten löschen",
    "summary": "Projektabschluss speichern",
}
MODELS = {"node", "remove", "apply", "cad", "restore"}


class Lab:
    def __init__(self, d):
        self.d, self.db = d, d.db
        self.db.executescript(coach.SCHEMA)
        self.enabled = os.getenv("B1_PARTNER_ENABLED", "true") == "true" and not d.front.remote
        self.jobs = defaultdict(set)
        self.meter = coach.Meter()
        self.lock = asyncio.Lock()
        self.cursor = 0
        self.last = 0

    def abort(self, p):
        for t in tuple(self.jobs.get(p, ())):
            if not t.done():
                t.cancel()
        for s in self.d.front.sessions.values():
            if s.get("project") == p:
                s.pop("practice60", None)
                if s.get("deskPending") and s["deskPending"][3] == "partner":
                    s.pop("deskPending", None)
        self.db.execute("DELETE FROM partner_signals WHERE project=?", (p,))
        self.db.execute("DELETE FROM partner_links WHERE project=? OR target=?", (p, p))

    def erase(self, p):
        self.abort(p)
        self.db.execute("DELETE FROM inventory_links WHERE project=?", (p,))
        for t in coach.TABLES:
            self.db.execute(f"DELETE FROM {t} WHERE project=?", (p,))
        self.db.execute("DELETE FROM alerts WHERE project=? AND title='Projektbegleitung'", (p,))
        self.meter.by_project.pop(p, None)

    def measure(self, p, task, start, ok):
        if self.enabled and not self.d.initiative.private(p) and self.d.policy.limit(p, "partner") >= 2:
            self.meter.note(p, task, start, ok)

    def event(self, p, topic, body):
        self.db.execute(
            "INSERT INTO partner_events(project,stamp,topic,body) VALUES(?,?,?,?)",
            (p, int(time.time()), topic, body[:30000]),
        )
        self.db.execute(
            "DELETE FROM partner_events WHERE project=? AND id NOT IN (SELECT id FROM partner_events WHERE project=? ORDER BY id DESC LIMIT 100)",
            (p, p),
        )

    def ensure(self, p, n=1, s=None):
        d = self.d
        if not self.enabled or d.front.remote or d.policy.stopped or d.initiative.private(p):
            raise ValueError()
        if s is not None and (
            s.get("project") != p
            or s.get("private")
            or s.get("expiry", float("inf")) <= time.monotonic()
        ):
            raise ValueError()
        for k in ("partner", "memory"):
            d.policy.manual_require(p, k, n)

    def guard(self, p, n, s=None):
        self.ensure(p, n, s)
        epoch = self.d.policy.view(p)["epoch"]
        token = s.setdefault("partnerSession", secrets.token_urlsafe(16)) if s is not None else None

        def check():
            self.ensure(p, n, s)
            if (
                self.d.policy.view(p)["epoch"] != epoch
                or s is not None
                and s.get("partnerSession") != token
            ):
                raise ValueError()

        return check

    async def tracked(self, p, title, coro):
        task = asyncio.current_task()
        self.jobs[p].add(task)
        start = time.monotonic()
        passed = False
        try:
            result = await coro
            passed = result.get("passed", True) if isinstance(result, dict) else True
            return result
        except asyncio.CancelledError:
            if self.d.plan.closing:
                raise
            raise ValueError("Unterbrochen") from None
        finally:
            self.jobs[p].discard(task)
            self.measure(p, title, start, passed)

    def people(self, p):
        hub = getattr(self.d.front, "speakers", None)
        if not hub or not getattr(hub, "vault", None):
            return []
        return [
            dict(person=r.ident, name=r.name)
            for r in hub.vault.profiles(p)
            if {"partner", "context"}.issubset(r.rights)
        ]

    def state(self, p):
        empty = dict(
            available=self.enabled,
            rev=0,
            rows=[],
            versions=[],
            notes=[],
            links=[],
            skills=[],
            events=[],
            people=[],
            subscribed=False,
            health={},
        )
        if not self.enabled:
            return empty
        if min(
            self.d.policy.manual_limit(p, k) for k in ("partner", "memory")
        ) < 1 or self.d.initiative.private(p):
            empty["health"] = coach.health(self.d, p, public=True)
            return empty
        empty["health"] = coach.health(self.d, p)
        rev, rows = twin.read(self.db, p)
        people = self.people(p)
        skills = []
        if self.d.policy.manual_limit(p, "practice") >= 1:
            for v in self.db.execute(
                "SELECT * FROM partner_skills WHERE project=? ORDER BY id DESC", (p,)
            ):
                spec = json.loads(v["spec"])
                skills.append(
                    dict(
                        id=v["id"],
                        name=v["name"],
                        status=v["status"],
                        version=v["version"],
                        cap=spec["cap"],
                        original=spec["tests"][0][0],
                        key=spec["recipe"]["key"],
                        night=spec["night"],
                        passed=v["passed"],
                        failed=v["failed"],
                        checked=v["checked"],
                        valid=v["epoch"] == self.d.policy.view(p)["epoch"],
                        tools=spec["tools"],
                    )
                )
        return dict(
            empty,
            rev=rev,
            rows=list(self.d.inventory.project_rows(p, rows).values()),
            people=people,
            skills=skills,
            versions=[
                dict(r)
                for r in self.db.execute(
                    "SELECT id,title,stamp FROM partner_models WHERE project=? ORDER BY id DESC", (p,)
                )
            ],
            notes=[dict(r, stale=r["expires"] <= time.time()) for r in coach.notes(self.db, p)],
            links=[
                dict(r)
                for r in self.db.execute(
                    "SELECT id,project,target,name,consent FROM partner_links WHERE project=? OR target=?",
                    (p, p),
                )
            ],
            subscribed=bool(
                self.db.execute("SELECT 1 FROM partner_signals WHERE project=?", (p,)).fetchone()
            ),
            events=coach.history(self.db, p),
        )

    def model(self, p, op, a):
        rev, rows = twin.read(self.db, p)
        if rev != pe.integer(a["rev"]):
            raise ValueError()
        after = dict(rows)
        notes = []
        if op == "node":
            data = a["row"]
            name = twin.label(data["name"])
            if name in rows and name in self.d.inventory.links(p):
                # Live quantities must never become part of a new historical version.
                data = dict(data, stock=rows[name]["stock"])
            r = twin.node(self.d, p, data)
            after[r["name"]] = r
            if (
                r["name"] in rows
                and r["value"] != rows[r["name"]]["value"]
                and any(v["driver"] == r["name"] for v in rows.values())
            ):
                raise ValueError("Für dieses Maß Variante verwenden")
        elif op == "remove":
            del after[twin.label(a["name"])]
        elif op == "restore":
            after = twin.read(self.db, p, pe.integer(a["id"], 1))[1]
        elif op == "cad":
            twin.from_cad(self.d, p, a, after)
        elif op == "apply":
            proposal = twin.variant(rows, twin.label(a["name"]), a["value"])
            if proposal["errors"]:
                raise ValueError()
            after = proposal["rows"]
            twin.check_axes(self.d, p, rev, rows, after)
            notes = ["Manuell prüfen · " + v for v in proposal["manual"]]
        twin.check(after)
        changes = twin.delta(rows, after)
        if not changes:
            raise ValueError("Keine Änderung")
        return after, "\n".join(
            [f"Modell #{rev} · Nur Projektzwilling, Originaldateien bleiben erhalten.", *changes, *notes]
        )

    def preview(self, p, s, op, a):
        d = self.d
        self.ensure(p, 2, s)
        i = a.get("id")
        if op in MODELS:
            return self.model(p, op, a)
        if op == "copyCad":
            return twin.cad_copy(d, p, a)
        if op == "erase":
            return (
                None,
                "Modelle, Erinnerungen, Verknüpfungen, Fähigkeiten und Messwerte entfernen. Bestehende Ausgaben bleiben erhalten.",
            )
        if op == "summary":
            d.policy.manual_require(p, "delegation", 1)
            text = twin.snapshot(d, p, twin.read(self.db, p)[1])
            return text, text
        if op == "remember":
            fields(a, ("person", "topic", "kind", "value", "reason", "days", "context"))
            who = a["person"]
            if who and who not in {r["person"] for r in self.people(p)}:
                raise ValueError()
            if a["kind"] not in twin.KINDS or type(a["context"]) != bool or not isinstance(who, str):
                raise ValueError()
            if a["context"] and a["kind"] == "Annahme":
                raise ValueError()
            row = dict(
                person=who,
                topic=clean(a["topic"], 72),
                kind=a["kind"],
                value=clean(a["value"], 240),
                reason=clean(a["reason"], 240),
                days=pe.integer(a["days"], 1, 3650),
                context=a["context"],
            )
            exists = self.db.execute(
                "SELECT * FROM partner_notes WHERE project=? AND person=? AND topic=?",
                (p, who, row["topic"]),
            ).fetchone()
            if not exists and len(coach.notes(self.db, p, who)) >= 80:
                raise ValueError()
            return row, ("Ersetzt · " + exists["value"] + "\n" if exists else "") + dump(row)
        if op == "forget":
            r = self.db.execute(
                "SELECT * FROM partner_notes WHERE project=? AND id=?", (p, pe.integer(i, 1))
            ).fetchone()
            if not r:
                raise ValueError()
            return i, r["topic"] + " · " + r["value"]
        if op == "watch":
            enabled = a["enabled"]
            if type(enabled) != bool:
                raise ValueError()
            if enabled:
                self.ensure(p, 3, s)
                for k in ("rules", "initiative"):
                    d.policy.require(p, k, 3)
            return enabled, (
                "Hinweise im Aktivbetrieb der Eigeninitiative, höchstens einmal pro Stunde."
                if enabled
                else "Hinweise beenden."
            )
        if op == "offer":
            target = memory.project(a["target"])
            if target == p or target not in d.projects():
                raise ValueError()
            name = twin.label(a["name"])
            r = twin.read(self.db, p)[1][name]
            if (
                self.db.execute("SELECT COUNT(*) FROM partner_links WHERE project=?", (p,)).fetchone()[0]
                >= 40
            ):
                raise ValueError()
            return (
                target,
                name,
                ev.fingerprint(r),
            ), f"Nur Name und Änderungssignal für {target} · {name}. Annahme im Ziel erforderlich."
        if op in ("accept", "unlink"):
            r = self.db.execute(
                "SELECT * FROM partner_links WHERE id=? AND (project=? OR target=?)",
                (pe.integer(i, 1), p, p),
            ).fetchone()
            if (
                not r
                or op == "accept"
                and (
                    r["target"] != p
                    or r["consent"] is not None
                    or r["epoch"] != d.policy.view(r["project"])["epoch"]
                )
            ):
                raise ValueError()
            return i, f"{r['project']} → {r['target']} · {r['name']} · Nur Änderungssignal"
        if op == "vote":
            r = self.db.execute(
                "SELECT * FROM partner_events WHERE project=? AND id=?", (p, pe.integer(i, 1))
            ).fetchone()
            vote = pe.integer(a["rating"], -1, 1)
            if not r or r["feedback"] or not vote:
                raise ValueError()
            return (i, vote), r["topic"] + (" · hilfreich" if vote > 0 else " · ungenau")
        if op == "learn":
            e = s.get("practice60")
            if (
                not e
                or e["project"] != p
                or e["epoch"] != d.policy.view(p)["epoch"]
                or e["end"] <= time.monotonic()
                or e["token"] != a["token"]
            ):
                raise ValueError()
            spec = e["spec"]
            practice.rights(d, p, spec["recipe"]["steps"], spec["cap"])
            for name, sha in spec["sources"].items():
                if workspace.digest(d.files.read(p, name)) != sha:
                    raise ValueError()
            return spec, e["preview"]
        if op in ("activate", "retire", "retest"):
            d.policy.manual_require(p, "practice", 2)
            v = practice.version(self.db, p, i, op == "retest")
            if op == "activate":
                spec = v["spec"]
                if v["status"] == "Gesperrt":
                    raise ValueError()
                practice.rights(d, p, spec["recipe"]["steps"], spec["cap"])
            return v, v["name"] + f" · Version {v['version']}\n" + dump(v["spec"])
        raise ValueError()

    async def demo(self, p, s, a, check):
        if self.lock.locked():
            raise ValueError()
        fields(a, ("name", "key", "steps", "example", "expected", "expected2", "cap", "night"))
        v = practice.prepare(self.d, p, a)
        s.pop("practice60", None)
        async with self.lock:
            proof = await practice.trial(self.d, p, v, check)
        check()
        token = secrets.token_urlsafe(24)
        preview = (
            "Lokaler Test ohne Ablage · "
            + v["name"]
            + "\n"
            + proof
            + "\nWerkzeuge, Verfahren und Obergrenze\n"
            + dump(v)
        )
        s["practice60"] = dict(
            project=p,
            epoch=self.d.policy.view(p)["epoch"],
            end=time.monotonic() + 300,
            token=token,
            spec=v,
            preview=preview,
        )
        return dict(text=preview, trial=token)

    async def request(self, p, s, data):
        op = data["verb"]
        a = data.get("value", {})
        if not isinstance(a, dict):
            raise ValueError()
        check = self.guard(p, 1, s)
        d = self.d
        if op == "analyze":
            d.policy.manual_require(p, "plan", 1)
            return await self.tracked(p, "Problemlösung", coach.solve(d, p, a, check))
        if op == "simulation":
            self.ensure(p, 2, s)
            return await self.tracked(p, "Lernprobe", self.demo(p, s, a, check))
        if op == "dimensions":
            self.ensure(p, 2, s)
            comparison, _ = twin.linked_model(d, p, a)
            return comparison
        if op in ("previewModel", "modelCatalog"):
            check = self.guard(p, 2, s)
            return await self.tracked(p, "Modellansicht", twin.preview_model(d, p, a, check, catalog=op=="modelCatalog"))
        if op == "build":
            self.ensure(p, 2, s)
            return twin.design(d, p, a)
        if op == "diagnose":
            from ..operations import diagnostics

            for k in ("desktop", "docker"):
                d.policy.manual_require(p, k, 1)
            return diagnostics(d.files.root)
        if op == "discover":
            d.policy.manual_require(p, "practice", 1)
            return dict(options=practice.samples(a["steps"]))
        if op == "inspect":
            rev, rows = twin.read(self.db, p)
            return dict(text=twin.snapshot(d, p, rows),
                        issues=coach.suggestions(d, p, rows, include_stock=False))
        if op == "notes":
            person = a["person"]
            if person and person not in [r["person"] for r in self.people(p)]:
                raise ValueError()
            return dict(
                notes=[
                    dict(r, stale=r["expires"] <= time.time()) for r in coach.notes(self.db, p, person)
                ]
            )
        if op == "diff":
            rev, rows = twin.read(self.db, p, pe.integer(a["id"], 1))
            return dict(text="\n".join(twin.delta(rows, twin.read(self.db, p)[1])) or "Aktueller Stand.")
        if op == "details":
            d.policy.manual_require(p, "practice", 1)
            return dict(text=dump(practice.version(self.db, p, a["id"])["spec"]))
        if op not in NAMES:
            raise ValueError()
        value, preview = self.preview(p, s, op, a)
        token = secrets.token_hex(20)
        payload = dict(
            op=op,
            args=json.loads(dump(a)),
            epoch=d.policy.view(p)["epoch"],
            proof=ev.fingerprint([value, preview]),
        )
        s["deskPending"] = (p, token, time.monotonic() + 90, "partner", payload, d.revision.get(p, 0))
        return dict(token=token, preview=p + "\n" + NAMES[op] + "\n" + preview, sensitive=True)

    async def commit(self, p, s, payload, data):
        d = self.d
        epoch = d.policy.view(p)["epoch"]
        if epoch != payload["epoch"]:
            raise ValueError()
        authority.credentials(d.front, data.get("code", ""))
        op, a = payload["op"], payload["args"]
        check = self.guard(p, 2, s)
        v, text = self.preview(p, s, op, a)
        if ev.fingerprint([v, text]) != payload["proof"]:
            raise ValueError()
        if op == "copyCad":
            check()
            d.files.upload(p, v["path"], v["body"].encode())
            d.revision[p] = d.revision.get(p, 0) + 1
            return dict(text="Projektkopie angelegt. Jetzt die Maße einlesen · " + v["path"], path=v["path"])
        if op == "retest":
            return await self.tracked(p, "Regressionstest", self.regression(p, a["id"], check))
        if op == "activate":
            if self.lock.locked():
                raise ValueError()
            async with self.lock:
                await self.tracked(p, "Versionsprüfung", practice.trial(d, p, v["spec"], check))
            check()
            if v != practice.version(d.db, p, v["id"]):
                raise ValueError()
        now = int(time.time())
        key = 0
        with self.db:
            if op in MODELS:
                key = twin.save(self.db, p, v, NAMES[op], now)
                for node in self.d.inventory.links(p).keys() - v.keys():
                    self.db.execute("DELETE FROM inventory_links WHERE project=? AND node=?", (p, node))
            elif op == "erase":
                practice.pause_old(d, p, None, 0)
                self.erase(p)
            elif op == "remember":
                self.db.execute(
                    "DELETE FROM partner_notes WHERE project=? AND person=? AND topic=?",
                    (p, v["person"], v["topic"]),
                )
                key = self.db.execute(
                    """INSERT INTO partner_notes(project,person,topic,kind,value,reason,stamp,expires,context)
                     VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        p,
                        v["person"],
                        v["topic"],
                        v["kind"],
                        v["value"],
                        v["reason"],
                        now,
                        now + v["days"] * DAY,
                        v["context"],
                    ),
                ).lastrowid
            elif op == "forget":
                self.db.execute("DELETE FROM partner_notes WHERE project=? AND id=?", (p, v))
            elif op == "watch":
                self.db.execute("DELETE FROM partner_signals WHERE project=?", (p,))
                if v:
                    self.db.execute(
                        "INSERT INTO partner_signals(project,epoch,notice,seen) VALUES(?,?,0,'')",
                        (p, epoch),
                    )
            elif op == "offer":
                key = self.db.execute(
                    """INSERT INTO partner_links(project,target,name,proof,epoch,stamp)
                     VALUES(?,?,?,?,?,?)""",
                    (p, *v, epoch, now),
                ).lastrowid
            elif op == "accept":
                self.db.execute(
                    "UPDATE partner_links SET consent=? WHERE id=? AND target=?", (epoch, v, p)
                )
            elif op == "unlink":
                self.db.execute(
                    "DELETE FROM partner_links WHERE id=? AND (project=? OR target=?)", (v, p, p)
                )
            elif op == "vote":
                self.db.execute(
                    "UPDATE partner_events SET feedback=? WHERE project=? AND id=?", (v[1], p, v[0])
                )
                if v[1] < 0:
                    self.db.execute(
                        "UPDATE partner_signals SET mute=? WHERE project=?", (now + 7 * DAY, p)
                    )
            elif op == "learn":
                key = practice.register(d, p, v, now)
                s.pop("practice60", None)
            elif op == "activate":
                key = v["id"]
                practice.activate(d, p, key)
            elif op == "retire":
                if v["status"] == "Aktiv":
                    practice.pause_old(d, p, v["name"], 0)
                self.db.execute("DELETE FROM partner_skills WHERE project=? AND id=?", (p, v["id"]))
            elif op != "summary":
                raise ValueError()
            if op not in ("erase", "vote"):
                self.event(
                    p,
                    NAMES[op],
                    text if op == "summary" else "Am Gerät bestätigt" + (f" · #{key}" if key else ""),
                )
        if op in ("forget", "remember", "erase"):
            from .. import knowledge

            for other in self.d.front.sessions.values():
                if other.get("project") == p:
                    knowledge.reset(other)
        d.revision[p] = d.revision.get(p, 0) + 1
        return dict(text="Bestätigt · " + NAMES[op], id=key)

    async def manual(self, p, s, row, source, result):
        b = self.d.board
        q = row["spec"]
        i = row["id"]
        check = self.guard(p, 2, s)
        until = time.monotonic() + q["seconds"]

        def guard():
            check()
            latest = b.get(p, i)
            b.require(p, q)
            if (
                latest["rev"] != row["rev"]
                or latest["state"] != "Prüfen"
                or q["due"] <= time.time()
                or time.monotonic() >= until
                or b.pressure(q, int(time.time()), True)
                or ev.capture(self.d, p, q)["signature"] != source["signature"]
            ):
                raise ValueError()

        if self.lock.locked() or i in b.running:
            raise ValueError()
        task = asyncio.current_task()
        b.running[i] = task
        try:
            async with self.lock, asyncio.timeout(q["seconds"]):
                guard()
                artifacts = await practice.execute(self.d, p, row, result, guard)
                guard()
                if result["issues"]:
                    raise ValueError()
                row["used"] += cost(q)
                b.publish(p, row, source, result, artifacts, "owner", int(time.time()), False, True)
            return dict(text="Geprüft und abgelegt.")
        except asyncio.CancelledError:
            raise ValueError("Angehalten") from None
        finally:
            b.running.pop(i, None)

    async def regression(self, p, i, check, auto=False):
        if self.lock.locked():
            raise ValueError()
        v = practice.version(self.db, p, i, True)
        spec = v["spec"]
        level = 4 if auto else 2
        if auto and not spec["night"]:
            raise ValueError()

        def verify():
            check()
            if (
                v != practice.version(self.db, p, i, True)
                or v["epoch"] != self.d.policy.view(p)["epoch"]
            ):
                raise ValueError()
            practice.rights(self.d, p, spec["recipe"]["steps"], level)
            if auto and (not self.d.front.governor.idle() or self.d.board.running):
                raise ValueError()

        verify()
        fallback = 0
        passed = True
        async with self.lock:
            try:
                await practice.trial(self.d, p, spec, verify)
            except practice.Mismatch:
                passed = False
                # A fallback must itself have an explicit unattended test grant and current evidence.
                if spec["night"] and self.d.automation:
                    prev = self.db.execute(
                        """SELECT id FROM partner_skills WHERE project=? AND name=? AND version<?
                        AND status='Geprüft' AND epoch=? ORDER BY version DESC LIMIT 1""",
                        (p, v["name"], v["version"], v["epoch"]),
                    ).fetchone()
                    if prev:
                        older = practice.version(self.db, p, prev[0])
                        old = older["spec"]
                        if (
                            old["night"]
                            and old["cap"] <= spec["cap"]
                            and set(old["tools"]) <= set(spec["tools"])
                        ):
                            try:
                                practice.rights(self.d, p, old["recipe"]["steps"], 4)
                                await practice.trial(self.d, p, old, verify)
                                if older == practice.version(self.db, p, prev[0]):
                                    fallback = prev[0]
                            except ERRORS:
                                pass
            verify()
            text = "Regressionstest bestanden." if passed else "Abweichung erkannt. Version gesperrt."
            with self.db:
                self.db.execute(
                    """UPDATE partner_skills SET checked=?,passed=passed+?,failed=failed+?,status=?
                    WHERE project=? AND id=?""",
                    (
                        int(time.time()),
                        int(passed),
                        int(not passed),
                        "Aktiv" if passed else "Gesperrt",
                        p,
                        i,
                    ),
                )
                if not passed:
                    practice.pause_old(self.d, p, v["name"], 0)
                    if fallback:
                        practice.activate(self.d, p, fallback)
                        text += f" Geprüfte Vorversion #{fallback} aktiv. Aufträge bleiben pausiert."
                self.event(p, "Regressionstest", f"{v['name']} v{v['version']} · " + text)
            self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return dict(text=text, passed=passed, fallback=fallback)

    async def tick(self):
        if (
            not self.enabled
            or self.d.policy.stopped
            or not self.d.automation
            or self.lock.locked()
            or self.d.board.running
            or self.d.ops.running
            and any(self.d.ops.running.values())
            or self.d.plan.executing
            or self.d.issuing
        ):
            return
        now = int(time.time())
        if not self.d.front.governor.idle():
            return
        for (p,) in self.db.execute("SELECT project FROM partner_signals").fetchall():
            if not self.d.initiative.private(p):
                coach.notice(self.d, p, twin.read(self.db, p)[1], now)
        # One version per idle cycle. Skip unapproved or outdated grants before any tool work.
        for i, p, raw, epoch in self.db.execute(
            """SELECT id,project,spec,epoch FROM partner_skills
          WHERE status='Aktiv' AND checked<? ORDER BY id<=?,id""",
            (now - DAY, self.cursor),
        ).fetchall():
            if epoch != self.d.policy.view(p)["epoch"] or not json.loads(raw)["night"]:
                continue
            if self.d.initiative.private(p):
                continue
            self.cursor = i
            if now - self.last < 900:
                return
            check = self.guard(p, 4)
            self.d.policy.require(p, "rules", 4)
            self.last = now
            await self.tracked(p, "Automatischer Test", self.regression(p, i, check, True))
            return

    async def loop(self):
        while not self.d.plan.closing:
            await asyncio.sleep(90)
            try:
                await self.tick()
            except ERRORS:
                self.d.error = "Werkstatt prüfen. Test nicht abgeschlossen."
