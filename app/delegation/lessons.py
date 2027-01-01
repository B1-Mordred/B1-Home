"""Opt-in teaching on a selected indexed worksheet. No input event hooks or raw keystrokes."""

import re
from decimal import Decimal, localcontext
import statistics
import time
from .. import manual, workspace
from .spec import clean, fields, dump, path

REVOKED = "Lernfreigabe abgelaufen oder widerrufen. Bitte Rechte prüfen und Lernen neu starten."
OPS = {"Summe": "sum", "Mittelwert": "mean", "Minimum": "min", "Maximum": "max", "Anzahl": "count"}
CELL = re.compile(r"([A-Z]{1,3})([1-9]\d{0,5})")
NUMBER = re.compile(r"-?\d{1,12}(?:[.,]\d{1,8})?")


def number(value):
    if not isinstance(value, str) or not NUMBER.fullmatch(value.strip()):
        raise ValueError()
    return Decimal(value.strip().replace(",", "."))


def parse(text):
    """Fixed German instructions also accept the range produced by clicking the grid."""
    text = clean(text, 160)
    m = re.fullmatch(
        r"(?i)(?:bitte )?(?:berechne (?:die |den )?)?(summe|mittelwert|minimum|maximum|anzahl|summiere|zähle) (?:von |aus )?([a-z]{1,3}[1-9]\d{0,5})(?: *: *| bis )([a-z]{1,3}[1-9]\d{0,5})",
        text,
    )
    if not m:
        raise ValueError()
    op = {"summiere": "Summe", "zähle": "Anzahl"}.get(m[1].lower(), m[1].capitalize())
    a, b = (CELL.fullmatch(c.upper()) for c in m.groups()[1:])
    if a[1] != b[1] or not 0 <= int(b[2]) - int(a[2]) < 500:
        raise ValueError()
    return dict(op=op, col=a[1], start=int(a[2]), end=int(b[2]))


def expression(r):
    return f"{r['op']} {r['col']}{r['start']}:{r['col']}{r['end']}"


def grid(rows, tab):
    data = {}
    for row in rows:
        loc = re.fullmatch(r"Blatt (.{1,64}) · Zeile (\d+)", row["location"])
        if not loc or loc[1] != tab:
            continue
        for field in row["body"].split(" | "):
            name, sep, v = field.partition("=")
            m = CELL.fullmatch(name)
            if not m or not sep or m[2] != loc[2] or name in data:
                raise ValueError()
            if NUMBER.fullmatch(v.strip()):
                data[name] = v.strip()
    if not data:
        raise ValueError("Keine eindeutigen Zahlen im gewählten Blatt")
    return data


def evaluate(data, r):
    r = parse(expression(r))
    vals = [number(data[r["col"] + str(i)]) for i in range(r["start"], r["end"] + 1)]
    with localcontext() as ctx:
        ctx.prec = 36
        op = OPS[r["op"]]
        result = {
            "sum": sum(vals),
            "mean": sum(vals) / len(vals),
            "min": min(vals),
            "max": max(vals),
            "count": len(vals),
        }[op]
        ordered = sorted(vals)
        verify = {
            "sum": statistics.mean(vals) * len(vals),
            "mean": statistics.mean(vals),
            "min": ordered[0],
            "max": ordered[-1],
            "count": r["end"] - r["start"] + 1,
        }[op]
        if abs(Decimal(result) - Decimal(verify)) > Decimal("0.00000001"):
            raise ValueError()
        return Decimal(result).quantize(Decimal("0.00000001")).normalize()


def replay(rows, spec):
    data = grid(rows, spec["sheet"])
    return [(expression(r), format(evaluate(data, r), "f")) for r in spec["steps"]]


def check_operator(d, p, s):
    # The in-memory demonstration belongs to the original administrator tab.
    # A different tab must neither use it nor discard it on behalf of the owner.
    operator = s.get("demo55", {}).get("operator")
    selected = manual.session(d, p)
    if operator is not None and (selected is not s or s.get("deviceAdmin") is not operator):
        # A PIN can expire or be withdrawn independently of the lesson timer.
        try:
            operator.verify(d, p, s)
        except ValueError:
            s.pop("demo55", None)
        else:
            raise LessonEnded(REVOKED)
    if selected is s:
        return s["deviceAdmin"]
    if manual.selection(d.policy, p) is not None:
        raise LessonEnded(REVOKED)
    return None


