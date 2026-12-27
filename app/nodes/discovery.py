"""Shared local DNS-SD transport. Only code-defined service profiles, no device actions."""

import asyncio
import ipaddress
from collections.abc import Callable
from dataclasses import dataclass

from . import catalog

MAX_RESULTS = 32


@dataclass(frozen=True)
class Service:
    kind: str
    port: int
    identity: Callable[[object], str | None]


def interfaces(adapters, selected=""):
    """Use assigned LAN addresses only. Never default to all interfaces on failure."""
    result = []
    for adapter in adapters:
        if selected and adapter.name != selected:
            continue
        if not selected and adapter.name.startswith(
            (
                "docker",
                "veth",
                "br-",
                "virbr",
                "tun",
                "tap",
                "tailscale",
                "wg",
                "zt",
                "lo",
            )
        ):
            continue
        for ip in adapter.ips:
            if isinstance(ip.ip, str) and 8 <= ip.network_prefix <= 30:
                try:
                    result.append(
                        ipaddress.IPv4Interface(
                            f"{catalog.address(ip.ip)}/{ip.network_prefix}"
                        )
                    )
                except ValueError:
                    continue
    return result


def candidate(service, info, local):
    """Validate the service and a single local IPv4 before using the adapter identity."""
    from zeroconf import IPVersion

    if (
        not info
        or info.port != service.port
        or info.type.lower() != service.kind
        or not info.name.lower().endswith("." + service.kind)
        or not info.server
        or not info.server.lower().endswith(".local.")
    ):
        return None
    ips = info.parsed_addresses(IPVersion.V4Only)
    if len(ips) != 1:
        return None
    try:
        addr = ipaddress.IPv4Address(catalog.address(ips[0]))
    except ValueError:
        return None
    if any(addr == iface.ip for iface in local):
        return None
    if not any(
        addr in a.network
        and addr not in (a.network.broadcast_address, a.network.network_address)
        for a in local
    ):
        return None
    identity = service.identity(info)
    return (identity, str(addr)) if identity else None


def unique(pairs):
    """Never select a winner for conflicting announcements."""
    by_id, by_ip = {}, {}
    for key, ip in pairs:
        by_id.setdefault(key, set()).add(ip)
        by_ip.setdefault(ip, set()).add(key)
    return {
        key: ip
        for key, ip in sorted(set(pairs))
        if len(by_ip[ip]) == len(by_id[key]) == 1
    }


async def browse(service, local):
    from zeroconf import IPVersion, ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf

    if not local:
        return {}
    # Start a new cache each round. Cached A records must not outlive a DHCP change.
    names = set()

    def change(zeroconf, service_type, name, state_change):
        if state_change == ServiceStateChange.Removed:
            names.discard(name)
        elif len(names) < MAX_RESULTS and name.lower().endswith("." + service.kind):
            names.add(name)

    async with AsyncZeroconf(
        interfaces=[str(a.ip) for a in local], ip_version=IPVersion.V4Only
    ) as zc:
        browser = AsyncServiceBrowser(zc.zeroconf, service.kind, handlers=[change])
        try:
            await asyncio.sleep(4)
            pending = sorted(names)
            results = await asyncio.gather(
                *(
                    zc.async_get_service_info(service.kind, name, 1800)
                    for name in pending
                ),
                return_exceptions=True,
            )
            pairs = []
            for name, info in zip(pending, results, strict=True):
                if (
                    name in names
                    and not isinstance(info, BaseException)
                    and (pair := candidate(service, info, local))
                ):
                    pairs.append(pair)
            return unique(pairs)
        finally:
            await browser.async_cancel()
