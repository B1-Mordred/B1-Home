"""Read a single approved public sensor report, never a caller-provided address."""

import asyncio
import math
import re
import time
from pathlib import Path

import aiohttp

from ..nodes import catalog as c
from ..nodes import rpc
from . import protocol as v

TARGETS = Path("/adapter-targets/http.json")
FRESH = 48
LIMIT = 16384


def observed(info, ip):
    server = info.server.lower().removesuffix(".local.")
    match = re.fullmatch(r"([a-z][a-z0-9_-]{1,39})[-_]([a-f0-9]{12})", server)
    props = getattr(info, "properties", {})
    try:
        # Some sensors use a user-selected host name but publish model and MAC.
        if match:
            family, serial = match.groups()
        else:
            family = props[b"model"].decode("ascii").lower()
            serial = props[b"mac"].decode("ascii").lower().replace(":", "")
        if not v.FAMILY.fullmatch(family) or re.search(
            "camera|kamera|webcam|microphone|mikrofon|onvif|robot|valetudo|vacuum|relay|motor|lock|door|alarm|wled",
            family,
        ):
            return
        fingerprint = v.serial(serial)
        if b"mac" in props and v.serial(props[b"mac"].decode("ascii")) != fingerprint:
            return
    except (ValueError, TypeError, AttributeError, KeyError):
        return
    return {
        "ip": c.address(ip),
        "family": c.digest(family),
        "serial": fingerprint,
        "suffix": serial[-4:],
    }


def targets(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError()
    with path.open("rb") as f:
        data = f.read(32769)
    if len(data) > 32768:
        raise ValueError()
    data = v.strict_json(data)
    if (
        type(data["at"]) not in (int, float)
        or not 0 <= time.monotonic() - data["at"] <= FRESH
    ):
        raise ValueError()
    rows = data["targets"]
    if not isinstance(rows, dict) or len(rows) > 64:
        raise ValueError()
    addresses = set()
    serials = set()
    for ident, row in rows.items():
        c.token(ident, 64)
        c.fields(row, ("ip", "family", "serial", "suffix"))
        c.token(row["family"], 64)
        c.token(row["serial"], 64)
        c.token(row["suffix"], 4)
        ip = c.address(row["ip"])
        if ip != row["ip"] or ip in addresses or row["serial"] in serials:
            raise ValueError()
        addresses.add(ip)
        serials.add(row["serial"])
    return rows


async def get(ip, path):
    if path not in v.PATHS or c.address(ip) != ip:
        raise ValueError()
    async with (
        aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=2.5, connect=1),
            trust_env=False,
            auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(),
            headers={"Accept-Encoding": "identity", "Accept": "application/json"},
        ) as http,
        http.get("http://" + ip + path, allow_redirects=False) as response,
    ):
        if (
            response.status != 200
            or response.content_type != "application/json"
            or response.headers.get("Content-Encoding", "identity") != "identity"
            or (response.content_length or 0) > LIMIT
        ):
            raise ValueError()
        body = bytearray()
        async for chunk in response.content.iter_chunked(2048):
            if len(body) + len(chunk) > LIMIT:
                raise ValueError()
            body.extend(chunk)
        return v.strict_json(body.decode("utf-8"))


class Reader:
    def __init__(self, path=TARGETS):
        self.path = path
        self.last = {}

    async def request(self, op, data):
        rows = targets(self.path)
        if op == "catalog" and not data:
            # The web service learns no address and cannot supply one.
            return {
                k: {
                    "family": r["family"],
                    "binding": c.digest(r),
                    "suffix": r["suffix"],
                }
                for k, r in rows.items()
            }
        if op != "read":
            raise ValueError()
        c.fields(data, ("device", "binding", "plan"))
        ident = c.token(data["device"], 64)
        row = rows[ident]
        doc = v.check(data["plan"])["document"]
        now = time.monotonic()
        self.last = {k: t for k, t in self.last.items() if now - t < v.READ_SPACING}
        if c.digest(row) != data["binding"] or c.digest(doc["family"]) != row["family"]:
            raise ValueError()
        if ident in self.last:
            return {"retryMs": math.ceil((self.last[ident] + v.READ_SPACING - now) * 1000)}
        if len(self.last) >= 16:
            raise ValueError()
        self.last[ident] = now
        payload = await get(row["ip"], doc["path"])
        if targets(self.path).get(ident) != row:
            raise ValueError()
        return v.measurements(data["plan"], payload, row["serial"])


async def main():
    # Separate sockets and command vocabularies. No sensor document can call
    # a write method or provide a Shelly target.
    from ..shelly.gateway import Gateway
    from . import equipment
    await asyncio.gather(rpc.serve("sensor", Reader().request),
                         rpc.serve("equipment", equipment.Gateway().request),
                         rpc.serve("shelly", Gateway().request))


if __name__ == "__main__":
    asyncio.run(main())
