"""Commissioned endpoints only. No target, topic, URL, or raw DP in a control request."""

import asyncio
import os
import re
import secrets
import time
from pathlib import Path

from ..nodes import catalog as c
from ..nodes import rpc
from ..nodes.zigbee import decode
from . import protocol as t
from . import transports, zigbee

CONFIG = Path("/config/devices.json")
BEACONS = Path("/beacons/wifi.json")
ID = "[a-zA-Z0-9]{6,40}"


def read_config(path):
    if not path.exists():
        return {}
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("Gerätekonfiguration nur für den Eigentümer lesbar halten.")
    with path.open("rb") as f:
        return c.fields(decode(f.read(131073), 131072), ("devices", "zigbee", "cloud"))


def config(path=CONFIG, local=Path("/znp")):
    cfg = read_config(path)
    if os.getenv("B1_ZNP_LOCAL") == "true":
        from ..nodes.znp import HOST, BASE, devices
        if "zigbee" in cfg or any(r["via"] == "zigbee" for r in cfg.get("devices", [])):
            raise ValueError("Bereits ein anderer Zigbee-Broker eingerichtet")
        account = local / "account.json"
        if account.is_symlink() or account.stat().st_mode & 0o077:
            raise ValueError()
        cfg["zigbee"] = decode(account.read_bytes(), 1024)
        if any(cfg["zigbee"][k] != v for k, v in dict(host=HOST, base=BASE, user="jarvis").items()):
            raise ValueError()
        cfg["devices"] = cfg.get("devices", []) + devices(local / "devices.json")
    return cfg


def validate(row):
    via = row["via"]
    extra = {
        "wifi": ("version", "ip"),
        "ble": ("mac", "uuid"),
        "mesh": ("version", "ip", "gateway", "node"),
        "gateway": ("version", "ip", "gateway", "node"),
        "zigbee": ("name",),
        "cloud": (),
    }
    c.fields(row, ("via", "id", "profile", "fields", "scale", "maximum", "model", "adjust", *extra[via]))
    if not re.fullmatch(r"[a-zA-Z0-9 ._()-]{1,48}", row.get("model", "Tuya")):
        raise ValueError()
    if not re.fullmatch("0x[0-9a-f]{16}" if via == "zigbee" else ID, row["id"]):
        raise ValueError()
    if via in ("wifi", "gateway", "mesh"):
        if c.address(row["ip"]) != row["ip"] or row["version"] not in ("3.1", "3.2", "3.3", "3.4", "3.5"):
            raise ValueError()
        if via != "wifi" and (
            not re.fullmatch(ID, row["gateway"]) or not re.fullmatch("[a-zA-Z0-9_-]{1,48}", row["node"])
        ):
            raise ValueError()
    if via == "ble" and (
        not re.fullmatch("(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", row["mac"]) or not re.fullmatch(ID, row["uuid"])
    ):
        raise ValueError()
    if via == "zigbee" and (
        not re.fullmatch(r"[\w .()-]{1,80}", row["name"]) or row["name"] in ("bridge", "set", "get")
    ):
        raise ValueError()
    t.mapping(row)
    t.maximum(row)
    t.adjustment(row)
    return identity(row)


def identity(row):
    # Same directory reservation on every configured route. The route and MAC
    # still participate in the board proof, so permissions cannot move with it.
    return c.digest(["tuya", row["id"]])


def announcements():
    try:
        with BEACONS.open("rb") as f:
            hints = decode(f.read(32769), 32768)
        targets = hints["targets"]
        if not 0 <= time.monotonic() - hints["at"] < 35 or not isinstance(targets, dict) or len(targets) > 128:
            return {}
        result = {}
        for key, record in targets.items():
            c.token(key, 64)
            if record is None:
                continue
            c.fields(record, ("id", "ip", "version"))
            row = dict(record, via="wifi", profile="observe")
            if identity(row) != key or not re.fullmatch(ID, row["id"]):
                raise ValueError()
            c.address(row["ip"])
            result[key] = row
        return result
    except (OSError, *zigbee.ERRORS):
        return {}


