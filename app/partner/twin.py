"""Versioned project model. Numeric edges describe an explicit affine relation, never code."""

import asyncio
from decimal import Decimal
import json
import os
import re
from .. import assembly, workspace, personal as pe
from ..delegation import evidence as ev
from ..delegation.spec import clean, dump, fields, lines, path

AREAS = ("Mechanik", "Elektronik", "Software", "Konstruktion", "Entscheidung", "Fortschritt")
UNITS = ("mm", "cm", "g", "kg", "V", "A", "W", "Stück", "°", "%")
KINDS = ("Fakt", "Annahme", "Präferenz", "Arbeitsweise", "Kenntnis", "Entscheidung")
MAX = 120
CAD_REASON = "Aus B1-Baugruppe · Grundkörper"


class CadProblem(ValueError):
    """Only explicit project-local guidance may be shown to the operator."""


def number(value):
    s = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"-?\d{1,8}(?:\.\d{1,6})?", s):
        raise ValueError()
    v = Decimal(s)
    return v


def fmt(value):
    return format(number(value).normalize(), "f") if value else "0"


def label(value):
    return clean(value, 72)


def links(row):
    return list(dict.fromkeys(([row["driver"]] if row["driver"] else []) + row["links"]))


def node(d, p, a):
    fields(
        a,
        (
            "name",
            "area",
            "value",
            "unit",
            "reason",
            "path",
            "driver",
            "factor",
            "low",
            "high",
            "links",
            "stock",
            "need",
        ),
    )
    row = dict(
        name=label(a["name"]),
        area=a["area"],
        value=clean(a["value"], 136),
        unit=a.get("unit", ""),
        reason=clean(a["reason"], 240),
        path=clean(a.get("path", ""), 225, True),
        driver=clean(a.get("driver", ""), 72, True),
        links=lines(a.get("links", []), 12, 72),
        factor=fmt(number(a.get("factor", "1"))),
        sha="",
        stock=pe.integer(a.get("stock", 0), 0, 100000),
        need=pe.integer(a.get("need", 0), 0, 100000),
    )
    if row["area"] not in AREAS or row["name"] in links(row):
        raise ValueError()
    if row["path"]:
        d.policy.manual_require(p, "files", 2)
        row["sha"] = workspace.digest(d.files.read(p, path(row["path"])))
    for k in ("low", "high"):
        row[k] = fmt(number(a[k])) if a.get(k, "") != "" else ""
    if row["unit"]:
        if row["unit"] not in UNITS:
            raise ValueError()
        row["value"] = fmt(number(row["value"]))
    elif row["driver"] or row["low"] or row["high"]:
        raise ValueError()
    return row


def check(rows):
    if len(rows) > MAX or len({name.casefold() for name in rows}) != len(rows):
        raise ValueError()
    for name, r in rows.items():
        if any(k not in rows for k in links(r)):
            raise ValueError("Verknüpfung fehlt")
        if r["unit"] and outside(r, number(r["value"])):
            raise ValueError("Wert außerhalb des Bereichs")
        seen = set()
        parent = name
        while parent:
            if parent in seen or rows[parent]["unit"] != r["unit"]:
                raise ValueError("Abhängigkeit oder Einheit prüfen")
            seen.add(parent)
            parent = rows[parent]["driver"]


def outside(r, v):
    return bool(
        r["low"]
        and v < number(r["low"])
        or r["high"]
        and v > number(r["high"])
        or r["unit"] == "Stück"
        and (v < 0 or v != v.to_integral_value())
    )


def read(db, p, rev=0):
    sql = "SELECT * FROM partner_models WHERE project=?"
    row = (
        db.execute(sql + " AND id=?", (p, pe.integer(rev, 1))).fetchone()
        if rev
        else db.execute(sql + " ORDER BY id DESC LIMIT 1", (p,)).fetchone()
    )
    if not row:
        if rev:
            raise ValueError()
        return 0, {}
    return row["id"], json.loads(row["body"])


