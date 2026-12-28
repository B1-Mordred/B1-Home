"""Fixed local multicast profiles. Never dereference a LOCATION, XAddr or TXT value."""

import asyncio
import os
import re
import socket
import time
import uuid
from collections import defaultdict
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from ..nodes import catalog as c
from ..nodes import discovery as dns
from ..nodes import rpc
from . import profiles

SNAPSHOT = Path("/discovery/services.json")
INTERVAL = 30
FRESH = 85
MAX = 64
GROUP = "239.255.255.250"
RENDERER = "urn:schemas-upnp-org:device:MediaRenderer:1"
SOAP = "http://www.w3.org/2003/05/soap-envelope"
ADDRESSING = "http://schemas.xmlsoap.org/ws/2004/08/addressing"
WS = "http://schemas.xmlsoap.org/ws/2005/04/discovery"


def key(kind, identifier):
    return c.digest([kind, identifier])


def mac(info):
    value = info.properties.get(b"mac", b"")
    if isinstance(value, bytes) and re.fullmatch(
        rb"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", value
    ):
        value = value.replace(b":", b"")
    if (
        isinstance(value, bytes)
        and re.fullmatch(rb"[0-9a-fA-F]{12}", value)
        and value != b"0" * 12
    ):
        return value.decode().lower()


def cast(info):
    value = info.properties.get(b"id", b"")
    if isinstance(value, bytes) and re.fullmatch(rb"[a-fA-F0-9-]{32,36}", value):
        return valid_uuid(value.decode())


def valid_uuid(value):
    try:
        ident = uuid.UUID(value)
        if ident.int and value.lower() in (str(ident), ident.hex):
            return ident.hex
    except ValueError:
        pass


def service_id(info):
    # The DNS-SD instance stays stable across address changes. Never expose its text.
    if 1 <= len(info.name) <= 255:
        return c.digest(info.name.casefold())


def host_id(info):
    # Group aliases, queues and displays by advertised local host, across DHCP changes.
    # This identity is never used to open a connection or grant permission.
    if 1 <= len(info.name) <= 255 and 7 < len(info.server) <= 255:
        return c.digest(info.server.casefold())


# Browsers join through their existing HTTPS pairing request. Native clients may
# advertise the optional B1 profiles. Advertisements confer no account or access.
PROFILES = {
    "_esphomelib": ("esp", 6053, mac),
    "_googlecast": ("media", 8009, cast),
    "_airplay": ("media", 7000, service_id),
    "_b1-terminal": ("terminal", 443, service_id),
    "_b1-mic": ("mic", 443, service_id),
    "_microphone": ("mic", 443, service_id),
    "_http": ("unknown", 80, service_id),
    "_https": ("unknown", 443, service_id),
}
SERVICES = [
    dns.Service(prefix + "._tcp.local.", port, fn) for prefix, (_, port, fn) in PROFILES.items()
] + [dns.Service(service, None, host_id) for service in profiles.SERVICES]


async def mdns(local, targets=None, metadata=None):
    from ..adapters.reader import observed

    candidates = {}

    def capture(kind, info, ident, ip):
        if metadata is not None and kind == "_googlecast._tcp.local.":

            def field(key):
                raw = info.properties.get(key, b"")
                return raw[:96].decode("utf-8", "ignore")[:48] if isinstance(raw, bytes) else ""

            metadata[ident, ip] = {"model": field(b"md"), "name": field(b"fn")}
        if kind == "_http._tcp.local." and (row := observed(info, ip)):
            candidates[ident] = row

    results = await dns.browse_many(
        SERVICES, local, capture if targets is not None or metadata is not None else None
    )
    if targets is not None:
        for ident, ip in results.get("_http._tcp.local.", {}).items():
            if ident in candidates and candidates[ident]["ip"] == ip:
                targets[key("unknown", ident)] = candidates[ident]
    rows = []
    for service, items in results.items():
        if service in profiles.SERVICES:
            kind, method = profiles.SERVICES[service]
        else:
            kind = PROFILES[service.split(".")[0]][0]
            method = "AirPlay" if service == "_airplay._tcp.local." else "mDNS"
        rows.extend((kind, ident, ip, method) for ident, ip in items.items())
    return rows


