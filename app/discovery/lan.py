"""Local multicast discovery. Never dereference a LOCATION, XAddr or TXT value."""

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
from . import neighbors, profiles, upnp, visuals

SNAPSHOT = Path("/discovery/services.json")
INTERVAL = 30
FRESH = 85
MAX = 64
MAX_NEIGHBORS = 64
MAX_SNAPSHOT = 49152
GROUP = "239.255.255.250"
RENDERER = "urn:schemas-upnp-org:device:MediaRenderer:1"
ROOT_DEVICE = "upnp:rootdevice"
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


def ssdp_references(uid):
    """Bounded, opaque inputs for project exclusions only. Never publish a UUID."""
    normal = uuid.UUID(uid)
    return [
        c.digest("uuid:" + str(normal)), c.digest("uuid:" + normal.hex),
        key("media", normal.hex), key("valetudo", normal.hex),
    ]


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
    "_b1-znp": ("esp", c.ZNP_PORT, mac),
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
] + [dns.Service(service, None, host_id) for service in sorted(profiles.DIRECT)]
ROTATING = sorted(
    service
    for service, (group, _) in profiles.SERVICES.items()
    if group != "registered" and service not in profiles.DIRECT
)
WINDOW = 16


def round_services(index):
    """Some devices answer only direct type queries. Revisit these in bounded batches."""
    start = index % ((len(ROTATING) + WINDOW - 1) // WINDOW) * WINDOW
    return SERVICES + [
        dns.Service(name, None, host_id, 1) for name in ROTATING[start : start + WINDOW]
    ]


def advertised(service):
    """Resolve only a single local DNS-SD type. Ignore subdomains and adapter types."""
    from zeroconf import BadTypeInNameException, service_type_name

    if not re.fullmatch(r"_[a-z0-9][a-z0-9_-]{0,61}\._(?:tcp|udp)\.local\.", service):
        return
    if service.removesuffix(".local.") in profiles.RESERVED:
        return
    try:
        service_type_name(service, strict=False)
    except BadTypeInNameException:
        return
    kind, _ = profiles.SERVICES.get(service, ("other", ""))
    priority = (
        0 if profiles.CREALITY.fullmatch(service) else {"registered": 2, "other": 3}.get(kind, 1)
    )
    return dns.Service(service, None, host_id, priority)


async def mdns(local, targets=None, metadata=None, recent=None, index=0, hints=None, plugs=None, equipment=None):
    from ..adapters.reader import observed
    from ..adapters import equipment as gear
    candidates_equipment = {}
    from ..shelly import gateway

    candidates = {}
    found = {}
    models = {}
    robots = {}
    infrared = set()

    def capture(kind, info, ident, ip):
        if kind == "_esphomelib._tcp.local.":
            name = getattr(info, "name", "")
            if (info.properties.get(b"project_name") == b"xiao.smart-ir-mate" or
                    isinstance(name, str) and re.fullmatch(r"xiao-(?:smart-)?ir-mate(?:-[0-9a-f]{6})?",
                                                           name.split(".")[0].lower())):
                infrared.add((kind, ident, ip))
        if kind == "_valetudo._tcp.local." or (
            kind == "_http._tcp.local." and profiles.valetudo_web(info)
        ):
            if host := host_id(info):
                robots[kind, ident, ip] = (host, profiles.valetudo_model(info))
            return
        if kind == gateway.SERVICE and (plug := gateway.observed(info, ip)):
            found[ident, ip] = plug
        if hints is not None:
            category = profiles.SERVICES.get(kind, ("", ""))[0]
            if kind in {"_googlecast._tcp.local.", "_airplay._tcp.local."}:
                category = "media"
            if model := visuals.announced(category, info):
                hints[key(category, ident)] = model
        if profiles.CREALITY.fullmatch(kind):
            models[kind, ident, ip] = profiles.creality_model(info)
        if equipment is not None and (driver := gear.advertised(kind, info, models.get((kind, ident, ip)))):
            candidates_equipment[kind, ident, ip] = driver
            if driver == "avr-audio" and hints is not None:
                hints[key("audio", ident)] = "avr"
        if metadata is not None and kind == "_googlecast._tcp.local.":

            def field(key):
                raw = info.properties.get(key, b"")
                return raw[:96].decode("utf-8", "ignore")[:48] if isinstance(raw, bytes) else ""

            metadata[ident, ip] = {"model": field(b"md"), "name": field(b"fn")}
        if kind == "_http._tcp.local." and (row := observed(info, ip)):
            candidates[ident] = row

    results = await dns.browse_many(
        round_services(index), local, capture, advertised=advertised, recent=recent
    )
    if equipment is not None:
        for (kind, ident, ip), driver in candidates_equipment.items():
            if results.get(kind, {}).get(ident) == ip:
                ref = key(gear.DRIVERS[driver], ident)
                equipment.setdefault(ref, []).append(dict(driver=driver, ip=ip))
    if plugs is not None:
        for ident, ip in results.get(gateway.SERVICE, {}).items():
            if (ident, ip) in found:
                plugs[key("shelly", ident)] = found[ident, ip]
    if targets is not None:
        for ident, ip in results.get("_http._tcp.local.", {}).items():
            if ident in candidates and candidates[ident]["ip"] == ip:
                targets[key("unknown", ident)] = candidates[ident]
    rows = []
    for service, items in results.items():
        if profiles.CREALITY.fullmatch(service):
            rows.extend(
                ("print3d", ident, ip, models.get((service, ident, ip), "Creality"))
                for ident, ip in items.items()
            )
            continue
        prefix = service.removesuffix("._tcp.local.")
        if prefix in PROFILES:
            kind = PROFILES[prefix][0]
            method = "AirPlay" if service == "_airplay._tcp.local." else "mDNS"
        else:
            kind, method = profiles.SERVICES.get(service, ("other", "DNS-SD"))
        for ident, ip in items.items():
            if robot := robots.get((service, ident, ip)):
                host, label = robot
                rows.append(("valetudo", host, ip, label))
            else:
                via = "mDNS · IR Mate" if (service, ident, ip) in infrared else method
                if prefix == "_b1-znp":
                    via = "mDNS · ZNP"
                rows.append((kind, ident, ip, via))
    return rows


def ssdp_query(inventory=False, *, root=False):
    target = ROOT_DEVICE if root else "ssdp:all" if inventory else RENDERER
    return (
        f'M-SEARCH * HTTP/1.1\r\nHOST: {GROUP}:1900\r\nMAN: "ssdp:discover"\r\n'
        f"MX: 2\r\nST: {target}\r\n\r\n"
    ).encode("ascii")


def valetudo_root(headers, peer):
    # Check the literal advertisement only. Never resolve or follow the URL.
    if not peer or not re.fullmatch(
        r"Valetudo/[0-9A-Za-z._+-]{1,48} UPnP/1\.1", headers.get("server", "")
    ):
        return False
    address = re.fullmatch(
        r"http://" + re.escape(peer) + r":([0-9]{1,5})/_ssdp/valetudo\.xml",
        headers.get("location", ""),
    )
    return bool(address and 0 < int(address[1]) <= 65535)


def ssdp_rows(packet, hints=None, *, peer=None):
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
    usn = headers.get("usn", "").lower()
    value, sep, kind = usn.partition("::")
    target = headers.get("st", "").lower()
    if not re.fullmatch(r"uuid:[a-z0-9][a-z0-9._-]{3,95}", value):
        return []
    # A UUID-only reply to ssdp:all carries no service or model information.
    uid = valid_uuid(value[5:])
    if not sep and target == value and uid:
        group, ident, method = "other", c.digest(value), "SSDP/UPnP"
    elif kind != target:
        return []
    elif kind == RENDERER.lower() and uid:
        group, ident, method = "media", uid, "SSDP"
    elif kind == ROOT_DEVICE and uid and valetudo_root(headers, peer):
        group, ident, method = "valetudo", uid, "SSDP/Valetudo"
    elif kind in upnp.PROFILES:
        group, label = upnp.PROFILES[kind]
        ident, method = c.digest(value), "SSDP/" + label
        if hints is not None and uid and (group, label) == ("tv", "Samsung TV"):
            # Keep the existing TV key, including any project assignment.
            hints["samsung", ident] = uid
    elif kind == ROOT_DEVICE or (
        kind != RENDERER.lower()
        and re.fullmatch(r"urn:[a-z0-9.-]{1,80}:(?:device|service):[a-z0-9_.-]{1,80}:[0-9-]{1,8}", kind)
    ):
        # A vendor without a profile still gets a generic, display-only entry.
        group, ident, method = "other", c.digest(value), "SSDP/UPnP"
    else:
        return []
    if hints is not None and uid:
        hints["ssdp", key(group, ident)] = ssdp_references(uid)
    if hints is not None and (model := visuals.match(group, headers.get("server"))):
        hints[key(group, ident)] = model
    return [(group, ident, method)]


def ssdp(packet):
    """Only original renderer UUIDs are eligible for the media setup wizard."""
    return [ident for group, ident, _ in ssdp_rows(packet) if group == "media"]


def probe(message):
    return f"""<s:Envelope xmlns:s="{SOAP}" xmlns:a="{ADDRESSING}" xmlns:d="{WS}" xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<s:Header><a:MessageID>{message}</a:MessageID><a:To s:mustUnderstand="1">urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>
<a:Action s:mustUnderstand="1">{WS}/Probe</a:Action></s:Header>
<s:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></s:Body></s:Envelope>""".encode()


def same_probe(received, message):
    # Some cameras echo only uuid: instead of urn:uuid:. Match the full
    # challenge; never accept an unsolicited or truncated RelatesTo.
    def value(text):
        text = text.strip().lower()
        if text.startswith(("uuid:", "urn:uuid:")) and text.count(":") == (2 if text.startswith("urn:") else 1):
            return valid_uuid(text.rsplit(":", 1)[-1])
    return bool(value(message) and value(received) == value(message))


def legacy_video(match, ns, peer, endpoint):
    # A narrowly scoped exception for a 6-4-4-12 endpoint. Only a display
    # identity. Never follow XAddrs or pass them to the camera gateway.
    if not peer or not re.fullmatch(r"urn:uuid:[0-9a-f]{6}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", endpoint):
        return
    if not endpoint[9:].replace("-", "").strip("0"):
        return
    scopes = match.findtext("d:Scopes", "", ns).lower().split()
    if "onvif://www.onvif.org/type/video_encoder" not in scopes:
        return
    addresses = match.findtext("d:XAddrs", "", ns).split()
    if any(re.fullmatch(r"https?://" + re.escape(peer) + r"(?::[0-9]{1,5})?/[^?#]+", a) for a in addresses):
        return c.digest(["onvif-legacy", endpoint])


def onvif(packet, message, peer=None, hints=None):
    if len(packet) > 16384:
        return []
    try:
        root = fromstring(packet, forbid_dtd=True)
    except (ValueError, LookupError, ParseError, DefusedXmlException):
        return []
    ns = {"s": SOAP, "a": ADDRESSING, "d": WS}
    if (
        root.tag != "{" + SOAP + "}Envelope"
        or len(root.findall("s:Header/a:RelatesTo", ns)) != 1
        or not same_probe(root.findtext("s:Header/a:RelatesTo", "", ns), message)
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
        if not endpoint.startswith(("urn:uuid:", "uuid:")):
            continue
        ident = valid_uuid(endpoint.split(":")[-1]) or legacy_video(match, ns, peer, endpoint)
        if ident:
            if ident not in result:
                result.append(ident)
            scopes = match.findtext("d:Scopes", "", ns).lower().split()
            if hints is not None and "onvif://www.onvif.org/type/ptz" in scopes:
                hints[key("camera", ident)] = "ptz"
    return result


async def responses(interface, camera, hints=None):
    """Bounded local multicast discovery, with unicast replies on the selected interface."""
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
        if not camera:
            # Some devices (including Valetudo) ignore ssdp:all.
            await loop.sock_sendto(sock, ssdp_query(root=True), (GROUP, port))
            await loop.sock_sendto(sock, ssdp_query(inventory=True), (GROUP, port))
        try:
            async with asyncio.timeout(3):
                for _ in range(96):
                    packet, (ip, _) = await loop.sock_recvfrom(sock, 16385)
                    if not dns.local_address(ip, [interface]):
                        continue
                    if camera:
                        result.extend(
                            (kind, ident, ip, protocol) for ident in onvif(packet, message, ip, hints)
                        )
                    else:
                        result.extend(
                            (group, ident, ip, via) for group, ident, via in ssdp_rows(packet, hints, peer=ip)
                        )
        except TimeoutError:
            pass
    return result


GENERIC = {"registered": 1, "workstation": 2, "unknown": 3, "other": 4, "neighbor": 5}


def summarize(rows, preferred=None):
    # Drop conflicting announcements. Keep a generic service only if the host
    # did not offer a more specific identity. Discard addresses at this boundary.
    hosts = defaultdict(set)
    labels = defaultdict(set)
    known = set()
    media = set()
    # Keep an existing AirGradient adapter's stable HTTP identity if the same
    # unit also advertises its vendor service. Other categories still block it.
    if preferred:
        air = {
            ip
            for kind, ident, ip, _ in rows
            if kind == "unknown"
            and preferred.get(key(kind, ident), {}).get("family") == c.digest("airgradient")
        }
        rows = [
            r for r in rows if not (r[0] == "climate" and r[3] == "AirGradient" and r[2] in air)
        ]
    for kind, ident, ip, method in rows:
        hosts[kind, ident].add(ip)
        if kind in profiles.GROUPS:
            via = "SSDP" if method.startswith("SSDP/") else "mDNS"
            labels[kind, ident, ip, via].add(method.removeprefix("SSDP/"))
        if kind not in GENERIC:
            known.add(ip)
        if kind == "media":
            media.add(ip)
    emitted = set()
    results = []

    def priority(row):
        kind, ident, ip, method = row
        # A specific device wins over generic web and workstation announcements.
        # Keep the existing HTTP sensor identity when a workstation is also present.
        sensor = kind == "unknown" and preferred and key(kind, ident) in preferred
        return (
            kind in GENERIC,
            not sensor,
            GENERIC.get(kind, 0),
            kind,
            method == "AirPlay" or method.startswith("SSDP/"),
            ident,
            ip,
        )

    for kind, ident, ip, method in sorted(rows, key=priority):
        generic = kind in GENERIC
        if len(hosts[kind, ident]) != 1 or generic and ip in known:
            continue
        if kind == "tv" and ip in media:
            continue
        # A dual encoder can advertise two endpoints on one host. XAddrs are
        # transport alternatives, never channel identities or connection targets.
        slot = ("generic" if generic else kind, ident if kind == "camera" else ip)
        if slot in emitted:
            continue
        emitted.add(slot)
        item = {"id": key(kind, ident), "kind": kind, "via": method}
        if kind in profiles.GROUPS:
            via = "SSDP" if method.startswith("SSDP/") else "mDNS"
            item.update(
                via=via, profiles=sorted(labels[kind, ident, ip, via])[: profiles.MAX_LABELS]
            )
        results.append(item)
    # Cache hints never displace services or increase the adapter target limits.
    services = [item for item in results if item["kind"] != "neighbor"]
    passive = [item for item in results if item["kind"] == "neighbor"]
    return services[:MAX] + passive[:MAX_NEIGHBORS]


async def collect(local, targets=None, players=None, *, recent=None, index=0, plugs=None, equipment=None,
                  passive=()):
    if not local:
        return "interface", []
    metadata = {}
    hints = {}
    jobs = [mdns(local, targets, metadata if players is not None else None, recent, index, hints,
                 **({"plugs": plugs} if plugs is not None else {}),
                 **({"equipment": equipment} if equipment is not None else {}))]
    for interface in local[:8]:
        jobs.extend([responses(interface, False, hints), responses(interface, True, hints)])
    parts = await asyncio.gather(*jobs, return_exceptions=True)
    valid = [rows for rows in parts if isinstance(rows, list)]
    status = "ready" if len(valid) == len(parts) else "partial" if valid or passive else "error"
    rows = [r for part in valid for r in part]
    rows.extend(passive)
    items = summarize(rows, targets)
    if equipment is not None:
        from ..adapters.equipment import project
        for kind, ident, ip, via in rows:
            ref = key(kind,ident)
            if kind=="media" and via=="SSDP" and hints.get(ref)=="avr":
                equipment.setdefault(ref,[]).append(dict(ip=ip,driver="avr"))
        project(items, equipment, status == "ready")
    if plugs is not None:
        approved = {r["id"] for r in items if r["kind"] == "shelly" and status == "ready"}
        for ident in list(plugs):
            if ident not in approved:
                del plugs[ident]
    for item in items:
        # A partial round or a missing player wizard must not expose a foreign device.
        if item["via"] == "SSDP" and (refs := hints.get(("ssdp", item["id"]))):
            item["ssdpRefs"] = refs
        if model := hints.get(item["id"]):
            item["visual"] = model
    # Accept only an unambiguous Samsung service with an actual UUID. Other
    # vendor strings stay inventory-only. No network URLs enter the snapshot.
    vendors, hosts = defaultdict(set), defaultdict(set)
    for kind, ident, ip, via in rows:
        if kind == "tv" and via == "SSDP/Samsung TV" and (uid := hints.get(("samsung", ident))):
            vendors[ip].add(uid)
            hosts[uid].add(ip)
    samsung = {ip: uid for ip, ids in vendors.items() if len(ids) == 1
               for uid in ids if len(hosts[uid]) == 1}
    if players is not None and status == "ready":
        televisions = {r["id"]: r for r in items if r["kind"] == "tv" and r["via"] == "SSDP"}
        approved = {r["id"]: r["via"] for r in items if r["kind"] == "media"}
        for kind, ident, ip, via in rows:
            ref = key(kind, ident)
            if approved.get(ref) == via and re.fullmatch("[a-f0-9]{32}", ident):
                players[ref] = dict(ip=ip, uuid=ident, via=via)
                if via == "mDNS":
                    players[ref].update(metadata.get((ident, ip), {}))
                elif ip in samsung:
                    players[ref]["samsung"] = True
            elif (ref in televisions and via == "SSDP/Samsung TV" and ip in samsung
                  and hints.get(("samsung", ident)) == samsung[ip]):
                televisions[ref]["receiver"] = True
                players[ref] = dict(ip=ip, uuid=samsung[ip], via="SSDP", samsung=True)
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
    from ..shelly.gateway import TARGETS as SHELLY
    from ..adapters.equipment import TARGETS as EQUIPMENT

    enabled = os.getenv("B1_ADAPTERS_ENABLED") == "true"
    os.umask(0o077)
    recent = {}
    previous = ()
    index = 0
    while True:
        started = time.monotonic()
        targets = {} if enabled else None
        plugs = {} if enabled else None
        equipment = {} if enabled else None
        players = {} if Path("/players").is_dir() else None
        try:
            adapters = ifaddr.get_adapters()
            selected = os.getenv("B1_DISCOVERY_INTERFACE", "")
            local = dns.interfaces(adapters, selected)
            if tuple(local) != previous:
                recent.clear()
                previous = tuple(local)
            status, items = await asyncio.wait_for(
                collect(local, targets, players, recent=recent, index=index, plugs=plugs,
                        equipment=equipment, passive=neighbors.read(adapters, selected)), 10
            )
            index += 1
        except (OSError, ValueError, RuntimeError, TypeError):
            status, items = "error", []
        if enabled:
            rpc.save(EQUIPMENT, {"at": time.monotonic(), "targets": equipment if status == "ready" else {}})
            rpc.save(SHELLY, {"at": time.monotonic(), "targets": plugs if status == "ready" else {}})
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