def save(db, p, rows, title, now):
    check(rows)
    rid = db.execute(
        "INSERT INTO partner_models(project,title,body,stamp) VALUES(?,?,?,?)",
        (p, title, dump(rows), now),
    ).lastrowid
    db.execute(
        """DELETE FROM partner_models WHERE project=? AND id NOT IN
      (SELECT id FROM partner_models WHERE project=? ORDER BY id DESC LIMIT 25)""",
        (p, p),
    )
    return rid


def delta(before, after):
    result = []
    for name in sorted(set(before) | set(after)):
        a, b = before.get(name), after.get(name)
        if a == b:
            continue
        if not b:
            result.append("Entfernen · " + name)
        elif not a:
            result.append("Neu · " + describe(b))
        else:
            result.append(name + " · " + " · ".join(f"{k} {a[k]} → {b[k]}" for k in b if a[k] != b[k]))
    return result


def describe(r):
    text = f"{r['area']} · {r['name']} · {r['value']} {r['unit']} · {r['reason']}"
    if r["path"]:
        text += " · " + r["path"] + " · " + r["sha"][:16]
    if links(r):
        text += " · Bezug " + ", ".join(links(r))
    if r["driver"]:
        text += f" · Faktor {r['factor']} zu {r['driver']}"
    if r["low"] or r["high"]:
        text += f" · Grenzen {r['low'] or '–'} bis {r['high'] or '–'}"
    if r["stock"] is None:
        text += " · Inventar nicht verfügbar"
    elif r["need"] or r["stock"] or r.get("central"):
        text += f" · Bedarf {r['need']} · Bestand {r['stock']}"
    return text


def variant(rows, name, value):
    """Propagate a hypothetical delta only along explicitly quantified edges."""
    if name not in rows:
        raise ValueError()
    first = rows[name]
    if not first["unit"] or first["driver"]:
        raise ValueError("Unabhängige Messgröße auswählen")
    wanted = number(value)
    offsets = {name: wanted - number(first["value"])}
    result = dict(rows)
    errors = []
    for _ in range(len(rows)):
        found = False
        for key, r in rows.items():
            if key not in offsets and r["driver"] in offsets:
                offsets[key] = (offsets[r["driver"]] * number(r["factor"])).quantize(Decimal("0.000001"))
                found = True
        if not found:
            break
    for key, amount in offsets.items():
        r = rows[key]
        new = number(r["value"]) + amount
        if outside(r, new):
            errors.append(
                f"{key} · {fmt(new)} {r['unit']} außerhalb der Grenzen {r['low'] or '–'} bis {r['high'] or '–'}"
            )
        result[key] = dict(r, value=fmt(new))
    affected = set(offsets)
    for _ in rows:
        old = len(affected)
        affected.update(k for k, r in rows.items() if affected.intersection(links(r)))
        if len(affected) == old:
            break
    manual = sorted(affected - set(offsets))
    changes = delta(rows, result)
    return dict(
        rows=result,
        errors=errors,
        manual=manual,
        changes=changes,
        text="\n".join(
            [
                f"Variante {name} · {fmt(wanted)} {first['unit']}",
                *changes,
                *("Prüfen · " + k for k in manual),
                *errors,
            ]
        ),
    )


def candidates(rows, name, target):
    """Find the nearest feasible single-variable change. Verify the complete graph afterwards."""
    if name not in rows:
        raise ValueError()
    current = number(rows[name]["value"])
    desired = number(target)
    trial = variant(rows, name, desired)
    if not trial["errors"]:
        return [trial]
    lo, hi = current, desired
    grain = Decimal("1") if rows[name]["unit"] == "Stück" else Decimal("0.000001")
    for _ in range(48):
        mid = ((lo + hi) / 2).quantize(grain)
        if mid in (hi, lo):
            break
        if variant(rows, name, mid)["errors"]:
            hi = mid
        else:
            lo = mid
    return [trial, variant(rows, name, lo)]