def ssdp_query():
    return (
        f'M-SEARCH * HTTP/1.1\r\nHOST: {GROUP}:1900\r\nMAN: "ssdp:discover"\r\n'
        f"MX: 2\r\nST: {RENDERER}\r\n\r\n"
    ).encode("ascii")


def ssdp(packet):
    if len(packet) > 8192 or not packet.endswith(b"\r\n\r\n"):
        return []
    status, *lines = packet[:-4].decode("latin1").split("\r\n")
    if status.upper() != "HTTP/1.1 200 OK" or len(lines) > 48:
        return []
    headers = {}
    for line in lines:
        name, sep, value = line.partition(":")
        name = name.strip().lower()
        if not sep or name in headers:
            return []
        headers[name] = value.strip()
    if headers.get("st", "").lower() != RENDERER.lower():
        return []
    usn = headers.get("usn", "").lower()
    value, _, kind = usn.partition("::")
    if (
        kind == RENDERER.lower()
        and value.startswith("uuid:")
        and (ident := valid_uuid(value[5:]))
    ):
        return [ident]
    return []


def probe(message):
    return f"""<s:Envelope xmlns:s="{SOAP}" xmlns:a="{ADDRESSING}" xmlns:d="{WS}" xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<s:Header><a:MessageID>{message}</a:MessageID><a:To s:mustUnderstand="1">urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>
<a:Action s:mustUnderstand="1">{WS}/Probe</a:Action></s:Header>
<s:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></s:Body></s:Envelope>""".encode()


def onvif(packet, message):
    if len(packet) > 16384:
        return []
    try:
        root = fromstring(packet, forbid_dtd=True)
    except (ValueError, LookupError, ParseError, DefusedXmlException):
        return []
    ns = {"s": SOAP, "a": ADDRESSING, "d": WS}
    if (
        root.tag != "{" + SOAP + "}Envelope"
        or root.findtext("s:Header/a:RelatesTo", "", ns).strip() != message
        or root.findtext("s:Header/a:Action", "", ns).strip() != WS + "/ProbeMatches"
    ):
        return []
    result = []
    for match in root.findall("s:Body/d:ProbeMatches/d:ProbeMatch", ns)[:8]:
        types = match.findtext("d:Types", "", ns).split()
        if not any(t.split(":")[-1] == "NetworkVideoTransmitter" for t in types):
            continue
        endpoint = (
            match.findtext("a:EndpointReference/a:Address", "", ns).strip().lower()
        )
        if endpoint.startswith(("urn:uuid:", "uuid:")) and (
            ident := valid_uuid(endpoint.split(":")[-1])
        ):
            result.append(ident)
    return result


async def responses(interface, camera):
    """Unicast responses to one service-specific query, limited to this interface."""
    message = "urn:uuid:" + str(uuid.uuid4())
    kind, protocol, port, query = (
        ("camera", "WS-Discovery", 3702, probe(message))
        if camera
        else ("media", "SSDP", 1900, ssdp_query())
    )
    loop = asyncio.get_running_loop()
    result = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setblocking(False)
        addr = str(interface.ip)
        sock.bind((addr, 0))
        sock.setsockopt(
            socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(addr)
        )
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        await loop.sock_sendto(sock, query, (GROUP, port))
        try:
            async with asyncio.timeout(3):
                for _ in range(96):
                    packet, (ip, _) = await loop.sock_recvfrom(sock, 16385)
                    if not dns.local_address(ip, [interface]):
                        continue
                    for ident in onvif(packet, message) if camera else ssdp(packet):
                        result.append((kind, ident, ip, protocol))
        except TimeoutError:
            pass
    return result


