"""No live network, USB, audio, robot or credentials required."""

import asyncio
import ipaddress
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_jarvis55 as base
import test_jarvis65 as esp
import test_speakers as speakers
import test_valetudo as robots
import test_wled as lights
from zeroconf import ServiceInfo, ServiceStateChange

from app.cinema import onboarding, provision
from app.discovery import lan, neighbors, profiles, upnp, visuals
from app.discovery.directory import Directory, read_snapshot
from app.nodes import discovery as dns
from app.nodes import rpc

P = base.P
UID = "c435803a-2d46-422e-9053-fb70a0a80681"
IP = "192.168.65.40"
MAC = "000102030405"
ESP = lan.key("esp", MAC)
SAMSUNG = (
    "urn:samsung.com:device:RemoteControlReceiver:1",
    "urn:samsung.com:service:MainTVAgent2:1",
)


def ssdp_refs(uid=UID):
    compact = uid.replace("-", "")
    return [lan.c.digest("uuid:" + uid), lan.c.digest("uuid:" + compact),
            lan.key("media", compact), lan.key("valetudo", compact)]


def item(kind="esp", ident=MAC, via="mDNS"):
    return {"kind": kind, "id": lan.key(kind, ident), "via": via}


def ssdp_packet(target, ident=UID):
    return (
        f"HTTP/1.1 200 OK\r\nST: {target}\r\nUSN: uuid:{ident}::{target}\r\n"
        "LOCATION: http://example.invalid/ignore\r\n\r\n"
    ).encode()


def valetudo_packet():
    return (
        "HTTP/1.1 200 OK\r\nST: upnp:rootdevice\r\n"
        f"USN: uuid:{UID}::upnp:rootdevice\r\nCACHE-CONTROL: max-age=1800\r\n"
        f"SERVER: Valetudo/2026.10.0 UPnP/1.1\r\nLOCATION: http://{IP}:80/_ssdp/valetudo.xml\r\n\r\n"
    ).encode()


def announce(directory, *items, status="ready", age=0):
    rpc.save(
        directory.path, {"status": status, "items": items, "at": time.monotonic() - age}
    )


