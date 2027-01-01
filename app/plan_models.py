"""Private apartment instances as device visuals. No device I/O or control grants."""

import math
import re
import unicodedata

from .discovery import lan
from .nodes import catalog as c


def fingerprint(rooms):
    # Source permissions and occupancy are independent of geometry.
    return c.digest(
        {
            n: {k: r[k] for k in ("x", "y", "width", "depth", "objects")}
            for n, r in rooms.items()
        }
    )


def label(value):
    # Labels never supply paths, HTML, actions or identifiers.
    clean = "".join(
        ch for ch in str(value or "") if not unicodedata.category(ch).startswith("C")
    )
    return " ".join(clean.split())[:100]


def catalogue(scene, rooms):
    names = {
        row["piece"]: label(row.get("label") or row.get("name"))
        for row in scene.get("definitions", [])
        if type(row.get("piece")) is int
    }
    result = []
    for i, piece in enumerate(scene["pieces"]):
        name, _, x, y, w, d, height, angle, z, _, _ = piece
        room = rooms[name]
        dx, dy = x - room["x"], y - room["y"]
        title = names.get(i)
        if not title:
            # Older imports omitted names. Use only a unique matching footprint.
            matches = [
                v["name"]
                for v in room["objects"]
                if v["kind"] not in ("window", "door")
                and abs(v["x"] + v["width"] / 2 - dx) <= 1
                and abs(v["y"] + v["depth"] / 2 - dy) <= 1
            ]
            title = label(matches[0]) if len(matches) == 1 else f"Objekt {i + 1}"
        result.append(
            {
                "piece": i,
                "room": name,
                "label": title,
                "dimensions": [w, d, height],
                "pose": {
                    "x": dx,
                    "y": dy,
                    "z": z,
                    "size": w,
                    "angle": math.degrees(angle) % 360,
                },
            }
        )
    return result


# A class match is a suggestion, never a binding. Product codes rank above classes.
HINTS = {
    "tuya": r"tuya|smart.?life|steckdose|zwischenstecker|smart.?plug|thermostat|rollladen|sensor|lampe",
    "shelly": r"shelly|steckdose|zwischenstecker|steckdosenleiste|smart.?plug",
    "media": r"fernseher|samsung|\btv\b|receiver|\bavr\b|beamer|projektor",
    "tv": r"fernseher|samsung|\btv\b|television",
    "audio": r"lautsprecher|speaker|receiver|subwoofer|soundbar|verstärker",
    "wled": r"\b(led|wled|halo|licht)\b|leuchte|lampe|lichtleiste",
    "vacuum": r"saugroboter|staubsauger|roboter|vacuum",
    "vnc": r"\b(pc|zbox|computer|laptop|notebook)\b",
    "print3d": r"3d.?drucker|creality|bambu|prusa",
    "printer": r"drucker|printer|laserjet",
    "camera": r"kamera|camera|webcam",
    "speaker": r"lautsprecher|speaker|soundbar|subwoofer",
    "terminal": r"terminal|tablet|display",
}


def suggestion(device, entry):
    name = entry["label"].casefold()
    hint = label(device.get("name")).casefold()
    visual = device.get("visual", "")
    words = set(re.findall(r"[a-z0-9]+", hint))
    codes = [
        v
        for v in words
        if len(v) >= 4 and re.search("[a-z]", v) and re.search("[0-9]", v)
    ]
    if (visual and len(visual) >= 4 and visual in name) or any(
        v in name for v in codes
    ):
        return "Modellkennung"
    if len(hint) >= 4 and hint in name:
        return "Gerätename"
    if re.search(
        r"lowboard|tv[- ]?(wand|tisch|regal|möbel)|halterung|station|handlauf", name
    ) and device["kind"] not in ("wled", "light"):
        return ""
    if re.search(HINTS.get(device["kind"], r"(?!)"), name):
        return "Geräteklasse"
    return ""


def active(h, p, rooms, devices, scene=None):
    links = h.items(p, "twin")
    if not links:
        return {}
    if scene is None:
        scene = h.items(p, "apartment").get("scene")
    if not scene or scene["basis"] != fingerprint(rooms):
        return {}
    parts = catalogue(scene, rooms)
    result = {}
    for ident, ref in links.items():
        row = devices.get(ident)
        i = ref["piece"]
        if not row or ref["kind"] != row["kind"] or ref["scene"] != scene["id"]:
            continue
        if not 0 <= i < len(parts) or row["room"] and row["room"] != parts[i]["room"]:
            continue
        result[ident] = dict(parts[i], scene=scene["id"])
    return result