def begin(d, p, s, a):
    operator = check_operator(d, p, s)
    fields(a, ("path", "sheet"))
    name = path(a["path"])
    sheet = clean(a["sheet"], 64)
    if not name.endswith(".xlsx") or not d.shelf.epoch(p):
        raise ValueError()
    sha = workspace.digest(d.files.read(p, name))
    rows = parts(d, p, name, sha)
    values = grid(rows, sheet)
    if check_operator(d, p, s) is not operator:
        raise LessonEnded(REVOKED)
    s["demo55"] = dict(
        operator=operator,
        project=p,
        epoch=d.policy.view(p)["epoch"],
        index=d.shelf.epoch(p),
        end=time.monotonic() + 300,
        path=name,
        sha=sha,
        sheet=sheet,
        steps=[],
        proof=[],
    )
    return dict(
        text="Lernen für fünf Minuten. Nur ausgewählte Rechenschritte werden übernommen.",
        cells=list(values.items())[:150],
    )


def parts(d, p, name, sha):
    rows = d.db.execute(
        """SELECT t.location,t.body FROM parts t JOIN docs d ON d.id=t.doc
        WHERE d.project=? AND d.name=? AND d.hash=? AND d.state='bereit' ORDER BY t.id LIMIT 1201""",
        (p, name, sha),
    ).fetchall()
    if not rows or len(rows) > 1200:
        raise ValueError()
    return rows


class LessonEnded(ValueError):
    """Fixed operator messages, without any details from the workbook."""


class ComparisonFailed(ValueError):
    """Correctable without discarding the active lesson."""


def require_active(d, p, s):
    def end(reason):
        s.pop("demo55", None)
        raise LessonEnded(reason) from None

    operator = check_operator(d, p, s)
    t = s.get("demo55")
    if not t or t["project"] != p or t["epoch"] != d.policy.view(p)["epoch"]:
        end(REVOKED)
    if t["end"] <= time.monotonic():
        end("Lernzeit abgelaufen. Bitte Lernen neu starten.")
    # An ordinary attempt can be continued after unlocking this tab. Once a
    # step uses that role, the same expiry rules apply as for an admin start.
    if operator is not None:
        t["operator"] = operator
    return t


def current(d, p, s):
    t = require_active(d, p, s)
    try:
        if t["index"] != d.shelf.epoch(p) or workspace.digest(d.files.read(p, t["path"])) != t["sha"]:
            raise ValueError()
        return t, parts(d, p, t["path"], t["sha"])
    except (OSError, ValueError):
        s.pop("demo55", None)
        raise LessonEnded("Quelle geändert oder nicht verfügbar. Bitte neu einlesen und Lernen neu starten.") from None


def show(d, p, s, a):
    fields(a, ("instruction", "expected"))
    t, rows = current(d, p, s)
    r = parse(a["instruction"])
    v = evaluate(grid(rows, t["sheet"]), r)
    require_active(d, p, s)
    if len(t["steps"]) >= 8 or r in t["steps"] or v != number(a["expected"]):
        raise ComparisonFailed("Beispielergebnis weicht ab oder Schritt bereits vorhanden.")
    t["steps"].append(r)
    t["proof"].append(format(v, "f"))
    return dict(
        text="Vergleich bestanden · " + expression(r) + " = " + format(v, "f"),
        steps=list(map(expression, t["steps"])),
    )


def finalize(d, p, s, a):
    fields(a, ("name",))
    t, rows = current(d, p, s)
    name = clean(a["name"], 64)
    spec = dict(sheet=t["sheet"], steps=t["steps"])
    if not spec["steps"] or [v for _, v in replay(rows, spec)] != t["proof"]:
        raise ValueError()
    n = d.db.execute("SELECT COUNT(*) FROM mandate_lessons WHERE project=?", (p,)).fetchone()[0]
    if (
        n >= 32
        or d.db.execute("SELECT 1 FROM mandate_lessons WHERE project=? AND name=?", (p, name)).fetchone()
    ):
        raise ValueError()
    return (p, name, dump(spec), t["path"] + " · " + t["sha"])


def test_spec(spec):
    # Re-run against synthetic values without exposing a project workbook.
    for r in spec["steps"]:
        n = r["end"] - r["start"] + 1
        data = {r["col"] + str(i + r["start"]): str(i + 1) for i in range(n)}
        expected = {"sum": n * (n + 1) // 2, "mean": Decimal(n + 1) / 2, "min": 1, "max": n, "count": n}
        if evaluate(data, r) != expected[OPS[r["op"]]]:
            raise ValueError()
    return "Beispiel und unabhängige Zahlenreihe geprüft."
