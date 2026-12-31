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


NAMES = {"dp": "Datenpunkte", "light": "Licht", "switch": "Schalter", "pm1": "Messung", "em": "Zähler", "em1": "Zähler",
         "temperature": "Temperatur", "humidity": "Luftfeuchte", "illuminance": "Helligkeit",
         "input": "Kontakt", "devicepower": "Batterie", "cover": "Rollladen"}
SENSORS = {"temperature": ("tC", "temperature", -80, 100), "humidity": ("rh", "humidity", 0, 100),
           "illuminance": ("lux", "lux", 0, 200000), "devicepower": ("percent", "battery", 0, 100),
           "cover": ("current_pos", "position", 0, 100)}
LABELS = {"open": "offen", "closed": "geschlossen", "opening": "öffnet", "closing": "schließt",
          "stopped": "gestoppt", "calibrating": "kalibriert", "unknown": "unbekannt"}


def numeric(item, low, high):
    if type(item) not in (int, float) or not low <= item <= high or not math.isfinite(item):
        raise ValueError()
    return item


def channels(report):
    result = {}
    for key, raw in report.items():
        match = re.fullmatch(r"(switch|light|pm1|em1|em|temperature|humidity|illuminance|input|devicepower|cover):(0|[1-9][0-9]{0,2})", key)
        if not match:
            continue
        kind, index = match[1], int(match[2])
        if not isinstance(raw, dict):
            raise ValueError()
        if kind == "devicepower" and not isinstance(raw.get("battery"), dict):
            continue
        if c.integer(raw["id"], 0, 255 if kind in SENSORS or kind == "input" else 15) != index:
            raise ValueError()
        values = {"fault": bool(raw.get("errors"))}
        if kind in ("switch", "light"):
            values["on"] = c.flag(raw["output"])
        if kind == "light" and "brightness" in raw:
            values["brightness"] = numeric(raw["brightness"], 0, 100)
        if kind == "input":
            if "state" not in raw:
                continue
            if raw["state"] is not None:
                values["contact"] = c.flag(raw["state"])
        if kind == "cover" and raw.get("state") not in LABELS and "current_pos" not in raw:
            continue
        if kind in SENSORS:
            attr, label, low, high = SENSORS[kind]
            item = (raw["battery"] if kind == "devicepower" else raw).get(attr)
            if item is not None:
                values[label] = numeric(item, low, high)
            if kind == "cover" and raw.get("state") in LABELS:
                values["movement"] = LABELS[raw["state"]]
        extra = report.get(f"{kind}data:{index}", {})
        energy = raw.get("aenergy") or {}
        for label, item, low, high in (
            ("watts", raw.get("apower", raw.get("act_power", raw.get("total_act_power"))), -1e7, 1e7),
            ("volts", raw.get("voltage"), 0, 2000),
            ("amps", raw.get("current", raw.get("total_current")), 0, 1e5),
            ("wh", energy.get("total", extra.get("total_act_energy", extra.get("total_act"))), 0, 1e14),
        ):
            if item is not None:
                values[label] = numeric(item, low, high)
        if len(values) > 1 or kind in SENSORS or kind == "input":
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
    for key, unit in (("brightness","%"), ("temperature","°C"), ("humidity","% rF"),
                      ("lux","lx"), ("battery","% Akku"), ("position","% Öffnung")):
        if key in value:
            parts.append(f"{value[key]:g}".replace(".", ",") + " " + unit)
    for key, unit in (("setpoint","°C Soll"), ("co2","ppm CO₂"), ("pm25","µg/m³ PM2,5")):
        if key in value:
            parts.append(f"{value[key]:g} " + unit)
    for key, name in (("motion", "Bewegung"), ("water", "Wasser")):
        if key in value:
            parts.append(name + (" erkannt" if value[key] else " nicht erkannt"))
    for number, item in value.get("points", {}).items():
        parts.append(f"DP {number} = {item}")
    if "contact" in value:
        parts.append("Eingang aktiv" if value["contact"] else "Eingang inaktiv")
    if "movement" in value:
        parts.append(value["movement"])
    if value.get("fault"):
        parts.append("Gerätestörung")
    return " · ".join(parts) or "Messwert fehlt"
