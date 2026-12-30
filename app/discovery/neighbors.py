"""Passive IPv4 hints from the Linux host. Never treat a cache hit as presence."""

import itertools
import re
from pathlib import Path

from ..nodes import catalog as c
from ..nodes import discovery as dns


def read(adapters, selected="", path=Path("/proc/net/arp")):
    """Only unambiguous, complete, dynamic Ethernet entries on selected LANs."""
    # Keep the association with the interface even when two NICs share a subnet.
    networks = {
        adapter.name: local
        for adapter in adapters
        if (local := dns.interfaces([adapter], selected))
    }
    if not networks:
        return []
    own = {addr.ip for adapter in adapters for addr in adapter.ips if isinstance(addr.ip, str)}
    pairs = []
    try:
        with path.open(encoding="ascii", errors="replace") as table:
            for line in itertools.islice(table, 1, 513):
                fields = line.split()
                if len(fields) != 6:
                    continue
                ip, hardware, flags, mac, _, interface = fields
                if (
                    hardware != "0x1" or flags != "0x2"
                    or interface not in networks
                    or ip in own
                    or not re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", mac)
                    or int(mac[:2], 16) & 1
                    or mac == "00:00:00:00:00:00"
                    or not dns.local_address(ip, networks[interface])
                ):
                    continue
                pairs.append((mac.lower().replace(":", ""), ip))
    except OSError:
        # procfs may be unavailable. Other discovery mechanisms still work.
        return []
    return [("neighbor", c.digest(mac), ip, "ARP") for mac, ip in dns.unique(pairs).items()]
