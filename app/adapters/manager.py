"""Project library, supervised test reads and revocable in-memory monitoring."""

import asyncio
import json
import math
import os
import secrets
import time

from .. import authority, knowledge, storage
from ..discovery import active_projects
from ..nodes import catalog as c
from ..nodes import rpc
from . import lab
from . import protocol as v

SCHEMA = """
CREATE TABLE IF NOT EXISTS adapter_background(
 project TEXT, device TEXT, target TEXT, signature TEXT, epoch INTEGER,
 PRIMARY KEY(project,device));
CREATE TABLE IF NOT EXISTS adapter_docs(
 project TEXT, family TEXT, body TEXT, PRIMARY KEY(project,family));
CREATE TABLE IF NOT EXISTS adapter_library(
 project TEXT, family TEXT, revision INTEGER, signature TEXT, plan TEXT, origin TEXT,
 passed INTEGER, created INTEGER, PRIMARY KEY(project,family,revision), UNIQUE(project,signature));
"""
FAIL = (
    *knowledge.UNAVAILABLE,
    *storage.ERRORS,
    RuntimeError,
    IndexError,
    AttributeError,
    ArithmeticError,
    RecursionError,
)
DEFAULT = {c.digest(doc["family"]): v.describe(doc) for doc in v.BUILTINS}
INTERVAL = 60


class SensorWait(ValueError):
    def __init__(self, milliseconds):
        super().__init__(f"Bitte noch {math.ceil(milliseconds / 1000)} s bis zum nächsten Lesetest dieses Sensors warten. Keine neue Freigabe.")


