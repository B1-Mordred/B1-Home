"""Offline Tuya tests. No radios, accounts, secret files or external network."""

import json
import os
import sys
import time
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import test_device_rights as base
from device_grants import allow

from app.nodes import rpc
from app.shelly import voice
from app.speakers import commands
from app.tuya import beacons, gateway, protocol, transports, zigbee

P = base.P
KEY = "synthetic-only!!"
LAMP = dict(via="wifi", id="example00001", ip="192.168.10.2", version="3.5", profile="light")
Z = dict(via="zigbee", id="0x0011223344556677", name="Lampe", profile="light")
ID = gateway.validate(LAMP)


def inventory(access=7):
    light = [
        dict(property="state", type="binary", access=access, value_on="ON", value_off="OFF"),
        dict(property="brightness", type="numeric", access=access, value_min=1, value_max=254),
    ]
    return dict(
        ieee_address=Z["id"],
        friendly_name=Z["name"],
        type="Router",
        supported=True,
        definition=dict(vendor="Tuya", exposes=[dict(type="light", features=light)]),
    )


class Protocol(unittest.TestCase):
    def test_weekly_readings(self):
        from app.shelly.energy import summary

        history = {"days": {"2026-12-27": [800, 0, 0, 1, 0, 0], "2026-12-28": [300, 450, 0, 2, 0, 0]}}
        self.assertIn("0,300 kWh", summary(history, datetime(2026, 12, 31), "week"))
        self.assertEqual(commands.parse("Was hat Tuya Tisch diese Woche verbraucht?").arg, "week")
        self.assertEqual(commands.parse("Suche Tuya Geräte").value, "tuya")
        with self.assertRaises(ValueError):
            commands.parse("Tuya Local Key synthetisch")

    def test_strict_profiles(self):
        for extra in (
            dict(ip="127.0.0.1"),
            dict(ip="8.8.8.8"),
            dict(version="3.9"),
            dict(profile="lock"),
            dict(fields={"on": "1", "brightness": "1"}),
            dict(fields={"on": "lock"}),
            dict(profile="sensor", fields={"on": "1"}),
            dict(key=KEY),
            dict(profile="light", adjust="position"),
        ):
            with self.assertRaises((ValueError, KeyError)):
                gateway.validate(LAMP | extra)
        with self.assertRaises(ValueError):
            gateway.Gateway(dict(devices=[LAMP, LAMP]))
        for value in (1, "ON", None):
            with self.assertRaises(ValueError):
                protocol.project(LAMP, {"20": value, "22": 120})
        for brightness in (0, 101, False, 2.4):
            with self.assertRaises(ValueError):
                protocol.changes(LAMP, "light:0", True, brightness)

    def test_meter_multichannel_and_observe(self):
        row = dict(LAMP, profile="plug", fields=dict(on=["1", "2"], watts="19", wh="103"), scale={"watts": 0.1})
        values = protocol.project(row, {"1": True, "2": False, "19": 42, "103": 5100})
        self.assertEqual(values["pm1:0"]["watts"], 4.2)
        self.assertNotIn("watts", values["switch:0"])
        self.assertEqual(protocol.changes(row, "switch:1", True), {"2": True})
        row = dict(LAMP, profile="observe")
        values = protocol.project(row, {"1": True, "20": 12, "21": "private", "22": float("nan")})
        self.assertEqual(values, {"dp:0": dict(points={"1": True, "20": 12}, fault=False)})
        with self.assertRaises(KeyError):
            protocol.changes(row, "dp:0", False)

    def test_appliance_needs_an_explicit_switch_on_every_route(self):
        for via, field in (("wifi", "1"), ("cloud", "switch"), ("zigbee", "state")):
            row = dict(via=via, profile="appliance")
            with self.subTest(via=via):
                with self.assertRaises((KeyError, ValueError)):
                    protocol.changes(row, "switch:0", True)
                configured = dict(row, fields={"on": field})
                self.assertEqual(protocol.changes(configured, "switch:0", True),
                                 {field: "ON" if via == "zigbee" else True})

    def test_observe_includes_permitted_switch_codes_without_write_access(self):
        row = dict(via="cloud", profile="observe")
        result = protocol.project(row, {"switch": True, "switch_led": False, "switch_8": True,
                                        "switch_9": False, "summary": True, "switch_1": "text"})
        self.assertEqual(result["dp:0"]["points"], {"switch": True, "switch_led": False, "switch_8": True})
        with self.assertRaises(KeyError):
            protocol.changes(row, "switch:0", True)

    def test_only_matching_wifi_advertisement_proves_fixed_route(self):
        gw = gateway.Gateway(dict(devices=[LAMP]))
        for hints, live in (
            ({ID: LAMP}, True),
            ({ID: dict(LAMP, ip="192.168.10.90")}, False),
            ({ID: dict(LAMP, version="3.3")}, False),
            ({ID: LAMP, "1" * 64: dict(LAMP, id="other001")}, False),
        ):
            with self.subTest(live=live), patch.object(gateway, "announcements", return_value=hints):
                self.assertIs(gw.discover()["devices"][0]["online"], live)

    def test_unassigned_ble_mac_never_becomes_a_directory_identity(self):
        row = dict(via="ble", id="testble01", mac="AA:BB:CC:DD:EE:FF", uuid="testuuid", profile="observe")
        gw = gateway.Gateway({}, ble=True)
        gw.ble_seen.add(gateway.c.digest(["tuya-ble", row["mac"]]))
        self.assertFalse(gw.discover()["devices"])
        assigned = gateway.Gateway(dict(devices=[row]), ble=True)
        assigned.ble_seen.add(gateway.identity(row))
        device, = assigned.discover()["devices"]
        self.assertTrue(device["online"])
        self.assertEqual(device["id"], gateway.c.digest(["tuya", row["id"]]))

    def test_gateway_validates_the_broker_ca_before_starting(self):
        cfg = dict(zigbee=dict(host="192.168.10.12", user="fixture", password="fixture"), devices=[Z])
        with patch.object(zigbee.ssl, "create_default_context", side_effect=OSError):
            gateway.Gateway({})
            with self.assertRaises(OSError):
                gateway.Gateway(cfg)
        with patch.object(zigbee.ssl, "create_default_context") as tls:
            self.assertIsNotNone(gateway.Gateway(cfg).bridge)
            tls.assert_called_once_with(cafile="/config/zigbee.crt")

    def test_advertisement_cannot_provide_control_target(self):
        wire = beacons.Listener()
        payload = dict(gwId=LAMP["id"], ip=LAMP["ip"], key=KEY)
        with patch.dict(sys.modules, tinytuya=SimpleNamespace(decrypt_udp=lambda raw: json.dumps(payload))):
            wire.datagram_received(b"x", ("192.168.10.5", 6666))
            self.assertFalse(wire.seen)
            wire.datagram_received(b"x", (LAMP["ip"], 6666))
        self.assertEqual(list(wire.seen), [ID])
        self.assertNotIn(KEY, str(wire.seen))

    def test_ble_cloud_off_by_default(self):
        ble = dict(via="ble", id="testble01", mac="AA:BB:CC:DD:EE:FF", uuid="testuuid", profile="observe")
        cfg = dict(
            devices=[dict(via="cloud", id="cloud001", profile="plug"), ble],
            cloud=dict(client="test", secret="fixture", region="eu"),
        )
        self.assertFalse(gateway.Gateway(cfg).rows)
        self.assertEqual(len(gateway.Gateway(cfg, ble=True, cloud=True).rows), 2)
        with patch.dict(os.environ, B1_TUYA_CLOUD="false"), self.assertRaises(ValueError):
            transports.cloud({}, {}, {})

    def test_sdk_endpoints(self):
        sdk = MagicMock()
        parent, child = MagicMock(), MagicMock()
        sdk.Device.side_effect = [parent, child]
        child.status.return_value = {"dps": {"1": True}}
        child.set_multiple_values.return_value = None
        row = dict(LAMP, via="mesh", profile="plug", gateway="parent0001", node="22")
        with patch.dict(sys.modules, tinytuya=sdk):
            self.assertEqual(transports.lan(row, KEY, {"1": True}), {"1": True})
        self.assertIs(sdk.Device.call_args.kwargs["parent"], parent)
        self.assertEqual(sdk.Device.call_args.kwargs["node_id"], "22")
        child.set_multiple_values.assert_called_once_with({"1": True}, nowait=True)
        parent.close.assert_called_once()
        api = sdk.Cloud.return_value
        api.sendcommand.return_value = dict(success=True, result=True)
        api.getstatus.return_value = dict(success=True, result=[dict(code="switch_1", value=True)])
        with patch.dict(sys.modules, tinytuya=sdk), patch.dict(os.environ, B1_TUYA_CLOUD="true"):
            self.assertEqual(
                transports.cloud(
                    dict(id="testcloud"), dict(client="c", secret="s", region="eu"), {"switch_1": True}
                ),
                {"switch_1": True},
            )
        api.sendcommand.assert_called_once_with(
            "testcloud", {"commands": [{"code": "switch_1", "value": True}]}
        )

    def test_supervised_ranges(self):
        row = dict(
            LAMP, profile="thermostat", fields={"setpoint": "8"}, scale={"setpoint": 0.1}, adjust="setpoint"
        )
        values = protocol.project(row, {"8": 220})
        self.assertEqual(protocol.adjusted(row, values, "pm1:0", 20), {"8": 200})
        for i in (0, 40, True, 18.3):
            with self.assertRaises(ValueError):
                protocol.adjusted(row, values, "pm1:0", i)


