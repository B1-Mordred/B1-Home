"""Owner-defined capabilities and addressing. No user-supplied URLs at runtime."""

import hashlib
import hmac
import ipaddress
import json
import os
import re
from pathlib import Path

from ..nodes import catalog as c

FLAGS = {
    "video": 1,
    "listen": 2,
    "talk": 2,
    "ptz": 2,
    "detect": 2,
    "wake": 3,
    "identify": 3,
    "answer": 3,
    "notify": 3,
    "follow": 4,
    "announce": 4,
    "presence": 2,
    "locate": 2,
    "link": 3,
    "events": 3,
    "face": 3,
    "chime": 4,
}
DEPENDS = {
    "ptz": {"video"},
    "wake": {"listen"},
    "identify": {"wake"},
    "answer": {"wake", "talk"},
    "detect": {"video"},
    "follow": {"ptz", "detect"},
    "notify": {"detect"},
    "announce": {"notify", "talk"},
    "presence": {"detect"},
    "locate": {"detect"},
    "link": {"presence"},
    "events": {"presence"},
    "face": {"presence", "identify"},
    "chime": {"events", "talk"},
}
NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
CONFIG = Path("/devices/cameras.json")
LINK = Path("/dial")
SOCKET = "/rooms/service.sock"


def flags(values, available):
    if (
        not isinstance(values, list)
        or not values
        or len(values) > len(FLAGS)
        or not all(isinstance(v, str) for v in values)
    ):
        raise ValueError()
    chosen = set(values)
    if len(chosen) != len(values) or not chosen <= set(available) or not chosen <= FLAGS.keys():
        raise ValueError()
    if any(not DEPENDS.get(flag, set()) <= chosen for flag in chosen):
        raise ValueError()
    if not chosen.intersection({"video", "listen", "talk"}):
        raise ValueError()
    return chosen


def path(value):
    # Prevent fragments or substitution in go2rtc source definitions.
    if not isinstance(value, str) or not re.fullmatch(r"/[a-zA-Z0-9_.~/%=:?&,+;-]{0,600}", value):
        raise ValueError()
    if value.startswith("//") or re.search("%(?![0-9a-fA-F]{2})|%(?:00|0d|0a)", value, re.I):
        raise ValueError()
    return value


def token(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.:+-]{1,80}", value):
        raise ValueError()
    return value


def parse(raw):
    rows = json.loads(raw)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError()
    devices = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) - {
            "id",
            "project",
            "room",
            "name",
            "note",
            "host",
            "http",
            "rtsp",
            "user",
            "password",
            "devicePath",
            "path",
            "profile",
            "allow",
        }:
            raise ValueError()
        d = dict({"http": 80, "rtsp": 554, "devicePath": "/onvif/device_service"}, **row)
        ident = d["id"]
        if (
            not isinstance(ident, str)
            or not re.fullmatch("[a-z][a-z0-9_-]{0,30}", ident)
            or ident in devices
        ):
            raise ValueError()
        if not isinstance(d["host"], str) or not any(
            ipaddress.IPv4Address(d["host"]) in net for net in NETWORKS
        ):
            raise ValueError()
        for field in ("http", "rtsp"):
            if type(d[field]) is not int or not 1 <= d[field] <= 65535:
                raise ValueError()
        for field, size in (("room", 48), ("project", 48), ("user", 80), ("password", 256)):
            value = d[field]
            if not isinstance(value, str) or not 1 <= len(value) <= size or not value.isprintable():
                raise ValueError()
        for field in ("room", "project"):
            if d[field] != d[field].strip() or not re.fullmatch(r"[\w .()+-]+", d[field]):
                raise ValueError()
        if ":" in d["user"]:
            raise ValueError()
        c.checked_text(d.get("name", ""), 48)
        c.checked_text(d.get("note", ""))
        path(d["devicePath"])
        if "path" in d:
            path(d["path"])
        if "profile" in d:
            token(d["profile"])
        flags(d["allow"], FLAGS)
        devices[ident] = d
    return devices


def load():
    with CONFIG.open("rb") as f:
        raw = f.read(65537)
    digest = os.environ.get("B1_CAMERA_HASH", "")
    if len(raw) > 65536 or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest):
        raise ValueError()
    return parse(raw)


def inventory(devices, project):
    selected = [d for d in devices.values() if d["project"] == project]
    groups = {}
    for d in selected:
        groups.setdefault(d["host"], []).append(d["id"])
    rows = []
    for d in selected:
        row = {k: d[k] for k in ("id", "room", "allow", "name", "note") if k in d}
        group = groups[d["host"]]
        if len(group) > 1:
            row.update(group=group[0], channel=group.index(d["id"])+1, count=len(group))
        rows.append(row)
    return rows


def targets(devices):
    return {ident: {k: row[k] for k in ("host", "http", "rtsp")} for ident, row in devices.items()}


def load_targets():
    with Path("/devices/targets.json").open("rb") as f:
        raw = f.read(16385)
    if len(raw) > 16384 or not hmac.compare_digest(
        hashlib.sha256(raw).hexdigest(), os.environ.get("B1_CAMERA_LINK_HASH", "")
    ):
        raise ValueError()
    routes = json.loads(raw)
    if not isinstance(routes, dict):
        raise ValueError()
    for ident, d in routes.items():
        if (
            not re.fullmatch("[a-z][a-z0-9_-]{0,30}", ident)
            or set(d) != {"host", "http", "rtsp"}
            or not any(ipaddress.IPv4Address(d["host"]) in network for network in NETWORKS)
            or any(type(d[k]) is not int or not 1 <= d[k] <= 65535 for k in ("http", "rtsp"))
        ):
            raise ValueError()
    return routes


if __name__ == "__main__":
    try:
        print(json.dumps(targets(load()), sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError):
        raise SystemExit("Kameraliste ungültig. Felder und Dateifreigabe prüfen.") from None
