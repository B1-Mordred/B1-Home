"""Local apartment control with code-bound changes, previews and immediate pause."""

import asyncio
import json
import secrets
import time

from .. import authority, manual, plan_models
from ..nodes import catalog as c
from ..wled import protocol as v
from . import catalog, logic
from .engine import FAIL, Engine, key


def description(scene):
    return (
        scene["name"]
        + "\n"
        + "\n".join(
            f"{r['name']} · {r['room'] or 'ohne Raum'} · {r['action']}"
            for r in scene["steps"]
        )
    )


class Center(Engine):
    def can_configure(self, p, s):
        return bool(s and self.manual_level(p, s) == 4 and self.d.device_setup(p, s))

    def state(self, p, *, setup=None):
        result = self._state(p)
        if self.can_configure(p, setup):
            rooms, lights = catalog.inventory(self, p, manual=True, session=setup)
            result["setup"] = {
                "lights": [
                    {k: row[k] for k in ("id", "name", "room", "maximum", "rgb", "white", "scenes")}
                    for row in lights.values() if row["level"] >= 2
                ],
                "scenes": list(self.items(p, "scene")),
            }
            if self.d.device_admin(p, setup):
                result["setup"]["playable"] = self.manual_scenes(p, setup, devices=lights)
            if not result["level"]:
                result["colors"] = [name for name in v.COLORS if name != "aus"]
                result["rooms"] = [
                    {k: r[k] for k in ("name", "x", "y", "width", "depth", "objects")}
                    for r in rooms.values()
                ]
        return result

    def _state(self, p):
        level = self.level(p)
        if not level:
            return {"level": 0}
        rooms, devices = self.sources(p)
        scenes = []
        for name, scene in self.items(p, "scene").items():
            try:
                self.resolve(p, scene, devices, 2)
                ready = True
            except FAIL:
                ready = False
            scenes.append(
                {
                    "name": name,
                    "ready": ready,
                    "info": description(scene)
                    if ready
                    else "Zuordnung oder Freigabe prüfen",
                }
            )
        rules = []
        for rid, row in self.items(p, "rule").items():
            ready = row["enabled"] and self.has_consent(p, row)
            rule = {
                "id": rid,
                "enabled": ready,
                "summary": row["summary"],
                "learned": bool(row["habit"]),
                "need": row["need"],
                "status": self.status.get((p, rid), "Wartet auf Prüfung")
                if ready
                else ("Gerätefreigabe prüfen und erneut bestätigen" if row["enabled"] else "Pausiert"),
            }
            if row["habit"]:
                rule["summary"] += (
                    " · " + str(row["scene"]["steps"][0]["plan"]["brightness"]) + " %"
                )
            rules.append(rule)
        proposals = []
        if self.learn(p):
            history = self.items(p, "history")
            for k in history:
                if suggestion := self.suggestion(p, k, devices):
                    proposals.append(suggestion)
        for k, r in devices.items():
            r.pop("proof", None)
            if r["kind"] == "wled" and self.held(p, k):
                r["hold"] = max(
                    r["hold"], int(self.items(p, "hold").get(k, 0) - time.time())
                )
        events = [
            {"stamp": t, "message": m}
            for t, m in self.db.execute(
                "SELECT stamp,detail FROM house_events WHERE project=? ORDER BY id DESC LIMIT 12",
                (p,),
            )
        ]
        return {
            "level": level,
            "auto": self.auto(p),
            "devices": list(devices.values()),
            "twins": plan_models.active(self, p, rooms, devices),
            "hasScene": bool(self.db.execute(
                "SELECT 1 FROM house_data WHERE project=? AND kind='apartment' AND name='scene'", (p,)
            ).fetchone()),
            "rooms": [
                {k: r[k] for k in ("name", "x", "y", "width", "depth", "objects")}
                for r in rooms.values()
            ],
            "scenes": scenes,
            "rules": rules,
            "metrics": catalog.METRICS,
            "proposals": proposals,
            "learning": bool(self.items(p, "config").get("learn", True)),
            "canLearn": bool(self.learn(p)),
            "canEnableLearning": self.project_level(p) >= 2,
            "events": events,
            "colors": [name for name in v.COLORS if name != "aus"],
        }

    def manual_scenes(self, p, s, *, devices=None):
        if not s or not s.get("deviceBrowser") or self.manual_level(p, s) < 2:
            return []
        scenes = self.items(p, "scene")
        if not scenes:
            return []
        if devices is None:
            _, devices = catalog.inventory(self, p, manual=True, session=s)
        allowed = []
        for name, scene in scenes.items():
            try:
                rows = self.resolve(p, scene, devices, 2)
                if rows and all(self.d.rights.allowed(p, s, "wled", r) for r in rows):
                    allowed.append(name)
            except FAIL:
                continue
        return sorted(allowed)

    async def play(self, p, s, name):
        self.verify_session(p, s, manual=True)
        scene = self.items(p, "scene")[v.name(name)]
        return await self.execute(p, scene, s)

    async def diagnose(self, p, s):
        self.verify_session(p, s)
        rows = [r for r in self.d.wled.rows(p) if self.d.wled.level(p, r, session=s) >= 2]
        stamp = self.generation.get(p, 0)

        async def test(r):
            if stamp != self.generation.get(p, 0):
                return
            self.verify_session(p, s)
            try:
                view = await self.d.wled.inspect(r)
                ok = not view["busy"]
                result = (
                    "Bereit"
                    if ok
                    else "Belegt · Live-Modus, Playlist oder Fehler prüfen"
                )
            except FAIL:
                ok = False
                result = "Keine bestätigte Rückmeldung"
            self.verify_session(p, s)
            if stamp == self.generation.get(p, 0) and r in self.d.wled.rows(p):
                self.checks[p, key(r)] = (time.monotonic(), ok, result)

        if manual.active(self.d.policy, p):
            # Keep administrative probes in the verified task. No capability
            # is passed to the usual parallel workers or command scheduler.
            for row in rows:
                await test(row)
        else:
            for i in range(0, len(rows), 4):
                await asyncio.gather(*(test(r) for r in rows[i : i + 4]))
        self.verify_session(p, s)
        _, devices = self.sources(p)
        problems = sum(r["online"] is False for r in devices.values())
        return {
            "text": f"{len(rows)} Leuchten geprüft · {problems} Geräte oder Quellen mit Hinweis. Keine Schaltung."
        }

    def prepare(self, p, verb, data, *, setup=None):
        if setup is not None:
            if verb not in ("position", "scene") or not self.can_configure(p, setup):
                raise ValueError()
            if verb == "position":
                from ..apartment import layout_sources
                rooms, devices = layout_sources(self, p, setup)
            else:
                rooms, devices = catalog.inventory(self, p, manual=True, session=setup)
        else:
            rooms, devices = self.sources(p)
        if verb == "twin":
            return plan_models.prepare(self, p, data, rooms, devices)
        if verb == "position":
            from ..apartment import prepare_position
            return prepare_position(self, p, data, rooms, devices, setup=setup is not None)
        if verb == "scene":
            scene = self.scene(p, data, devices)
            scenes = self.items(p, "scene")
            if scene["name"] in scenes or len(scenes) >= 24:
                raise ValueError()
            return scene, "Gruppenszene speichern\n" + description(scene)
        if verb == "link":
            c.fields(data, ("id", "room"))
            row = devices[data["id"]]
            room = data["room"]
            if not row["linkable"] or room and room not in rooms:
                raise ValueError()
            return row[
                "proof"
            ], f"{row['name']} · Raum für die Automation · {room or 'automatisch'}"
        if verb in ("rule", "simulate"):
            c.fields(
                data,
                ("scene", "trigger")
                if verb == "rule"
                else ("scene", "trigger", "example"),
            )
            scene = self.items(p, "scene")[v.name(data["scene"])]
            self.resolve(p, scene, devices, 3 if verb == "rule" else 2)
            trigger, label = logic.condition(data["trigger"], devices)
            rule = self.make_rule(p, scene, trigger, label, 3)
            if verb == "simulate":
                source = "Aktueller Stand"
                if "example" in data:
                    if trigger["kind"] != "sensor":
                        raise ValueError()
                    field, value = trigger["field"], data["example"]
                    if field in catalog.BINARY:
                        display = "aktiv" if c.flag(value) else "inaktiv"
                    else:
                        unit, lo, hi, _ = catalog.METRICS[field]
                        display = str(logic.number(value, lo, hi)).replace(".", ",") + " " + unit
                    source = "Beispielwert " + display
                result = logic.predicate(
                    trigger, devices, self.clock(), example=data.get("example")
                )
                outcome = {
                    None: "Kein freigegebener aktueller Wert",
                    True: "Bedingung erfüllt",
                    False: "Bedingung nicht erfüllt",
                }[result]
                return (
                    None,
                    f"Simulation ohne Schaltung · {source} · {outcome}\n{label}\n"
                    + description(scene),
                )
            rule["consent"] = self.rule_consent(p, rule)
            if (
                not self.permitted(p, rule, devices)
                or logic.predicate(trigger, devices, self.clock()) is None
            ):
                raise ValueError()
            existing = self.items(p, "rule")
            rid = c.digest([scene["name"], trigger])
            if rid in existing or len(existing) >= 32:
                raise ValueError()
            return (
                [rid, rule],
                "Regel dauerhaft aktivieren · auch ohne Anmeldung\n"
                + label
                + "\n"
                + description(scene),
            )
        if verb == "adopt":
            c.fields(data, ("id",))
            k = c.token(data["id"], 64)
            proposal = self.suggestion(p, k, devices)
            if (
                not proposal
                or self.d.policy.limit(p, "memory") < 3
                or len(self.items(p, "rule")) >= 32
            ):
                raise ValueError()
            rule = self.habit(p, proposal, devices, 3)
            rule["consent"] = self.rule_consent(p, rule)
            if not self.permitted(p, rule, devices):
                raise ValueError()
            if "habit-" + k in self.items(p, "rule"):
                raise ValueError()
            return (
                ["habit-" + k, rule],
                f"Dauerhaft nur eingeschaltetes Licht dimmen · {rule['summary']} · {proposal['brightness']} %",
            )
        if verb in ("deleteRule", "resume"):
            c.fields(data, ("id",))
            row = self.items(p, "rule")[data["id"]]
            if verb == "deleteRule":
                return row, "Regel entfernen · " + row["summary"]
            if row["enabled"] and self.has_consent(p, row):
                raise ValueError()
            row.update(enabled=True, epoch=self.d.policy.view(p)["epoch"], consent=self.rule_consent(p, row))
            self.resolve(p, row["scene"], devices, row["need"])
            if (
                not self.permitted(p, row, devices)
                or logic.predicate(row["trigger"], devices, self.clock()) is None
            ):
                raise ValueError()
            return row, "Regel erneut dauerhaft aktivieren · " + row[
                "summary"
            ] + "\n" + description(row["scene"])
        if verb == "deleteScene":
            c.fields(data, ("name",))
            scene = self.items(p, "scene")[data["name"]]
            if any(
                not r["habit"] and r["scene"]["name"] == scene["name"]
                for r in self.items(p, "rule").values()
            ):
                raise ValueError()
            return scene, "Szene entfernen · " + scene["name"]
        if verb == "learning":
            c.fields(data, ("enabled",))
            enable = c.flag(data["enabled"])
            return enable, (
                "Lernfunktion für manuelles Dimmen aktivieren. Ab Stufe 4 sind automatisch geprüfte Dimmregeln möglich."
                if enable
                else "Lernen beenden, Lernverlauf löschen und gelernte Regeln pausieren."
            )
        raise ValueError()

    async def request(self, p, s, a):
        verb = a["verb"]
        data = json.loads(c.dump(a["value"]))
        if len(c.dump(data)) > 8192 or not isinstance(data, dict):
            raise ValueError()
        if verb in ("pause", "pauseAll"):
            if s.get("project") != p:
                raise ValueError()
            rules = self.items(p, "rule")
            names = list(rules) if verb == "pauseAll" else [data["id"]]
            with self.db:
                for name in names:
                    row = rules[name]
                    row["enabled"] = False
                    self.put(p, "rule", name, row)
                    self.edges.pop((p, name), None)
                if verb == "pauseAll":
                    self.d.shelly.pause(p)
                    self.d.tuya.pause(p)
                    self.put(p, "config", "learn", False)
                    self.db.execute(
                        "DELETE FROM house_data WHERE project=? AND kind='history'",
                        (p,),
                    )
                self.changed(p)
                self.event(
                    p,
                    "Regeln und Lernen pausiert"
                    if verb == "pauseAll"
                    else "Regel pausiert",
                )
            return {"text": "Pausiert. Bestehende Lichtzustände bleiben erhalten."}
        if verb == "play":
            c.fields(data, ("name",))
            return await self.play(p, s, data["name"])
        configure = verb in ("scene", "position") and self.can_configure(p, s)
        self.verify_session(p, s, manual=configure)
        if verb == "diagnose":
            return await self.diagnose(p, s)
        payload, preview = self.prepare(p, verb, data, setup=s if configure else None)
        if verb == "simulate":
            return {"text": preview}
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 60,
            "house",
            (verb, data, c.digest([payload, preview]), s["deviceGrant"] if configure else None),
            self.d.revision.get(p, 0),
        )
        return {"token": token, "preview": p + " · " + preview, "sensitive": True}

    def commit(self, p, s, saved, auth):
        authority.credentials(self.d.front, auth.get("code", ""))
        verb, data, proof, grant = saved
        if grant is not None and s.get("deviceGrant") is not grant:
            raise ValueError()
        self.verify_session(p, s, manual=grant is not None)
        payload, preview = self.prepare(p, verb, data, setup=s if grant is not None else None)
        if c.digest([payload, preview]) != proof:
            raise ValueError()
        message = "Hausautomation aktualisiert"
        with self.db:
            if verb == "scene":
                self.put(p, "scene", payload["name"], payload)
                message = "Gruppenszene gespeichert"
            elif verb == "twin":
                if payload[1] is None:
                    self.drop(p, "twin", data["id"])
                    message = "Modellverknüpfung gelöst"
                else:
                    self.put(p, "twin", data["id"], payload[1])
                    message = "3D-Modell verknüpft"
            elif verb == "position":
                if data.get("remove"):
                    self.drop(p, "position", data["id"])
                else:
                    self.put(p, "position", data["id"], data)
                message = "Modellposition aktualisiert"
            elif verb == "link":
                if data["room"]:
                    self.put(p, "link", data["id"], data["room"])
                else:
                    self.drop(p, "link", data["id"])
            elif verb in ("adopt", "rule", "resume"):
                name, row = payload if verb != "resume" else (data["id"], payload)
                self.put(p, "rule", name, row)
                self.edges.pop((p, name), None)
                self.status.pop((p, name), None)
                message = "Regel aktiviert"
            elif verb == "deleteRule":
                self.drop(p, "rule", data["id"])
                if payload["habit"]:
                    self.drop(p, "history", payload["habit"])
                self.edges.pop((p, data["id"]), None)
                self.status.pop((p, data["id"]), None)
            elif verb == "deleteScene":
                self.drop(p, "scene", payload["name"])
                message = "Szene entfernt"
            elif verb == "learning":
                self.put(p, "config", "learn", payload)
                if not payload:
                    self.db.execute(
                        "DELETE FROM house_data WHERE project=? AND kind='history'",
                        (p,),
                    )
                    for name, row in self.items(p, "rule").items():
                        if row["habit"]:
                            row["enabled"] = False
                            self.put(p, "rule", name, row)
            else:
                raise ValueError()
            if grant is not None:
                # Only a new scene or a drawing position changed. Do not interrupt
                # active scenes by changing their execution generation.
                self.d.revision[p] = self.d.revision.get(p, 0) + 1
            else:
                self.changed(p)
            self.event(p, message + " · " + preview.splitlines()[0])
        return {"text": message + "."}
