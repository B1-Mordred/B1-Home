"""Join untrusted multicast hints and authenticated adapter status without mixing authority."""

import asyncio
from contextlib import contextmanager
import json
import math
import os
import re
import secrets
import time

from .. import authority, knowledge
from ..adapters.equipment import DRIVERS, RECEIVERS
from ..nodes import catalog as c
from ..valetudo import protocol as vacuum
from . import active_projects, lan, profiles, upnp, visuals

SCHEMA = """
CREATE TABLE IF NOT EXISTS discovery_ack (
 project TEXT NOT NULL, device TEXT NOT NULL, PRIMARY KEY(project,device)
);
CREATE TABLE IF NOT EXISTS discovery_labels (
  project TEXT NOT NULL, device TEXT PRIMARY KEY, kind TEXT NOT NULL,
  via TEXT NOT NULL, name TEXT NOT NULL, room TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_notes (
  project TEXT NOT NULL, device TEXT NOT NULL, note TEXT NOT NULL,
  PRIMARY KEY(project,device)
);
CREATE TABLE IF NOT EXISTS discovery_visuals (
  project TEXT NOT NULL, device TEXT PRIMARY KEY, model TEXT NOT NULL, manual INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_vacuum_sources (
  source TEXT PRIMARY KEY, scope TEXT NOT NULL
);
"""
# No arbitrary network text, URL, IP, capability or command enters the desk.
TYPES = {
    "tuya": ("Tuya · Smart Life", "Unter Tuya einrichten", ()),
    "esp": ("ESP-Sensor", "Geräteprüfung über den ESP-Adapter", ()),
    "media": ("Mediengerät", "Nur Ankündigungsstatus", ()),
    "camera": ("ONVIF-Kamera", "Kamera separat freigeben", ("cameras", "vision")),
    "terminal": ("Raumterminal", "Im Arbeitsplatz koppeln", ("terminals", "world")),
    "mic": ("Mikrofon", "Audioeingang separat freigeben", ("speakers",)),
    "unknown": ("Unbekannter Dienst", "Keine Steuerung", ()),
    "neighbor": ("Netzwerkgerät", "Nur in der Nachbartabelle von B1 · keine Steuerung", ()),
    **{
        kind: (group.title, "Nur Dienstmeldung", group.tools)
        for kind, group in profiles.GROUPS.items()
    },
    "vacuum": ("Valetudo", "Unter Saugroboter zuordnen", ("vacuum",)),
    "wled": ("WLED", "Unter Licht zuordnen", ("wled",)),
}
METHODS = {
    "mDNS · ZNP": {"esp"},
    "mDNS · IR Mate": {"esp"},
    "mDNS": {"esp", "media", "terminal", "mic", "unknown", *profiles.GROUPS},
    "SSDP": {"media", *upnp.LABELS},
    "AirPlay": {"media"},
    "WS-Discovery": {"camera"},
    "ARP": {"neighbor"},
}
FEATURES = {
    "room": "Räume",
    "zone": "Zonen",
    "fan": "Saugstärke",
    "water": "Wassermenge",
    "mode": "Modi",
    "locate": "Ortung",
    "empty": "Entleerung",
}


HINTS = {
    ("esp", "mDNS · ZNP"): "CC2652P7 und IR angekündigt · Zuordnung per USB prüfen",
    ("esp", "mDNS · IR Mate"): "XIAO IR Mate angekündigt · Board prüfen und per USB einrichten",
    ("media", "mDNS"): "Google Cast",
    ("media", "AirPlay"): "AirPlay-Ankündigung ohne Wiedergabesteuerung",
    ("media", "SSDP"): "UPnP-Medienwiedergabe",
    ("camera", "WS-Discovery"): "Netzwerkvideo angekündigt",
    ("esp", "mDNS"): "ESPHome · Ausstattung ungeprüft",
    ("terminal", "mDNS"): "Terminaldienst",
    ("mic", "mDNS"): "Audioeingang angekündigt",
    ("unknown", "mDNS"): "Webdienst",
    ("neighbor", "ARP"): "Ohne aktuelle Dienstmeldung",
}