class Gateway:
    def __init__(self, cfg, *, cloud=False, ble=False):
        self.rows, self.tickets, self.ble_seen = {}, {}, set()
        self.fresh = {}
        self.cloud = cfg.get("cloud") if cloud else None
        if self.cloud:
            c.fields(self.cloud, ("region", "client", "secret"))
            if (
                self.cloud["region"] not in ("eu", "eu-w", "us", "us-e", "cn", "sg", "in")
                or not self.cloud["client"]
                or not self.cloud["secret"]
            ):
                raise ValueError()
        endpoints, seen = set(), set()
        for row in cfg.get("devices", []):
            key = validate(row)
            via = row["via"]
            address = (row.get("ip") or row.get("mac") or row.get("name") or row["id"], row.get("node"))
            if row["id"] in seen or key in self.rows or address in endpoints or len(endpoints) >= 128:
                raise ValueError()
            endpoints.add(address)
            seen.add(row["id"])
            if via == "cloud" and cloud and not self.cloud:
                raise ValueError()
            if (via == "cloud" and not self.cloud) or (via == "ble" and not ble):
                continue
            self.rows[key] = row
        self.reserved = {c.digest(["tuya", key]) for key in seen}
        self.fixed_ips = {r["ip"] for r in cfg.get("devices", []) if "ip" in r}
        devices = [row for row in self.rows.values() if row["via"] == "zigbee"]
        if "zigbee" in cfg and not cfg["zigbee"]:
            raise ValueError()
        self.bridge = zigbee.Bridge(cfg["zigbee"], devices) if devices or "zigbee" in cfg else None

    def summary(self, row):
        via = row["via"]
        ready = via != "zigbee" or self.bridge.ready(row["id"])
        return dict(
            via=t.VIA[via], profile=t.PROFILES[row["profile"]], ready=ready, auth=via not in ("cloud", "zigbee")
        )

    def wizard(self, key, hints):
        row = hints[key]
        return (
            key not in self.reserved
            and row["version"] in ("3.4", "3.5")
            and row["ip"] not in self.fixed_ips
            and sum(r["ip"] == row["ip"] for r in hints.values()) == 1
        )

    def resolve(self, key, profile=None):
        if key in self.rows:
            return self.rows[key]
        hints = announcements()
        if profile not in t.WIZARD or not self.wizard(key, hints):
            raise ValueError()
        row = dict(hints[key], profile=profile)
        if validate(row) != key:
            raise ValueError()
        return row

    def discover(self):
        result = {
            key: dict(
                id=key,
                via=row["via"],
                profile=row["profile"],
                ready=self.summary(row)["ready"],
                auth=self.summary(row)["auth"],
            )
            for key, row in self.rows.items()
        }
        hints = announcements()
        live = set(self.ble_seen)
        for key, hint in hints.items():
            if key in self.reserved:
                row = self.rows.get(key)
                if (row and row["via"] == "wifi" and row["ip"] == hint["ip"]
                        and row["version"] == hint["version"]
                        and sum(r["ip"] == row["ip"] for r in hints.values()) == 1):
                    live.add(key)
                continue
            live.add(key)
            can_pair = self.wizard(key, hints)
            result.setdefault(
                key, dict(id=key, via="wifi", profile="observe", ready=can_pair, wizard=can_pair, auth=True)
            )
        if self.bridge:
            for address in sorted(self.bridge.found):
                key = c.digest(["tuya", address])
                result.setdefault(key, dict(id=key, via="zigbee", profile="observe", ready=False, auth=False))
        for key, hint in result.items():
            hint.setdefault("wizard", False)
            if hint["ready"]:
                hint["proof"] = self.board(self.rows.get(key) or hints[key])["fingerprint"]
            if hint["via"] == "zigbee":
                hint["online"] = hint["ready"] and self.bridge.online(self.rows[key]["id"])
            else:
                hint["online"] = key in live or 0 <= time.monotonic() - self.fresh.get(key, -100) < 60
        return {"devices": list(result.values())[:128]}

    def board(self, row):
        stamp = controls = None
        setting = t.adjustment(row)
        if row["via"] == "zigbee":
            _, props, descriptor = self.bridge.targets[row["id"]]
            stamp = [descriptor, self.bridge.account["host"], self.bridge.base]
            controls = zigbee.controls(row, props)
            if not controls["adjust"]:
                setting = None
        elif row["via"] == "cloud":
            stamp = [self.cloud["client"], self.cloud["region"]]
        summary = self.summary(row)
        discovery = None
        if row["via"] == "wifi" and identity(row) not in self.rows:
            # Wizard announcements describe a read-only device even after pairing.
            discovery = c.digest([dict(row, profile="observe"), None])
        return dict(
            model=row.get("model", summary["profile"]),
            gen=summary["via"],
            auth=summary["auth"],
            profile=row["profile"],
            adjust=setting,
            controls=controls,
            fingerprint=c.digest([row, stamp]),
            discovery=discovery,
        )

    async def transfer(self, row, password, data=None):
        if row["via"] == "zigbee":
            result = await self.bridge.transfer(row, data)
        else:
            result = await transports.execute(
                row, password, data, self.cloud if row["via"] == "cloud" else None
            )
        self.fresh[identity(row)] = time.monotonic()
        return result

    async def request(self, op, args):
        async with asyncio.timeout(17):
            if op == "discover":
                c.fields(args, ())
                return self.discover()
            if op == "verify":
                # Validate the current route for scheduling, without querying the device.
                c.fields(args, ("id", "board"))
                key = c.token(args["id"], 64)
                row = self.resolve(key, args["board"]["profile"])
                if not self.summary(row)["ready"] or self.board(row) != args["board"]:
                    raise ValueError()
                return {"valid": True}
            if op == "apply":
                c.fields(args, ("ticket",))
                expires, row, board, password, data, generation = self.tickets.pop(c.token(args["ticket"], 48))
                if (
                    time.monotonic() >= expires
                    or self.resolve(identity(row), row["profile"]) != row
                    or self.board(row) != board
                    or generation is not None
                    and self.bridge.generation is not generation
                ):
                    raise ValueError()
                values = await self.transfer(row, password, data)
                if self.board(row) != board:
                    raise ValueError()
                return dict(board=board, values=values)
            if op not in ("inspect", "prepare"):
                raise ValueError()
            c.fields(
                args,
                ("id", "board", "password")
                + (("expected",) if op == "inspect" else ("key", "on", "brightness", "number")),
            )
            key = c.token(args["id"], 64)
            pairing = args["board"] is None
            expected = args.get("expected") or {}
            profile = expected.get("choice") if pairing else args["board"]["profile"]
            row = self.resolve(key, profile)
            board = self.board(row)
            password = args["password"]
            if board["auth"]:
                if not re.fullmatch("[!-~]{16}", password):
                    raise ValueError()
            elif password != "":
                raise ValueError()
            if pairing:
                wizard = key not in self.rows
                source = dict(row, profile="observe") if wizard else row
                proof = self.board(source)["fingerprint"]
                if op != "inspect" or expected != dict(
                    self.summary(source), proof=proof, wizard=wizard, choice=row["profile"] if wizard else None
                ):
                    raise ValueError()
            elif args["board"] != board:
                raise ValueError()
            generation = self.bridge.generation if row["via"] == "zigbee" else None
            values = await self.transfer(row, password)
            if board != self.board(row):
                raise ValueError()
            if op == "inspect":
                return dict(board=board, values=values)
            key = args["key"]
            if values[key]["fault"] or len(self.tickets) >= 16:
                raise ValueError()
            if "number" in args:
                if "on" in args or "brightness" in args:
                    raise ValueError()
                data = t.adjusted(row, values, key, args["number"])
            else:
                if "on" not in values[key]:
                    raise ValueError()
                data = t.changes(row, key, args["on"], args.get("brightness"))
            if generation is not None:
                zigbee.allowed(self.bridge.targets[row["id"]][1], data, 2)
            ticket = secrets.token_hex(24)
            self.tickets[ticket] = (time.monotonic() + 2, row, board, password, data, generation)
            asyncio.get_running_loop().call_later(2, self.tickets.pop, ticket, None)
            return dict(values=values, ticket=ticket)

    async def bluetooth(self):
        from bleak import BleakScanner
        from tuya_ble.const import MANUFACTURER_DATA_ID, SERVICE_UUID

        known = {row["mac"]: key for key, row in self.rows.items() if row["via"] == "ble"}
        while True:
            try:
                ads = await BleakScanner.discover(timeout=4, return_adv=True)
                self.ble_seen = {
                    known[mac]
                    for mac, (_, adv) in ads.items()
                    if mac in known and SERVICE_UUID in adv.service_data and MANUFACTURER_DATA_ID in adv.manufacturer_data
                }
            except Exception:
                self.ble_seen = set()
            await asyncio.sleep(25)


async def main():
    ble = os.getenv("B1_TUYA_BLE") == "true"
    gw = Gateway(config(), cloud=os.getenv("B1_TUYA_CLOUD") == "true", ble=ble)
    services = [rpc.serve("tuya", gw.request)]
    if gw.bridge:
        services.append(gw.bridge.loop())
    if ble:
        services.append(gw.bluetooth())
    await asyncio.gather(*services)


if __name__ == "__main__":
    asyncio.run(main())
