"""Local owner boundary, device lifecycle and bounded closed-loop control."""

import asyncio
import contextlib
import json
import os
import secrets
import time
from pathlib import Path
from .. import authority, manual
from . import catalog as c, rpc, twin

TABLES = ("node_rooms", "node_devices", "node_releases", "node_events", "node_ir")
SCHEMA = """
CREATE TABLE IF NOT EXISTS node_ir(project TEXT, device TEXT, id TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS node_rooms(project TEXT, name TEXT, body TEXT, PRIMARY KEY(project,name));
CREATE TABLE IF NOT EXISTS node_devices(project TEXT, device TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS node_releases(project TEXT,device TEXT,version TEXT PRIMARY KEY,body TEXT,tested INTEGER);
CREATE TABLE IF NOT EXISTS node_events(id INTEGER PRIMARY KEY, project TEXT, stamp INTEGER, text TEXT);
CREATE TABLE IF NOT EXISTS node_revoke(device TEXT PRIMARY KEY,binding TEXT);
"""
NAMES = {
    "room": "Raum und Quellen speichern",
    "dropRoom": "Leeren Raum entfernen",
    "probe": "USB-Chip abfragen · Neustart möglich",
    "register": "Gerät an dieses Projekt binden",
    "commission": "Gerät zuordnen und Firmware automatisch bauen · USB-Schreiben separat bestätigen",
    "build": "Firmware lokal übersetzen, prüfen und signieren",
    "flash": "USB-Speicher überschreiben und prüfen",
    "rollback": "Geprüfte Firmware per USB wiederherstellen",
    "set": "Begrenzten Ausgangstest starten",
    "rule": "Zeitlich begrenzte Automatik aktivieren",
    "disarm": "Automatik entfernen",
    "resume": "Gerät erneut prüfen",
    "forget": "Zugang widerrufen und Gerätehistorie entfernen",
    "limit": "Gerätefreigabe ändern und pausieren",
    "move": "Position ändern und pausieren",
}
FAIL = (
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    ArithmeticError,
    IndexError,
    OSError,
    TimeoutError,
)


def key(row):
    return dict(device=row["device"], binding=row["binding"])


def manifest(m):
    return {k: m[k] for k in ("version", "device", "binding", "spec", "sha")}


def fresh(row):
    return row and time.monotonic() - row["stamp"] <= c.FRESH


