"""Pure, bounded light plans, local time windows and sensor predicates."""

import math
import re

from ..nodes import catalog as c
from ..wled import protocol as v
from .catalog import BINARY, METRICS


def minute(x):
    if not isinstance(x, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", x):
        raise ValueError()
    return int(x[:2]) * 60 + int(x[3:])


def inside(start, end, at):
    return start == end or (at - start) % 1440 < (end - start) % 1440


def number(n, lo, hi):
    if type(n) not in (int, float) or not math.isfinite(n) or not lo <= n <= hi:
        raise ValueError()
    return n


def command(r, cmd):
    op = cmd["op"]
    if op == "off":
        c.fields(cmd, ("op",))
        return None
    if op in ("solid", "chase"):
        c.fields(cmd, ("op", "color", "brightness"))
        if "color" in cmd and (cmd["color"] not in v.COLORS or cmd["color"] == "aus"):
            raise ValueError()
    elif op == "dim":
        c.fields(cmd, ("op", "brightness"))
    elif op == "scene":
        c.fields(cmd, ("op", "name"))
    else:
        raise ValueError()
    return v.design(r, cmd)


def condition(raw, devices):
    kind = raw["kind"]
    if kind == "clock":
        c.fields(raw, ("kind", "at"))
        minute(raw["at"])
        return dict(raw), "Täglich um " + raw["at"] + " Uhr"
    if kind != "sensor":
        raise ValueError()
    c.fields(raw, ("kind", "device", "field", "op", "value", "start", "end"))
    row = devices[c.token(raw["device"], 64)]
    field = raw["field"]
    if field not in row["fields"]:
        raise ValueError()
    unit, lo, hi, title = METRICS[field]
    op = raw["op"]
    val = raw["value"]
    if field in BINARY:
        if op != "eq":
            raise ValueError()
        desc = "aktiv" if c.flag(val) else "inaktiv"
    else:
        number(val, lo, hi)
        desc = {"below": "unter", "above": "über"}[op] + f" {val:g} {unit}"
    start, end = raw["start"], raw["end"]
    minute(start)
    minute(end)
    time = "ganztägig" if start == end else start + "–" + end + " Uhr"
    return dict(
        raw, proof=row["proof"]
    ), f"{row['name']} · {row['room']} · {title} {desc} · {time}"


def predicate(trigger, devices, clock, active=False, example=None):
    if trigger["kind"] == "clock":
        return clock.strftime("%H:%M") == trigger["at"]
    d = devices.get(trigger["device"])
    field = trigger["field"]
    if not d or d["proof"] != trigger["proof"] or field not in d["fields"]:
        return None
    val = example
    if val is None:
        if d["level"] < 3 or d["online"] is not True:
            return None
        val = d["values"].get(field)
    if val is None:
        return None
    if not inside(
        minute(trigger["start"]), minute(trigger["end"]), clock.hour * 60 + clock.minute
    ):
        return False
    if field in BINARY:
        return c.flag(val) == trigger["value"]
    number(val, *METRICS[field][1:3])
    target = trigger["value"]
    delta = max(0.5, abs(target) * 0.05) if active else 0
    return val < target + delta if trigger["op"] == "below" else val > target - delta


def pattern(samples):
    """One vote per local calendar day. Ignore outliers and gradual drift."""
    if len(samples) < 3:
        return
    recent = samples[-3:]
    if len({s["date"] for s in recent}) != 3 or len({s["proof"] for s in recent}) != 1:
        return
    levels = sorted(s["brightness"] for s in recent)
    if levels[-1] - levels[0] > 5:
        return
    base = recent[-1]["minute"]
    minutes = sorted((s["minute"] - base + 720) % 1440 - 720 for s in recent)
    if minutes[-1] - minutes[0] > 30:
        return
    value = (base + minutes[1]) % 1440
    return {
        "at": f"{value // 60:02d}:{value % 60:02d}",
        "brightness": levels[1],
        "proof": recent[-1]["proof"],
    }
