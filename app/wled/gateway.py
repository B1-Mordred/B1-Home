"""Small LAN sidecar. Only preconfigured numeric endpoints and fixed WLED resources."""

import asyncio
import json
import os
import time

import aiohttp

from ..nodes import catalog as c
from ..nodes import rpc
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
    if path not in ("/json/si", "/json/state") or (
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
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError()
        return result


class Gateway:
    def __init__(self, targets):
        self.targets = targets
        self.locks = {key: asyncio.Lock() for key in targets}
        self.serial = dict.fromkeys(targets, 0)

    async def request(self, op, args):
        key = v.ident(args["device"])
        ip = self.targets[key]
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
                active = bool(
                    info.get("error")
                    or state.get("error")
                    or info.get("live")
                    or state.get("pl", -1) != -1
                    or state.get("nl", {}).get("on")
                )
                view = v.status(state)
                if op == "inspect":
                    c.fields(args, ("device", "capture"))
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
    gateway = Gateway(devices(os.environ["B1_WLED_DEVICES"]))
    asyncio.run(rpc.serve("wled", gateway.request))