class Multicast(unittest.IsolatedAsyncioTestCase):
    async def test_valetudo_without_mqtt_same_host_three_announcements(self):
        local = [ipaddress.IPv4Interface("192.168.65.2/24")]
        direct, web = "_valetudo._tcp.local.", "_http._tcp.local."
        records = {direct, web}
        props = {"id": "Private-Robot", "model": "E20 Evo Plus", "manufacturer": "Eureka",
                 "version": "2026.10.0", "name": "untrusted name"}

        async def service(queries, local, observe, **kwargs):
            by_type = {s.kind: s for s in queries}
            self.assertIn(direct, by_type)
            items = {}
            for kind in records:
                instance = "Valetudo Private-Robot" + (" Web" if kind == web else "")
                info = ServiceInfo(kind, instance + "." + kind, server="valetudo-private-robot.local.",
                                   port=80 if kind == web else 8080, parsed_addresses=[IP], properties=props)
                ident, ip = dns.candidate(by_type[kind], info, local)
                observe(kind, info, ident, ip)
                items[kind] = {ident: ip}
            return items

        async def replies(interface, camera, hints):
            if camera:
                return []
            return [(k, i, IP, method) for k, i, method in lan.ssdp_rows(valetudo_packet(), peer=IP)]

        with patch.object(dns, "browse_many", service), patch.object(lan, "responses", replies):
            targets, players, equipment, plugs = {}, {}, {}, {}
            status, (row,) = await lan.collect(local, targets, players, equipment=equipment, plugs=plugs)
            self.assertEqual(status, "ready")
            self.assertEqual((row["kind"], row["via"], row["profiles"]),
                             ("valetudo", "mDNS", ["Eureka E20 Evo Plus"]))
            self.assertFalse(targets or players or equipment or plugs)
            for private in (IP, "untrusted", "Private", "private", UID, "2026.10.0"):
                self.assertNotIn(private, json.dumps(row))
            for source in (web, direct):
                records = {source}
                self.assertEqual(await lan.collect(local), ("ready", [row]))
            props["model"] = "E20 Evo Plus; foreign text"
            self.assertEqual((await lan.collect(local))[1][0]["profiles"], ["Valetudo"])
            records = {web}
            props["id"] = "mismatch"
            self.assertEqual((await lan.mdns(local))[0][0], "unknown")
            records = set()
            status, (ssdp,) = await lan.collect(local, targets, players)
            self.assertEqual(ssdp, item("valetudo", UID.replace("-", ""), "SSDP") | {"profiles": ["Valetudo"]})
            self.assertFalse(targets or players)

    async def test_ssdp_query_and_opaque_unknown_manufacturers(self):
        loop = asyncio.get_running_loop()
        iface = ipaddress.IPv4Interface("192.168.65.2/24")
        packet = valetudo_packet()
        with (
            patch.object(lan.socket, "socket"),
            patch.object(loop, "sock_sendto", AsyncMock()) as send,
            patch.object(loop, "sock_recvfrom", AsyncMock(side_effect=[
                (packet, ("192.168.66.3", 1900)), (packet, (IP, 1900)), TimeoutError()
            ])),
        ):
            (row,) = await lan.responses(iface, False)
        self.assertEqual(row, ("valetudo", UID.replace("-", ""), IP, "SSDP/Valetudo"))
        self.assertEqual(len(send.await_args_list), 3)
        self.assertTrue(all(call.args[2] == (lan.GROUP, 1900) for call in send.await_args_list))
        self.assertTrue(any(b"\r\nST: upnp:rootdevice\r\n" in call.args[1] for call in send.await_args_list))
        self.assertFalse(lan.ssdp(packet))
        for data in (
            ssdp_packet("upnp:rootdevice"),
            f"HTTP/1.1 200 OK\r\nST: uuid:{UID}\r\nUSN: uuid:{UID}\r\n\r\n".encode(),
            ssdp_packet("urn:example.org:device:NewAppliance:2"),
            ssdp_packet("urn:example.org:service:DeviceService:1"),
            packet.replace(IP.encode(), b"example.invalid"),
            packet.replace(b"80/", b"65536/"),
            packet.replace(b"valetudo.xml", b"valetudo.xml?other"),
            packet.replace(b"Valetudo/", b"Other/"),
        ):
            (generic,) = lan.ssdp_rows(data, peer=IP)
            self.assertEqual((generic[0], generic[2]), ("other", "SSDP/UPnP"))
            self.assertEqual(lan.summarize([row, ("other", generic[1], IP, generic[2])]),
                             lan.summarize([row]))
        for bad in (packet.replace(b"ST:", b"ST: x\r\nST:"), packet[:-1],
                    packet.replace(b"ST: upnp", b"ST: other"), ssdp_packet("http://example.invalid")):
            self.assertFalse(lan.ssdp_rows(bad, peer=IP))

    async def test_local_neighbor_cache_is_passive_scoped_and_lower_priority(self):
        def nic(name, ip):
            return SimpleNamespace(name=name, ips=[SimpleNamespace(ip=ip, network_prefix=24)])

        adapters = [nic("lan0", "192.168.65.2"), nic("lan1", "192.168.65.3"),
                    nic("docker0", "172.17.0.1"), nic("tailscale0", "10.0.0.1")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "arp"
            self.assertFalse(neighbors.read(adapters, path=path))
            path.write_text("""IP address HW type Flags HW address Mask Device
192.168.65.40 0x1 0x2 00:01:02:03:04:05 * lan0
192.168.65.41 0x1 0x2 02:01:02:03:04:06 * lan1
192.168.65.42 0x1 0x2 02:01:02:03:04:07 * lan0
192.168.65.42 0x1 0x2 02:01:02:03:04:08 * lan1
192.168.65.43 0x1 0x2 02:01:02:03:04:09 * lan0
192.168.65.44 0x1 0x2 02:01:02:03:04:09 * lan0
192.168.65.45 0x1 0x0 00:00:00:00:00:00 * lan0
192.168.65.46 0x1 0x6 00:01:02:03:04:10 * lan0
192.168.65.47 0x1 0x2 01:01:02:03:04:11 * lan0
192.168.65.48 0x1 0x2 00:00:00:00:00:00 * lan0
192.168.65.49 0x1 0x2 02:01:02:03:04:13 * docker0
192.168.65.50 0x1 0x2 invalid * lan0
192.168.65.3 0x1 0x2 02:01:02:03:04:14 * lan0
192.168.65.255 0x1 0x2 02:01:02:03:04:15 * lan0
192.168.72.7 0x1 0x2 02:01:02:03:04:16 * lan0
172.17.0.2 0x1 0x2 02:01:02:03:04:17 * docker0
10.0.0.2 0x1 0x2 02:01:02:03:04:18 * tailscale0
malformed
""")
            hints = neighbors.read(adapters, path=path)
            self.assertEqual({row[2] for row in hints}, {IP, "192.168.65.41"})
            self.assertFalse(neighbors.read(adapters, "wrong", path))
            # The conflict for .42 is on a different NIC and outside the selected scope.
            self.assertEqual({row[2] for row in neighbors.read(adapters, "lan0", path)}, {IP, "192.168.65.42"})
        with (
            patch.object(lan, "mdns", AsyncMock(return_value=[("printer", "test", IP, "IPP")])),
            patch.object(lan, "responses", AsyncMock(return_value=[])),
        ):
            status, items = await lan.collect(dns.interfaces(adapters), passive=hints)
        self.assertEqual(status, "ready")
        self.assertEqual([x["kind"] for x in items], ["printer", "neighbor"])
        self.assertEqual(set(items[1]), {"kind", "id", "via"})
        self.assertFalse(any(x in json.dumps(items) for x in ("192.168", "02:01", "020102030406", "lan1")))
        with (
            patch.object(lan, "mdns", AsyncMock(side_effect=OSError)),
            patch.object(lan, "responses", AsyncMock(side_effect=OSError)),
        ):
            status, items = await lan.collect(dns.interfaces(adapters), passive=hints)
            self.assertEqual(status, "partial")
            self.assertEqual([x["kind"] for x in items], ["neighbor", "neighbor"])

    async def test_dynamic_creality_in_background_no_manual_trigger_or_stale_results(self):
        local = [ipaddress.IPv4Interface("192.168.65.2/24")]
        dynamic = "_Creality-ABCDEF01234567._udp.local."
        seen, recent, sent = [], {}, []
        announced = [dynamic, "_bad--label._udp.local.", "_anything._tcp.invalid."]
        available = {dynamic}
        extra = []

        def watch(zc, types, handlers):
            batch = [types] if isinstance(types, str) else types
            seen.extend(batch)
            for kind in batch:
                if kind == dns.ENUMERATION:
                    for service in announced:
                        handlers[0](zc, kind, service, ServiceStateChange.Added)
                elif kind in available:
                    handlers[0](zc, kind, "Private K2." + kind, ServiceStateChange.Added)
            mock = AsyncMock()
            sent.append(mock)
            return mock

        async def resolve(kind, name, timeout):
            return ServiceInfo(
                kind,
                name,
                port=1777,
                parsed_addresses=[IP],
                server="Lab-K2.local.",
                properties={"url": "ignore"},
            )

        with (
            patch("zeroconf.asyncio.AsyncZeroconf") as zc,
            patch("zeroconf.asyncio.AsyncServiceBrowser", side_effect=watch),
            patch.object(dns.asyncio, "sleep", AsyncMock()),
            patch.object(lan, "responses", AsyncMock(return_value=[])),
        ):
            zc.return_value.__aenter__.return_value.async_get_service_info.side_effect = resolve
            for i in range(3):
                targets, players = {}, {}
                status, items = await lan.collect(local, targets, players, recent=recent, index=i)
                self.assertEqual(status, "ready")
                self.assertFalse(targets or players)
                self.assertIn(dns.ENUMERATION, seen)
                self.assertIn(dynamic, seen)
                self.assertNotIn("_bad--label._udp.local.", seen)
                self.assertNotIn("_anything._tcp.invalid.", seen)
                self.assertLessEqual(len(seen), len(lan.SERVICES) + lan.WINDOW + dns.MAX_TYPES + 1)
                self.assertTrue(all(b.async_cancel.await_count == 1 for b in sent))
                if i < 2:
                    (row,) = items
                    self.assertEqual(row["profiles"], ["Creality K2"])
                    self.assertEqual(row["kind"], "print3d")
                    self.assertFalse(
                        any(x in json.dumps(row) for x in (IP, "ABCDEF", "Lab", "Private"))
                    )
                    extra.append(row["id"])
                else:
                    self.assertFalse(items)
                announced.clear()
                if i == 1:
                    available.clear()
                seen.clear()
            self.assertEqual(extra[0], extra[1])
            recent[dynamic] = time.monotonic() - 150
            await lan.mdns(local, recent=recent)
            self.assertNotIn(dynamic, seen)
            self.assertFalse(recent)
            # A device replying solely to one of the rotating queries is
            # still queried in the next window, with no cached endpoint.
            available.add(lan.ROTATING[0])
            self.assertTrue(await lan.mdns(local, recent=recent, index=0))
            seen.clear()
            self.assertTrue(await lan.mdns(local, recent=recent, index=1))
            self.assertIn(lan.ROTATING[0], seen)

    def test_dynamic_names_and_known_service_boundaries(self):
        for invalid in (
            "_bad--label._udp.local.",
            "_test._sub._xyz._tcp.local.",
            "_123._udp.local.",
            "_x._tcp.example.",
            "_safe\\000._tcp.local.",
            "_http._tcp.local.",
            "_googlecast._tcp.local.",
            "_wled._tcp.local.",
            "_a" + "z" * 70 + "._tcp.local.",
        ):
            self.assertIsNone(lan.advertised(invalid), invalid)
        self.assertIsNotNone(lan.advertised("_vendor-123._udp.local."))
        windows = [
            lan.round_services(i) for i in range((len(lan.ROTATING) + lan.WINDOW - 1) // lan.WINDOW)
        ]
        self.assertTrue(all(len(batch) <= len(lan.SERVICES) + lan.WINDOW for batch in windows))
        self.assertTrue(set(lan.ROTATING) <= {s.kind for batch in windows for s in batch})
        self.assertEqual(lan.round_services(len(windows)), windows[0])
        service = "_creality-id._udp.local."
        for model, result in (
            ("K2-Pro", "Creality K2 Pro"),
            ("K2Plus", "Creality K2 Plus"),
            ("K2 SE", "Creality K2 SE"),
            ("K20", "Creality"),
        ):
            info = ServiceInfo(service, model + "." + service, port=1234, server="test.local.")
            self.assertEqual(profiles.creality_model(info), result)

    async def test_udp_names_never_become_pairing_candidates_and_unknown_types_are_private(self):
        replies = {
            "_airplay._udp.local.": {"a" * 64: IP},
            "_new-device-serial._tcp.local.": {"b" * 64: "192.168.65.81"},
        }
        with patch.object(dns, "browse_many", AsyncMock(return_value=replies)):
            items = lan.summarize(await lan.mdns([object()]))
        self.assertEqual([x["kind"] for x in items], ["tv", "other"])
        self.assertEqual(items[1]["profiles"], ["DNS-SD"])
        self.assertNotIn("serial", json.dumps(items))

    def test_ssdp_inventory_is_closed_and_does_not_add_setup_targets(self):
        self.assertIn(b"ST: ssdp:all", lan.ssdp_query(inventory=True))
        for target, (kind, label) in upnp.PROFILES.items():
            # Vendor-only IDs must stay inventory-only even for Samsung.
            ident = "vendor-display" if target in {t.lower() for t in SAMSUNG} else UID
            packet = ssdp_packet(target, ident)
            (row,) = lan.ssdp_rows(packet)
            self.assertFalse(lan.ssdp(packet))
            self.assertFalse(lan.ssdp_rows(packet.replace(b"ST: ", b"ST: bad", 1)))
            (projected,) = lan.summarize([(row[0], row[1], IP, row[2])])
            self.assertEqual(projected["kind"], kind)
            self.assertEqual(projected["via"], "SSDP")
            self.assertEqual(projected["profiles"], [label])
            profiles.validate(kind, [label], "SSDP")
        display = ("tv", "samsung", IP, "SSDP/Samsung TV")
        receiver = ("media", UID, IP, "SSDP")
        self.assertEqual(lan.summarize([display, receiver]), lan.summarize([receiver]))
        hp = ("printer", "xyz", IP, "IPP")
        self.assertEqual(
            lan.summarize([hp, ("printer", "abc", IP, "SSDP/UPnP-Druck")]), lan.summarize([hp])
        )

    def test_ssdp_only_renderers_and_no_location(self):
        packet = (
            f"HTTP/1.1 200 OK\r\nST: {lan.RENDERER}\r\nUSN: uuid:{UID}::{lan.RENDERER}\r\n"
            "LOCATION: http://example.invalid/ignore\r\n\r\n"
        ).encode()
        self.assertEqual(lan.ssdp(packet), [UID.replace("-", "")])
        hints = {}
        lan.ssdp_rows(
            packet.replace(b"LOCATION:", b"Server: Samsung UE49KS7090UXZG\r\nLOCATION:"), hints
        )
        ref = lan.key("media", UID.replace("-", ""))
        self.assertEqual(hints, {ref: "ks7090", ("ssdp", ref): ssdp_refs()})
        self.assertNotIn(UID.replace("-", ""), repr(hints))
        self.assertIn(b"MediaRenderer:1", lan.ssdp_query())
        for bad in (
            packet[:-1],
            packet.replace(b"Renderer", b"Server"),
            packet.replace(b"ST:", b"ST: x\r\nST:"),
            packet.replace(UID.encode(), b"http://127.0.0.1"),
            b"1" * 9000,
        ):
            self.assertFalse(lan.ssdp(bad))

    async def test_visual_hints_discard_private_names_and_are_class_bound(self):
        async def service(profiles, local, observe, **kwargs):
            entries = {}
            for kind, host, model in (
                ("_ipp._tcp.local.", "private", "HP LaserJet MFP M140w"),
                ("_rfb._tcp.local.", "StellarMate-2", ""),
                ("_smb._tcp.local.", "StellarMate-2", ""),
            ):
                info = ServiceInfo(
                    kind,
                    "Private." + kind,
                    server=host + ".local.",
                    port=1234,
                    parsed_addresses=[IP],
                    properties={"ty": model},
                )
                observe(kind, info, host, IP)
                entries[kind] = {host: IP}
            return entries

        with (
            patch.object(dns, "browse_many", service),
            patch.object(lan, "responses", AsyncMock(return_value=[])),
        ):
            status, items = await lan.collect([object()])
        self.assertEqual(status, "ready")
        self.assertEqual(
            {i["kind"]: i["visual"] for i in items},
            {"printer": "m140w", "vnc": "stellarmate", "storage": "stellarmate"},
        )
        for value in ("private", "StellarMate-2", "LaserJet", IP):
            self.assertNotIn(value, json.dumps(items))
        self.assertEqual(visuals.match("terminal"), "b1")
        self.assertEqual(visuals.match("media", "Samsung TV"), "")
        self.assertEqual(visuals.match("vnc", "Samsung UE49KS7090"), "")
        self.assertEqual(visuals.match("print3d", "Creality K2 Pro"), "")

    def test_onvif_requires_matching_exchange_and_camera(self):
        message = "urn:uuid:" + UID
        packet = f"""<s:Envelope xmlns:s="{lan.SOAP}" xmlns:a="{lan.ADDRESSING}" xmlns:d="{lan.WS}">
        <s:Header><a:RelatesTo>{message}</a:RelatesTo><a:Action>{lan.WS}/ProbeMatches</a:Action></s:Header>
        <s:Body><d:ProbeMatches><d:ProbeMatch>
        <a:EndpointReference><a:Address>urn:uuid:{UID}</a:Address></a:EndpointReference>
        <d:Types>dn:NetworkVideoTransmitter tds:Device</d:Types><d:XAddrs>http://example.invalid/ignore</d:XAddrs>
        </d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>""".encode()
        self.assertIn(message.encode(), lan.probe(message))
        self.assertEqual(lan.onvif(packet, message), [UID.replace("-", "")])
        self.assertFalse(lan.onvif(packet, "unrelated"))
        for bad in (
            b"<",
            packet.replace(b"NetworkVideoTransmitter", b"Other"),
            b"<!DOCTYPE test>" + packet,
            b'<!DOCTYPE test [<!ENTITY a "unsafe">]>' + packet,
            packet * 20,
        ):
            self.assertFalse(lan.onvif(bad, message))

    def test_short_camera_endpoint_still_needs_exact_challenge_and_sender(self):
        message = "urn:uuid:" + UID
        short = "urn:uuid:123456-1234-5678-9876543210ab"
        template = f"""<s:Envelope xmlns:s="{lan.SOAP}" xmlns:a="{lan.ADDRESSING}" xmlns:d="{lan.WS}">
        <s:Header><a:RelatesTo>uuid:{UID.upper()}</a:RelatesTo><a:Action>{lan.WS}/ProbeMatches</a:Action></s:Header>
        <s:Body><d:ProbeMatches><d:ProbeMatch>
        <a:EndpointReference><a:Address>{short}</a:Address></a:EndpointReference>
        <d:Types>dn:NetworkVideoTransmitter tds:Device</d:Types>
        <d:Scopes>onvif://www.onvif.org/type/video_encoder onvif://www.onvif.org/type/ptz</d:Scopes>
        <d:XAddrs>http://192.168.3.22:8000/onvif/device_service</d:XAddrs>
        </d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>"""
        hints = {}
        peer = "192.168.3.22"
        ident, = lan.onvif(template.encode(), message, peer, hints)
        self.assertEqual(hints, {lan.key("camera", ident): "ptz"})
        self.assertNotIn(short, ident)
        self.assertFalse(lan.onvif(template.encode(), message, peer+"2"))
        self.assertFalse(lan.onvif(template.encode(), message+"0", peer))
        self.assertFalse(lan.onvif(template.encode(), message))
        for bad in (template.replace("video_encoder","printer"), template.replace(short,short[:-1]),
                    template.replace("NetworkVideoTransmitter","Other"), template.replace(UID.upper(),"bogus")):
            self.assertFalse(lan.onvif(bad.encode(), message, peer))

    async def test_background_onvif_passes_ptz_hint_to_directory_without_addresses(self):
        async def replies(interface, camera, hints=None):
            if not camera:
                return []
            if hints is not None:
                hints[lan.key("camera", UID)] = "ptz"
            return [("camera", UID, IP, "WS-Discovery")] * 2

        with (
            patch.object(lan, "mdns", AsyncMock(return_value=[])),
            patch.object(lan, "responses", replies),
            tempfile.TemporaryDirectory() as tmp,
        ):
            status, items = await lan.collect([object()])
            path = Path(tmp) / "services.json"
            rpc.save(path, {"at": time.monotonic(), "status": status, "items": items})
            expected = dict(item("camera", UID, "WS-Discovery"), visual="ptz")
            self.assertEqual(read_snapshot(path), ("ready", [expected]))

    def test_mdns_profiles_and_binding(self):
        local = [ipaddress.IPv4Interface("192.168.65.2/24")]
        for service in lan.SERVICES:
            info = ServiceInfo(
                service.kind,
                "Test." + service.kind,
                port=service.port or 15901,
                parsed_addresses=[IP],
                server="node.local.",
                properties={"mac": MAC, "id": UID, "url": "ignore"},
            )
            ident, ip = dns.candidate(service, info, local)
            self.assertEqual(ip, IP)
            self.assertNotIn("Test", ident)
            if service.kind.startswith("_esphomelib"):
                self.assertEqual(ident, MAC)
        for ip in (
            "127.0.0.1",
            "192.168.65.0",
            "192.168.65.2",
            "192.168.65.255",
            "192.168.66.2",
            "8.8.8.8",
        ):
            self.assertIsNone(dns.local_address(ip, local))

    def test_stable_dhcp_key_conflicts_and_no_network_text(self):
        row = ("esp", MAC, IP, "mDNS")
        moved = ("esp", MAC, "192.168.65.52", "mDNS")
        self.assertEqual(lan.summarize([row]), lan.summarize([moved]))
        self.assertFalse(lan.summarize([row, moved]))
        self.assertEqual(
            lan.summarize([row, row, ("unknown", "untrusted", IP, "mDNS")]), [item()]
        )
        self.assertNotIn(IP, json.dumps(lan.summarize([row])))

    async def test_media_metadata_private_and_playable_profile_preferred(self):
        uid = UID.replace("-", "")
        kind = "_googlecast._tcp.local."
        info = ServiceInfo(
            kind,
            "TV." + kind,
            port=8009,
            parsed_addresses=[IP],
            properties={"id": uid, "md": "Testgerät", "fn": "Salon"},
        )

        async def service(profiles, local, observe, **kwargs):
            observe(kind, info, uid, IP)
            return {kind: {uid: IP}, "_airplay._tcp.local.": {"0" * 64: IP}}

        with (
            patch.object(dns, "browse_many", service),
            patch.object(lan, "responses", AsyncMock(return_value=[])),
        ):
            players = {}
            status, items = await lan.collect([object()], players=players)
        self.assertEqual(status, "ready")
        self.assertEqual(items, [item("media", uid)])
        self.assertNotIn("Salon", json.dumps(items))
        self.assertEqual(players[items[0]["id"]]["model"], "Testgerät")

    def test_common_services_cannot_fill_the_entire_resolution_queue(self):
        names = set()
        for i in range(dns.MAX_RESULTS * 3):
            dns._reserve(names, ("_http._tcp.local.", str(i)))
        vnc = ("_rfb._tcp.local.", "Desktop._rfb._tcp.local.")
        dns._reserve(names, vnc)
        dns._reserve(names, vnc)
        dns._reserve(names, ("_http._tcp.local.", "extra"))
        self.assertIn(vnc, names)
        self.assertEqual(len(names), dns.MAX_RESULTS * 2)

    def test_inventory_accepts_advertised_ports_but_keeps_adapter_bindings(self):
        local = [ipaddress.IPv4Interface("192.168.65.2/24")]
        services = {s.kind: s for s in lan.SERVICES}
        self.assertEqual(len(services), len(lan.SERVICES))

        def candidate(kind, port, address=IP, host="Lab.local.", name="Screen"):
            service = services[kind + ".local."]
            info = ServiceInfo(
                service.kind,
                name + "." + service.kind,
                port=port,
                parsed_addresses=[address],
                server=host,
            )
            return dns.candidate(service, info, local)

        first = candidate("_rfb._tcp", 5900)
        self.assertEqual(first[1], IP)
        self.assertEqual(
            first[0], candidate("_vnc._tcp", 5999, "192.168.65.81", "lab.LOCAL.", "other")[0]
        )
        self.assertIsNone(candidate("_rfb._tcp", 0))
        self.assertIsNone(candidate("_rfb._tcp", 5900, "192.168.77.3"))
        self.assertIsNone(candidate("_rfb._tcp", 5900, host="lab.example."))
        self.assertIsNone(candidate("_http._tcp", 8080))
        self.assertIsNone(candidate("_googlecast._tcp", 5900))
        self.assertNotIn("lab", first[0])

    async def test_vnc_and_shares_survive_generic_fallback_without_leaking_names(self):
        host = "a" * 64
        replies = {
            "_rfb._tcp.local.": {host: IP},
            "_vnc._tcp.local.": {host: IP},
            "_smb._tcp.local.": {host: IP},
            "_workstation._tcp.local.": {host: IP},
            "_http._tcp.local.": {"ignore": IP},
        }
        with (
            patch.object(dns, "browse_many", AsyncMock(return_value=replies)),
            patch.object(lan, "responses", AsyncMock(return_value=[])),
        ):
            targets, players = {}, {}
            status, items = await lan.collect([object()], targets, players)
        self.assertEqual(status, "ready")
        self.assertEqual(
            items,
            [
                item("storage", host) | {"profiles": ["SMB"]},
                item("vnc", host) | {"profiles": ["RFB", "VNC"]},
            ],
        )
        self.assertFalse(targets or players)
        self.assertNotIn(IP, json.dumps(items))
        self.assertNotIn(host, json.dumps(items))
        self.assertFalse(
            lan.summarize([("vnc", host, IP, "RFB"), ("vnc", host, "192.168.65.81", "VNC")])
        )

    async def test_catalogue_projection_and_maximum_snapshot(self):
        expected = set(profiles.SERVICES)
        self.assertTrue(
            {
                "_rfb._tcp.local.",
                "_vnc._tcp.local.",
                "_ipps._tcp.local.",
                "_nfs._tcp.local.",
                "_plexmediasvr._tcp.local.",
                "_matterc._udp.local.",
            }
            <= expected
        )
        self.assertEqual({s.kind for s in lan.SERVICES if s.port is None}, profiles.DIRECT)
        self.assertTrue(all(lan.advertised(name) for name in expected))
        queries = {s.kind for s in lan.SERVICES} | expected
        self.assertGreaterEqual(len(queries), 700)
        self.assertNotIn("_wled._tcp.local.", queries)
        for group, values in profiles.GROUPS.items():
            replies = {name + ".local.": {"a" * 64: IP} for name in values.services}
            if not replies:
                continue
            with patch.object(dns, "browse_many", AsyncMock(return_value=replies)):
                (row,) = lan.summarize(await lan.mdns([object()]))
            self.assertEqual(row["kind"], group)
            self.assertEqual(
                row["profiles"], sorted(set(values.services.values()))[: profiles.MAX_LABELS]
            )
            profiles.validate(group, row["profiles"])
        labels = sorted(profiles.LABELS["registered"], key=lambda x: -len(json.dumps(x)))
        rows = [
            item("registered", i) | {"profiles": sorted(labels[: profiles.MAX_LABELS])}
            for i in range(lan.MAX)
        ]
        self.assertLessEqual(
            len(json.dumps({"at": time.monotonic(), "status": "ready", "items": rows})),
            lan.MAX_SNAPSHOT,
        )

    async def test_isolated_failures_are_reported(self):
        self.assertEqual(await lan.collect([]), ("interface", []))
        with (
            patch.object(
                lan, "mdns", AsyncMock(return_value=[("esp", MAC, IP, "mDNS")])
            ),
            patch.object(lan, "responses", AsyncMock(side_effect=OSError)),
        ):
            self.assertEqual(await lan.collect([object()]), ("partial", [item()]))


class Register(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.directory = self.d.discovery
        self.directory.path = self.root / "services.json"
        announce(self.directory, item())

    def state(self, p=P):
        return self.directory.state(p)

    async def edit(self, verb="save", **extra):
        value = {"id": ESP}
        if verb == "save":
            value.update(name="Klima", room="Flur")
        value.update(extra)
        return await self.d.dispatch(
            P, self.s, {"action": "discovery", "verb": verb, "value": value}
        )

    async def samsung_round(self, *packets):
        async def replies(interface, camera, hints=None):
            if camera:
                return []
            return [
                (kind, uid, ip, via)
                for ip, packet in packets
                for kind, uid, via in lan.ssdp_rows(packet, hints)
            ]

        players = {}
        with (
            patch.object(lan, "mdns", AsyncMock(return_value=[])),
            patch.object(lan, "responses", replies),
        ):
            status, rows = await lan.collect([object()], players=players)
        self.assertEqual(status, "ready")
        announce(self.directory, *rows, status=status)
        return rows, players

    async def test_samsung_ssdp_through_directory_and_media_setup_without_pairing(self):
        from types import SimpleNamespace

        uid = UID.replace("-", "")
        expected = dict(item("tv", lan.c.digest("uuid:" + UID), "SSDP"),
                        profiles=["Samsung TV"], receiver=True)
        ref = expected["id"]
        expected["ssdpRefs"] = ssdp_refs()
        for target in SAMSUNG:
            with self.subTest(target=target):
                rows, players = await self.samsung_round((IP, ssdp_packet(target)))
                self.assertEqual(rows, [expected])
                self.assertEqual(set(players), {ref})
                self.assertIs(players[ref]["samsung"], True)
                self.assertEqual(players[ref]["ip"], IP)
                self.assertEqual(players[ref]["uuid"], uid)
                self.assertEqual(players[ref]["via"], "SSDP")
                (device,) = self.state()["devices"]
                self.assertTrue(device["online"])
                self.assertFalse(device["managed"] or device["level"])
                allowed = onboarding.allowed(self.d, P)
                self.assertEqual(allowed, [ref])

                hints = self.root / "players.json"
                rpc.save(hints, {"at": time.monotonic(), "players": players})
                gateway = SimpleNamespace(targets={}, http=None)
                setup = provision.Setup(gateway, self.root, self.root, hints, False)
                scope = (P, "test")
                with (
                    patch.object(provision.Target, "discover", AsyncMock(side_effect=TimeoutError)),
                    patch.object(provision.Target, "samsung", AsyncMock()) as command,
                ):
                    self.assertFalse((await setup.discover(scope, []))["devices"])
                    (found,) = (await setup.discover(scope, allowed))["devices"]
                    self.assertEqual((found["ref"], found["type"]), (ref, "samsung"))
                    self.assertFalse(gateway.targets)
                    command.assert_not_awaited()
                    for value in (IP, UID, uid, "example.invalid"):
                        self.assertNotIn(value, json.dumps([device, found]))
                    args = dict(ticket=found["ticket"], allowed=allowed, type="samsung", room="Salon")
                    self.assertEqual(setup.receiver(scope, args)["ip"], IP)
                    with self.assertRaises(provision.Problem):
                        setup.receiver(scope, dict(args, allowed=[]))
                    rpc.save(hints, {"at": time.monotonic() - lan.FRESH - 1, "players": players})
                    self.assertFalse((await setup.discover(scope, allowed))["devices"])
                    with self.assertRaises(provision.Problem):
                        setup.receiver(scope, args)

    async def test_samsung_duplicates_prefer_one_renderer_in_either_order(self):
        services = [(IP, ssdp_packet(target)) for target in SAMSUNG]
        uid = "f435803a-2d46-422e-9053-fb70a0a80681"
        renderer = (IP, ssdp_packet(lan.RENDERER, uid))
        expected = item("media", uid.replace("-", ""), "SSDP")
        expected["ssdpRefs"] = ssdp_refs(uid)
        rows, players = await self.samsung_round(*services)
        self.assertEqual(rows, [dict(item("tv", lan.c.digest("uuid:" + UID), "SSDP"),
                                     profiles=["Samsung TV"], receiver=True,
                                     ssdpRefs=ssdp_refs())])
        self.assertEqual(set(players), {rows[0]["id"]})
        rows, players = await self.samsung_round(renderer)
        self.assertEqual(rows, [expected])
        self.assertFalse(players[expected["id"]].get("samsung"))
        for packets in (services + [renderer, renderer], [renderer] + services[::-1]):
            rows, players = await self.samsung_round(*packets)
            self.assertEqual(rows, [expected])
            self.assertEqual(set(players), {expected["id"]})
            self.assertIs(players[expected["id"]]["samsung"], True)
            self.assertEqual(onboarding.allowed(self.d, P), [expected["id"]])

    async def test_samsung_uuid_aliases_never_cross_project_or_grant_rights(self):
        forms = ((SAMSUNG[0], UID), (SAMSUNG[1], UID.replace("-", "")), (lan.RENDERER, UID))
        for kind, uid in forms:
            (original,), _ = await self.samsung_round((IP, ssdp_packet(kind, uid)))
            with self.directory.db:
                self.directory.db.execute(
                    "INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                    ("Anderes", original["id"], original["kind"], "SSDP", "Fremd", "Flur"))
            for service, value in forms:
                (current,), _ = await self.samsung_round((IP, ssdp_packet(service, value)))
                self.assertEqual(onboarding.allowed(self.d, P), [])
                self.assertEqual(self.state()["devices"], [])
                self.assertNotIn(UID, json.dumps(current))
            with self.directory.db:
                self.directory.db.execute("DELETE FROM discovery_labels WHERE project=?", ("Anderes",))
            self.d.cinema.enabled = True
            self.d.cinema.registered = {original["id"]: "Anderes"}
            self.assertEqual(onboarding.allowed(self.d, P), [])
            self.d.cinema.registered.clear()
            self.assertEqual(onboarding.allowed(self.d, P), [current["id"]])
            row, = self.state()["devices"]
            self.assertNotIn("aliases", row)
            self.assertFalse(row["managed"] or row["level"])

    async def test_project_boundary_across_generic_ssdp_and_receivers(self):
        compact = UID.replace("-", "")
        bare = f"HTTP/1.1 200 OK\r\nST: uuid:{compact}\r\nUSN: uuid:{compact}\r\n\r\n".encode()
        generic = [bare, ssdp_packet("upnp:rootdevice"),
                   ssdp_packet("urn:example.org:device:NewAppliance:2", compact)]
        receivers = [ssdp_packet(SAMSUNG[0]), ssdp_packet(lan.RENDERER, compact)]
        self.f.session_valid = lambda session: session is self.s
        for originals, alternatives in ((receivers, generic), (generic, receivers)):
            for packet in originals:
                (original,), _ = await self.samsung_round((IP, packet))
                with self.directory.db:
                    self.directory.db.execute(
                        "INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                        ("Anderes", original["id"], original["kind"], "SSDP", "Fremd", "Flur"))
                for response in alternatives:
                    (current,), _ = await self.samsung_round((IP, response))
                    self.assertFalse(self.state()["devices"])
                    self.assertFalse(onboarding.allowed(self.d, P, self.s))
                    self.assertFalse(self.directory.state(P, media_setup=self.s)["devices"])
                    self.assertNotIn(UID, json.dumps(current))
                    self.assertNotIn(compact, json.dumps(current))
                with self.directory.db:
                    self.directory.db.execute("DELETE FROM discovery_labels WHERE project=?", ("Anderes",))
                row, = self.state()["devices"]
                self.assertFalse(row["managed"] or row["level"])
                self.assertNotIn("ssdpRefs", row)
                self.assertNotIn("Fremd", json.dumps(row))
                if alternatives is generic:
                    self.assertFalse(onboarding.allowed(self.d, P, self.s))
                    self.d.cinema.enabled = True
                    self.d.cinema.registered = {original["id"]: "Anderes"}
                    self.assertFalse(self.state()["devices"])
                    self.d.cinema.registered.clear()

    async def test_ssdp_exclusions_also_apply_in_partial_round_without_player_setup(self):
        uid = UID.replace("-", "")
        self.d.cinema.enabled = True
        self.d.cinema.registered = {lan.key("media", uid): "Anderes"}

        async def replies(interface, camera, hints):
            if camera:
                raise TimeoutError()
            return [(k, i, IP, method)
                    for k, i, method in lan.ssdp_rows(ssdp_packet("upnp:rootdevice"), hints)]

        with (patch.object(lan, "mdns", AsyncMock(return_value=[])),
              patch.object(lan, "responses", replies)):
            status, (row,) = await lan.collect([object()])
        self.assertEqual(status, "partial")
        self.assertEqual(row["ssdpRefs"], ssdp_refs())
        announce(self.directory, row, status=status)
        self.assertFalse(self.state()["devices"])
        self.d.cinema.registered.clear()
        visible, = self.state()["devices"]
        self.assertEqual(visible["kind"], "other")
        self.assertNotIn("ssdpRefs", visible)
        self.assertNotIn("aliases", visible)
        self.assertFalse(visible.get("receiver"))

    async def test_ssdp_snapshot_compatibility_and_reference_validation(self):
        uid = UID.replace("-", "")
        media = item("media", uid, "SSDP")
        legacy = sorted(lan.key("tv", lan.c.digest("uuid:" + v)) for v in (UID, uid))
        announce(self.directory, dict(media, aliases=legacy))
        self.assertEqual(read_snapshot(self.directory.path)[1][0]["aliases"], legacy)
        for override in (
            dict(ssdpRefs=ssdp_refs()[:-1]), dict(ssdpRefs=["a" * 64] * 4),
            dict(ssdpRefs=ssdp_refs()[:2] + [uid, "a" * 64]),
            dict(ssdpRefs=ssdp_refs(), via="mDNS"), dict(ssdpRefs=ssdp_refs(), aliases=legacy),
            dict(ssdpRefs=ssdp_refs(), id=lan.key("media", "f" * 32)),
        ):
            announce(self.directory, dict(media, **override))
            with self.assertRaises(ValueError):
                read_snapshot(self.directory.path)
        announce(self.directory, dict(media, ssdpRefs=ssdp_refs()))
        self.assertEqual(onboarding.allowed(self.d, P), [media["id"]])
        self.assertNotIn("ssdpRefs", json.dumps(self.state()))

    async def test_ssdp_exclusions_fit_in_the_snapshot_with_passive_entries(self):
        records = []
        for i in range(lan.MAX):
            compact = f"{i+1:032x}"
            records.append(dict(item("media", compact, "SSDP"), ssdpRefs=lan.ssdp_references(compact)))
        records.extend(item("neighbor", str(i), "ARP") for i in range(lan.MAX_NEIGHBORS))
        announce(self.directory, *records)
        self.assertLessEqual(self.directory.path.stat().st_size, lan.MAX_SNAPSHOT)
        self.assertEqual(len(read_snapshot(self.directory.path)[1]), len(records))

    async def test_samsung_no_candidate_when_missing_invalid_or_ambiguous(self):
        valid = ssdp_packet(SAMSUNG[0])
        other = ssdp_packet(SAMSUNG[1], "f435803a-2d46-422e-9053-fb70a0a80681")
        for packets in (
            [],
            [(IP, ssdp_packet(SAMSUNG[0], "vendor-display"))],
            [(IP, ssdp_packet("urn:lge-com:service:webos-second-screen:1"))],
            [(IP, valid.replace(b"ST:", b"ST: bad"))],
            [(IP, valid), ("192.168.65.41", valid)],
            [(IP, valid), (IP, other)],
        ):
            with self.subTest(packets=packets):
                _, players = await self.samsung_round(*packets)
                self.assertFalse(players)
                self.assertFalse(onboarding.allowed(self.d, P))

    async def test_samsung_setup_rechecks_directory_freshness_project_and_permissions(self):
        rows, _ = await self.samsung_round((IP, ssdp_packet(SAMSUNG[0])))
        (row,) = rows
        self.f.session_valid = lambda session: session is self.s
        self.assertEqual(onboarding.allowed(self.d, P), [row["id"]])
        for status, age in (("ready", lan.FRESH + 1), ("partial", 0)):
            announce(self.directory, row, status=status, age=age)
            self.assertFalse(onboarding.allowed(self.d, P))
            self.assertFalse(onboarding.allowed(self.d, P, self.s))
        announce(self.directory, row)
        self.grant(4, nodes=0, home=0)
        self.assertFalse(onboarding.allowed(self.d, P))
        self.assertEqual(onboarding.allowed(self.d, P, self.s), [row["id"]])
        self.assertFalse(onboarding.allowed(self.d, P, dict(self.s)))
        self.d.cinema.enabled = True
        self.d.cinema.registered = {row["id"]: "Anderes"}
        self.assertFalse(onboarding.allowed(self.d, P, self.s))
        self.d.cinema.registered.clear()
        self.assertEqual(onboarding.allowed(self.d, P, self.s), [row["id"]])
        self.directory.enabled = False
        self.assertFalse(onboarding.allowed(self.d, P, self.s))
        self.assertEqual(onboarding.candidates(self.d, P, self.s), ("disabled", []))
        self.directory.enabled = True
        self.assertEqual(onboarding.candidates(self.d, P), ("locked", []))
        announce(self.directory)
        self.assertEqual(onboarding.candidates(self.d, P, self.s), ("ready", []))

    async def test_alert_batch_is_private_fresh_and_persistent(self):
        self.grant(4)
        d = self.directory
        initial = d.notice(P)
        self.assertEqual(initial["count"], 1)
        self.assertNotIn(MAC, json.dumps(initial))
        camera = item("camera", UID, "WS-Discovery")
        announce(d, item(), camera)
        with self.assertRaises(ValueError):
            d.acknowledge(P, initial["batch"])
        both = d.notice(P)
        self.assertEqual(both["count"], 2)
        d.acknowledge(P, both["batch"])
        fresh = Directory(self.d)
        fresh.path = d.path
        self.assertIsNone(fresh.notice(P))
        announce(d)
        self.assertIsNone(fresh.notice(P, renew=True))
        announce(d, item(), camera, item("unknown"))
        self.assertEqual(fresh.unseen(P), {item("unknown")["id"]})
        for status in ("partial", "ready"):
            announce(
                d, item("unknown"), status=status, age=0 if status == "partial" else lan.FRESH + 1
            )
            self.assertFalse(fresh.unseen(P))
        announce(d, item("unknown"))
        with patch.object(self.d.initiative, "private", return_value=True):
            self.assertIsNone(fresh.notice(P))
        self.grant(4, nodes=0)
        self.assertIsNone(fresh.notice(P))
        self.grant(4)
        fresh.erase(P)
        announce(d, item())
        self.assertEqual(fresh.notice(P)["count"], 1)

    async def test_creality_automatic_notice_and_profile_isolation(self):
        self.grant(4)
        k2 = item("print3d", "printer") | {"profiles": ["Creality K2"]}
        announce(self.directory, k2)
        alert = self.directory.notice(P, renew=True)
        self.assertEqual(alert["kinds"], ["Creality K2"])
        (row,) = self.state()["devices"]
        self.assertEqual(row["features"], "3D-Drucker")
        self.assertEqual(row["visual"], "k2")
        self.assertFalse(row["managed"] or row["level"])
        self.directory.acknowledge(P, alert["batch"])
        announce(self.directory)
        self.assertIsNone(self.directory.notice(P, renew=True))
        announce(self.directory, k2)
        self.assertIsNone(self.directory.notice(P, renew=True))
        for bad in (
            k2 | {"profiles": ["Creality K2 user input"]},
            k2 | {"via": "SSDP"},
            item("other") | {"profiles": ["arbitrary service"]},
            item("printer") | {"profiles": ["UPnP-Druck"]},
        ):
            announce(self.directory, bad)
            self.assertEqual(self.state()["status"], "error")

    async def test_visual_choice_follows_approval_permissions_and_label_lifecycle(self):
        self.grant(4)
        tv = item("media", "screen", "SSDP")
        for bad in ("m140w", "https://example.invalid", [], None):
            announce(self.directory, tv | {"visual": bad})
            self.assertEqual(self.state()["status"], "error")
            announce(self.directory, tv)
            with self.assertRaises(ValueError):
                await self.edit(id=tv["id"], visual=bad)
        edit = {"id": tv["id"], "name": "Bildschirm", "room": "Wohnzimmer"}
        preview = await self.edit(**edit, visual="ks7090")
        self.assertIn("Samsung UE49KS7090", preview["preview"])
        self.assertFalse(self.state()["devices"][0]["visual"])
        await self.confirm(preview)
        await self.confirm(await self.edit(**edit))
        announce(self.directory)
        reopened = Directory(self.d)
        reopened.path = self.directory.path
        (row,) = reopened.state(P)["devices"]
        self.assertEqual(row["visual"], "ks7090")
        self.assertTrue(row["visualManual"])
        self.assertFalse(row["online"] or row["level"] or row["managed"])
        self.grant(1)
        self.assertNotIn("visualOptions", self.state()["devices"][0])
        self.assertFalse(self.state("anders")["devices"])
        self.grant(4)
        announce(self.directory, tv)
        await self.confirm(await self.edit(**edit, visual=""))
        self.assertFalse(self.state()["devices"][0]["visual"])
        announce(self.directory, tv | {"visual": "ks7090"})
        await self.confirm(await self.edit(**edit))
        announce(self.directory, status="partial")
        (row,) = self.state()["devices"]
        self.assertIsNone(row["online"])
        self.assertEqual(row["visual"], "ks7090")
        self.assertFalse(row["visualManual"])
        await self.confirm(await self.edit("forget", id=tv["id"]))
        self.assertFalse(self.state()["devices"])
        self.assertFalse(self.directory.db.execute("SELECT * FROM discovery_visuals").fetchall())
        announce(self.directory, tv)
        await self.confirm(await self.edit(**edit, visual="ks7090"))
        self.d.wipe(P)
        self.assertFalse(self.directory.db.execute("SELECT * FROM discovery_visuals").fetchall())

    async def test_passive_profiles_are_label_only_and_changes_do_not_reannounce(self):
        self.grant(4)
        vnc = item("vnc", "host") | {"profiles": ["RFB"]}
        files = item("storage", "host") | {"profiles": ["NFS", "SMB"]}
        printer = item("printer") | {"profiles": ["IPP", "IPPS", "eSCL"]}
        announce(self.directory, vnc, files, printer)
        self.assertFalse(any(row["level"] or row["managed"] for row in self.state()["devices"]))
        alert = self.directory.notice(P, renew=True)
        self.assertEqual(alert["kinds"], ["Dateidienst", "Drucker und Scanner", "VNC-Server"])
        self.directory.acknowledge(P, alert["batch"])
        announce(self.directory, vnc | {"profiles": ["RFB", "VNC"]}, files, printer)
        self.assertIsNone(self.directory.notice(P, renew=True))
        await self.confirm(await self.edit(id=vnc["id"], name="Sternwarte", room="Balkon"))
        announce(self.directory, vnc | {"profiles": ["VNC"]})
        (row,) = self.state()["devices"]
        self.assertEqual((row["name"], row["title"], row["level"]), ("Sternwarte", "VNC-Server", 0))
        self.assertFalse(self.state("anders")["devices"])
        self.assertFalse(self.d.nodes.devices())
        self.assertFalse(self.d.cinema.setup_turns)

    async def test_passive_profile_permission_and_closed_fields(self):
        vnc = item("vnc") | {"profiles": ["RFB"]}
        stream = item("rtsp") | {"profiles": ["RTSP"]}
        server = item("plex") | {"profiles": ["Plex"]}
        announce(self.directory, vnc, stream, server)
        self.grant(4, cinema=0, cameras=0)
        self.assertEqual([r["kind"] for r in self.state()["devices"]], ["vnc"])
        self.grant(4, nodes=0)
        self.assertFalse(self.state()["devices"])
        self.grant(4)
        for bad in (
            item("vnc"),
            vnc | {"via": "SSDP"},
            vnc | {"ip": IP},
            vnc | {"host": "TV.local."},
            vnc | {"profiles": ["SMB"]},
            vnc | {"profiles": ["RFB", "RFB"]},
            vnc | {"profiles": "RFB"},
            vnc | {"profiles": []},
            item() | {"profiles": ["RFB"]},
        ):
            announce(self.directory, bad)
            self.assertEqual(self.state()["status"], "error", bad)

    async def test_labels_survive_restart_disappear_on_wipe_and_do_not_grant_control(
        self,
    ):
        self.grant(2)
        await self.confirm(await self.edit())
        directory = Directory(self.d)
        directory.path = self.directory.path
        self.assertEqual(directory.state(P)["devices"][0]["name"], "Klima")
        self.assertEqual(self.state("anders")["devices"], [])
        self.assertFalse(self.d.nodes.devices())
        self.assertEqual(self.state()["devices"][0]["level"], 0)
        announce(directory)
        self.assertIs(self.state()["devices"][0]["online"], False)
        announce(directory, item())
        self.assertEqual(self.state()["devices"][0]["room"], "Flur")
        self.d.wipe(P)
        self.assertNotIn("Klima", json.dumps(self.state()))

    async def test_description_survives_old_clients_restart_and_rediscovery(self):
        note = "Links am Arbeitsplatz"
        preview = await self.edit(note=note)
        self.assertIn(note, preview["preview"])
        await self.confirm(preview)
        # A previous client sends only the label and the room.
        await self.confirm(await self.edit(name="Raumklima"))
        restored = Directory(self.d)
        restored.path = self.directory.path
        for items in ([], [item()]):
            announce(restored, *items)
            (row,) = restored.state(P)["devices"]
            self.assertEqual((row["display"], row["room"], row["note"]), ("Raumklima", "Flur", note))
            self.assertFalse(row["level"])
            self.assertFalse(restored.state("Anderes")["devices"])
        with patch.object(self.d.initiative, "private", return_value=True):
            self.assertFalse(restored.state(P)["devices"])
        pending = await self.edit(note="Fenster")
        self.grant(4, nodes=0)
        with self.assertRaises(ValueError):
            await self.confirm(pending)
        self.assertFalse(self.state()["devices"])
        self.grant(4)
        self.assertEqual(self.state()["devices"][0]["note"], note)
        await self.confirm(await self.edit(note=""))
        self.assertFalse(self.state()["devices"][0]["note"])
        await self.confirm(await self.edit(note=note))
        await self.confirm(await self.edit("forget"))
        self.assertNotIn(note, json.dumps(self.state()))
        self.assertFalse(self.db.execute("SELECT * FROM discovery_notes").fetchone())
        await self.confirm(await self.edit(note=note))
        self.d.wipe(P)
        self.assertFalse(self.db.execute("SELECT * FROM discovery_notes").fetchone())

    async def test_description_rejects_addresses_secrets_and_raw_network_text(self):
        for note in (None, 42, "a" * 121, IP, "http://host.local", "AA-BB-CC-DD-EE-FF",
                     "Passwort Muster", "Token 12345", "PIN4567", "Formular\nText", "<b>TV</b>"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                await self.edit(note=note)
        for key in ("room", "name"):
            with self.assertRaises(ValueError):
                await self.edit(**{key: IP})
        self.assertFalse(self.state()["devices"][0]["saved"])

    async def test_same_tv_names_are_scoped_by_reference_and_room(self):
        left, right = item("media", "left", "SSDP"), item("media", "right", "SSDP")
        announce(self.directory, left, right)
        initial = self.state()["devices"]
        self.assertEqual(len({r["display"] for r in initial}), 2)
        for row, room in ((left, "Salon"), (right, "Küche")):
            await self.confirm(await self.edit(id=row["id"], name="Fernseher", room=room, note=room + " Nord"))
        announce(self.directory, right, left)
        records = {r["id"]: (r["room"], r["note"]) for r in self.state()["devices"]}
        self.assertEqual(records, {left["id"]: ("Salon", "Salon Nord"), right["id"]: ("Küche", "Küche Nord")})
        self.assertFalse(self.state("Anderes")["devices"])

    async def test_preview_expiry_disconnect_replay_and_credentials(self):
        with self.assertRaises(ValueError):
            await self.confirm(await self.edit(), "wrong")
        preview = await self.edit()
        announce(self.directory)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        announce(self.directory, item())
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        with self.assertRaises(ValueError):
            await self.edit(command="start")
        await self.confirm(await self.edit())
        await self.confirm(await self.edit("forget"))
        self.assertFalse(self.state()["devices"][0]["saved"])

    async def test_revocation_remote_privacy_and_stopped(self):
        preview = await self.edit()
        self.grant(4, nodes=0)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertFalse(self.state()["devices"])
        self.grant(4)
        self.f.remote = True
        self.assertFalse(self.state()["devices"])
        self.f.remote = False
        with patch.object(self.d.initiative, "private", return_value=True):
            self.assertFalse(self.state()["devices"])
        with patch.object(self.d.policy, "stopped", True):
            self.assertFalse(self.state()["devices"])
        self.directory.enabled = False
        self.assertFalse(self.state()["devices"])

    async def test_device_class_permissions_and_untrusted_inputs(self):
        announce(
            self.directory,
            item("camera", UID, "WS-Discovery"),
            item("mic"),
            item("media", UID, "SSDP"),
        )
        self.grant(4, cameras=0, speakers=0)
        (media,) = self.state()["devices"]
        self.assertEqual(media["kind"], "media")
        self.assertEqual(media["level"], 0)
        self.grant(4)
        self.assertEqual(len(self.state()["devices"]), 3)
        for bad in (
            {"ip": IP},
            dict(item(), room="fremd"),
            item("wled"),
            item("vacuum"),
            item("camera"),
            item(via="http://bad"),
        ):
            announce(self.directory, bad)
            self.assertEqual(self.state()["status"], "error")
            self.assertEqual(self.state()["devices"], [])
        for age in (-30, lan.FRESH + 1):
            announce(self.directory, item(), age=age)
            self.assertEqual(self.state()["status"], "stale")
            self.assertEqual(self.state()["devices"], [])
        self.directory.path.write_bytes(b" " * (lan.MAX_SNAPSHOT + 1))
        self.assertEqual(self.state()["status"], "error")

    async def test_microphone_shows_only_an_existing_grant(self):
        from types import SimpleNamespace

        announce(self.directory)
        stations = SimpleNamespace(
            config={"project": P, "sources": {"device": 3}},
            valid=lambda: True,
            last_device=time.monotonic(),
        )
        self.f.speakers = SimpleNamespace(stations=stations)
        (row,) = self.state()["devices"]
        self.assertEqual(row["via"], "ALSA")
        self.assertTrue(row["online"])
        self.assertFalse(row["editable"])
        stations.last_device -= 9
        self.assertFalse(self.state()["devices"][0]["online"])
        stations.config = None
        self.assertFalse(self.state()["devices"])

    async def test_terminal_uses_existing_pairing_and_expiry(self):
        announce(self.directory)
        displays = self.d.world.displays
        displays.enabled = True
        displays.requests["abc"] = ("private-pairing-proof", time.monotonic() + 120)
        with (
            patch.object(self.d.world, "level", return_value=3),
            patch.object(
                displays,
                "state",
                return_value=[
                    {"name": "tisch", "room": "Büro", "online": True, "talk": False}
                ],
            ),
        ):
            rows = self.state()["devices"]
            self.assertEqual(len(rows), 2)
            self.assertNotIn("private-pairing-proof", json.dumps(rows))
            self.assertFalse(any(row["editable"] for row in rows))
            self.assertEqual(sorted(row["level"] for row in rows), [0, 3])
        self.assertFalse(displays.clients)

    async def test_lan_robot_without_gateway_no_authority_no_mqtt_alias(self):
        self.d.vacuum.enabled = False
        self.d.vacuum.call = AsyncMock()
        robot = item("valetudo") | {"profiles": ["Eureka E20 Evo Plus"]}
        announce(self.directory, robot)
        (row,) = self.state()["devices"]
        self.assertEqual(row["title"], "Eureka E20 Evo Plus")
        self.assertTrue(row["online"] and row["editable"])
        self.assertFalse(row["level"] or row["managed"])
        self.assertEqual(self.directory.notice(P, renew=True)["kinds"], ["Eureka E20 Evo Plus"])
        self.assertFalse(self.d.vacuum.rows())
        self.d.vacuum.call.assert_not_called()
        self.grant(4, vacuum=0)
        self.assertFalse(self.state()["devices"])
        self.grant(4)
        for bad in (robot | {"profiles": ["Private text"]}, robot | {"via": "SSDP"},
                    robot | {"kind": "vacuum"}, robot | {"via": "MQTT"}):
            announce(self.directory, bad)
            self.assertEqual(self.state()["status"], "error")
        self.d.vacuum.enabled = True
        self.d.vacuum.call = robots.Sim().call
        await self.directory.robots()
        announce(self.directory, item("valetudo", robots.DEV, "SSDP") | {"profiles": ["Valetudo"]})
        rows = self.state()["devices"]
        self.assertEqual({(r["via"], r["managed"]) for r in rows}, {("SSDP", False), ("MQTT", True)})
        self.assertFalse(self.d.vacuum.rows())

    async def test_cache_hint_is_neither_online_nor_assignable_and_respects_exclusions(self):
        neighbor = item("neighbor", lan.c.digest(MAC), "ARP")
        announce(self.directory, neighbor)
        (row,) = self.state()["devices"]
        self.assertIsNone(row["online"])
        self.assertFalse(row["level"] or row["managed"] or row["editable"])
        self.assertEqual(self.directory.unseen(P), {neighbor["id"]})
        with self.assertRaises(ValueError):
            self.directory.find(P, neighbor["id"])
        self.d.wled.discovery.forget(MAC)
        self.assertFalse(self.state()["devices"])
        self.d.wled.discovery.allow(MAC)
        for invalid in (neighbor | {"via": "mDNS"}, neighbor | {"kind": "media"},
                        neighbor | {"mac": MAC}, neighbor | {"profiles": ["ARP"]}):
            announce(self.directory, invalid)
            self.assertEqual(self.state()["status"], "error")
        announce(self.directory, neighbor, age=lan.FRESH + 1)
        self.assertFalse(self.state()["devices"])

    async def test_passive_capacity_is_separate_and_bounded(self):
        rows = [("neighbor", str(i), f"192.168.65.{i}", "ARP") for i in range(1, 120)]
        rows += [("printer", str(i), f"192.168.65.{i}", "IPP") for i in range(130, 220)]
        placed = lan.summarize(rows)
        self.assertEqual(sum(r["kind"] == "printer" for r in placed), lan.MAX)
        self.assertEqual(sum(r["kind"] == "neighbor" for r in placed), lan.MAX_NEIGHBORS)
        announce(self.directory, *placed)
        self.assertEqual(len(self.state()["devices"]), lan.MAX + lan.MAX_NEIGHBORS)
        for kind, via, limit in (("esp", "mDNS", lan.MAX), ("neighbor", "ARP", lan.MAX_NEIGHBORS)):
            announce(self.directory, *(item(kind, i, via) for i in range(limit + 1)))
            self.assertEqual(self.state()["status"], "error")

    async def test_mqtt_failure_is_not_an_empty_fleet(self):
        announce(self.directory)
        self.d.vacuum.enabled = True
        self.d.vacuum.call = AsyncMock(return_value={"devices": []})
        await self.directory.robots()
        self.assertEqual(self.state()["vacuumStatus"], "ready")
        self.assertFalse(self.state()["devices"])
        self.d.vacuum.call.side_effect = ValueError()
        with self.assertRaises(ValueError):
            await self.directory.robots()
        self.assertEqual(self.state()["vacuumStatus"], "unavailable")
        self.d.vacuum.call = robots.Sim().call
        await self.directory.robots()
        self.assertEqual(len(self.state()["devices"]), 1)
        self.directory.fleet_checked -= 26
        self.assertEqual(self.state()["vacuumStatus"], "unavailable")
        self.grant(4, vacuum=0)
        self.assertNotIn("vacuumStatus", self.state())

    async def test_mqtt_robot_no_pair_no_command_no_map(self):
        announce(self.directory)
        sim = robots.Sim()
        self.d.vacuum.enabled = True
        self.d.vacuum.call = sim.call
        await self.directory.robots()
        (row,) = self.state()["devices"]
        self.assertEqual(row["level"], 0)
        self.assertIn("Zonen", row["features"])
        self.assertFalse(self.d.vacuum.rows())
        self.assertFalse(sim.sent)
        self.assertNotIn("map", json.dumps(row))
        self.assertNotIn("a" * 32, json.dumps(row))
        await self.confirm(
            await self.d.dispatch(
                P,
                self.s,
                {
                    "action": "vacuum",
                    "verb": "pair",
                    "value": {"device": robots.DEV, "cap": 2},
                },
            )
        )
        self.assertEqual(self.state()["devices"][0]["level"], 2)
        self.assertFalse(self.state("anders")["devices"])
        self.assertFalse(sim.sent)

    async def test_wled_native_entry_respects_cap(self):
        announce(self.directory)
        self.d.wled.enabled = True
        self.d.wled.call = lights.Controller().call
        with patch.object(
            lights.gateway, "exchange", self.d.wled.call.__self__.exchange
        ):
            await self.confirm(
                await self.d.dispatch(
                    P, self.s, {"action": "wled", "verb": "pair", "value": lights.PAIR}
                )
            )
        (row,) = self.state()["devices"]
        self.assertIn("RGBW", row["features"])
        self.assertEqual(row["level"], 2)
        self.assertFalse(row["editable"])
        self.grant(4, wled=0)
        self.assertFalse(self.state()["devices"])


class Sensor(unittest.IsolatedAsyncioTestCase):
    setUp = esp.Devices.setUp
    grant = esp.Devices.grant
    document = esp.Devices.document
    confirm = esp.Devices.confirm
    transport = esp.Devices.transport
    install = esp.Devices.install
    device = esp.Devices.device
    feed = esp.Devices.feed
    req = esp.Devices.req
    save = esp.Devices.save
    drain = esp.Devices.drain

    async def test_successful_mqtt_check_wins_over_mdns_and_stale_sample(self):
        await self.install()
        directory = self.d.discovery
        directory.path = self.root / "services.json"
        announce(directory, item())
        (row,) = directory.state(P)["devices"]
        self.assertIn("Temperatur", row["features"])
        self.assertEqual(row["via"], "MQTT")
        self.assertEqual(row["level"], 4)
        self.assertFalse(directory.state("anders")["devices"])
        self.h.live[esp.DEV]["stamp"] -= 60
        (stale,) = directory.state(P)["devices"]
        self.assertFalse(stale["online"])
        self.assertEqual(stale["level"], 0)


class Dialogue(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.001
        self.bypass_signal()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = self.front.desk.discovery
        self.directory.path = Path(temp.name) / "services.json"
        announce(self.directory, item())

    async def say(self, n, text, **kw):
        self.text = text
        return await self.h.hear(self.sid, speakers.block(n), self.h.serial, **kw)

    async def test_authorized_stop_during_directory_question(self):
        self.register(rights=["nodes", "context", "delegation"])
        await self.arm()
        self.assertIn("Raum", await self.say(1, "Suche neue Geräte"))
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        await self.say(2, "Bitte Notstopp", follow=token)
        self.assertTrue(self.front.desk.policy.stopped)
        self.assertFalse(self.h.valid())
        self.assertFalse(self.up.requests)

    async def test_compact_code_is_not_a_directory_name(self):
        self.register(rights=["nodes", "context"])
        await self.arm()
        self.assertIn("Raum", await self.say(1, "Suche neue Geräte."))
        before = self.directory.state(self.p)["devices"][0]["name"]
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        with self.assertRaises(ValueError):
            await self.say(2, "Nenne sie PIN1234 im Labor", follow=token)
        self.assertEqual(self.directory.state(self.p)["devices"][0]["name"], before)
        self.assertFalse(self.up.requests)

    async def test_admin_names_by_voice_and_only_labels(self):
        self.register(rights=["nodes", "context"])
        await self.arm()
        self.assertIn("Raum", await self.say(1, "Suche neue Geräte."))
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        self.assertIn(
            "eingetragen", await self.say(2, "Klima im Wohnzimmer.", follow=token)
        )
        row = self.directory.state(self.p)["devices"][0]
        self.assertEqual(row["name"], "klima")
        self.assertEqual(row["room"], "wohnzimmer")
        self.assertEqual(row["level"], 0)
        self.assertIn("wohnzimmer", await self.say(3, "Welche Geräte sind online?"))
        self.assertFalse(self.up.requests)

    async def test_family_status_with_filtered_sources_and_no_admin_offer(self):
        self.register(role="family", rights=["nodes", "context"])
        await self.arm()
        announce(self.directory, item(), item("camera", UID, "WS-Discovery"))
        answer = await self.say(1, "Welche Geräte sind online?")
        self.assertIn("ESP", answer)
        self.assertNotIn("Kamera", answer)
        self.assertNotIn("Raum", await self.say(2, "Suche neue Geräte"))
        self.assertFalse(self.directory.questions)

    async def test_offline_during_prompt_and_no_user_right(self):
        self.register(rights=["nodes", "context"])
        await self.arm()
        self.assertIn("Raum", await self.say(1, "Suche neue Geräte"))
        announce(self.directory)
        with self.assertRaises(ValueError):
            await self.say(
                2, "Klima im Wohnzimmer.", follow=self.h.dialog.token("browser/0")
            )
        announce(self.directory, item())
        self.assertFalse(self.directory.state(self.p)["devices"][0]["saved"])
        self.cap(2)
        with self.assertRaises(ValueError):
            await self.say(3, "Suche Netzwerkgeräte.")
        self.assertFalse(self.directory.questions)

    async def test_automatic_offer_once_no_right_no_ambiguity(self):
        self.register(rights=["nodes", "context"])
        await self.arm()
        self.assertIn("ESP", await self.say(1, "Wie spät ist es?"))
        self.assertNotIn("ESP", await self.say(2, "Wie viel Uhr ist es?"))
        announce(self.directory, item(), item("esp", "1234567890ab"))
        self.assertIn("2 neue", await self.say(3, "Suche neue Geräte"))
        self.assertFalse(self.directory.questions)

    async def test_spoken_new_media_once_without_automatic_action(self):
        self.register(rights=["nodes", "cinema", "context"])
        await self.arm()
        announce(self.directory, item("media", UID, "SSDP"))
        self.assertIn("Mediengerät", await self.say(1, "Wie spät ist es?"))
        self.assertNotIn("Mediengerät", await self.say(2, "Wie spät ist es?"))
        self.assertFalse(self.directory.questions)
        self.assertFalse(self.front.desk.cinema.setup_turns)
        d = self.directory
        announce(d, item())
        d.acknowledge(self.p, d.notice(self.p, renew=True)["batch"])
        self.assertNotIn("ESP", await self.say(3, "Wie spät ist es?"))

    async def test_missing_personal_device_permission(self):
        self.register(rights=["context"])
        await self.arm()
        with self.assertRaises(ValueError):
            await self.say(1, "Welche Geräte sind online?")
        self.assertFalse(self.directory.questions)

    async def test_all_devices_and_robot_queries_are_read_only(self):
        self.register(rights=["nodes", "vacuum", "context"])
        await self.arm()
        announce(self.directory, item("valetudo") | {"profiles": ["Eureka E20 Evo Plus"]},
                 item("neighbor", "temporary", "ARP"), item("printer") | {"profiles": ["IPP"]})
        answer = await self.say(1, "Suche alle Geräte im Netzwerk")
        self.assertIn("3 Einträge", answer)
        self.assertIn("2 online", answer)
        self.assertIn("Nachbartabelle", answer)
        self.assertIn("Eureka E20 Evo Plus", answer)
        self.assertIn("MQTT-Meldung fehlt", await self.say(2, "Hast du meinen Eureka gefunden?"))
        self.assertFalse(self.directory.questions or self.up.requests)

    async def test_all_devices_voice_hides_restricted_hints(self):
        self.register(role="family", rights=["nodes", "context"])
        await self.arm()
        announce(self.directory, item("valetudo") | {"profiles": ["Eureka E20 Evo Plus"]},
                 item("neighbor", "temporary", "ARP"), item("printer") | {"profiles": ["IPP"]})
        answer = await self.say(1, "Suche alle Geräte")
        self.assertIn("1 online", answer)
        self.assertNotIn("Eureka", answer)
        self.assertNotIn("Nachbartabelle", answer)
        with self.assertRaises(ValueError):
            await self.say(2, "Suche meinen Saugroboter")

    async def test_vnc_voice_status_and_offline(self):
        self.register(rights=["nodes", "context"])
        await self.arm()
        announce(self.directory, item("vnc") | {"profiles": ["RFB"]})
        self.assertIn("VNC-Server", await self.say(1, "Welche VNC-Server sind online?"))
        self.assertFalse(self.directory.questions or self.up.requests)
        self.assertIn("VNC-Server", await self.say(2, "Ist ein V N C Server online?"))
        announce(self.directory)
        self.assertIn("keine aktuelle Meldung", await self.say(3, "Gibt es einen VNC-Server?"))

    async def test_family_with_devices_right_does_not_hear_remote_access_services(self):
        self.register(role="family", rights=["nodes", "context"])
        await self.arm()
        announce(
            self.directory,
            item("vnc") | {"profiles": ["RFB"]},
            item("printer") | {"profiles": ["IPP"]},
        )
        answer = await self.say(1, "Welche Geräte sind online?")
        self.assertIn("Drucker", answer)
        self.assertNotIn("VNC", answer)
        with self.assertRaises(ValueError):
            await self.say(2, "Welche VNC-Server gibt es?")

    async def test_manual_unknown_never_autoactivated(self):
        self.register(rights=["nodes", "context"])
        await self.arm()
        announce(self.directory, item("unknown"))
        self.assertNotIn("Raum", await self.say(1, "Suche neue Geräte"))
        self.assertFalse(self.directory.questions)
