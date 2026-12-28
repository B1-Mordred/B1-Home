"""Shared local DNS-SD transport. Never connect to a discovered endpoint."""

import asyncio
import ipaddress
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from . import catalog

MAX_RESULTS = 32
ENUMERATION = "_services._dns-sd._udp.local."
MAX_TYPES = 96


@dataclass(frozen=True)
class Service:
    kind: str
    # None is for display-only SRV records. Adapters keep their fixed ports.
    port: int | None
    identity: Callable[[object], str | None]
    priority: int = 0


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


def _reserve(names, key, profiles=None):
    """Keep the queue bounded without letting a common service crowd out rarer ones."""
    if key in names:
        return
    if len(names) >= MAX_RESULTS * 2:
        counts = Counter(kind for kind, _ in names)

        def rank(k):
            return (counts[k], profiles[k].priority if profiles else 0, k)

        common = max(counts, key=rank)
        if counts[common] <= counts[key[0]] + 1 and (
            not profiles or profiles[common].priority <= profiles[key[0]].priority
        ):
            return
        names.remove(max(pair for pair in names if pair[0] == common))
    names.add(key)


async def browse_many(services, local, observe=None, *, advertised=None, recent=None):
    """Use one cache and a bounded resolution queue for all profiles in a round."""
    from zeroconf import IPVersion, ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf

    if not local:
        return {}
    # Start a new cache each round. Cached A records must not outlive a DHCP change.
    profiles = {s.kind: s for s in services}
    names = set()
    spelling = {kind: kind for kind in profiles}
    extra = {}
    now = time.monotonic()

    def remember(name, seen):
        if len(name) > 80 or not name.isascii():
            return
        kind = name.lower()
        if kind in profiles and kind not in extra and profiles[kind].priority == 0:
            return
        if not (profile := advertised(kind)):
            return
        # A rare device-specific service takes precedence over generic entries.
        if kind not in extra and len(extra) >= MAX_TYPES:
            last = max(extra, key=lambda k: (extra[k][0].priority, -extra[k][2]))
            old, _, previous = extra[last]
            if (profile.priority, -seen) >= (old.priority, -previous):
                return
            del extra[last]
        extra[kind] = (profile, name, seen)

    if advertised and recent is not None:
        # Retain only the spelling of a service type for four intervals.
        # Never reuse resolution results, addresses, identities or online state.
        for name, seen in recent.items():
            if 0 <= now - seen <= 120:
                remember(name, seen)

    def change(zeroconf, service_type, name, state_change):
        kind = service_type.lower()
        if kind == ENUMERATION and advertised:
            if state_change == ServiceStateChange.Removed:
                extra.pop(name.lower(), None)
            else:
                remember(name, now)
            return
        key = (kind, name)
        if state_change == ServiceStateChange.Removed:
            names.discard(key)
        elif kind in profiles and len(name) <= 255 and name.lower().endswith("." + kind):
            _reserve(names, key, profiles)

    async with AsyncZeroconf(
        interfaces=[str(a.ip) for a in local], ip_version=IPVersion.V4Only
    ) as zc:
        kinds = list(profiles)
        browsers = []

        def watch(types):
            if types:
                browsers.append(
                    AsyncServiceBrowser(
                        zc.zeroconf, types[0] if len(types) == 1 else types, handlers=[change]
                    )
                )

        try:
            watch(kinds)
            if advertised:
                # RFC 6763 §9. A second window picks up late replies without
                # sending a query for every entry in the offline catalogue.
                watch([ENUMERATION])
                for delay, limit in ((1.5, MAX_TYPES - 16), (1.8, MAX_TYPES)):
                    await asyncio.sleep(delay)
                    added = []
                    for kind, (profile, name, _) in sorted(
                        extra.items(), key=lambda pair: pair[1][0].priority
                    ):
                        if len(profiles) - len(kinds) >= limit:
                            break
                        if kind not in profiles:
                            profiles[kind] = profile
                            spelling[kind] = name
                            added.append(name)
                    watch(added)
                await asyncio.sleep(2.4)
            else:
                await asyncio.sleep(4)
            pending = sorted(names)[: MAX_RESULTS if len(profiles) == 1 else MAX_RESULTS * 2]
            results = await asyncio.gather(
                *(zc.async_get_service_info(spelling[kind], name, 1800) for kind, name in pending),
                return_exceptions=True,
            )
            pairs = {k: [] for k in profiles}
            for (kind, name), info in zip(pending, results, strict=True):
                if (
                    (kind, name) in names
                    and not isinstance(info, BaseException)
                    and (pair := candidate(profiles[kind], info, local))
                ):
                    pairs[kind].append(pair)
                    if observe is not None:
                        observe(kind, info, *pair)
            resolved = {k: unique(rows) for k, rows in pairs.items()}
            if advertised and recent is not None:
                # Direct-only responders found in a rotating batch need fresh
                # queries every round as long as they remain present.
                for kind, entries in resolved.items():
                    if entries and (kind in extra or profiles[kind].priority):
                        remember(spelling[kind], now)
                recent.clear()
                recent.update({name: seen for _, name, seen in extra.values()})
            return resolved
        finally:
            await asyncio.gather(*(browser.async_cancel() for browser in browsers))
