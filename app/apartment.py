"""Read-only, project-scoped apartment projections. No hardware commands or history."""

import asyncio
import math
import re

from . import plan_models
from .automation import catalog
from .automation.engine import FAIL, key
from .discovery.lan import key as make_id
from .nodes import catalog as c
from .nodes import twin
from .valetudo import geometry
from .wled import protocol as lights

fingerprint = plan_models.fingerprint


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


def layout_sources(house, p, s):
    """Keep the editor independent of sensor readings and live device access."""
    if not house.can_configure(p, s):
        raise ValueError()
    rooms, lights = catalog.inventory(house, p, manual=True, session=s)
    _, existing = house.sources(p)
    rows = {k: row for k, row in existing.items() if row["level"] >= 2}
    for row in house.d.discovery.state(p, setup=s)["devices"]:
        if row["saved"]:
            room = catalog.room_match(row["room"], row["name"], rooms)
            rows[row["id"]] = dict(row, room=room, proof=c.digest([row["id"], row["kind"], room]))
    rows.update(lights)
    devices = {
        k: dict(id=k, kind=r["kind"], name=r["name"], room=r["room"], proof=r["proof"],
                level=0, online=None, measurementChannel=r.get("measurementChannel", False))
        for k, r in rows.items() if r["kind"] not in ("esp", "presence", "vacuum")
    }
    return rooms, devices


def prepare_position(house, p, data, rooms, devices, *, setup=False):
    c.fields(data, ("id", "room", "x", "y", "z", "angle", "size", "remove"))
    ident = data["id"]
    row = devices[ident]
    if row.get("measurementChannel") and not data.get("remove"):
        raise ValueError()
    if ident in plan_models.active(house, p, rooms, devices):
        raise ValueError()
    room = rooms[data["room"]]
    if (
        row["room"] != room["name"]
        or not setup and row["level"] < 2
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
    twins = plan_models.active(d.house, p, rooms, devices)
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
        # A monitored channel is a rules source, not a second movable appliance.
        # Keep any existing explicit placement visible until its owner removes it.
        if row.get("measurementChannel") and ident not in manual and ident not in twins:
            continue
        ref = twins.get(ident)
        name = ref["room"] if ref else row["room"]
        if name not in rooms or row["kind"] == "presence":
            continue
        item = {k: row[k] for k in ("id", "name", "kind", "room", "level", "online")}
        if row.get("measurementChannel"):
            item["name"] += " · Messkanal"
        if ref:
            item.update(
                room=name,
                pose=ref["pose"],
                piece=ref["piece"],
                scene=ref["scene"],
                dimensions=ref["dimensions"],
            )
            out.append(item)
            continue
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
            return {"on": False, "brightness": 0, "rgb": [0, 0, 0]}
        # A WLED level of 1 is still on, even though it rounds to zero percent.
        brightness = lights.percent(view["bri"])
        if view["bri"] and not brightness:
            brightness = round(view["bri"] * 100 / 255, 1)
        sample = {"on": True, "brightness": brightness}
        zones = live.get("scene", {}).get("zones", [])
        if not zones:
            return {**sample, "rgb": None}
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
            **sample,
            "rgb": rgb,
            "effect": any(z["fx"] for z in zones),
        }
    except FAIL:
        return None


async def live(d, p, s, params):
    h = d.house
    if params.get("project") != p:
        raise ValueError()
    if params["apartment"] == "layout":
        rooms, devices = layout_sources(h, p, s)
        return dict(project=p, basis=fingerprint(rooms), level=0, layout=True,
                    devices=positioned(d, p, rooms, devices), robots=[], sensors={}, trail=None)
    drawing = params["apartment"] == "geometry" and h.can_configure(p, s)
    h.verify_session(p, s, 1, manual=drawing)
    epoch = d.policy.view(p)["epoch"]
    rooms, devices = (d.nodes.rooms(p), {}) if drawing else h.sources(p)
    basis = fingerprint(rooms)
    if params["apartment"] in ("models", "part"):
        return plan_models.options(h, p, rooms, devices, params)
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
            result = await asyncio.to_thread(
                trace, view, rooms, params.get("turn", "auto")
            )
            battery = view.get("battery")
            if type(battery) is int and 0 <= battery <= 100:
                result["battery"] = battery
            return result
        except FAIL:
            return {"note": "Aktuelle Karte und Raumzuordnung prüfen"}

    placed = (
        plan_models.active(h, p, rooms, devices) if params.get("lights") == "1" else {}
    )
    linked = (
        {
            key(r): r
            for r in d.wled.rows(p)
            if key(r) in devices
            and (devices[key(r)]["room"] in rooms or key(r) in placed)
            and d.wled.level(p, r, session=s) >= 1
        }
        if params.get("lights") == "1"
        else {}
    )
    allowed = (
        {r["device"]: r for r in d.vacuum.rows(p) if d.vacuum.level(p, r, session=s)}
        if d.vacuum.level(p, session=s)
        else {}
    )
    tasks = {}
    requested = params.get("robot")
    if requested in allowed:
        tasks["robot"] = asyncio.create_task(robot(allowed[requested]))
    limit = asyncio.Semaphore(4)

    async def read(r):
        async with limit:
            if d.wled.level(p, r, session=s) < 1 or r["device"] in d.wled.pending:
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
    power = d.shelly.summaries(p) | d.tuya.summaries(p)
    for row in rows:
        k = row["id"]
        if row["kind"] in ("tuya","shelly") and k in power:
            row["reading"] = power[k]
        if (
            k in linked
            and d.wled.level(p, linked[k], session=s)
            and active_lamps.get(k) == linked[k]
        ):
            row["light"] = readings.get(k)
    # Keep manual placement separate from measurements. Add layout-only
    # targets after the authorized reads and recheck the selected tab.
    if d.device_admin(p, s) and h.can_configure(p, s):
        floor, editable = layout_sources(h, p, s)
        if fingerprint(floor) != basis:
            raise ValueError()
        known = {row["id"] for row in rows}
        for row in rows:
            if row["id"] in editable:
                row["canPlace"] = True
        rows.extend(dict(row, canPlace=True) for row in positioned(d, p, floor, editable)
                    if row["id"] not in known)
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
        [r["device"] for r in d.vacuum.rows(p) if d.vacuum.level(p, r, session=s)]
        if d.vacuum.level(p, session=s)
        else []
    )
    trail = (
        readings.get("robot")
        if requested in robots and allowed.get(requested) == d.vacuum.get(p, requested)
        else None
    )
    if trail and trail.get("position"):
        ident = make_id("vacuum", requested)
        trail["id"] = ident
        for row in rows:
            if row["id"] == ident and "piece" in row:
                x, y, name = trail["position"]
                if name in current:
                    row["room"] = name
                    row["pose"].update(
                        x=x - current[name]["x"], y=y - current[name]["y"], z=0
                    )
                    row["moving"] = True
    return {
        "project": p,
        "level": h.level(p),
        "basis": basis,
        "devices": rows,
        "sensors": sensors,
        "robots": robots,
        "trail": trail,
    }
