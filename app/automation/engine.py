"""Local deterministic rule engine. Every side effect goes through the WLED gateway."""

import asyncio
import json
import os
import time

from .. import knowledge, storage
from ..discovery import active_projects, lan
from ..nodes import catalog as c
from ..nodes import twin
from ..wled import protocol as v
from . import catalog, logic

FAIL = (
    *knowledge.UNAVAILABLE,
    *storage.ERRORS,
    RuntimeError,
    IndexError,
    AttributeError,
    ArithmeticError,
    RecursionError,
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS house_data(project TEXT,kind TEXT,name TEXT,body TEXT,
 PRIMARY KEY(project,kind,name));
CREATE TABLE IF NOT EXISTS house_events(id INTEGER PRIMARY KEY,project TEXT,stamp INTEGER,detail TEXT);
"""


def key(row):
    return lan.key("wled", row["board"]["mac"])


class Engine:
    def __init__(self, desk):
        self.d, self.db = desk, desk.db
        self.db.executescript(SCHEMA)
        self.enabled = (
            os.getenv("B1_HOME_AUTOMATION", "true") == "true" and not desk.front.remote
        )
        self.mqtt = {}
        self.checks = {}
        self.holds = {}
        self.generation = {}
        self.edges = {}
        self.busy = set()
        self.status = {}
        self.health = {}
        self.next_check = {}
        self.clock = twin.clock

    def manual_level(self, p, s=None):
        if (
            not self.enabled
            or self.d.front.remote
            or self.d.plan.closing
            or self.d.initiative.private(p)
        ):
            return 0
        if s and self.d.device_admin(p, s):
            return 4
        return self.d.policy.view(p)["level"]

    def project_level(self, p):
        return min(self.manual_level(p), *(self.d.policy.limit(p, t) for t in ("nodes", "home", "house")))

    def level(self, p):
        from .. import manual
        if manual.selection(self.d.policy, p) is False:
            return 0
        operator = manual.session(self.d, p)
        return self.manual_level(p, operator) if operator else self.project_level(p)

    def auto(self, p):
        return (
            min(self.project_level(p), self.d.policy.limit(p, "rules"))
            if self.d.automation
            else 0
        )

    def items(self, p, kind):
        return {
            k: json.loads(v)
            for k, v in self.db.execute(
                "SELECT name,body FROM house_data WHERE project=? AND kind=? ORDER BY name",
                (p, kind),
            )
        }

    def put(self, p, kind, name, value):
        self.db.execute(
            "INSERT OR REPLACE INTO house_data VALUES(?,?,?,?)",
            (p, kind, name, c.dump(value)),
        )

    def drop(self, p, kind, name):
        self.db.execute(
            "DELETE FROM house_data WHERE project=? AND kind=? AND name=?",
            (p, kind, name),
        )

    def event(self, p, msg):
        self.db.execute(
            "INSERT INTO house_events(project,stamp,detail) VALUES(?,?,?)",
            (p, int(time.time()), msg[:320]),
        )
        self.db.execute(
            "DELETE FROM house_events WHERE project=? AND id NOT IN (SELECT id FROM house_events WHERE project=? ORDER BY id DESC LIMIT 50)",
            (p, p),
        )

    def changed(self, p):
        self.generation[p] = self.generation.get(p, 0) + 1
        self.d.revision[p] = self.d.revision.get(p, 0) + 1

    def abort(self, p):
        self.changed(p)
        self.d.shelly.abort(p)
        self.d.tuya.abort(p)
        for group in (
            self.edges,
            self.checks,
            self.status,
            self.holds,
            self.health,
            self.next_check,
        ):
            for k in list(group):
                if k[0] == p:
                    group.pop(k, None)
        self.mqtt.pop(p, None)
        for name, rule in self.items(p, "rule").items():
            if rule["enabled"]:
                rule["enabled"] = False
                self.put(p, "rule", name, rule)
        # Re-enabling authority must not silently recreate a previously rejected rule.
        self.db.execute(
            "DELETE FROM house_data WHERE project=? AND kind IN ('history','hold')",
            (p,),
        )

    def erase(self, p):
        self.abort(p)
        for table in ("house_data", "house_events"):
            self.db.execute(f"DELETE FROM {table} WHERE project=?", (p,))

    def sources(self, p):
        return catalog.inventory(self, p)

    def verify_session(self, p, s, n=2, *, manual=False):
        if (
            s.get("project") != p
            or s.get("private")
            or (self.manual_level(p, s) if manual else self.level(p)) < n
            or s.get("expiry", float("inf")) <= time.monotonic()
            or "browser" in s
            and not self.d.front.session_valid(s)
            or "expiry" in s
            and not any(sess is s for sess in self.d.front.sessions.values())
        ):
            raise ValueError()
        if s.get("voice"):
            s["voice"]()

    def scene(self, p, raw, devices, need=2):
        c.fields(raw, ("name", "members"))
        name = v.name(raw["name"])
        members = raw["members"]
        if not isinstance(members, list) or not 1 <= len(members) <= 12:
            raise ValueError()
        by_key = {key(row): row for row in self.d.wled.rows(p)}
        steps = []
        used = set()
        for item in members:
            c.fields(item, ("id", "command"))
            k = c.token(item["id"], 64)
            if k in used:
                raise ValueError()
            used.add(k)
            row = by_key[k]
            dev = devices[k]
            if (
                dev["level"] < need
                or need >= 3
                and (dev["auto"] < need or self.auto(p) < need)
            ):
                raise ValueError()
            plan = logic.command(row, item["command"])
            steps.append(
                {
                    "id": k,
                    "device": row["device"],
                    "proof": dev["proof"],
                    "name": row["name"],
                    "room": dev["room"],
                    "plan": plan,
                    "command": item["command"],
                    "action": v.describe(plan) if plan else "Aus",
                }
            )
        return {"name": name, "steps": steps}

    def resolve(self, p, scene, devices, need):
        raw = {
            "name": scene["name"],
            "members": [
                {"id": s["id"], "command": s["command"]} for s in scene["steps"]
            ],
        }
        if self.scene(p, raw, devices, need) != scene:
            raise ValueError()
        return [self.d.wled.get(p, s["device"]) for s in scene["steps"]]

    def hold(self, p, k):
        self.holds[p, k] = time.monotonic() + 1800
        with self.db:
            self.put(p, "hold", k, int(time.time()) + 1800)
            for name, end in self.items(p, "hold").items():
                if end <= time.time():
                    self.drop(p, "hold", name)

    def held(self, p, k):
        return (
            self.holds.get((p, k), 0) > time.monotonic()
            or self.items(p, "hold").get(k, 0) > time.time()
        )

    def manual(self, p, row, plan=None):
        """Learn only acknowledged single-light changes. Never sample group or timer output."""
        if self.level(p) < 2:
            return
        k = key(row)
        self.hold(p, k)
        if not plan or not self.learn(p) or self.d.wled.level(p, row) < 2:
            return
        _, devices = self.sources(p)
        if k not in devices:
            return
        clock = self.clock()
        day = clock.date().isoformat()
        minute = clock.hour * 60 + clock.minute
        # A multi-zone color effect is not a request to learn a recurring dimmer.
        if "zones" in plan and (len(plan["zones"]) != 1 or plan["zones"][0]["fx"]):
            return
        history = [
            s
            for s in self.items(p, "history").get(k, [])
            if s["date"] != day and 0 < clock.date().toordinal() - s["ordinal"] <= 14
        ]
        history.append(
            {
                "date": day,
                "ordinal": clock.date().toordinal(),
                "minute": minute,
                "brightness": plan["brightness"],
                "proof": devices[k]["proof"],
            }
        )
        with self.db:
            self.put(p, "history", k, history[-9:])
            self.adapt(p, k, devices)

    def learn(self, p):
        return (
            self.project_level(p) >= 2
            and self.d.policy.limit(p, "memory") >= 2
            and self.d.front.mind.learn
            and self.items(p, "config").get("learn", True)
        )

    def suggestion(self, p, k, devices):
        if not self.learn(p) or k not in devices or devices[k]["level"] < 2:
            return
        samples = self.items(p, "history").get(k, [])
        proposal = logic.pattern(samples)
        if not proposal or devices[k]["proof"] != proposal["proof"]:
            return
        return dict(id=k, name=devices[k]["name"], **proposal)

    def habit(self, p, proposal, devices, need):
        k = proposal["id"]
        scene = self.scene(
            p,
            {
                "name": "abendlicht",
                "members": [
                    {
                        "id": k,
                        "command": {"op": "dim", "brightness": proposal["brightness"]},
                    }
                ],
            },
            devices,
            need,
        )
        raw = {"kind": "clock", "at": proposal["at"]}
        trigger, desc = logic.condition(raw, devices)
        return self.make_rule(p, scene, trigger, desc, need, habit=k)

    def adapt(self, p, k, devices):
        proposal = self.suggestion(p, k, devices)
        if (
            self.auto(p) < 4
            or devices[k]["auto"] < 4
            or self.d.policy.limit(p, "memory") < 4
        ):
            return
        rules = self.items(p, "rule")
        ident = "habit-" + k
        old = rules.get(ident)
        if old and (not old["enabled"] or old["need"] != 4):
            return
        if not old and len(rules) >= 32:
            return
        if any(
            s["id"] == k
            for rid, r in rules.items()
            if rid != ident and r["enabled"]
            for s in r["scene"]["steps"]
        ):
            return
        if not proposal or proposal["brightness"] > 40:
            if old:
                old["enabled"] = False
                self.put(p, "rule", ident, old)
                self.changed(p)
                self.event(
                    p, "Dimmregel pausiert · manuelle Einstellungen haben sich geändert"
                )
            return
        candidate = self.habit(p, proposal, devices, 4)
        try:
            candidate["consent"] = self.rule_consent(p, candidate)
        except FAIL:
            return
        if old and old.get("consent") != candidate["consent"]:
            return
        # Exercise the actual predicate at a positive and negative minute before adoption.
        at = logic.minute(proposal["at"])
        clock = self.clock().replace(hour=at // 60, minute=at % 60)
        if not logic.predicate(candidate["trigger"], devices, clock) or logic.predicate(
            candidate["trigger"], devices, clock.replace(hour=(at // 60 + 1) % 24)
        ):
            return
        if old and (candidate["scene"], candidate["trigger"]) == (
            old["scene"],
            old["trigger"],
        ):
            return
        candidate["last"] = clock.date().isoformat()
        self.put(p, "rule", ident, candidate)
        self.edges.pop((p, ident), None)
        self.changed(p)
        self.event(
            p,
            "Dimmregel lokal simuliert und "
            + ("angepasst" if old else "übernommen")
            + " · "
            + candidate["summary"],
        )

    def make_rule(self, p, scene, trigger, desc, need, habit=""):
        return {
            "scene": scene,
            "trigger": trigger,
            "summary": desc
            + " → "
            + ("Dimmen · " + scene["steps"][0]["name"] if habit else scene["name"]),
            "epoch": self.d.policy.view(p)["epoch"],
            "need": need,
            "habit": habit,
            "enabled": True,
            "last": "",
            "count": 0,
            "stamp": 0,
        }

    def rule_consent(self, p, rule):
        stamps = []
        for step in rule["scene"]["steps"]:
            row = self.d.wled.get(p, step["device"])
            permit = self.d.rights.automatic(p, "wled", row)
            permit.check(row, rule["need"])
            stamps.append(permit.serial)
            if rule["habit"] and rule["need"] == 4:
                stamps.append(self.d.rights.automatic(p, "wled", row, adaptive=True).serial)
        return c.digest(stamps)

    def has_consent(self, p, rule):
        try:
            return rule.get("consent") == self.rule_consent(p, rule)
        except FAIL:
            return False

    def permitted(self, p, rule, devices):
        if (
            not rule["enabled"]
            or not self.has_consent(p, rule)
            or rule["epoch"] != self.d.policy.view(p)["epoch"]
            or self.auto(p) < rule["need"]
        ):
            return False
        if rule["habit"] and (
            not self.learn(p) or self.d.policy.limit(p, "memory") < rule["need"]
        ):
            return False
        if (
            not rule["habit"]
            and self.items(p, "scene").get(rule["scene"]["name"]) != rule["scene"]
        ):
            return False
        t = rule["trigger"]
        if t["kind"] == "sensor":
            d = devices.get(t["device"])
            if not d or d["level"] < 3 or d["proof"] != t["proof"]:
                return False
        return True

    async def execute(self, p, scene, s, rule=None, ident=""):
        if p in self.busy:
            raise ValueError()
        self.busy.add(p)
        try:
            return await self.apply_scene(p, scene, s, rule, ident)
        finally:
            self.busy.discard(p)

    async def apply_scene(self, p, scene, s, rule, ident):
        lights = self.d.wled
        need = rule["need"] if rule else 2
        revision = self.generation.get(p, 0)
        epoch = self.d.policy.view(p)["epoch"]
        success = []
        steps = scene["steps"]
        permits = {}

        def verify():
            self.verify_session(p, s, need, manual=rule is None)
            if (
                revision != self.generation.get(p, 0)
                or epoch != self.d.policy.view(p)["epoch"]
            ):
                raise ValueError()
            _, devices = catalog.inventory(self, p, manual=rule is None, session=s if rule is None else None)
            rows = self.resolve(p, scene, devices, need)
            for row in rows:
                dev = row["device"]
                if dev not in permits:
                    rights = self.d.rights
                    if rule:
                        permits[dev] = rights.automatic(p, "wled", row)
                    elif s.get("voice"):
                        permits[dev] = rights.voice(p, s["speaker"], "wled", row, s["voice"])
                    else:
                        permits[dev] = rights.browser(p, s, "wled", row)
                permits[dev].check(row, need)
            if rule and (
                self.items(p, "rule").get(ident) != rule
                or not self.permitted(p, rule, devices)
                or logic.predicate(rule["trigger"], devices, self.clock()) is not True
                or any(
                    self.held(p, step["id"]) or step["device"] in lights.jobs
                    for step in steps
                )
            ):
                raise ValueError()
            return rows

        note = "Ziele, Zeitaufträge oder Freigaben prüfen"
        try:
            rows = verify()

            # Check every controller before the first write. The gateway rechecks stamps.
            async def inspect(row):
                return await lights.inspect(row)

            snapshots = await asyncio.gather(*(inspect(row) for row in rows))
            verify()
            for step, row, current in zip(steps, rows, snapshots, strict=True):
                if (
                    current["busy"]
                    or row["device"] in lights.pending
                    or row["device"] in lights.jobs
                ):
                    note = row["name"] + " belegt oder Zeitauftrag aktiv"
                    raise ValueError()
                if step["command"]["op"] == "dim" and not current["view"]["on"]:
                    note = row["name"] + " ist aus"
                    raise ValueError()
                if (
                    rule
                    and rule["habit"]
                    and current["view"]["bri"]
                    <= step["plan"]["brightness"] * 255 // 100
                ):
                    note = "Licht ist bereits dunkel genug"
                    raise ValueError()
            for step, row, current in zip(steps, rows, snapshots, strict=True):
                verify()
                k = step["id"]
                if row["device"] in lights.pending or row["device"] in lights.jobs:
                    raise ValueError()
                note = row["name"] + " nicht bestätigt"
                if step["plan"] is None:
                    result = await lights.guarded_off(row, current["view"]["stamp"])
                    verify()
                    if not result:
                        raise ValueError()
                else:
                    session = {
                        "project": p,
                        "voice": verify,
                        "group": True,
                        "expected": current["view"]["stamp"],
                    }
                    await lights.issue(p, session, row, step["plan"], permit=permits[row["device"]])
                    if not session.get("confirmed"):
                        raise ValueError()
                success.append(row["name"])
                self.checks[p, k] = (time.monotonic(), True, "Schaltung bestätigt")
                if not rule:
                    self.hold(p, k)
            note = "Alle Leuchten bestätigt"
        except FAIL:
            pass
        result = f"{scene['name']} · {len(success)} von {len(steps)} · {note}"
        if len(success) != len(steps) and success:
            result += ". Bestätigt für " + ", ".join(success) + "."
        if self.level(p):
            with self.db:
                self.event(p, result)
        return {"text": result, "complete": len(success) == len(steps)}

    def due(self, p, name, rule, devices, clock):
        k = (p, name)
        trigger = rule["trigger"]
        day = clock.date().isoformat()
        now = time.monotonic()
        if not self.permitted(p, rule, devices):
            self.status[k] = "Pausiert · Quelle oder Freigabe prüfen"
            self.edges.pop(k, None)
            return False
        state = self.edges.get(k)
        active = bool(state and state["active"])
        signal = logic.predicate(trigger, devices, clock, active)
        if signal is None:
            self.status[k] = "Kein aktueller Messwert"
            self.edges.pop(k, None)
            return False
        if trigger["kind"] == "clock":
            self.status[k] = "Wartet auf Uhrzeit"
            return signal and rule["last"] != day
        if not state or now - state["stamp"] > 25:
            # Do not interpret reconnect, restart or a pre-existing presence as an arrival.
            self.edges[k] = {"active": signal, "pending": None, "stamp": now}
            self.status[k] = "Ausgangszustand erfasst"
            return False
        state["stamp"] = now
        if not signal:
            state.update(active=False, pending=None)
            self.status[k] = "Wartet auf Bedingung"
            return False
        if active:
            return False
        if state["pending"] is None:
            state["pending"] = now
            self.status[k] = "Bedingung wird geprüft"
        if now - state["pending"] < 4:
            return False
        state.update(active=True, pending=None)
        return True

    async def tick(self, p):
        if self.auto(p) < 3 or p in self.busy:
            return
        clock = self.clock()
        day = clock.date().isoformat()
        _, devices = self.sources(p)
        pending = []
        targets = set()
        conflicts = set()
        for name, rule in self.items(p, "rule").items():
            if not rule["enabled"]:
                continue
            try:
                self.resolve(p, rule["scene"], devices, rule["need"])
                if not self.has_consent(p, rule):
                    self.status[p, name] = "Gerätefreigabe fehlt oder geändert · erneut bestätigen"
                    self.edges.pop((p, name), None)
                    continue
                if not self.due(p, name, rule, devices, clock):
                    continue
                ids = {s["id"] for s in rule["scene"]["steps"]}
                conflicts.update(targets & ids)
                pending.append((name, rule, ids))
                targets.update(ids)
            except FAIL:
                self.status[p, name] = "Gerät oder Freigabe geändert"
                self.edges.pop((p, name), None)
        for name, rule, ids in pending:
            if self.items(p, "rule").get(name) != rule:
                continue
            now = int(time.time())
            reason = ""
            if ids & conflicts:
                reason = "Gleichzeitige Regeln für dasselbe Licht"
            elif any(self.held(p, k) for k in ids):
                reason = "Manuelle Bedienung hat Vorrang"
            elif rule["last"] == day and (
                rule["count"] >= 24 or now - rule["stamp"] < 60
            ):
                reason = "Tageslimit oder Mindestabstand erreicht"
            # Persist consumption before I/O, including blocked clock slots. Never retry a write.
            rule.update(
                last=day,
                count=(rule["count"] if rule["last"] == day else 0) + 1,
                stamp=now,
            )
            with self.db:
                self.put(p, "rule", name, rule)
                if reason:
                    self.event(p, rule["summary"] + " · " + reason)
            if reason:
                self.status[p, name] = reason
                continue
            result = await self.execute(p, rule["scene"], {"project": p}, rule, name)
            self.status[p, name] = result["text"]
            if not result["complete"] and self.items(p, "rule").get(name) == rule:
                # A partial application needs human review. Habits that found an off light just skip this day.
                if rule["habit"] and any(
                    t in result["text"] for t in ("ist aus", "dunkel genug")
                ):
                    continue
                with self.db:
                    rule["enabled"] = False
                    self.put(p, "rule", name, rule)
                    self.event(
                        p,
                        "Regel nach fehlender Bestätigung pausiert · "
                        + rule["summary"],
                    )

    async def health_check(self, p):
        """One read-only controller check per iteration, only for approved active rules."""
        if self.auto(p) < 3 or p in self.busy:
            return
        rules = self.items(p, "rule")
        if not any(r["enabled"] for r in rules.values()):
            return
        _, devices = self.sources(p)
        for rid, rule in rules.items():
            if not self.permitted(p, rule, devices):
                continue
            try:
                rows = self.resolve(p, rule["scene"], devices, rule["need"])
            except FAIL:
                continue
            for row in rows:
                k = key(row)
                marker = (p, k)
                now = time.monotonic()
                if (
                    self.next_check.get(marker, 0) > now
                    or row["device"] in self.d.wled.pending
                    or row["device"] in self.d.wled.jobs
                ):
                    continue
                try:
                    permit = self.d.rights.automatic(p, "wled", row)
                    permit.check(row, rule["need"])
                except FAIL:
                    continue
                self.next_check[marker] = now + 300
                generation = self.generation.get(p, 0)
                try:
                    current = await self.d.wled.inspect(row)
                    ok = not current["busy"]
                    detail = "Bereit" if ok else "Controller belegt oder gestört"
                except FAIL:
                    ok = False
                    detail = "Verbindung oder Gerätekennung prüfen"
                if (
                    generation != self.generation.get(p, 0)
                    or self.auto(p) < 3
                    or not self.has_consent(p, rule)
                    or self.items(p, "rule").get(rid) != rule
                    or row not in self.d.wled.rows(p)
                ):
                    return
                self.checks[marker] = (time.monotonic(), ok, detail)
                if self.health.get(marker, True) != ok:
                    with self.db:
                        self.event(p, row["name"] + " · " + detail)
                self.health[marker] = ok
                return

    async def refresh(self, p):
        if self.level(p) < 2 or self.d.nodes.level(p) < 2:
            self.mqtt.pop(p, None)
            return
        try:
            epoch = self.generation.get(p, 0)
            rows = await self.d.nodes.call("bus", "telemetry", project=c.digest(p))
            if self.level(p) >= 2 and epoch == self.generation.get(p, 0):
                self.mqtt[p] = (time.monotonic(), catalog.parse_bus(rows))
        except FAIL:
            self.mqtt.pop(p, None)

    async def loop(self):
        while self.enabled:
            try:
                projects = active_projects(self.d.front)
                projects.update(
                    r[0]
                    for r in self.db.execute(
                        "SELECT DISTINCT project FROM house_data WHERE kind='rule'"
                    )
                )
                for p in list(self.mqtt):
                    if p not in projects:
                        del self.mqtt[p]
                for p in sorted(projects):
                    try:
                        await self.refresh(p)
                        if self.auto(p) >= 3:
                            await self.tick(p)
                            await self.health_check(p)
                    except FAIL:
                        continue
            except FAIL:
                pass
            await asyncio.sleep(5)
