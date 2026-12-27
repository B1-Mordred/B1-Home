"""Small LAN sidecar. Only fixed WLED resources on configured or verified LAN endpoints."""

import asyncio
import json
import os
import re
import time

import aiohttp

from ..nodes import catalog as c
from ..nodes import rpc
from . import mdns
from . import protocol as v

LIMIT = 128 * 1024


def devices(raw):
    targets = {}
    for pair in raw.split(","):
        key, ip = pair.split("=")
        key = v.ident(key)
        address = c.address(ip)
        if key in targets or address in targets.values() or len(targets) >= 32:
            raise ValueError()
        targets[key] = address
    return targets


async def exchange(ip, path, body=None):
    if path not in ("/json/si", "/json/state", "/json/eff") or (
        body is not None and path != "/json/state"
    ):
        raise ValueError()
    async with (
        aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=1.25, connect=0.6),
            cookie_jar=aiohttp.DummyCookieJar(),
            trust_env=False,
            auto_decompress=False,
            headers={"Accept-Encoding": "identity"},
        ) as http,
        http.request(
            "GET" if body is None else "POST",
            f"http://{c.address(ip)}{path}",
            json=body,
            allow_redirects=False,
        ) as response,
    ):
        if (
            response.status != 200
            or response.content_type != "application/json"
            or response.headers.get("Content-Encoding")
        ):
            raise ValueError()
        data = bytearray()
        async for chunk in response.content.iter_chunked(4096):
            if len(data) + len(chunk) > LIMIT:
                raise ValueError()
            data.extend(chunk)
        result = json.loads(data)
        if path == "/json/eff" and isinstance(result, list):
            return result
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError()
        return result


def effects(raw, count):
    if not isinstance(raw, list) or len(raw) > 256:
        raise ValueError()
    return [
        {"id": i, "name": label}
        for i, label in enumerate(raw[:count])
        if isinstance(label, str)
        and label.isprintable()
        and 0 < len(label) <= 64
        and label.strip()
        and label != "RSVD"
    ]


async def probe(mac, ip):
    info = await exchange(ip, "/json/si")
    board = v.identity(info["info"])
    v.status(info["state"])
    if board["mac"] != mac:
        raise ValueError()
    try:
        available = effects(await exchange(ip, "/json/eff"), board["effects"])
    except (OSError, ValueError, aiohttp.ClientError, RecursionError):
        available = []
    return {"device": "mdns-" + mac, "board": board, "available": available}