class Receiver(unittest.IsolatedAsyncioTestCase):
    async def test_failed_listener_is_retried_without_reopening_other_ports(self):
        calls, sockets = [], []

        async def open_port(factory, local_addr):
            port = local_addr[1]
            calls.append(port)
            if port == 6667 and calls.count(port) == 1:
                raise OSError()
            transport = MagicMock()
            transport.is_closing.return_value = False
            sockets.append(transport)
            return transport, factory()

        loop = SimpleNamespace(create_datagram_endpoint=open_port)
        with patch.object(beacons.asyncio, "get_running_loop", return_value=loop), \
                patch.object(beacons.asyncio, "sleep", AsyncMock(side_effect=[None, TimeoutError()])), \
                patch.object(beacons, "Path"), patch.object(rpc, "save") as save:
            with self.assertRaises(TimeoutError):
                await beacons.run()
        self.assertEqual(calls, [6666, 6667, 7000, 6667])
        save.assert_called_once()
        for transport in sockets:
            transport.close.assert_called_once()


class Bluetooth(unittest.IsolatedAsyncioTestCase):
    async def test_device_status_must_come_from_new_session(self):
        mac = "AA:BB:CC:DD:EE:FF"
        row = dict(via="ble", id="testble01", mac=mac, uuid="fixture123", profile="plug")
        scanner = AsyncMock()
        adv = SimpleNamespace(
            manufacturer_data={2000: bytes([128, 3, 0, 0, 0, 0, 0])}, service_data={"service": b""}
        )
        scanner.discover.return_value = {mac: (SimpleNamespace(address=mac), adv)}
        links = []

        class Points(dict):
            def begin_update(self):
                pass

        class Link:
            def __init__(self, manager, device, advertisement):
                self.datapoints = Points({1: SimpleNamespace(value=False, type="boolean")})
                self.manager = manager
                self.writes = []
                self.closed = False
                links.append(self)

            async def initialize(self):
                await self.manager.get_device_info(mac)

            async def _send_datapoints(self, ids):
                self.writes.append(ids)

            async def stop(self):
                self.closed = True

        modules = {
            "bleak": SimpleNamespace(BleakScanner=scanner),
            "tuya_ble": SimpleNamespace(TuyaBLE=Link, TuyaDeviceInfo=lambda *args: args),
            "tuya_ble.const": SimpleNamespace(
                SERVICE_UUID="service",
                MANUFACTURER_DATA_ID=2000,
                TuyaBLEDataPointType=SimpleNamespace(DT_BOOL="boolean", DT_VALUE="integer"),
            ),
        }
        with patch.dict(sys.modules, modules):
            # The second session still reports OFF, so an optimistic write must not count as ON.
            self.assertEqual(await transports.bluetooth(row, KEY, {"1": True}), {"1": False})
        self.assertEqual([link.writes for link in links], [[[1]], []])
        self.assertTrue(all(link.closed for link in links))


