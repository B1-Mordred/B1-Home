"""Local, opt-in measurement history. The survey API has no path to a cleaning command."""

import asyncio
import base64
import json
import secrets
import time

from .. import authority
from ..nodes import catalog as c
from ..nodes import twin
from . import geometry, sweet
from .geometry import SurveyError
from .protocol import ident

SCHEMA = """CREATE TABLE IF NOT EXISTS vacuum_surveys(
    project TEXT, device TEXT, body TEXT, PRIMARY KEY(project,device));"""
HISTORY = 12
DURATION = 30 * 86400
RECT = ("x", "y", "width", "depth")
FIELDS = {
    "report": ("settings",),
    "start": (),
    "pause": (),
    "capture": (),
    "clear": (),
    "apply": ("settings", "selected", "tag"),
    "undo": (),
    "export": ("height", "thickness"),
}


def rect(room):
    return {k: room[k] for k in RECT}


def verify_links(r, view):
    if not view.get("ready") or not view.get("frame") or not r["rooms"]:
        raise SurveyError("Eine frische Karte und mindestens eine Raumzuordnung sind erforderlich.")
    for item in r["rooms"].values():
        if (
            item["frame"] != view["frame"]
            or item["id"] not in view["mapped"]
            or view["segments"].get(item["id"]) != item["name"]
        ):
            raise SurveyError("Karte oder Segmente geändert. Bitte die Raumzuordnungen prüfen.")


def visited(r, view):
    return {name: link for name, link in r["rooms"].items() if link["id"] in view.get("surveyRooms", ())}


def key(r):
    return c.digest([r["link"], r["rooms"]])


