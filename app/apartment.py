"""Read-only, project-scoped apartment projections. No hardware commands or history."""

import asyncio
import math
import re

from .automation.engine import FAIL, key
from .discovery.lan import key as make_id
from .nodes import catalog as c
from .nodes import twin
from .valetudo import geometry
from .wled import protocol as lights


def fingerprint(rooms):
    # Source permissions and occupancy are independent of geometry.
    return c.digest(
        {
            n: {k: r[k] for k in ("x", "y", "width", "depth", "objects")}
            for n, r in rooms.items()
        }
    )


def navigation(desk, project, text):
    from .speakers.profiles import normal

    match = re.fullmatch(
        r"(?:hey jarvis |jarvis )?(?:bitte )?(?:zeige?|öffne|vergrößere|zoome? in)"
        r" (?:mir )?(?:bitte )?(?:den |das |die |mein |meine )?(.+?)(?: bitte)?",
        normal(text),
    )
    if not match or not desk or not desk.house.level(project):
        return None
    target = match[1]
    rooms = desk.nodes.rooms(project)
    if not rooms:
        return None
    if target in {"grundriss", "raumplan", "wohnung", "wohnungsplan"}:
        return {"topic": "apartment", "project": project, "room": ""}
    found = [n for n in rooms if normal(n) == target]
    if len(found) == 1:
        return {"topic": "apartment", "project": project, "room": found[0]}


def prepare_position(house, p, data, rooms, devices):
    c.fields(data, ("id", "room", "x", "y", "z", "angle", "size", "remove"))
    ident = data["id"]
    row = devices[ident]
    room = rooms[data["room"]]
    if (
        row["room"] != room["name"]
        or row["level"] < 2
        or row["kind"] in ("esp", "presence", "vacuum")
    ):
        raise ValueError()
    prev = house.items(p, "position").get(ident)
    basis = [row["proof"], room, prev]
    if data.get("remove") is True:
        c.fields(data, ("id", "room", "remove"))
        if not prev:
            raise ValueError()
        return basis, f"{row['name']} · Nur die Modellposition entfernen"
    c.fields(data, ("id", "room", "x", "y", "z", "angle", "size"))
    x, y = twin.position(data, room)
    z = c.integer(data["z"], 0, 600)
    angle = c.integer(data["angle"], 0, 359)
    size = c.integer(data["size"], 3, 400)
    return basis, (
        f"{row['name']} · {room['name']} · Mittelpunkt {x} / {y} cm, Unterkante {z} cm, "
        f"Breite {size} cm, Drehung {angle}°. Nur Darstellung."
    )


def positioned(d, p, rooms, devices):
    manual = d.house.items(p, "position")
    known = {}
    if d.nodes.available(p):
        for row in d.nodes.devices(p):
            if d.nodes.level(p, row) >= 1:
                known[make_id("esp", row["device"][4:])] = {
                    "x": row["x"],
                    "y": row["y"],
                    "z": 0,
                    "size": 10,
                    "angle": 0,
                    "room": row["room"],
                }
    out = []
    for ident, row in devices.items():
        name = row["room"]
        if name not in rooms or row["kind"] == "presence":
            continue
        item = {k: row[k] for k in ("id", "name", "kind", "room", "level", "online")}
        pose = known.get(ident) or manual.get(ident)
        if (
            pose
            and pose["room"] == name
            and 0 <= pose["x"] < rooms[name]["width"]
            and 0 <= pose["y"] < rooms[name]["depth"]
        ):
            item["pose"] = pose
        out.append(item)
    return out


def trace(view, rooms, quarter="auto"):
    """Register fresh Valetudo segments against their matching local rectangles."""
    if (
        not view.get("ready")
        or not view.get("map")
        or view["frame"] != view["map"].get("frame")
    ):
        raise ValueError("Keine aktuelle Karte")
    links = {
        n: l
        for n, l in view["rooms"].items()
        if n in rooms
        and l["frame"] == view["frame"]
        and view["segments"].get(l["id"]) == l["name"]
        and l["id"] in view["mapped"]
    }
    fit = geometry.measure(view, links)
    boxes = {n: b["box"] for n, b in fit["rooms"].items()}
    if quarter == "auto":
        q, ambiguous, _ = geometry.direction(boxes, {n: rooms[n] for n in links})
        if ambiguous:
            return {"note": "Kartenausrichtung wählen"}
    else:
        q = int(quarter)
        if q not in range(4):
            raise ValueError()
    axes = {n: geometry.turn(b, q) for n, b in boxes.items()}
    active = {
        n
        for n, (_, _, w, h) in axes.items()
        if w > 0
        and h > 0
        and 0.6 < w / rooms[n]["width"] < 1.6
        and 0.6 < h / rooms[n]["depth"] < 1.6
    }
    if not active:
        return {"note": "Raummaße und Kartenausrichtung prüfen"}
    current = next((n for n in active if links[n]["id"] == view.get("current")), None)

    def project(x, y, only=None):
        x, y = geometry.rotate(x, y, fit["angle"])
        x, y, _, _ = geometry.turn((x, y, 0, 0), q)
        candidates = []
        for n in active:
            if only and n != only:
                continue
            a, b, w, h = axes[n]
            if a - 1 <= x <= a + w + 1 and b - 1 <= y <= b + h + 1:
                r = rooms[n]
                candidates.append(
                    [
                        round(r["x"] + r["width"] * max(0, min(1, (x - a) / w)), 1),
                        round(r["y"] + r["depth"] * max(0, min(1, (y - b) / h)), 1),
                        n,
                    ]
                )
        if len(candidates) == 1:
            return candidates[0]

    result = {
        "paths": [],
        "position": None,
        "turn": q,
        "note": "Aus Valetudo-Karte geschätzt",
    }
    remaining = 4000
    for entity in view["map"]["entities"]:
        pts = entity["points"]
        if entity["kind"] == "robot_position" and current:
            result["position"] = project(pts[0], pts[1], current)
        if entity["kind"] != "path" or not remaining:
            continue
        stroke = None
        for j in range(0, min(len(pts), remaining * 2), 2):
            remaining -= 1
            point = project(pts[j], pts[j + 1])
            if not point:
                stroke = None
                continue
            if (
                not stroke
                or stroke[-1][2] != point[2]
                or math.dist(stroke[-1][:2], point[:2]) > 100
            ):
                stroke = []
                result["paths"].append(stroke)
            stroke.append(point)
    result["paths"] = [v for v in result["paths"] if len(v) > 1]
    if not result["position"]:
        result["note"] = "Keine Position in einem zugeordneten Raum"
    return result


