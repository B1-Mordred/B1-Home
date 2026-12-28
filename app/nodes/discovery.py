"""Shared local DNS-SD transport. Only code-defined service profiles, no device actions."""

import asyncio
import ipaddress
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from . import catalog

MAX_RESULTS = 32


@dataclass(frozen=True)
class Service:
    kind: str
    # None is for display-only SRV records. Adapters keep their fixed ports.
    port: int | None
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
        or type(info.port) is not int
        or not 1 <= info.port <= 65535
        or service.port is not None
        and info.port != service.port
        or info.type.lower() != service.kind
        or not info.name.lower().endswith("." + service.kind)
        or not info.server
        or not info.server.lower().endswith(".local.")
    ):
        return None
    ips = info.parsed_addresses(IPVersion.V4Only)
    if len(ips) != 1:
        return None
    if not (addr := local_address(ips[0], local)):
        return None
    identity = service.identity(info)
    return (identity, addr) if identity else None


def local_address(ip, local):
    try:
        addr = ipaddress.IPv4Address(catalog.address(ip))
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
    return str(addr)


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
    return (await browse_many([service], local)).get(service.kind, {})


def _reserve(names, key):
    """Keep the queue bounded without letting a common service crowd out rarer ones."""
    if key in names:
        return
    if len(names) >= MAX_RESULTS * 2:
        counts = Counter(kind for kind, _ in names)
        common, size = counts.most_common(1)[0]
        if size <= counts[key[0]] + 1:
            return
        names.remove(max(pair for pair in names if pair[0] == common))
    names.add(key)


async def browse_many(services, local, observe=None):
    """Use one cache and a bounded resolution queue for all profiles in a round."""
    from zeroconf import IPVersion, ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf

    if not local:
        return {}
    # Start a new cache each round. Cached A records must not outlive a DHCP change.
    profiles = {s.kind: s for s in services}
    names = set()

    def change(zeroconf, service_type, name, state_change):
        kind = service_type.lower()
        key = (kind, name)
        if state_change == ServiceStateChange.Removed:
            names.discard(key)
        elif kind in profiles and len(name) <= 255 and name.lower().endswith("." + kind):
            _reserve(names, key)

    async with AsyncZeroconf(
        interfaces=[str(a.ip) for a in local], ip_version=IPVersion.V4Only
    ) as zc:
        kinds = list(profiles)
        browser = AsyncServiceBrowser(
            zc.zeroconf, kinds[0] if len(kinds) == 1 else kinds, handlers=[change]
        )
        try:
            await asyncio.sleep(4)
            pending = sorted(names)[
                : MAX_RESULTS if len(kinds) == 1 else MAX_RESULTS * 2
            ]
            results = await asyncio.gather(
                *(
                    zc.async_get_service_info(kind, name, 1800)
                    for kind, name in pending
                ),
                return_exceptions=True,
            )
            pairs = {k: [] for k in kinds}
            for (kind, name), info in zip(pending, results, strict=True):
                if (
                    (kind, name) in names
                    and not isinstance(info, BaseException)
                    and (pair := candidate(profiles[kind], info, local))
                ):
                    pairs[kind].append(pair)
                    if observe is not None:
                        observe(kind, info, *pair)
            return {k: unique(rows) for k, rows in pairs.items()}
        finally:
            await browser.async_cancel()