def ssdp_exclusions(item):
    """Relate SSDP classifications only to withhold a foreign assignment."""
    refs = item["ssdpRefs"]
    if (item["via"] != "SSDP" or "aliases" in item
            or not isinstance(refs, list) or len(refs) != 4):
        raise ValueError()
    dashed, compact, media, robot = (c.token(ref, 64) for ref in refs)
    if len(set(refs)) != 4:
        raise ValueError()
    expected = {"media": {media}, "valetudo": {robot}}.get(item["kind"])
    if expected is None:
        expected = {lan.key(item["kind"], form) for form in (dashed, compact)}
    if item["id"] not in expected:
        raise ValueError()
    # Expand inside the directory, keeping the on-disk snapshot small.
    return {media, robot} | {
        lan.key(group, form)
        for group in upnp.LABELS if group != "valetudo"
        for form in (dashed, compact)
    }


def read_snapshot(path):
    if path.is_symlink() or not path.is_file():
        return "waiting", []
    with path.open("rb") as f:
        data = f.read(lan.MAX_SNAPSHOT + 1)
    if len(data) > lan.MAX_SNAPSHOT:
        raise ValueError()
    snapshot = c.fields(json.loads(data), ("at", "status", "items"))
    at = snapshot["at"]
    if (
        type(at) not in (int, float)
        or not math.isfinite(at)
        or not 0 <= time.monotonic() - at <= lan.FRESH
    ):
        return "stale", []
    status = snapshot["status"]
    items = snapshot["items"]
    if (
        status not in ("ready", "partial", "interface", "error")
        or not isinstance(items, list)
        or len(items) > lan.MAX + lan.MAX_NEIGHBORS
        or items
        and status not in ("ready", "partial")
    ):
        raise ValueError()
    seen = set()
    passive = 0
    for item in items:
        c.fields(item, ("id", "kind", "via", "profiles", "visual", "driver", "route", "receiver",
                        "aliases", "ssdpRefs"))
        if "ssdpRefs" in item:
            item["aliases"] = sorted(ssdp_exclusions(item) - {item["id"]})
            del item["ssdpRefs"]
        elif "aliases" in item:
            # Previously written Samsung and renderer snapshots.
            aliases = item["aliases"]
            if (item["via"] != "SSDP" or status != "ready" or not (item["kind"] == "media" or item.get("receiver"))
                    or not isinstance(aliases, list) or len(aliases) != 2
                    or any(not isinstance(ref, str) or not re.fullmatch("[a-f0-9]{64}", ref) for ref in aliases)
                    or aliases[0] >= aliases[1] or item["id"] in aliases):
                raise ValueError()
        if "driver" in item or "route" in item:
            if status != "ready" or DRIVERS[item["driver"]] != item["kind"]:
                raise ValueError()
            c.token(item["route"], 64)
        if "receiver" in item and (
            status != "ready" or item["receiver"] is not True or item["kind"] != "tv" or item["via"] != "SSDP"
            or "Samsung TV" not in item.get("profiles", ())
        ):
            raise ValueError()
        if "visual" in item and (
            not isinstance(item["visual"], str)
            or item["visual"] not in visuals.OPTIONS.get(item["kind"], {})
        ):
            raise ValueError()
        if "profiles" in item or item["kind"] in profiles.GROUPS:
            profiles.validate(item["kind"], item.get("profiles"), item["via"])
        ident = c.token(item["id"], 64)
        if ident in seen or item["kind"] not in METHODS[item["via"]]:
            raise ValueError()
        passive += item["kind"] == "neighbor"
        seen.add(ident)
    if passive > lan.MAX_NEIGHBORS or len(items) - passive > lan.MAX:
        raise ValueError()
    return status, items


def record(
    kind,
    ident,
    via,
    online,
    *,
    name="",
    room="",
    features="",
    rule=None,
    managed=False,
    unassigned=False,
    level=0,
):
    title, default, _ = TYPES[kind]
    if kind == "esp" and (via == "mDNS · IR Mate" or features == c.PARTS["ir"]):
        title = "IR-Hub"
    if kind == "esp" and (via == "mDNS · ZNP" or features.startswith("Zigbee2MQTT · IR · ")):
        title = "JARVIS-Gateway"
    return {
        "id": ident,
        "kind": kind,
        "title": title,
        "via": via,
        "online": online,
        "name": name,
        "room": room,
        "features": features,
        "rule": rule or default,
        "managed": managed,
        "unassigned": unassigned,
        "level": level,
    }