class Home:
    def __init__(self, d):
        self.d, self.db = d, d.db
        self.enabled = os.getenv("B1_NODES_ENABLED") == "true" and not d.front.remote
        self.call = rpc.call
        self.db.executescript(SCHEMA)
        self.live = {}
        self.jobs = {}
        self.lease = {}
        self.presence = {}
        self.trials = {}
        self.next_run = {}
        self.since = {}
        self.tasks = set()
        self.online = False
        self.usb = False
        self.cleaning = False
        # A previous process may have died between writing the flash and receiving an acknowledgement.
        with self.db:
            for r in self.devices():
                if r["state"] in ("Test", "Bereit", "Installation") or r["rule"]:
                    r.update(state="Pausiert", rule=None)
                    self.save(r)

    def rooms(self, p):
        return {
            name: json.loads(body)
            for name, body in self.db.execute(
                "SELECT name,body FROM node_rooms WHERE project=? ORDER BY name", (p,)
            )
        }

    def devices(self, p=None):
        rows = self.db.execute(
            "SELECT body FROM node_devices"
            if p is None
            else "SELECT body FROM node_devices WHERE project=?",
            () if p is None else (p,),
        )
        return [json.loads(body) for (body,) in rows]

    def get(self, p, device):
        row = self.db.execute(
            "SELECT body FROM node_devices WHERE project=? AND device=?", (p, c.ident(device))
        ).fetchone()
        if not row:
            raise ValueError()
        return json.loads(row[0])

    def same(self, r):
        try:
            return self.get(r["project"], r["device"])["generation"] == r["generation"]
        except ValueError:
            return False

    def save(self, r):
        self.db.execute(
            "INSERT INTO node_devices VALUES(?,?,?) ON CONFLICT(device) DO UPDATE SET body=excluded.body WHERE node_devices.project=excluded.project",
            (r["project"], r["device"], c.dump(r)),
        )

    def log(self, p, text):
        self.db.execute(
            "INSERT INTO node_events(project,stamp,text) VALUES(?,?,?)",
            (p, int(time.time()), text[:260]),
        )
        self.db.execute(
            "DELETE FROM node_events WHERE project=? AND id NOT IN (SELECT id FROM node_events WHERE project=? ORDER BY id DESC LIMIT 100)",
            (p, p),
        )

    def releases(self, r):
        return [
            dict(json.loads(body), tested=bool(tested))
            for body, tested in self.db.execute(
                "SELECT body,tested FROM node_releases WHERE project=? AND device=? ORDER BY rowid DESC",
                (r["project"], r["device"]),
            )
        ]

    def available(self, p):
        return (
            self.enabled
            and not self.d.front.remote
            and not self.d.policy.stopped
            and not self.d.initiative.private(p)
        )

    def level(self, p, r=None, *tools):
        if not self.available(p):
            return 0
        # Hardware limits and rules always use their own ceilings.
        limit = self.d.policy.limit if "rules" in tools else self.d.policy.manual_limit
        return min(limit(p, t, r["cap"] if r else 4) for t in ("nodes", "home", *tools))

    def can_arm(self, p, r):
        if self.level(p, r, "rules") < 3:
            return False
        try:
            self.d.rights.automatic(p, "nodes", r)
        except ValueError:
            return False
        return True

    def recovery_allowed(self, p, r):
        # Recovery is an automatic USB action after the manual installation.
        return self.available(p) and all(self.d.policy.limit(p, tool, r["cap"]) >= 4
                                          for tool in ("home", "nodes", "firmware"))

    def require(self, p, n, r=None, *tools):
        if self.level(p, r, *tools) < n or "rules" in tools and not self.d.automation:
            raise ValueError("Freigabe fehlt")

    def occupancy(self, p, room):
        now = time.monotonic()
        result = {}
        for r in self.devices(p):
            if (
                r["room"] != room["name"]
                or r["state"] != "Bereit"
                or "motion" not in r["spec"]["parts"]
                or self.level(p, r) < 3
            ):
                continue
            f = self.live.get(r["device"])
            if fresh(f) and not f["faults"]:
                result["Sensor · " + r["name"]] = bool(f["sample"]["values"]["motion"])
        if room["camera"]:
            cameras = []
            for stream in getattr(getattr(self.d.front, "rooms", None), "live", {}):
                grant = stream.grant
                if (
                    grant.scope.project != p
                    or grant.room != room["name"]
                    or "presence" not in stream.flags
                ):
                    continue
                try:
                    for tool in ("cameras", "vision"):
                        self.d.policy.require(p, tool, 3, grant.cap)
                    stream.check("detect")
                    stream.scene.expire(now)
                    if (
                        stream.scene.last is not None
                        and stream.scene.count is not None
                        and stream.scene.ambiguous is None
                    ):
                        cameras.append(bool(stream.scene.count))
                except FAIL:
                    continue
            if cameras and len(set(cameras)) == 1:
                result["Kamerasignal"] = cameras[0]
            else:
                return dict(
                    value=None, sources=result, reason="Kamerasignal fehlt oder widerspricht sich"
                )
        if room["voice"]:
            hint = self.presence.get((p, room["name"]))
            if hint and hint[0] <= now:
                self.presence.pop((p, room["name"]), None)
            if hint and hint[0] > now:
                try:
                    hint[1].check()
                    self.require(p, 3, None, "speakers")
                    result["Sprachhinweis"] = True
                except FAIL:
                    self.presence.pop((p, room["name"]), None)
        values = set(result.values())
        return dict(
            value=next(iter(values)) if len(values) == 1 else None,
            sources=result,
            reason="Unklar"
            if not values
            else "Widerspruch"
            if len(values) > 1
            else "Belegt"
            if True in values
            else "Keine Bewegung",
        )

    async def voice(self, ctx, intent):
        from ..speakers.profiles import normal

        p = ctx.project
        if ctx.previous or "nodes" not in ctx.rights or ctx.cap < 3 or ctx.overlap:
            raise ValueError()
        self.require(p, 3)
        if intent.arg == "gerätestopp":
            (r,) = [r for r in self.devices(p) if normal(r["name"]) == intent.value]
            return self.stop(p, r["device"])["text"]
        (room,) = [v for n, v in self.rooms(p).items() if normal(n) == intent.value]
        if not room["voice"] or ctx.stream and ctx.stream.grant.room != room["name"]:
            raise ValueError()
        ctx.check()
        if intent.arg == "ich bin im":
            self.presence[p, room["name"]] = (time.monotonic() + 45, ctx.session_only())
            return "Raumhinweis für 45 Sekunden berücksichtigt."
        rows = [r for r in self.devices(p) if r["room"] == room["name"] and self.level(p, r) >= 3]
        ready = sum(r["state"] == "Bereit" and bool(fresh(self.live.get(r["device"]))) for r in rows)
        return (
            f"{room['name']}. {ready} von {len(rows)} Geräten bereit. "
            + self.occupancy(p, room)["reason"]
            + "."
        )

    def state(self, p, *, setup=None):
        visible = self.enabled and not self.d.front.remote and not self.d.initiative.private(p)
        ordinary = visible or self.d.vacuum.level(p) >= 1
        floor = ordinary or bool(setup and self.d.vacuum.available(p) and self.d.device_setup(p, setup))
        rooms = self.rooms(p) if floor else {}
        rows = []
        now = time.monotonic()
        for r in self.devices(p) if visible else ():
            dev = r["device"]
            f = self.live.get(dev)
            live = f if fresh(f) else None
            lease = self.lease.get(dev)
            versions = [
                dict({k: m[k] for k in ("version", "stamp", "size", "sha", "tested")},
                     compatible=all(m.get(k) == r[k] for k in ("spec", "device", "binding")))
                for m in self.releases(r)
            ]
            rows.append(
                dict(
                    {
                        k: r[k]
                        for k in (
                            "device",
                            "name",
                            "room",
                            "x",
                            "y",
                            "spec",
                            "state",
                            "cap",
                            "active",
                            "target",
                            "rule",
                            "note",
                            "stats",
                        )
                    },
                    level=self.level(p, r),
                    infrared=self.d.ir.state(p, setup, r),
                    canArm=self.can_arm(p, r),
                    canSimulate=bool(setup and self.d.device_admin(p, setup) and r["cap"] >= 1),
                    control=self.d.rights.allowed(p, setup, "nodes", r),
                    firmwareLevel=self.level(p, r, "firmware"),
                    canRecover=self.recovery_allowed(p, r),
                    flashBusy=bool(self.usb or dev in self.jobs or dev in self.trials or lease or r["rule"]),
                    versions=versions,
                    working=self.jobs.get(dev, ""),
                    plan=c.wiring(r["spec"]),
                    sample=live["sample"] if live else None,
                    age=round(now - live["stamp"]) if live else None,
                    alerts=live["faults"] if live else ["Keine aktuellen Daten"],
                    command=dict(
                        confirmed=lease["confirmed"],
                        remaining=max(0, round(lease["until"] - now)),
                        levels=lease["levels"],
                    )
                    if lease
                    else None,
                    proposals=twin.learned(r)
                    if self.level(p, r) >= 1 and self.d.policy.limit(p, "memory") >= 2
                    else {},
                    suggestions={
                        k: twin.preference(v)
                        for k, v in r["manual"].items()
                        if twin.preference(v) is not None
                    }
                    if self.level(p, r) >= 1 and self.d.policy.limit(p, "memory") >= 2
                    else {},
                )
            )
        return dict(
            enabled=visible,
            floor=floor,
            level=self.level(p),
            commissionLevel=min(self.level(p), self.d.life.level(p, "firmware", "home", "nodes")),
            online=visible and self.online,
            usb=visible and Path(rpc.SOCKETS["usb"]).is_socket(),
            boards=c.HARDWARE,
            parts=c.PARTS,
            kinds=twin.KINDS,
            addresses=c.OPT,
            units={k: v[2] for k, v in c.MEASURES.items()},
            rooms=[dict(rr, occupancy=self.occupancy(p, rr) if ordinary else
                        dict(value=None, reason="Nur Einrichtung", sources={})) for rr in rooms.values()],
            devices=rows,
            events=[
                dict(stamp=t, text=m)
                for t, m in self.db.execute(
                    "SELECT stamp,text FROM node_events WHERE project=? ORDER BY id DESC LIMIT 20", (p,)
                )
            ]
            if visible
            else [],
        )

    def spawn(self, job):
        try:
            task = asyncio.get_running_loop().create_task(job)
        except RuntimeError:
            job.close()
            return
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def off(self, r):
        with contextlib.suppress(Exception):
            await self.call("bus", "stop", **key(r))

    def pause(self, r, reason, clear=True, *, lost=False):
        dev = r["device"]
        if hasattr(self.d, "life"):
            from ..life import routines
            routines.paused(self.d.life, r, lost)
        self.d.world.control.interrupt(r["project"], dev, lost=lost)
        self.lease.pop(dev, None)
        self.live.pop(dev, None)
        self.trials.pop(dev, None)
        self.since.pop(dev, None)
        self.next_run.pop(dev, None)
        r.update(generation=secrets.token_hex(16), state="Pausiert", rule=None, note=reason)
        if hasattr(self.d, "life") and dev in self.d.life.repairs:
            self.d.life.repairs[dev]["paused"] = r["generation"]
        if clear:
            r["target"] = ""
        self.save(r)
        self.log(r["project"], r["name"] + " · " + reason)
        if self.enabled:
            self.spawn(self.off(r))

    def stop(self, p, dev):
        with self.db:
            self.pause(self.get(p, dev), "Gerätestopp")
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        spec = self.get(p, dev)["spec"]
        if "gateway" in spec:
            return dict(text="IR gesperrt. Zigbee-Verbindung endet spätestens nach Ablauf der 10-s-Freigabe. Bereits geschaltete Geräte bleiben unverändert.")
        if spec["parts"] == ["ir"]:
            return dict(text="IR-Hub gesperrt. Bereits übertragene Tasten lassen sich nicht zurücknehmen.")
        return dict(
            text="Gerät gesperrt. AUS angefordert. Lokaler Befehlsablauf spätestens nach 15 Sekunden."
        )

    def abort(self, p):
        for r in self.devices(p):
            self.pause(r, "Freigaben widerrufen")
        self.presence = {k: v for k, v in self.presence.items() if k[0] != p}

    def revoke(self, r):
        self.db.execute("INSERT OR REPLACE INTO node_revoke VALUES(?,?)", tuple(key(r).values()))
        for row in self.d.ir.rows(r["project"], r):
            self.d.rights.forget(r["project"], "ir", row)
        for table in ("node_devices", "node_releases", "node_ir"):
            self.db.execute(
                f"DELETE FROM {table} WHERE project=? AND device=?", (r["project"], r["device"])
            )

    def erase(self, p):
        self.abort(p)
        for r in self.devices(p):
            self.revoke(r)
        for table in TABLES:
            self.db.execute(f"DELETE FROM {table} WHERE project=?", (p,))

    async def cleanup(self):
        for dev, binding in self.db.execute("SELECT * FROM node_revoke LIMIT 8").fetchall():
            try:
                await self.call("bus", "remove", device=dev, binding=binding)
                await self.call("build", "purge", device=dev, binding=binding)
                with self.db:
                    self.db.execute(
                        "DELETE FROM node_revoke WHERE device=? AND binding=?", (dev, binding)
                    )
            except Exception:
                continue

    def store_room(self, p, room):
        """Share the same actuator and presence invalidation for edits and survey approvals."""
        for r in self.devices(p):
            if r["room"] == room["name"]:
                self.pause(r, "Raum geändert")
        self.presence.pop((p, room["name"]), None)
        self.db.execute(
            "INSERT OR REPLACE INTO node_rooms VALUES(?,?,?)", (p, room["name"], c.dump(room))
        )

    def floor_warning(self, p):
        if self.d.vacuum.rows(p):
            return "\nAlle Saugeraufträge und Regeln des Projekts enden. Raumsegment neu zuordnen."
        return ""

    def validate(self, p, s, op, a, *, permit=None):
        if (
            s.get("project") != p
            or s.get("private")
            or s.get("expiry", float("inf")) <= time.monotonic()
            or op not in NAMES
        ):
            raise ValueError()
        layout = op in ("room", "dropRoom")
        manage = (op in ("room", "dropRoom", "register", "probe")
                  and (self.available(p) or layout and self.d.vacuum.available(p))
                  and self.d.device_setup(p, s))
        admin = self.available(p) and self.d.device_admin(p, s)
        if admin and op in {"move", "limit", "forget", "resume", "disarm"}:
            manage = True
        if op == "set":
            if not permit:
                raise ValueError()
            permit.check(self.get(p, a["device"]), 3)
        elif layout and max(self.level(p), self.d.vacuum.level(p)) < 2 and manage:
            if any(r["room"] == a["name"] for r in self.devices(p)) or self.d.vacuum.working(p):
                raise authority.Denied("Diese Raumänderung würde Geräte anhalten. Gerätefreigaben prüfen.")
        elif not manage and (not layout or self.d.vacuum.level(p) < 2):
            self.require(p, 2)
        rooms = self.rooms(p)
        if op == "probe":
            if not manage:
                self.require(p, 2, None, "firmware")
            c.fields(a, ())
            if self.usb or self.lease or self.trials:
                raise ValueError()
            return "Nur den lokal ausgewählten USB-Anschluss abfragen. Versorgung und Lasten vorher sichern."
        if op == "room":
            room = twin.room(a)
            if (
                room["name"] not in rooms
                and len(rooms) >= 32
                or any(
                    name != room["name"]
                    and (name.casefold() == room["name"].casefold() or twin.overlap(room, b))
                    for name, b in rooms.items()
                )
            ):
                raise ValueError()
            for r in self.devices(p):
                if r["room"] == room["name"]:
                    twin.position(r, room)
            return c.dump(room) + "\nGeräte in diesem Raum werden pausiert." + self.floor_warning(p)
        if op == "dropRoom":
            c.fields(a, ("name",))
            if a["name"] not in rooms or any(r["room"] == a["name"] for r in self.devices(p)):
                raise ValueError()
            return a["name"] + self.floor_warning(p)
        dev = c.ident(a["device"])
        if dev in self.jobs or self.d.world.control.reserved(p, dev):
            raise ValueError("Geräteauftrag läuft")
        if op in ("register", "commission"):
            if op == "commission":
                self.d.world.require(p, 3, "journey", "firmware", "home", "nodes")
                if not self.d.life.enabled or authority.level(a["cap"]) < 3:
                    raise ValueError()
            c.fields(a, ("device", "spec", "name", "room", "x", "y", "cap", "checked"))
            if not manage:
                self.require(p, 2, None, "firmware")
            spec = c.profile(a["spec"])
            probe = s["nodeProbe"]
            if (
                probe["device"] != dev
                or probe["board"] != spec["board"]
                or probe["expires"] <= time.monotonic()
            ):
                raise ValueError()
            if a["checked"] is not True or authority.level(a["cap"]) > self.level(p) and not manage:
                raise ValueError()
            if self.db.execute(
                "SELECT 1 FROM node_devices WHERE device=? UNION SELECT 1 FROM node_revoke WHERE device=?",
                (dev, dev),
            ).fetchone():
                raise ValueError()
            name = c.label(a["name"])
            if any(row["name"].casefold() == name.casefold() for row in self.devices(p)):
                raise ValueError()
            twin.position(a, rooms[a["room"]])
            return f"{dev} · {name} · {a['room']} · Stufe {a['cap']}\n" + c.wiring(spec)
        r = self.get(p, dev)
        spec = r["spec"]
        title = r["name"] + " · " + dev + " · " + r["room"] + "\n"
        extra = {
            "move": ("room", "x", "y"),
            "limit": ("cap",),
            "flash": ("version", "erase", "recover"),
            "rollback": ("version", "erase"),
            "set": ("output", "level", "duration"),
            "rule": ("rule",),
        }
        c.fields(a, ("device", *extra.get(op, ())))
        if op == "move":
            twin.position(a, rooms[a["room"]])
        elif op == "limit":
            if authority.level(a["cap"]) > self.level(p) and not admin:
                raise ValueError()
        elif op in ("build", "flash", "rollback"):
            if dev in self.lease or dev in self.trials or r["rule"]:
                raise ValueError()
            self.require(p, 2 if op == "build" else 3, r, "firmware")
            title += c.wiring(spec) + "\n"
            if op != "build":
                if self.usb or a["erase"] is not True:
                    raise ValueError()
                m = self.release(r, a["version"])
                if op == "rollback" and (
                    not m["tested"] or r["active"] == a["version"] and r["state"] == "Bereit"
                ):
                    raise ValueError()
                title += f"SHA-256 {m['sha']} · {m['size']} Byte\nBisherige Firmware wird überschrieben. USB verbunden lassen.\n"
                if c.flag(a.get("recover", False)):
                    if not self.recovery_allowed(p, r):
                        raise ValueError("Für automatische Wiederherstellung ist Stufe 4 erforderlich.")
                    old = self.release(r, r["active"])
                    if old["version"] == m["version"] or not old["tested"]:
                        raise ValueError()
                    title += (
                        "Ein Wiederherstellungsversuch per USB bei fehlender Rückmeldung · "
                        + old["sha"]
                        + "\n"
                    )
        elif op == "resume":
            if not admin or r["cap"] < 2:
                self.require(p, 2, r)
            if r["state"] != "Pausiert" or not r["active"] or r["target"]:
                raise ValueError()
            if not self.release(r, r["active"])["tested"]:
                raise ValueError()
        elif op in ("rule", "set"):
            if op == "rule":
                self.require(p, 3, r)
                if not permit:
                    raise ValueError()
                permit.check(r)
            f = self.ready(r)
            if dev in self.lease or r["rule"] or any(f["levels"].values()):
                raise ValueError()
            if op == "rule":
                rule = twin.rule(spec, a["rule"])
                self.require(p, 4 if rule["adapt"] else 3, r, "rules")
                title += (
                    "Bewegung erforderlich · 24 Stunden · Zeiten in Berlin · 60 Sekunden Pause · "
                    + c.dump(rule)
                    + "\n"
                )
            else:
                levels = c.zero(spec)
                levels[a["output"]] = a["level"]
                if not any(c.levels(spec, levels).values()):
                    raise ValueError()
                c.integer(a["duration"], 15, 600)
                title += "Exklusive Ausgabe, alle anderen Kanäle aus · Ablauf über lokalen Wächter bis zu 15 s später\n"
        elif op not in ("disarm", "forget"):
            raise ValueError()
        return title + c.dump(a)

    def proof(self, p, s, op, a, *, permit=None):
        text = self.validate(p, s, op, a, permit=permit)
        if op == "register":
            effective = min(self.d.policy.limit(p, tool) for tool in ("home", "nodes"))
            text += self.d.device_limit_note(a["cap"], effective)
        generation = (
            None
            if op in ("room", "dropRoom", "register", "commission", "probe")
            else self.get(p, a["device"])["generation"]
        )
        return text, c.digest([text, a, generation, self.d.policy.view(p)["epoch"]])

    async def request(self, p, s, a, *, permit=None):
        op = a["verb"]
        if op == "status" and s.get("project") == p and not s.get("private"):
            return dict(project=p, nodes=self.state(p, setup=s))
        v = json.loads(c.dump(a.get("value", {})))
        if len(c.dump(v)) > 16000:
            raise ValueError()
        if op in ("irSend", "irLearn", "irDelete"):
            return await self.d.ir.request(p, s, op, v)
        if op == "simulate":
            if s.get("project") != p or s.get("private"):
                raise ValueError()
            c.fields(v, ("device", "rule"))
            r = self.get(p, v["device"])
            if not self.d.device_admin(p, s) or not self.available(p) or r["cap"] < 1:
                self.require(p, 1, r)
            rule = twin.rule(r["spec"], v["rule"])
            frame = self.ready(r)
            occ = self.occupancy(p, self.rooms(p)[r["room"]])
            would = twin.match(
                rule,
                frame,
                occ["value"] if frame["values"]["motion"] == 1 else False,
                r["stats"],
                twin.clock(),
            )
            result = "Bedingungen erfüllt" if would else "Bedingungen nicht erfüllt"
            return dict(
                text=f"Simulation · {result} · {occ['reason']} · {rule['level']} % für {rule['duration']} s. Keine Freigabe und kein Gerätebefehl."
            )
        if op == "draft":
            if s.get("project") != p or s.get("private"):
                raise ValueError()
            if not (self.available(p) and self.d.device_setup(p, s)):
                self.require(p, 1)
            return dict(text=c.wiring(c.profile(v)))
        if op in ("set", "rule"):
            row = self.get(p, v["device"])
            permit = (self.d.rights.automatic(p, "nodes", row) if op == "rule"
                      else permit or self.d.rights.browser(p, s, "nodes", row))
        detail, proof = self.proof(p, s, op, v, permit=permit)
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 90,
            "nodes",
            dict(op=op, value=v, proof=proof, permit=permit),
            self.d.revision.get(p, 0),
        )
        return dict(token=token, preview=p + "\n" + NAMES[op] + "\n" + detail, sensitive=True)

    async def commit(self, p, s, payload, data):
        if payload["op"] in ("irLearn", "irDelete"):
            return self.d.ir.commit(p, s, payload, data)
        op, a = payload["op"], payload["value"]
        permit = payload.get("permit")
        if self.proof(p, s, op, a, permit=permit)[1] != payload["proof"]:
            raise ValueError()
        authority.credentials(self.d.front, data.get("code", ""))
        dev = a.get("device")
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        text = NAMES[op] + " · übernommen"
        if op == "probe":
            s.pop("nodeProbe", None)
            rev = self.d.revision[p]
            setup = s.get("deviceGrant") if self.d.device_setup(p, s) else None
            self.usb = True
            try:
                result = await self.call("usb", "probe")
            finally:
                self.usb = False
            if (rev != self.d.revision[p] or not self.available(p) or s.get("project") != p
                    or setup and (s.get("deviceGrant") is not setup or not self.d.device_setup(p, s))
                    or self.proof(p, s, op, a)[1] != payload["proof"]):
                raise ValueError()
            board, device = result["board"], c.ident(result["device"])
            title = c.HARDWARE[board]["name"]
            s["nodeProbe"] = dict(device=device, board=board, expires=time.monotonic() + 300)
            return dict(
                text=title + " · " + device + " · Boardvariante prüfen, 5 Minuten gültig",
                probe=dict(device=device, board=board, catalogId=c.digest(["esp", device.removeprefix("esp-")])),
            )
        with self.db:
            if op in ("room", "dropRoom"):
                self.d.vacuum.room_changed(p, a["name"])
            if op == "room":
                self.store_room(p, twin.room(a))
            elif op == "dropRoom":
                self.presence.pop((p, a["name"]), None)
                self.db.execute("DELETE FROM node_rooms WHERE project=? AND name=?", (p, a["name"]))
            elif op in ("register", "commission"):
                s.pop("nodeProbe", None)
                self.save(
                    dict(
                        project=p,
                        device=dev,
                        binding=secrets.token_hex(16),
                        generation=secrets.token_hex(16),
                        name=a["name"],
                        room=a["room"],
                        x=a["x"],
                        y=a["y"],
                        spec=c.profile(a["spec"]),
                        cap=a["cap"],
                        state="Neu",
                        note="Build ausstehend",
                        active="",
                        target="",
                        manual={},
                        rule=None,
                        stats=twin.new_stats(twin.clock()),
                    )
                )
                if op == "commission":
                    self.job(self.get(p, dev), "build", session=s)
            else:
                r = self.get(p, dev)
                if op == "forget":
                    self.pause(r, "Löschung angefordert")
                    self.d.rights.forget(p, "nodes", r)
                    self.revoke(r)
                    text = "Lokal entfernt. Schlüssel und Images werden bei verfügbarem Dienst widerrufen bzw. gelöscht. Board separat löschen."
                elif op in ("move", "limit"):
                    if op == "move" and a["room"] != r["room"]:
                        for row in self.d.ir.rows(p, r):
                            self.d.rights.forget(p, "ir", row)
                    r.update({k: v for k, v in a.items() if k != "device"})
                    self.pause(r, NAMES[op])
                elif op == "disarm":
                    self.pause(r, "Automatik beendet")
                elif op == "resume":
                    self.trial(r, r["active"], None)
                elif op == "build":
                    self.job(r, op, session=s)
                elif op in ("flash", "rollback"):
                    self.job(r, op, a["version"], r["active"] if a.get("recover") else None, session=s)
                elif op == "rule":
                    r["rule"] = dict(
                        data=twin.rule(r["spec"], a["rule"]),
                        permission=permit.serial,
                        epoch=self.d.policy.view(p)["epoch"],
                        version=r["active"],
                        expires=int(time.time()) + 86400,
                    )
                    self.save(r)
                    text = "Automatik 24 Stunden freigegeben."
                elif op == "set":
                    self.start(r, a, False, permit=permit)
                    text = "Anforderung vorgemerkt. Rückmeldung im Gerätefenster prüfen."
            self.log(p, NAMES[op] + (" · " + dev if dev else ""))
        return dict(text=text)

    def release(self, r, version):
        (m,) = [m for m in self.releases(r) if m["version"] == c.token(version)]
        if any(m[k] != r[k] for k in ("spec", "device", "binding")):
            raise ValueError()
        return m

    def job(self, r, op, version=None, restore=None, *, session=None):
        dev = r["device"]
        if op != "build":
            if self.usb:
                raise ValueError()
            self.usb = True
            self.lease.pop(dev, None)
            self.live.pop(dev, None)
            self.trials.pop(dev, None)
            r.update(state="Installation", target=version, rule=None)
        self.jobs[dev] = "Automatische Wiederherstellung" if op == "recover" else NAMES[op]
        r["generation"] = secrets.token_hex(16)
        r["note"] = self.jobs[dev]
        self.save(r)
        # A confirmed build or flash may outlast its request. Only carry the
        # original grant for this exact job, never a general manual scope.
        owner = None
        if session is not None and op in {"build", "flash", "rollback"}:
            if manual.session(self.d, r["project"]) is session:
                owner = (self.d.device_admin(r["project"], session), session)
        self.spawn(self.work(r, op, version, restore, owner))

    async def work(self, r, op, version, restore, owner=None):
        p, dev = r["project"], r["device"]

        def check():
            if not self.same(r):
                raise ValueError()
            minimum = 2 if op == "build" else 3 if op != "recover" else 4
            if owner:
                grant, session = owner
                grant.verify(self.d, p, session)
                if not self.available(p) or r["cap"] < minimum:
                    raise ValueError()
            else:
                self.require(p, minimum, r, "firmware")

        try:
            check()
            if op == "build":
                await self.call("bus", "enroll", **key(r), spec=r["spec"])
                check()
                m = await self.call("build", "build", **key(r), spec=r["spec"])
                check()
                if any(m[k] != r[k] for k in ("spec", "device", "binding")):
                    raise ValueError()
                c.token(m["version"])
                c.token(m["sha"], 64)
                c.token(m["signature"], 128)
                c.integer(m["size"], 8192, 4 * 1024**2)
                with self.db:
                    self.db.execute(
                        "INSERT INTO node_releases VALUES(?,?,?,?,0)", (p, dev, m["version"], c.dump(m))
                    )
                    r = self.get(p, dev)
                    r["note"] = (
                        "Firmware erstellt · " + m["sha"][:12] + " · separate USB-Freigabe erforderlich"
                    )
                    self.save(r)
                    self.log(p, r["name"] + " · " + r["note"])
            else:
                m = self.release(r, version)
                if op in ("recover", "rollback") and not m["tested"]:
                    raise ValueError()
                await self.off(r)
                check()
                out = await self.call("usb", "flash", **manifest(m))
                check()
                if out["verified"] != m["sha"] or out["device"] != dev:
                    raise ValueError()
                with self.db:
                    self.trial(r, version, restore)
        except Exception:
            if self.same(r):
                with self.db:
                    r = self.get(p, dev)
                    if op == "build":
                        r["note"] = (
                            "Build abgelehnt · WLAN-Profil, Registrierung und Offline-Werkzeuge prüfen"
                        )
                        self.save(r)
                        self.log(p, r["name"] + " · " + r["note"])
                    else:
                        self.pause(r, "USB-Prüfung fehlgeschlagen · Anschluss und Image prüfen", False)
        finally:
            self.jobs.pop(dev, None)
            if op != "build":
                self.usb = False

    def trial(self, r, version, restore):
        dev = r["device"]
        self.live.pop(dev, None)
        self.trials[dev] = dict(
            end=time.monotonic() + 90, restore=restore, seen=0, start=time.monotonic()
        )
        r.update(
            target=version,
            state="Test",
            note="Zwei frische, fehlerfreie Meldungen mit Ausgängen AUS erforderlich",
            rule=None,
        )
        self.save(r)

    def ready(self, r):
        f = self.live.get(r["device"])
        if (
            r["state"] != "Bereit"
            or not fresh(f)
            or f["faults"]
            or f["sample"]["version"] != r["active"]
        ):
            raise ValueError()
        return f["sample"]

    def start(self, r, a, auto, *, permit):
        permit.check(r, 3)
        dev = r["device"]
        initial = self.ready(r)
        if dev in self.lease or any(initial["levels"].values()):
            raise ValueError()
        levels = c.zero(r["spec"])
        levels[a["output"]] = a["level"]
        now = time.monotonic()
        self.lease[dev] = dict(
            auto=auto, permit=permit,
            until=now + a["duration"],
            since=now,
            confirmed=False,
            seq=0,
            pending=0,
            used=None,
            levels=c.levels(r["spec"], levels),
            values=initial["values"],
            output=a["output"],
        )
        if auto:
            r["stats"]["runs"] += 1
            self.save(r)
            self.log(r["project"], r["name"] + " · Automatik ausgelöst · " + c.dump(levels))

    def finish(self, r, note):
        dev = r["device"]
        self.lease.pop(dev, None)
        self.live.pop(dev, None)
        self.next_run[dev] = time.monotonic() + 60
        self.since.pop(dev, None)
        r["note"] = note
        self.save(r)
        self.log(r["project"], r["name"] + " · " + note)
        self.spawn(self.off(r))

    def feedback(self, r, cmd, frame, now):
        if not cmd["seq"]:
            return
        if frame["ack"] != cmd["seq"]:
            if now - cmd["pending"] > 9:
                raise ValueError("Keine Quittung")
            return
        if frame["levels"] != cmd["levels"]:
            raise ValueError("Soll/Ist-Abweichung")
        if not cmd["confirmed"]:
            cmd["confirmed"] = True
            r["note"] = "Ausgang vom Gerät bestätigt"
            if not cmd["auto"] and "world" not in cmd and self.d.policy.limit(r["project"], "memory") >= 2:
                channel = cmd["output"]
                manual = r["manual"].setdefault(channel, [])
                manual.append(cmd["levels"][channel])
                del manual[:-9]
                values = cmd["values"]
                reading = values.get({"led": "lux", "fan": "temperature"}.get(channel))
                if reading is not None and values.get("motion") == 1:
                    items = r.setdefault("patterns", {}).setdefault(channel, [])
                    items.append(
                        dict(
                            hour=twin.clock().hour,
                            reading=reading,
                            level=cmd["levels"][channel],
                            duration=round(cmd["until"] - cmd["since"]),
                        )
                    )
                    del items[:-9]
            self.log(r["project"], r["name"] + " · " + r["note"])
        cmd["pending"] = 0
        # GPIO feedback alone is not proof of a physical effect.
        if now - cmd["since"] >= 14:
            v, base = frame["values"], cmd["values"]
            if "power" in v and v["power"] <= base["power"] + 0.02:
                raise ValueError("Keine messbare Leistungsänderung · Treiber und Strommessung prüfen")
            if cmd["output"] == "led" and "lux" in v and v["lux"] <= base["lux"] + 1:
                r["note"] = "Ausgang bestätigt · keine Helligkeitszunahme messbar"

    def update(self, r, row, now, wall, clock):
        dev, p = r["device"], r["project"]
        old = self.live.get(dev)
        if r["stats"]["day"] != twin.day(clock):
            r["stats"] = twin.new_stats(clock)
        stats = r["stats"]
        trial = self.trials.get(dev)
        if trial and trial.get("repair"):
            from ..life import routines
            if not routines.authorized_trial(self.d.life, r, trial):
                self.pause(r, "Selbsttest nicht mehr freigegeben")
                return
        if trial and now >= trial["end"]:
            self.trials.pop(dev, None)
            if (
                trial["restore"]
                and self.recovery_allowed(p, r)
                and not self.usb
                and dev not in self.jobs
            ):
                self.log(p, r["name"] + " · einmalige Wiederherstellung per USB")
                self.job(r, "recover", trial["restore"])
            else:
                self.pause(r, "Gerätetest abgelaufen · Anschluss, Versorgung und Firmware prüfen", False)
            return
        if not row or not 0 <= row["age"] <= c.FRESH:
            if r["state"] == "Bereit" and (old or dev in self.lease or r["rule"]):
                stats["failures"] += 1
                self.pause(r, "Keine frische Rückmeldung · Verbindung prüfen", lost=True)
            return
        stamp = now - row["age"]
        sample = c.sample(r["spec"], row["sample"])
        if trial and trial.get("repair") and stamp >= trial["start"] and sample["version"] != r["target"]:
            self.pause(r, "Abweichende Firmware beim Selbsttest")
            return
        if trial and (stamp < trial["start"] or sample["version"] != r["target"]):
            return
        if old and old["sample"]["n"] == sample["n"]:
            if not fresh(old) and r["state"] == "Bereit":
                self.pause(r, "Wiederholte alte Meldung")
            return
        problems = c.faults(r["spec"], sample)
        self.live[dev] = dict(stamp=stamp, sample=sample, faults=problems)
        elapsed = stamp - old["stamp"] if old else 0
        prior = bool(stats["warn"])
        twin.sample(stats, r["spec"], sample, elapsed, wall)
        if not prior and stats["warn"]:
            self.log(p, r["name"] + " · " + stats["warn"][0])
        if trial:
            if trial.get("repair") and (problems or any(sample["levels"].values())):
                self.pause(r, "Selbsttest wegen fehlerhafter Messung abgebrochen")
                return
            if problems or any(sample["levels"].values()):
                trial["seen"] = 0
                r["note"] = "Selbsttest · " + (" / ".join(problems) or "Ausgang nicht ausgeschaltet")
                if any(sample["levels"].values()):
                    self.spawn(self.off(r))
            else:
                trial["seen"] = trial["seen"] + 1 if 1 <= elapsed <= c.FRESH else 1
                if trial["seen"] >= 2:
                    self.release(r, r["target"])
                    self.db.execute(
                        "UPDATE node_releases SET tested=1 WHERE version=? AND device=?",
                        (r["target"], dev),
                    )
                    r.update(state="Bereit", active=r["target"], target="", note="Gerätetest bestanden")
                    self.trials.pop(dev, None)
                    self.log(p, r["name"] + " · " + r["note"])
        elif r["state"] == "Bereit":
            if problems or sample["version"] != r["active"]:
                stats["failures"] += 1
                self.pause(r, " / ".join(problems) or "Firmware nicht freigegeben")
                return
            cmd = self.lease.get(dev)
            if cmd:
                try:
                    self.feedback(r, cmd, sample, now)
                except ValueError as exc:
                    stats["failures"] += 1
                    self.pause(r, str(exc))
                    return
            elif any(sample["levels"].values()):
                self.pause(r, "Ausgang außerhalb der Freigabe")
                return
        self.save(r)

    def plan(self, r, now, wall, clock):
        dev, p = r["device"], r["project"]
        rule = r["rule"]
        cmd = self.lease.get(dev)
        if not rule and not cmd:
            return
        frame = self.ready(r)
        if cmd and "world" in cmd:
            self.d.world.control.guard(p, cmd)
        if rule:
            cfg = rule["data"]
            permit = self.d.rights.automatic(p, "nodes", r)
            if rule.get("permission") != permit.serial:
                raise ValueError()
            self.require(p, 4 if cfg["adapt"] else 3, r, "rules")
            if (
                wall >= rule["expires"]
                or rule["epoch"] != self.d.policy.view(p)["epoch"]
                or rule["version"] != r["active"]
            ):
                self.pause(r, "Regelfreigabe abgelaufen")
                return
            room = self.rooms(p)[r["room"]]
            occupied = self.occupancy(p, room)["value"] if frame["values"]["motion"] == 1 else False
            if cmd:
                if (
                    occupied is not True
                    or not twin.window(clock.hour, cfg["start"], cfg["end"])
                    or cfg["budget"]
                    and r["stats"]["wh"] >= cfg["budget"]
                    or cfg["output"] == "fan"
                    and frame["values"]["temperature"] <= cfg["threshold"] - 2
                ):
                    self.finish(r, "Bedingung entfallen oder Tagesbudget erreicht")
                    return
            elif (
                now >= self.next_run.get(dev, 0)
                and twin.match(cfg, frame, occupied, r["stats"], clock)
                and not any(frame["levels"].values())
            ):
                if now - self.since.setdefault(dev, now) < 5:
                    return
                plan = dict(cfg)
                if cfg["adapt"] and self.d.policy.limit(p, "memory") >= 2:
                    learned = twin.preference(r["manual"].get(cfg["output"], []))
                    if learned:
                        plan["level"] = min(learned, cfg["level"])
                self.start(r, plan, True, permit=permit)
                cmd = self.lease[dev]
            else:
                self.since.pop(dev, None)
        if not cmd:
            return
        cmd["permit"].check(r, 3)
        if cmd["permit"].channel == "auto":
            self.require(p, 3, r)
        if now >= cmd["until"]:
            self.finish(r, "Zeitlimit erreicht · AUS angefordert")
            return
        if cmd["pending"]:
            if now - cmd["pending"] > 9:
                self.pause(r, "Bestätigung fehlt · Verbindung prüfen")
            return
        if cmd["used"] == frame["n"] or now - self.live[dev]["stamp"] > 5.5:
            return
        seq = secrets.randbelow(4294967295) + 1
        cmd.update(used=frame["n"], seq=seq, pending=now)
        return dict(**key(r), seq=seq, version=r["active"], levels=cmd["levels"], n=frame["n"])

    async def renew_gateway(self, r):
        if not self.same(r) or self.level(r["project"], r) < 3 or r["state"] != "Bereit":
            return
        try:
            frame = self.ready(r)
            if time.monotonic() - self.live[r["device"]]["stamp"] >= 2:
                return
            await self.call("bus", "znp", **key(r), version=r["active"], n=frame["n"])
        except Exception:
            # A heartbeat may have advanced during RPC. Never reuse the old frame.
            return
        if not self.same(r) or self.level(r["project"], r) < 3:
            await self.off(r)

    async def tick(self):
        try:
            snapshot = await self.call("bus", "snapshot")
            self.online = snapshot["online"] is True
            rows = snapshot["rows"] if self.online else {}
        except Exception:
            self.online = False
            rows = {}
        now, wall, clock = time.monotonic(), time.time(), twin.clock()
        with self.db:
            for r in self.devices():
                dev, p = r["device"], r["project"]
                if r["state"] == "Pausiert" and r["active"] and self.available(p):
                    # Observation remains possible at level zero. Never re-arm on telemetry alone.
                    row = rows.get(dev)
                    try:
                        if row and 0 <= row["age"] <= c.FRESH:
                            snap = c.sample(r["spec"], row["sample"])
                            faults = c.faults(r["spec"], snap)
                            if snap["version"] != r["active"]:
                                faults.append("Firmware abweichend")
                            if any(snap["levels"].values()):
                                faults.append("Ausgang aktiv · Stopp angefordert")
                                self.spawn(self.off(r))
                            self.live[dev] = dict(stamp=now - row["age"], sample=snap, faults=faults)
                        else:
                            self.live.pop(dev, None)
                    except FAIL:
                        self.live.pop(dev, None)
                    continue
                if r["state"] not in ("Bereit", "Test"):
                    continue
                try:
                    if not self.available(p):
                        self.pause(r, "Projekt gesperrt oder privat")
                    else:
                        self.update(r, rows.get(dev), now, wall, clock)
                except FAIL:
                    self.pause(r, "Ungültige Gerätedaten")
            self.d.world.control.tick()
        for r in self.devices():
            dev = r["device"]
            if "gateway" in r["spec"]:
                await self.renew_gateway(r)
                continue
            if dev not in self.lease and not r["rule"]:
                continue
            try:
                current = self.get(r["project"], dev)
                if not self.same(r):
                    continue
                with self.db:
                    payload = self.plan(current, time.monotonic(), time.time(), twin.clock())
                if payload:
                    await self.call("bus", "set", **payload)
                    if not self.same(current) or dev not in self.lease:
                        await self.off(current)
                    else:
                        self.lease[dev]["permit"].check(current, 3)
            except Exception:
                if self.same(r):
                    with self.db:
                        self.pause(
                            self.get(r["project"], dev), "Regel, Freigabe oder Geräteverbindung prüfen"
                        )

    async def loop(self):
        if not self.enabled:
            return
        count = 0
        while True:
            self.presence = {k: v for k, v in self.presence.items() if v[0] > time.monotonic()}
            try:
                await self.tick()
                if count % 10 == 0:
                    await self.cleanup()
                count += 1
            except Exception:
                self.online = False
                with self.db:
                    for p in {r["project"] for r in self.devices()}:
                        self.abort(p)
            await asyncio.sleep(1.5)

    async def shutdown(self):
        if self.enabled:
            with self.db:
                for p in {r["project"] for r in self.devices()}:
                    self.abort(p)
        if self.tasks:
            _, pending = await asyncio.wait(tuple(self.tasks), timeout=3)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
