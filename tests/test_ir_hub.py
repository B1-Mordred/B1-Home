"""No optical hardware or network. Exercise the real Desk, gateway and grant checks."""
import collections
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_device_rights as rights
import test_jarvis65 as base
from app.discovery import directory, lan
from app.nodes import catalog as c, firmware, gate, infrared, ir_wire
from app.speakers import commands

P, DEV = base.P, base.DEV
SPEC = dict(board="esp32dev", parts=["ir"])
RAW = [9000, -4500, 560, -560, 560, -1690, 560]
LEARN = dict(device=DEV, remote="Receiver", button="Lauter", khz=38)
VOICE = "Drücke lauter am Receiver im Wohnzimmer"


class Protocol(unittest.IsolatedAsyncioTestCase):
    def test_strict_profile_and_waveforms(self):
        for board in ("esp32dev", c.XIAO):
            spec = c.profile(dict(SPEC, board=board))
            config = firmware.render(DEV, spec, "a" * 32, dict(
                host="192.168.65.2", password="c" * 64,
                ca="-----BEGIN CERTIFICATE-----\nYWJjZA==\n-----END CERTIFICATE-----\n"),
                dict(ssid="Offline", password="12345678"))
            self.assertFalse({"api", "ota", "web_server", "captive_portal"} & config.keys())
            self.assertTrue(config["mqtt"]["verify_ssl"])
            self.assertFalse(config["mqtt"]["discovery"])
            self.assertEqual(config["remote_transmitter"]["pin"], 3 if board == c.XIAO else 25)
            self.assertEqual(config["remote_receiver"]["pin"]["number"], 4 if board == c.XIAO else 27)
            self.assertIn("12000U", c.dump(config))
            self.assertIn("GPIO", c.wiring(spec))
            self.assertEqual(c.zero(spec), {})
        for spec in (dict(SPEC, board="nodemcuv2"), dict(SPEC, parts=["ir", "led"]),
                     dict(SPEC, board=c.XIAO, parts=["fan"]), dict(SPEC, tx=14)):
            with self.assertRaises(ValueError):
                c.profile(spec)
        for raw in ([], RAW[:-1], [True] + RAW[1:], [560, -560] * 151 + [560],
                    [12000, -2000] * 10 + [12000], [1000, -54000] * 6 + [1000], [12001] + RAW[1:]):
            with self.assertRaises(ValueError):
                ir_wire.waveform(raw)
        for freq in (38.0, False, 37, "38"):
            with self.assertRaises(ValueError):
                ir_wire.carrier(freq)
        self.assertEqual(ir_wire.waveform(RAW + [-40000] + RAW), RAW + [-40000] + RAW)

    async def test_passive_ir_mate_announcement(self):
        async def browse(services, local, capture, **kwargs):
            kind = "_esphomelib._tcp.local."
            ip = "192.168.65.4"
            info = SimpleNamespace(name="xiao-ir-mate-030405." + kind, properties={b"mac": b"000102030405"})
            capture(kind, info, lan.mac(info), ip)
            return {kind: {lan.mac(info): ip}}
        with patch.object(lan.dns, "browse_many", browse):
            item, = lan.summarize(await lan.mdns([]))
        self.assertEqual(item, dict(id=lan.key("esp", DEV[4:]), kind="esp", via="mDNS · IR Mate"))
        self.assertIn(item["kind"], directory.METHODS[item["via"]])
        self.assertIn("USB", directory.HINTS[item["kind"], item["via"]])

    def test_only_direct_phrases(self):
        self.assertEqual(commands.parse(VOICE).arg, "infrared")
        self.assertEqual(json.loads(infrared.parse("Bitte drück die Taste HDMI eins am Receiver.")),
                         ["receiver", "hdmi 1", ""])
        for text in ("Nicht " + VOICE, "Drücke nicht lauter am Receiver", "Drücke lauter oder leiser am Receiver",
                     "Lauter", VOICE + " und öffne die Tür", "Drücke lauter am Receiver?"):
            self.assertIsNone(infrared.parse(text))


