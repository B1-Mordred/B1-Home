"""Separate local socket for Shelly RPC. No caller-supplied URLs or methods."""
import asyncio
import re
import secrets
import time
from pathlib import Path

import aiohttp

from ..adapters.protocol import strict_json
from ..nodes import catalog as c
from .protocol import channels, identity

TARGETS = Path("/adapter-targets/shelly.json")
SERVICE = "_shelly._tcp.local."
HOST = re.compile(r"(shelly[a-z0-9_-]{1,48}-([0-9a-f]{12}))\.local\.")
LIMIT = 65536


def observed(info, ip):
    host = info.server.casefold()
    match = HOST.fullmatch(host)
    if not match or info.port != 80 or match[2] in ("0"*12, "f"*12):
        return
    props = getattr(info, "properties", {})
    if props.get(b"gen") not in (None, b"2", b"3", b"4"):
        return
    return {"ip": c.address(ip), "host": host}


def target(path, ident):
    c.token(ident, 64)
    if path.is_symlink() or not path.is_file():
        raise ValueError()
    with path.open("rb") as f:
        raw = f.read(32769)
    if len(raw) > 32768:
        raise ValueError()
    meta = strict_json(raw)
    if type(meta["at"]) not in (int, float) or not 0 <= time.monotonic() - meta["at"] <= 48:
        raise ValueError()
    rows = meta["targets"]
    if not isinstance(rows, dict) or len(rows) > 64:
        raise ValueError()
    seen = set()
    for key, row in rows.items():
        c.fields(row, ("ip", "host"))
        if (not HOST.fullmatch(row["host"]) or key != c.digest(["shelly", c.digest(row["host"])])
                or c.address(row["ip"]) != row["ip"] or row["ip"] in seen):
            raise ValueError()
        seen.add(row["ip"])
    return rows[ident]


async def exchange(http, ip, method, params):
    # A POST is never retried on transport failure. A Digest challenge is handled
    # inside aiohttp, confined to this one private numeric endpoint.
    req_id = secrets.randbelow(2**30) + 1
    async with http.post("http://" + ip + "/rpc", allow_redirects=False,
                         json={"id": req_id, "method": method, "params": params}) as res:
        if (res.status != 200 or res.content_type != "application/json"
                or res.headers.get("Content-Encoding", "identity") != "identity"
                or (res.content_length or 0) > LIMIT):
            raise ValueError()
        data = bytearray()
        async for part in res.content.iter_chunked(4096):
            if len(data) + len(part) > LIMIT:
                raise ValueError()
            data.extend(part)
        obj = strict_json(data)
        if type(obj["id"]) is not int or obj["id"] != req_id or "error" in obj or not isinstance(obj["result"], dict):
            raise ValueError()
        return obj["result"]


def client(password, host):
    async def verify_challenge(req, handler):
        response = await handler(req)
        if response.status == 401:
            challenge = response.headers.get("WWW-Authenticate", "")
            realm = re.search(r'(?:^|[, ])realm="([^"]+)"', challenge, re.I)
            if (not realm or realm[1].casefold() != host.removesuffix(".local.")
                    or not re.search(r'(?:^|[, ])algorithm="?SHA-256"?(?:,|$)', challenge, re.I)):
                response.close()
                raise ValueError()
        return response

    auth = (aiohttp.DigestAuthMiddleware("admin", password), verify_challenge) if password else ()
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2.2),
        trust_env=False, cookie_jar=aiohttp.DummyCookieJar(), auto_decompress=False,
        headers={"Accept-Encoding": "identity"}, middlewares=auth)


class Gateway:
    def __init__(self, path=TARGETS):
        self.path = path
        self.tickets = {}

    async def request(self, op, data):
        async with asyncio.timeout(4.4):
            return await self.run(op, data)

    async def run(self, op, data):
        self.tickets = {k: v for k, v in self.tickets.items() if v[0] > time.monotonic()}
        if op == "apply":
            c.fields(data, ("ticket",))
            # The web driver rechecks the exact permission after the network
            # preflight. There is no await between ticket validation and send.
            _, ident, row, board, password, key, on, brightness = self.tickets.pop(c.token(data["ticket"], 48))
            if target(self.path, ident) != row:
                raise ValueError()
            part, number = key.split(":")
            method = {"switch": "Switch.Set", "light": "Light.Set"}[part]
            async with client(password, row["host"]) as http:
                params = {"id": int(number), "on": on}
                if brightness is not None:
                    params["brightness"] = brightness
                await exchange(http, row["ip"], method, params)
                result = await self.read(http, ident, row, board, bool(password))
                if result["values"][key]["on"] is not on:
                    raise ValueError()
                return result
        if op not in ("inspect", "prepare"):
            raise ValueError()
        c.fields(data, ("id", "board", "password") + (("key", "on", "brightness") if op == "prepare" else ()))
        ident, password, expected = data["id"], data["password"], data["board"]
        if not isinstance(password, str) or len(password) > 128:
            raise ValueError()
        row = target(self.path, ident)
        async with client(password, row["host"]) as http:
            result = await self.read(http, ident, row, expected, bool(password))
        if op == "prepare":
            if not expected or len(self.tickets) >= 16:
                raise ValueError()
            key, on = data["key"], c.flag(data["on"])
            channel = result["values"][key]
            if "on" not in channel or on and channel["fault"]:
                raise ValueError()
            brightness = None
            if "brightness" in data:
                if not on or not key.startswith("light:") or "brightness" not in channel:
                    raise ValueError()
                brightness = c.integer(data["brightness"], 1, 100)
            ticket = secrets.token_hex(24)
            self.tickets[ticket] = (time.monotonic()+1.5, ident, row, expected, password, key, on, brightness)
            asyncio.get_running_loop().call_later(1.5, self.tickets.pop, ticket, None)
            return {"ticket": ticket, "values": result["values"]}
        return result

    async def read(self, http, ident, row, expected, auth):
        ip = row["ip"]
        info = await exchange(http, ip, "Shelly.GetDeviceInfo", {})
        board = identity(info, row["host"])
        if expected is not None and board != expected:
            raise ValueError()
        if auth != board["auth"]:
            raise ValueError()
        values = channels(await exchange(http, ip, "Shelly.GetStatus", {}))
        if target(self.path, ident) != row:
            raise ValueError()
        return {"board": board, "values": values}
