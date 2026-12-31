"""Small, typed Tuya vocabulary. Only an explicitly commissioned profile can write."""

import re

from ..nodes import catalog as c
from ..shelly.protocol import numeric

VIA = {
    "wifi": "WLAN",
    "ble": "Bluetooth LE",
    "mesh": "BLE Mesh · Gateway",
    "gateway": "Tuya-Gateway",
    "zigbee": "Zigbee2MQTT",
    "cloud": "Tuya Cloud",
}
PROFILES = {
    "observe": "Datenpunkte · nur lesen",
    "plug": "Steckdose",
    "relay": "Relais",
    "light": "Licht",
    "fan": "Ventilator",
    "sensor": "Sensor",
    "meter": "Energiezähler",
    "thermostat": "Thermostat",
    "cover": "Rollladen",
    "appliance": "Haushaltsgerät",
}
# Public semantic fields, accepted intervals after unit conversion.
RANGES = {
    "temperature": (-80, 120),
    "humidity": (0, 100),
    "battery": (0, 100),
    "watts": (-1e6, 1e6),
    "wh": (0, 1e14),
    "volts": (0, 1000),
    "amps": (0, 10000),
    "lux": (0, 200000),
    "position": (0, 100),
    "setpoint": (-10, 50),
    "co2": (0, 50000),
    "pm25": (0, 10000),
}
FLAGS = ("contact", "motion", "water")
WIZARD = ("observe", "plug", "relay", "light")
POWER = ("plug", "relay", "fan", "appliance")
# DP numbers are *not* universal. These presets only apply after explicit selection.
PRESETS = {
    "plug": {"on": "1"},
    "relay": {"on": "1"},
    "fan": {"on": "1"},
    "light": {"on": "20", "brightness": "22"},
}
ZIGBEE = {
    "on": "state",
    "brightness": "brightness",
    "watts": "power",
    "wh": "energy",
    "volts": "voltage",
    "amps": "current",
    "temperature": "temperature",
    "battery": "battery",
    "humidity": "humidity",
    "contact": "contact",
    "motion": "occupancy",
    "water": "water_leak",
    "lux": "illuminance",
    "position": "position",
    "setpoint": "occupied_heating_setpoint",
    "co2": "co2",
    "pm25": "pm25",
}
CLOUD = {
    "on": "switch_1",
    "brightness": "bright_value_v2",
    "watts": "cur_power",
    "volts": "cur_voltage",
    "amps": "cur_current",
    "temperature": "temp_current",
    "humidity": "humidity_value",
    "battery": "battery_percentage",
    "position": "percent_state",
    "setpoint": "temp_set",
}


def mapping(row):
    """Compile deployment-owned metadata. No command names from device responses."""
    kind, profile = row["via"], row["profile"]
    if kind not in VIA or profile not in PROFILES:
        raise ValueError()
    if profile == "appliance" and "on" not in row.get("fields", {}):
        raise ValueError()
    defaults = dict(PRESETS.get(profile, {}))
    if kind == "zigbee":
        defaults = {k: v for k, v in ZIGBEE.items() if k not in ("on", "brightness")}
        if profile in POWER + ("light",):
            defaults["on"] = "state"
        if profile == "light":
            defaults["brightness"] = "brightness"
    if kind == "cloud":
        defaults = {}
        if profile in POWER + ("light",):
            defaults["on"] = {"light": "switch_led", "plug": "switch_1"}.get(profile, "switch")
        if profile == "light":
            defaults["brightness"] = CLOUD["brightness"]
    result = c.fields(row.get("fields", defaults), (*RANGES, *FLAGS, "on", "brightness"))
    if profile == "observe" and result and kind != "zigbee":
        raise ValueError()
    if "on" in result and profile not in POWER + ("light",):
        raise ValueError()
    if "brightness" in result and (profile != "light" or "on" not in result):
        raise ValueError()
    keys = []
    for field, prop in result.items():
        props = prop if isinstance(prop, list) else [prop]
        if isinstance(prop, list) and (
            field != "on" or profile not in ("relay", "plug") or not 1 <= len(props) <= 8
        ):
            raise ValueError()
        for key in props:
            if kind == "zigbee":
                if key != ZIGBEE[field] and not (field == "on" and re.fullmatch("state_l[1-8]", key)):
                    raise ValueError()
            elif kind == "cloud":
                if key != CLOUD.get(field) and not (
                    field == "on" and re.fullmatch("switch(?:_[1-8]|_led)?", key)
                ):
                    raise ValueError()
            elif not re.fullmatch("[1-9][0-9]{0,2}", key) or int(key) > 255:
                raise ValueError()
            keys.append(key)
    if len(set(keys)) != len(keys):
        raise ValueError()
    for field, factor in c.fields(row.get("scale", {}), RANGES).items():
        if (
            field not in result
            or type(factor) not in (int, float)
            or factor not in (0.001, 0.01, 0.1, 1, 10, 100, 1000)
        ):
            raise ValueError()
    if not result and profile != "observe":
        raise ValueError()
    return result


