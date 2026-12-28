"""A small adapter language for anonymous environmental sensor JSON.

Only trusted application code controls transport. No strings from an advertisement
are ever used as URLs, expressions, credentials, file names or model instructions.
"""

import json
import math
import re

from ..nodes import catalog as c

VERSION = 1
READ_SPACING = 10
PATHS = (
    "/status",
    "/api/status",
    "/data.json",
    "/sensors",
    "/api/sensors",
    "/measurements",
    "/api/v1/sensors",
    "/measures/current",
    "/rpc/Shelly.GetStatus",
)
# Unit, plausible working interval (in the destination unit), human-readable name.
OUTPUTS = {
    "temperature": ("°C", -80, 100, "Temperatur"),
    "humidity": ("%", 0, 100, "Luftfeuchte"),
    "pressure": ("hPa", 300, 1200, "Luftdruck"),
    "co2": ("ppm", 0, 50000, "CO₂"),
    "pm25": ("µg/m³", 0, 3000, "Feinstaub PM2,5"),
    "lux": ("lx", 0, 200000, "Helligkeit"),
}
UNITS = {
    "C": "temperature",
    "F": "temperature",
    "K": "temperature",
    "%": "humidity",
    "Pa": "pressure",
    "hPa": "pressure",
    "ppm": "co2",
    "ug/m3": "pm25",
    "lx": "lux",
}
ALIASES = {
    "C": ("tc", "tempc", "temperaturec", "celsius", "atmp"),
    "F": ("tf", "tempf", "temperaturef", "fahrenheit"),
    "%": ("rhum", "rh", "humidity", "relativehumidity"),
    "Pa": ("pressurepa",),
    "hPa": ("pressurehpa", "hpa"),
    "ppm": ("co2", "rco2", "co2ppm"),
    "ug/m3": ("pm25", "pm02"),
    "lx": ("lux", "illuminance"),
}
IDENTITIES = ("mac", "serial", "serialno", "serialnumber", "deviceid")
FAMILY = re.compile(r"[a-z][a-z0-9_-]{1,39}")
SEGMENT = re.compile(r"[A-Za-z][A-Za-z0-9_:-]{0,39}")
SERIAL = re.compile(r"[a-f0-9]{12}")
# Local protocol excerpts. Examples are synthetic and never used as measurements.
BUILTINS = (
    {
        "family": "shellyplusht",
        "path": "/rpc/Shelly.GetStatus",
        "sample": {
            "sys": {"mac": "001122334455"},
            "temperature:0": {"tC": 21, "tF": 69.8},
            "humidity:0": {"rh": 43},
        },
    },
    {
        "family": "airgradient",
        "path": "/measures/current",
        "sample": {
            "serialno": "001122334455",
            "atmp": 21,
            "rhum": 43,
            "rco2": 620,
            "pm02": 7,
        },
    },
)


def strict_json(data):
    def pairs(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError()
        return obj

    def invalid(_):
        raise ValueError()

    return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid)


def number(n):
    if type(n) not in (int, float) or not math.isfinite(n) or abs(n) > 1e8:
        raise ValueError()
    return n


def serial(value):
    if not isinstance(value, str):
        raise TypeError()
    if re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", value):
        value = value.replace(":", "")
    value = value.lower()
    if not SERIAL.fullmatch(value) or value in ("0" * 12, "f" * 12):
        raise ValueError()
    return c.digest(value)


def dotted(key):
    if (
        not isinstance(key, str)
        or not 1 <= len(key.split(".")) <= 4
        or not all(SEGMENT.fullmatch(s) for s in key.split("."))
    ):
        raise ValueError()
    return key