def axis(row):
    return bool(row["path"].casefold().endswith((".json", ".fcstd", ".scad"))
                and re.fullmatch(r"[1-9]\d* .+ · [XYZ]", row["name"]))


def check_axes(d, p, rev, rows, proposal):
    """A variant must still correspond to the current geometry of every affected source."""
    sources = {r["path"] for k, r in rows.items() if axis(r) and proposal[k] != r}
    for source in sources:
        linked_model(d, p, dict(rev=rev, path=source))


def cad_input(name):
    if isinstance(name, str) and name.casefold().startswith("ergebnisse/"):
        raise CadProblem("Ergebnisse sind keine Eingaben. Zuerst eine Projektkopie anlegen und deren Maße einlesen.")
    if workspace.check(name) not in (".json", ".fcstd", ".scad"):
        raise CadProblem("B1-Baugruppe als JSON, SCAD oder FCStd auswählen.")
    return path(name)


def assembly_data(d, p, name):
    try:
        raw = d.files.read(p, name)
        return raw, assembly.load(raw, workspace.check(name))
    except (ValueError, TypeError, KeyError, OSError, IndexError, OverflowError, RecursionError) as error:
        raise CadProblem("Keine lesbare B1-Baugruppe. Projektdatei und Format prüfen.") from error


def cad_copy(d, p, a):
    """Derive a fresh project input from inert geometry only. No macros or source overwrite."""
    fields(a, ("path",))
    name = a["path"]
    d.policy.manual_require(p, "cad", 2)
    d.policy.check(p, "import", manual=True)
    if not d.writes:
        raise CadProblem("Dateiablage ist gesperrt.")
    if workspace.check(name) not in (".json", ".fcstd", ".scad") or not name.startswith("Ergebnisse/"):
        raise CadProblem("Nur eine B1-Baugruppe aus Ergebnisse/ kann als Eingabe kopiert werden.")
    raw, model = assembly_data(d, p, name)
    safe_json(model)
    for part in model["parts"]:
        label(part["name"])
    stem = name.rsplit("/", 1)[1].rsplit(".", 1)[0][:110].rstrip(". ")
    with d.files.directory(p) as fd, os.scandir(fd) as entries:
        taken = set()
        for i, entry in enumerate(entries):
            if i >= 25000:
                raise ValueError()
            taken.add(entry.name.casefold())
    for i in range(1, 1001):
        target = cad_input(stem + ("" if i == 1 else f"-{i}") + ".json")
        if target.casefold() not in taken:
            break
    else:
        raise CadProblem("Kein freier Eingabename. Projektordner prüfen.")
    body = dump(model)
    detail = (f"{name} → {target}\nNur B1-Geometrie als neue JSON-Datei. Original bleibt erhalten.\n"
              f"Bauteile · {len(model['parts'])}\nQuelle SHA-256 · {workspace.digest(raw)}\n"
              f"Kopie SHA-256 · {workspace.digest(body.encode())}")
    return dict(path=target, body=body), detail