class Surveys:
    def __init__(self, vacuum):
        self.v = vacuum
        self.d, self.db = vacuum.d, vacuum.db
        self.db.executescript(SCHEMA)
        self.active = {}
        self.workers = asyncio.Semaphore(2)

    def data(self, r):
        row = self.db.execute(
            "SELECT body FROM vacuum_surveys WHERE project=? AND device=?", (r["project"], r["device"])
        ).fetchone()
        return json.loads(row[0]) if row else {"key": key(r), "samples": []}

    def write(self, r, data):
        self.db.execute(
            "INSERT OR REPLACE INTO vacuum_surveys VALUES(?,?,?)", (r["project"], r["device"], c.dump(data))
        )

    def forget(self, r):
        self.stop(r)
        self.db.execute(
            "DELETE FROM vacuum_surveys WHERE project=? AND device=?", (r["project"], r["device"])
        )

    def stop(self, r):
        self.active.pop(r["device"], None)

    def state(self, r, view):
        data = self.data(r)
        samples = data["samples"]
        lease = self.active.get(r["device"])
        same = data["key"] == key(r)
        return {
            "tracking": bool(lease),
            "count": len(samples),
            "matching": same,
            "last": samples[-1]["stamp"] if samples else None,
            "expires": lease["expires"] if lease else None,
            "canCapture": bool(
                same
                and visited(r, view)
                and view.get("surveyRun")
                and (not samples or samples[-1]["run"] != view["surveyRun"])
            ),
            "settings": data.get("settings") if same else None,
            "undo": bool(same and data.get("undo")),
            "revision": c.digest([key(r), data]),
        }

    def check(self, p, s, r, level, op):
        self.v.check(p, s, level)
        # Continuous measurement outlives the authenticated interaction.
        allowed = self.v.level(p, r, session=s if op != "start" else None)
        if not self.v.current(r) or allowed < level:
            raise SurveyError("Projekt, Roboter und Gerätegrenze prüfen.")

    async def measure(self, r, view, preview=False):
        verify_links(r, view)
        links = r["rooms"] if preview else visited(r, view)
        if not links:
            raise SurveyError("Während der Reinigung wurde kein zugeordneter Raum befahren.")
        async with self.workers:
            result = await asyncio.to_thread(geometry.measure, view, links)
        return dict(result, stamp=int(time.time()), run=view.get("surveyRun"))

    def append(self, r, data, sample):
        if not sample["run"] or any(t["run"] == sample["run"] for t in data["samples"]):
            raise SurveyError("Diese Fahrt wurde schon erfasst oder eine neue Karte steht noch aus.")
        data["samples"] = (data["samples"] + [sample])[-HISTORY:]
        self.write(r, data)
        self.v.event(r, "Messfahrt gespeichert · " + str(len(data["samples"])) + " im Verlauf")

    async def observe(self, r, view):
        """Called only after the normal safety checks. No extra data requested during a cleaning."""
        p, dev = r["project"], r["device"]
        lease = self.active.get(dev)
        if not lease or not self.v.current(r):
            return
        if (
            self.v.level(p, r) < 2
            or time.monotonic() >= lease["until"]
            or lease["generation"] != r["generation"]
            or lease["epoch"] != self.v.marker(p)[1]
            or lease["connection"] != view["connection"]
            or view["state"] == "error"
            or view.get("dock") == "error"
        ):
            self.stop(r)
            return
        run = view.get("surveyRun")
        if not run or run == lease["last"] or dev in self.v.jobs or dev in self.v.pending:
            return
        lease["last"] = run
        if not visited(r, view):
            return
        try:
            live = await self.v.transport(r, "view", map=True)
            if live["surveyRun"] != run or live["connection"] != lease["connection"]:
                raise ValueError()
            sample = await self.measure(r, live)
            check = await self.v.transport(r, "view")
            verify_links(r, check)
            if (
                self.active.get(dev) is not lease
                or not self.v.current(r)
                or self.v.level(p, r) < 2
                or check.get("dock") == "error"
                or check["surveyRun"] != run
                or check["connection"] != lease["connection"]
                or self.v.marker(p)[1] != lease["epoch"]
                or time.monotonic() >= lease["until"]
            ):
                raise ValueError()
            data = self.data(r)
            if data["key"] != key(r):
                raise ValueError()
            if data["samples"] and data["samples"][-1]["run"] == run:
                return
            with self.db:
                self.append(r, data, sample)
        except Exception:  # noqa: BLE001 - never interfere with a robot lease on a measurement failure
            if self.active.get(dev) is lease:
                self.stop(r)
                if self.v.current(r):
                    with self.db:
                        self.v.event(r, "Messreihe pausiert · Karte und Zuordnungen prüfen")

    def fit(self, p, rooms, changes):
        final = dict(rooms)
        devices = self.d.nodes.devices(p)
        for name, box in changes.items():
            try:
                final[name] = twin.room(dict(rooms[name], **box))
                for node in devices:
                    if node["room"] == name:
                        twin.position(node, final[name])
            except (ValueError, KeyError) as err:
                raise SurveyError("Ein Gerät, Objekt oder Raum liegt außerhalb der neuen Grenzen.") from err
        if any(
            twin.overlap(final[name], room) for name in changes for k, room in final.items() if k != name
        ):
            raise SurveyError("Die Auswahl erzeugt überlappende Räume. Lage, Basisraum und Auswahl prüfen.")
        return final

    def idle(self, p, changes):
        if (
            any(
                row["device"] in self.v.jobs
                or row["device"] in self.v.pending
                or row["device"] in self.v.stopping
                for row in self.v.rows(p)
            )
            or p in self.d.life.house
        ):
            raise SurveyError("Vor der Übernahme laufende Saugeraufträge und Hausroutinen beenden.")
        for node in self.d.nodes.devices(p):
            k = node["device"]
            if node["room"] in changes and (
                k in self.d.nodes.jobs
                or k in self.d.life.repairs
                or k in self.d.life.testing
                or self.d.world.control.reserved(p, k)
            ):
                raise SurveyError(
                    "Zuerst laufende Gerätearbeiten und Regelungen im betroffenen Raum beenden."
                )

    def report(self, r, data, rooms, settings):
        linked = {name: rooms[name] for name in r["rooms"]}
        if not linked or not data["samples"]:
            raise SurveyError("Noch keine Messungen vorhanden.")
        result = geometry.compare(data["samples"], linked, settings)
        result["tag"] = c.digest([key(r), data, rooms, settings])
        for row in result["rows"]:
            if row["old"] != row["new"] and not row["warnings"]:
                try:
                    twin.room(dict(linked[row["name"]], **row["new"]))
                    for node in self.d.nodes.devices(r["project"]):
                        if node["room"] == row["name"]:
                            twin.position(node, row["new"])
                except ValueError:
                    row["warnings"].append("Grenzen, Möbel oder Geräte prüfen")
            row["conflicts"] = [
                k for k, other in rooms.items() if k != row["name"] and twin.overlap(row["new"], other)
            ]
        return result

    async def prepare(self, p, s, op, args):
        c.fields(args, ("device", *FIELDS[op]))
        dev = ident(args["device"])
        r = self.v.get(p, dev)
        level = 1 if op == "report" else 2
        self.check(p, s, r, level, op)
        marker = self.v.marker(p)
        rooms = self.d.nodes.rooms(p)
        data = self.data(r)
        plan = {}
        live = {}
        if op not in ("clear", "pause", "export") and data["key"] != key(r):
            raise SurveyError("Andere Raumzuordnung. Alten Messverlauf zuerst prüfen und löschen.")
        if op not in ("clear", "pause", "export", "undo"):
            live = await self.v.transport(
                r, "view", map=op == "capture" or op == "report" and not data["samples"]
            )
            verify_links(r, live)
        note = ""
        if op in ("start", "capture", "apply") and (
            live.get("state") == "error" or live.get("dock") == "error"
        ):
            raise SurveyError("Vor der Vermessung den Roboter und die Station prüfen.")
        if op == "report":
            if not data["samples"]:
                sample = await self.measure(r, live, preview=True)
                sample["run"] = None
                data["samples"] = [sample]
            plan = self.report(r, data, rooms, args["settings"])
        elif op == "start":
            if dev in self.active:
                raise ValueError()
            plan = {"connection": live["connection"], "last": live.get("surveyRun")}
            note = (
                "Messreihe beginnen · Bis zu 12 Fahrten, maximal 30 Tage oder bis zum Neustart. "
                "Nur abgeleitete Raumwerte. Keine Reinigung wird gestartet."
            )
        elif op == "pause":
            note = "Messreihe pausieren. Bisherige Messwerte bleiben erhalten."
        elif op == "clear":
            note = "Messreihe, Kalibrierung und Rücknahme für diesen Roboter löschen. Der Grundriss bleibt erhalten."
        elif op == "capture":
            if not live["surveyRun"] or any(x["run"] == live["surveyRun"] for x in data["samples"]):
                raise SurveyError("Eine neue abgeschlossene Fahrt mit frischer Karte ist erforderlich.")
            plan = await self.measure(r, live)
            note = "Letzte Messfahrt speichern · " + ", ".join(sorted(plan["rooms"]))
        elif op == "export":
            if not rooms:
                raise SurveyError("Zuerst einen Grundriss anlegen.")
            height = c.integer(args["height"], 180, 600)
            thickness = c.integer(args["thickness"], 1, 80)
            note = (
                f"Sweet Home 3D · {len(rooms)} bestätigte Räume mit Objektumrissen lokal herunterladen. "
                f"Wandhöhe {height} cm, Stärke {thickness} cm. Keine Live-Karte oder Gerätezugänge."
            )
        elif op in ("apply", "undo"):
            if op == "apply":
                if live["state"] not in ("idle", "docked"):
                    raise SurveyError("Bitte bis zum Stillstand warten.")
                if len(data["samples"]) < 2:
                    raise SurveyError("Zuerst zwei Messfahrten erfassen.")
                result = self.report(r, data, rooms, args["settings"])
                selected = args["selected"]
                if (
                    args["tag"] != result["tag"]
                    or not isinstance(selected, list)
                    or not selected
                    or len(selected) > 32
                    or len(set(selected)) != len(selected)
                ):
                    raise ValueError()
                changes = {
                    row["name"]: row["new"]
                    for row in result["rows"]
                    if row["name"] in selected and not row["warnings"] and row["new"] != row["old"]
                }
                if len(changes) != len(selected):
                    raise SurveyError("Auswahl und Messqualität prüfen.")
                note = f"Raummaße übernehmen · Faktor {result['scale']:.5f} · Drehung {90 * result['quarter']}°"
            else:
                previous = data.get("undo")
                if not previous or previous["after"] != c.digest(rooms):
                    raise SurveyError("Seit der Übernahme wurde der Grundriss geändert.")
                changes = previous["before"]
                note = "Letzte Maßänderung zurücknehmen"
            self.idle(p, changes)
            self.fit(p, rooms, changes)
            plan = {"changes": changes}
            for name, new in changes.items():
                a = rooms[name]
                note += f"\n{name} · {a['width']} × {a['depth']} → {new['width']} × {new['depth']} cm · X/Y {a['x']}/{a['y']} → {new['x']}/{new['y']}"
            note += "\nZugeordnete Geräte pausieren. Saugerregeln und Messfreigaben im Projekt enden. Andere Roboter müssen betroffene Räume neu zuordnen."
        if op == "capture" or op == "report" and not plan["passes"]:
            latest = await self.v.transport(r, "view")
            verify_links(r, latest)
            if latest["connection"] != live["connection"] or latest.get("surveyRun") != live.get(
                "surveyRun"
            ):
                raise SurveyError("Karte oder Verbindung geändert. Bitte erneut prüfen.")
        self.check(p, s, r, level, op)
        if (
            marker != self.v.marker(p)
            or (op != "report" and data != self.data(r))
            or rooms != self.d.nodes.rooms(p)
        ):
            raise ValueError()
        if op == "report":
            return r, data, plan, "", ""
        proof = c.digest(
            [
                marker,
                p,
                op,
                args,
                r["generation"],
                rooms,
                data,
                live.get("connection"),
                key(r),
                {k: v for k, v in plan.items() if k != "stamp"},
            ]
        )
        return r, data, plan, note, proof

    async def request(self, p, s, a):
        op = a["verb"]
        args = json.loads(c.dump(a["value"]))
        if len(c.dump(args)) > 8192:
            raise ValueError()
        _, _, plan, note, proof = await self.prepare(p, s, op, args)
        if op == "report":
            return plan
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 60,
            "survey",
            {"op": op, "args": args, "proof": proof, "deadline": time.monotonic() + 60},
            self.v.marker(p)[0],
        )
        return {"preview": p + " · " + args["device"] + "\n" + note, "token": token, "sensitive": True}

    async def commit(self, p, s, saved, payload):
        authority.credentials(self.d.front, payload.get("code", ""))
        op, args = saved["op"], saved["args"]
        dev = args["device"]
        r, data, plan, _, proof = await self.prepare(p, s, op, args)
        if saved["proof"] != proof or time.monotonic() >= saved["deadline"]:
            raise ValueError()
        if op == "export":
            blob = sweet.build(self.d.nodes.rooms(p), args["height"], args["thickness"])
            return {"text": "Bestätigter Grundriss exportiert.", "blob": base64.b64encode(blob).decode()}
        if op == "start":
            self.active[dev] = {
                "epoch": self.v.marker(p)[1],
                "generation": r["generation"],
                "connection": plan["connection"],
                "until": time.monotonic() + DURATION,
                "expires": int(time.time()) + DURATION,
                "last": plan["last"],
            }
        elif op == "pause":
            self.stop(r)
        with self.db:
            if op == "clear":
                self.forget(r)
            elif op == "capture":
                self.append(r, data, plan)
            elif op in ("apply", "undo"):
                changes = plan["changes"]
                rooms = self.d.nodes.rooms(p)
                final = self.fit(p, rooms, changes)
                if op == "apply":
                    data["undo"] = {
                        "after": c.digest(final),
                        "before": {name: rect(rooms[name]) for name in changes},
                    }
                    data["settings"] = args["settings"]
                else:
                    data.pop("undo")
                self.v.abort(p, "Grundriss vermessen")
                for other in self.v.rows(p):
                    if other["device"] != dev:
                        for name in changes:
                            other["rooms"].pop(name, None)
                        self.v.write(other)
                for name in changes:
                    self.d.nodes.store_room(p, final[name])
                self.write(r, data)
            self.v.revision(p)
            msg = {
                "start": "Messreihe aktiv",
                "pause": "Messreihe pausiert",
                "clear": "Messverlauf gelöscht",
                "capture": "Messfahrt übernommen",
                "apply": "Grundriss aktualisiert",
                "undo": "Maße wiederhergestellt",
            }[op]
            if op != "capture":
                self.v.event(r, msg)
        return {"text": msg + "."}
