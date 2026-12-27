"""Offline simulation and selection of a strictly typed field mapping."""

import asyncio

import aiohttp

from .. import knowledge
from ..nodes import catalog as c
from . import protocol as v

SCHEMA = {
    "type": "object",
    "properties": {
        "mapping": {
            "type": "array",
            "minItems": 1,
            "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer", "minimum": 0, "maximum": 11},
                    "output": {"type": "string", "enum": list(v.OUTPUTS)},
                },
                "required": ["index", "output"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["mapping"],
    "additionalProperties": False,
}


async def design(planner, doc):
    options = [{"index": f["index"], "unit": f["unit"]} for f in v.choices(doc)]
    try:
        # The model receives enumerated options only, never raw metadata or sample text.
        answer = await asyncio.wait_for(
            planner.model(
                "fast",
                "Entwirf einen JSON-Leseadapter. Ordne Messgrößen anhand der Einheiten zu. "
                "Wähle für jede vorhandene Messgröße genau ein Feld. "
                "Bevorzuge direkt gemessene Celsius und hPa vor einer Umrechnung. "
                "Gib mapping als Liste von index und output zurück. Alle Ausgaben abdecken.",
                c.dump(options),
                SCHEMA,
            ),
            50,
        )
        c.fields(answer, ("mapping",))
        return v.program(doc, answer["mapping"]), "Modell"
    except (
        *knowledge.UNAVAILABLE,
        IndexError,
        AttributeError,
        RuntimeError,
        OverflowError,
    ):
        return v.fallback(doc), "Regeln"


def set_value(obj, key, value):
    *parts, last = key.split(".")
    for part in parts:
        obj = obj.setdefault(part, {})
    obj[last] = value


def simulate(plan):
    """Build fresh positive and negative fixtures per field, including scale and identity."""
    doc = v.check(plan)["document"]
    unit_id = "001122334455"
    identity = v.serial(unit_id)
    count = 0

    def fixture(fraction):
        body = {}
        set_value(body, doc["identity"], unit_id)
        expected = {}
        for row in doc["fields"]:
            unit = row["unit"]
            signal = v.UNITS[unit]
            _, lo, hi, _ = v.OUTPUTS[signal]
            value = lo + (hi - lo) * fraction
            expected[signal] = round(value, 3)
            raw = {"F": 1.8 * value + 32, "K": value + 273.15, "Pa": value * 100}.get(
                unit, value
            )
            set_value(body, row["key"], raw)
        return body, expected

    for fraction in (0, 0.25, 0.5, 1):
        body, expected = fixture(fraction)
        if v.measurements(plan, body, identity) != expected:
            raise ValueError()
        count += 1

    def reject(obj):
        try:
            v.measurements(plan, obj, identity)
        except ValueError:
            return
        raise ValueError("Fehlerhafte Messung akzeptiert")

    reject({})
    reject([])
    body, _ = fixture(0.5)
    set_value(body, doc["identity"], "112233445566")
    reject(body)
    count += 3
    for step in plan["mapping"]:
        key = doc["fields"][step["index"]]["key"]
        for bad in (
            None,
            False,
            "21.0",
            {},
            [],
            float("nan"),
            float("inf"),
            -1000000,
            1000000,
        ):
            body, _ = fixture(0.5)
            set_value(body, key, bad)
            reject(body)
            count += 1
        body, _ = fixture(0.5)
        prefix, _, last = key.rpartition(".")
        del (v.lookup(body, prefix) if prefix else body)[last]
        reject(body)
        count += 1
    return {"passed": count, "digest": c.digest(plan)}


async def test(plan):
    async with (
        aiohttp.ClientSession(
            connector=aiohttp.UnixConnector(path=knowledge.LAB),
            trust_env=False,
            timeout=aiohttp.ClientTimeout(total=6),
        ) as client,
        client.post(
            "http://local/adapter-test", json=plan, allow_redirects=False
        ) as response,
    ):
        if response.status != 200:
            raise ValueError()
        report = await response.json()
        if report != {
            "digest": c.digest(plan),
            "passed": 7 + 10 * len(plan["mapping"]),
        }:
            raise ValueError()
        return report
