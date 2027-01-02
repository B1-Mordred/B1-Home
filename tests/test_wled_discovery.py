"""DNS-SD, DHCP migration, project isolation and full synthetic speaker turns."""

import asyncio
import ipaddress
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_speakers as speakers
import test_wled as base
from device_grants import allow
from zeroconf import ServiceInfo, ServiceStateChange

from app.discovery import lan
from app.nodes import discovery, rpc
from app.wled import gateway, mdns

MAC = "aabbccddeeff"
DEV = "mdns-" + MAC
P = base.P
IP = base.IP
NEW = "192.168.65.54"


def announce(ip=IP, **kw):
    data = {
        "port": 80,
        "properties": {"mac": MAC.upper()},
        "server": "ecke.local.",
        "parsed_addresses": [ip],
    }
    data.update(kw)
    return ServiceInfo(mdns.SERVICE.kind, "Lampe." + mdns.SERVICE.kind, **data)


class Transport(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.local = [ipaddress.IPv4Interface("192.168.65.2/24")]

    def test_only_direct_unique_ipv4_and_matching_service(self):
        service = mdns.SERVICE
        self.assertEqual(
            discovery.candidate(service, announce(), self.local), (MAC, IP)
        )
        for info in (
            announce("127.0.0.1"),
            announce("8.8.8.8"),
            announce("192.168.65.255"),
            announce("192.168.65.2"),
            announce("192.168.64.99"),
            announce(port=8080),
            announce(properties={}),
            announce(properties={"mac": "BAD"}),
            announce(parsed_addresses=[IP, NEW]),
            announce(server="ecke.example."),
        ):
            with self.subTest(info=info):
                self.assertIsNone(discovery.candidate(service, info, self.local))
        self.assertIsNone(
            discovery.candidate(
                discovery.Service("_other._tcp.local.", 80, mdns.identity),
                announce(),
                self.local,
            )
        )
        self.assertEqual(discovery.unique([(MAC, IP), (MAC, NEW)]), {})
        self.assertEqual(discovery.unique([(MAC, IP), ("999999999999", IP)]), {})
        self.assertEqual(discovery.unique([(MAC, IP)] * 2), {MAC: IP})

    def test_local_interfaces_and_explicit_choice(self):
        def adapter(name, ip):
            return SimpleNamespace(
                name=name, ips=[SimpleNamespace(ip=ip, network_prefix=24)]
            )

        adapters = [
            adapter("enp1s0", "192.168.65.2"),
            adapter("docker0", "172.17.0.1"),
            adapter("eth1", "203.0.113.1"),
        ]
        self.assertEqual(discovery.interfaces(adapters), self.local)
        self.assertEqual(discovery.interfaces(adapters, "missing"), [])

    async def test_only_queries_service_type_and_cancels_browser(self):
        from zeroconf import asyncio as aio

        with (
            patch.object(aio, "AsyncZeroconf") as z,
            patch.object(aio, "AsyncServiceBrowser") as b,
            patch.object(asyncio, "sleep", return_value=None),
        ):
            instance = z.return_value.__aenter__.return_value
            instance.async_get_service_info = AsyncMock(return_value=announce())
            browser = AsyncMock()

            def start(zc, kind, handlers):
                for name, state in (
                    ("other._http._tcp.local.", ServiceStateChange.Added),
                    ("removed." + kind, ServiceStateChange.Added),
                    ("removed." + kind, ServiceStateChange.Removed),
                    (announce().name, ServiceStateChange.Added),
                ):
                    handlers[0](
                        zeroconf=zc, service_type=kind, name=name, state_change=state
                    )
                return browser

            b.side_effect = start
            self.assertEqual(
                await discovery.browse(mdns.SERVICE, self.local), {MAC: IP}
            )
            instance.async_get_service_info.assert_awaited_once_with(
                "_wled._tcp.local.", announce().name, 1800
            )
            browser.async_cancel.assert_awaited_once()
            self.assertEqual(await discovery.browse(mdns.SERVICE, []), {})
            self.assertEqual(z.call_count, 1)


class FakeLAN(base.Controller):
    def __init__(self, path):
        super().__init__()
        self.directory = gateway.Directory(path)
        self.gw = gateway.Gateway({}, self.directory)
        self.traffic = []
        self.broken_fx = False

    async def notify(self, targets=None):
        rpc.save(
            self.directory.path,
            {
                "at": time.monotonic(),
                "status": "ready",
                "targets": {MAC: IP} if targets is None else targets,
            },
        )
        await self.directory.refresh()

    async def exchange(self, ip, path, body=None):
        self.traffic.append((ip, path))
        if path == "/json/eff":
            if self.broken_fx:
                raise TimeoutError()
            return ["Solid", "Blink", "RSVD", "Bad\nname"] + ["RSVD"] * 24 + ["Chase"]
        return await super().exchange(IP, path, body)


class Discovery(unittest.IsolatedAsyncioTestCase):
    grant = base.Lights.grant
    document = base.Lights.document
    confirm = base.Lights.confirm
    req = base.Lights.req

    def setUp(self):
        base.Lights.setUp(self)
        self.sim = FakeLAN(self.root / "snapshot")
        self.enterContext(patch.object(gateway, "exchange", self.sim.exchange))
        self.l.call = self.sim.call
        self.discovery = self.l.discovery

    async def test_discovery_without_automatic_pairing(self):
        await self.sim.notify()
        marker = self.root / "manual-only"
        marker.touch()
        with patch("app.wled.onboarding.MANUAL_ONLY", marker):
            await self.discovery.refresh()
            self.assertFalse(self.l.rows(P))
            found = self.l.state(P)["discovery"]
            self.assertFalse(found["automatic"])
            self.assertEqual([r["device"] for r in found["candidates"]], [DEV])
            self.assertEqual(found["candidates"][0]["catalogId"], lan.key("wled", MAC))
            self.d.automation = False
            marker.unlink()
            await self.discovery.refresh()
            self.assertFalse(self.l.rows(P))
            self.d.automation = True
            await self.discovery.refresh()
            self.assertTrue(self.l.get(P, DEV)["unnamed"])
        self.assertFalse(self.sim.writes)

    async def test_enroll_no_writes_dynamic_ip_effects_preserve_limits(self):
        await self.sim.notify()
        await self.discovery.refresh()
        row = self.l.get(P, DEV)
        allow(self.d, P, "wled", row, session=self.s)
        self.assertEqual((row["cap"], row["maximum"], row["unnamed"]), (2, 60, True))
        self.assertFalse(self.sim.writes)
        public = self.l.state(P)
        self.assertNotIn(IP, json.dumps(public))
        self.assertEqual(public["devices"][0]["pixels"], 28)
        self.assertTrue(public["devices"][0]["white"])
        self.assertEqual(
            [fx["id"] for fx in public["devices"][0]["available"]], [0, 1, 28]
        )
        await self.confirm(
            await self.req(
                "limit",
                device=DEV,
                name="eckleuchte",
                room="wohnzimmer",
                maximum=20,
                cap=2,
            )
        )
        await self.sim.notify({MAC: NEW})
        await self.discovery.refresh()
        await self.req("command", device=DEV, command={"op": "solid", "brightness": 20})
        self.assertEqual(self.sim.traffic[-1], (NEW, "/json/state"))
        (row,) = self.l.rows(P)
        self.assertEqual(
            (row["name"], row["room"], row["maximum"]), ("eckleuchte", "wohnzimmer", 20)
        )
        with self.assertRaises(ValueError):
            await self.req(
                "command", device=DEV, command={"op": "solid", "brightness": 21}
            )
        self.assertEqual(len(self.sim.writes), 1)

    async def test_expired_entries_wrong_mac_and_offline(self):
        await self.sim.notify()
        await self.discovery.refresh()
        self.sim.directory.last -= mdns.MAX_AGE + 2
        self.assertFalse(self.sim.directory.snapshot()["found"])
        with self.assertRaises(ValueError):
            await self.req("view", device=DEV)
        self.sim.info["mac"] = "aaaaaaaaaaaa"
        await self.sim.notify()
        self.assertEqual(self.sim.directory.status, "unverified")
        self.assertFalse(self.sim.directory.addresses)
        await self.sim.notify({})
        await self.discovery.refresh()
        self.assertEqual(len(self.l.rows(P)), 1)
        self.assertFalse(self.l.state(P)["devices"][0]["advertised"])
        self.assertFalse(self.sim.writes)

    async def test_old_manual_mapping_moves_without_repair(self):
        self.sim.gw = gateway.Gateway({"ecke": IP}, self.sim.directory)
        await self.confirm(await self.req("pair", name="eckleuchte"))
        allow(self.d, P, "wled", self.l.get(P, "ecke"), session=self.s)
        self.sim.broken_fx = True
        await self.sim.notify({MAC: NEW})
        await self.discovery.refresh()
        self.assertEqual([r["device"] for r in self.l.rows(P)], ["ecke"])
        await self.req("command", command={"op": "solid"})
        self.assertEqual(self.sim.traffic[-1], (NEW, "/json/state"))
        self.sim.info["mac"] = "aaaaaaaaaaaa"
        with self.assertRaises(ValueError):
            await self.req("command", command={"op": "solid"})
        self.assertEqual(len(self.sim.writes), 1)

    async def test_forgotten_light_stays_excluded_until_explicit_pair(self):
        await self.sim.notify()
        await self.discovery.refresh()
        await self.confirm(await self.req("forget", device=DEV))
        await self.discovery.refresh()
        self.assertFalse(self.l.rows(P))
        self.assertTrue(self.l.state(P)["discovery"]["candidates"][0]["blocked"])
        self.assertIsNone(self.l.state(P)["discovery"]["candidates"][0]["catalogId"])
        await self.confirm(await self.req("pair", device=DEV, name="regal"))
        self.assertEqual(self.l.get(P, DEV)["name"], "regal")
        self.assertFalse(self.sim.writes)

    async def test_private_ambiguous_disabled_and_project_isolation(self):
        await self.sim.notify()
        self.s["private"] = True
        await self.discovery.refresh()
        self.assertFalse(self.l.rows(P))
        self.s["private"] = False
        self.f.sessions["second"] = {"project": "B"}
        await self.discovery.refresh()
        self.assertFalse(self.l.rows(P) or self.l.rows("B"))
        del self.f.sessions["second"]
        self.grant(4, wled=1)
        await self.discovery.refresh()
        self.assertFalse(self.l.rows(P))
        self.grant(2)
        await self.discovery.refresh()
        self.assertEqual(len(self.l.rows(P)), 1)
        self.assertFalse(self.l.state("B")["discovery"]["candidates"])
        self.s["project"] = "B"
        await self.discovery.refresh()
        self.assertFalse(self.l.rows("B"))
        self.assertFalse(self.sim.writes)

    async def test_collision_and_stale_record_cannot_authorize_write(self):
        await self.sim.notify({MAC: IP})
        await self.discovery.refresh()
        self.sim.info["leds"]["count"] = 60
        await self.sim.notify()
        await self.discovery.refresh()
        self.assertTrue(self.l.state(P)["devices"][0]["changed"])
        allow(self.d, P, "wled", self.l.get(P, DEV), session=self.s)
        with self.assertRaises(ValueError):
            await self.req("command", device=DEV, command={"op": "solid"})
        self.assertFalse(self.sim.writes)

    async def test_disabled_gateway_cannot_use_discovery(self):
        gw = gateway.Gateway({"ecke": IP})
        self.assertEqual((await gw.request("discover", {}))["status"], "disabled")
        with self.assertRaises(ValueError):
            await gw.request("inspect", {"device": DEV})
        self.assertFalse(self.sim.traffic)


class Naming(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.001
        self.bypass_signal()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.sim = FakeLAN(Path(temp.name) / "snapshot")
        self.l = self.front.desk.wled
        self.l.enabled = True
        self.l.call = self.sim.call
        self.startpatch(patch.object(gateway, "exchange", self.sim.exchange))
        await self.sim.notify()

    async def say(self, n, text, **kw):
        self.text = text
        return await self.h.hear(self.sid, speakers.block(n), self.h.serial, **kw)

    async def test_verified_stop_during_naming_still_requires_permission(self):
        self.register(rights=["wled", "context"])
        await self.arm()
        await self.say(1, "Suche WLED")
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        with self.assertRaises(ValueError):
            await self.say(2, "Notstopp", follow=token)
        self.assertFalse(self.front.desk.policy.stopped)
        self.assertTrue(self.l.get(self.p, DEV)["unnamed"])
        self.assertFalse(self.sim.writes or self.up.requests)

    async def test_verified_stop_during_naming(self):
        self.register(rights=["wled", "context", "delegation"])
        await self.arm()
        await self.say(1, "Suche WLED")
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        await self.say(2, "Notstopp", follow=token)
        self.assertTrue(self.front.desk.policy.stopped)
        self.assertFalse(self.h.valid())
        self.assertTrue(self.l.get(self.p, DEV)["unnamed"])
        self.assertFalse(self.up.requests)

    async def test_compact_code_is_not_a_light_name(self):
        self.register(rights=["wled", "context"])
        await self.arm()
        self.assertIn("Raum", await self.say(1, "Suche WLED-Controller."))
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        with self.assertRaises(ValueError):
            await self.say(2, "Nenne sie PIN1234 im Labor", follow=token)
        self.assertTrue(self.l.get(self.p, DEV)["unnamed"])
        self.assertFalse(self.sim.writes or self.up.requests)

    async def test_automatic_setup_name_room_and_control_by_room(self):
        self.register(rights=["wled", "context"])
        await self.arm()
        first = await self.say(1, "Suche WLED-Controller.")
        self.assertIn("28 RGBW", first)
        self.assertIn("Raum", first)
        token = self.h.dialog.token("browser/0")
        self.assertTrue(token)
        second = await self.say(2, "Eckleuchte im Wohnzimmer.", follow=token)
        self.assertIn("eingerichtet", second)
        record = self.l.get(self.p, DEV)
        allow(self.front.desk, self.p, "wled", record, voice=next(self.h.vault.profiles(self.p)).ident)
        self.assertEqual((record["name"], record["room"]), ("eckleuchte", "wohnzimmer"))
        self.assertFalse(self.sim.writes or self.up.requests)
        await self.say(
            3, "Stelle die Eckleuchte im Wohnzimmer auf 30 Prozent Warmweiß."
        )
        self.assertTrue(self.sim.state["on"])
        await self.say(4, "WLED im Schlafzimmer aus")
        self.assertTrue(self.sim.state["on"])
        await self.say(5, "WLED im Wohnzimmer aus")
        self.assertFalse(self.sim.state["on"])
        self.assertFalse(self.up.requests)

    async def test_no_context_right_fresh_turn_and_revoke(self):
        self.register(rights=["wled"])
        await self.arm()
        self.assertIn("Raum", await self.say(1, "Suche WLED"))
        self.assertFalse(self.h.dialog.token("browser/0"))
        await self.say(2, "Regal in der Küche")
        self.assertEqual(self.l.get(self.p, DEV)["room"], "küche")
        self.assertFalse(self.sim.writes)

    async def test_new_question_bound_to_speaker_channel_and_policy(self):
        self.register(rights=["wled"])
        await self.arm()
        await self.say(1, "Suche WLED")
        questions = self.l.discovery.questions
        self.assertEqual(len(questions), 1)
        self.text = "Ecke im Wohnzimmer"
        await self.h.hear("device", speakers.block(2), self.h.serial)
        self.assertTrue(self.l.get(self.p, DEV)["unnamed"])
        self.cap(1)
        self.assertFalse(questions)
        self.assertFalse(self.sim.writes)

    async def test_automatic_offer_once_and_no_cross_speaker_assignment(self):
        from app.speakers import profiles

        self.register(rights=["wled"])
        second = profiles.details(
            dict(speakers.fields(), name="Weitere", rights=["wled"])
        )
        self.h.vault.enroll(self.p, second, speakers.references(1))
        await self.arm()
        await self.l.discovery.refresh()
        self.assertIn("Wie soll", await self.say(1, "Wie spät ist es?"))
        self.proof = speakers.measure(1)
        await self.say(2, "Regal im Büro")
        self.assertTrue(self.l.get(self.p, DEV)["unnamed"])
        self.proof = speakers.measure()
        self.assertNotIn("Wie soll", await self.say(3, "Wie viel Uhr ist es?"))
        self.assertFalse(self.sim.writes)

    async def test_guest_lighting_without_name_management(self):
        self.register(role="guest", rights=["wled"])
        await self.arm()
        result = await self.say(1, "Suche WLED-Leuchten")
        self.assertNotIn("Wie soll", result)
        self.assertFalse(self.l.discovery.questions)
        allow(self.front.desk, self.p, "wled", self.l.get(self.p, DEV), voice=next(self.h.vault.profiles(self.p)).ident)
        await self.say(2, "WLED an")
        self.assertTrue(self.sim.state["on"])
        self.assertTrue(self.l.get(self.p, DEV)["unnamed"])
