"""Valetudo Homie protocol. Never accept a topic, arbitrary payload or URL from a caller."""

import json
import re
import secrets
import time
import zlib

from ..nodes.catalog import digest, dump, fields, integer

FRESH = 75  # Short-lived telemetry for motion. Unchanged MQTT messages can be deduplicated.
NO_STATUS = "Kein aktueller Gerätestatus."
PRESENCE = 45
MAX_MAP = 512 * 1024
BASIC = "BasicControlCapability/operation"
COMMANDS = {
    "start": BASIC,
    "pause": BASIC,
    "home": BASIC,
    "stop": BASIC,
    "room": "MapSegmentationCapability/clean",
    "zone": "ZoneCleaningCapability/start",
    "fan": "FanSpeedControlCapability/preset",
    "water": "WaterUsageControlCapability/preset",
    "mode": "OperationModeControlCapability/preset",
    "locate": "LocateCapability/locate",
    "volume": "SpeakerVolumeControlCapability/value",
    "empty": "AutoEmptyDockManualTriggerCapability/trigger",
}
PRESETS = {
    "mode": ("vacuum", "mop", "vacuum_and_mop", "vacuum_then_mop"),
    "fan": ("off", "min", "low", "medium", "high", "turbo", "max"),
    "water": ("off", "min", "low", "medium", "high", "max"),
}
STATES = {
    "docked": "An der Station",
    "idle": "Bereit",
    "cleaning": "Reinigung läuft",
    "paused": "Pausiert",
    "error": "Störung",
    "returning": "Rückfahrt",
    "manual_control": "Manuelle Fahrt",
    "moving": "Unterwegs",
}
STARTS = ("start", "room", "zone")
STATUS = "StatusStateAttribute/status"
BATTERY = "BatteryStateAttribute/level"
MAP = "MapData/map-data"
SEGMENTS = "MapData/segments"
DOCK = "DockStatusStateAttribute/status"


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", value):
        raise ValueError("Valetudo-ID")
    return value


def segment(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,36}", value):
        raise ValueError("Segment-ID")
    return value


def clean(value, size):
    if not isinstance(value, str) or len(value) > size or not value.isprintable():
        raise ValueError()
    return value