class Hub(unittest.IsolatedAsyncioTestCase):
    profile = SPEC
    title = "IR-Hub"
    grant = base.Devices.grant
    document = base.Devices.document
    confirm = base.Devices.confirm
    req = base.Devices.req
    save = base.Devices.save
    drain = base.Devices.drain
    device = base.Devices.device
    setup_mode = rights.DeviceRights.setup_mode
    rights = rights.DeviceRights.rights

    async def asyncSetUp(self):
        rights.DeviceRights.setUp(self)
        self.h = self.d.nodes
        self.h.enabled = True
        self.h.call = self.transport
        self.addAsyncCleanup(self.h.shutdown)
        self.calls, self.rows, self.sent = [], {}, []
        self.version = "a" * 32
        self.grant(4)
        await self.setup_mode()
        await self.save("room", **base.ROOM)
        await self.save("probe")
        await self.save("register", device=DEV, spec=self.profile, name="IR-Hub", room="Wohnzimmer",
                        x=5, y=6, cap=3, checked=True)
        await self.save("build", device=DEV)
        await self.drain()
        await self.save("flash", device=DEV, version=self.version, erase=True, recover=False)
        await self.drain()
        g = self.g = gate.Gate.__new__(gate.Gate)
        g.devices = {DEV: self.device()}
        g.online, g.generation, g.rows = True, 1, {}
        g.seen = collections.defaultdict(lambda: collections.deque(maxlen=64))
        g.infrared = ir_wire.Exchanges()
        g.send = self.transmit
        self.seq = 0
        for _ in range(2):
            self.heartbeat()
            if DEV in self.h.live:
                self.h.live[DEV]["stamp"] -= 2
            await self.h.tick()
        self.assertEqual(self.device()["state"], "Bereit")

    def heartbeat(self):
        self.seq += 1
        frame = dict(version=self.version, n=self.seq, ack=0, guard=True, values={}, levels={})
        self.rows[DEV] = dict(age=0, sample=frame)
        self.g.receive(1, "b1/" + DEV + "/state", c.dump(frame).encode(), False)
        self.g.infrared.last.clear()

    def transmit(self, device, command):
        self.sent.append(command)
        if command["n"]:
            result = dict(n=command["n"], seq=command["seq"])
            if command["learn"]:
                result["raw"] = RAW
            self.g.receive(1, "b1/" + device + "/ir", c.dump(result).encode(), False)

    async def transport(self, service, op, **args):
        if op.startswith("ir") or op == "stop" and hasattr(self, "g"):
            self.assertEqual(service, "bus")
            return await self.g.request(op, args)
        return await base.Devices.transport(self, service, op, **args)

    async def learn(self, **args):
        self.heartbeat()
        preview = await self.req("irLearn", **dict(LEARN, **args))
        self.assertNotIn("9000", str(preview))
        saved = await self.confirm(preview)
        return self.d.ir.get(P, saved["irKey"])

    async def allow(self, row, channel):
        data = await self.rights()
        target, = [r for r in data["devices"] if r["device"] == row["device"] and r["kind"] == "ir"]
        actor, = [a for a in data["actors"] if a["channel"] == channel]
        await self.rights("grant", device=target["key"], actor=actor["key"], permanent=True, code="owner")

    async def test_learn_send_relearn_delete_and_no_raw_browser_input(self):
        with self.assertRaises(ValueError):
            await self.req("irLearn", **LEARN, raw=RAW)
        row = await self.learn()
        state = self.h.state(P, setup=self.s)["devices"][0]
        self.assertNotIn("9000", str(state))
        self.assertFalse(state["infrared"]["keys"][0]["control"])
        args = dict(device=DEV, id=row["device"])
        with self.assertRaises(ValueError):
            await self.req("irSend", **args)
        await self.allow(row, "browser")
        self.heartbeat()
        with self.assertRaises(ValueError):
            await self.req("irSend", **args, raw=RAW)
        self.assertIn("angenommen", (await self.req("irSend", **args))["text"])
        self.assertEqual(self.sent[-1]["raw"], RAW)
        self.assertEqual(self.sent[-1]["khz"], 38)
        with self.assertRaises(ValueError):
            await self.req("irSend", **args)
        new = await self.learn(button="lauter", khz=36)
        self.assertNotEqual(row["device"], new["device"])
        self.assertFalse((await self.rights())["grants"])
        with self.assertRaises(ValueError):
            await self.req("irSend", device=DEV, id=new["device"])
        await self.save("irDelete", device=DEV, id=new["device"])
        self.assertFalse(self.d.ir.rows(P))

    async def test_voice_grant_and_ambiguity(self):
        row = await self.learn()
        await self.allow(row, "browser")
        profile = SimpleNamespace(ident="test", name="Profil", level=3, rights={"nodes"})
        ctx = SimpleNamespace(ident="test", project=P, check=lambda: None, overlap=False, short=False,
                              unsafe_transcript=False, booking=None, stream=None, rights={"nodes"})
        self.f.desk = self.d
        hub = SimpleNamespace(front=self.f)
        intent = commands.parse(VOICE)
        self.heartbeat()
        with patch.object(self.d.rights, "profiles", return_value=[profile]):
            with self.assertRaises(ValueError):
                await commands.execute(hub, ctx, intent, text=VOICE)
            await self.allow(row, "voice")
            for kw in (dict(text="nicht " + VOICE), dict(text=VOICE, shared=True), dict(text=VOICE, auto=True)):
                with self.assertRaises(ValueError):
                    await commands.execute(hub, ctx, intent, **kw)
            self.assertIn("angenommen", await commands.execute(hub, ctx, intent, text=VOICE))
            self.heartbeat()
            with patch.object(self.d.ir, "rows", return_value=[row, row]):
                self.assertIn("eindeutig", await commands.execute(hub, ctx, intent, text=VOICE))
            profile.rights.clear()
            with self.assertRaises(ValueError):
                await commands.execute(hub, ctx, intent, text=VOICE)
            self.assertEqual(len([s for s in self.sent if not s["learn"]]), 1)

    async def test_gateway_replay_offline_and_wrong_binding(self):
        g = self.g
        g.send = lambda dev, cmd: self.sent.append(cmd)
        args = dict(device=DEV, binding=self.device()["binding"], version=self.version)
        for bad in (dict(binding="0" * 32), dict(version="0" * 32)):
            with self.assertRaises(ValueError):
                await g.request("irLearn", dict(args, **bad))
        key = await g.request("irLearn", args)
        cmd = self.sent[-1]
        data = dict(n=cmd["n"], seq=cmd["seq"], raw=RAW)
        topic = "b1/" + DEV + "/ir"
        for wrong, retained in ((data, True), (dict(data, n=0), False), (dict(data, raw=[1]), False)):
            g.receive(1, topic, c.dump(wrong).encode(), retained)
            self.assertTrue((await g.request("irResult", dict(args, **key)))["wait"])
        g.receive(1, topic, c.dump(data).encode(), False)
        self.assertEqual(await g.request("irResult", dict(args, **key)), dict(raw=RAW))
        with self.assertRaises(ValueError):
            await g.request("irResult", dict(args, **key))
        self.heartbeat()
        key = await g.request("irLearn", args)
        g.receive(1, "b1/" + DEV + "/status", b"offline", False)
        with self.assertRaises(ValueError):
            await g.request("irResult", dict(args, **key))
        self.heartbeat()
        stamp, sample, used = g.rows[DEV]
        g.rows[DEV] = stamp-10, sample, used
        with self.assertRaises(ValueError):
            await g.request("irLearn", args)

    async def test_stop_setup_expiry_and_forget(self):
        pre = await self.req("irLearn", **LEARN)
        self.s.pop("deviceGrant")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertEqual(self.d.ir.rows(P), [])
        await self.setup_mode()
        row = await self.learn()
        await self.allow(row, "browser")
        self.heartbeat()
        self.h.stop(P, DEV)
        await self.drain()
        with self.assertRaises(ValueError):
            await self.req("irSend", device=DEV, id=row["device"])
        self.h.revoke(self.device())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM node_ir").fetchone()[0], 0)
        self.assertFalse((await self.rights())["grants"])

    async def test_real_speech_dispatch_and_project_gates(self):
        from app.speakers.hub import Access
        row = await self.learn()
        profile = SimpleNamespace(ident="test", name="Profil", level=3, rights={"nodes"})
        self.f.desk = self.d
        hub = SimpleNamespace(front=self.f, project=P, serial="current", state=lambda _: "verified")
        ctx = Access(hub, "sid", P, "browser", hub.serial, cap=3, ident="test", sample=b"synthetic")
        with patch.object(self.d.rights, "profiles", return_value=[profile]):
            await self.allow(row, "voice")
            self.heartbeat()
            with self.assertRaises(ValueError):
                await commands.dispatch(hub, ctx, VOICE)
            ctx.rights = ("nodes",)
            self.assertIn("angenommen", await commands.dispatch(hub, ctx, VOICE))
            self.heartbeat()
            hub.serial = "revoked"
            with self.assertRaises(ValueError):
                await commands.dispatch(hub, ctx, VOICE)
        self.assertEqual(len([s for s in self.sent if not s["learn"]]), 1)

    async def test_pause_between_capture_and_preview(self):
        def pause(device, cmd):
            self.transmit(device, cmd)
            if cmd["n"]:
                self.h.stop(P, DEV)
        self.g.send = pause
        with self.assertRaises(ValueError):
            await self.req("irLearn", **LEARN)
        self.assertNotIn("deskPending", self.s)
        self.assertEqual(self.d.ir.rows(P), [])
        await self.drain()

    async def test_managed_hub_discovered_once_and_relocation_invalidates_grants(self):
        row = await self.learn()
        await self.allow(row, "browser")
        self.d.discovery.enabled = True
        items = self.d.discovery.state(P, setup=self.s)["devices"]
        found, = [r for r in items if r["title"] == self.title]
        self.assertEqual(found["via"], "MQTT")
        self.assertEqual(found["id"], self.h.state(P, setup=self.s)["devices"][0]["infrared"]["ref"])
        self.assertTrue(found["managed"] and found["online"])
        await self.save("room", **dict(base.ROOM, name="Flur", x=500))
        await self.save("move", device=DEV, room="Flur", x=5, y=6)
        self.assertFalse((await self.rights())["grants"])
        self.assertEqual(self.d.ir.get(P, row["device"])["room"], "Flur")
        await self.drain()
