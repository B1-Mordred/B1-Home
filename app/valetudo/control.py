"""Local owner actions and short-lived control leases. Never queue a physical action."""

import asyncio
import json
import os
import secrets
import ssl
import time
from datetime import datetime

from .. import authority, device_admin, knowledge
from ..discovery import lan
from ..nodes import catalog as c
from ..nodes import rpc, twin
from . import protocol as v
from .audio import Audio
from .survey import Surveys

SCHEMA = """
CREATE TABLE IF NOT EXISTS vacuums(project TEXT, device TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS vacuum_events(id INTEGER PRIMARY KEY, project TEXT, stamp INTEGER, text TEXT);
"""
TITLES = {
    "pair": "Roboter binden",
    "limit": "Gerätestufe setzen",
    "forget": "Bindung löschen",
    "link": "Raum zuordnen",
    "area": "Zone speichern",
    "unlink": "Zuordnung löschen",
    "rule": "Abwesenheitsregel freigeben",
    "disarm": "Automatik beenden",
    "start": "Reinigung starten oder fortsetzen",
    "pause": "Pausieren",
    "home": "Zur Station",
    "empty": "Staub absaugen",
    "locate": "Suchton",
    "volume": "Lautstärke des Saugers",
    "restore": "Vorherige Lautstärke wiederherstellen",
    "quiet": "Nachtruhe des Saugers",
    "relay": "Störungen über JARVIS melden",
    "fan": "Saugstufe",
    "water": "Wassermenge",
    "mode": "Betriebsart",
    "room": "Raum reinigen",
    "zone": "Zone reinigen",
}
GRANT_SECONDS = 7 * 24 * 3600


def now_local():
    return datetime.now(twin.ZONE)


def schedule(data):
    c.fields(data, ("days", "start", "end", "minutes"))
    days = v.array(data["days"], 7)
    if not days:
        raise ValueError()
    start = c.integer(data["start"], 360, 1319)
    return {
        "days": sorted({c.integer(i, 0, 6) for i in days}),
        "start": start,
        "end": c.integer(data["end"], start + 1, 1320),
        "minutes": c.integer(data["minutes"], 5, 120),
    }


def slot(rule, clock):
    return clock.weekday() in rule["days"] and rule["start"] <= clock.hour * 60 + clock.minute < rule["end"]


