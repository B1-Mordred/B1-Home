"""Owner-only import of geometry into an existing apartment. No network or extraction."""

import argparse
import base64
import hashlib
import io
import json
import math
import sqlite3
import struct
import sys
import zipfile
import zlib
from contextlib import closing
from pathlib import Path, PurePosixPath

from defusedxml import ElementTree

from . import authority, memory, storage
from .apartment import fingerprint
from .nodes import catalog as c

MAX = 64 * 1024**2


def check(ok, message="Ungültige Geometrie"):
    if not ok:
        raise ValueError(message)


def numbers(values, size):
    row = tuple(map(float, values))
    check(len(row) == size and all(math.isfinite(x) and abs(x) < 1e7 for x in row))
    return row


def xml_numbers(item, names):
    return numbers([item.get(k, 0) for k in names.split()], len(names.split()))


def materials(z, name):
    """Only numeric Kd coefficients in sibling material files, never follow references."""
    result = {}
    parent = PurePosixPath(name).parent
    if str(parent) == ".":
        return result
    for sibling in z.namelist():
        path = PurePosixPath(sibling)
        if path.parent != parent or path.suffix.lower() != ".mtl":
            continue
        key = None
        for line in z.read(sibling).decode("utf8", "replace").splitlines():
            tokens = line.partition("#")[0].split()
            if tokens[:1] == ["newmtl"]:
                key = " ".join(tokens[1:])
            if tokens[:1] == ["Kd"] and key:
                result[key] = tuple(
                    min(255, max(0, round(v * 255))) for v in numbers(tokens[1:], 3)
                )
    return result


def mesh(data, palette, rotation, budget):
    """Normalized OBJ triangles. Per vertex XYZ uint16, per triangle RGB, little endian."""
    pts, faces = [], []
    color = (153, 183, 199)
    for line in data.decode("utf8", "replace").splitlines():
        t = line.partition("#")[0].split()
        if not t:
            continue
        if t[0] == "v":
            check(len(pts) < 200000)
            a, b, d = numbers(t[1:4], 3)
            x, y, z = (
                rotation[k] * a + rotation[k + 1] * b + rotation[k + 2] * d
                for k in (0, 3, 6)
            )
            pts.append((x, z, y))
        elif t[0] == "usemtl":
            k = " ".join(t[1:])
            color = palette.get(
                k,
                (
                    (205, 221, 223)
                    if "white" in k
                    else (181, 143, 102)
                    if "brown" in k
                    else (125, 160, 181)
                ),
            )
        elif t[0] == "f":
            check(4 <= len(t) <= 258)
            ids = []
            for token in t[1:]:
                v = int(token.partition("/")[0])
                v = v - 1 if v > 0 else len(pts) + v
                check(0 <= v < len(pts))
                ids.append(v)
            for i in range(2, len(ids)):
                check(len(faces) < budget, "Zu viele Dreiecke")
                faces.append((ids[0], ids[i - 1], ids[i], *color))
    check(pts and faces, "Nur eingebettete OBJ-Modelle sind zulässig")
    low = [min(p[i] for p in pts) for i in range(3)]
    span = [max(p[i] for p in pts) - low[i] for i in range(3)]
    points = [
        struct.pack(
            "<3H",
            *(
                round((p[i] - low[i]) * 65535 / span[i]) if span[i] else 32768
                for i in range(3)
            ),
        )
        for p in pts
    ]
    raw = bytearray()
    for a, b, d, *rgb in faces:
        raw.extend(points[a] + points[b] + points[d] + bytes(rgb))
    return base64.b64encode(zlib.compress(raw, 6)).decode("ascii"), len(faces)


