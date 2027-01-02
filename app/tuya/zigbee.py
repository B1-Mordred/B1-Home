"""Separate TLS account for explicitly commissioned Zigbee2MQTT devices."""

import asyncio
import os
import re
import ssl
import time

from ..nodes import catalog as c
from ..nodes.zigbee import ERRORS, decode, inventory
from .protocol import ZIGBEE, mapping, project


def properties(definition):
    result = {}

    def visit(items, depth):
        if depth > 3 or len(items) > 128:
            raise ValueError()
        for item in items:
            if "features" in item and item.get("type") in ("light", "switch", "cover", "climate"):
                visit(item["features"], depth + 1)
            prop = item.get("property")
            if not prop:
                continue
            if prop in result:
                raise ValueError()
            result[prop] = item

    visit(definition["exposes"], 0)
    return result


def allowed(props, data, bit):
    for key in data:
        item = props[key]
        access = c.integer(item["access"], 0, 7)
        if not access & 1 or not access & bit:
            raise ValueError()
        if key == "brightness":
            if (
                item.get("type") != "numeric"
                or item.get("value_max") != 254
                or bit == 2
                and data[key] < item.get("value_min", 0)
            ):
                raise ValueError()
        elif re.fullmatch("state(?:_l[1-8])?", key):
            if (item.get("type"), item.get("value_on"), item.get("value_off")) != ("binary", "ON", "OFF"):
                raise ValueError()
        elif key in ("position", "occupied_heating_setpoint") and bit == 2:
            if (
                item.get("type") != "numeric"
                or item.get("unit") != ("%" if key == "position" else "°C")
                or not item["value_min"] <= data[key] <= item["value_max"]
            ):
                raise ValueError()
        elif bit == 2:
            raise ValueError()


def controls(row, props):
    """Report writes supported by this inventory separately from readable state."""
    fields = mapping(row)
    outputs = fields.get("on", [])
    if not isinstance(outputs, list):
        outputs = [outputs]
    kind = "light" if "brightness" in fields else "switch"

    def writable(prop):
        try:
            item = props[prop]
            allowed(props, {prop: item.get("value_min", 0)}, 2)
        except ERRORS:
            return False
        return True

    return dict(
        switches=[f"{kind}:{i}" for i, prop in enumerate(outputs) if writable(prop)],
        brightness=writable(fields["brightness"]) if "brightness" in fields else False,
        adjust=writable(fields[row["adjust"]]) if row.get("adjust") else False,
    )


# Ratios from the announced wire unit to the public measurement in protocol.py.
UNITS = {
    "watts": {"W": 1, "kW": 1000},
    "wh": {"Wh": 1, "kWh": 1000},
    "volts": {"V": 1, "mV": 0.001},
    "amps": {"A": 1, "mA": 0.001},
    "temperature": {"°C": 1}, "setpoint": {"°C": 1},
    "battery": {"%": 1}, "humidity": {"%": 1}, "position": {"%": 1},
    "lux": {"lx": 1}, "co2": {"ppm": 1},
    "pm25": {"µg/m³": 1, "μg/m³": 1, "µg/m3": 1, "μg/m3": 1, "ug/m3": 1},
}


def readings(row, props, raw):
    """Use only readable, declared properties from the current inventory."""
    fields, values, scales = mapping(row), {}, dict(row.get("scale", {}))
    observe = row["profile"] == "observe"
    for field, prop in ZIGBEE.items():
        if field == "on" or not observe and field not in fields:
            continue
        if prop not in raw or prop not in props:
            continue
        item = props[prop]
        if not c.integer(item.get("access", 0), 0, 7) & 1:
            continue
        if field in UNITS:
            factor = UNITS[field].get(item.get("unit"))
            if item.get("type") != "numeric" or factor is None or scales.get(field, factor) != factor:
                continue
            if field in fields:
                scales[field] = factor
        elif field == "brightness":
            allowed(props, {prop: raw[prop]}, 1)
        elif not (item.get("type") == "binary" and item.get("value_on") is True
                  and item.get("value_off") is False):
            continue
        values[prop] = raw[prop]
    switches = fields.get("on", [])
    if not isinstance(switches, list):
        switches = [switches]
    for prop in raw:
        if not observe and prop not in switches:
            continue
        if prop in props and re.fullmatch("state(?:_l[1-8])?", prop):
            item = props[prop]
            if not c.integer(item.get("access", 0), 0, 7) & 1:
                continue
            allowed(props, {prop: raw[prop]}, 1)
            values[prop] = {"ON": True, "OFF": False}[raw[prop]] if observe else raw[prop]
    return project(dict(row, scale=scales), values)