class Directory:
    def __init__(self, d):
        self.d = d
        self.db = d.db
        self.db.executescript(SCHEMA)
        self.enabled = (
            os.getenv("B1_DISCOVERY_ENABLED", "true") == "true" and not d.front.remote
        )
        self.path = lan.SNAPSHOT
        self.fleet = {}
        self.fleet_scopes = {}
        self.saved_sources = dict(self.db.execute("SELECT source,scope FROM discovery_vacuum_sources"))
        self.source_epoch = 0
        self.registering = False
        self.reservations = None
        self.fleet_checked = None
        self.sources_checked = None
        self.questions = {}
        self.announced = set()
        self.pending = {}

    def clear(self, p):
        self.pending.pop(p, None)
        self.questions = {k: v for k, v in self.questions.items() if k[0] != p}
        self.announced = {k for k in self.announced if k[0] != p}

    def erase(self, p):
        self.clear(p)
        self.db.execute("DELETE FROM discovery_labels WHERE project=?", (p,))
        self.db.execute("DELETE FROM discovery_notes WHERE project=?", (p,))
        self.db.execute("DELETE FROM discovery_visuals WHERE project=?", (p,))
        self.db.execute("DELETE FROM discovery_ack WHERE project=?", (p,))

    def level(self, p, kind=None):
        if (
            not self.enabled
            or self.d.front.remote
            or self.d.policy.stopped
            or self.d.initiative.private(p)
        ):
            return 0
        tools = ("nodes", "home") + (TYPES[kind][2] if kind else ())
        return min(self.d.policy.limit(p, t) for t in tools)

    def remember(self, refs):
        # Also exclude reserved sources on a restart without the optional
        # broker. This cache contains no device IDs, labels, secrets or grants.
        if refs != self.saved_sources:
            with self.db:
                self.db.execute("DELETE FROM discovery_vacuum_sources")
                self.db.executemany("INSERT INTO discovery_vacuum_sources VALUES(?,?)", refs.items())
            self.saved_sources = refs
        self.reservations = refs

    @contextmanager
    def reserving(self, source, scope):
        if self.registering or self.reservations is None or (
                source in self.reservations or len(self.reservations) >= 8):
            raise ValueError()
        # An interrupted confirmation may already have published an account.
        # Only a later, complete gateway projection may release this exclusion.
        self.remember({**self.reservations, source: scope})
        self.registering = True
        self.source_epoch += 1
        try:
            yield
        finally:
            self.registering = False
            self.source_epoch += 1

    async def exclusions(self):
        # Needed even with all tool levels at zero. This projection contains
        # only project/announcement hashes, no names or device telemetry.
        epoch = self.source_epoch
        self.sources_checked = 0
        report = await self.d.vacuum.call("vacuum", "reservations")
        refs = report["reservations"]
        if not isinstance(refs, dict) or len(refs) > 8:
            raise ValueError()
        if self.registering or epoch != self.source_epoch:
            return
        self.remember({c.token(ref, 64): c.token(scope, 64) for ref, scope in refs.items()})
        self.sources_checked = time.monotonic()

    async def robots(self):
        # The gateway returns a deliberately small projection for local accounts.
        # Never pass pairing credentials, a map, a live reading or a topic here.
        self.fleet = {}
        # Retain known exclusions on a transient outage. Only a complete
        # successful reply can release an existing project reservation.
        self.fleet_checked = 0
        epoch = self.source_epoch
        report = await self.d.vacuum.call("vacuum", "discover")
        rows = report["devices"]
        if not isinstance(rows, list) or len(rows) > 8:
            raise ValueError()
        items, scopes = {}, {}
        for row in rows:
            c.fields(row, ("device", "online", "actions", "scope", "source"))
            dev = vacuum.ident(row["device"])
            if "scope" in row or "source" in row:
                scopes[dev] = (c.token(row["scope"], 64), c.token(row["source"], 64))
            if (
                dev in items
                or not isinstance(row["actions"], list)
                or not set(row["actions"]) <= vacuum.COMMANDS.keys()
            ):
                raise ValueError()
            items[dev] = (time.monotonic(), c.flag(row["online"]), row["actions"])
        if self.registering or epoch != self.source_epoch:
            return
        self.fleet = items
        self.fleet_scopes = scopes
        self.remember({source: scope for scope, source in scopes.values()})
        self.fleet_checked = time.monotonic()

    def notice(self, p, *, renew=False):
        # Only announce projected categories from the directory. Raw LAN names and
        # IP addresses never enter the status stream. Acknowledgement is per project.
        if self.level(p) < 2:
            self.pending.pop(p, None)
            return
        now = time.monotonic()
        old = self.pending.get(p)
        if not renew and old and now - old[0] < 5 and old[1] == self.d.policy.view(p)["epoch"]:
            return old[2]
        ack = {
            r[0] for r in self.db.execute("SELECT device FROM discovery_ack WHERE project=?", (p,))
        }
        state = self.state(p)
        rows = [
            r
            for r in state["devices"]
            if (r["online"] or r["kind"] == "neighbor" or r.get("tuyaKnown"))
            and (r["unassigned"] or not r["managed"])
            and not r["saved"]
            and r["id"] not in ack
            and (r["unassigned"] or r.get("tuyaKnown") or state["status"] == "ready")
        ]
        ids = sorted(r["id"] for r in rows)
        result = None
        if ids:
            result = {
                "project": p,
                "count": len(ids),
                "kinds": sorted({r["title"] for r in rows}),
                "batch": c.digest([p, ids]),
            }
        self.pending[p] = (now, self.d.policy.view(p)["epoch"], result, ids)
        return result

    def unseen(self, p):
        if self.notice(p, renew=True):
            return set(self.pending[p][3])
        return set()

    def acknowledge(self, p, batch):
        current = self.notice(p, renew=True)
        if not current or batch != current["batch"]:
            raise ValueError()
        self.note(p, self.pending[p][3])

    def note(self, p, ids):
        self.db.executemany(
            "INSERT OR IGNORE INTO discovery_ack VALUES(?,?)", [(p, ident) for ident in ids]
        )
        self.db.execute(
            "DELETE FROM discovery_ack WHERE rowid IN (SELECT rowid FROM discovery_ack "
            "WHERE project=? ORDER BY rowid DESC LIMIT -1 OFFSET 1024)",
            (p,),
        )
        self.pending.pop(p, None)

    async def loop(self):
        while self.enabled and not self.d.front.remote:
            try:
                projects = active_projects(self.d.front)
                if self.d.cinema.enabled and any(self.level(p, "media") >= 2 for p in projects):
                    await self.d.cinema.refresh_registered()
                if self.d.vacuum.enabled and any(self.level(p, "vacuum") for p in projects):
                    await self.robots()
                else:
                    self.fleet = {}
                    self.fleet_checked = None
                    if self.d.vacuum.enabled:
                        await self.exclusions()
            except knowledge.UNAVAILABLE:
                self.fleet = {}
            for p in active_projects(self.d.front):
                try:
                    self.notice(p, renew=True)
                except knowledge.UNAVAILABLE:
                    self.pending.pop(p, None)
            await asyncio.sleep(10)

    def adapters(self, p, rows, *, admin=None):
        d = self.d
        if d.cinema.enabled:
            for ref, owner in d.cinema.registered.items():
                if ref in rows and rows[ref]["kind"] in ("media", "tv"):
                    if owner != p or not admin and d.policy.limit(p, "cinema") < 2:
                        rows.pop(ref)
                    else:
                        row = rows[ref]
                        row.update(managed=True, rule="In der Mediathek registriert")
                        labels = d.cinema.registered_labels.get((p, ref), {})
                        for field in ("name", "room", "note"):
                            if not row.get(field):
                                row[field] = c.device_text(labels.get(field))
        # A cache entry cannot reintroduce a managed or excluded device. Use
        # identity matches only for suppression, never as an authorization.
        if any(row["kind"] == "neighbor" for row in rows.values()):
            for mac, in self.db.execute("SELECT mac FROM wled_lights"):
                rows.pop(lan.key("neighbor", c.digest(mac)), None)
            for digest, in self.db.execute("SELECT mac_hash FROM wled_excluded"):
                rows.pop(lan.key("neighbor", digest), None)
            for mac in d.wled.discovery.seen:
                rows.pop(lan.key("neighbor", c.digest(mac)), None)
        for r in d.nodes.devices():
            mac = r["device"].removeprefix("esp-")
            rows.pop(lan.key("neighbor", c.digest(mac)), None)
            ident = lan.key("esp", mac)
            rows.pop(ident, None)
            cap = r["cap"] if admin and d.nodes.available(p) else d.nodes.level(p, r)
            if r["project"] != p or not cap:
                continue
            live = d.nodes.live.get(r["device"])
            fresh = bool(live and 0 <= time.monotonic() - live["stamp"] <= c.FRESH)
            tested = fresh and not live["faults"] and r["state"] == "Bereit"
            features = " · ".join(c.PARTS[k] for k in r["spec"]["parts"])
            if "gateway" in r["spec"]:
                features = "Zigbee2MQTT · IR · " + c.GATEWAYS[r["spec"]["gateway"]]
            rows[ident] = record(
                "esp",
                ident,
                "MQTT",
                fresh,
                name=r["name"],
                room=r["room"],
                features=features,
                rule="Geprüft · Gerätebereich"
                if tested
                else "Prüfung ausstehend oder pausiert",
                managed=True,
                level=cap if tested else 0,
            )

        for r in d.wled.rows(p):
            cap = r["cap"] if admin and d.wled.enabled else d.wled.level(p, r)
            if not cap:
                continue
            board = r["board"]
            ident = lan.key("wled", board["mac"])
            seen = d.wled.discovery.seen.get(board["mac"])
            online = (
                bool(seen.get("available") and seen["board"] == board)
                if seen
                else False
                if r["device"].startswith("mdns-")
                else None
            )
            features = (
                "RGBW" if board["white"] else "RGB"
            ) + f" · {board['pixels']} Pixel · {board['effects']} Effekte"
            rows[ident] = record(
                "wled",
                ident,
                "mDNS" if seen or r["device"].startswith("mdns-") else "HTTP",
                online,
                name=r["name"],
                room=r.get("room", ""),
                features=features,
                rule="Lichtsteuerung",
                managed=True,
                level=cap,
            )
        if d.wled.level(p) >= 2 or admin and d.wled.enabled:
            for entry, blocked in d.wled.discovery.unbound():
                if blocked:
                    continue
                board = entry["board"]
                ident = lan.key("wled", board["mac"])
                rows[ident] = record(
                    "wled",
                    ident,
                    "mDNS",
                    bool(entry["available"]),
                    unassigned=True,
                    managed=True,
                    features=f"{board['pixels']} Pixel",
                )

        # Leased audio shows connectivity only. Reading this never opens a microphone.
        stations = getattr(getattr(d.front, "speakers", None), "stations", None)
        if (
            stations
            and stations.config
            and stations.config.get("project") == p
            and "device" in stations.config["sources"]
            and stations.valid()
        ):
            ident = lan.key("mic", [p, "device"])
            rows[ident] = record(
                "mic",
                ident,
                "ALSA",
                bool(
                    stations.last_device
                    and 0 <= time.monotonic() - stations.last_device <= 8
                ),
                name="B1",
                features="Lokaler Spracheingang",
                rule="Sprachstation freigegeben",
                managed=True,
                level=stations.config["sources"]["device"],
            )

        if d.world.displays.enabled and (admin or d.world.level(p, "terminals") >= 3):
            for r in d.world.displays.state(p):
                ident = lan.key("terminal", [p, r["name"]])
                rows[ident] = record(
                    "terminal",
                    ident,
                    "HTTPS",
                    r["online"],
                    name=r["name"],
                    room=r["room"],
                    features="Anzeige" + (" · Sprache" if r["talk"] else ""),
                    rule="Fest gekoppelt" if r.get("fixed") else "Auf Zeit gekoppelt",
                    managed=True,
                    level=3,
                )
            for digest, expires in d.world.displays.requests.values():
                if expires > time.monotonic():
                    ident = lan.key("terminal", digest)
                    rows[ident] = record(
                        "terminal",
                        ident,
                        "HTTPS",
                        True,
                        features="Offene Kopplungsanfrage",
                        unassigned=True,
                        managed=True,
                    )

        vacuum = 4 if admin and d.vacuum.available(p) else d.vacuum.level(p)
        if vacuum:
            paired = {r["device"]: r for r in d.vacuum.rows()}
            for dev in sorted(set(self.fleet) | set(paired)):
                reservation = self.fleet_scopes.get(dev)
                if reservation and reservation[0] != c.digest(["valetudo", p]):
                    continue
                r = paired.get(dev)
                cap = (r["cap"] if admin else d.vacuum.level(p, r)) if r else 0
                if r and (r["project"] != p or not cap):
                    continue
                stamp, online, actions = self.fleet.get(dev, (0, False, []))
                current = dev in self.fleet and 0 <= time.monotonic() - stamp <= 25
                if not r and (not current or not online or vacuum < 2):
                    continue
                ident = lan.key("vacuum", dev)
                features = (
                    " · ".join(v for k, v in FEATURES.items() if k in actions)
                    if current and online
                    else ""
                )
                rows[ident] = record(
                    "vacuum",
                    ident,
                    "MQTT",
                    online if current else None,
                    name=dev,
                    features=features,
                    rule="Im Sauger-Adapter gekoppelt" if r else None,
                    managed=True,
                    level=cap,
                    unassigned=r is None,
                )
                if reservation and not r:
                    rows[ident]["source"] = reservation[1]

    def state(self, p, *, media_setup=None, setup=None):
        # Only the confirmed wizard passes its local session. Keep project exclusions,
        # registered owners and disabled discovery in force even during setup.
        media_only = media_setup is not None
        admin = self.d.device_admin(p, setup or media_setup) if setup or media_setup else None
        if media_only:
            cap = 2 if self.enabled and self.d.device_setup_eligible(p, media_setup) else 0
        else:
            cap = 4 if self.enabled and admin else self.level(p)
        manage = bool(setup and self.enabled and self.d.device_setup(p, setup))
        if not cap and not manage:
            return {"level": 0, "status": "locked", "devices": []}
        try:
            status, items = read_snapshot(self.path)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
            RecursionError,
        ):
            status, items = "error", []
        # Do not let a change of UUID notation or SSDP service advertise an
        # already assigned receiver in a different project. No label, binding
        # or control right is ever copied to an alternative identifier.
        foreign = {ref for ref, owner in self.db.execute("SELECT device,project FROM discovery_labels")
                   if owner != p}
        assigned = {r["source"]: r["project"] for r in self.d.vacuum.rows() if r.get("source")}
        reserved = {ref for ref, owner in assigned.items() if owner != p}
        project = c.digest(["valetudo", p])
        reserved.update(ref for ref, owner in self.saved_sources.items() if owner != project)
        foreign.update(reserved)
        if self.d.cinema.enabled:
            foreign.update(ref for ref, owner in self.d.cinema.registered.items() if owner != p)
        rows = {}
        for item in items:
            if item["id"] in reserved or foreign.intersection(item.get("aliases", ())):
                continue
            k = item["kind"]
            if k in profiles.GROUPS:
                features = " · ".join(item["profiles"])
                row = record(k, item["id"], item["via"], True, features=features)
                row["title"] = profiles.title(k, item["profiles"])
                if k == "valetudo":
                    row.update(features="Valetudo im Heimnetz", rule="Steuerung separat über MQTT einrichten")
                    if item["id"] in assigned:
                        if manage or self.level(p, "vacuum") >= 2:
                            row.update(bound=True, rule="Im Projekt mit MQTT verbunden")
                if k == "print3d" and row["title"] in item["profiles"]:
                    row["features"] = " · ".join(
                        ["3D-Drucker"]
                        + [label for label in item["profiles"] if label != row["title"]]
                    )
            else:
                online = None if k == "neighbor" else True
                row = record(k, item["id"], item["via"], online, features=HINTS[k, item["via"]])
            if item.get("receiver"):
                row["receiver"] = True
            row["visual"] = item.get("visual") or visuals.match(k, row["title"])
            if "driver" in item and self.d.adapters.enabled:
                row.update(driver=item["driver"], rule="Receiver einzeln freigeben" if item["driver"] in RECEIVERS
                           else "Status einzeln freigeben")
            rows[item["id"]] = row
        for ident, target in self.d.tuya.directory(p, admin=admin).items():
            if ident in foreign:
                continue
            row = record("tuya", ident, target["via"], target["online"],
                         features=target["features"], rule=target["rule"])
            row["tuyaKnown"] = True
            rows[ident] = row
        saved = set()
        for owner, ident, kind, via, name, room, model, manual, note in self.db.execute(
            """SELECT l.project,l.device,l.kind,l.via,l.name,l.room,v.model,v.manual,n.note
               FROM discovery_labels l LEFT JOIN discovery_visuals v USING(project,device)
               LEFT JOIN discovery_notes n USING(project,device)"""
        ):
            row = rows.get(ident)
            if owner != p or row and row["kind"] != kind:
                rows.pop(ident, None)
                continue
            saved.add(ident)
            if not row:
                rows[ident] = record(
                    kind, ident, via, False if status == "ready" else None
                )
            rows[ident].update(name=name, room=room, note=c.device_text(note))
            if kind == "shelly":
                rows[ident]["rule"] = "Als Admin bedienen" if admin else "Kanäle einzeln freigeben"
            elif kind == "tuya" and not row:
                rows[ident].update(rule="Zuordnung am Gateway prüfen", online=None)
            if model in visuals.OPTIONS.get(kind, {}) and (manual or not row):
                rows[ident].update(visual=model, visualManual=bool(manual))
        self.adapters(p, rows, admin=admin)
        output = []
        for r in rows.values():
            if media_only and r["kind"] != "media" and not r.get("receiver"):
                continue
            limit = 2 if media_only or (manage and not r["managed"]) else self.level(p, r["kind"])
            if admin and not media_only:
                limit = 4
                if r.get("driver") and r["id"] in saved:
                    r["rule"] = "Als Admin bedienen" if r["driver"] in RECEIVERS else "Als Admin Status lesen"
            if not limit or limit < 2 and not r["managed"] and r["id"] not in saved:
                continue
            r["editable"] = not r["managed"] and r["kind"] != "neighbor" and limit >= 2
            if r["kind"] == "valetudo" and self.d.vacuum.enabled and self.reservations is None:
                r["editable"] = False
            r["saved"] = not r["managed"] and r["id"] in saved
            if choices := visuals.OPTIONS.get(r["kind"]):
                if not r.get("visual"):
                    r["visual"] = visuals.match(r["kind"], r["name"], r["title"])
                if r["editable"]:
                    r["visualOptions"] = choices
            r["name"] = c.device_text(r["name"], 64)
            r["room"] = c.device_text(r["room"], 48)
            output.append(r)
        c.device_titles(output)
        output.sort(
            key=lambda r: (r["online"] is not True, r["kind"], r["name"], r["id"])
        )
        result = {"level": cap, "status": status, "devices": output}
        if not media_only:
            if admin:
                result["admin"] = True
            if self.d.vacuum.available(p) and (manage or self.level(p, "vacuum") >= 2):
                # A failed RPC used to look just like an empty fleet. Never disclose
                # whether an account outside this project's projection exists.
                checked = self.fleet_checked if self.fleet_checked is not None else self.sources_checked
                if checked is None:
                    result["vacuumStatus"] = "waiting"
                elif not checked or not 0 <= time.monotonic() - checked <= 25:
                    result["vacuumStatus"] = "unavailable"
                elif self.fleet_checked is None or self.level(p, "vacuum") < 2:
                    result["vacuumStatus"] = "setup"
                else:
                    result["vacuumStatus"] = "ready"
            if not manage and self.level(p, "camera") < 2:
                result["cameraStatus"] = "locked"
            elif not getattr(getattr(self.d.front, "rooms", None), "enabled", False):
                result["cameraStatus"] = "disabled"
            elif status == "ready":
                result["cameraStatus"] = "found" if any(
                    r["kind"] == "camera" and r["online"] for r in output
                ) else "empty"
        if manage:
            result["setup"] = True
        return result

    def find(self, p, ident, *, setup=None):
        c.token(ident, 64)
        (row,) = [
            x for x in self.state(p, setup=setup)["devices"] if x["id"] == ident and x["editable"]
        ]
        return row

    def validate(self, p, verb, data, *, setup=None):
        row = self.find(p, data["id"], setup=setup)
        if verb == "save" and (row["online"] or row.get("tuyaKnown")):
            c.fields(data, ("id", "name", "room", "visual", "note"))
            name = c.checked_text(c.label(data["name"]))
            room = c.checked_text(c.label(data["room"]))
            description = c.checked_text(data.get("note", row.get("note", "")))
            if any(
                r["id"] != row["id"]
                and r["name"].casefold() == name.casefold()
                and r["room"].casefold() == room.casefold()
                for r in self.state(p, setup=setup)["devices"]
            ):
                raise ValueError()
            detail = f"{name} · {room} ins Verzeichnis aufnehmen"
            if description:
                detail += " · " + description
            elif row.get("note"):
                detail += " · Beschreibung entfernen"
            if data.get("visual", "") != "":
                if (
                    not isinstance(data["visual"], str)
                    or data["visual"] not in row.get("visualOptions", {})
                ):
                    raise ValueError()
                detail += " · Darstellung " + row["visualOptions"][data["visual"]]
        elif verb == "forget" and row["saved"]:
            c.fields(data, ("id",))
            detail = "Name, Raum und Beschreibung aus dem Verzeichnis löschen"
        else:
            raise ValueError()
        note = "Die Zugriffsrechte bleiben unverändert."
        if row["saved"] and row["kind"] in DRIVERS.values() and (
                verb == "forget" or (data["name"], data["room"]) != (row["name"], row["room"])):
            note = "Die Freigabe für Gerätestatus oder Receiver wird entfernt."
        if row["kind"] in ("tuya", "shelly") and row["saved"] and (
                verb == "forget" or (data["name"], data["room"]) != (row["name"], row["room"])):
            note = row["kind"].capitalize() + "-Kanäle, Regeln und Freigaben werden getrennt."
        return row, f"{row['title']} · {row['id'][:8]} · {detail}. {note}"

    def check(self, p, s):
        if (
            s.get("project") != p
            or s.get("private")
            or self.level(p) < 2
            or s.get("expiry", float("inf")) <= time.monotonic()
            or "browser" in s
            and not self.d.front.session_valid(s)
        ):
            raise ValueError()

    def check_labels(self, p, s):
        if not (self.enabled and self.d.device_setup(p, s)):
            self.check(p, s)

    def request(self, p, s, a):
        self.check_labels(p, s)
        data = json.loads(c.dump(a["value"]))
        row, preview = self.validate(p, a["verb"], data, setup=s)
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 60,
            "discovery",
            (a["verb"], data, c.digest(row), self.d.policy.view(p)["epoch"]),
            self.d.revision.get(p, 0),
        )
        return {"token": token, "preview": p + " · " + preview, "sensitive": True}

    def commit(self, p, s, payload, auth):
        self.check_labels(p, s)
        authority.credentials(self.d.front, auth.get("code", ""))
        verb, data, proof, epoch = payload
        if epoch != self.d.policy.view(p)["epoch"]:
            raise ValueError()
        return self.apply(p, verb, data, proof, setup=s)

    def apply(self, p, verb, data, proof, *, setup=None):
        row, _ = self.validate(p, verb, data, setup=setup)
        if proof != c.digest(row):
            raise ValueError()
        with self.db:
            if row["saved"] and row["kind"] in DRIVERS.values() and (
                    verb == "forget" or (data["name"], data["room"]) != (row["name"], row["room"])):
                self.d.rights.forget_equipment(p, row["id"])
            if row["kind"] in ("tuya", "shelly") and row["saved"] and (
                    verb == "forget" or (data["name"], data["room"]) != (row["name"], row["room"])):
                getattr(self.d, row["kind"]).remove(p, row["id"])
            self.db.execute(
                "DELETE FROM discovery_visuals WHERE device=? AND project=?", (row["id"], p)
            )
            if verb == "forget" or "note" in data:
                self.db.execute(
                    "DELETE FROM discovery_notes WHERE project=? AND device=?", (p, row["id"])
                )
            if verb == "forget":
                self.d.house.drop(p, "twin", row["id"])
                self.db.execute(
                    "DELETE FROM discovery_labels WHERE device=? AND project=?",
                    (row["id"], p),
                )
            else:
                if (
                    not row["saved"]
                    and self.db.execute(
                        "SELECT count(*) FROM discovery_labels"
                    ).fetchone()[0]
                    >= 256
                ):
                    raise ValueError()
                self.db.execute(
                    """INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)
                    ON CONFLICT(device) DO UPDATE SET name=excluded.name,room=excluded.room
                    WHERE discovery_labels.project=excluded.project""",
                    (p, row["id"], row["kind"], row["via"], data["name"], data["room"]),
                )
                if data.get("note"):
                    self.db.execute(
                        "INSERT INTO discovery_notes VALUES(?,?,?)", (p, row["id"], data["note"])
                    )
                # Name-only clients (including voice) preserve the explicit choice.
                manual = data.get("visual", row.get("visual") if row.get("visualManual") else "")
                detected = "" if row.get("visualManual") else row.get("visual", "")
                if manual or detected:
                    self.db.execute(
                        "INSERT INTO discovery_visuals VALUES(?,?,?,?)",
                        (p, row["id"], manual or detected, int(bool(manual))),
                    )
            self.d.schedule.log(p, "Geräte", "Verzeichniseintrag aktualisiert")
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        with self.db:
            self.d.adapters.abort(p, row["id"])
        self.clear(p)
        if row["kind"] in ("shelly", "tuya"):
            return {"text": "Verzeichnis aktualisiert. " + row["kind"].capitalize() + "-Kanäle unter Geräte prüfen."}
        if row["kind"] == "unknown":
            return {"text": "Geräteverzeichnis aktualisiert. Etwaige Sensorfreigaben für dieses Gerät wurden beendet."}
        return {"text": "Geräteverzeichnis aktualisiert. Freigaben unverändert."}
