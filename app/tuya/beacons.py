"""Receive Tuya announcements. No polling, device keys or control socket on the host network."""

import asyncio
import json
import re
import time
from pathlib import Path

from ..nodes import catalog as c
from ..nodes import rpc


class Listener(asyncio.DatagramProtocol):
    def __init__(self):
        self.seen = {}

    def datagram_received(self, data, addr):
        if len(data) > 4096:
            return
        try:
            import tinytuya

            c.address(addr[0])
            packet = json.loads(tinytuya.decrypt_udp(data))
            ident = packet["gwId"]
            if (
                packet.get("from") != "app"
                and re.fullmatch("[a-zA-Z0-9]{6,40}", ident)
                and packet.get("ip", addr[0]) == addr[0]
            ):
                key = c.digest(["tuya", ident])
                if key in self.seen or len(self.seen) < 128:
                    route = dict(id=ident, ip=addr[0], version=str(packet.get("version", "")))
                    now = time.monotonic()
                    old, previous = self.seen.get(key, (-100, route))
                    if now - old < 90 and previous != route:
                        # Keep a collision quarantined until announcements have gone quiet.
                        route = None
                    self.seen[key] = (now, route)
        except Exception:
            return  # malformed or unrelated UDP announcement


async def run():
    loop = asyncio.get_running_loop()
    listener = Listener()
    sockets = []
    for port in (6666, 6667, 7000):
        try:
            sockets.append(await loop.create_datagram_endpoint(lambda: listener, local_addr=("0.0.0.0", port)))
        except OSError:
            pass
    if not sockets:
        raise OSError()
    while True:
        now = time.monotonic()
        listener.seen = {key: item for key, item in listener.seen.items() if now - item[0] < 90}
        rpc.save(Path("/beacons/wifi.json"), dict(at=now, targets={k: v[1] for k, v in listener.seen.items()}))
        await asyncio.sleep(8)


if __name__ == "__main__":
    asyncio.run(run())