def from_cad(d, p, a, rows):
    d.policy.manual_require(p, "cad", 2)
    d.policy.manual_require(p, "files", 2)
    name = cad_input(a["path"])
    raw, model = assembly_data(d, p, name)
    incoming = {}
    sha = workspace.digest(raw)
    for j, r in enumerate(model["parts"], 1):
        for slot, v in zip("XYZ", assembly.dimensions(r), strict=True):
            title = label(f"{j} {r['name']} · {slot}")
            if title in rows and rows[title]["path"] != name:
                raise CadProblem("Das Maß gehört zu einer anderen Quelle. Bauteil eindeutig benennen · " + title)
            incoming[title] = node(
                d,
                p,
                dict(
                    name=title,
                    area="Konstruktion",
                    value=str(v),
                    unit="mm",
                    low="0.1",
                    reason=CAD_REASON,
                    path="",
                    need=int(slot == "X"),
                    driver=label(f"{j} {r['name']} · X")
                    if slot == "Y" and r["shape"] == "cylinder"
                    else "",
                ),
            )
            incoming[title].update(path=name, sha=sha)
    previous = {k for k, r in rows.items() if r["path"] == name and axis(r)}
    removed = previous - incoming.keys()
    # Never discard edited axes, inventory links or independently maintained dependencies.
    for k in sorted(previous):
        r = rows[k]
        if (r["area"] != "Konstruktion" or r["reason"] != CAD_REASON or r["unit"] != "mm"
                or r["stock"] or r["need"] != int(k.endswith(" · X")) or r["low"] != "0.1"
                or r["high"] or r["links"] or r["factor"] != "1"
                or r["driver"] and (not k.endswith(" · Y") or r["driver"] != k[:-1] + "X")):
            raise CadProblem("Manuell gepflegtes Maß vor dem Einlesen prüfen und getrennt zuordnen · " + k)
    if removed:
        protected = removed.intersection(d.inventory.links(p))
        protected.update(k for (k,) in d.db.execute("SELECT name FROM partner_links WHERE project=?", (p,))
                         if k in removed)
        for k, r in rows.items():
            if k not in previous:
                protected.update(removed.intersection(links(r)))
        if protected:
            raise CadProblem("Vor dem Entfernen Abhängigkeiten, Projekt- und Inventarverknüpfungen klären · "
                             + ", ".join(sorted(protected)))
        for k in removed:
            del rows[k]
    rows.update(incoming)
    return rows


def changed(d, p, rows):
    """Compare only explicitly linked files. Don't scan other project folders."""
    states = {}
    if d.policy.manual_limit(p, "files") < 2:
        return []
    for r in rows.values():
        k = r["path"]
        if not k or k in states:
            continue
        try:
            raw = d.files.current(p, k)
            states[k] = workspace.digest(raw) if raw else None
        except (ValueError, OSError):
            states[k] = None
    return [r["name"] for r in rows.values() if r["path"] and states.get(r["path"]) != r["sha"]]


def questions(rows):
    return [
        (f"{k} · Inventar nicht verfügbar" if r["stock"] is None else f"{k} · {r['need'] - r['stock']} Stück fehlen")
        for k, r in rows.items() if r["stock"] is None or r["stock"] < r["need"]
    ]


def snapshot(d, p, rows):
    rows = d.inventory.project_rows(p, rows)
    return "\n".join(
        [
            f"{p} · {len(rows)} Merkmale",
            *questions(rows),
            *(describe(v) for v in rows.values()),
            d.board.briefing(p),
        ][:145]
    )[:28000]


def safe_json(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str) or len(k) > 80:
                raise ValueError()
            safe_json(v)
    elif isinstance(obj, list):
        for v in obj:
            safe_json(v)
    elif isinstance(obj, str):
        if ev.blocked(obj):
            raise ValueError()


def model_files(files, project):
    """Keep regular JSON and executable OpenSCAD out of automatic previews.

    Check only the prefix here. The selected file must still pass the full parser.
    """
    paths = []
    for name in list(files.files(project))[:500]:
        ext = workspace.check(name)
        if ext in (".json", ".scad"):
            *folders, leaf = name.split("/")
            try:
                with files.directory(project, folders) as fd:
                    prefix = workspace.source_bytes(fd, leaf, count=1024)
            except (OSError, ValueError):
                continue
            if ext == ".json" and not re.match(rb'\s*\{\s*"parts"\s*:\s*\[', prefix):
                continue
            if ext == ".scad" and not prefix.startswith((b"// B1-ASSEMBLY ", b"// B1-Home ")):
                continue
        elif ext not in (".fcstd", ".step", ".stp", ".stl"):
            continue
        paths.append(name)
    return paths


