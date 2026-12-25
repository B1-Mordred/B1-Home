"""Local Sweet Home 3D Home.xml writer. The archive never references external assets."""

import itertools
from collections import defaultdict
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from ..nodes import catalog as c
from ..nodes import twin


def corners(r, x=0, y=0):
    left, top = x + r["x"], y + r["y"]
    right, bottom = left + r["width"], top + r["depth"]
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


def walls(rooms):
    """Split at T junctions. Emit shared boundaries once, subtract explicit flush door spans."""
    lines = defaultdict(list)
    openings = defaultdict(list)
    for r in rooms:
        (x, y), (right, _), (_, bottom), _ = corners(r)
        for vertical, axis, start, end in (
            (False, y, x, right),
            (False, bottom, x, right),
            (True, x, y, bottom),
            (True, right, y, bottom),
        ):
            key = (vertical, axis)
            lines[key].append((start, end))
            for obj in r["objects"]:
                if obj["kind"] != "door":
                    continue
                (a, b), _, (u, v), _ = corners(obj, x, y)
                if vertical and axis in (a, u) and v - b > u - a:
                    openings[key].append((b, v))
                if not vertical and axis in (b, v) and u - a >= v - b:
                    openings[key].append((a, u))
    for (vertical, axis), spans in sorted(lines.items()):
        cuts = openings[vertical, axis]
        coords = sorted({n for pair in spans + cuts for n in pair})
        for a, b in itertools.pairwise(coords):
            if any(lo <= a and hi >= b for lo, hi in spans) and not any(
                lo <= a and hi >= b for lo, hi in cuts
            ):
                yield (axis, a, axis, b) if vertical else (a, axis, b, axis)


def points(elem, coords):
    for x, y in coords:
        ET.SubElement(elem, "point", x=str(x), y=str(y))


def build(floor, height=250, thickness=10):
    c.integer(height, 180, 600)
    c.integer(thickness, 1, 80)
    if not floor or len(floor) > 32:
        raise ValueError()
    rooms = [twin.room(floor[key]) for key in sorted(floor)]
    root = ET.Element("home", name="B1", wallHeight=str(height))
    ET.SubElement(root, "property", name="B1.wallModel", value="centerlines-cm")
    for idx, (x, y, a, b) in enumerate(walls(rooms)):
        ET.SubElement(
            root,
            "wall",
            id=f"wall-{idx}",
            xStart=str(x),
            yStart=str(y),
            xEnd=str(a),
            yEnd=str(b),
            thickness=str(thickness),
            height=str(height),
        )
    objects = []
    for idx, r in enumerate(rooms):
        area = ET.SubElement(
            root, "room", id=f"room-{idx}", name=r["name"], areaVisible="true", floorVisible="true"
        )
        points(area, corners(r))
        for obj in r["objects"]:
            objects.append((obj, corners(obj, r["x"], r["y"])))
    for idx, (obj, coords) in enumerate(objects):
        outline = ET.SubElement(root, "polyline", id=f"outline-{idx}", closedPath="true", thickness="1.5")
        points(outline, coords)
    for i, r in enumerate(rooms):
        p = corners(r)
        for axis in (0, 1):
            x, y = p[0]
            a, b = p[1 if not axis else 3]
            ET.SubElement(
                root,
                "dimensionLine",
                id=f"dim-{i}-{axis}",
                xStart=str(x),
                yStart=str(y),
                xEnd=str(a),
                yEnd=str(b),
                offset="20" if not axis else "-20",
            )
    for idx, (obj, coords) in enumerate(objects):
        (x, y), _, (a, b), _ = coords
        label = ET.SubElement(root, "label", id=f"label-{idx}", x=str((x + a) / 2), y=str((y + b) / 2))
        ET.SubElement(label, "text").text = obj["name"]
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(
            ZipInfo("Home.xml"),
            ET.tostring(root, encoding="utf-8", xml_declaration=True),
            compress_type=ZIP_DEFLATED,
        )
    return data.getvalue()