class Workshop:
    def __init__(self, desk):
        self.d = desk
        self.db = desk.db
        self.db.executescript(SCHEMA)
        self.enabled = (
            desk.discovery.enabled
            and os.getenv("B1_ADAPTERS_ENABLED", "true") == "true"
            and os.getenv("B1_SKILLS_ENABLED", "true") == "true"
        )
        self.call = rpc.call
        self.test = lab.test
        self.catalog = {}
        self.updated = None
        self.busy = None
        self.defer = {}
        self.leases = {}
        self.notes = {}
        self.generation = {}
        self.inflight = set()
        self.read_after = {}
        self.io = asyncio.Lock()
        self.background = os.getenv("B1_HOME_AUTOMATION", "true") == "true"
        self.restoring_until = time.monotonic() + 90

    def level(self, p):
        if not self.enabled or self.d.plan.closing:
            return 0
        return min(
            self.d.discovery.level(p),
            self.d.policy.limit(p, "adapters"),
            self.d.policy.limit(p, "plan"),
        )

    def automatic(self, p):
        return (
            self.level(p) >= 4
            and self.d.automation
            and self.d.policy.limit(p, "rules") >= 4
        )

    def background_allowed(self, p):
        return (
            self.background
            and self.automatic(p)
            and self.d.policy.limit(p, "house") >= 4
        )

    def abort(self, p, ident=None):
        def match(key):
            return key[0] == p and (ident is None or key[1] == ident)

        if ident is None:
            self.db.execute("DELETE FROM adapter_background WHERE project=?", (p,))
        else:
            self.db.execute(
                "DELETE FROM adapter_background WHERE project=? AND device=?",
                (p, ident),
            )
        target = (p, ident)
        self.generation[target] = self.generation.get(target, 0) + 1
        for store in self.leases, self.notes:
            for key in list(store):
                if match(key):
                    del store[key]
        for key in list(self.defer):
            if key[0] == p:
                del self.defer[key]

    def erase(self, p):
        self.abort(p)
        for table in ("adapter_docs", "adapter_library"):
            self.db.execute(f"DELETE FROM {table} WHERE project=?", (p,))

    def marker(self, p, ident=None):
        return (
            self.d.policy.view(p)["epoch"],
            self.generation.get((p, None), 0),
            self.generation.get((p, ident), 0),
        )

    def documents(self, p):
        docs = DEFAULT.copy()
        for family, body in self.db.execute(
            "SELECT family,body FROM adapter_docs WHERE project=?", (p,)
        ):
            docs[family] = v.validate(json.loads(body))
        return docs

    def versions(self, p, family=None):
        sql = "SELECT family,revision,signature,plan,origin,passed,created FROM adapter_library WHERE project=?"
        args = (p,)
        if family is not None:
            sql += " AND family=?"
            args += (family,)
        result = []
        for fam, rev, sig, body, origin, passed, created in self.db.execute(
            sql + " ORDER BY revision DESC", args
        ):
            plan = json.loads(body)
            if plan.get("version") != v.VERSION:
                continue
            if (
                c.digest(v.check(plan)) != sig
                or c.digest(plan["document"]["family"]) != fam
                or passed != 7 + 10 * len(plan["mapping"])
            ):
                raise ValueError()
            result.append(
                {
                    "family": fam,
                    "rev": rev,
                    "digest": sig,
                    "plan": plan,
                    "origin": origin,
                    "passed": passed,
                    "created": created,
                }
            )
        return result

    def manual(self, p, s):
        return bool(s and self.level(p) < 3 and self.can_import(p, s) and self.d.device_admin(p, s))

    async def manual_catalog(self, p, s):
        # The reader returns only cached, passive announcements. Never read a
        # sensor merely because the owner opened the directory.
        if (self.manual(p, s) and not self.io.locked()
                and (self.updated is None or time.monotonic() - self.updated >= 5)
                and self.db.execute("SELECT 1 FROM discovery_labels WHERE project=? AND kind='unknown' LIMIT 1",
                                    (p,)).fetchone()):
            await self.refresh()

    def targets(self, p, *, manual=None):
        level = 1 if manual else self.level(p)
        if (
            self.updated is None
            or not 0 <= time.monotonic() - self.updated < 20
            or not level
        ):
            return {}
        state = self.d.discovery.state(p, setup=manual)
        if state["status"] != "ready":
            return {}
        return {
            r["id"]: (r, self.catalog[r["id"]])
            for r in state["devices"]
            if r["kind"] == "unknown"
            and r["online"]
            and not r["managed"]
            and (r["saved"] or level >= 2)
            and r["id"] in self.catalog
        }

    async def refresh(self):
        try:
            async with self.io:
                hints = await self.call("sensor", "catalog")
            if not isinstance(hints, dict) or len(hints) > 64:
                raise ValueError()
            for ident, row in hints.items():
                c.token(ident, 64)
                c.fields(row, ("binding", "family", "suffix"))
                c.token(row["binding"], 64)
                c.token(row["family"], 64)
                c.token(row["suffix"], 4)
            self.catalog = hints
            self.updated = time.monotonic()
        except FAIL:
            self.updated = None
            self.catalog = {}

    def current(self, p, family, doc):
        return next(
            (r for r in self.versions(p, family) if r["plan"]["document"] == doc), None
        )

    async def develop(self, p, doc):
        """One model job at a time. Never publish after revocation or project change."""
        family = c.digest(v.validate(doc)["family"])
        epoch = self.marker(p)

        def allowed():
            projects = active_projects(self.d.front)
            return (
                self.level(p) >= 2
                and self.marker(p) == epoch
                and self.d.automation
                and self.d.policy.limit(p, "rules") >= 2
                and p in projects
                and self.documents(p).get(family) == doc
                and any(
                    t["family"] == family and (r["saved"] or len(projects) == 1)
                    for r, t in self.targets(p).values()
                )
            )

        if self.busy or not allowed() or self.current(p, family, doc):
            return
        self.busy = (p, family)
        try:
            plan, origin = await lab.design(self.d.plan, doc)
            if not allowed():
                return
            report = await self.test(plan)
            if not allowed() or report != {
                "digest": c.digest(plan),
                "passed": 7 + 10 * len(plan["mapping"]),
            }:
                raise ValueError()
            with self.db:
                rev = self.db.execute(
                    "SELECT coalesce(max(revision),0)+1 FROM adapter_library WHERE project=? AND family=?",
                    (p, family),
                ).fetchone()[0]
                self.db.execute(
                    "INSERT INTO adapter_library VALUES(?,?,?,?,?,?,?,?)",
                    (
                        p,
                        family,
                        rev,
                        report["digest"],
                        c.dump(plan),
                        origin,
                        report["passed"],
                        int(time.time()),
                    ),
                )
                self.db.execute(
                    "DELETE FROM adapter_library WHERE project=? AND family=? AND revision<=?",
                    (p, family, rev - 8),
                )
                self.d.schedule.log(
                    p, "Adapter", f"{doc['family']} · Version {rev} simuliert"
                )
            self.defer.pop((p, family), None)
        finally:
            self.busy = None

    async def build_next(self):
        projects = active_projects(self.d.front)
        for p in sorted(projects):
            if (
                self.level(p) < 2
                or not self.d.automation
                or self.d.policy.limit(p, "rules") < 2
            ):
                continue
            docs = self.documents(p)
            for r, target in self.targets(p).values():
                # Never assign unowned discovery work to an arbitrary project.
                if not r["saved"] and len(projects) != 1:
                    continue
                family = target["family"]
                doc = docs.get(family)
                if (
                    not doc
                    or self.defer.get((p, family), 0) > time.monotonic()
                    or self.current(p, family, doc)
                ):
                    continue
                try:
                    await self.develop(p, doc)
                except FAIL:
                    self.defer[p, family] = time.monotonic() + 60
                return

    async def builds(self):
        while self.enabled:
            try:
                await self.build_next()
            except FAIL:
                pass
            await asyncio.sleep(5)

    def background_rows(self):
        return list(
            self.db.execute(
                "SELECT project,device,target,signature,epoch FROM adapter_background"
            )
        )

    def restore(self):
        for p, ident, proof, digest, epoch in self.background_rows():
            key = (p, ident)
            if key in self.leases or key in self.inflight:
                continue
            try:
                if not self.background_allowed(p) or epoch != self.marker(p)[0]:
                    raise ValueError()
                if (
                    ident not in self.targets(p)
                    and time.monotonic() < self.restoring_until
                ):
                    continue
                if len(self.leases) >= 8:
                    raise ValueError()
                (version,) = [v for v in self.versions(p) if v["digest"] == digest]
                grant = dict(
                    target=proof,
                    version=version,
                    monitor=True,
                    permanent=True,
                    epoch=self.marker(p, ident),
                    session=None,
                    next=0,
                )
                self.verify(p, ident, grant)
                self.leases[key] = grant
            except FAIL:
                with self.db:
                    self.abort(p, ident)
                    self.d.schedule.log(
                        p,
                        "Adapter",
                        "Dauerfreigabe ungültig oder Sensor fehlt · gestoppt",
                    )

    def verify(self, p, ident, grant):
        manual = grant.get("manual")
        if manual:
            if grant["monitor"] or grant["permanent"] or not self.manual(p, manual):
                raise ValueError()
        elif grant.get("permanent") and grant["session"] is None:
            if (
                not self.background_allowed(p)
                or not self.db.execute(
                    "SELECT 1 FROM adapter_background WHERE project=? AND device=? AND target=? AND signature=? AND epoch=?",
                    (
                        p,
                        ident,
                        grant["target"],
                        grant["version"]["digest"],
                        grant["epoch"][0],
                    ),
                ).fetchone()
            ):
                raise ValueError()
        else:
            self.d.discovery.check(p, grant["session"])
            if not any(s is grant["session"] for s in self.d.front.sessions.values()):
                raise ValueError()
        if (
            (not manual and self.level(p) < 3)
            or self.marker(p, ident) != grant["epoch"]
            or grant["monitor"]
            and not self.automatic(p)
        ):
            raise ValueError()
        row, target = self.targets(p, manual=manual)[ident]
        if (
            not row["saved"]
            or c.digest([row, target]) != grant["target"]
            or not any(
                r["digest"] == grant["version"]["digest"]
                for r in self.versions(p, target["family"])
            )
        ):
            raise ValueError()
        return target

    def wait_ms(self, p, ident):
        return max(0, math.ceil((self.read_after.get((p, ident), 0) - time.monotonic()) * 1000))

    async def read(self, p, ident, grant):
        async with self.io:
            hint = self.verify(p, ident, grant)
            plan = grant["version"]["plan"]
            now = time.monotonic()
            self.read_after = {k: t for k, t in self.read_after.items() if t > now}
            values = await self.call(
                "sensor", "read", device=ident, binding=hint["binding"], plan=plan
            )
            # A rejected binding never reaches the device or starts the reader's clock.
            self.read_after[p, ident] = now + v.READ_SPACING
            self.verify(p, ident, grant)
            # The reader is authoritative, also after a web restart or concurrent access.
            if isinstance(values, dict) and set(values) == {"retryMs"}:
                delay = c.integer(values["retryMs"], 1, v.READ_SPACING * 1000)
                self.read_after[p, ident] = time.monotonic() + delay / 1000
                raise SensorWait(delay)
            if not isinstance(values, dict) or set(values) != {
                m["output"] for m in plan["mapping"]
            }:
                raise ValueError()
            for k, value in values.items():
                _, lo, hi, _ = v.OUTPUTS[k]
                if not lo <= v.number(value) <= hi:
                    raise ValueError()
            return values

    def note(self, key, grant, text, values=None):
        self.notes[key] = {
            "text": text,
            "rev": grant["version"]["rev"],
            "at": time.monotonic(),
            "binding": grant["target"],
            "values": values or {},
        }

    def rollback(self, key, grant):
        if self.leases.get(key) is not grant:
            return
        self.leases.pop(key)
        with self.db:
            self.db.execute(
                "DELETE FROM adapter_background WHERE project=? AND device=?", key
            )
        previous = grant.get("previous")
        if previous:
            try:
                self.verify(*key, previous)
            except FAIL:
                previous = None
        if previous:
            previous["next"] = time.monotonic() + INTERVAL
            self.leases[key] = previous
            text = f"Rückkehr zu Version {previous['version']['rev']}"
        else:
            text = "Messung fehlgeschlagen · gestoppt"
        self.note(key, grant, text)
        self.d.schedule.log(key[0], "Adapter", text)

    async def poll(self):
        for key, grant in list(self.leases.items()):
            if self.leases.get(key) is not grant or key in self.inflight:
                continue
            try:
                self.verify(*key, grant)
            except FAIL:
                with self.db:
                    self.abort(*key)
                continue
            if grant["next"] > time.monotonic():
                continue
            self.inflight.add(key)
            try:
                values = await self.read(*key, grant)
                if self.leases.get(key) is grant:
                    grant["next"] = time.monotonic() + INTERVAL
                    self.note(key, grant, "Messung geprüft", values)
            except SensorWait:
                if self.leases.get(key) is grant:
                    grant["next"] = self.read_after[key]
            except FAIL:
                self.rollback(key, grant)
            finally:
                self.inflight.discard(key)
            break

    async def loop(self):
        while self.enabled:
            try:
                if self.background_rows() or any(
                    self.level(p) for p in active_projects(self.d.front)
                ):
                    await self.refresh()
                elif self.updated is None or time.monotonic() - self.updated >= 20:
                    self.catalog = {}
                    self.updated = None
                self.restore()
                await self.poll()
                for key, note in list(self.notes.items()):
                    if time.monotonic() - note["at"] > 120 or self.level(key[0]) < 3:
                        self.notes.pop(key, None)
            except FAIL:
                self.leases.clear()
                self.notes.clear()
            await asyncio.sleep(5)

    def spoken(self, p, *, ctx=None):
        """Read a recent sample only. Speech can never start a connection."""
        from ..speakers import direct

        if ctx is not None:
            ctx.check()
            if ctx.project != p or ctx.hub.front.desk.adapters is not self:
                raise ValueError()
        level = self.level(p)
        if level == 2 and ctx is not None and direct.allowed(ctx, "adapterRead"):
            # At 2 there cannot be a valid active lease. Even state() can retire
            # one, so do not touch leases or expose pre-revocation samples here.
            return "Keine aktiven Messwerte. Für den Sensorbetrieb fehlt die Freigabe auf Stufe 3."
        if level < 3:
            raise ValueError()
        messages = []
        for row in self.state(p)["devices"]:
            note = self.notes.get((p, row["id"]))
            if (
                row["active"]
                and row["values"]
                and note
                and note["rev"] == row["active"]
                and time.monotonic() - note["at"] <= 90
            ):
                line = (
                    row["name"]
                    + " im Raum "
                    + row["room"]
                    + ". "
                    + ", ".join(row["values"])
                    + "."
                )
                if len(" ".join([*messages, line])) > 360:
                    break
                messages.append(line)
        return (
            " ".join(messages)
            or "Aktuell liegen keine frischen Messwerte freigegebener Sensoradapter vor."
        )

    def can_import(self, p, s):
        return bool(s and self.enabled and self.d.discovery.enabled and not self.d.plan.closing
                    and self.d.device_setup(p, s))

    def state(self, p, *, setup=None):
        level = self.level(p)
        result = {
            "level": level,
            "automatic": self.automatic(p),
            "background": self.background_allowed(p),
            "persistent": [
                dict(id=i, name=n or i[:8])
                for owner, i, n in self.db.execute(
                    "SELECT b.project,b.device,d.name FROM adapter_background b LEFT JOIN discovery_labels d ON d.project=b.project AND d.device=b.device WHERE b.project=?",
                    (p,),
                )
            ]
            if level >= 4
            else [],
            "devices": [],
            "versions": [],
        }
        if self.can_import(p, setup):
            result["setup"] = True
        manual = setup if self.manual(p, setup) else None
        if manual:
            result["manual"] = True
        if not level and not manual:
            return result
        docs = self.documents(p)
        versions = self.versions(p)
        for r in versions:
            doc = r["plan"]["document"]
            result["versions"].append(
                {
                    "name": doc["family"],
                    "path": doc["path"],
                    "revision": r["rev"],
                    "digest": r["digest"],
                    "origin": r["origin"],
                    "passed": r["passed"],
                    "mapping": v.display(r["plan"]),
                }
            )
        for ident, (row, hint) in self.targets(p, manual=manual).items():
            key = (p, ident)
            family = hint["family"]
            doc = docs.get(family)
            ready = [r for r in versions if r["family"] == family]
            current = next((r for r in ready if r["plan"]["document"] == doc), None)
            status = (
                "Beschreibung fehlt"
                if not doc
                else "Simulation bestanden"
                if current
                else "Entwicklung läuft"
                if self.busy == (p, family)
                else "Prüfdienst nicht bereit · neuer Versuch folgt"
                if self.defer.get((p, family), 0) > time.monotonic()
                else "Automatik gesperrt"
                if level < 2
                or not self.d.automation
                or self.d.policy.limit(p, "rules") < 2
                else "Wartet auf Entwicklung"
            )
            lease = self.leases.get(key)
            if lease:
                try:
                    self.verify(p, ident, lease)
                except FAIL:
                    with self.db:
                        self.abort(*key)
                    lease = None
            note = self.notes.get(key)
            if (
                not note
                or level < 3
                or note["at"] > time.monotonic()
                or note["binding"] != c.digest([row, hint])
                or time.monotonic() - note["at"] > 120
            ):
                note = {}
            result["devices"].append(
                {
                    "id": ident,
                    "name": row["name"] or "HTTP-Sensor",
                    "room": row["room"],
                    "suffix": hint["suffix"],
                    "saved": row["saved"],
                    "retryMs": self.wait_ms(p, ident) if row["saved"] and (manual or level >= 3) else 0,
                    "model": doc["family"] if doc else "",
                    "versions": [r["digest"] for r in ready],
                    "current": current["digest"] if current else "",
                    "status": status,
                    "permanent": bool(lease and lease.get("permanent")),
                    "active": lease["version"]["rev"] if lease else 0,
                    "result": note.get("text", ""),
                    "values": [
                        f"{v.OUTPUTS[k][3]} {n:g} {v.OUTPUTS[k][0]}"
                        for k, n in note.get("values", {}).items()
                    ],
                }
            )
        return result

    def preview(self, p, s, op, data):
        manual = s if op == "trial" and self.manual(p, s) else None
        if not manual and (op != "import" or not self.can_import(p, s)):
            self.d.discovery.check(p, s)
            if self.level(p) < 2:
                raise ValueError()
        if op == "import":
            c.fields(data, ("source",))
            if not isinstance(data["source"], str) or len(data["source"]) > 8192:
                raise ValueError()
            doc = v.describe(v.strict_json(data["source"]))
            family = c.digest(doc["family"])
            if (
                family in DEFAULT
                or self.documents(p).get(family) == doc
                or (
                    family not in self.documents(p)
                    and len(self.documents(p)) >= len(DEFAULT) + 24
                )
            ):
                raise ValueError()
            labels = ", ".join(v.display(v.fallback(doc)))
            return (
                doc,
                f"Lokale Sensorbeschreibung {doc['family']} · GET {doc['path']}\n{labels}\nNur Entwurf und Simulation. Kein Gerätezugriff.",
            )
        if op != "trial" or not manual and self.level(p) < 3:
            raise ValueError()
        c.fields(data, ("device", "digest", "monitor", "permanent"))
        ident = c.token(data["device"], 64)
        row, target = self.targets(p, manual=manual)[ident]
        if (p, ident) in self.inflight or not row["saved"]:
            raise ValueError()
        monitor = c.flag(data["monitor"])
        permanent = c.flag(data.get("permanent", False))
        if permanent and (not monitor or not self.background_allowed(p)):
            raise ValueError()
        if monitor and not self.automatic(p):
            raise ValueError()
        (version,) = [
            r
            for r in self.versions(p, target["family"])
            if r["digest"] == data["digest"]
        ]
        if delay := self.wait_ms(p, ident):
            raise SensorWait(delay)
        plan = version["plan"]
        doc = plan["document"]
        payload = {
            "device": ident,
            "target": c.digest([row, target]),
            "version": version,
            "monitor": monitor,
            "permanent": permanent,
            "epoch": self.marker(p, ident),
        }
        detail = (
            f"{row['name']} · {row['room']} · {doc['family']} · Kennung …{target['suffix']}\n"
            f"Version {version['rev']} · {version['passed']} Tests · GET {doc['path']}\n"
            + ", ".join(v.display(plan))
            + "\nNur für einen eigenen, unkritischen und ohne Anmeldung lesbaren Umweltsensor freigeben. "
            "Kennung vor Ort vergleichen. HTTP ist unverschlüsselt.\n"
            + (
                "Dauerbetrieb alle 60 Sekunden, auch nach Abmeldung und Neustart von B1. Gilt bis zum Widerruf oder einem Fehler."
                if permanent
                else "Nach erfolgreichem Test alle 60 Sekunden in dieser Sitzung lesen."
                if monitor
                else "Einmal lesen. Keine automatische Aktivierung."
            )
        )
        return payload, detail

    def request(self, p, s, a):
        op = a["verb"]
        data = a["value"]
        if op == "stop":
            ident = c.token(data["device"], 64)
            if s.get("project") != p or (
                (p, ident) not in self.leases
                and (p, ident) not in self.inflight
                and not any(
                    owner == p and dev == ident
                    for owner, dev, *_ in self.background_rows()
                )
                and ident not in self.targets(p)
            ):
                raise ValueError()
            with self.db:
                self.abort(p, ident)
            return {"text": "Lesefreigabe beendet."}
        payload, preview = self.preview(p, s, op, data)
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 60,
            "adapter",
            (op, payload, self.marker(p)),
            self.d.revision.get(p, 0),
        )
        return {"token": token, "preview": p + " · " + preview, "sensitive": True}

    async def commit(self, p, s, saved, auth):
        op, payload, mark = saved
        authority.credentials(self.d.front, auth.get("code", ""))
        manual = s if op == "trial" and self.manual(p, s) else None
        if not manual and (op != "import" or not self.can_import(p, s)):
            self.d.discovery.check(p, s)
            if self.level(p) < 2:
                raise ValueError()
        if mark != self.marker(p):
            raise ValueError()
        if op == "import":
            doc = v.validate(payload)
            family = c.digest(doc["family"])
            if family in DEFAULT:
                raise ValueError()
            with self.db:
                self.db.execute(
                    "INSERT OR REPLACE INTO adapter_docs VALUES(?,?,?)",
                    (p, family, c.dump(doc)),
                )
                self.d.schedule.log(
                    p, "Adapter", "Lokale Protokollbeschreibung gespeichert"
                )
            self.d.revision[p] = self.d.revision.get(p, 0) + 1
            self.defer.pop((p, family), None)
            return {
                "text": "Beschreibung gespeichert. Passende Funde werden automatisch geprüft."
            }
        if op != "trial":
            raise ValueError()
        key = (p, payload["device"])
        grant = {**payload, "session": s}
        if manual:
            await self.manual_catalog(p, s)
            grant["manual"] = manual
        self.verify(*key, grant)
        if (
            key in self.inflight
            or grant["monitor"]
            and key not in self.leases
            and len(self.leases) >= 8
        ):
            raise ValueError()
        self.inflight.add(key)
        try:
            values = await self.read(*key, grant)
            if grant["monitor"] and key not in self.leases and len(self.leases) >= 8:
                raise ValueError()
            if grant["monitor"]:
                old = self.leases.get(key)
                if (
                    old
                    and not grant["permanent"]
                    and old["session"] is s
                    and old["version"]["digest"] != grant["version"]["digest"]
                ):
                    grant["previous"] = {
                        k: value for k, value in old.items() if k != "previous"
                    }
                with self.db:
                    self.db.execute(
                        "DELETE FROM adapter_background WHERE project=? AND device=?",
                        key,
                    )
                    if grant["permanent"]:
                        self.db.execute(
                            "INSERT INTO adapter_background VALUES(?,?,?,?,?)",
                            (
                                *key,
                                grant["target"],
                                grant["version"]["digest"],
                                grant["epoch"][0],
                            ),
                        )
                        grant["session"] = None
                grant["next"] = time.monotonic() + INTERVAL
                self.leases[key] = grant
            text = "Messung aktiv" if grant["monitor"] else "Einzeltest bestanden"
            if manual:
                # The single reading belongs to this response only. Do not feed
                # speech, automatic rules or other browser sessions.
                return {"text": text + " · " + " · ".join(
                    f"{v.OUTPUTS[k][3]} {n:g} {v.OUTPUTS[k][0]}" for k, n in values.items())}
            self.note(key, grant, text, values)
            self.d.schedule.log(
                p, "Adapter", text + f" · Version {grant['version']['rev']}"
            )
            return {"text": text + "."}
        finally:
            self.inflight.discard(key)
