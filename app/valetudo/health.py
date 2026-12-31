"""Probe the local discovery contract, without printing any device data."""

import asyncio
import socket

from ..nodes import rpc
from .gateway import PORT


async def check():
    with socket.create_connection(("127.0.0.1", PORT), 1):
        pass
    result = await asyncio.wait_for(rpc.call("vacuum", "discover"), 1.5)
    if not isinstance(result.get("devices"), list):
        raise ValueError()


if __name__ == "__main__":
    try:
        asyncio.run(check())
    except Exception:
        raise SystemExit(1) from None
