"""Synthetic mDNS, local RPC, authority, voice, power, and rule fixtures."""
import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

import test_device_rights as base
from app import storage
from app.browser_access import Browsers
from device_grants import allow
from app.discovery import lan, visuals
from app.nodes import catalog as c, rpc
from app.shelly import energy, gateway, protocol, voice
from app.shelly.control import Shelly
from app.speakers import commands

P = base.P
UNIT = "shellyplugmg3-112233445566"
HOST = UNIT + ".local."
ID = lan.key("shelly", c.digest(HOST))
INFO = dict(id=UNIT, mac="112233445566", model="S3PL-30110EU", gen=3, auth_en=False)
BOARD = protocol.identity(INFO, HOST)
ROW = {"host": HOST, "ip": "192.168.65.40"}


def report(on=False):
    return {"switch:0": dict(id=0, output=on, apower=2, voltage=230.1, current=0.1,
                             aenergy={"total": 1234.5}), "wifi": {"ssid": "private"},
            "switch:1": dict(id=1, output=True, apower=15.3)}


class Wire(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "shelly.json"
        self.bus = gateway.Gateway(self.path)
        self.snapshot()
        self.sent = []
        self.info = INFO.copy()
        self.on = False

    def snapshot(self, rows=None, age=0):
        rpc.save(self.path, {"at": time.monotonic()-age, "targets": {ID: ROW} if rows is None else rows})

    async def exchange(self, http, ip, method, params):
        self.assertEqual(ip, ROW["ip"])
        if method == "Shelly.GetDeviceInfo":
            return self.info
        if method == "Shelly.GetStatus":
            return report(self.on)
        self.assertEqual("Switch.Set", method)
        self.sent.append(params)
        self.on = params["on"]
        return {"was_on": not self.on}

    def args(self):
        return dict(id=ID, password="", board=BOARD, key="switch:0", on=True)

    def test_consumption_does_not_assign_unknown_midnight_or_counter_reset(self):
        h = {"tariff": 300}
        def measure(wh, date):
            energy.record(h, {"wh":wh,"fault":False}, datetime.fromisoformat(date))
        measure(16000, "2026-11-29T22:00")
        measure(17000, "2026-11-29T23:59")
        measure(17100, "2026-11-30T00:01")
        now = datetime(2026, 11, 30, 12)
        self.assertIn("1,100 kWh · 0,33 €", energy.summary(h, now, "month"))
        self.assertNotIn("1,100", energy.summary(h, now, "today"))
        measure(25000, "2026-12-01T10:00")
        measure(2, "2026-12-01T11:00")
        measure(1002, "2026-12-01T11:30")
        measure(9000, "2026-12-01T11:25")
        result = energy.state(h, datetime(2026,12,1,12))
        self.assertIn("1,000 kWh · 0,30 €", result["summary"])
        self.assertIn("Monatsgrenze", result["summary"])
        self.assertTrue(result["days"][0]["reset"])

    def test_sensor_contact_and_cover_are_read_only(self):
        values = protocol.channels({"temperature:100":{"id":100,"tC":21.4},
            "input:1":{"id":1,"state":False}, "humidity:0":{"id":0,"rh":55},
            "illuminance:0":{"id":0,"lux":77}, "cover:0":{"id":0,"state":"stopped","current_pos":33},
            "devicepower:0":{"id":0,"battery":{"percent":71}}})
        self.assertFalse(any("on" in row for row in values.values()))
        self.assertFalse(values["input:1"]["contact"])
        self.assertEqual(values["cover:0"]["position"],33)
        self.assertEqual(values["devicepower:0"]["battery"],71)
        self.assertIn("21,4 °C",protocol.display(values["temperature:100"]))
        self.assertNotIn("temperature",protocol.channels({"temperature:0":{"id":0,"tC":None}})["temperature:0"])
        for bad in (-1, 101, False):
            with self.assertRaises(ValueError):
                protocol.channels({"humidity:0":{"id":0,"rh":bad}})

    async def test_only_light_accepts_dim_single_use(self):
        sent = []
        async def rpc_mock(http, ip, method, params):
            if method == "Light.Set":
                sent.append(params)
                return {}
            if method == "Shelly.GetStatus":
                return dict(report(), **{"light:0":{"id":0,"output":True,"brightness":30}})
            return await self.exchange(http, ip, method, params)
        with patch.object(gateway, "exchange", rpc_mock):
            for bad in (dict(brightness=30),dict(key="light:0",brightness=101),
                        dict(key="light:0",brightness=True),dict(key="light:0",brightness=30,on=False)):
                with self.assertRaises(ValueError):
                    await self.bus.request("prepare", self.args() | bad)
            ticket = await self.bus.request("prepare", self.args() | dict(key="light:0",brightness=30))
            await self.bus.request("apply", {"ticket":ticket["ticket"]})
        self.assertEqual(sent,[{"id":0,"on":True,"brightness":30}])
        self.assertEqual(voice.parse("Dimme Shelly Halo auf 30 Prozent"), ("dim30","halo"))
        self.assertIsNone(voice.parse("Dimme Shelly Halo auf 130 Prozent"))
        self.assertEqual(voice.parse("Was hat der Drucker diesen Monat verbraucht?"), ("month","drucker"))

    def test_announcement(self):
        info = SimpleNamespace(server=HOST, name=UNIT+"._shelly._tcp.local.", properties={}, port=80)
        self.assertEqual(gateway.observed(info, ROW["ip"]), ROW)
        self.assertEqual(visuals.announced("shelly", info), "plugm")
        info.port = 443
        self.assertIsNone(gateway.observed(info, ROW["ip"]))
        info.port = 80
        info.server = "shelly.example.local."
        self.assertIsNone(gateway.observed(info, ROW["ip"]))

    async def test_discovery_only_hands_over_verified_service(self):
        info = SimpleNamespace(server=HOST, name=UNIT+"._shelly._tcp.local.", properties={}, port=80)
        async def browse(services, local, observe, **kwargs):
            observe(gateway.SERVICE, info, c.digest(HOST), ROW["ip"])
            return {gateway.SERVICE: {c.digest(HOST): ROW["ip"]}}
        async def empty(*args):
            return []
        async def bad(*args):
            raise OSError()
        for probe in (empty, bad):
            targets = {}
            with patch.object(lan.dns, "browse_many", browse), patch.object(lan, "responses", probe):
                status, rows = await lan.collect(["test"], plugs=targets)
            self.assertEqual(rows[0]["visual"], "plugm")
            self.assertEqual(rows[0]["id"], ID)
            self.assertNotIn(ROW["ip"], json.dumps(rows))
            self.assertEqual(targets, {ID: ROW} if status == "ready" else {})

    def test_generations_and_values(self):
        for gen in (2, 3, 4):
            self.assertEqual(protocol.identity(dict(INFO, gen=gen), HOST)["gen"], gen)
        for gen in (1, 5, True, 2.0):
            with self.assertRaises(ValueError):
                protocol.identity(dict(INFO, gen=gen), HOST)
        self.assertEqual(protocol.channels({"em1:0": dict(id=0, act_power=15),
            "em1data:0": dict(total_act_energy=100)})["em1:0"]["wh"], 100)
        self.assertNotIn("on", protocol.channels({"pm1:0": dict(id=0, apower=15)})["pm1:0"])
        self.assertTrue(protocol.channels({"light:0": dict(id=0, output=True)})["light:0"]["on"])
        self.assertNotIn("private", json.dumps(protocol.channels(report())))
        for v in (True, float("nan"), 1e30):
            with self.assertRaises(ValueError):
                protocol.channels({"switch:0": dict(id=0, output=True, apower=v)})
        with self.assertRaises(ValueError):
            protocol.channels({"cover:0": dict(id=0, output=True)})

    async def test_untrusted_or_stale_address_rejected(self):
        for ip in ("127.0.0.1", "8.8.8.8", "192.168.1.1:8000", "local"):
            self.snapshot({ID: dict(ROW, ip=ip)})
            with self.assertRaises(ValueError):
                gateway.target(self.path, ID)
        self.snapshot(age=49)
        with self.assertRaises(ValueError):
            gateway.target(self.path, ID)
        self.snapshot()
        for data in (dict(self.args(), url="http://bad"), dict(self.args(), on=1),
                     dict(self.args(), board=None)):
            with patch.object(gateway, "exchange", self.exchange), self.assertRaises(ValueError):
                await self.bus.request("prepare", data)
        self.assertFalse(self.sent)

    async def test_identity_change_and_single_use_ticket(self):
        with patch.object(gateway, "exchange", self.exchange):
            self.info["mac"] = "000000000001"
            with self.assertRaises(ValueError):
                await self.bus.request("prepare", self.args())
            self.info = INFO.copy()
            token = {"ticket": (await self.bus.request("prepare", self.args()))["ticket"]}
            self.snapshot({ID: dict(ROW, ip="192.168.65.41")})
            with self.assertRaises(ValueError):
                await self.bus.request("apply", token)
            self.assertFalse(self.sent)
            self.snapshot()
            token = {"ticket": (await self.bus.request("prepare", self.args()))["ticket"]}
            result = await self.bus.request("apply", token)
            self.assertTrue(result["values"]["switch:0"]["on"])
            with self.assertRaises(KeyError):
                await self.bus.request("apply", token)
            self.assertEqual(self.sent, [{"id": 0, "on": True}])

    async def test_local_http_digest_and_redirect(self):
        async def handler(req):
            content = await req.json()
            if content["method"] == "redirect":
                raise web.HTTPFound("/untrusted")
            header = req.headers.get("Authorization", "")
            if not header:
                return web.Response(status=401, headers={"WWW-Authenticate":
                    'Digest qop="auth", realm="shellyplugmg3-112233445566", nonce="test", algorithm=SHA-256'})
            self.assertIn('username="admin"', header)
            self.assertNotIn("test-only", header)
            return web.json_response({"id": content["id"], "result": report()})
        app = web.Application()
        app.router.add_post("/rpc", handler)
        async with TestServer(app) as server, gateway.client("test-only", HOST) as http:
            local = f"127.0.0.1:{server.port}"
            self.assertEqual(await gateway.exchange(http, local, "Shelly.GetStatus", {}), report())
            with self.assertRaises(ValueError):
                await gateway.exchange(http, local, "redirect", {})


class Driver(unittest.IsolatedAsyncioTestCase):
    grant = base.DeviceRights.grant
    document = base.DeviceRights.document
    confirm = base.DeviceRights.confirm
    setup_mode = base.DeviceRights.setup_mode
    rights = base.DeviceRights.rights

    async def asyncSetUp(self):
        base.DeviceRights.setUp(self)
        self.grant(4)
        self.d.discovery.enabled = True
        self.d.adapters.enabled = True
        self.d.discovery.path = self.root / "services.json"
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(id=ID, kind="shelly", via="mDNS", profiles=["Shelly"], visual="plugm")]))
        with self.db:
            self.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                            (P, ID, "shelly", "mDNS", "Tisch", "Büro"))
        self.sent = []
        self.on = False
        self.revoke = None
        self.protected = False
        self.enterContext(patch.object(rpc, "call", self.call))
        await self.setup_mode()

    async def call(self, service, op, **args):
        self.assertEqual(service, "shelly")
        self.sent.append(op)
        if op == "prepare":
            if self.revoke:
                self.revoke()
            self.wanted = args["on"]
            return dict(ticket="t", values=protocol.channels(report(self.on)))
        if op == "apply":
            self.on = self.wanted
        if op == "inspect" and self.protected and args["password"] != "fixture":
            raise ValueError()
        return dict(board=dict(BOARD, auth=self.protected), values=protocol.channels(report(self.on)))

    async def send(self, verb, dev=ID, **extra):
        return await self.d.dispatch(P, self.s, dict(action="shelly", verb=verb, value=dict(device=dev, **extra)))

    async def pair(self, store=False):
        draft = await self.send("pair", store=store)
        self.assertNotIn("fixture", json.dumps(draft))
        await self.d.dispatch(P, self.s, dict(action="confirm", token=draft["token"], code="owner",
                                             password="fixture" if self.protected else ""))
        self.row, self.second = self.d.shelly.rows(P)
        self.dev = self.row["device"]

    async def test_no_implicit_permission_or_sibling_grant(self):
        await self.pair()
        self.assertEqual(self.sent, ["inspect"])
        self.assertEqual(len([r for r in (await self.rights())["devices"] if r["kind"] == "shelly"]), 2)
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        allow(self.d, P, "shelly", self.row, session=self.s)
        result = await self.send("read", self.dev)
        self.assertIn("2 W", result["text"])
        self.assertIn("kWh", result["text"])
        self.assertIsNone(self.d.shelly.sample(P, self.second))
        with self.assertRaises(ValueError):
            await self.send("set", self.second["device"], on=True)
        with self.assertRaises(ValueError):
            await self.confirm(await self.send("set", self.dev, on=True), "wrong")
        self.assertNotIn("prepare", self.sent)
        preview = await self.send("set", self.dev, on=True)
        await self.confirm(preview)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertTrue(self.on)
        self.assertEqual(self.sent.count("apply"), 1)
        self.assertTrue(self.d.house.held(P, self.dev))

    async def test_combined_light_scene_checks_group_grant_before_sending(self):
        self.on = False
        state = {"light:0":{"on":False, "brightness":90, "fault":False}}
        async def light(service, op, **a):
            self.sent.append(op)
            if op == "prepare":
                self.assertEqual(a["brightness"],30)
                if self.revoke:
                    self.revoke()
                return dict(ticket="t", values=state)
            if op == "apply":
                state["light:0"].update(on=True, brightness=30)
            return dict(board=BOARD, values=state)
        self.enterContext(patch.object(rpc,"call",light))
        await self.confirm(await self.send("pair"))
        r, = self.d.shelly.rows(P)
        allow(self.d, P, "shelly", r, session=self.s)
        scene = {"name":"abend", "steps":[dict(name="Halo",room="Büro", action="30 %")]}
        binding = ["before"]
        async def play(p, s, name):
            self.sent.append("WLED "+name)
            return {"complete":True, "text":"OK"}
        with patch.object(self.d.shelly,"group",lambda p,s,name:(scene, binding.copy())), patch.object(self.d.house,"play",play):
            self.revoke = lambda: binding.clear()
            draft = await self.send("dim", r["device"], scene="abend", brightness=30)
            self.assertIn("Halo",draft["preview"])
            with self.assertRaises(ValueError):
                await self.confirm(draft)
            self.assertNotIn("apply",self.sent)
            self.revoke = None
            binding.append("new")
            await self.confirm(await self.send("dim",r["device"],scene="abend",brightness=30))
            self.assertEqual(self.sent[-2:], ["apply","WLED abend"])

    async def test_password_persistence_is_opt_in_and_removable(self):
        self.protected = True
        await self.pair(store=True)
        self.assertNotIn("fixture", json.dumps(self.d.house.items(P, "shelly")))
        self.d.shelly = Shelly(self.d)
        self.assertTrue(self.d.shelly.unlocked(P, self.row))
        self.assertFalse(self.d.shelly.rows("Other"))
        self.assertNotIn("fixture", json.dumps(self.d.shelly.state(P, self.s)))
        allow(self.d, P, "shelly", self.row, session=self.s)
        await self.send("read", self.dev)
        await self.confirm(await self.send("forgetPassword"))
        self.assertFalse(self.d.shelly.unlocked(P, self.row))
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        self.assertFalse(self.d.rights.db.execute("SELECT 1 FROM shelly_credentials").fetchone())

    async def test_password_change_checks_device_before_replacing_or_forgetting(self):
        self.protected = True
        await self.pair(store=True)
        for store in (False, True):
            draft = await self.send("unlock", store=store)
            with self.assertRaises(ValueError):
                await self.d.dispatch(P, self.s, dict(action="confirm", token=draft["token"],
                                                      code="owner", password="mistyped"))
            self.assertTrue(self.d.shelly.has_secret(P, ID, self.row))
            self.assertEqual(self.d.shelly.secret(P, self.row), "fixture")
        draft = await self.send("unlock", store=False)
        await self.d.dispatch(P, self.s, dict(action="confirm", token=draft["token"],
                                              code="owner", password="fixture"))
        self.assertFalse(self.d.shelly.has_secret(P, ID, self.row))
        self.assertEqual(self.d.shelly.secret(P, self.row), "fixture")
        self.assertFalse(Shelly(self.d).unlocked(P, self.row))
        self.assertEqual(set(self.sent), {"inspect"})

    async def test_disabled_gateway_blocks_device_setup_and_use(self):
        await self.pair()
        allow(self.d, P, "shelly", self.row, session=self.s)
        self.d.adapters.enabled = False
        self.assertFalse(self.d.shelly.state(P, self.s))
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        self.assertEqual(self.sent, ["inspect"])

    async def test_stored_password_reopens_with_sqlcipher(self):
        base_dir = self.root / "sealed"
        base_dir.mkdir()
        master = self.root / "test.key"
        master.write_text("a"*64)
        connect = storage.connect
        with patch.object(storage, "connect", lambda path: connect(path, master=master)):
            self.f.browsers = Browsers(base_dir, self.f.login_key)
            self.protected = True
            try:
                await self.pair(store=True)
            finally:
                self.f.browsers.db.close()
            path = base_dir / "browsers.sqlite"
            self.assertFalse(storage.plain(path))
            self.assertNotIn(b"fixture", path.read_bytes())
            self.f.browsers = Browsers(base_dir, self.f.login_key)
            self.addCleanup(self.f.browsers.db.close)
            self.d.shelly = Shelly(self.d)
            self.assertEqual(self.d.shelly.secret(P, self.row), "fixture")
            self.assertFalse(self.d.shelly.has_secret("Other", ID, self.row))
            self.assertFalse(self.d.shelly.has_secret(P, ID, dict(self.row, incarnation="new")))
            self.d.rights.erase(P)
            self.assertFalse(self.d.shelly.has_secret(P, ID, self.row))

    async def test_volatile_password_and_repair(self):
        self.protected = True
        await self.pair()
        self.assertTrue(self.d.shelly.unlocked(P, self.row))
        self.d.shelly = Shelly(self.d)
        self.assertFalse(self.d.shelly.unlocked(P, self.row))
        allow(self.d, P, "shelly", self.row, session=self.s)
        previous = self.row
        await self.confirm(await self.send("remove"))
        await self.pair(True)
        self.assertNotEqual(previous["incarnation"], self.row["incarnation"])
        with self.assertRaises(ValueError):
            await self.send("set", self.dev, on=False)
        await self.confirm(await self.send("remove"))
        self.assertFalse(self.d.rights.db.execute("SELECT 1 FROM shelly_credentials").fetchone())

    async def test_inflight_revocation(self):
        await self.pair()
        for revoke in (lambda: self.d.rights.forget(P, "shelly", self.row),
                       lambda: self.s.update(project="Other"), lambda: self.s.update(private=True),
                       lambda: setattr(self.d.policy, "stopped", True)):
            self.s.update(private=False, project=P)
            self.d.policy.stopped = False
            allow(self.d, P, "shelly", self.row, session=self.s)
            self.revoke = revoke
            with self.assertRaises(ValueError):
                await self.confirm(await self.send("set", self.dev, on=True))
            self.assertNotIn("apply", self.sent)

    async def test_rule_once_hold_and_revocation(self):
        await self.pair()
        allow(self.d, P, "shelly", self.row, session=self.s)
        args = dict(mode="daily", at="13:10", on=True)
        with self.assertRaises(ValueError):
            await self.send("rule", self.dev, **args)
        allow(self.d, P, "shelly", self.row, auto=True)
        await self.confirm(await self.send("rule", self.dev, **args))
        self.d.house.clock = lambda: datetime(2026, 12, 29, 13, 10)
        await self.d.shelly.tick(P)
        await self.d.shelly.tick(P)
        self.assertEqual(self.sent.count("apply"), 1)
        self.d.house.hold(P, self.dev)
        self.d.house.clock = lambda: datetime(2026, 12, 30, 13, 10)
        await self.d.shelly.tick(P)
        self.assertEqual(self.sent.count("apply"), 1)
        self.d.rights.forget(P, "shelly", self.row)
        await self.d.shelly.tick(P)
        self.assertFalse(self.d.house.items(P, "shellyRule"))

    async def test_rule_guard_and_standby(self):
        await self.pair()
        allow(self.d, P, "shelly", self.row, auto=True, session=self.s)
        self.on = True
        await self.send("read", self.dev)
        await self.confirm(await self.send("rule", self.dev, mode="standby", watts=5))
        await self.d.shelly.tick(P)
        _, _, ref = self.d.shelly.edges[P, self.dev]
        now = time.monotonic()
        self.d.shelly.edges[P, self.dev] = now-35, now-305, ref
        self.revoke = lambda: self.d.shelly.pause(P)
        await self.d.shelly.tick(P)
        self.assertTrue(self.on)
        self.assertNotIn("apply", self.sent)

    async def test_automation_revocation_during_preflight(self):
        await self.pair()
        self.d.house.clock = lambda: datetime(2026, 12, 29, 13, 10)
        for action in (lambda: self.d.rights.forget(P, "shelly", self.row),
                       lambda: self.d.shelly.pause(P),
                       lambda: setattr(self.d.policy, "stopped", True)):
            self.d.policy.stopped = False
            allow(self.d, P, "shelly", self.row, auto=True, session=self.s)
            await self.confirm(await self.send("rule", self.dev, mode="daily", at="13:10", on=True))
            self.revoke = action
            await self.d.shelly.tick(P)
            self.assertNotIn("apply", self.sent)

    async def test_energy_monitor_does_not_switch(self):
        await self.pair()
        allow(self.d, P, "shelly", self.row, auto=True, session=self.s)
        await self.confirm(await self.send("rule", self.dev, mode="monitor"))
        await self.d.shelly.tick(P)
        await self.d.shelly.tick(P)
        self.assertEqual(self.sent, ["inspect", "inspect"])
        self.assertIn("2 W", self.d.shelly.summaries(P)[ID])
        self.assertEqual(self.d.house.sources(P)[1][self.dev]["values"]["power"], 2)
        self.assertIn("last", self.d.house.items(P, "shellyEnergy")[self.dev])
        await self.confirm(await self.send("tariff", self.dev, rate=299))
        self.assertEqual(self.d.house.items(P, "shellyEnergy")[self.dev]["tariff"],299)
        self.assertNotIn("15,3", self.d.shelly.summaries(P)[ID])
        await self.d.house.request(P, self.s, dict(verb="pauseAll", value={}))
        self.assertFalse(self.d.house.items(P, "shellyRule"))
        self.assertNotIn(self.dev, self.d.house.sources(P)[1])

    async def test_voice_scope_and_confirmation(self):
        await self.pair()
        intent = commands.parse("Schalte die Steckdose Tisch Kanal 1 ein")
        self.assertEqual(intent.name, "shelly")
        self.assertEqual(intent, commands.parse("Schalte die Steckdose Tisch Kanal eins ein"))
        self.assertIsNone(voice.parse("Schalte nicht die Steckdose Tisch ein"))
        self.assertIsNone(voice.parse("Schalte die Steckdose Tisch um"))
        person = SimpleNamespace(ident="bob", rights={"shelly"}, level=3)
        hub = SimpleNamespace(front=self.f, pending={})
        self.f.desk = self.d
        self.enterContext(patch.object(self.d.rights, "profiles", lambda p: [person]))
        ctx = SimpleNamespace(previous="", overlap=False, short=False, unsafe_transcript=False,
            booking=False, stream=None, source="browser", ident="bob", project=P, check=lambda: None)
        with self.assertRaises(ValueError):
            await voice.handle(hub, ctx, intent)
        allow(self.d, P, "shelly", self.row, voice="bob")
        text = await voice.handle(hub, ctx, commands.parse("Wie viel Strom verbraucht Steckdose Tisch Kanal 1?"))
        self.assertIn("2 W", text)
        await voice.handle(hub, ctx, intent)
        self.assertFalse(self.on)
        token, (_, draft, _, _) = hub.pending.popitem()
        person.rights.clear()
        with self.assertRaises(ValueError):
            await self.d.confirm(P, draft, dict(token=token, code="owner"))
        self.assertNotIn("apply", self.sent)