def validate(doc):
    c.fields(doc, ("family", "path", "identity", "fields"))
    if not FAMILY.fullmatch(doc["family"]) or doc["path"] not in PATHS:
        raise ValueError()
    keys = [dotted(doc["identity"])]
    if keys[0].split(".")[-1].lower().replace("_", "") not in IDENTITIES:
        raise ValueError()
    fields = doc["fields"]
    if not isinstance(fields, list) or not 1 <= len(fields) <= 12:
        raise ValueError()
    for entry in fields:
        c.fields(entry, ("key", "unit"))
        key = dotted(entry["key"])
        if entry["unit"] not in UNITS or any(
            k == key or k.startswith(key + ".") or key.startswith(k + ".") for k in keys
        ):
            raise ValueError()
        keys.append(key)
    return doc


def describe(raw):
    """Reduce a local example to a reusable contract. Do not retain example values."""
    c.fields(raw, ("family", "path", "sample", "units"))
    units = raw.get("units", {})
    if not isinstance(units, dict) or len(c.dump(raw)) > 8192:
        raise ValueError()
    fields = []
    ids = []

    def visit(obj, prefix=""):
        if not isinstance(obj, dict) or len(obj) > 40:
            raise ValueError()
        for name, value in sorted(obj.items()):
            if not SEGMENT.fullmatch(name):
                raise ValueError()
            key = dotted(prefix + name)
            token = name.lower().replace("_", "")
            if isinstance(value, dict):
                visit(value, key + ".")
            elif token in IDENTITIES:
                serial(value)
                ids.append(key)
            else:
                number(value)
                known = next(
                    (u for u, names in ALIASES.items() if token in names), None
                )
                unit = units.get(key, known)
                if unit is None or known and unit != known:
                    raise ValueError()
                fields.append({"key": key, "unit": unit})

    visit(raw["sample"])
    if len(ids) != 1 or not set(units) <= {v["key"] for v in fields}:
        raise ValueError()
    return validate(
        {
            "family": raw["family"],
            "path": raw["path"],
            "identity": ids[0],
            "fields": fields,
        }
    )


def choices(doc):
    return [
        {"index": i, "unit": v["unit"], "output": UNITS[v["unit"]]}
        for i, v in enumerate(validate(doc)["fields"])
    ]


def program(doc, mapping):
    options = choices(doc)
    if not isinstance(mapping, list) or not 1 <= len(mapping) <= len(OUTPUTS):
        raise ValueError()
    expected = {f["output"] for f in options}
    used = set()
    for step in mapping:
        c.fields(step, ("index", "output"))
        idx = c.integer(step["index"], 0, len(options) - 1)
        if options[idx]["output"] != step["output"] or step["output"] in used:
            raise ValueError()
        used.add(step["output"])
    if used != expected:
        raise ValueError()
    return {"version": VERSION, "document": doc, "mapping": mapping}


def check(plan):
    if (
        plan != program(plan["document"], plan["mapping"])
        or type(plan["version"]) is not int
    ):
        raise ValueError()
    return plan


def fallback(doc):
    selected = {}
    for entry in choices(doc):
        output = entry["output"]
        if output not in selected or entry["unit"] in ("C", "hPa"):
            selected[output] = {"output": output, "index": entry["index"]}
    return program(doc, list(selected.values()))


def lookup(data, key):
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            raise ValueError()
        data = data[part]
    return data


def measurements(plan, data, identity):
    doc = check(plan)["document"]
    if serial(lookup(data, doc["identity"])) != identity:
        raise ValueError()
    result = {}
    for step in plan["mapping"]:
        field = doc["fields"][step["index"]]
        v = number(lookup(data, field["key"]))
        unit = field["unit"]
        if unit == "Pa":
            v /= 100
        elif unit == "K":
            v -= 273.15
        elif unit == "F":
            v = (v - 32) * 5 / 9
        target = step["output"]
        _, lo, hi, _ = OUTPUTS[target]
        if not lo - 1e-8 <= v <= hi + 1e-8:
            raise ValueError()
        result[target] = round(v, 3)
    return result


def display(plan):
    check(plan)
    return [
        plan["document"]["fields"][m["index"]]["key"]
        + " → "
        + OUTPUTS[m["output"]][3]
        + " ("
        + OUTPUTS[m["output"]][0]
        + ")"
        for m in plan["mapping"]
    ]
