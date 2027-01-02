"""Simulated JARVIS-Gateway, including commissioning and loss of permission."""
import collections
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import test_ir_hub as ir
import test_tuya as tuya
from app.discovery import directory, lan
from app.nodes import catalog as c, firmware, gate, ir_wire, rpc, znp
from app.tuya import gateway, zigbee


def spec(mode="w5500"):
    return c.profile(dict(ir.SPEC, gateway=mode))


def sample(n=1):
    return dict(n=n, ack=0, guard=True, version="a" * 32, values={}, levels={},
                znp=dict(mode=1, rx=10, tx=6, errors=0))


class Gateway(unittest.IsolatedAsyncioTestCase):
    def test_signed_hardware_choices(self):
        for bad in [dict(ir.SPEC, gateway=x) for x in ("ethernet", "W5500", "false", None, True, [])] + [
                dict(spec(), board=c.XIAO), dict(spec(), parts=["led"]), dict(spec(), port=9999),
                dict(spec(), parts=["ir", "fan"]), dict(spec(), target="example.org")]:
            with self.assertRaises(ValueError):
                c.profile(bad)
        self.assertNotIn("gateway", c.profile(ir.SPEC))
        cfg = dict(host="192.168.65.2", password="a"*64,
                   ca="-----BEGIN CERTIFICATE-----\nYWJjZA==\n-----END CERTIFICATE-----\n")
        for mode in c.GATEWAYS:
            s = spec(mode)
            self.assertEqual(c.profile(s), s)
            self.assertIn("CC2652P7", c.wiring(s))
            self.assertIn("GPIO 16", c.wiring(s))
            wired = mode == "w5500"
            out = firmware.render(ir.DEV, s, "a"*32, cfg,
                                  None if wired else dict(ssid="Offline", password="12345678"))
            self.assertEqual("wifi" in out, not wired)
            self.assertEqual("ethernet" in out, wired)
            if wired:
                self.assertEqual(out["ethernet"]["type"], "W5500")
                self.assertEqual({out["ethernet"][k] for k in out["ethernet"] if k.endswith("_pin")},
                                 {18, 19, 21, 22, 23, 26})
            self.assertFalse({"api", "web_server", "ota", "captive_portal"} & set(out))
            self.assertEqual(out["remote_transmitter"]["pin"], 25)
            self.assertEqual(out["remote_receiver"]["pin"]["number"], 27)
            self.assertTrue(out["mqtt"]["verify_ssl"])
            self.assertIn("b1_znp::stop()", str(out["mqtt"]["on_disconnect"]))
            self.assertIn("b1_znp::renew", str(out["mqtt"]["on_json_message"]))
            self.assertEqual(out["esphome"]["includes"], ["znp_bridge.h"])
            self.assertIn('begin("192.168.65.2", 6638)', str(out["esphome"]["on_boot"]))
            self.assertEqual(out["mdns"]["services"][0]["txt"]["mac"], ir.DEV[4:])

    async def test_passive_identity(self):
        async def browse(services, local, capture, **kwargs):
            kind = "_b1-znp._tcp.local."
            self.assertTrue(any(x.kind == kind and x.port == 6638 for x in services))
            return {kind: {ir.DEV[4:]: "192.168.65.4"}}
        with patch.object(lan.dns, "browse_many", browse):
            item, = lan.summarize(await lan.mdns([]))
        self.assertEqual(item, dict(id=lan.key("esp", ir.DEV[4:]), kind="esp", via="mDNS · ZNP"))
        self.assertIn(item["kind"], directory.METHODS[item["via"]])
        self.assertEqual(directory.record("esp", item["id"], item["via"], True)["title"], "JARVIS-Gateway")

    async def test_scoped_renewal_independent_of_ir(self):
        g = gate.Gate.__new__(gate.Gate)
        g.devices = {ir.DEV: dict(spec=spec(), binding="b"*32)}
        g.online, g.generation, g.rows = True, 1, {}
        g.seen = collections.defaultdict(lambda: collections.deque(maxlen=64))
        g.infrared = ir_wire.Exchanges()
        g.send = Mock()
        topic = "b1/" + ir.DEV + "/state"
        args = dict(device=ir.DEV, binding="b"*32, n=1, version="a"*32)
        g.receive(1, topic, c.dump(sample()).encode(), True)
        self.assertFalse(g.rows)
        g.receive(1, topic, c.dump(sample()).encode(), False)
        for override in (dict(n=2), dict(version="c"*32), dict(binding="d"*32), dict(host="10.0.0.2")):
            with self.assertRaises(ValueError):
                await g.request("znp", args | override)
        g.send.assert_not_called()
        await g.request("znp", args)
        g.send.assert_called_once_with(ir.DEV, dict(znp=1, version="a"*32))
        await g.request("irSend", args | dict(raw=ir.RAW, khz=38))
        self.assertEqual(g.send.call_args.args[1]["raw"], ir.RAW)
        await g.request("stop", dict(device=ir.DEV, binding="b"*32))
        self.assertFalse(g.infrared.pending)
        self.assertFalse(g.rows)
        g.receive(1, topic, c.dump(sample()).encode(), False)
        self.assertFalse(g.rows)
        for data in (dict(mode=True), dict(tx=-1), dict(rx=2**32), dict(mode=4), dict(ip="127.0.0.1")):
            raw = sample(2)
            raw["znp"].update(data)
            with self.assertRaises(ValueError):
                c.sample(spec(), raw)
        with self.assertRaises(ValueError):
            c.sample(ir.SPEC, sample())

    def test_accounts_inventory_and_acl(self):
        ieee = tuya.Z["id"]
        row = dict(tuya.Z, name=ieee)
        with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, B1_ZNP_LOCAL="true"):
            root = Path(work)
            rpc.save(root / "account.json", dict(host=znp.HOST, base=znp.BASE, user="jarvis", password="demo"))
            for bad in ([row, row], [dict(row, via="wifi")], [dict(row, name="bridge")],
                        [dict(row, id="#", name="#")], [dict(row, id="bad\n", name="bad\n")]):
                rpc.save(root / "devices.json", bad)
                with self.assertRaises(ValueError):
                    gateway.config(root / "other.json", root)
            rpc.save(root / "devices.json", [row])
            cfg = gateway.config(root / "other.json", root)
            self.assertEqual(cfg["devices"], [row])
            rpc.save(root / "other.json", dict(zigbee={}))
            with self.assertRaises(ValueError):
                gateway.config(root / "other.json", root)
            access = znp.acl([row]).decode().split("user jarvis\n")[1]
            self.assertIn("/"+ieee+"/set", access)
            self.assertNotIn("permit_join", access)
            self.assertNotIn("#", access)
            self.assertNotIn("/set", znp.acl([dict(row, profile="sensor")]).decode())
            bridge = zigbee.Bridge({}, [row])
            bridge.client = AsyncMock()
            item = tuya.inventory()
            item["friendly_name"] = ieee
            item["definition"]["vendor"] = "Example"
            bridge.receive(znp.BRIDGE+"devices", json.dumps([item]).encode(), True)
            self.assertFalse(bridge.ready(ieee))
            bridge.receive(znp.BRIDGE+"state", b'{"state":"online"}', True)
            self.assertTrue(bridge.ready(ieee))
            bridge.receive(znp.BASE+"/"+ieee, b'{"state":"ON"}')
            self.assertTrue(bridge.online(ieee))
            bridge.receive(znp.BRIDGE+"state", b'{"state":"offline"}')
            self.assertFalse(bridge.ready(ieee))
            self.assertFalse(bridge.samples)