def summarize(rows, preferred=None):
    # Drop conflicting announcements. Keep a generic service only if the host
    # did not offer a more specific identity. Discard addresses at this boundary.
    hosts = defaultdict(set)
    labels = defaultdict(set)
    known = set()
    for kind, ident, ip, method in rows:
        hosts[kind, ident].add(ip)
        if kind in profiles.GROUPS:
            labels[kind, ident, ip].add(method)
        if kind not in {"unknown", "workstation"}:
            known.add(ip)
    emitted = set()
    results = []

    def priority(row):
        kind, ident, ip, method = row
        # A specific device wins over generic web and workstation announcements.
        # Keep the existing HTTP sensor identity when a workstation is also present.
        generic = kind in {"unknown", "workstation"}
        sensor = kind == "unknown" and preferred and key(kind, ident) in preferred
        return (generic, not sensor, kind == "unknown", kind, method == "AirPlay", ident, ip)

    for kind, ident, ip, method in sorted(rows, key=priority):
        generic = kind in {"unknown", "workstation"}
        if len(hosts[kind, ident]) != 1 or generic and ip in known:
            continue
        slot = ("generic" if generic else kind, ip)
        if slot in emitted:
            continue
        emitted.add(slot)
        item = {"id": key(kind, ident), "kind": kind, "via": method}
        if kind in profiles.GROUPS:
            item.update(via="mDNS", profiles=sorted(labels[kind, ident, ip]))
        results.append(item)
    return results[:MAX]


async def collect(local, targets=None, players=None):
    if not local:
        return "interface", []
    metadata = {}
    jobs = [mdns(local, targets, metadata) if players is not None else mdns(local, targets)]
    for interface in local[:8]:
        jobs.extend([responses(interface, False), responses(interface, True)])
    parts = await asyncio.gather(*jobs, return_exceptions=True)
    valid = [rows for rows in parts if isinstance(rows, list)]
    status = "ready" if len(valid) == len(parts) else "partial" if valid else "error"
    rows = [r for part in valid for r in part]
    items = summarize(rows, targets)
    if players is not None and status == "ready":
        approved = {r["id"]: r["via"] for r in items if r["kind"] == "media"}
        for kind, ident, ip, via in rows:
            ref = key(kind, ident)
            if approved.get(ref) == via and re.fullmatch("[a-f0-9]{32}", ident):
                players[ref] = dict(ip=ip, uuid=ident, via=via, **metadata.get((ident, ip), {}))
    if targets is not None:
        # A partial round might have missed a camera or another managed service.
        permitted = {
            row["id"] for row in items if row["kind"] == "unknown" and status == "ready"
        }
        for ident in set(targets) - permitted:
            del targets[ident]
    return status, items


async def main():
    import ifaddr

    from ..adapters.reader import TARGETS

    enabled = os.getenv("B1_ADAPTERS_ENABLED") == "true"
    os.umask(0o077)
    while True:
        started = time.monotonic()
        targets = {} if enabled else None
        players = {} if Path("/players").is_dir() else None
        try:
            local = dns.interfaces(
                ifaddr.get_adapters(), os.getenv("B1_DISCOVERY_INTERFACE", "")
            )
            status, items = await asyncio.wait_for(collect(local, targets, players), 10)
        except (OSError, ValueError, RuntimeError, TypeError):
            status, items = "error", []
        if enabled:
            rpc.save(
                TARGETS,
                {
                    "at": time.monotonic(),
                    "targets": targets if status == "ready" else {},
                },
            )
        if players is not None:
            rpc.save(Path("/players/players.json"), {"at":time.monotonic(),"players":players if status=="ready" else {}})
        rpc.save(SNAPSHOT, {"at": time.monotonic(), "status": status, "items": items})
        await asyncio.sleep(max(1, INTERVAL - (time.monotonic() - started)))


if __name__ == "__main__":
    asyncio.run(main())