class Bridge(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bus = zigbee.Bridge({}, [Z])
        self.bus.client = AsyncMock()
        self.put([inventory()])
        self.base = "zigbee2mqtt/Lampe"

    def put(self, rows):
        self.bus.receive("zigbee2mqtt/bridge/devices", json.dumps(rows).encode(), True)

    async def test_only_declared_readable_measurements_in_matching_units(self):
        row = dict(Z, profile="meter")
        for unit, raw, expected in (("Wh", 1250, 1250), ("kWh", 1.25, 1250), ("J", 1250, None)):
            definition = inventory()
            definition["definition"]["exposes"] = [
                dict(property="energy", type="numeric", access=1, unit=unit),
                dict(property="power", type="numeric", access=2, unit="W"),
                dict(property="voltage", type="numeric", access=1, unit="V"),
                dict(property="current", type="numeric", access=1, unit="mA"),
            ]
            self.put([definition])
            payload = dict(energy=raw, power=99, voltage=230, current=500, temperature=19)
            self.bus.receive(self.base, json.dumps(payload).encode())
            with self.subTest(unit=unit):
                value = (await self.bus.transfer(row, None))["pm1:0"]
                self.assertEqual(value.get("wh"), expected)
                self.assertEqual(value["volts"], 230)
                self.assertEqual(value["amps"], 0.5)
                self.assertNotIn("watts", value)
                self.assertNotIn("temperature", value)
        self.bus.client.publish.assert_not_awaited()

    async def test_discovery_drops_positive_status_on_offline_and_inventory_change(self):
        gw = gateway.Gateway({})
        self.bus.account = dict(host="192.168.10.12")
        gw.bridge, gw.rows = self.bus, {gateway.validate(Z): Z}

        def status():
            device, = gw.discover()["devices"]
            return device["ready"], device["online"]

        self.bus.receive(self.base, b'{"state":"ON","brightness":127}')
        await gw.transfer(Z, "")
        self.assertEqual(status(), (True, True))
        self.bus.receive(self.base + "/availability", b'{"state":"offline"}')
        self.assertEqual(status(), (False, False))
        self.bus.receive(self.base + "/availability", b'{"state":"online"}')
        self.assertEqual(status(), (True, False))
        self.put([])
        self.assertEqual(status(), (False, False))
        self.bus.client.publish.assert_not_awaited()

    async def test_readonly_zigbee_switch_stays_readonly(self):
        self.put([inventory(access=1)])
        self.bus.receive(self.base, b'{"state":"OFF","brightness":127}')
        values = await self.bus.transfer(dict(Z, profile="observe"), None)
        self.assertIs(values["dp:0"]["points"]["state"], False)
        with self.assertRaises((KeyError, ValueError)):
            protocol.changes(dict(Z, profile="observe"), "dp:0", True)
        self.bus.client.publish.assert_not_awaited()

    async def test_offline_blocks_scheduling_until_availability_even_after_inventory(self):
        self.bus.account = dict(host="192.168.10.12")
        gw = gateway.Gateway({})
        gw.bridge, gw.rows = self.bus, {gateway.validate(Z): Z}
        args = dict(id=gateway.validate(Z), board=gw.board(Z))
        await gw.request("verify", args)
        self.bus.receive(self.base + "/availability", b'"offline"')
        self.put([inventory()])
        with self.assertRaises((KeyError, ValueError)):
            await gw.request("verify", args)
        self.bus.receive(self.base + "/availability", b'"online"')
        await gw.request("verify", args)
        self.bus.clear()
        self.bus.receive(self.base + "/availability", b'"offline"')
        self.put([inventory()])
        with self.assertRaises((KeyError, ValueError)):
            await gw.request("verify", args)
        self.bus.client.publish.assert_not_awaited()

    async def test_observe_polls_only_readable_switches_and_dimmer_without_cache(self):
        definition = inventory()
        definition["definition"]["exposes"].extend([
            dict(property="state_l1", type="binary", access=5, value_on="ON", value_off="OFF"),
            dict(property="state_l2", type="binary", access=1, value_on="ON", value_off="OFF"),
            dict(property="state_l3", type="binary", access=4, value_on="ON", value_off="OFF"),
        ])
        self.put([definition])

        async def send(topic, payload, **args):
            self.assertEqual(topic, self.base + "/get")
            self.assertEqual(json.loads(payload), {"state": "", "brightness": "", "state_l1": ""})
            self.bus.receive(self.base, b'{"state":"OFF","brightness":127,"state_l1":"ON"}')

        self.bus.client.publish.side_effect = send
        values = await self.bus.transfer(dict(Z, profile="observe"), None)
        self.assertEqual(values["dp:0"]["points"], {"state": False, "brightness": 127, "state_l1": True})
        self.bus.client.publish.assert_awaited_once()

    async def test_sensor_does_not_query_unreadable_properties(self):
        definition = inventory()
        definition["definition"]["exposes"] = [
            dict(property="temperature", type="numeric", access=5, unit="°C"),
            dict(property="humidity", type="numeric", access=4, unit="%"),
        ]
        self.put([definition])

        async def send(topic, payload, **args):
            self.assertEqual(topic, self.base + "/get")
            self.assertEqual(json.loads(payload), {"temperature": ""})
            self.bus.receive(self.base, b'{"temperature":20,"humidity":50}')

        self.bus.client.publish.side_effect = send
        values = await self.bus.transfer(dict(Z, profile="sensor"), None)
        self.assertEqual(values["pm1:0"], {"temperature": 20, "fault": False})
        self.bus.client.publish.assert_awaited_once()

    async def test_unconfirmed_write_requires_a_fresh_read(self):
        gw = gateway.Gateway({})
        self.bus.account = dict(host="192.168.10.12")
        gw.bridge, gw.rows = self.bus, {gateway.validate(Z): Z}
        args = dict(id=gateway.validate(Z), board=gw.board(Z), password="")
        self.bus.receive(self.base, b'{"state":"OFF","brightness":127}')
        before = await gw.request("inspect", args)
        self.assertFalse(before["values"]["light:0"]["on"])
        self.bus.client.publish.assert_not_awaited()
        ticket = await gw.request("prepare", dict(args, key="light:0", on=True))
        with patch.object(zigbee.asyncio, "sleep", AsyncMock()), self.assertRaises(ValueError):
            await gw.request("apply", {"ticket": ticket["ticket"]})
        self.assertEqual(self.bus.client.publish.await_args.args[0], self.base + "/set")

        async def read(topic, payload, **kw):
            self.assertEqual(topic, self.base + "/get")
            self.bus.receive(self.base, b'{"state":"ON","brightness":127}')

        self.bus.client.publish.side_effect = read
        after = await gw.request("inspect", args)
        self.assertTrue(after["values"]["light:0"]["on"])
        self.assertEqual(self.bus.client.publish.await_count, 2)

    async def test_publish_failure_also_discards_previous_state(self):
        self.bus.receive(self.base, b'{"state":"OFF","brightness":127}')
        self.bus.client.publish.side_effect = OSError()
        with self.assertRaises(OSError):
            await self.bus.transfer(Z, {"state": "ON"})
        self.assertFalse(self.bus.online(Z["id"]))
        with self.assertRaises(OSError):
            await self.bus.transfer(Z, None)
        self.assertEqual(self.bus.client.publish.await_args.args[0], self.base + "/get")

    async def test_rejected_write_without_publish_keeps_fresh_reading(self):
        self.put([inventory(access=1)])
        self.bus.receive(self.base, b'{"state":"OFF","brightness":127}')
        with self.assertRaises(ValueError):
            await self.bus.transfer(Z, {"state": "ON"})
        self.assertFalse((await self.bus.transfer(Z, None))["light:0"]["on"])
        self.bus.client.publish.assert_not_awaited()

    async def test_publish_exact_and_confirm(self):
        async def send(topic, payload, **args):
            self.assertEqual(args, dict(qos=0, retain=False))
            self.assertEqual(topic, self.base + "/set")
            self.assertEqual(json.loads(payload), dict(state="ON", brightness=127))
            self.bus.receive(self.base, payload.encode(), True)
            self.assertFalse(self.bus.samples)
            self.bus.receive(self.base, payload.encode())

        self.bus.client.publish.side_effect = send
        values = await self.bus.transfer(Z, protocol.changes(Z, "light:0", True, 50))
        self.assertEqual(values["light:0"]["brightness"], 50)
        self.bus.client.publish.assert_awaited_once()

    async def test_no_write_to_readonly_or_renamed_device(self):
        self.put([inventory(1)])
        with self.assertRaises(ValueError):
            await self.bus.transfer(Z, {"state": "ON"})
        self.put([dict(inventory(), friendly_name="Neu")])
        self.assertFalse(self.bus.targets)
        with self.assertRaises(ValueError):
            self.put([inventory(), inventory()])
        self.assertFalse(self.bus.targets)
        self.bus.client.publish.assert_not_awaited()

    async def test_no_cached_value_after_offline(self):
        self.bus.receive(self.base, b'{"state":"ON","brightness":127}')
        self.assertTrue((await self.bus.transfer(Z, None))["light:0"]["on"])
        self.bus.receive(self.base + "/availability", b'{"state":"offline"}')
        with self.assertRaises(ValueError):
            await self.bus.transfer(Z, {"state": "OFF"})
        self.bus.client.publish.assert_not_awaited()


class Driver(unittest.IsolatedAsyncioTestCase):
    grant = base.DeviceRights.grant
    document = base.DeviceRights.document
    confirm = base.DeviceRights.confirm
    setup_mode = base.DeviceRights.setup_mode
    rights = base.DeviceRights.rights

    async def asyncSetUp(self):
        base.DeviceRights.setUp(self)
        self.grant(4)
        self.d.discovery.enabled = self.d.adapters.enabled = True
        self.d.discovery.path = self.root / "services.json"
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(), status="ready", items=[]))
        self.gateway = gateway.Gateway(dict(devices=[LAMP.copy()]))
        self.raw = {"20": False, "22": 200}
        self.writes = []
        self.after = None
        self.enterContext(patch.object(transports, "execute", self.sdk))
        self.enterContext(patch.object(rpc, "call", self.call))
        await self.setup_mode()
        await self.d.tuya.refresh()
        await self.confirm(
            self.d.discovery.request(P, self.s, dict(verb="save", value=dict(id=ID, name="Tisch", room="Büro")))
        )

    async def sdk(self, row, password, data, account):
        if password != KEY:
            raise ValueError()
        if data:
            self.raw.update(data)
            self.writes.append(data)
        return protocol.project(row, self.raw)

    async def call(self, service, op, **args):
        self.assertEqual(service, "tuya")
        result = await self.gateway.request(op, args)
        if op == "prepare" and self.after:
            self.after()
        return result

    async def send(self, verb, device=ID, **params):
        return await self.d.dispatch(
            P, self.s, dict(action="tuya", verb=verb, value=dict(device=device, **params))
        )

    async def pair(self):
        draft = await self.send("pair", store=True)
        await self.d.dispatch(
            P, self.s, dict(action="confirm", token=draft["token"], code="owner", password=KEY)
        )
        (self.row,) = self.d.tuya.rows(P)
        self.dev = self.row["device"]

    async def test_pair_read_dim_and_delete(self):
        await self.pair()
        self.assertNotIn(ID, str(self.d.discovery.state("Anderes Projekt")))
        for text in (KEY, LAMP["id"], LAMP["ip"]):
            self.assertNotIn(text, json.dumps(self.d.tuya.state(P, self.s)))
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        self.assertFalse(self.writes)
        allow(self.d, P, "tuya", self.row, session=self.s)
        self.assertIn("20 %", (await self.send("read", self.dev))["text"])
        draft = await self.send("dim", self.dev, brightness=39)
        self.assertFalse(self.writes)
        await self.confirm(draft)
        self.assertEqual(self.writes, [{"20": True, "22": 390}])
        self.assertIn("39 %", self.d.tuya.summaries(P)[ID])
        await self.confirm(await self.send("forgetPassword"))
        self.assertFalse(self.d.tuya.unlocked(P, self.row))
        self.assertFalse(self.d.tuya.summaries(P))

    async def test_wizard_requires_matching_identity_and_fresh_hint(self):
        self.gateway = gateway.Gateway({})
        hints = {ID: dict(LAMP, profile="observe")}
        with patch.object(gateway, "announcements", lambda: hints):
            await self.d.tuya.refresh()
            self.assertTrue(self.d.tuya.current()[ID]["wizard"])
            for name in ("wrong", LAMP["id"]):
                draft = await self.send("pair", profile="light")
                args = dict(action="confirm", token=draft["token"], code="owner", password=KEY, identity=name)
                if name == "wrong":
                    with self.assertRaises(ValueError):
                        await self.d.dispatch(P, self.s, args)
                else:
                    await self.d.dispatch(P, self.s, args)
            (row,) = self.d.tuya.rows(P)
            allow(self.d, P, "tuya", row, session=self.s)
            await self.send("read", row["device"])
            self.after = lambda: hints.clear()
            with self.assertRaises(KeyError):
                await self.confirm(await self.send("set", row["device"], on=True))
            self.assertFalse(self.writes)

    async def test_directory_shows_bound_wizard_profile_only_for_matching_route(self):
        self.gateway = gateway.Gateway({})
        hints = {ID: dict(LAMP, profile="observe")}

        def saved():
            return next(r for r in self.d.discovery.state(P)["devices"] if r["id"] == ID)

        with patch.object(gateway, "announcements", lambda: hints):
            await self.d.tuya.refresh()
            self.assertIn("nur lesen", saved()["features"])
            draft = await self.send("pair", profile="light")
            await self.d.dispatch(P, self.s, dict(action="confirm", token=draft["token"], code="owner",
                                                  password=KEY, identity=LAMP["id"]))
            self.assertEqual(saved()["features"], "Licht")
            hints[ID] = dict(hints[ID], ip="192.168.10.90")
            await self.d.tuya.refresh()
            self.assertIn("Zuordnung", saved()["rule"])
            self.assertNotEqual(saved()["features"], "Licht")
        self.assertFalse(self.writes)

    async def test_same_id_on_ble_stays_in_project_but_requires_new_binding(self):
        await self.pair()
        self.d.set_policy("Anderes Projekt", 3, dict(nodes=3, home=3, house=3))
        ble = dict(via="ble", id=LAMP["id"], mac="AA:BB:CC:DD:EE:FF", uuid="testuuid", profile="light")
        self.gateway = gateway.Gateway(dict(devices=[ble]), ble=True)
        with patch.object(gateway, "announcements", return_value={ID: LAMP}):
            await self.d.tuya.refresh()
        self.assertEqual(list(self.d.tuya.current()), [ID])
        self.assertFalse(self.d.tuya.current()[ID]["online"])
        foreign = self.d.discovery.state("Anderes Projekt")
        self.assertGreaterEqual(foreign["level"], 2)
        self.assertFalse([r for r in foreign["devices"] if r["kind"] == "tuya"])
        allow(self.d, P, "tuya", self.row, session=self.s)
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        self.assertFalse(self.writes)

    async def test_automation_status_matches_control_and_tool_limits(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        overview = self.d.rights.overview(P, "tuya", self.row)
        self.assertEqual(overview["automatic"], 3)
        self.assertEqual(overview["level"], 3)
        with patch.object(self.d.house, "auto", return_value=2):
            self.assertEqual(self.d.rights.overview(P, "tuya", self.row)["automatic"], 2)
            with self.assertRaises(ValueError):
                await self.send("rule", self.dev, mode="monitor")
        self.assertFalse(self.writes)

    async def test_setup_survives_low_house_limit_but_controls_are_disabled(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s)
        with patch.object(self.d.house, "level", return_value=2):
            state = self.d.tuya.state(P, self.s)
            self.assertTrue(state["setup"])
            self.assertFalse(state["units"][ID]["channels"][0]["allowed"])
            self.assertEqual(self.d.rights.overview(P, "tuya", self.row)["level"], 2)
            with self.assertRaises(ValueError):
                await self.send("read", self.dev)
        self.assertTrue(self.d.tuya.state(P, self.s)["units"][ID]["channels"][0]["allowed"])
        self.assertFalse(self.writes)

    async def test_rule_uses_live_target_at_preview_and_confirmation(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        draft = await self.send("rule", self.dev, mode="daily", at="16:22", on=True)
        self.gateway.rows[ID]["ip"] = "192.168.10.90"
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        self.gateway = gateway.Gateway({})
        await self.d.tuya.refresh()
        with self.assertRaises(ValueError):
            await self.send("rule", self.dev, mode="monitor")
        self.assertFalse(self.d.house.items(P, "tuyaRule"))
        self.assertFalse(self.writes)

    async def test_rule_checks_revocation_during_route_check(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        draft = await self.send("rule", self.dev, mode="monitor")

        async def revoke(service, op, **args):
            result = await self.call(service, op, **args)
            self.d.rights.forget(P, "tuya", self.row)
            return result

        with patch.object(rpc, "call", revoke), self.assertRaises(ValueError):
            await self.confirm(draft)
        self.assertFalse(self.d.house.items(P, "tuyaRule"))
        self.assertFalse(self.writes)

    async def test_lost_gateway_drops_samples_but_keeps_rules_and_permissions(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        self.assertIn(self.dev, self.d.house.sources(P)[1])
        self.assertIn((P, self.dev), self.d.tuya.edges)
        self.d.tuya.update_targets({})
        self.assertNotIn((P, self.dev), self.d.tuya.edges)
        await self.d.tuya.refresh()
        self.assertNotIn(self.dev, self.d.house.sources(P)[1])
        await self.d.tuya.tick(P)
        self.assertIn(self.dev, self.d.house.sources(P)[1])
        self.assertFalse(self.writes)

    async def test_meter_sources_require_monitor_and_use_catalog_units(self):
        meter = dict(LAMP, profile="meter", fields=dict(volts="20", wh="103"))
        self.gateway = gateway.Gateway(dict(devices=[meter]))
        self.raw = {"20": 230, "103": 1250}
        await self.d.tuya.refresh()
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.send("read", self.dev)
        self.assertNotIn(self.dev, self.d.house.sources(P)[1])
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        self.assertEqual(self.d.house.sources(P)[1][self.dev]["values"], dict(voltage=230, energy=1.25))
        await self.send("pause", self.dev)
        self.assertNotIn(self.dev, self.d.house.sources(P)[1])
        self.assertFalse(self.writes)

    async def test_automation_exposes_ampere_once_as_current(self):
        meter = dict(LAMP, profile="meter", fields=dict(amps="18"), scale=dict(amps=0.001))
        self.gateway = gateway.Gateway(dict(devices=[meter]))
        self.raw = {"18": 500}
        await self.d.tuya.refresh()
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        self.assertEqual(self.d.house.sources(P)[1][self.dev]["values"], {"current": 0.5})

    async def test_layout_editor_cannot_assign_a_pose_to_a_measurement(self):
        from app import apartment

        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        rooms = {"Büro": dict(name="Büro", width=400, depth=350)}
        with patch.object(self.d.nodes, "rooms", return_value=rooms):
            _, devices = apartment.layout_sources(self.d.house, P, self.s)
            placed = apartment.positioned(self.d, P, rooms, devices)
            self.assertEqual([x["id"] for x in placed if x["kind"] == "tuya"], [ID])
            with self.assertRaises(ValueError):
                apartment.prepare_position(self.d.house, P,
                    dict(id=self.dev, room="Büro", x=50, y=50, z=0, angle=0, size=10), rooms, devices, setup=True)
        self.assertFalse(self.writes)

    async def test_monitor_does_not_duplicate_the_placeable_device(self):
        from app import apartment

        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        rooms = {"Büro": dict(name="Büro", width=400, depth=350)}
        with patch.object(self.d.nodes, "rooms", return_value=rooms):
            _, devices = self.d.house.sources(P)
            self.assertIn(self.dev, devices)
            placed = apartment.positioned(self.d, P, rooms, devices)
            self.assertEqual([x["id"] for x in placed if x["kind"] == "tuya"], [ID])
            with self.assertRaises(ValueError):
                apartment.prepare_position(self.d.house, P,
                    dict(id=self.dev, room="Büro", x=50, y=50, z=0, angle=0, size=10), rooms, devices)
        self.assertFalse(self.writes)

    async def bind_zigbee(self, switch_access, brightness_access):
        bus = zigbee.Bridge({}, [Z])
        bus.account = dict(host="192.168.10.12")
        bus.client = AsyncMock()
        definition = inventory(switch_access)
        definition["definition"]["exposes"][0]["features"][1]["access"] = brightness_access
        bus.receive("zigbee2mqtt/bridge/devices", json.dumps([definition]).encode(), True)
        bus.receive("zigbee2mqtt/Lampe", b'{"state":"OFF","brightness":127}')
        key = gateway.validate(Z)
        self.gateway = gateway.Gateway({})
        self.gateway.bridge, self.gateway.rows = bus, {key: Z}
        await self.d.tuya.refresh()
        await self.confirm(self.d.discovery.request(
            P, self.s, dict(verb="save", value=dict(id=key, name="Leselicht", room="Büro"))
        ))
        await self.confirm(await self.send("pair", key))
        row, = self.d.tuya.rows(P)
        allow(self.d, P, "tuya", row, session=self.s, auto=True)
        return row["device"], self.d.tuya.state(P, self.s)["units"][key]["channels"][0]

    async def test_offline_monitor_cannot_drive_a_scene_from_a_previous_value(self):
        dev, _ = await self.bind_zigbee(1, 1)
        await self.confirm(await self.send("rule", dev, mode="monitor"))
        await self.d.tuya.tick(P)
        await self.d.tuya.refresh()
        self.assertEqual(self.d.house.sources(P)[1][dev]["values"]["brightness"], 50)
        bridge = self.gateway.bridge
        topic = "zigbee2mqtt/Lampe"
        bridge.receive(topic + "/availability", b'"offline"')
        await self.d.tuya.refresh()
        self.assertFalse(self.d.tuya.current()[gateway.validate(Z)]["ready"])
        self.assertNotIn(dev, self.d.house.sources(P)[1])
        self.assertNotIn(gateway.validate(Z), self.d.tuya.summaries(P))
        bridge.receive(topic + "/availability", b'"online"')
        await self.d.tuya.refresh()
        self.assertNotIn(dev, self.d.house.sources(P)[1])
        bridge.receive(topic, b'{"state":"ON","brightness":254}')
        await self.send("read", dev)
        self.assertEqual(self.d.house.sources(P)[1][dev]["values"]["brightness"], 100)
        bridge.client.publish.assert_not_awaited()

    async def test_route_change_drops_the_old_monitored_measurement(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        await self.d.tuya.refresh()
        self.assertIn(self.dev, self.d.house.sources(P)[1])
        self.gateway = gateway.Gateway(dict(devices=[dict(LAMP, ip="192.168.10.3")]))
        # A fresh signal from the other route must not validate the old sample.
        self.gateway.fresh[ID] = time.monotonic()
        await self.d.tuya.refresh()
        self.assertTrue(self.d.tuya.current()[ID]["online"])
        self.assertNotIn(self.dev, self.d.house.sources(P)[1])
        self.assertFalse(self.writes)

    async def test_readonly_light_is_readable_without_switching_or_scheduling(self):
        dev, channel = await self.bind_zigbee(1, 1)
        self.assertFalse(channel["switchable"])
        self.assertFalse(channel["dim"])
        self.assertIn("50 %", (await self.send("read", dev))["text"])
        with self.assertRaises(ValueError):
            await self.send("set", dev, on=True)
        with self.assertRaises(ValueError):
            await self.send("rule", dev, mode="daily", at="12:30", on=True)
        await self.confirm(await self.send("rule", dev, mode="monitor"))
        self.gateway.bridge.client.publish.assert_not_awaited()

    async def test_switchable_light_can_have_readonly_brightness(self):
        dev, channel = await self.bind_zigbee(7, 1)
        self.assertTrue(channel["switchable"])
        self.assertFalse(channel["dim"])
        self.assertIn("token", await self.send("set", dev, on=True))
        with self.assertRaises(ValueError):
            await self.send("dim", dev, brightness=50)
        self.gateway.bridge.client.publish.assert_not_awaited()

    async def test_writable_light_retains_dimming(self):
        dev, channel = await self.bind_zigbee(7, 7)
        self.assertTrue(channel["switchable"])
        self.assertTrue(channel["dim"])
        self.assertIn("token", await self.send("dim", dev, brightness=50))
        self.gateway.bridge.client.publish.assert_not_awaited()

    async def test_daily_rule_once_and_pause(self):
        await self.pair()
        self.d.house.clock = lambda: datetime(2026, 12, 31, 16, 22)
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="daily", at="16:22", on=True))
        await self.d.tuya.tick(P)
        await self.d.tuya.tick(P)
        self.assertEqual(self.writes, [{"20": True}])
        await self.d.house.request(P, self.s, dict(verb="pauseAll", value={}))
        self.assertFalse(self.d.house.items(P, "tuyaRule"))

    async def test_revocation_and_identity(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s)
        self.after = lambda: self.d.rights.forget(P, "tuya", self.row)
        with self.assertRaises(ValueError):
            await self.confirm(await self.send("set", self.dev, on=True))
        self.assertFalse(self.writes)
        allow(self.d, P, "tuya", self.row, session=self.s)
        self.gateway.rows[ID]["ip"] = "192.168.10.90"
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        self.assertFalse(self.writes)

    async def test_ticket_and_wrong_scope(self):
        await self.pair()
        args = dict(id=ID, board=self.row["board"], key="light:0", on=True, password=KEY)
        with self.assertRaises(ValueError):
            await self.gateway.request("prepare", dict(args, dp=101))
        ticket = await self.gateway.request("prepare", args)
        await self.gateway.request("apply", dict(ticket=ticket["ticket"]))
        with self.assertRaises(KeyError):
            await self.gateway.request("apply", dict(ticket=ticket["ticket"]))
        self.assertEqual(len(self.writes), 1)

    async def test_automation_and_unbind(self):
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.tuya.tick(P)
        self.assertTrue(self.d.tuya.sample(P, self.row))
        self.assertFalse(self.writes)
        self.assertIn(self.dev, self.d.house.sources(P)[1])
        await self.confirm(self.d.discovery.request(P, self.s, dict(verb="forget", value=dict(id=ID))))
        self.assertFalse(self.d.tuya.rows(P))
        self.assertFalse(self.d.house.items(P, "tuyaRule"))
        self.assertFalse(self.d.tuya.has_secret(P, ID, self.row))

    async def interrupt_before_apply(self, verb, **params):
        for label, revoke in (
            ("project", lambda: self.s.update(project="Other")),
            ("private", lambda: self.s.update(private=True)),
            ("stop", lambda: setattr(self.d.policy, "stopped", True)),
            ("grant", lambda: self.d.rights.forget(P, "tuya", self.row)),
        ):
            with self.subTest(interruption=label):
                self.s.update(private=False, project=P)
                self.d.policy.stopped = False
                allow(self.d, P, "tuya", self.row, session=self.s)
                draft = await self.send(verb, self.dev, **params)
                self.after = MagicMock(side_effect=revoke)
                with self.assertRaises(ValueError):
                    await self.confirm(draft)
                self.after.assert_called_once_with()
                self.assertFalse(self.writes)
                self.assertNotIn(ID, self.d.tuya.busy)
        self.after = None

    async def test_manual_interruptions_during_prepare(self):
        await self.pair()
        await self.interrupt_before_apply("set", on=True)

    async def test_adjust_interruptions_during_prepare(self):
        self.gateway.rows[ID].update(profile="thermostat", fields={"setpoint": "8"}, adjust="setpoint")
        self.raw = {"8": 18}
        await self.d.tuya.refresh()
        await self.pair()
        with self.assertRaises(ValueError):
            await self.send("adjust", self.dev, number=21)
        await self.interrupt_before_apply("adjust", number=21)

    async def test_daily_rule_checks_interruptions_after_prepare(self):
        await self.pair()
        self.d.house.clock = lambda: datetime(2026, 12, 31, 16, 22)
        for label, revoke in (
            ("grant", lambda: self.d.rights.forget(P, "tuya", self.row)),
            ("pause", lambda: self.d.tuya.pause(P)),
            ("stop", lambda: setattr(self.d.policy, "stopped", True)),
        ):
            with self.subTest(interruption=label):
                self.d.policy.stopped = False
                allow(self.d, P, "tuya", self.row, session=self.s, auto=True)
                await self.confirm(await self.send("rule", self.dev, mode="daily", at="16:22", on=True))
                self.after = MagicMock(side_effect=revoke)
                await self.d.tuya.tick(P)
                self.after.assert_called_once_with()
                self.assertFalse(self.writes)
                self.assertNotIn(ID, self.d.tuya.busy)

    async def test_thermostat_requires_setup_again(self):
        self.gateway.rows[ID].update(profile="thermostat", fields={"setpoint": "8"}, adjust="setpoint")
        self.raw = {"8": 18}
        await self.d.tuya.refresh()
        await self.pair()
        allow(self.d, P, "tuya", self.row, session=self.s)
        await self.confirm(await self.send("adjust", self.dev, number=21))
        self.assertEqual(self.writes, [{"8": 21}])
        draft = await self.send("adjust", self.dev, number=20)
        await self.setup_mode("lock")
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        self.assertEqual(len(self.writes), 1)

    async def test_voice_limited_to_named_channel(self):
        await self.pair()
        person = SimpleNamespace(ident="bob", rights={"tuya"}, level=3)
        hub = SimpleNamespace(front=self.f, pending={})
        self.f.desk = self.d
        self.enterContext(patch.object(self.d.rights, "profiles", lambda p: [person]))
        ctx = SimpleNamespace(
            previous="",
            overlap=False,
            short=False,
            unsafe_transcript=False,
            booking=False,
            stream=None,
            source="browser",
            ident="bob",
            project=P,
            check=lambda: None,
        )
        intent = commands.parse("Dimme Tuya Tisch auf 40 Prozent")
        self.assertEqual(intent.name, "tuya")
        self.assertEqual(commands.parse("Schalte die Smart Life Lampe Tisch ein").name, "tuya")
        with self.assertRaises(ValueError):
            await voice.handle(hub, ctx, intent)
        allow(self.d, P, "tuya", self.row, voice="bob")
        await voice.handle(hub, ctx, intent)
        self.assertFalse(self.writes)
        token, (_, draft, _, _) = hub.pending.popitem()
        person.rights.clear()
        with self.assertRaises(ValueError):
            await self.d.confirm(P, draft, dict(token=token, code="owner"))
        self.assertFalse(self.writes)
