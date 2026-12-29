"""Receive-only discovery for explicitly enrolled telemetry publishers on the B1 broker."""

import json
import math
import os
import re
import secrets
import sys
import time
from pathlib import Path

from . import catalog as c

# channel, MQTT device class, unit and accepted range. No templates or command topics.
SIGNALS = {
    "lux": ("illuminance", "lx", 0, 200000),
    "temperature": ("temperature", "°C", -80, 100),
    "humidity": ("humidity", "%", 0, 100),
    "co2": ("carbon_dioxide", "ppm", 0, 50000),
    "eco2": ("carbon_dioxide", "ppm", 0, 50000),
    "tvoc": ("volatile_organic_compounds_parts", "ppb", 0, 65000),
    "pm1": ("pm1", "µg/m³", 0, 3000),
    "pm25": ("pm25", "µg/m³", 0, 3000),
    "pm10": ("pm10", "µg/m³", 0, 3000),
    "pressure": ("atmospheric_pressure", "hPa", 300, 1200),
    "voltage": ("voltage", "V", 0, 500),
    "amps": ("current", "A", 0, 1000),
    "motion": ("motion", "", 0, 1),
    "playing": ("running", "", 0, 1),
    "reachable": ("connectivity", "", 0, 1),
    "opened": ("opening", "", 0, 1),
    "water": ("moisture", "", 0, 1),
    "button": ("button", "", 0, 1),
    "battery": ("battery", "%", 0, 100),
    "position": ("opening", "%", 0, 100),
    "setpoint": ("temperature", "°C", 4, 35),
    "power": ("power", "W", 0, 100000),
    "energy": ("energy", "kWh", 0, 999999),
    "link": ("signal_strength", "lqi", 0, 255),
}
FRESH = 90


def alias(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", value):
        raise ValueError()
    return value


def provision(root, op, name, project):
    from . import vault

    path = root / ("mqtt-" + alias(name))
    if op == "remove":
        path.unlink()
        return
    if (
        op != "add"
        or not re.fullmatch(r"[A-Za-z0-9ÄÖÜäöüß][\w .+-]{0,47}", project)
        or project != project.strip()
        or len(list(root.glob("mqtt-*"))) >= 32
    ):
        raise ValueError()
    # Reserve the name before writing so an existing publisher cannot be replaced.
    path.touch(exist_ok=False, mode=0o600)
    try:
        row = {
            "project": c.digest(project),
            "binding": secrets.token_hex(16),
            "password": secrets.token_hex(32),
        }
        vault.put(path, "registry", c.dump(row).encode())
        return row["password"]
    except Exception:
        path.unlink(missing_ok=True)
        raise


def value(channel, raw):
    _, unit, lo, hi = SIGNALS[channel]
    if not unit:
        if raw not in ("ON", "OFF"):
            raise ValueError()
        return raw == "ON"
    if not re.fullmatch(r"-?\d{1,6}(?:\.\d{1,5})?", raw) or not lo <= float(raw) <= hi:
        raise ValueError()
    return float(raw)


def reading(channel, number):
    _, unit, lo, hi = SIGNALS[channel]
    if not unit:
        return c.flag(number)
    if (
        type(number) not in (int, float)
        or not math.isfinite(number)
        or not lo <= number <= hi
    ):
        raise ValueError()
    return number


def config(name, channel, obj):
    device, unit, _, _ = SIGNALS[channel]
    c.fields(
        obj, ("name", "unique_id", "device_class", "unit_of_measurement", "state_topic")
    )
    if (
        obj["state_topic"] != f"b1/sensors/{name}/{channel}/state"
        or obj.get("unit_of_measurement", "") != unit
        or obj["device_class"] != device
    ):
        raise ValueError()
    # Human-readable payload names and IDs never become identities or instructions.
    return True


class Receivers:
    def __init__(self, root):
        self.root = root
        self.accounts = {}
        self.clear()

    def clear(self):
        self.claims = set()
        self.samples = {}

    def setup(self, users, acl):
        from . import vault

        self.accounts = {}
        self.clear()
        for path in sorted(self.root.glob("mqtt-*"))[:32]:
            name = alias(path.name[5:])
            row = json.loads(vault.read(path, "registry"))
            c.token(row["project"], 64)
            c.token(row["binding"])
            users.append(f"mqtt-{name}:" + c.token(row.pop("password"), 64))
            row["file"] = c.digest(path.read_bytes())
            self.accounts[name] = row
            acl.extend(
                [
                    "user mqtt-" + name,
                    f"topic write homeassistant/sensor/{name}/+/config",
                    f"topic write homeassistant/binary_sensor/{name}/+/config",
                    f"topic write b1/sensors/{name}/+/state",
                ]
            )

    def receive(self, bits, raw, retained):
        if len(bits) != 5 or bits[2] not in self.accounts or bits[3] not in SIGNALS:
            return
        name, channel = key = bits[2], bits[3]
        kind = "sensor" if SIGNALS[channel][1] else "binary_sensor"
        if bits[:2] == ["homeassistant", kind] and bits[-1] == "config":
            self.samples.pop(key, None)
            self.claims.discard(key)
            if raw and config(name, channel, json.loads(raw)):
                self.claims.add(key)
        elif (
            bits[:2] == ["b1", "sensors"]
            and bits[-1] == "state"
            and key in self.claims
            and not retained
        ):
            self.samples.pop(key, None)
            self.samples[key] = (time.monotonic(), value(channel, raw.decode("ascii")))

    def snapshot(self, project):
        c.token(project, 64)
        found = {}
        for name, account in self.accounts.items():
            path = self.root / ("mqtt-" + name)
            if (
                account["project"] != project
                or not path.is_file()
                or c.digest(path.read_bytes()) != account["file"]
            ):
                continue
            fields = {}
            for n, ch in sorted(self.claims):
                if n != name:
                    continue
                fields[ch] = None
                if (item := self.samples.get((name, ch))) and 0 <= (
                    age := time.monotonic() - item[0]
                ) <= FRESH:
                    fields[ch] = {"age": age, "value": item[1]}
            if fields:
                found[name] = {
                    "identity": c.digest(account["binding"]),
                    "fields": fields,
                }
        return found


if __name__ == "__main__":
    os.umask(0o077)
    try:
        op, name, project = sys.argv[1:]
        password = provision(Path("/registry"), op, name, project)
    except (OSError, ValueError):
        raise SystemExit("MQTT-Kennung, Projekt und Registrierung prüfen.") from None
    if password:
        print(
            "MQTT-Benutzer mqtt-" + name + "\nEinmalig angezeigtes Kennwort " + password
        )
    print("Zugang beim nächsten Start mit ./b1 offline-devices aktualisieren.")
