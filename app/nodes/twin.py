"""Only structured local facts. No media, transcripts or person identifiers in the apartment model."""

from datetime import datetime
import statistics
from zoneinfo import ZoneInfo
from . import catalog as c

KINDS = {
    "furniture": "Möbel",
    "window": "Fenster",
    "door": "Tür",
    "camera": "Kamera",
    "microphone": "Mikrofon",
    "speaker": "Lautsprecher",
}
ZONE = ZoneInfo("Europe/Berlin")


def room(a):
    c.fields(a, ("name", "x", "y", "width", "depth", "camera", "voice", "objects"))
    r = dict(
        name=c.label(a["name"]),
        width=c.integer(a["width"], 80, 3000),
        depth=c.integer(a["depth"], 80, 3000),
        x=c.integer(a.get("x", 0), 0, 10000),
        y=c.integer(a.get("y", 0), 0, 10000),
        camera=c.flag(a.get("camera", False)),
        voice=c.flag(a.get("voice", False)),
        objects=[],
    )
    if not isinstance(a.get("objects", []), list) or len(a.get("objects", [])) > 48:
        raise ValueError()
    for item in a.get("objects", []):
        c.fields(item, ("name", "kind", "x", "y", "width", "depth"))
        if item["kind"] not in KINDS:
            raise ValueError()
        x, y = position(item, r)
        r["objects"].append(
            dict(
                name=c.label(item["name"]),
                kind=item["kind"],
                x=x,
                y=y,
                width=c.integer(item["width"], 1, r["width"] - x),
                depth=c.integer(item["depth"], 1, r["depth"] - y),
            )
        )
    return r


def position(a, r):
    return c.integer(a["x"], 0, r["width"] - 1), c.integer(a["y"], 0, r["depth"] - 1)


def overlap(a, b):
    return all(
        a[k] < b[k] + b[size] and b[k] < a[k] + a[size] for k, size in (("x", "width"), ("y", "depth"))
    )


def rule(s, a):
    c.fields(a, ("output", "level", "threshold", "start", "end", "duration", "daily", "budget", "adapt"))
    key = a["output"]
    if key not in c.outputs(s) or key not in ("fan", "led"):
        raise ValueError()
    temperature = key == "fan"
    if ("bme" if temperature else "lux") not in s["parts"] or "motion" not in s["parts"]:
        raise ValueError("Sensoren fehlen")
    minimum, maximum = (10, s["thermal"] - 2) if temperature else (1, 2000)
    return dict(
        output=key,
        level=c.integer(a["level"], 1, s["maximum"]),
        threshold=c.integer(a["threshold"], minimum, maximum),
        start=c.integer(a["start"], 0, 23),
        end=c.integer(a["end"], 1, 24),
        duration=c.integer(a["duration"], 15, 600),
        daily=c.integer(a["daily"], 1, 48),
        budget=c.integer(a["budget"], 0, 5000 if "power" in s["parts"] else 0),
        adapt=c.flag(a["adapt"]),
    )


def window(hour, start, end):
    return start <= hour < end if start < end else hour >= start or hour < end


def match(rule, r, occupied, stats, clock):
    if (
        occupied is not True
        or not window(clock.hour, rule["start"], rule["end"])
        or stats["runs"] >= rule["daily"]
        or rule["budget"]
        and (stats["wh"] >= rule["budget"] or r["values"].get("power") is None)
    ):
        return False
    if rule["output"] == "fan":
        return r["values"]["temperature"] >= rule["threshold"]
    return r["values"]["lux"] < rule["threshold"]


def day(clock):
    return clock.date().isoformat()


def new_stats(clock):
    return dict(day=day(clock), wh=0.0, seconds=0.0, runs=0, estimates={}, warn=[], last=0, failures=0)


def sample(stats, s, r, elapsed, wall):
    values = r["values"]
    stats["last"] = int(wall)
    power = values.get("power")
    if power is not None and 0 < elapsed <= c.FRESH:
        stats["wh"] += power * elapsed / 3600
        stats["seconds"] += elapsed
    warnings = []
    for key, limit, label in (
        ("temperature", s["thermal"], "Temperatur"),
        ("current", s["amps"] / 1000, "Strom"),
    ):
        v = values.get(key)
        if v is None:
            continue
        hist = stats["estimates"].setdefault(key, [])
        if hist and wall - hist[-1][0] > c.FRESH:
            hist.clear()
        hist.append([int(wall), v])
        del hist[:-16]
        if v >= limit * 0.9:
            warnings.append(label + " nahe Schutzgrenze")
        if len(hist) >= 8 and hist[-1][0] > hist[0][0] + 20:
            rate = (
                statistics.median(v for _, v in hist[-3:]) - statistics.median(v for _, v in hist[:3])
            ) / (hist[-2][0] - hist[1][0])
            if rate > 0 and 0 < (remaining := (limit - v) / rate) <= 90:
                warnings.append(
                    f"{label} steigt · Grenze bei gleichem Trend in etwa {max(1, round(remaining))} s"
                )
    if stats["failures"] >= 3:
        warnings.append("Wiederholte Ausfälle · Funk, Versorgung und Anschlüsse prüfen")
    stats["warn"] = warnings


def preference(history):
    # Repeated, acknowledged manual changes only. The median can never expand the approved range.
    if len(history) < 3:
        return None
    median = round(statistics.median(history))
    if sum(abs(v - median) <= 5 for v in history) < 3:
        return None
    return median


def clock():
    return datetime.now(ZONE)


def learned(row):
    """Prepare a rule from repeated, acknowledged settings in a similar context."""
    result = {}
    for channel, history in row.get("patterns", {}).items():
        if len(history) < 3:
            continue
        recent = history[-3:]
        level = preference([item["level"] for item in recent])
        if not level:
            continue
        hours = [item["hour"] for item in recent]
        if max(hours) - min(hours) > 2:
            continue
        trigger = statistics.median(item["reading"] for item in recent)
        threshold = round(trigger) + int(channel == "led")
        try:
            result[channel] = rule(
                row["spec"],
                dict(
                    output=channel,
                    level=level,
                    threshold=threshold,
                    start=min(hours),
                    end=max(hours) + 1,
                    duration=min(item["duration"] for item in recent),
                    daily=1,
                    budget=0,
                    adapt=False,
                ),
            )
        except ValueError:
            continue
    return result