def maximum(row):
    return {"zigbee": 254}.get(row["via"], c.integer(row.get("maximum", 1000), 100, 1000))


def project(row, raw):
    """No plaintext, arbitrary labels, binary blobs, or command metadata enter the desk."""
    if not isinstance(raw, dict) or len(raw) > 256:
        raise ValueError()
    fields = mapping(row)
    if row["profile"] == "observe":
        # Learning is read-only. Expose identifiers and primitives, never strings or writable DPs.
        points = {
            k: v
            for k, v in raw.items()
            if (re.fullmatch(r"[1-9][0-9]{0,2}", k)
                or row["via"] == "zigbee" and (k in ZIGBEE.values() or re.fullmatch("state_l[1-8]", k))
                or row["via"] == "cloud" and (k in CLOUD.values() or re.fullmatch("switch(?:_[1-8]|_led)?", k)))
            and type(v) in (bool, float, int)
            and -1e12 <= v <= 1e12
        }
        if not points:
            raise ValueError()
        return {"dp:0": {"fault": False, "points": dict(sorted(points.items())[:32])}}
    values, metrics = {}, {}
    for field, prop in fields.items():
        if field == "on":
            for i, key in enumerate(prop if isinstance(prop, list) else [prop]):
                state = raw[key]
                if row["via"] == "zigbee":
                    state = {"ON": True, "OFF": False}[state]
                kind = "light" if "brightness" in fields else "switch"
                values[f"{kind}:{i}"] = {"on": c.flag(state), "fault": False}
        elif field == "brightness":
            metrics[field] = round(c.integer(raw[prop], 0, maximum(row)) * 100 / maximum(row))
        elif prop in raw and raw[prop] is not None:
            if field in FLAGS:
                metrics[field] = c.flag(raw[prop])
            else:
                scale = row.get("scale", {}).get(field, 1000 if row["via"] == "zigbee" and field == "wh" else 1)
                metrics[field] = numeric(numeric(raw[prop], -1e14, 1e14) * scale, *RANGES[field])
    if not metrics and not values:
        raise ValueError()
    if len(values) == 1:
        next(iter(values.values())).update(metrics)
    elif metrics:
        values["pm1:0"] = dict(fault=False, **metrics)
    return values


def changes(row, key, on, brightness=None):
    fields = mapping(row)
    port = fields["on"]
    keys = port if isinstance(port, list) else [port]
    kind = "light" if "brightness" in fields else "switch"
    prop = {f"{kind}:{i}": item for i, item in enumerate(keys)}[key]
    value = c.flag(on)
    if row["via"] == "zigbee":
        value = "ON" if on else "OFF"
    data = {prop: value}
    if brightness is not None:
        if not on or kind != "light":
            raise ValueError()
        data[fields["brightness"]] = round(c.integer(brightness, 1, 100) * maximum(row) / 100)
    return data


def adjustment(row):
    field = row.get("adjust")
    if field is None:
        return None
    if row["profile"] == "thermostat" and field == "setpoint":
        low, high, label, unit = 8, 28, "Solltemperatur", "°C"
    elif row["profile"] == "cover" and field == "position" and row["via"] != "cloud":
        low, high, label, unit = 0, 100, "Öffnung", "%"
    else:
        raise ValueError()
    if field not in mapping(row) or row.get("scale", {}).get(field, 1) not in (1, 0.1, 0.01):
        raise ValueError()
    return dict(field=field, low=low, high=high, label=label, unit=unit)


def adjusted(row, values, key, number):
    setting = adjustment(row)
    if not setting or setting["field"] not in values[key] or key != "pm1:0":
        raise ValueError()
    field = setting["field"]
    value = c.integer(number, setting["low"], setting["high"])
    return {mapping(row)[field]: round(value / row.get("scale", {}).get(field, 1))}