class Bridge:
    def __init__(self, account, rows):
        c.fields(account, ("host", "user", "password", "base"))
        if account:
            if c.address(account["host"]) != account["host"] or not all(
                isinstance(account[k], str) and 1 <= len(account[k]) <= 256 for k in ("user", "password")
            ):
                raise ValueError()
        # tuya-on and the actual gateway must validate the same pinned CA.
        self.local = os.getenv("B1_ZNP_LOCAL") == "true"
        ca_path = "/znp/ca.crt" if self.local else "/config/zigbee.crt"
        self.tls = ssl.create_default_context(cafile=ca_path) if account else None
        self.running = not self.local
        self.account = account
        self.rows = {r["id"]: r for r in rows}
        self.base = account.get("base", "zigbee2mqtt")
        if not re.fullmatch("[a-zA-Z0-9_-]{1,48}", self.base):
            raise ValueError()
        self.client = None
        self.offline = set()
        self.availability = {self.base + "/" + r["name"] + "/availability": key
                             for key, r in self.rows.items()}
        self.clear()

    def clear(self):
        # Clearing transient inventory cannot undo an explicit offline event.
        self.targets, self.samples, self.found = {}, {}, set()
        self.generation = object()

    def ready(self, ident):
        return self.running and self.client is not None and ident in self.targets and ident not in self.offline

    def online(self, ident):
        sample = self.samples.get(ident)
        return self.ready(ident) and sample is not None and 0 <= time.monotonic() - sample[0] < 60

    def receive(self, topic, payload, retained=False):
        if self.local and topic == self.base + "/bridge/state":
            self.running = False
            self.samples.clear()
            self.generation = object()
            self.running = decode(payload, 1024)["state"] == "online"
            return
        if topic == self.base + "/bridge/devices":
            self.clear()
            names = inventory(payload)
            rows = decode(payload, 1024 * 1024)
            for item in rows:
                key = item.get("ieee_address")
                if key not in names or item.get("friendly_name") != names[key][0]:
                    continue
                desc = item["definition"]
                if self.local or desc.get("vendor") == "Tuya" or key in self.rows:
                    self.found.add(key)
                if key in self.rows and self.rows[key]["name"] == names[key][0]:
                    self.targets[key] = (self.base + "/" + names[key][0], properties(desc), c.digest(desc))
            return
        if topic in self.availability:
            key = self.availability[topic]
            self.samples.pop(key, None)
            self.offline.add(key)
            state = decode(payload, 1024)
            if state == "online" or isinstance(state, dict) and state.get("state") == "online":
                self.offline.discard(key)
            return
        for key, (base, _, _) in self.targets.items():
            if self.running and topic == base and not retained and key not in self.offline:
                self.samples.pop(key, None)
                raw = decode(payload, 32768)
                if isinstance(raw, dict):
                    self.samples[key] = (time.monotonic(), raw)

    async def loop(self):
        import aiomqtt

        cfg = self.account
        while True:
            try:
                async with aiomqtt.Client(
                    c.address(cfg["host"]),
                    8883,
                    username=cfg["user"],
                    password=cfg["password"],
                    tls_context=self.tls,
                    timeout=4,
                    max_queued_incoming_messages=64,
                ) as client:
                    self.client = client
                    if self.local:
                        await client.subscribe(self.base + "/bridge/state")
                    await client.subscribe(self.base + "/bridge/devices")
                    for row in self.rows.values():
                        await client.subscribe(self.base + "/" + row["name"])
                        await client.subscribe(self.base + "/" + row["name"] + "/availability")
                    async for msg in client.messages:
                        try:
                            self.receive(str(msg.topic), msg.payload, msg.retain)
                        except ERRORS:
                            if str(msg.topic) == self.base + "/bridge/devices":
                                self.clear()
            except (OSError, aiomqtt.MqttError, *ERRORS):
                pass
            finally:
                self.client = None
                self.running = not self.local
                self.clear()
            await asyncio.sleep(5)

    async def transfer(self, row, data):
        ident = row["id"]
        target = self.targets[ident]
        topic, props, _ = target
        generation = self.generation
        if not self.ready(ident):
            raise ValueError()
        stamp, raw = self.samples.get(ident, (-100, {}))
        if data:
            allowed(props, data, 2)
            # A timeout or interrupted publish leaves the physical state unknown.
            # A later inspect must never re-stamp the value from before the write.
            self.samples.pop(ident, None)
            suffix, message = "/set", data
        elif 0 <= time.monotonic() - stamp < 30 and stamp >= 0:
            return readings(row, props, raw)
        else:
            keys = [k for v in mapping(row).values() for k in (v if isinstance(v, list) else [v])]
            if row["profile"] == "observe":
                keys.extend(k for k in props if k == "brightness" or re.fullmatch("state(?:_l[1-8])?", k))
            message = {k: "" for k in keys
                       if k in props and (c.integer(props[k].get("access", 0), 0, 7) & 5) == 5}
            if not message:
                raise ValueError()
            allowed(props, message, 4)
            suffix = "/get"
        start = time.monotonic()
        await self.client.publish(topic + suffix, c.dump(message), qos=0, retain=False)
        for _ in range(60):
            if generation is not self.generation or ident in self.offline:
                raise ValueError()
            stamp, raw = self.samples.get(ident, (-1, {}))
            if stamp >= start and all(raw.get(k) == v for k, v in (data or {}).items()):
                return readings(row, props, raw)
            await asyncio.sleep(0.1)
        raise ValueError()
