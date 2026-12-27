"""Finite, absolute WLED commands. No arbitrary JSON, scripts or mutable preset calls."""

import re

from ..nodes.catalog import digest, fields, flag, integer

COLORS = {
    "warmweiß": [0, 0, 0, 255],
    "weiß": [255, 255, 255, 0],
    "rot": [255, 0, 0, 0],
    "grün": [0, 255, 0, 0],
    "blau": [0, 0, 255, 0],
    "gelb": [255, 180, 0, 0],
    "orange": [255, 72, 0, 0],
    "türkis": [0, 225, 180, 0],
    "violett": [140, 0, 230, 0],
    "rosa": [255, 55, 120, 0],
    "aus": [0, 0, 0, 0],
}
EFFECTS = {0: "Dauerlicht", 28: "Lauflicht"}
MAX_SEGMENTS = 32


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", value):
        raise ValueError()
    return value


def name(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[a-zäöüß][a-zäöüß0-9]*(?: [a-zäöüß0-9]+){0,4}", value)
        or len(value) > 40
    ):
        raise ValueError()
    return value


def color(value):
    if isinstance(value, str):
        return COLORS[value].copy()
    if not isinstance(value, list) or len(value) not in (3, 4):
        raise ValueError()
    return [integer(v, 0, 255) for v in value] + [0] * (4 - len(value))


def identity(info):
    leds = info["leds"]
    mac = info["mac"]
    if isinstance(mac, str):
        mac = mac.lower()
    if (
        not isinstance(mac, str)
        or not re.fullmatch("[a-f0-9]{12}", mac)
        or mac == "0" * 12
    ):
        raise ValueError()
    lc = integer(leds["lc"], 0, 255) if "lc" in leds else 1 + 2 * flag(leds["rgbw"])
    if not lc & 3 or "matrix" in leds:
        raise ValueError()
    return {
        "mac": mac,
        "pixels": integer(leds["count"], 1, 65535),
        "rgb": bool(lc & 1),
        "white": bool(lc & 2),
        "slots": integer(leds["maxseg"], 1, 255),
        "effects": integer(info["fxcount"], 1, 65535),
    }


def status(state):
    segments = state["seg"]
    if not isinstance(segments, list) or not 1 <= len(segments) <= 255:
        raise ValueError()
    ids = [integer(seg["id"], 0, 254) for seg in segments]
    if len(set(ids)) != len(ids):
        raise ValueError()
    return {
        "on": flag(state["on"]),
        "bri": integer(state["bri"], 0, 255),
        "ids": ids,
        "stamp": digest(state),
        "preset": integer(state.get("ps", -1), -1, 255),
    }


def percent(bri):
    return round(bri * 100 / 255)


def zone(
    start,
    stop,
    primary,
    fx=0,
    reverse=False,
    speed=115,
    intensity=110,
    background="aus",
):
    return {
        "start": start,
        "stop": stop,
        "col": [color(primary), color(background), color("aus")],
        "fx": fx,
        "rev": reverse,
        "sx": speed,
        "ix": intensity,
    }


def scene(raw, board, maximum):
    """Normalize once in the desk and again at the isolated network boundary."""
    fields(raw, ("brightness", "zones"))
    brightness = integer(raw["brightness"], 1, integer(maximum, 1, 100))
    zones = raw["zones"]
    if not isinstance(zones, list) or not 1 <= len(zones) <= min(
        MAX_SEGMENTS, board["slots"]
    ):
        raise ValueError()
    result = []
    cursor = 0
    for z in zones:
        fields(z, ("start", "stop", "col", "fx", "rev", "sx", "ix"))
        stop = integer(z["stop"], cursor + 1, board["pixels"])
        if integer(z["start"], 0, board["pixels"] - 1) != cursor:
            raise ValueError()
        fx = integer(z["fx"], 0, board["effects"] - 1)
        if fx not in EFFECTS or not isinstance(z["col"], list) or len(z["col"]) != 3:
            raise ValueError()
        cols = [color(x) for x in z["col"]]
        if any(
            (v[3] and not board["white"]) or (any(v[:3]) and not board["rgb"])
            for v in cols
        ):
            raise ValueError()
        result.append(
            {
                "start": cursor,
                "stop": stop,
                "col": cols,
                "fx": fx,
                "rev": flag(z["rev"]),
                "sx": integer(z["sx"], 0, 255),
                "ix": integer(z["ix"], 0, 255),
            }
        )
        cursor = stop
    if cursor != board["pixels"]:
        raise ValueError()
    return {"brightness": brightness, "zones": result}


