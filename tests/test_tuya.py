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