def lookup(h, p, rooms, devices, ident):
    row = devices[c.token(ident, 64)]
    directory = h.d.discovery
    from . import manual
    session = manual.session(h.d, p)
    (device,) = [r for r in directory.state(p, setup=session)["devices"] if r["id"] == ident]
    level = min(row["level"], 4 if session else directory.level(p, device["kind"]))
    if not level or (device["kind"] != row["kind"] and row["kind"] != "http"):
        raise ValueError()
    if device["managed"] and device["kind"] in ("esp", "wled", "vacuum"):
        level = min(level, device["level"])
    return row, device, level


def options(h, p, rooms, devices, params):
    ident = params["id"]
    from . import manual
    session = manual.session(h.d, p)
    row, device, level = lookup(h, p, rooms, devices, ident)
    scene = h.items(p, "apartment").get("scene")
    links = h.items(p, "twin")
    control = None
    if device["kind"] == "wled" and level:
        for light in h.d.wled.rows(p):
            if lan.key("wled", light["board"]["mac"]) == ident and h.d.wled.level(
                p, light, session=session
            ):
                control = light["device"]
    if device["kind"] == "vacuum" and level:
        for robot in h.d.vacuum.rows(p):
            if lan.key("vacuum", robot["device"]) == ident and h.d.vacuum.level(
                p, robot, session=session
            ):
                control = robot["device"]
    result = {
        "project": p,
        "id": ident,
        "editable": level >= 2,
        "control": control,
        "current": None,
        "saved": links.get(ident, {}).get("scene"),
        "scene": None,
        "models": [],
    }
    if not scene or scene["basis"] != fingerprint(rooms):
        if params["apartment"] == "part":
            raise ValueError()
        return result
    sid = result["scene"] = scene["id"]
    if params["apartment"] == "part":
        if params["scene"] != sid or not re.fullmatch(r"[0-9]{1,3}", params["piece"]):
            raise ValueError()
        i = int(params["piece"])
        item = scene["pieces"][i]
        return {
            "project": p,
            "id": ident,
            "scene": sid,
            "piece": i,
            "mesh": scene["shapes"][item[1]],
            "dimensions": item[4:7],
            "mirrored": item[9],
            "color": item[10],
        }
    busy = {v["piece"] for k, v in links.items() if k != ident and v["scene"] == sid}
    current = active(h, p, rooms, devices, scene).get(ident)
    if current:
        result["current"] = current["piece"]
    for entry in catalogue(scene, rooms):
        conflict = bool(row["room"] and row["room"] != entry["room"])
        reason = (
            "Belegt" if entry["piece"] in busy else "Anderer Raum" if conflict else ""
        )
        result["models"].append(
            dict(
                entry,
                blocked=reason,
                match="" if reason else suggestion(device, entry),
            )
        )
    return result


def prepare(h, p, data, rooms, devices):
    c.fields(data, ("id", "scene", "piece"))
    ident = data["id"]
    row, device, level = lookup(h, p, rooms, devices, ident)
    if level < 2:
        raise ValueError()
    old = h.items(p, "twin").get(ident)
    proof = [row["proof"], device["kind"], device["name"], level, old]
    if data["piece"] is None:
        if not old or data["scene"] != old["scene"]:
            raise ValueError()
        return [
            proof,
            None,
        ], f"{row['name']} · Modellverknüpfung lösen. Der Grundriss bleibt erhalten."
    if not old and len(h.items(p, "twin")) >= 400:
        raise ValueError()
    i = c.integer(data["piece"], 0, 399)
    choices = options(h, p, rooms, devices, {"id": ident, "apartment": "models"})
    if not choices["scene"] or data["scene"] != choices["scene"]:
        raise ValueError()
    entry = choices["models"][i]
    ref = {"scene": data["scene"], "piece": i, "kind": row["kind"]}
    if entry["blocked"] or old == ref:
        raise ValueError()
    proof.extend([entry, h.items(p, "position").get(ident)])
    dims = " × ".join(f"{n:g}" for n in entry["dimensions"])
    return [proof, ref], (
        f"{row['name']} · {ident[:8]} · 3D-Modell verknüpfen\n"
        f"{entry['room']} · {entry['label']} · {dims} cm\n"
        "Position und Ausrichtung aus dem Plan verwenden. Nur Darstellung, keine Kopplung."
    )