async def preview_model(d, p, a, check, *, catalog=False):
    """Read one project model. Never invent targets or bypass a stale twin."""
    from .. import shelf

    def validate():
        check()
        for tool in ("files", "cad"):
            d.policy.manual_require(p, tool, 2)
        rev, rows = read(d.db, p)
        if rev != pe.integer(a["rev"]) or d.policy.view(p)["epoch"] != a["epoch"]:
            raise ValueError()
        return rows.values()

    rows = validate()
    if catalog:
        paths = await asyncio.to_thread(model_files, d.files, p)
        validate()
        return dict(paths=paths)
    name = a["path"]
    ext = workspace.check(name)
    if ext == ".stp":
        ext = ".step"
    if ext not in (".json", ".fcstd", ".scad", ".step", ".stl"):
        raise ValueError()
    if any(r["path"] == name and r["unit"] == "mm" for r in rows):
        data, _ = linked_model(d, p, a)
        return data
    raw = await asyncio.to_thread(d.files.read, p, name)
    validate()
    if ext in (".step", ".stl"):
        # Fixed format, no host path, no macros. Only the offline studio touches native CAD.
        data = await shelf.application(ext[1:] + "Mesh", raw)
    else:
        data = await asyncio.to_thread(assembly.load, raw, ext)
    validate()
    if await asyncio.to_thread(d.files.read, p, name) != raw:
        raise ValueError("Die Projektdatei hat sich geändert.")
    validate()
    return dict(name=name, parts=data["parts"])


def linked_model(d, p, a):
    """Match the exact revision and every bound axis before exposing CAD geometry."""
    for k in ("files", "cad"):
        d.policy.manual_require(p, k, 2)
    name = cad_input(a["path"])
    rev, rows = read(d.db, p)
    if rev != pe.integer(a["rev"]) or not any(r["path"] == name for r in rows.values()):
        raise CadProblem("Zuerst die Maße der aktuellen Baugruppe einlesen.")
    raw, model = assembly_data(d, p, name)
    sha = workspace.digest(raw)
    expected = {label(f"{j} {r['name']} · {slot}") for j, r in enumerate(model["parts"], 1) for slot in "XYZ"}
    if expected != {k for k, r in rows.items() if r["path"] == name and axis(r)}:
        raise CadProblem("Maße passen nicht mehr zur Baugruppe. Bitte erneut einlesen.")
    targets = []
    for j, r in enumerate(model["parts"], 1):
        axes = []
        for slot in "XYZ":
            row = rows[label(f"{j} {r['name']} · {slot}")]
            if row["path"] != name or row["sha"] != sha or row["unit"] != "mm":
                raise CadProblem("Baugruppe erneut einlesen")
            axes.append(float(number(row["value"])))
        targets.append(axes)
    return dict(rev=rev, name=name, parts=model["parts"], targets=targets), rows


def design(d, p, a):
    """Populate an editable, review-only studio plan for exactly one pinned source."""
    for k in ("office", "plan"):
        d.policy.manual_require(p, k, 2)
    linked, rows = linked_model(d, p, a)
    rev, name = linked["rev"], linked["name"]
    for r, axes in zip(linked["parts"], linked["targets"], strict=True):
        if r["shape"] == "cylinder":
            if axes[0] != axes[1]:
                raise ValueError("Durchmesser X und Y prüfen")
            r.update(diameter=axes[0], height=axes[2])
        else:
            r["size"] = axes
    spec = assembly.normalize({"parts": linked["parts"]})
    prefix = f"Variante-{rev}"
    steps = [
        dict(
            mode="cad",
            name=prefix,
            title=f"Baugruppe · Stand {rev}",
            path=name,
            spec=spec,
            formats=["fcstd", "step", "xlsx", "docx", "pdf"],
        ),
        dict(
            mode="document",
            name=prefix + "-Pruefblatt",
            format="docx",
            title="Material und Prüfung",
            body="\n".join(
                [
                    "## Fehlmengen",
                    *(questions(d.inventory.project_rows(p, rows)) or ["Kein erfasster Fehlbestand"]),
                    "## Geometrieprüfung",
                    "{{bericht}}",
                ]
            ),
        ),
    ]
    return dict(steps=steps)