class Vacuums:
    def __init__(self, d):
        self.d, self.db = d, d.db
        self.db.executescript(SCHEMA)
        self.survey = Surveys(self)
        self.audio = Audio(self)
        self.enabled = os.getenv("B1_VALETUDO_ENABLED") == "true" and not d.front.remote
        self.call = rpc.call
        self.jobs = {}
        self.arms = {}
        self.away = {}
        self.notes = {}
        self.observed = {}
        self.stopping = set()
        self.pending = set()
        self.tasks = set()
        self.closing = False

    def rows(self, p=None):
        where, args = ("", ()) if p is None else (" WHERE project=?", (p,))
        return [
            json.loads(body)
            for (body,) in self.db.execute("SELECT body FROM vacuums" + where + " ORDER BY device", args)
        ]

    def get(self, p, dev):
        row = self.db.execute(
            "SELECT body FROM vacuums WHERE project=? AND device=?", (p, v.ident(dev))
        ).fetchone()
        if not row:
            raise ValueError()
        return json.loads(row[0])

    def write(self, r):
        self.db.execute(
            "UPDATE vacuums SET body=? WHERE device=? AND project=?", (c.dump(r), r["device"], r["project"])
        )

    def event(self, r, text):
        p = r["project"]
        self.db.execute(
            "INSERT INTO vacuum_events(project,stamp,text) VALUES(?,?,?)",
            (p, int(time.time()), r["device"] + " · " + text[:210]),
        )
        self.db.execute(
            """DELETE FROM vacuum_events WHERE project=? AND id NOT IN
            (SELECT id FROM vacuum_events WHERE project=? ORDER BY id DESC LIMIT 80)""",
            (p, p),
        )

    def available(self, p):
        return (
            self.enabled
            and not self.closing
            and not self.d.front.remote
            and not self.d.policy.stopped
            and not self.d.initiative.private(p)
        )

    def level(self, p, r=None, auto=False, *, permit=None, session=None):
        if permit and not auto:
            return permit.check(r, 3)
        if not self.available(p) or auto and not self.d.automation:
            return 0
        if not auto and session and self.d.device_admin(p, session):
            return r["cap"] if r else 4
        tools = ("vacuum", "nodes", "home") + (("rules",) if auto else ())
        return min(self.d.policy.limit(p, t, r["cap"] if r else 4) for t in tools)

    def state(self, p, *, setup=None):
        level = self.level(p, session=setup)
        manage = bool(setup and self.available(p) and self.d.device_setup(p, setup))
        return {
            **({"setup": True} if manage else {}),
            "enabled": self.available(p),
            "level": level,
            "devices": [
                {"device": r["device"], "cap": r["cap"], "level": self.level(p, r, session=setup),
                 "control": self.d.rights.allowed(p, setup, "vacuum", r)} for r in self.rows(p)
                if level or manage or self.d.rights.allowed(p, setup, "vacuum", r)
            ]
            if self.available(p)
            else [],
        }

    def check(self, p, s, n=1, *, permit=None, row=None):
        if (
            s.get("project") != p
            or s.get("private")
            or s.get("expiry", float("inf")) <= time.monotonic()
            or self.level(p, row, permit=permit, session=s) < n
        ):
            raise ValueError()

    async def transport(self, r, op, **args):
        return await self.call("vacuum", op, device=r["device"], link=r["link"], **args)

    def revision(self, p):
        self.d.revision[p] = self.d.revision.get(p, 0) + 1

    def marker(self, p):
        return self.d.revision.get(p, 0), self.d.policy.view(p)["epoch"]

    def current(self, r):
        try:
            return self.get(r["project"], r["device"])["generation"] == r["generation"]
        except ValueError:
            return False

    def setup_source(self, p, s, ident):
        """A current, visible LAN hint identifies the user's choice, never the MQTT peer."""
        if not self.available(p) or not self.d.device_setup_eligible(p, s):
            raise authority.Denied("Für die Einrichtung ein lokales Projekt auf Stufe 4 öffnen.")
        if not self.d.device_setup(p, s):
            raise authority.Denied("Lokale Geräteeinrichtung erneut freigeben.")
        item = self.d.discovery.find(p, ident, setup=s)
        if item["kind"] != "valetudo" or item["online"] is not True:
            raise ValueError()
        if any(row.get("source") == ident for row in self.rows()):
            raise ValueError()
        return " · ".join(filter(None, (item["title"], item["name"], item["room"], item["via"], ident[:8])))

    def spawn(self, job):
        try:
            task = asyncio.get_running_loop().create_task(job)
        except RuntimeError:
            job.close()
            return
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def safe_stop(self, r):
        dev = r["device"]
        try:
            await self.transport(r, "stop")
            return "STOP gesendet. Stillstand am Gerät prüfen."
        except knowledge.UNAVAILABLE:
            return "STOP nicht bestätigt. Roboter direkt am Gerät anhalten."
        finally:
            self.stopping.discard(dev)

    def cancel(self, r, why, force=False):
        """Synchronous revocation precedes any suspension point, including MQTT I/O."""
        dev, p = r["device"], r["project"]
        # A transport failure can arrive after quiet hours or notices were revoked.
        # Keep the caller’s row current for any subsequent synchronous writes.
        latest = self.get(p, dev)
        if latest["generation"] != r["generation"]:
            return False
        r.clear()
        r.update(latest)
        self.survey.stop(r)
        self.audio.reset(dev)
        if force:
            r.pop("quiet", None)
        active = self.jobs.pop(dev, None) or dev in self.pending
        self.arms.pop(dev, None)
        self.away.pop(dev, None)
        self.notes.pop(dev, None)
        self.observed.pop(dev, None)
        self.revision(p)
        r["generation"] = secrets.token_hex(16)
        self.write(r)
        self.event(r, why)
        if self.enabled and (active or force) and dev not in self.stopping:
            self.stopping.add(dev)
            return True
        return False

    def abort(self, p, why="Freigabe entzogen", force=False):
        for r in self.rows(p):
            if self.cancel(r, why, force and r["cap"] >= 3):
                self.spawn(self.safe_stop(r))

    async def halt(self, p, device):
        r = self.get(p, device)
        with self.db:
            send = self.cancel(r, "Gerätestopp · Automatik aus", True)
        msg = await self.safe_stop(r) if send else "Stopp bereits angefordert."
        return {"text": msg}

    def working(self, p):
        return any(r["device"] in self.jobs or r["device"] in self.pending for r in self.rows(p))

    def room_changed(self, p, name):
        self.abort(p, "Grundriss geändert")
        for r in self.rows(p):
            if r["rooms"].pop(name, None) is not None:
                self.write(r)

    def erase(self, p):
        self.abort(p)
        for t in ("vacuums", "vacuum_events", "vacuum_surveys"):
            self.db.execute(f"DELETE FROM {t} WHERE project=?", (p,))

    def busy_reason(self, dev, action=None):
        if dev in self.stopping or dev in self.pending:
            return "Ein Befehl wird noch übertragen."
        if action == "volume":
            return "Lautstärkemeldung abwarten." if dev in self.audio.pending else ""
        if action and dev in self.jobs and action not in ("pause", "home"):
            return "Ein Auftrag ist noch aktiv."
        return ""

    async def inspect(self, p, s, dev, include_map=True, *, permit=None):
        r = self.get(p, dev)
        # A disabled device may show its local ceiling, without contacting the adapter.
        self.check(p, s, permit=permit, row=r if permit else None)
        data = {
            "project": p,
            "device": dev,
            "level": self.level(p, r, session=s),
            "canArm": self.level(p, r, True) == 4,
            "cap": r["cap"],
            "ready": False,
        }
        data["control"] = bool(permit)
        if not data["level"] and not permit:
            return data
        try:
            view = await self.transport(r, "view", map=include_map)
        except knowledge.UNAVAILABLE:
            view = {"ready": False}
        self.check(p, s, permit=permit, row=r)
        if not self.current(r) or not self.level(p, r, permit=permit, session=s):
            raise ValueError()
        job = self.jobs.get(dev)
        rule = self.arms.get(dev)
        level = self.level(p, r, session=s)
        if level:
            data["survey"] = dict(self.survey.state(r, view), level=level,
                                  canTrack=self.level(p, r) >= 2)
        for key in ("basis", "seq", "connection", "continuity", "surveyRun", "surveyRooms",
                    "volumeBasis", "volumeChanges"):
            view.pop(key, None)
        events = [
            {"stamp": t, "text": m}
            for t, m in self.db.execute(
                "SELECT stamp,text FROM vacuum_events WHERE project=? AND instr(text,?)=1 "
                "ORDER BY id DESC LIMIT 12", (p, dev + " · ")
            )
        ]
        data.update(view)
        data.update(
            level=self.level(p, r, session=s),
            canArm=self.level(p, r, True) == 4,
            # Empty string means the state allows a preview. Rights and arguments
            # remain separate. STOP has its own independent path.
            blockers={
                key: v.block_reason(key, view) or self.busy_reason(dev, key)
                for key in v.COMMANDS if key != "stop"
            },
            # Persistent notifications and schedules keep the regular project limits.
            audio=dict(self.audio.state(r), canConfigure=self.level(p, r) >= 2),
            rooms=r["rooms"],
            zones=r["zones"],
            events=events,
            job=job["label"] if job else "",
            rule=rule["display"] if rule else "",
            awaySeconds=int(time.monotonic() - self.away[dev]) if dev in self.away else 0,
            last=r["last"],
        )
        return data

    def resolve(self, r, view, command):
        c.fields(command, ("action", "arg", "mode"))
        key = command["action"]
        arg = command.get("arg")
        mode = command.get("mode")
        if key in ("volume", "restore"):
            return "volume", self.audio.resolve(r, view, command), None
        if key == "stop":
            raise ValueError()
        if key in ("room", "zone"):
            target = r["rooms" if key == "room" else "zones"][c.label(arg)]
            if target["frame"] != view["frame"]:
                raise ValueError()
            if key == "room":
                if (
                    arg not in self.d.nodes.rooms(r["project"])
                    or view["segments"].get(target["id"]) != target["name"]
                ):
                    raise ValueError()
                arg = target["id"]
            else:
                arg = target["box"]
        if mode is not None:
            if mode not in v.PRESETS["mode"] or key not in v.STARTS:
                raise ValueError()
            if view["state"] == "paused":
                raise v.ActionBlocked("Zum Fortsetzen „Wie eingestellt“ wählen.")
            if mode != view["settings"].get("mode"):
                v.wire("mode", mode, view)
        v.wire(key, arg, view)
        return key, arg, mode

    def plan(self, r, op, value, view, *, setup=None, permit=None):
        """Resolve only approved local names, never treat robot-provided strings as instructions."""
        dev, p = r["device"], r["project"]
        if op in ("limit", "pair"):
            c.fields(value, ("device", "cap", "source") if op == "pair" else ("device", "cap"))
            maximum = 4 if setup and self.d.device_setup(p, setup) else self.level(p)
            return {"cap": c.integer(value["cap"], 0, maximum)}
        if op in ("forget", "disarm"):
            c.fields(value, ("device",))
            return {}
        if self.level(p, r, permit=permit, session=setup) < (1 if op == "simulate" else 2):
            raise ValueError()
        if op in ("quiet", "relay"):
            setting, explanation = self.audio.settings(r, op, value, view)
            return {"setting": setting, "explanation": explanation}
        if op == "unlink":
            c.fields(value, ("device", "kind", "name"))
            if value["kind"] not in ("rooms", "zones") or value["name"] not in r[value["kind"]]:
                raise ValueError()
            return {"kind": value["kind"], "name": value["name"]}
        speaker = (op in ("command", "simulate") and isinstance(value.get("command"), dict)
                   and value["command"].get("action") in ("volume", "restore"))
        if not view["ready"] and not speaker:
            raise v.ActionBlocked(v.NO_STATUS)
        if reason := self.busy_reason(dev):
            raise v.ActionBlocked(reason)
        if op in ("link", "area"):
            if not view["frame"]:
                raise ValueError()
            name = c.label(value["name"])
            if op == "link":
                c.fields(value, ("device", "name", "id"))
                sid = v.segment(value["id"])
                if (
                    sid not in view["mapped"]
                    or name not in self.d.nodes.rooms(p)
                    or any(k != name and t["id"] == sid for k, t in r["rooms"].items())
                ):
                    raise ValueError()
                target = {"id": sid, "name": view["segments"][sid], "frame": view["frame"]}
            else:
                c.fields(value, ("device", "name", "box"))
                if len(r["zones"]) >= 24 and name not in r["zones"]:
                    raise ValueError()
                v.rectangle(value["box"], view["size"])
                target = {"box": value["box"], "frame": view["frame"]}
            return {"name": name, "target": target}
        if op not in ("rule", "command", "simulate"):
            raise ValueError()
        c.fields(
            value, ("device", "command", "schedule", "physical") if op == "rule" else ("device", "command")
        )
        cmd = value["command"]
        action, arg, mode = self.resolve(r, view, cmd)
        if reason := self.busy_reason(dev, action):
            raise v.ActionBlocked(reason)
        result = {"command": cmd, "resolved": arg}
        if op == "rule":
            if action not in ("room", "zone"):
                raise ValueError()
            if not mode:
                # Robots without an electronic mode selector require a separate explicit opt-in.
                if (
                    "mode" in view["actions"]
                    or cmd.get("mode") is not None
                    or value.get("physical") is not True
                ):
                    raise ValueError()
                result["fixed"] = view["settings"]
            result["schedule"] = schedule(value["schedule"])
        return result

    async def validate(self, p, s, op, value, *, permit=None, probe=False):
        manage = op in ("pair", "limit", "forget") and self.available(p) and self.d.device_setup(p, s)
        dev = v.ident(value["device"])
        direct = permit if op == "command" else None
        manual = manage or op in {"link", "area", "unlink", "simulate", "disarm"}
        if not manage:
            self.check(p, s, 1 if op == "simulate" else 2, permit=direct, row=self.get(p, dev) if direct else None)
        marker = self.marker(p)
        view = {}
        source = None
        if op == "pair":
            if self.db.execute("SELECT 1 FROM vacuums WHERE device=?", (dev,)).fetchone():
                raise ValueError()
            if "source" in value:
                source = self.setup_source(p, s, value["source"])
                if value["cap"] != 2:
                    raise ValueError()
            result = await self.call("vacuum", "checkPair" if probe else "pair",
                                     device=dev, scope=c.digest(["valetudo", p]),
                                     source=value.get("source"))
            r = {
                "device": dev,
                "project": p,
                "link": c.token(result["link"]),
                "rooms": {},
                "zones": {},
                "last": "",
                "generation": "",
            }
            if source:
                if result.get("fresh") is not True or self.setup_source(p, s, value["source"]) != source:
                    raise ValueError()
                view["basis"] = c.token(result["connection"])
                r["source"] = value["source"]
        else:
            r = self.get(p, dev)
            if op in ("rule", "command", "simulate", "link", "area") or op == "quiet" and value.get("enabled") is True:
                if not self.level(p, r, permit=direct, session=s if manual else None):
                    raise ValueError()
                view = await self.transport(r, "view")
            if not self.current(r):
                raise ValueError()
            r = self.get(p, dev)
        if manage:
            if (self.level(p) < 2 or op == "limit" and value["cap"] > self.level(p)) and (
                dev in self.pending or dev in self.jobs
            ):
                raise authority.Denied("Diese Änderung würde den Sauger anhalten. Zuerst den Auftrag beenden.")
            if not self.available(p) or not self.d.device_setup(p, s):
                raise ValueError()
        else:
            self.check(p, s, 1 if op == "simulate" else 2, permit=direct, row=r if direct else None)
        if permit:
            permit.check(r)
        if self.marker(p) != marker:
            raise ValueError()
        if op == "command" and self.level(p, r, permit=direct) < 3 or op == "rule" and self.level(p, r, True) < 4:
            raise ValueError()
        plan = self.plan(r, op, value, view, setup=s if manual else None, permit=direct)
        title = TITLES[plan["command"]["action"]] if op in ("command", "simulate") else TITLES[op]
        detail = f"{p} · {dev}\n{title}\n"
        speaker = plan.get("command", {}).get("action") in ("volume", "restore")
        if speaker:
            detail += f"{view['volume']} % → {plan['resolved']} %"
            if r.get("quiet"):
                detail += "\nManuelle Änderungen haben in der laufenden Ruhezeit Vorrang."
        elif op in ("quiet", "relay"):
            detail += plan["explanation"]
        elif op in ("command", "simulate", "rule"):
            cmd = plan["command"]
            detail += (
                rule_label(plan)
                if op == "rule"
                else " · ".join(str(x) for x in (cmd.get("arg"), cmd.get("mode")) if x)
            )
            if cmd["action"] == "start":
                detail += (
                    "Pausierten Auftrag fortsetzen" if view["state"] == "paused" else "Gesamte Wohnung"
                )
            if cmd["action"] in ("zone", "room"):
                detail += (
                    "\n"
                    + ("Segment " if cmd["action"] == "room" else "Zone in cm ")
                    + str(plan["resolved"])
                )
            if cmd["action"] in v.STARTS and not cmd.get("mode"):
                detail += "\nGerätemodus unverändert. Wischaufsatz und Wasser vorher prüfen."
            if op == "command" and dev in self.arms:
                detail += "\nDie aktive Automatik endet."
        elif op in ("limit", "pair"):
            detail += f"Gerätegrenze {plan['cap']} von 4."
            detail += self.d.device_limit_note(plan["cap"], self.level(p))
            if source:
                detail += f"\n{source}\nMQTT-Kennung am Roboter abgleichen. Keine Bedienfreigabe und keine Fahrt."
        elif op == "link":
            target = plan["target"]
            detail += f"{plan['name']} ↔ {target['name']} (Segment {target['id']})"
        elif op == "area":
            detail += f"{plan['name']} · Eckpunkte in cm {plan['target']['box']}"
        elif op == "unlink":
            detail += ("Raum " if plan["kind"] == "rooms" else "Zone ") + plan["name"]
        elif op == "forget":
            detail += "Alle Zuordnungen dieses Roboters löschen. Brokerzugänge bleiben bestehen."
        if op == "rule":
            detail += "\nNur bei bestätigter Abwesenheit ohne Telefonat. Einmal täglich nach Berliner Zeit, höchstens 7 Tage, bis zum Neustart."
        elif op not in ("command", "simulate", "pair", "quiet", "relay"):
            detail += "\nLaufende Freigaben werden aufgehoben."
        basis = view.get("volumeBasis" if speaker or op == "quiet" else "basis")
        signature = c.digest([p, marker, op, value, r["link"], r["generation"], basis, plan, source])
        return r, view, plan, detail, signature

    async def connection_info(self, p, s, value):
        c.fields(value, ("source",))
        source = self.setup_source(p, s, value["source"])
        marker, grant = self.marker(p), s["deviceGrant"]
        info = await self.call("vacuum", "setup")
        # Only the public trust anchor may reach a confirmed local owner.
        der = ssl.PEM_cert_to_DER_cert(info["ca"])
        if not 128 <= len(der) <= 8192 or info["port"] != 8884:
            raise ValueError()
        if (self.setup_source(p, s, value["source"]) != source or marker != self.marker(p)
                or grant != s["deviceGrant"]):
            raise ValueError()
        return dict(host=c.address(info["host"]), port=8884, ca=ssl.DER_cert_to_PEM_cert(der))

    def registration(self, p, s, value):
        c.fields(value, ("source", "device", "digest"))
        dev = v.ident(value["device"])
        c.token(value["digest"], 64)
        source = self.setup_source(p, s, value["source"])
        if self.db.execute("SELECT 1 FROM vacuums WHERE device=?", (dev,)).fetchone():
            raise ValueError()
        detail = (f"{p} · {source}\nMQTT-Zugang für {dev} anlegen\nBenutzer robot-{dev}\n"
                  "Gespeichertes Passwort für den Roboter verwenden. Noch keine Bindung oder Bedienfreigabe.")
        return detail, c.digest([p, self.marker(p), s["deviceGrant"], source, value])

    def notices(self, p, s):
        # Both polling and the last check before speech are automatic deliveries.
        # Preserve regular browser permissions, excluding a manual tab grant.
        if not s:
            return []
        with device_admin.select(s, ""):
            return list(self.audio.notices(p, s, now_local()))

    async def request(self, p, s, a, *, permit=None):
        op = a["verb"]
        if op == "view":
            dev = v.ident(a["device"])
            row = self.get(p, dev)
            if self.d.rights.allowed(p, s, "vacuum", row):
                permit = self.d.rights.browser(p, s, "vacuum", row)
            return await self.inspect(p, s, dev, permit=permit)
        value = json.loads(c.dump(a["value"]))
        if len(c.dump(value)) > 4096:
            raise ValueError()
        if op == "setup":
            return await self.connection_info(p, s, value)
        if op == "checkPair":
            c.fields(value, ("source", "device"))
            await self.validate(p, s, "pair", dict(device=value["device"], source=value["source"], cap=2), probe=True)
            return {"text": "Frische MQTT-Meldung empfangen. Kennung am Roboter vergleichen und Bindung bestätigen."}
        if op in ("command", "rule"):
            row = self.get(p, value["device"])
            permit = (self.d.rights.automatic(p, "vacuum", row) if op == "rule"
                      else permit or self.d.rights.browser(p, s, "vacuum", row))
        if op == "register":
            detail, proof = self.registration(p, s, value)
        else:
            _, _, _, detail, proof = await self.validate(p, s, op, value, permit=permit)
        if op == "simulate":
            return {"text": "Simulation · kein Gerätebefehl\n" + detail}
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 60,
            "vacuum",
            {"op": op, "value": value, "proof": proof, "deadline": time.monotonic() + 60, "permit": permit},
            self.marker(p)[0],
        )
        return {"preview": detail, "token": token, "sensitive": True}

    async def commit(self, p, s, saved, data):
        authority.credentials(self.d.front, data.get("code", ""))
        op = saved["op"]
        permit = saved.get("permit")
        if op == "register":
            value = saved["value"]
            _, proof = self.registration(p, s, value)
            robot = c.token(data["robot"], 64)
            until = min(saved["deadline"], s["deviceGrant"][2], s["expiry"], time.monotonic() + 4)
            if (proof != saved["proof"] or time.monotonic() >= until
                    or not secrets.compare_digest(c.digest(robot.encode()), value["digest"])):
                raise ValueError()
            scope = c.digest(["valetudo", p])
            with self.d.discovery.reserving(value["source"], scope):
                result = await self.call("vacuum", "register", device=value["device"], robot=robot,
                                         source=value["source"], scope=scope, until=until)
            if result != {"added": True}:
                raise ValueError()
            self.d.discovery.fleet_scopes[value["device"]] = (scope, value["source"])
            # A committed account is never rolled back blindly. A late reply
            # cannot confirm setup to a changed project, session or grant.
            if time.monotonic() >= until or self.registration(p, s, value)[1] != proof:
                raise ValueError()
            self.revision(p)
            return {"text": "Zugang angelegt. MQTT am Roboter einrichten und Verbindung prüfen."}
        r, view, plan, _, proof = await self.validate(p, s, op, saved["value"], permit=permit)
        if time.monotonic() >= saved["deadline"]:
            raise ValueError()
        if proof != saved["proof"]:
            if op == "command":
                raise v.ActionBlocked("Gerätestatus oder Freigabe seit der Vorschau geändert. Erneut prüfen.")
            raise ValueError()
        if saved.get("voice"):
            saved["voice"].check()
        dev = r["device"]
        if op == "command":
            self.revision(p)
            if plan["command"]["action"] in ("volume", "restore"):
                if not permit:
                    raise ValueError()
                return {"text": await self.audio.send(r, view, plan["resolved"], now_local(), permit=permit)}
            return {"text": await self.issue(r, view, plan["command"], permit=permit)}
        with self.db:
            if op in ("quiet", "relay"):
                self.audio.configure(r, op, plan["setting"])
                self.event(r, TITLES[op] + (" · ein" if plan["setting"] else " · aus"))
            elif op == "pair":
                r.update(cap=plan["cap"], generation=secrets.token_hex(16), incarnation=secrets.token_hex(16))
                self.db.execute("INSERT INTO vacuums VALUES(?,?,?)", (p, dev, c.dump(r)))
                self.revision(p)
                self.event(r, "Gebunden · Stufe " + str(r["cap"]))
            else:
                if self.cancel(r, TITLES[op]):
                    self.spawn(self.safe_stop(r))
                if op == "forget":
                    self.d.rights.forget(p, "vacuum", r)
                    self.survey.forget(r)
                    self.d.house.drop(p, "twin", lan.key("vacuum", dev))
                    self.db.execute("DELETE FROM vacuums WHERE device=? AND project=?", (dev, p))
                elif op == "limit":
                    r["cap"] = plan["cap"]
                elif op == "unlink":
                    del r[plan["kind"]][plan["name"]]
                elif op in ("link", "area"):
                    r["rooms" if op == "link" else "zones"][plan["name"]] = plan["target"]
                elif op == "rule":
                    rule = plan["schedule"]
                    rule.update(
                        command=plan["command"], permit=permit,
                        until=time.monotonic() + GRANT_SECONDS,
                        connection=view["connection"],
                        fixed=plan.get("fixed"),
                        epoch=self.marker(p)[1],
                        display=rule_label(plan),
                    )
                    self.arms[dev] = rule
                self.write(r)
        return {"text": TITLES[op] + " · übernommen"}

    def safe_away(self, p, view):
        if view.get("away") is not True or view.get("call") is not False:
            return False
        for room in self.d.nodes.rooms(p).values():
            occ = self.d.nodes.occupancy(p, room)
            if any(occ["sources"].values()) or room["camera"] and occ["value"] is not False:
                return False
        return True

    async def issue(self, r, view, command, auto=False, job=None, *, permit=None):
        p, dev = r["project"], r["device"]
        if job:
            permit = job["permit"]
        if not permit:
            raise ValueError()
        permit.check(r)
        if (
            dev in self.stopping
            or dev in self.pending
            or not self.current(r)
            or self.level(p, r, auto, permit=permit) < (4 if auto else 3)
            or auto
            and (
                dev not in self.arms
                or not self.safe_away(p, view)
                or view["state"] != "docked"
                or (view["battery"] or 0) < 50
                or self.arms[dev]["connection"] != view["connection"]
            )
        ):
            raise ValueError()
        key, arg, mode = self.resolve(r, view, command)
        if key == "volume":
            raise ValueError()  # A speaker action must not create or modify a motion lease.
        if job is None:
            if (getattr(self.d, "life", None) and self.d.life.house.get(p, {}).get("run")
                    and key not in ("home", "pause", "stop")):
                raise ValueError()
            if dev in self.jobs and key not in ("home", "pause"):
                raise ValueError()
            if not auto:
                self.arms.pop(dev, None)
                self.away.pop(dev, None)
            else:
                r["last"] = now_local().date().isoformat()
                with self.db:
                    self.write(r)  # consume before publish, never replay on timeout
            limit = self.arms[dev]["minutes"] if auto else 150
            job = {
                "run": secrets.token_hex(16),
                "auto": auto, "permit": permit,
                "until": time.monotonic() + limit * 60,
                "command": command,
                "epoch": self.marker(p)[1],
                "generation": r["generation"],
                "frame": view["frame"],
                "connection": view["connection"],
                "stage": "pending",
                "label": TITLES[key],
                "started": False,
            }
            self.jobs[dev] = job
        elif self.jobs.get(dev) is not job:
            raise ValueError()
        if mode and mode != view["settings"].get("mode"):
            key, arg = "mode", mode
            job["stage"] = "mode"
        else:
            job["stage"] = "sent"
        job.update(key=key, arg=arg, sent=time.monotonic(), label=TITLES[key] + " · Rückmeldung ausstehend")
        self.pending.add(dev)
        try:
            result = await self.transport(
                r,
                "send",
                action=key,
                arg=arg,
                auto=auto,
                run=job["run"],
                until=time.monotonic() + 3,
                basis=view["basis"],
            )
            permit.check(r)
            if (
                self.jobs.get(dev) is not job
                or not self.current(r)
                or self.level(p, r, auto, permit=permit) < (4 if auto else 3)
            ):
                raise ValueError()
            job["seq"] = result["seq"]
            with self.db:
                self.event(r, ("Automatik · " if auto else "") + job["label"])
            if key == "locate":
                self.finish(r, "Suchton gesendet · akustisch prüfen")
            return job["label"] if key != "locate" else "Suchton gesendet."
        except (Exception, asyncio.CancelledError):
            if self.jobs.get(dev) is job:
                with self.db:
                    if self.cancel(r, "Versand unklar · keine Wiederholung"):
                        self.spawn(self.safe_stop(r))
            raise
        finally:
            self.pending.discard(dev)

    def finish(self, r, note):
        self.jobs.pop(r["device"], None)
        with self.db:
            self.event(r, note)

    async def monitor(self, r, view, job, now):
        dev, p = r["device"], r["project"]
        key = job["key"]
        auto = job["auto"]
        permit = job["permit"]
        permit.check(r)
        if (
            self.level(p, r, auto, permit=permit) < (4 if auto else 3)
            or job["epoch"] != self.marker(p)[1]
            or job["generation"] != r["generation"]
            or job["connection"] != view["connection"]
            or not view["ready"]
            or view["state"] == "error"
            or view["dock"] == "error"
            or now >= job["until"]
            or job["command"]["action"] in ("zone", "room")
            and job["frame"] != view["frame"]
        ):
            raise ValueError()
        if auto:
            arm = self.arms[dev]
            if (
                now >= arm["until"]
                or not slot(arm, now_local())
                or not self.safe_away(p, view)
                or arm["presence"] != view["continuity"]
            ):
                raise ValueError()
        if key in v.STARTS and view["call"] is True:
            if view["state"] == "cleaning":
                await self.issue(r, view, {"action": "pause"}, permit=permit)
                return
            raise ValueError()
        field = key if key in v.PRESETS else "dock" if key == "empty" else "state"
        fresh = view["seq"].get(field, 0) > job["seq"].get(field, 0)
        if not job["started"] and now - job["sent"] > 45:
            raise ValueError()
        if key in v.STARTS:
            if fresh and view["state"] == "cleaning" and not job["started"]:
                job.update(started=True, label="Reinigung bestätigt")
                with self.db:
                    self.event(r, job["label"])
            if fresh and job["started"] and view["state"] in ("returning", "idle", "docked", "paused"):
                self.finish(r, v.STATES[view["state"]])
                await self.transport(r, "release", run=job["run"])
                return
            await self.transport(r, "renew", run=job["run"])
        elif fresh and key in v.PRESETS and view["settings"][key] == job["arg"]:
            if job["stage"] == "mode":
                await self.issue(r, view, job["command"], auto, job)
            else:
                self.finish(r, TITLES[key] + " bestätigt")
        elif fresh and (
            (key == "home" and view["state"] in ("returning", "docked"))
            or (key == "pause" and view["state"] in ("paused", "idle", "docked"))
            or (key == "empty" and view["dock"] == "emptying")
        ):
            self.finish(r, TITLES[key] + " bestätigt")

    def notify(self, r, view):
        warnings = []
        if view.get("state") == "error" or view.get("dock") == "error":
            warnings.append("Gerät oder Station meldet eine Störung")
        if view.get("battery") is not None and view["battery"] < 15 and view["state"] != "docked":
            warnings.append("Akkustand unter 15 %")
        for key, val in view.get("parts", {}).items():
            if (
                key.startswith("part:")
                and val <= (10 if key in view["percent"] else 0)
                or key.startswith("dock:")
                and val in ("missing", "empty", "full")
            ):
                warnings.append("Wartung prüfen · " + key)
        dev = r["device"]
        old, last = self.notes.get(dev, ([], -61))
        if warnings != old and warnings:
            if time.monotonic() - last < 60:
                return
            self.d.schedule.notify(r["project"], "Sauger · " + dev, " · ".join(warnings))
            last = time.monotonic()
        self.notes[dev] = (warnings, last)

    def idle(self, r):
        dev = r["device"]
        current = self.observed.get(dev)
        return bool(
            self.level(r["project"], r) and current and current[0] == r["generation"]
            and time.monotonic() - current[1] < 8 and current[2]
            and dev not in self.jobs and dev not in self.pending and dev not in self.stopping
        )

    async def tick(self, r):
        dev, p = r["device"], r["project"]
        if dev in self.pending or dev in self.stopping:
            return
        job = self.jobs.get(dev)
        arm = self.arms.get(dev)
        try:
            if arm:
                arm["permit"].check(r)
            permit = job.get("permit") if job and not job["auto"] else None
            audio_only = not permit and self.level(p, r) < 1
            if audio_only:
                permit = self.audio.pending.get(dev, {}).get("permit")
            if self.level(p, r, permit=permit) < 1:
                raise ValueError()
            view = await self.transport(r, "view")
            if (
                not self.current(r)
                or dev in self.pending
                or not self.level(p, r, permit=permit)
                or self.jobs.get(dev) is not job
                or self.arms.get(dev) is not arm
            ):
                return
            if not view["ready"] and (not view.get("speakerOnline") or job or arm):
                raise ValueError()
            # A user can revoke a persistent audio setting during the status read.
            r = self.get(p, dev)
            pending_audio = self.audio.pending.get(dev)
            try:
                clock = now_local()
                if audio_only:
                    self.audio.observe(r, view)
                    return
                self.audio.fault(r, view, clock)
                await self.audio.tick(r, view, clock)
            except Exception:  # A late reply cannot cancel a newer user command.
                if (self.current(r) and pending_audio is not None
                        and self.audio.pending.get(dev) is pending_audio):
                    self.audio.pending.pop(dev)
            if not view["ready"]:
                self.observed.pop(dev, None)
                self.survey.stop(r)
                return
            if (not self.current(r) or dev in self.pending or dev in self.stopping
                    or self.jobs.get(dev) is not job or self.arms.get(dev) is not arm
                    or not self.level(p, r, permit=permit)):
                return
            r = self.get(p, dev)
            self.notify(r, view)
            now = time.monotonic()
            self.observed[dev] = (r["generation"], now,
                view["state"] in ("idle", "docked") and view.get("dock") in (None, "idle"))
            if job:
                await self.monitor(r, view, job, now)
                return
            if dev in self.survey.active:
                self.spawn(self.survey.observe(r, view))
            if not arm:
                return
            if (
                self.level(p, r, True) < 4
                or now >= arm["until"]
                or arm["epoch"] != self.marker(p)[1]
                or arm["connection"] != view["connection"]
                or view["state"] == "error"
                or view["dock"] == "error"
                or arm["fixed"] is not None
                and ("mode" in view["actions"] or arm["fixed"] != view["settings"])
            ):
                raise ValueError()
            cmd = arm["command"]
            target = r["rooms" if cmd["action"] == "room" else "zones"][cmd["arg"]]
            if (
                target["frame"] != view["frame"]
                or cmd["action"] == "room"
                and view["segments"].get(target["id"]) != target["name"]
            ):
                raise ValueError()
            clock = now_local()
            if arm.get("presence", view["continuity"]) != view["continuity"]:
                self.away.pop(dev, None)
            arm["presence"] = view["continuity"]
            if (not self.safe_away(p, view) or
                    getattr(self.d, "life", None) and self.d.life.house.get(p, {}).get("run")):
                self.away.pop(dev, None)
                return
            self.away.setdefault(dev, now)
            if (
                now - self.away[dev] >= 120
                and slot(arm, clock)
                and r["last"] != clock.date().isoformat()
                and view["state"] == "docked"
                and (view["battery"] or 0) >= 50
                and view["dock"] in (None, "idle")
            ):
                await self.issue(r, view, arm["command"], True, permit=arm["permit"])
        except Exception:  # noqa: BLE001 - any monitoring failure must revoke the running job
            if self.current(r):
                self.audio.reset(dev)
            self.away.pop(dev, None)
            self.observed.pop(dev, None)
            if self.current(r):
                self.survey.stop(r)
            if self.current(r) and self.jobs.get(dev) is job and (dev in self.jobs or dev in self.arms):
                with self.db:
                    stop = self.cancel(r, "Freigabe, Zeitfenster oder Rückmeldung verloren · Automatik aus")
                if stop:
                    await self.safe_stop(r)
                if self.current(r):
                    self.d.schedule.notify(
                        p,
                        "Sauger · " + dev,
                        "Auftrag unterbrochen. Zustand am Gerät prüfen. Kein automatischer Neustart.",
                    )

    async def loop(self):
        while self.enabled and not self.closing:
            await asyncio.gather(*(self.tick(r) for r in self.rows()))
            await asyncio.sleep(2)

    async def shutdown(self):
        self.closing = True
        self.survey.active.clear()
        if self.enabled:
            with self.db:
                for p in {
                    r["project"]
                    for r in self.rows()
                    if r["device"] in self.jobs or r["device"] in self.arms
                }:
                    self.abort(p, "B1 beendet")
        if self.tasks:
            await asyncio.gather(*tuple(self.tasks), return_exceptions=True)


def rule_label(plan):
    rule, cmd = plan["schedule"], plan["command"]

    def fmt(m):
        return f"{m // 60:02d}:{m % 60:02d}"

    days = " ".join(("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[i] for i in rule["days"])
    return f"{cmd['arg']} · {cmd.get('mode') or 'Gerätemodus'} · {days} {fmt(rule['start'])}–{fmt(rule['end'])} · bis {rule['minutes']} Min."
