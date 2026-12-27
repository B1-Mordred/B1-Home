"""One-purpose WLED listener on the B1 host network. Never contacts an HTTP service."""

import asyncio
import os
import re
import time
from pathlib import Path

from ..nodes import discovery, rpc

SNAPSHOT = Path("/discovery/wled.json")
INTERVAL = 30
MAX_AGE = 75
MAX_LIGHTS = discovery.MAX_RESULTS


def identity(info):
    raw = info.properties.get(b"mac")
    if (
        isinstance(raw, bytes)
        and re.fullmatch(rb"[A-Fa-f0-9]{12}", raw)
        and raw != b"0" * 12
    ):
        return raw.decode("ascii").lower()


SERVICE = discovery.Service("_wled._tcp.local.", 80, identity)


async def main():
    import ifaddr

    os.umask(0o077)
    while True:
        targets = {}
        try:
            local = discovery.interfaces(
                ifaddr.get_adapters(), os.getenv("B1_WLED_INTERFACE", "")
            )
            targets = await asyncio.wait_for(discovery.browse(SERVICE, local), 10)
            status = "ready" if local else "interface"
        except (OSError, ValueError, TypeError, RuntimeError):
            # Missing multicast or an interface change must not take down fixed controllers.
            status = "error"
        rpc.save(
            SNAPSHOT, {"at": time.monotonic(), "status": status, "targets": targets}
        )
        await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
