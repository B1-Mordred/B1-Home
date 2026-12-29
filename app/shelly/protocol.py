"""Whitelist the local device identity and numeric metering fields only."""
import math
import re

from ..nodes import catalog as c


def identity(info, host):
    dev = info["id"].lower()
    mac = info["mac"].lower()
    model = info["model"]
    if (dev+".local." != host or not dev.endswith("-"+c.token(mac, 12))
            or not re.fullmatch(r"[a-zA-Z0-9._-]{1,48}", model)):
        raise ValueError()
    return dict(model=model, gen=c.integer(info["gen"], 2, 4), auth=c.flag(info["auth_en"]),
                suffix=mac[-4:], fingerprint=c.digest([dev, mac, model, info.get("profile")]))


def channels(report):
    result = {}
    for key, raw in report.items():
        match = re.fullmatch(r"(switch|light|pm1|em1|em):([0-9]|1[0-5])", key)
        if not match:
            continue
        kind, index = match[1], int(match[2])
        if c.integer(raw["id"], 0, 15) != index:
            raise ValueError()
        values = {"fault": bool(raw.get("errors"))}
        if kind in ("switch", "light"):
            values["on"] = c.flag(raw["output"])
        extra = report.get(f"{kind}data:{index}", {})
        energy = raw.get("aenergy") or {}
        for label, item, low, high in (
            ("watts", raw.get("apower", raw.get("act_power", raw.get("total_act_power"))), -1e7, 1e7),
            ("volts", raw.get("voltage"), 0, 2000),
            ("amps", raw.get("current", raw.get("total_current")), 0, 1e5),
            ("wh", energy.get("total", extra.get("total_act_energy", extra.get("total_act"))), 0, 1e14),
        ):
            if item is not None:
                if type(item) not in (int, float) or not low <= item <= high or not math.isfinite(item):
                    raise ValueError()
                values[label] = item
        if len(values) > 1:
            result[key] = values
    if not result or len(result) > 16:
        raise ValueError()
    return result


def display(value):
    parts = []
    if "on" in value:
        parts.append("Ein" if value["on"] else "Aus")
    for key, unit, scale in (("watts", "W", 1), ("wh", "kWh", 1000), ("volts", "V", 1), ("amps", "A", 1)):
        if key in value:
            parts.append(f"{round(value[key]/scale, 3):g}".replace(".", ",") + " " + unit)
    if value.get("fault"):
        parts.append("Gerätestörung")
    return " · ".join(parts)