async def light_sample(adapter, row):
    try:
        # Capture uses the installed WLED read path and already validates the segments.
        try:
            live = await adapter.inspect(row, True)
        except FAIL:
            live = await adapter.inspect(row)
        view = live["view"]
        if live.get("busy"):
            return None
        if not view["on"]:
            return {"brightness": 0, "rgb": [0, 0, 0]}
        zones = live.get("scene", {}).get("zones", [])
        if not zones:
            return {"brightness": lights.percent(view["bri"]), "rgb": None}
        weight = sum(z["stop"] - z["start"] for z in zones)
        rgb = []
        for i, k in enumerate((1, 0.81, 0.56)):
            rgb.append(
                round(
                    sum(
                        min(255, z["col"][0][i] + k * z["col"][0][3])
                        * (z["stop"] - z["start"])
                        for z in zones
                    )
                    / weight
                )
            )
        return {
            "brightness": lights.percent(view["bri"]),
            "rgb": rgb,
            "effect": any(z["fx"] for z in zones),
        }
    except FAIL:
        return None


async def live(d, p, s, params):
    h = d.house
    h.verify_session(p, s, 1)
    if params.get("project") != p:
        raise ValueError()
    epoch = d.policy.view(p)["epoch"]
    rooms, devices = h.sources(p)
    basis = fingerprint(rooms)
    if params["apartment"] == "geometry":
        scene = h.items(p, "apartment").get("scene")
        return {
            "project": p,
            "basis": basis,
            "scene": scene if scene and scene["basis"] == basis else None,
            "outdated": bool(scene and scene["basis"] != basis),
        }
    if params["apartment"] != "live":
        raise ValueError()

    async def robot(row):
        try:
            view = await d.vacuum.inspect(p, s, row["device"])
            return await asyncio.to_thread(
                trace, view, rooms, params.get("turn", "auto")
            )
        except FAIL:
            return {"note": "Aktuelle Karte und Raumzuordnung prüfen"}

    linked = (
        {
            key(r): r
            for r in d.wled.rows(p)
            if key(r) in devices
            and devices[key(r)]["room"] in rooms
            and d.wled.level(p, r) >= 1
        }
        if params.get("lights") == "1"
        else {}
    )
    allowed = (
        {r["device"]: r for r in d.vacuum.rows(p) if d.vacuum.level(p, r)}
        if d.vacuum.level(p)
        else {}
    )
    tasks = {}
    requested = params.get("robot")
    if requested in allowed:
        tasks["robot"] = asyncio.create_task(robot(allowed[requested]))
    limit = asyncio.Semaphore(4)

    async def read(r):
        async with limit:
            if d.wled.level(p, r) < 1 or r["device"] in d.wled.pending:
                return None
            return await light_sample(d.wled, r)

    for ident, r in linked.items():
        tasks[ident] = asyncio.create_task(read(r))
    readings = {}
    if tasks:
        try:
            done, _ = await asyncio.wait(tasks.values(), timeout=3.5)
            readings = {
                k: t.result()
                for k, t in tasks.items()
                if t in done and not t.cancelled()
            }
        finally:
            for task in tasks.values():
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)
    h.verify_session(p, s, 1)
    if d.policy.view(p)["epoch"] != epoch:
        raise ValueError()
    current, devices = h.sources(p) if tasks else (rooms, devices)
    if fingerprint(current) != basis:
        raise ValueError()
    rows = positioned(d, p, current, devices)
    active_lamps = {key(r): r for r in d.wled.rows(p)} if linked else {}
    for row in rows:
        k = row["id"]
        if (
            k in linked
            and d.wled.level(p, linked[k])
            and active_lamps.get(k) == linked[k]
        ):
            row["light"] = readings.get(k)
    sensors = {}
    if h.level(p) >= 3:
        for name in rooms:
            entry = {}
            for metric in ("temperature", "humidity"):
                values = [
                    v["values"][metric]
                    for v in devices.values()
                    if v["room"] == name
                    and v["online"] is True
                    and v["level"] >= 3
                    and metric in v["values"]
                ]
                if values:
                    entry[metric] = round(sum(values) / len(values), 1)
            for device in devices.values():
                if (
                    device["kind"] == "presence"
                    and device["room"] == name
                    and device["level"] >= 3
                ):
                    entry["presence"] = device["values"].get("presence")
            sensors[name] = entry
    robots = (
        [r["device"] for r in d.vacuum.rows(p) if d.vacuum.level(p, r)]
        if d.vacuum.level(p)
        else []
    )
    trail = (
        readings.get("robot")
        if requested in robots and allowed.get(requested) == d.vacuum.get(p, requested)
        else None
    )
    return {
        "project": p,
        "level": h.level(p),
        "basis": basis,
        "devices": rows,
        "sensors": sensors,
        "robots": robots,
        "trail": trail,
    }
