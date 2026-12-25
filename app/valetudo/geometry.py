"""Reduce a Valetudo v2 raster to room measurements. No poses, paths or map images are retained."""

import math
from statistics import median

import numpy as np

from ..nodes import catalog as c

SIDES = ("links", "oben", "rechts", "unten")
MAX_PIXELS = 4_000_000


class SurveyError(ValueError):
    """Only fixed messages, safe to show in the local UI."""


def rotate(x, y, angle):
    a = math.radians(angle)
    co, si = math.cos(a), math.sin(a)
    return co * x + si * y, co * y - si * x


def tilt(x, y):
    """Find the two dominant perpendicular wall directions using projection peaks."""
    if len(x) < 20:
        return 0.0
    step = max(1, len(x) // 6000)
    x, y = x[::step], y[::step]

    def score(a):
        s = 0
        for axis in rotate(x, y, a):
            bins = np.floor((axis - axis.min()) * 2).astype(int)
            counts = np.bincount(bins)
            smooth = np.convolve(counts, [1, 2, 1])
            s += int(smooth @ smooth)
        return s, -abs(a)

    coarse = max(range(-45, 45), key=score)
    return max((coarse + i / 10 for i in range(-10, 11)), key=score)


def edge(axis, other, wall, bounds, span, upper, pixel):
    """Fit the outer line only. Short clutter edges cannot overrule a long wall."""
    a, b = bounds
    extent = b if upper else a
    near = wall & (np.abs(axis - extent) <= max(2.5, min(5, (b - a) * 0.045)))
    points = axis[near]
    if len(points) < 4:
        return extent, 0.0, []
    # A two-cell voting window absorbs the staircase left by a rotated wall.
    bins = np.rint((points - extent) * 4).astype(int)
    votes = np.convolve(np.bincount(bins + 22, minlength=45), np.ones(7), mode="same")
    peak = extent + (int(votes.argmax()) - 22) / 4
    line = float(np.median(points[np.abs(points - peak) <= 0.9]))
    along = other[near & (np.abs(axis - line) <= 1.05)]
    slots = np.unique(np.floor(along - span[0]).astype(int))
    slots = slots[(slots >= 0) & (slots <= span[1] - span[0])]
    coverage = min(1.0, len(slots) / max(1.0, span[1] - span[0]))
    gaps = []
    for i in np.flatnonzero(np.diff(slots) > 1):
        width = int((slots[i + 1] - slots[i] - 1) * pixel)
        if 55 <= width <= 135 and i >= 3 and len(slots) - i >= 5:
            gaps.append([int((slots[i] + 1) * pixel), width])
    return line, round(float(coverage), 2), gaps[:4]


def measure(view, links):
    """Work in a bounded crop even for robots with a very large coordinate system."""
    geo = view.get("map")
    if not geo or not links:
        raise SurveyError("Zuerst einen B1-Raum mit einem aktuellen Kartensegment verbinden.")
    pixel = geo["pixel"]
    by_id = {s["id"]: name for name, s in links.items()}
    if len(by_id) != len(links) or len(links) > 32:
        raise SurveyError("Die Raumzuordnungen sind nicht eindeutig.")
    groups = {}
    for layer in geo["layers"]:
        if layer["kind"] == "wall":
            key = None
        elif layer["kind"] == "segment" and layer["id"] in by_id:
            key = by_id[layer["id"]]
        else:
            continue
        groups.setdefault(key, []).extend(layer["runs"])
    if any(not groups.get(k) for k in links):
        raise SurveyError("Die Karte enthält noch nicht alle zugeordneten Räume.")
    runs = np.asarray([n for run in groups.values() for n in run], dtype=np.int64).reshape(-1, 3)
    ox, oy = int(runs[:, 0].min()) - 2, int(runs[:, 1].min()) - 2
    w, h = int((runs[:, 0] + runs[:, 2]).max()) - ox + 2, int(runs[:, 1].max()) - oy + 3
    if w * h > MAX_PIXELS or max(w, h) > 6000 or runs[:, 2].sum() > 2 * MAX_PIXELS:
        raise SurveyError("Karte zu groß für die lokale Auswertung.")
    walls = np.zeros((h, w), dtype=bool)

    def draw(dst, key):
        row = groups.get(key, [])
        for i in range(0, len(row), 3):
            x, y, n = row[i : i + 3]
            dst[y - oy, x - ox : x - ox + n] = True

    draw(walls, None)
    edges = {}
    pixels = 0
    for name in sorted(links):
        row = groups[name]
        x0 = min(row[::3]) - ox - 1
        y0 = min(row[1::3]) - oy - 1
        x1 = max(x + n for x, n in zip(row[::3], row[2::3], strict=True)) - ox + 1
        y1 = max(row[1::3]) - oy + 2
        pixels += (y1 - y0) * (x1 - x0)
        if pixels > MAX_PIXELS * 3:
            raise SurveyError("Raumsegmente zu groß oder überlagert.")
        mask = np.zeros((y1 - y0, x1 - x0), dtype=bool)
        for i in range(0, len(row), 3):
            x, y, n = row[i : i + 3]
            mask[y - oy - y0, x - ox - x0 : x - ox - x0 + n] = True
        border = []
        for dy, dx in ((0, -1), (-1, 0), (0, 1), (1, 0)):
            y, x = np.nonzero(mask & ~np.roll(mask, (-dy, -dx), axis=(0, 1)))
            if len(x) > 60000:
                raise SurveyError("Zu viele unterbrochene Wandkanten.")
            x += x0
            y += y0
            border.append((x + ox + 0.5 + dx * 0.5, y + oy + 0.5 + dy * 0.5, walls[y + dy, x + dx]))
        points = tuple(np.concatenate(parts) for parts in zip(*border, strict=True))
        if len(points[0]) > 80000 or sum(len(a[0]) for a in edges.values()) + len(points[0]) > 180000:
            raise SurveyError("Karte zu stark fragmentiert.")
        edges[name] = (*points, int(mask.sum()))
    axes = [np.concatenate([a[i][a[2]] for a in edges.values()]) for i in (0, 1)]
    angle = tilt(*axes)
    result = {}
    for name, (x, y, wall, count) in edges.items():
        u, v = rotate(x, y, angle)
        bounds = [np.quantile(axis, [0.01, 0.99]) for axis in (u, v)]
        sides = []
        for i in range(4):
            k = i % 2
            sides.append(edge((u, v)[k], (v, u)[k], wall, bounds[k], bounds[1 - k], i >= 2, pixel))
        left, top, right, bottom = [float(s[0]) * pixel for s in sides]
        width, depth = right - left, bottom - top
        result[name] = {
            "box": [round(n, 1) for n in (left, top, width, depth)],
            "support": [s[1] for s in sides],
            "fill": round(min(1.0, count * pixel**2 / max(1.0, width * depth)), 3),
            "gaps": [[i, *g] for i, side in enumerate(sides) for g in side[2]],
            "floor": round(count * pixel**2 / 10000, 2),
        }
    return {"angle": angle, "pixel": pixel, "rooms": result}


def turn(box, quarter):
    x, y, w, d = box
    for _ in range(quarter % 4):
        x, y, w, d = -y - d, x, d, w
    return (x, y, w, d)


def direction(boxes, rooms):
    """Choose cardinal orientation by dimensions and relative centres, independent of translation."""
    votes = []
    for q in range(4):
        offsets = []
        cost = 0
        for name, box in boxes.items():
            room = rooms[name]
            x, y, w, d = turn(box, q)
            # Preserve the aspect signal even when the draft overestimates both lengths.
            cost += math.hypot(w - room["width"], d - room["depth"])
            offsets.append(
                (room["x"] + room["width"] / 2 - x - w / 2, room["y"] + room["depth"] / 2 - y - d / 2)
            )
        for axis in zip(*offsets, strict=True):
            mid = median(axis)
            cost += sum(abs(n - mid) for n in axis)
        votes.append((cost, q))
    votes.sort()
    best, q = votes[0]
    # A 180° tie leaves both lengths intact. A 90° tie can silently swap them.
    tied = [k for cost, k in votes[1:] if cost - best < 10 * len(rooms)]
    return q, bool(tied), any((k - q) % 2 for k in tied)


def calibrate(refs, boxes, eligible):
    if not isinstance(refs, list) or len(refs) not in (0, 2, 3):
        raise SurveyError("Für die Kalibrierung zwei oder drei verschiedene Referenzstrecken eingeben.")
    if not refs:
        return 1.0, []
    seen = set()
    pairs = []
    for ref in refs:
        c.fields(ref, ("name", "axis", "cm"))
        name, axis = ref["name"], ref["axis"]
        cm = c.integer(ref["cm"], 50, 3000)
        if (name, axis) in seen or name not in boxes or axis not in ("width", "depth"):
            raise SurveyError("Jede Referenz muss eine eigene Raumseite bezeichnen.")
        seen.add((name, axis))
        if (name, axis) not in eligible:
            raise SurveyError("Nur durch zwei Fahrten bestätigte Raummaße als Referenz verwenden.")
        pairs.append((boxes[name][2 if axis == "width" else 3], cm))
    ratios = [cm / span for span, cm in pairs]
    scale = median(ratios)
    if min(ratios) < 0.85 or max(ratios) > 1.15 or max(ratios) - min(ratios) > 0.04:
        raise SurveyError(
            "Referenzmaße widersprechen sich oder weichen zu stark ab. Ausrichtung und Maße prüfen."
        )
    return scale, [round(measured * scale - real, 1) for measured, real in pairs]


def openings(samples, quarter, scale, pixel):
    confirmed = []
    if len(samples) < 2:
        return confirmed
    for side, pos, width in samples[-1]["gaps"]:
        if sum(
            any(
                s == side and abs(pos - p) <= 2 * pixel and abs(width - w) <= 2 * pixel
                for s, p, w in item["gaps"]
            )
            for item in samples
        ) >= max(2, math.ceil(0.66 * len(samples))):
            confirmed.append({"side": SIDES[(side + quarter) % 4], "width": round(width * scale)})
    return confirmed


def align(item, quarter):
    """Normalise an axis swap at the +/-45° boundary, including the wall evidence."""
    if not quarter:
        return item
    w, d = item["box"][2:]
    gaps = []
    for side, pos, width in item["gaps"]:
        next_side = (side + quarter) % 4
        if (1 - side % 2 + quarter) % 4 >= 2:
            pos = round((w if side % 2 else d) - pos - width)
        gaps.append([next_side, pos, width])
    return dict(
        item,
        box=turn(item["box"], quarter),
        support=[item["support"][(i - quarter) % 4] for i in range(4)],
        gaps=gaps,
    )


def trend(history, readings, row, q, pixel):
    """Require two consistent earlier and two consistent recent observations."""
    if len(history) < 4:
        return None, None
    limit = max(10, 2 * pixel)
    diffs = []
    for axis, k in enumerate(("width", "depth")):
        i = (axis - q) % 2
        before = [
            t[k]
            for t, s in zip(history[:-2][:3], readings[:-2][:3], strict=True)
            if s["fill"] >= 0.68 and min(s["support"][i::2]) >= 0.25
        ]
        after = [t[k] for t in history[-2:]]
        if (
            len(before) < 2
            or max(before) - min(before) > limit
            or max(after) - min(after) > limit
            or k in row["reasons"]
            or any(s["fill"] < 0.68 or min(s["support"][i::2]) < 0.25 for s in readings[-2:])
        ):
            diffs.append(0)
        else:
            diffs.append(round(median(after) - median(before)))
    sizes = diffs if max(map(abs, diffs)) >= max(15, 3 * pixel) else None
    a, b, c1, d = [t["floor"] for t in history[:2] + history[-2:]]
    delta = round((c1 + d - a - b) / 2, 2)
    threshold = max(0.5, (a + b) * 0.05)
    floor = delta if abs(delta) >= threshold and max(abs(a - b), abs(c1 - d)) <= threshold / 2 else None
    return sizes, floor


def compare(samples, rooms, params):
    """A rolling, robust estimate. Only distinct completed passes count as corroboration."""
    c.fields(params, ("orientation", "anchor", "position", "refs"))
    orient = params.get("orientation", "auto")
    pos = c.flag(params.get("position", False))
    anchor = params.get("anchor") or min(rooms)
    if anchor not in rooms or not samples:
        raise SurveyError("Zuordnungen und Basisraum prüfen.")
    runs = [s for s in samples if s.get("run")]
    used = runs or samples[-1:]
    latest = used[-1]
    pixel = latest["pixel"]
    # A change in dominant direction across +/-45 degrees must not exchange width and depth.
    base = latest["angle"]
    readings = {name: [s for s in used if name in s["rooms"]] for name in rooms}
    missing = sorted(k for k, v in readings.items() if not v)
    if pos and anchor in missing:
        raise SurveyError("Für die Lage zuerst den Basisraum mit vermessen.")
    aligned = {}
    samples_by_room = {}
    for name, seen in readings.items():
        if not seen:
            continue
        samples_by_room[name] = [align(s["rooms"][name], round((s["angle"] - base) / 90)) for s in seen]
        aligned[name] = [item["box"] for item in samples_by_room[name]]
    if not aligned:
        raise SurveyError("Keine zugeordneten Räume befahren.")
    if anchor not in aligned:
        anchor = min(aligned)
    raw = {name: [median(a) for a in zip(*values[-3:], strict=True)] for name, values in aligned.items()}
    q, ambiguous, swapped = direction(raw, {name: rooms[name] for name in raw})
    if orient != "auto":
        q = c.integer(orient, 0, 3)
        ambiguous = swapped = False
    boxes = {k: turn(b, q) for k, b in raw.items()}
    rows = {}
    eligible = set()
    for name in sorted(aligned):
        window = samples_by_room[name][-3:]
        series = [turn(b, q) for b in aligned[name]]
        box = list(boxes[name])
        warnings = []
        reasons = {}
        votes = {}
        support = window[-1]["support"]
        for axis, key in enumerate(("width", "depth")):
            # A door or a sofa may obscure one axis. Retain the previous size on that axis only.
            i = (axis - q) % 2

            def reliable(item, side=i):
                return min(item["support"][side::2]) >= 0.25 and item["fill"] >= 0.68

            agree = [
                b[axis + 2]
                for b, s in zip(series[-3:], window, strict=True)
                if abs(b[axis + 2] - series[-1][axis + 2]) <= max(10, 2 * pixel) and reliable(s)
            ]
            votes[key] = len(agree) if runs else 0
            if len(agree) >= 2 and reliable(window[-1]):
                box[axis + 2] = median(agree)
            if not reliable(window[-1]):
                reasons[key] = "Wand verdeckt oder Fläche unregelmäßig"
            elif not 80 <= box[axis + 2] <= 3000:
                reasons[key] = "außerhalb des Grundrissbereichs"
            else:
                if not runs or len(window) < 2:
                    reasons[key] = "zwei Fahrten erforderlich"
                elif len(agree) < 2:
                    reasons[key] = "Messungen uneinheitlich"
                else:
                    eligible.add((name, key))
        boxes[name] = box
        if swapped and (abs(box[2] - box[3]) >= pixel or reasons):
            warnings.append("Breite und Tiefe mehrdeutig. Drehung festlegen")
        elif pos and ambiguous:
            warnings.append("Drehung für die Lage festlegen")
        if pos and reasons:
            warnings.append("Lage benötigt zwei bestätigte Achsen")
        if pos and name != anchor:
            offsets = []
            for s in used[-3:]:
                if not {anchor, name}.issubset(s["rooms"]):
                    continue
                a, b = [
                    turn(s["rooms"][k]["box"], q + round((s["angle"] - base) / 90)) for k in (anchor, name)
                ]
                offsets.append((b[0] - a[0], b[1] - a[1]))
            if len(offsets) < 2 or max(abs(b[i] - offsets[-1][i]) for b in offsets for i in (0, 1)) > max(
                15, 3 * pixel
            ):
                warnings.append("Lage benötigt zwei übereinstimmende Fahrten mit Basisraum")
            else:
                box[:2] = [boxes[anchor][i] + median(t[i] for t in offsets) for i in (0, 1)]
        rows[name] = {
            "name": name,
            "warnings": warnings,
            "support": round(min(support) * 100),
            "fill": round(window[-1]["fill"] * 100),
            "votes": votes,
            "reasons": reasons,
        }
    scale, residuals = calibrate(params.get("refs", []), boxes, eligible)
    dx = rooms[anchor]["x"] - boxes[anchor][0] * scale
    dy = rooms[anchor]["y"] - boxes[anchor][1] * scale
    for name, row in rows.items():
        x, y, w, d = boxes[name]
        old = {k: rooms[name][k] for k in ("x", "y", "width", "depth")}
        nx, ny = round(dx + x * scale), round(dy + y * scale)
        if pos:
            # Round shared world edges once to avoid artificial gaps when scaling.
            width, depth = round(dx + (x + w) * scale) - nx, round(dy + (y + d) * scale) - ny
        else:
            width, depth = round(w * scale), round(d * scale)
        new = {"x": nx if pos else old["x"], "y": ny if pos else old["y"], "width": width, "depth": depth}
        for key in row["reasons"]:
            new[key] = old[key]
        if len(row["reasons"]) == 2:
            row["warnings"].append("Kein bestätigtes Maß")
        if pos and rows[anchor]["warnings"] and name != anchor:
            row["warnings"].append("Basisraum prüfen")
        series = [turn(b, q) for b in aligned[name]]
        history = [
            {
                "stamp": s["stamp"],
                "width": round(b[2] * scale),
                "depth": round(b[3] * scale),
                "floor": round(s["rooms"][name]["floor"] * scale**2, 2),
            }
            for s, b in zip(readings[name], series, strict=True)
        ]
        change, floor_change = trend(history, samples_by_room[name], row, q, pixel)
        row.update(
            old=old,
            new=new,
            history=history,
            change=change,
            raw=[round(w, 1), round(d, 1)],
            delta={k: new[k] - old[k] for k in new},
            area=round(new["width"] * new["depth"] / 10000, 2),
            measured=[width, depth],
            floor=history[-1]["floor"],
            floorChange=floor_change,
            gaps=openings(samples_by_room[name][-3:], q, scale, pixel),
        )
    return {
        "rows": list(rows.values()),
        "missing": missing,
        "passes": len(runs),
        "angle": base,
        "quarter": q,
        "ambiguous": ambiguous,
        "scale": round(scale, 6),
        "residuals": residuals,
        "pixel": pixel,
        "anchor": anchor,
        "position": pos,
    }