def convert(raw, rooms):
    check(len(raw) <= MAX)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        check(len(names) <= 2500 and len(set(names)) == len(names))
        check(sum(m.file_size for m in z.infolist()) <= 3 * MAX)
        check(z.getinfo("Home.xml").file_size <= 4 * 1024**2)
        root = ElementTree.fromstring(z.read("Home.xml"), forbid_dtd=True)
        check(
            root.tag == "home" and len(root.findall("level")) <= 1,
            "Eine Etage auswählen",
        )
        check(
            not root.findall("furnitureGroup"),
            "Gruppierte Möbel vor dem Import auflösen",
        )
        areas = root.findall("room")
        check(0 < len(areas) == len(rooms) <= 32)
        check(
            {r.get("name") for r in areas} == set(rooms),
            "Raumnamen stimmen nicht überein",
        )
        for area in areas:
            r = rooms[area.get("name")]
            xy = {
                (round(x), round(y))
                for x, y in (xml_numbers(v, "x y") for v in area.findall("point"))
            }
            check(
                xy
                == {
                    (r["x"] + a, r["y"] + b)
                    for a in (0, r["width"])
                    for b in (0, r["depth"])
                },
                "Geometrie stimmt nicht mit den eingerichteten Räumen überein",
            )
        scene = {
            "walls": [],
            "openings": [],
            "pieces": [],
            "shapes": [],
            "basis": fingerprint(rooms),
        }
        for wall in root.findall("wall"):
            x, y, a, b, w, h = xml_numbers(
                wall, "xStart yStart xEnd yEnd thickness height"
            )
            check(
                max(map(abs, (x, y, a, b))) <= 16000 and 0 < w <= 150 and 0 <= h <= 1200
            )
            check(
                abs(x - a) < 0.05 or abs(y - b) < 0.05,
                "Nur rechtwinklige Wände werden unterstützt",
            )
            scene["walls"].append([x, y, a, b, w, h or 250])
        check(0 < len(scene["walls"]) <= 512)
        known, total, instances = {}, 0, 0
        for it in root:
            if (
                it.tag not in ("pieceOfFurniture", "doorOrWindow", "shelfUnit", "light")
                or it.get("visible") == "false"
            ):
                continue
            x, y, w, d, h, angle, e = xml_numbers(
                it, "x y width depth height angle elevation"
            )
            check(
                max(abs(x), abs(y)) <= 16000
                and min(w, d, h) > 0
                and max(w, d, h) <= 4000
                and -500 <= e <= 2000
            )
            mirror = it.get("modelMirrored") == "true"
            if it.tag == "doorOrWindow":
                check(len(scene["openings"]) < 256)
                sashes = [
                    list(xml_numbers(s, "xAxis yAxis width startAngle endAngle"))
                    for s in it.findall("sash")
                ]
                check(len(sashes) <= 16 and all(max(map(abs, v)) <= 7 for v in sashes))
                scene["openings"].append([x, y, w, d, angle, e, mirror, sashes])
                continue
            check(len(scene["pieces"]) < 400)
            rotation = numbers(it.get("modelRotation", "1 0 0 0 1 0 0 0 1").split(), 9)
            name = it.get("model", "")
            check(
                name in names
                and not name.endswith("/")
                and z.getinfo(name).file_size <= 32 * 1024**2
            )
            if (name, rotation) not in known:
                check(len(known) < 150)
                buf, count = mesh(
                    z.read(name), materials(z, name), rotation, 400000 - total
                )
                known[name, rotation] = (len(known), count)
                scene["shapes"].append(buf)
                total += count
            index, count = known[name, rotation]
            instances += count
            check(instances <= 700000)
            area = min(
                rooms.values(),
                key=lambda r: (
                    max(0, r["x"] - x, x - r["x"] - r["width"]) ** 2
                    + max(0, r["y"] - y, y - r["y"] - r["depth"]) ** 2
                ),
            )
            color = int(it.get("color")[-6:], 16) if it.get("color") else None
            scene["pieces"].append(
                [area["name"], index, x, y, w, d, h, angle, e, mirror, color]
            )
        check(len(c.dump(scene)) < 14 * 1024**2)
        scene["id"] = c.digest(scene)
        return scene


def load_rooms(db, project):
    return {
        name: json.loads(data)
        for name, data in db.execute(
            "SELECT name,body FROM node_rooms WHERE project=?", (project,)
        )
    }


def install(db, project, scene, replace=None):
    """Compare again inside the write lock. Does not edit rooms, rules or device bindings."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(
            fingerprint(load_rooms(db, project)) == scene["basis"], "Raumplan geändert"
        )
        with closing(sqlite3.connect(":memory:")) as mirror:
            mirror.executescript(authority.TABLES)
            mirror.executemany(
                "INSERT INTO authority VALUES(?,?,?,?)",
                db.execute(
                    "SELECT project,level,tools,epoch FROM authority WHERE project=?",
                    (project,),
                ).fetchall(),
            )
            mirror.executemany(
                "INSERT INTO emergency VALUES(?)",
                db.execute("SELECT slot FROM emergency").fetchall(),
            )
            policy = authority.Policy(mirror)
            for tool in ("home", "nodes", "house"):
                policy.require(project, tool, 2)
        old = db.execute(
            "SELECT body FROM house_data WHERE project=? AND kind='apartment' AND name='scene'",
            (project,),
        ).fetchone()
        if old:
            prior = json.loads(old[0])["id"]
            if prior == scene["id"]:
                return "Bereits aktuell"
            check(
                prior == replace, "Bestehendes Modell. Zum Ersetzen --replace " + prior
            )
        else:
            check(not replace, "Kein vorhandenes Modell")
        db.execute(
            "INSERT OR REPLACE INTO house_data VALUES(?, 'apartment','scene',?)",
            (project, c.dump(scene)),
        )
        check(
            json.loads(
                db.execute(
                    "SELECT body FROM house_data WHERE project=? AND kind='apartment' AND name='scene'",
                    (project,),
                ).fetchone()[0]
            )
            == scene
        )
    return "Gespeichert"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--apply", help="SHA-256 der zuvor geprüften Eingabedatei")
    parser.add_argument("--replace", help="Bisherige Modellkennung")
    args = parser.parse_args()
    p = memory.project(args.project)
    raw = sys.stdin.buffer.read(MAX + 1)
    digest = hashlib.sha256(raw).hexdigest()
    database = Path("/state/memory.sqlite")
    check(
        database.is_file() and not database.is_symlink() and not storage.plain(database)
    )
    with closing(storage.sealed(database, storage.MASTER, timeout=4)) as db:
        rooms = load_rooms(db, p)
        scene = convert(raw, rooms)
        print(
            f"{len(rooms)} Räume, {len(scene['walls'])} Wände, {len(scene['openings'])} Öffnungen, "
            f"{len(scene['pieces'])} Möbel und Bauteile. Modell {scene['id']}. SHA-256 {digest}"
        )
        if args.apply:
            check(args.apply == digest, "Datei seit Vorschau geändert")
            print(install(db, p, scene, args.replace))


if __name__ == "__main__":
    main()