class Combined(ir.Hub):
    profile = spec()
    title = "JARVIS-Gateway"

    async def asyncSetUp(self):
        self.renewed = []
        await super().asyncSetUp()

    def heartbeat(self):
        self.seq += 1
        frame = sample(self.seq)
        self.rows[ir.DEV] = dict(age=0, sample=frame)
        self.g.receive(1, "b1/" + ir.DEV + "/state", c.dump(frame).encode(), False)
        self.g.infrared.last.clear()

    def transmit(self, device, command):
        if "znp" in command:
            self.renewed.append(command)
        else:
            super().transmit(device, command)

    async def transport(self, service, op, **args):
        if op == "znp":
            return await self.g.request(op, args)
        return await super().transport(service, op, **args)

    async def test_renew_only_during_active_authorization(self):
        self.assertEqual(len(self.renewed), 1)
        self.heartbeat()
        await self.h.tick()
        self.assertEqual(self.renewed[-1]["znp"], self.seq)
        self.assertEqual(self.h.state(ir.P, setup=self.s)["devices"][0]["sample"]["znp"]["mode"], 1)
        saved = self.device()
        self.assertIn("Zigbee", self.h.stop(ir.P, ir.DEV)["text"])
        await self.drain()
        self.heartbeat()
        await self.h.tick()
        await self.h.renew_gateway(saved)
        self.assertEqual(len(self.renewed), 2)