def design(row, cmd):
    """Commands always describe the entire strip; an uncovered range is explicitly dark."""
    op = cmd["op"]
    board = row["board"]
    limit = row["maximum"]
    count = board["pixels"]
    if op == "scene":
        fields(cmd, ("op", "name", "brightness"))
        data = dict(row["scenes"][name(cmd["name"])])
        if "brightness" in cmd:
            data["brightness"] = cmd["brightness"]
        return scene(data, board, limit)
    if op == "dim":
        fields(cmd, ("op", "brightness"))
        return {"brightness": integer(cmd["brightness"], 1, limit)}
    if op == "zones":
        fields(cmd, ("op", "brightness", "zones"))
        return scene(
            {"brightness": cmd["brightness"], "zones": cmd["zones"]}, board, limit
        )
    if op not in ("solid", "chase", "split"):
        raise ValueError()
    fields(
        cmd,
        (
            "op",
            "brightness",
            "color",
            "start",
            "stop",
            "reverse",
            "speed",
            "intensity",
            "second",
            "cut",
        ),
    )
    first = cmd.get("color", "warmweiß" if board["white"] else "weiß")
    if op == "split":
        cut = integer(cmd.get("cut", count // 2), 1, count - 1)
        zones = [zone(0, cut, first), zone(cut, count, cmd["second"])]
    else:
        start = integer(cmd.get("start", 0), 0, count - 1)
        stop = integer(cmd.get("stop", count), start + 1, count)
        zones = [zone(0, start, "aus")] if start else []
        zones.append(
            zone(
                start,
                stop,
                first,
                28 if op == "chase" else 0,
                cmd.get("reverse", False),
                cmd.get("speed", 115),
                cmd.get("intensity", 110),
            )
        )
        if stop < count:
            zones.append(zone(stop, count, "aus"))
    return scene(
        {"brightness": cmd.get("brightness", min(30, limit)), "zones": zones},
        board,
        limit,
    )


def snapshot(state, board, maximum):
    """Import only bounded light values from the currently displayed WLED preset."""
    rows = state["seg"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SEGMENTS:
        raise ValueError()
    zones = []
    for r in sorted(rows, key=lambda s: s["start"]):
        if (
            r.get("grp", 1) != 1
            or r.get("spc", 0)
            or r.get("frz")
            or r.get("mi")
            or r.get("pal", 0)
            or r.get("of", 0)
            or r.get("startY", 0)
            or r.get("stopY", 1) != 1
        ):
            raise ValueError()
        colors = r["col"]
        if not isinstance(colors, list) or not 1 <= len(colors) <= 3:
            raise ValueError()
        # Bake per-segment brightness into the colors, preserving a single global ceiling.
        scale = integer(r.get("bri", 255), 0, 255) if flag(r.get("on", True)) else 0
        cols = [[round(v * scale / 255) for v in color(c)] for c in colors]
        zones.append(
            {
                "start": r["start"],
                "stop": r["stop"],
                "col": cols + [[0, 0, 0, 0]] * (3 - len(cols)),
                "fx": r["fx"],
                "rev": r.get("rev", False),
                "sx": r.get("sx", 115),
                "ix": r.get("ix", 110),
            }
        )
    return scene(
        {"brightness": max(1, percent(state["bri"])), "zones": zones}, board, maximum
    )


def wire(board, view, request, maximum):
    fields(request, ("brightness", "zones"))
    value = integer(request["brightness"], 1, integer(maximum, 1, 100))
    payload = {
        "on": True,
        "bri": max(1, value * 255 // 100),
        "tt": 0,
        "udpn": {"nn": True},
    }
    if "zones" in request:
        zones = scene(request, board, maximum)["zones"]
        payload["seg"] = [
            dict(
                z,
                id=i,
                on=True,
                bri=255,
                pal=0,
                grp=1,
                spc=0,
                of=0,
                mi=False,
                frz=False,
            )
            for i, z in enumerate(zones)
        ]
        payload["seg"].extend(
            {"id": i, "stop": 0} for i in view["ids"] if i >= len(zones)
        )
    return payload


def matches(payload, state):
    view = status(state)
    if state.get("error") or view["on"] != payload["on"]:
        return False
    if not view["on"]:
        return True
    if view["bri"] != payload["bri"]:
        return False
    if "seg" not in payload:
        return True
    expected = [s for s in payload["seg"] if s["stop"]]
    actual = {s["id"]: s for s in state["seg"]}
    if set(actual) != set(range(len(expected))):
        return False
    for z in expected:
        s = actual[z["id"]]
        if (
            any(s.get(k) != z[k] for k in ("start", "stop", "fx", "on"))
            or s.get("bri", 255) != 255
        ):
            return False
        if s.get("frz") or s.get("mi") or s.get("grp", 1) != 1 or s.get("spc", 0):
            return False
        if (
            not isinstance(s["col"], list)
            or not s["col"]
            or color(s["col"][0]) != z["col"][0]
        ):
            return False
        if z["fx"] and (
            any(s.get(k) != z[k] for k in ("rev", "sx", "ix", "pal"))
            or [color(v) for v in s["col"]] != z["col"]
        ):
            return False
    return True


def describe(plan):
    parts = [str(plan["brightness"]) + " %"]
    for z in plan.get("zones", []):
        col = z["col"][0]
        label = next(
            (k for k, v in COLORS.items() if col == v),
            "RGBW " + "/".join(map(str, col)),
        )
        parts.append(
            f"{z['start']}–{z['stop'] - 1} {label}"
            + (
                " · Lauflicht " + ("rückwärts" if z["rev"] else "vorwärts")
                if z["fx"]
                else ""
            )
        )
    return " · ".join(parts)
