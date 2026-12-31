"""Separate TLS account for explicitly commissioned Zigbee2MQTT devices."""

import asyncio
import re
import ssl
import time

from ..nodes import catalog as c
from ..nodes.zigbee import ERRORS, decode, inventory
from .protocol import mapping, project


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


class Bridge:
    def __init__(self, account, rows):
        c.fields(account, ("host", "user", "password", "base"))
        if account:
            if c.address(account["host"]) != account["host"] or not all(
                isinstance(account[k], str) and 1 <= len(account[k]) <= 256 for k in ("user", "password")
            ):
                raise ValueError()
        self.account = account
        self.rows = {r["id"]: r for r in rows}
        self.base = account.get("base", "zigbee2mqtt")
        if not re.fullmatch("[a-zA-Z0-9_-]{1,48}", self.base):
            raise ValueError()
        self.client = None
        self.clear()

    def clear(self):
        self.targets, self.samples, self.offline, self.found = {}, {}, set(), set()
        self.generation = object()

    def receive(self, topic, payload, retained=False):
        if topic == self.base + "/bridge/devices":
            self.clear()
            names = inventory(payload)
            rows = decode(payload, 1024 * 1024)
            for item in rows:
                key = item.get("ieee_address")
                if key not in names or item.get("friendly_name") != names[key][0]:
                    continue
                desc = item["definition"]
                if desc.get("vendor") == "Tuya" or key in self.rows:
                    self.found.add(key)
                if key in self.rows and self.rows[key]["name"] == names[key][0]:
                    self.targets[key] = (self.base + "/" + names[key][0], properties(desc), c.digest(desc))
            return
        for key, (base, _, _) in self.targets.items():
            if topic == base + "/availability":
                self.samples.pop(key, None)
                self.offline.add(key)
                state = decode(payload, 1024)
                if state == "online" or isinstance(state, dict) and state.get("state") == "online":
                    self.offline.discard(key)
            elif topic == base and not retained and key not in self.offline:
                self.samples.pop(key, None)
                raw = decode(payload, 32768)
                if isinstance(raw, dict):
                    self.samples[key] = (time.monotonic(), raw)

    async def loop(self):
        import aiomqtt

        cfg = self.account
        while True:
            try:
                ctx = ssl.create_default_context(cafile="/config/zigbee.crt")
                async with aiomqtt.Client(
                    c.address(cfg["host"]),
                    8883,
                    username=cfg["user"],
                    password=cfg["password"],
                    tls_context=ctx,
                    timeout=4,
                    max_queued_incoming_messages=64,
                ) as client:
                    self.client = client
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
                self.clear()
            await asyncio.sleep(5)

    async def transfer(self, row, data):
        ident = row["id"]
        target = self.targets[ident]
        topic, props, _ = target
        generation = self.generation
        if ident in self.offline or not self.client:
            raise ValueError()
        stamp, raw = self.samples.get(ident, (-100, {}))
        if data:
            allowed(props, data, 2)
            suffix, message = "/set", data
        elif time.monotonic() - stamp < 30 and stamp >= 0:
            return project(row, raw)
        else:
            keys = [k for v in mapping(row).values() for k in (v if isinstance(v, list) else [v])]
            message = {k: "" for k in keys if k in props and props[k].get("access", 0) & 4}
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
                return project(row, raw)
            await asyncio.sleep(0.1)
        raise ValueError()
