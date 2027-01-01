"""Learn bounded workflows by explicit demonstration. No ambient event capture or code generation."""

import asyncio
import copy
import io
import json
import re
import time
import zipfile
from defusedxml import ElementTree as xml
from .. import flows, personal as pe, craft, pixels, shelf
from ..delegation import evidence as ev
from ..delegation.spec import clean, dump, fields, path
from .twin import number, safe_json

MODES = {
    "document": ("title", "body", "format", "pdf"),
    "office": ("path", "changes", "pdf"),
    "virtual": ("events", "path", "field"),
    "interactive": ("path", "events"),
    "cad": ("spec", "formats", "path", "title"),
}
LIMIT = 80000


def samples(steps):
    """Offer only leaf values. Never parameterise a tool, selector, operation, permission or destination."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 6 or len(dump(steps)) > LIMIT:
        raise ValueError()
    safe_json(steps)
    result = []

    def add(keys, v):
        if type(v) in (str, int, float) and (
            not isinstance(v, str) or 0 < len(v) <= 180 and "{{" not in v and "\n" not in v
        ):
            result.append(dict(key="/".join(map(str, keys)), value=v))

    for j, item in enumerate(steps):
        k = item["mode"]
        if k not in MODES:
            raise ValueError("Nicht für Vorlagen freigegeben")
        fields(item, ("mode", "name", *MODES[k]))
        if item.get("path"):
            path(item["path"])
        if k == "cad":
            for i, part in enumerate(item.get("spec", {}).get("parts", [])):
                base = [j, "spec", "parts", i]
                for a in ("diameter", "height"):
                    if a in part:
                        add([*base, a], part[a])
                for n, x in enumerate(part.get("size", [])):
                    add([*base, "size", n], x)
        if k == "document":
            add([j, "title"], item.get("title", item["name"]))
            add([j, "body"], item["body"])
        if k == "office":
            for n, c in enumerate(item["changes"]):
                add([j, "changes", n, "value"], c["value"])
        if k in ("virtual", "interactive"):
            for n, event in enumerate(item["events"]):
                if event["op"] in ("fill", "type", "select"):
                    key = "text" if k == "virtual" else "value"
                    add([j, "events", n, key], event[key])
    return result[:80]


def expand(recipe, value):
    steps = copy.deepcopy(recipe["steps"])
    key = recipe["key"]
    candidates = {row["key"]: row["value"] for row in samples(steps)}
    if not key:
        if value != "":
            raise ValueError()
        return steps
    original = candidates[key]
    if type(original) in (int, float):
        v = number(value)
        new = int(v) if int(v) == v else float(v)
    else:
        new = clean(value, 180)
        if "{{" in new or new.startswith(("=", "+", "@")):
            raise ValueError()
    indices = [int(k) if k.isdecimal() else k for k in key.split("/")]
    dest = steps
    for part in indices[:-1]:
        dest = dest[part]
    dest[indices[-1]] = new
    return steps


def compile_demo(d, p, recipe, v):
    steps = expand(recipe, v)
    for n, item in enumerate(steps):
        item["name"] = f"B1-Probe-{n + 1}"
    plan, _ = flows.compile_plan(d.files, p, steps)
    if (
        plan["moves"]
        or not plan["jobs"]
        or len(plan["sources"]) > 8
        or sum(len(k) for _, k in plan["jobs"]) > 10
    ):
        raise ValueError()
    return plan


def rights(d, p, steps, n):
    tools, required = flows.requirements(steps, n >= 3)
    if n >= 3:
        if not (d.automation and d.writes and d.board.enabled):
            raise ValueError()
        for k in ("rules", "delegation"):
            d.policy.require(p, k, n)
    if n < required:
        raise ValueError("Für automatische Kombinationen ist Stufe 4 erforderlich")
    # Level two is an interactive rehearsal. Unattended routines remain
    # subject to all configured project permissions.
    require = d.policy.manual_require if n == 2 else d.policy.require
    for k in set(tools) | {"memory", "partner", "practice"}:
        require(p, k, n)
    if not d.front.mind.learn or d.front.remote or d.initiative.private(p):
        raise ValueError()
    return tools


def content(raw, fmt):
    if fmt in craft.OFFICE:
        craft.validate_package(raw, fmt)
        out = []
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if z.testzip():
                raise ValueError()
            for filename in z.namelist():
                if re.fullmatch(
                    r"word/document\.xml|xl/(sharedStrings|worksheets/sheet\d+)\.xml|ppt/slides/slide\d+\.xml",
                    filename,
                ):
                    out.extend(
                        el.text or ""
                        for el in xml.fromstring(z.read(filename)).iter()
                        if el.tag.rsplit("}", 1)[-1] in ("t", "v")
                    )
        return " ".join(out)[:60000]
    if fmt in ("txt", "md", "json"):
        return raw.decode()[:60000]
    if fmt == "step" and not raw.startswith(b"ISO-10303-21"):
        raise ValueError()
    if fmt == "pdf" and not raw.startswith(b"%PDF-"):
        raise ValueError()
    if fmt == "fcstd" and not zipfile.is_zipfile(io.BytesIO(raw)):
        raise ValueError()
    return ""


class Mismatch(ValueError):
    """An observed postcondition failed. A temporary service failure does not count."""


async def replay(d, p, recipe, v, guard, expected, baseline=None):
    guard()
    plan = compile_demo(d, p, recipe, v)
    if baseline is not None and plan["sources"] != baseline:
        raise ValueError("Beispiel geändert")
    artifacts, reports, ok = await flows.render(d.files, p, plan, guard, lambda *_: None)
    guard()
    if not ok or not artifacts:
        raise Mismatch()
    texts = []
    for name, raw in artifacts.items():
        fmt = name.rsplit(".", 1)[-1]
        try:
            data = content(raw, fmt)
        except (ValueError, zipfile.BadZipFile, xml.ParseError) as err:
            raise Mismatch() from err
        if fmt == "pdf":
            extracted = await shelf.application("pdf", raw)
            guard()
            data = " ".join(line for _, line in extracted["parts"])[:60000]
        texts.append(data)
    text = "\n".join(texts + reports)
    if (
        pixels.INSTRUCTION.search(" ".join(text.split()))
        or shelf.SENSITIVE.search(text)
        or any(ev.blocked(part) for part in texts if part)
    ):
        raise Mismatch()
    evidence = "\n".join(filter(None, texts))
    if not evidence and all(job["mode"] == "cad" for job, _ in plan["jobs"]):
        evidence = "\n".join(reports)
    if expected and expected.casefold() not in evidence.casefold():
        raise Mismatch("Sollwert nicht gefunden")
    return artifacts, plan["sources"], text[:800]


def prepare(d, p, a):
    fields(a, ("name", "key", "steps", "example", "expected", "expected2", "cap", "night"))
    name = clean(a["name"], 64)
    cap = pe.integer(a["cap"], 2, 4)
    if type(a["night"]) != bool or a["night"] and (cap != 4 or not d.automation):
        raise ValueError()
    recipe = dict(steps=a["steps"], key=clean(a["key"], 100, True))
    options = samples(recipe["steps"])
    tools = rights(d, p, a["steps"], cap)
    original = {r["key"]: str(r["value"]) for r in options}.get(recipe["key"], "")
    variant = clean(a["example"], 180, True)
    if recipe["key"] and expand(recipe, variant) == expand(recipe, original):
        raise ValueError("Zweites Beispiel muss sich unterscheiden")
    a1 = clean(a["expected"], 140)
    a2 = clean(a["expected2"], 140) if recipe["key"] else a1
    if not recipe["key"] and variant:
        raise ValueError()
    plan = compile_demo(d, p, recipe, original)
    return dict(
        name=name,
        cap=cap,
        night=a["night"],
        tools=tools,
        recipe=recipe,
        tests=[[original, a1], [variant, a2]],
        sources=plan["sources"],
    )


async def trial(d, p, spec, guard):
    proofs = []
    async with asyncio.timeout(175):
        for v, expect in spec["tests"]:
            artifacts, _, snippet = await replay(d, p, spec["recipe"], v, guard, expect, spec["sources"])
            proofs.append(
                f"Bestanden · {v or 'Original'} · gefunden {expect} · {len(artifacts)} Ausgaben\n{snippet}"
            )
            del artifacts
    return "\n\n".join(proofs)


def version(db, p, i, active=False):
    row = db.execute(
        "SELECT * FROM partner_skills WHERE project=? AND id=?", (p, pe.integer(i, 1))
    ).fetchone()
    if not row or active and row["status"] != "Aktiv":
        raise ValueError()
    return dict(row, spec=json.loads(row["spec"]))


def register(d, p, v, now):
    if d.db.execute("SELECT COUNT(*) FROM partner_skills WHERE project=?", (p,)).fetchone()[0] >= 60:
        raise ValueError()
    prev = d.db.execute(
        "SELECT COALESCE(MAX(version),0) FROM partner_skills WHERE project=? AND name=?", (p, v["name"])
    ).fetchone()[0]
    rid = d.db.execute(
        """INSERT INTO partner_skills(project,name,version,spec,status,stamp,checked)
           VALUES(?,?,?,?,'Geprüft',?,?)""",
        (p, v["name"], prev + 1, dump(v), now, now),
    ).lastrowid
    activate(d, p, rid)
    return rid


def activate(d, p, i):
    v = version(d.db, p, i)
    if v["status"] == "Gesperrt":
        raise ValueError()
    d.db.execute(
        "UPDATE partner_skills SET status='Geprüft' WHERE project=? AND name=? AND status='Aktiv'",
        (p, v["name"]),
    )
    d.db.execute(
        "UPDATE partner_skills SET status='Aktiv',checked=?,epoch=? WHERE project=? AND id=?",
        (int(time.time()), d.policy.view(p)["epoch"], p, i),
    )
    pause_old(d, p, v["name"], i)


def pause_old(d, p, name, i):
    for j, data in d.db.execute(
        "SELECT id,spec FROM mandates WHERE project=? AND state IN ('Bereit','Wartet','Läuft','Prüfen')",
        (p,),
    ).fetchall():
        q = json.loads(data)
        if q["kind"] == "routine" and q["version"] != i and (name is None or q["routineName"] == name):
            d.board.stop(p, j)


def check(d, p, q):
    d.partner.ensure(p, q["cap"])
    v = version(d.db, p, q["version"], True)
    spec = v["spec"]
    if spec["cap"] < q["cap"] or v["epoch"] != d.policy.view(p)["epoch"]:
        raise ValueError()
    if ev.fingerprint(spec) != q["proof"] or set(q["paths"]) != set(spec["sources"]):
        raise ValueError()
    rights(d, p, spec["recipe"]["steps"], q["cap"])
    return spec


def criterion(spec, param):
    (a, first), (b, second) = spec["tests"]
    if param == a:
        return first
    if param == b:
        return second
    if a and a in first and first.replace(a, b) == second:
        return first.replace(a, param)
    if first == second:
        return first
    raise ValueError("Für diesen Wert ist ein eigenes Testbeispiel nötig")


def bind(d, p, q):
    v = version(d.db, p, q["version"], True)
    spec = v["spec"]
    if q["paths"] or q["changes"] or q["lesson"]:
        raise ValueError()
    criterion(spec, q["parameter"])
    plan = compile_demo(d, p, spec["recipe"], q["parameter"])
    if q["trigger"] == "change" and not plan["sources"]:
        raise ValueError()
    q.update(
        paths=list(plan["sources"]),
        proof=ev.fingerprint(spec),
        routineName=v["name"],
        tools=spec["tools"],
        units=1 + sum(len(out) for _, out in plan["jobs"]),
    )
    check(d, p, q)
    if q["units"] > q["limit"]:
        raise ValueError()
    return q


async def execute(d, p, row, result, guard):
    q = row["spec"]
    spec = check(d, p, q)
    recipe = spec["recipe"]
    expected = criterion(spec, q["parameter"])
    try:
        blobs, _, _ = await replay(d, p, recipe, q["parameter"], guard, expected)
    except Mismatch:
        result["issues"].append("Ausgabe abweichend. Funktionsprüfung und Beispiel wiederholen.")
        result["pending"] = False
        return {}
    guard()
    result["pending"] = False
    result["lines"] = [
        v.replace(" · Laufprüfung erforderlich", " · Ausgabe geprüft")
        if v.startswith("Kriterium · ")
        else v
        for v in result["lines"]
    ]
    result["lines"].append("Funktionsprüfung bestanden · " + q["routineName"])
    return {f"{i + 1}." + name.rsplit(".", 1)[-1]: data for i, (name, data) in enumerate(blobs.items())}