def array(value, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError()
    return value


def map_view(raw):
    """Bound inflation, pixel and path budgets. Coordinates in cm, layer runs in pixels."""
    if len(raw) > MAX_MAP:
        raise ValueError()
    decoder = zlib.decompressobj()
    data = decoder.decompress(raw, 4 * 1024 * 1024)
    if not decoder.eof or decoder.unused_data:
        raise ValueError()
    source = json.loads(data)
    if source["metaData"]["version"] != 2:
        raise ValueError()
    pixel = integer(source["pixelSize"], 1, 50)
    width, height = (integer(source["size"][k], 1, 100000) for k in ("x", "y"))
    result = {
        "width": width,
        "height": height,
        "pixel": pixel,
        "layers": [],
        "entities": [],
        "current": None,
    }
    budget = 60000
    for layer in array(source["layers"], 128):
        kind = layer["type"]
        if kind not in ("floor", "wall", "segment"):
            continue
        sid = segment(str(layer["metaData"]["segmentId"])) if kind == "segment" else ""
        runs = array(layer["compressedPixels"], budget)
        budget -= len(runs)
        if len(runs) % 3:
            raise ValueError()
        for i in range(0, len(runs), 3):
            x = integer(runs[i], 0, (width - 1) // pixel)
            integer(runs[i + 1], 0, (height - 1) // pixel)
            integer(runs[i + 2], 1, (width + pixel - 1) // pixel - x)
        result["layers"].append({"kind": kind, "id": sid, "runs": runs})
    for obj in array(source["entities"], 1024):
        kind = obj["type"]
        if kind not in (
            "robot_position",
            "charger_location",
            "path",
            "predicted_path",
            "no_go_area",
            "no_mop_area",
            "virtual_wall",
            "active_zone",
        ):
            continue
        pts = array(obj["points"], 60000)
        if len(pts) < 2 or len(pts) % 2:
            raise ValueError()
        if kind in ("path", "predicted_path"):
            pts = pts[-4000:]
        budget -= len(pts)
        if budget < 0:
            raise ValueError()
        for i, v in enumerate(pts):
            integer(v, 0, height if i % 2 else width)
        result["entities"].append({"kind": kind, "points": pts})
        if kind == "robot_position":
            rx, ry = (v // pixel for v in pts[:2])
            for layer in result["layers"]:
                runs = layer["runs"]
                if layer["id"] and any(
                    runs[i + 1] == ry and runs[i] <= rx < runs[i] + runs[i + 2]
                    for i in range(0, len(runs), 3)
                ):
                    result["current"] = layer["id"]
    if not result["layers"]:
        raise ValueError()
    # Do not use the frame nonce: it changes on each movement.
    result["frame"] = digest(
        [
            width,
            height,
            pixel,
            source["metaData"].get("mapId"),
            source["metaData"].get("vendorMapId"),
            sorted(layer["id"] for layer in result["layers"] if layer["id"]),
        ]
    )
    return result


def rectangle(box, size):
    if not isinstance(box, list) or len(box) != 4:
        raise ValueError()
    x, y, x2, y2 = [integer(v, 0, size[i % 2]) for i, v in enumerate(box)]
    if not 25 <= x2 - x <= 2000 or not 25 <= y2 - y <= 2000:
        raise ValueError()
    return dict(
        zip(
            ("pA", "pB", "pC", "pD"),
            [{"x": a, "y": b} for a, b in ((x, y), (x2, y), (x2, y2), (x, y2))],
            strict=True,
        )
    )


class ActionBlocked(ValueError):
    """Only locally defined messages, never broker data or command arguments."""


def block_reason(action, view):
    """Device state checks shared by the display, preview, dispatch and gateway."""
    if action == "volume":
        if not view.get("speakerOnline"):
            return "Auf eine aktuelle MQTT-Verbindung zum Lautsprecher warten."
        if action not in view["actions"]:
            return "Diese Funktion wird vom Gerät nicht angeboten."
        if view.get("volume") is None:
            return "Auf eine aktuelle Lautstärkemeldung warten."
        if view["speakerBlocked"]:
            return "Störung oder manuelle Fahrt am Gerät prüfen."
        return ""
    if not view["ready"]:
        return NO_STATUS
    if action not in COMMANDS or action not in view["actions"]:
        return "Diese Funktion wird vom Gerät nicht angeboten."
    state = view["state"]
    if action not in ("pause", "stop"):
        if state == "error" or view["dock"] == "error":
            return "Störung am Roboter oder an der Station prüfen."
        if state == "manual_control":
            return "Manuelle Fahrt aktiv."
    if action in STARTS:
        if view.get("dock") not in (None, "idle", "drying"):
            return "Start gesperrt. Die Station ist beschäftigt."
        allowed = ("idle", "docked", "paused") if action == "start" else ("idle", "docked")
        if state not in allowed:
            if state == "paused":
                return "Bei Pause nur den laufenden Auftrag fortsetzen."
            return "Während der Fahrt oder Reinigung ist kein neuer Start möglich."
        if view["battery"] is None:
            return "Zum Start fehlt der aktuelle Akkustand."
        if view["battery"] < 20:
            return "Für den Start sind mindestens 20 % Akku nötig."
        if view["call"] is True:
            return "Während eines Telefonats ist kein Start möglich."
    if action == "empty":
        if state != "docked":
            return "Absaugen ist nur an der Station möglich."
        if view["dock"] not in (None, "idle"):
            return "Absaugen gesperrt. Die Station ist beschäftigt."
    if action == "pause" and state not in ("moving", "cleaning", "returning"):
        return "Pause ist nur während der Fahrt oder Reinigung möglich."
    return ""


def wire(action, arg, view):
    """Validate device state and arguments anew before building any payload."""
    if reason := block_reason(action, view):
        raise ActionBlocked(reason)
    if action == "room":
        if segment(arg) not in view["segments"] or arg not in view["mapped"] or not view["frame"]:
            raise ValueError()
        value = dump({"segment_ids": [arg], "iterations": 1})
    elif action == "zone":
        if not view["frame"]:
            raise ValueError()
        value = dump({"zones": [{"points": rectangle(arg, view["size"])}], "iterations": 1})
    elif action == "volume":
        value = str(integer(arg))
    elif action in PRESETS:
        if arg not in PRESETS[action] or arg not in view["choices"][action]:
            raise ValueError()
        value = arg
    else:
        if arg is not None:
            raise ValueError()
        value = "PERFORM" if action in ("locate", "empty") else action.upper()
    return COMMANDS[action] + "/set", value


def sample(raw, previous):
    obj = fields(json.loads(raw), ("ts", "away", "call"))
    stamp = integer(obj["ts"], 1, 4102444800)
    if (
        not previous < stamp
        or not -3 <= time.time() - stamp < 15
        or type(obj["away"]) is not bool
        or type(obj["call"]) is not bool
    ):
        raise ValueError()
    return obj


class Feed:
    """One broker identity. Retained metadata is useful, retained readings are never fresh."""

    def __init__(self):
        self.last_signal = 0
        self.reset()

    def reset(self):
        self.online = False
        self.reset_survey()
        self.connection = secrets.token_hex(16)
        self.percent = set()
        self.ticket = secrets.token_hex(16)
        self.volume_ticket = secrets.token_hex(16)
        self.volume_changes = 0
        self.volume_writable = False
        self.live_ready = False
        self.nodes = set()
        self.formats = {}
        self.values = {}
        self.sequence = 0
        self.signal = None
        self.continuity = secrets.token_hex(16)

    def reset_survey(self):
        self.cleaning = self.completed = None
        self.visited = set()

    def put(self, key, value):
        self.sequence += 1
        self.values[key] = (time.monotonic(), value, self.sequence)

    def clear_volume(self):
        if self.values.pop("volume", None):
            self.volume_changes += 1

    def ingest(self, path, raw, retained=False):
        if path == "$state":
            if raw != b"ready":
                self.reset()
            else:
                self.online = True
                self.live_ready = not retained
            return
        if path == "$nodes":
            self.nodes = set(clean(raw.decode(), 8192).split(","))
            if COMMANDS["volume"].split("/")[0] not in self.nodes:
                self.clear_volume()
                self.volume_writable = False
            return
        if path == COMMANDS["volume"] + "/$settable":
            self.volume_writable = raw == b"true"
            if not self.volume_writable:
                self.clear_volume()
            return
        for key, prefix in COMMANDS.items():
            if key in PRESETS and path == prefix + "/$format":
                offered = clean(raw.decode(), 300).split(",")
                self.formats[key] = [s for s in PRESETS[key] if s in offered]
                return
        if path.startswith("ConsumableMonitoringCapability/") and path.endswith("/$unit"):
            name = path.split("/")[1]
            if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
                if raw == b"%" and len(self.percent) < 48:
                    self.percent.add("part:" + name)
                elif raw != b"%":
                    self.percent.discard("part:" + name)
            return
        if retained:
            return
        if path == COMMANDS["volume"]:
            if not re.fullmatch(rb"(?:0|[1-9][0-9]?|100)", raw):
                self.clear_volume()
                raise ValueError()
            old = self.values.get("volume")
            if not old or old[1] != int(raw):
                self.volume_changes += 1
            self.put("volume", int(raw))
            return
        if path == MAP:
            geo = map_view(raw)
            old = self.values.get("map")
            if old and old[1]["frame"] != geo["frame"]:
                self.reset_survey()
            if self.cleaning and geo["current"]:
                stamp, state, _ = self.values["state"]
                if state == "cleaning" and time.monotonic() - stamp <= FRESH:
                    self.visited.add(geo["current"])
            self.put("map", geo)
            return
        if len(raw) > 8192:
            raise ValueError()
        value = raw.decode()
        if path == "presence":
            obj = sample(value, self.last_signal)
            if (
                not self.signal
                or obj["ts"] - self.last_signal >= PRESENCE
                or time.monotonic() - self.signal[0] >= PRESENCE
                or obj["away"] != self.signal[1]["away"]
                or obj["call"] != self.signal[1]["call"]
            ):
                self.continuity = secrets.token_hex(16)
            self.last_signal = obj["ts"]
            self.signal = (time.monotonic(), obj)
        elif path == STATUS:
            if value not in STATES:
                raise ValueError()
            # Count a cleaning cycle once, never an MQTT refresh, reconnect or retained status.
            previous = self.values.get("state")
            if (
                previous is None or time.monotonic() - previous[0] > FRESH
                or value in ("error", "manual_control") or self.completed and value != "docked"
            ):
                self.reset_survey()
            if value == "cleaning" and self.cleaning is None:
                self.cleaning = secrets.token_hex(16)
                self.completed = None
            self.put("state", value)
            if value == "docked" and self.cleaning:
                self.completed = (self.cleaning, self.sequence)
                self.cleaning = None
        elif path == BATTERY:
            self.put("battery", integer(json.loads(value)))
        elif path == DOCK:
            self.put("dock", clean(value, 30))
        elif path == "StatusStateAttribute/error_description":
            self.put("error", clean(value, 240) if value != "No error" else "")
        elif path == SEGMENTS:
            obj = json.loads(value)
            if not isinstance(obj, dict) or len(obj) > 64:
                raise ValueError()
            self.put("segments", {segment(k): clean(v, 80) for k, v in obj.items()})
        elif path.startswith("ConsumableMonitoringCapability/"):
            name = path.partition("/")[2]
            if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name) and (
                "part:" + name in self.values or len(self.values) < 48
            ):
                self.put("part:" + name, integer(json.loads(value), 0, 100000000))
        elif path.startswith("DockComponentStateAttribute/") and path.partition("/")[2] in (
            "detergent",
            "dustbag",
            "water_tank_clean",
            "water_tank_dirty",
        ):
            self.put("dock:" + path.partition("/")[2], clean(value, 24))
        else:
            for k, options in PRESETS.items():
                if path == COMMANDS[k]:
                    if value in options:
                        self.put(k, value)
                    else:
                        self.values.pop(k, None)

    def view(self, include_map=False):
        now = time.monotonic()
        fresh = {k: v for k, (stamp, v, _) in self.values.items() if 0 <= now - stamp <= FRESH}
        status = fresh.get("state")
        signal = (
            self.signal[1]
            if self.signal
            and now - self.signal[0] < PRESENCE
            and -3 <= time.time() - self.signal[1]["ts"] < PRESENCE
            else {}
        )
        geo = fresh.get("map")
        available = self.online and status is not None
        finished = (self.completed and status == "docked" and geo and self.visited
                    and self.values["map"][2] > self.completed[1])
        actions = [
            k
            for k, v in COMMANDS.items()
            if v.split("/")[0] in self.nodes and (k not in PRESETS or self.formats.get(k))
        ]
        if not self.volume_writable and "volume" in actions:
            actions.remove("volume")
        # The speaker setting is state, not a periodic sample. Valetudo suppresses
        # unchanged values. Require live READY, state and value on this connection.
        # Disconnect, last will, invalid value or capability withdrawal invalidate it.
        online = self.online and self.live_ready and "state" in self.values
        volume = self.values.get("volume") if online and "volume" in actions else None
        result = {
            "ready": available,
            "speakerOnline": online,
            "speakerBlocked": (not online or self.values["state"][1] in ("error", "manual_control")
                               or "dock" in self.values and self.values["dock"][1] == "error"),
            "volume": volume[1] if volume else None,
            "volumeChanges": self.volume_changes,
            "connection": self.connection,
            "surveyRun": self.completed[0] if finished else None,
            "surveyRooms": sorted(self.visited) if finished else [],
            "continuity": self.continuity,
            "percent": sorted(self.percent),
            "state": status,
            "age": round(now - self.values["state"][0]) if status else None,
            # Report only the age, never substitute the last state for a fresh one.
            "staleSeconds": int(now - self.values["state"][0])
            if self.online and "state" in self.values and now - self.values["state"][0] > FRESH
            else None,
            "battery": fresh.get("battery"),
            "dock": fresh.get("dock"),
            "error": fresh.get("error", ""),
            "parts": {k: v for k, v in fresh.items() if k.startswith(("part:", "dock:"))},
            "actions": actions,
            "choices": self.formats,
            "settings": {k: fresh.get(k) for k in PRESETS},
            "away": signal.get("away"),
            "call": signal.get("call"),
            "segments": fresh.get("segments", {}),
            "frame": geo["frame"] if geo else "",
            "size": [geo["width"], geo["height"]] if geo else [],
            "current": geo["current"] if geo else None,
            "mapped": [layer["id"] for layer in geo["layers"] if layer["id"] and layer["runs"]]
            if geo
            else [],
            "seq": {k: self.values[k][2] for k in ("state", "dock", *PRESETS) if k in fresh},
        }
        if volume:
            result["seq"]["volume"] = volume[2]
        result["basis"] = digest(
            [
                self.ticket,
                available,
                status,
                result["dock"],
                actions,
                self.formats,
                result["segments"],
                result["frame"],
                result["settings"],
                result["continuity"],
            ]
        )
        # A speaker adjustment must never consume the movement control ticket.
        result["volumeBasis"] = digest([self.connection, self.volume_ticket, self.volume_changes,
                                        result["volume"], result["speakerBlocked"]])
        if include_map and available:
            result["map"] = geo
        return result