class Directory:
    """Replace the entire catalogue after a fresh round, never learn addresses via RPC."""

    def __init__(self, path=mdns.SNAPSHOT):
        self.path = path
        self.last = None
        self.status = "waiting"
        self.entries = {}
        self.addresses = {}

    def fresh(self):
        return (
            self.last is not None and 0 <= time.monotonic() - self.last < mdns.MAX_AGE
        )

    def snapshot(self):
        if not self.fresh():
            return {"status": "waiting", "found": []}
        return {"status": self.status, "found": list(self.entries.values())}

    async def refresh(self):
        with self.path.open("rb") as f:
            report = json.loads(f.read(4097))
        stamp = report["at"]
        if (
            type(stamp) not in (int, float)
            or not 0 <= time.monotonic() - stamp < mdns.MAX_AGE
            or self.last is not None
            and stamp <= self.last
        ):
            return
        targets = report["targets"]
        if (
            report["status"] not in ("ready", "error", "interface")
            or not isinstance(targets, dict)
            or len(targets) > mdns.MAX_LIGHTS
            or len(set(targets.values())) != len(targets)
        ):
            raise ValueError()
        for mac, ip in targets.items():
            if not re.fullmatch("[a-f0-9]{12}", mac) or c.address(ip) != ip:
                raise ValueError()
        pending = list(targets.items())
        limit = asyncio.Semaphore(4)

        async def verify(mac, ip):
            async with limit:
                return await probe(mac, ip)

        verified = await asyncio.gather(
            *(verify(*x) for x in pending), return_exceptions=True
        )
        self.entries = {
            mac: r
            for (mac, _), r in zip(pending, verified, strict=True)
            if isinstance(r, dict)
        }
        self.addresses = {mac: targets[mac] for mac in self.entries}
        self.last = stamp
        self.status = report["status"] if not targets or self.entries else "unverified"

    async def watch(self):
        while True:
            try:
                await self.refresh()
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                pass
            await asyncio.sleep(2)

    async def lifetime(self, app):
        task = asyncio.create_task(self.watch())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class Gateway:
    def __init__(self, targets, directory=None):
        self.directory = directory
        self.targets = targets
        self.locks = {key: asyncio.Lock() for key in targets}
        self.serial = dict.fromkeys(targets, 0)

    async def request(self, op, args):
        if op == "discover":
            c.fields(args, ())
            return (
                self.directory.snapshot()
                if self.directory
                else {"status": "disabled", "found": []}
            )
        device = v.ident(args["device"])
        expected = args.get("mac")
        if device not in self.targets:
            if not self.directory or not re.fullmatch("mdns-[a-f0-9]{12}", device):
                raise ValueError()
            if expected and expected != device[5:]:
                raise ValueError()
            expected = device[5:]

        def address():
            fixed = self.targets.get(device)
            if expected and self.directory and self.directory.fresh():
                return self.directory.addresses.get(expected, fixed)
            return fixed

        ip = address()
        if not ip:
            raise ValueError()
        key = "mdns-" + expected if expected else device
        if key not in self.locks:
            if len(self.locks) >= 128:
                for old in list(self.locks):
                    if old not in self.targets and not self.locks[old].locked():
                        del self.locks[old], self.serial[old]
            if len(self.locks) >= 128:
                raise ValueError()
            self.locks[key] = asyncio.Lock()
            self.serial[key] = 0
        lock = self.locks[key]
        if op == "off":
            self.serial[key] += 1
        elif lock.locked():
            raise ValueError()
        version = self.serial[key]
        async with lock:
            async with asyncio.timeout(4):
                data = await exchange(ip, "/json/si")
                info, state = data["info"], data["state"]
                board = v.identity(info)
                if ip != address() or (expected and expected != board["mac"]):
                    raise ValueError()
                active = bool(
                    info.get("error")
                    or state.get("error")
                    or info.get("live")
                    or state.get("pl", -1) != -1
                    or state.get("nl", {}).get("on")
                )
                view = v.status(state)
                if op == "inspect":
                    c.fields(args, ("device", "capture", "mac"))
                    result = {"board": board, "view": view, "busy": active}
                    if "capture" in args:
                        if active or not view["on"]:
                            raise ValueError()
                        result["scene"] = v.snapshot(state, board, args["capture"])
                    return result
                if board["mac"] != args["mac"]:
                    raise ValueError()
                if op == "off":
                    c.fields(args, ("device", "mac"))
                    payload = {"on": False, "tt": 0, "udpn": {"nn": True}}
                elif op == "group_off":
                    c.fields(args, ("device", "mac", "signature", "stamp", "until"))
                    if (
                        active
                        or c.digest(board) != args["signature"]
                        or view["stamp"] != args["stamp"]
                        or version != self.serial[key]
                        or not time.monotonic() < args["until"] <= time.monotonic() + 3
                    ):
                        raise ValueError()
                    payload = {"on": False, "tt": 0, "udpn": {"nn": True}}
                elif op == "apply":
                    c.fields(
                        args,
                        (
                            "device",
                            "mac",
                            "signature",
                            "stamp",
                            "plan",
                            "maximum",
                            "until",
                        ),
                    )
                    if (
                        active
                        or ("zones" not in args["plan"] and not view["on"])
                        or c.digest(board) != args["signature"]
                        or view["stamp"] != args["stamp"]
                        or version != self.serial[key]
                        or not time.monotonic() < args["until"] <= time.monotonic() + 3
                    ):
                        raise ValueError()
                    payload = v.wire(board, view, args["plan"], args["maximum"])
                else:
                    raise ValueError()
                # Never retry a write, even on an ambiguous response.
                ack = await exchange(ip, "/json/state", payload)
                if ack.get("success") is not True:
                    raise ValueError()
                actual = await exchange(ip, "/json/state")
                if not v.matches(payload, actual) or (op == "off" and active):
                    raise ValueError()
                return v.status(actual)


if __name__ == "__main__":
    directory = Directory() if os.getenv("B1_WLED_MDNS", "true") == "true" else None
    raw = os.getenv("B1_WLED_DEVICES", "")
    gateway = Gateway(devices(raw) if raw else {}, directory)
    asyncio.run(
        rpc.serve("wled", gateway.request, directory.lifetime if directory else None)
    )
