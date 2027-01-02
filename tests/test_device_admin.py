"""Personal level four at the local controls, with synthetic endpoints only."""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_adapters as sensors
import test_shelly as plug
import test_speakers as voices
import test_tuya as smart
import test_valetudo as robot
import test_wled as light
from device_grants import allow
from app import connections, device_admin, device_rights, knowledge
from app.cameras import hub as cameras
from app.nodes import rpc
from app.speakers import profiles


class DeviceAdmin(voices.Rig, unittest.IsolatedAsyncioTestCase):
    pin = "62814075"

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.s = self.front.sessions[self.sid]
        self.ident = self.register(rights=[])
        self.d.discovery.enabled = self.d.adapters.enabled = self.d.nodes.enabled = True
        self.d.discovery.path = Path(self.temp.name) / "services.json"
        self.cap(0)
        self.policy = self.d.policy.view(self.p)
        self.assertEqual(await self.change(self.pin), 200)

    async def change(self, value, **extra):
        person, = self.h.vault.profiles(self.p)
        offer = self.h.codes.offer(self.p, person)
        response = await self.control("personalCode", id=self.ident, pin=value, confirm=True,
                                      revision=offer["revision"], devices=True, **extra)
        return response.status

    async def unlock(self, action="devices"):
        response = await self.post("personal", action=action, project=self.p, pin=self.pin)
        self.assertEqual(response.status, 200)
        result = await response.json()
        self.assertEqual(result["deviceAdmin"]["project"], self.p)
        self.assertGreater(result["deviceAdmin"]["seconds"], 880)
        self.proof = result["deviceAdmin"]["proof"]
        return result

    def tab(self):
        return device_admin.select(self.s, self.proof)

    async def api(self, route="desk", *, proof=None, **data):
        headers = dict(self.origin)
        headers["X-B1-Devices"] = self.proof if proof is None else proof
        if data:
            return await self.client.post("/api/" + route, headers=headers, json=dict(project=self.p, **data))
        return await self.client.get("/api/" + route, headers=headers)

    async def desk(self, action, verb, **value):
        return await self.d.dispatch(self.p, self.s, dict(action=action, verb=verb, value=value))

    async def confirm(self, preview, **extra):
        return await self.d.dispatch(self.p, self.s,
                                     dict(action="confirm", token=preview["token"], code=self.code, **extra))

    def unchanged(self):
        self.assertEqual(self.d.policy.view(self.p), self.policy)
        self.assertEqual(self.d.rights.db.execute("SELECT COUNT(*) FROM device_permissions").fetchone()[0], 0)
        self.assertFalse(self.h.sources)
        self.assertFalse(self.up.requests)

    async def end_devices(self, proof=None):
        headers = dict(self.origin)
        headers["X-B1-Devices"] = self.proof if proof is None else proof
        result = await self.client.post("/api/personal", headers=headers, json=dict(action="endDevices"))
        self.assertEqual(result.status, 200)

    async def test_account_name_only_in_confirmed_personal_grant(self):
        person, = self.h.vault.profiles(self.p)
        grant = (await self.unlock())["deviceAdmin"]
        self.assertEqual(grant["profileName"], person.name)
        for proof in (self.proof, ""):
            response = await self.api("status", proof=proof)
            self.assertEqual(response.status, 200)
            status = (await response.json())["deviceAdmin"]
            self.assertEqual(status["active"], bool(proof))
            self.assertNotIn("profileName", status)
        await self.end_devices()
        self.unchanged()

    async def test_stale_tab_lock_and_speech_activity_leave_current_device_tab_intact(self):
        await self.unlock()
        old = self.proof
        await self.unlock()
        with self.subTest("speech"):
            with self.tab(), patch.object(self.h, "serial", "another-speech-run"):
                self.assertTrue(self.d.device_setup(self.p, self.s))
        await self.end_devices(old)
        with self.tab():
            self.assertTrue(self.d.device_setup(self.p, self.s))
            with patch.object(self.h, "serial", "another-speech-run"):
                self.assertTrue(self.d.device_setup(self.p, self.s))
            await self.end_devices()
            self.assertFalse(self.d.device_setup(self.p, self.s))
        self.unchanged()

    async def test_world_preview_independent_of_device_revocation(self):
        await self.unlock()
        for op in ("remember", "session"):
            preview = (self.p, "pending", time.monotonic() + 30, "world", dict(op=op), 0)
            self.assertFalse(device_admin.device_preview(preview))
        self.unchanged()

    async def test_terminal_pair_and_claim_register_only_and_recheck_admin_authority(self):
        self.d.world.enabled = True
        t = self.d.world.displays
        t.enabled = True
        await self.unlock()
        async def submit(name, **args):
            with self.tab():
                preview = await self.desk("world", "pair", name=name, room="Labor", minutes=10,
                                          talk=False, camera=False, fixed=True, **args)
                return await self.confirm(preview)
        pair = await submit("anzeige")
        self.assertTrue((await t.exchange("pair", "", dict(code=pair["pair"])))["fixed"])
        info = await t.exchange("request", "", {})
        await submit("display", request=info["label"])
        self.assertTrue((await t.exchange("claim", info["token"], {}))["fixed"])
        self.assertFalse(t.clients)
        revoked = await submit("flur")
        await self.end_devices()
        with self.assertRaises((KeyError, ValueError)):
            await t.exchange("pair", "", dict(code=revoked["pair"]))
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM world_stations").fetchone()[0], 2)
        self.assertFalse(t.waiting or t.clients)
        self.unchanged()

    async def test_wled_save_active_scene_without_interrupting_a_light_or_timer(self):
        await self.unlock()
        sim = light.Controller()
        self.d.wled.enabled = True
        self.d.wled.call = AsyncMock(side_effect=sim.call)
        self.enterContext(patch.object(light.gateway, "exchange", sim.exchange))
        with self.tab():
            await self.confirm(await self.desk("wled", "pair", **light.PAIR, cap=3, maximum=35))
            await self.desk("wled", "command", device="ecke", command=dict(op="solid", color="rot", brightness=30))
            before = list(sim.writes)
            self.assertIn("ecke", self.d.wled.live)
            with self.assertRaises(ValueError):
                await self.desk("wled", "forget", device="ecke")
            with patch.dict(self.d.wled.jobs, ecke=object()):
                with self.assertRaises(ValueError):
                    await self.desk("wled", "capture", device="ecke", name="lesen")
            await self.confirm(await self.desk("wled", "capture", device="ecke", name="lesen"))
            self.assertIn("lesen", self.d.wled.get(self.p, "ecke")["scenes"])
            self.assertEqual(sim.writes, before)
            self.assertTrue(sim.state["on"])
        self.unchanged()

    async def test_confirmed_admin_may_test_television_without_enabling_nightly_catalogs(self):
        await self.unlock()
        media = self.d.cinema
        media.enabled = True
        target = dict(id="labor", type="samsung", name="Labor", room="Test", binding="b"*64,
                      actions=["mute", "pair", "probe"])
        seen = []
        online = False
        async def gateway(a, op, **args):
            if op == "state":
                return dict(targets=[target.copy()])
            if op == "catalogEnable":
                return {}
            self.assertEqual(op, "setup")
            action = args["action"]
            seen.append(action)
            if action == "overview":
                return dict(online=online, entries=[dict(group="targets", **target), dict(group="sources",
                            id="box", type="plex", name="Test", catalogBinding="3"*64)])
            if action == "prepareTest":
                return dict(ticket="t")
            self.assertEqual(action, "test")
            return dict(text="Test")
        self.enterContext(patch.object(media, "_rpc", gateway))
        async def setup(action, **args):
            return await self.api("cinema", op="setup", action=action, **args)
        grant = (await (await setup("unlock", code=self.code)).json())["grant"]
        overview = await (await setup("overview", grant=grant)).json()
        tv, source = overview["entries"]
        with self.subTest("test"):
            self.assertTrue(tv["canTest"])
        with self.subTest("catalog"):
            self.assertFalse(overview.get("devicesOnly"))
            self.assertFalse(source["catalog"]["enabled"])
            self.assertTrue(source["catalog"]["paused"])
            self.assertNotIn("catalogBinding", source)
            self.assertNotIn("catalog", tv)
            self.assertNotIn("catalogBinding", tv)
        self.assertEqual((await setup("test", grant=grant, args={"id": "labor"})).status, 200)
        self.assertEqual(seen[-2:], ["prepareTest", "test"])
        self.assertEqual((await setup("catalog", grant=grant, args=dict(id="box", enabled=True, night=True))).status, 422)
        self.assertFalse(media.catalogs.settings(self.p))
        online = True
        await setup("overview", grant=grant)
        configured = await setup("catalog", grant=grant, args=dict(id="box", enabled=True, night=True))
        self.assertEqual(configured.status, 200)
        self.assertTrue((await configured.json())["paused"])
        self.assertTrue(media.catalogs.settings(self.p))
        self.assertFalse(media.catalogs.allowed(self.p))
        self.unchanged()

    async def test_admin_manages_sources_but_cannot_grant_voice_by_unlisted_identity(self):
        media = self.d.cinema
        media.enabled = True
        target = dict(id="labor", type="samsung", name="Labor", room="Test", binding="b"*64,
                      actions=["mute", "pair", "probe"])
        calls = []

        async def route(a, op, **args):
            if op == "state":
                return dict(targets=[target.copy()])
            self.assertEqual(op, "setup")
            action = args["action"]
            calls.append((action, args["args"].copy()))
            if action == "overview":
                return dict(online=True, folders=["test"], entries=[
                    dict(group="targets", voices=["hidden", "*"], **target),
                    dict(group="sources", id="box", type="plex", name="Test", catalogBinding="3"*64)])
            return dict(text="Test")

        self.enterContext(patch.object(media, "_rpc", route))
        self.enterContext(patch("app.cinema.onboarding.profiles", return_value=[dict(id="synthetic", name="Test")]))
        for level, ordinary in ((0, False), (3, False), (3, True), (4, True)):
            tools = dict.fromkeys(self.policy["tools"], 0)
            tools["speakers"] = 3
            if level == 3 and ordinary:
                tools.update(home=3, cinema=3)
            self.d.set_policy(self.p, level, tools)
            self.policy = self.d.policy.view(self.p)
            await self.unlock()
            grant = (await (await self.api("cinema", op="setup", action="unlock", code=self.code)).json())["grant"]

            async def submit(action, **args):
                return await self.api("cinema", op="setup", action=action, grant=grant, args=args)

            view = await (await submit("overview")).json()
            with self.subTest("assistant", level=level, ordinary=ordinary):
                status = (await (await self.api("status")).json())["cinema"]
                self.assertFalse(status.get("devicesOnly") or view.get("devicesOnly"))
                self.assertNotIn("setupBlock", status)
                self.assertTrue(view["profiles"] and view["folders"] and view["plexLogin"])
                self.assertEqual(len(view["entries"]), 2)
                self.assertEqual((await submit("rights", group="targets", id="labor", voices=["hidden"])).status, 403)
                other = await self.api("cinema", proof="", op="setup", action="overview", grant=grant)
                self.assertEqual(other.status, 422 if ordinary else 403)
            for op, args in (
                ("plexLogin", {}), ("plexServers", {}),
                ("register", dict(group="sources", type="nas", folder="test")),
                ("remove", dict(group="sources", id="box")),
                ("rights", dict(group="sources", id="box")),
                ("rights", dict(group="targets", id="labor", voices=["synthetic"])),
                ("rights", dict(group="targets", id="labor", clearVoices=True)),
                ("register", dict(group="targets", voices=["synthetic"])),
            ):
                with self.subTest(op=op, level=level, ordinary=ordinary):
                    before = len(calls)
                    result = await submit(op, **args)
                    self.assertEqual(result.status, 200)
                    self.assertEqual(len(calls), before + 1)
            self.assertEqual((await submit("rights", group="targets", id="labor", name="Test", voices=[])).status, 200)
            with self.subTest("preserve", level=level, ordinary=ordinary):
                self.assertEqual(calls[-1][1]["visibleVoices"], ["synthetic"])
            self.assertFalse(calls[-1][1].get("clearVoices"))
            self.assertEqual((await submit("register", group="targets", name="Test")).status, 200)
            await self.end_devices()
            self.unchanged()

    async def test_admin_must_confirm_a_new_browser_grant_and_cannot_enable_automation_at_zero(self):
        await self.unlock()
        sim = light.Controller()
        self.d.wled.enabled = True
        self.d.wled.call = AsyncMock(side_effect=sim.call)
        self.enterContext(patch.object(light.gateway, "exchange", sim.exchange))
        with self.tab():
            await self.confirm(await self.desk("wled", "pair", **light.PAIR, cap=3, maximum=35))
            r = self.d.wled.get(self.p, "ecke")
            key = self.d.rights.binding(self.p, "wled", r)
            actor = self.d.rights.key("browser", self.s["deviceBrowser"])
            for permanent in (False, True):
                async def grant(who, code):
                    return await self.d.dispatch(self.p, self.s, dict(action="deviceRights", verb="grant",
                            actor=who, device=key, permanent=permanent, code=code))
                with self.assertRaises(ValueError):
                    await grant(actor, "wrong")
                for channel in ("auto", "adapt"):
                    with self.assertRaises(ValueError):
                        await grant(self.d.rights.key(channel, self.p), self.code)
                await grant(actor, self.code)
                ident, = self.d.rights.db.execute("SELECT id FROM device_permissions").fetchone()
                await self.d.dispatch(self.p, self.s, dict(action="deviceRights", verb="revoke", id=ident))
            self.assertTrue(self.d.rights.allowed(self.p, self.s, "wled", r))
        self.unchanged()

    async def test_confirmed_level_four_pin_in_its_tab_can_manage_other_device_users(self):
        self.cap(4)
        self.policy = self.d.policy.view(self.p)
        directory = self.d.rights
        inventory = AsyncMock(return_value=([], ""))
        self.enterContext(patch.object(directory, "inventory", inventory))
        row = dict(device="labor", board={"model": "synthetic"})

        async def change(verb, **fields):
            return await self.d.dispatch(self.p, self.s, dict(action="deviceRights", verb=verb, **fields))

        for login in ("setup", "system"):
            with self.subTest(login=login):
                allow(self.d, self.p, "wled", row, terminal="workbench")
                ident, = directory.db.execute("SELECT id FROM device_permissions").fetchone()
                await self.unlock()
                inventory.reset_mock()
                with self.tab():
                    self.assertTrue(self.d.device_setup(self.p, self.s))
                    self.assertGreater(self.d.device_setup_status(self.p, self.s)["rightsSeconds"], 0)
                    self.assertEqual([g["id"] for g in (await change("list"))["grants"]], [ident])
                inventory.reset_mock()
                with device_admin.select(self.s, ""):
                    self.assertFalse(self.d.device_admin(self.p, self.s))
                    self.assertEqual(self.d.device_setup_status(self.p, self.s)["rightsSeconds"], 0)
                    with self.assertRaises(ValueError):
                        await change("list")
                    with self.assertRaises(ValueError):
                        await change("revoke", id=ident)
                    inventory.assert_not_awaited()
                    self.assertEqual(directory.db.execute("SELECT id FROM device_permissions").fetchone()[0], ident)
                if login == "setup":
                    await self.d.dispatch(self.p, self.s, dict(action="deviceSetup", verb="unlock", code=self.code))
                    self.assertNotIn("deviceAdmin", self.s)
                    self.assertGreater(self.s["deviceGrant"][2], time.monotonic() + 290)
                    self.assertLessEqual(self.s["deviceGrant"][2], time.monotonic() + 300)
                else:
                    response = await self.post("personal", action="system", project=self.p, code=self.code)
                    self.assertEqual(response.status, 200)
                    self.proof = (await response.json())["deviceAdmin"]["proof"]
                with self.tab():
                    self.assertGreater(self.d.device_setup_status(self.p, self.s)["rightsSeconds"], 0)
                    grants = (await change("list"))["grants"]
                    self.assertEqual([item["id"] for item in grants], [ident])
                    await change("revoke", id=ident)
                    await self.d.dispatch(self.p, self.s, dict(action="deviceSetup", verb="lock"))
                self.unchanged()

    async def test_ui_grant_is_personal_tab_scoped_and_independent_of_every_project_level(self):
        for level in (0, 1, 2, 3, 4):
            self.cap(level)
            self.policy = self.d.policy.view(self.p)
            self.assertNotIn("deviceAdmin", self.s)
            await self.unlock()
            self.assertNotIn("personalAccess", self.s)
            for proof, expected in (("", False), ("old", False), (self.proof, True)):
                for path in ("desk", "status"):
                    response = await self.api(path, proof=proof)
                    self.assertEqual(response.status, 200)
                    view = await response.json()
                    self.assertIs(view["deviceAdmin"]["active"], expected)
                    self.assertNotIn(self.proof, json.dumps(view))
                    if path == "desk":
                        self.assertEqual(bool((view["deviceSetup"] or {}).get("seconds")), expected)
            self.unchanged()

    async def test_rejection_never_grants_new_permissions(self):
        self.assertEqual(await self.change("13586420", code="wrong"), 403)
        for option in (dict(project="Anderes"), dict(pin="71258603"), dict(admin=True), dict(action="personalDevices")):
            args = dict(action="devices", project=self.p, pin=self.pin)
            self.assertEqual((await self.post("personal", **(args | option))).status, 403)
            self.assertNotIn("deviceAdmin", self.s)
        self.assertFalse(self.h.codes.status(self.p, self.s, self.s)["available"])
        with self.assertRaises(ValueError):
            await self.h.codes.request(self.p, {}, self.s, dict(action="devices", project=self.p, pin=self.pin))
        with patch.dict(self.s, private=True):
            self.assertEqual((await self.post("personal", action="devices", project=self.p, pin=self.pin)).status, 403)
        self.assertNotIn("deviceGrant", self.s)
        self.unchanged()

    async def test_revalidate_role_review_pin_stop_browser_and_session(self):
        await self.unlock()
        grant = self.s["deviceAdmin"]
        with self.tab():
            self.assertTrue(self.d.device_setup(self.p, self.s))
            for changes in (dict(deviceBrowser="other"), dict(private=True), dict(project="Elsewhere"),
                            dict(agent_id="new"), dict(expiry=0), dict(voice=True)):
                with patch.dict(self.s, changes):
                    self.assertFalse(self.d.device_admin(self.p, self.s))
            for obj, attr in ((self.d.policy, "stopped"), (self.front, "remote")):
                with patch.object(obj, attr, True):
                    self.assertFalse(self.d.device_admin(self.p, self.s))
            self.assertFalse(self.d.device_admin("Elsewhere", self.s))
            self.assertFalse(self.d.device_admin(self.p, dict(self.s)))
            with patch.object(time, "monotonic", return_value=grant.setup[2] + 1):
                self.assertFalse(self.d.device_admin(self.p, self.s))
            self.assertEqual(await self.change(""), 200)
            self.assertFalse(self.d.device_admin(self.p, self.s))
            self.assertEqual(await self.change(self.pin), 200)
            self.assertFalse(self.d.device_admin(self.p, self.s))
        await self.unlock()
        with self.tab():
            self.h.vault.change(self.p, self.ident, profiles.details(dict(voices.fields(), level=3, rights=[])))
            self.assertFalse(self.d.device_admin(self.p, self.s))
            self.assertFalse(self.h.codes.configured(self.p))
        self.assertEqual((await self.post("personal", action="devices", project=self.p, pin=self.pin)).status, 403)
        self.unchanged()

    async def test_prior_identity_and_inherited_tasks_do_not_acquire_a_new_access(self):
        await self.unlock()
        event = asyncio.Event()
        async def late():
            await event.wait()
            return self.d.device_admin(self.p, self.s)

        with self.tab():
            task = asyncio.create_task(late())
            with device_admin.select(self.s, ""):
                self.assertIsNone(self.d.device_admin(self.p, self.s))
            self.assertTrue(self.d.device_admin(self.p, self.s))
        event.set()
        self.assertIsNone(await task)
        old = self.proof
        await self.unlock()
        with device_admin.select(self.s, old):
            self.assertFalse(self.d.device_setup(self.p, self.s))
        with self.tab():
            knowledge.reset(self.s)
            self.assertFalse(self.d.device_setup(self.p, self.s))
        self.unchanged()

    async def test_all_browser_drivers_honor_device_caps_and_keep_automatic_and_voice_grants_separate(self):
        await self.unlock()
        self.d.wled.enabled = self.d.vacuum.enabled = self.d.cinema.enabled = True
        self.enterContext(patch.dict(os.environ, B1_CONNECT_ENABLED="true"))
        row = dict(project=self.p, device="labor", name="Tisch", room="Labor", id="light.desk", cap=4,
                   board={"model": "synthetic"}, key="switch:0", channels={"switch:0": True}, link="a"*32,
                   route="sensor", driver="synthetic", spec={}, binding="d"*64,
                   hub="esp-000102030405", remote="Receiver", button="Leiser", khz=38,
                   raw=[9000, -4500, 560, -560, 560, -1680, 560])
        covered = set()
        for kind, (_, minimum, channels) in device_rights.KINDS.items():
            if "browser" not in channels:
                continue
            with self.subTest(kind=kind):
                if kind not in {"ha", "cinema", "screen"}:
                    self.enterContext(patch.object(getattr(self.d, kind), "get", return_value=row))
                with self.assertRaises(ValueError):
                    self.d.rights.browser(self.p, self.s, kind, row)
                with self.tab():
                    permit = self.d.rights.browser(self.p, self.s, kind, row)
                    self.assertGreaterEqual(permit.check(row), minimum)
                    if kind not in {"ha", "cinema", "screen"}:
                        with self.assertRaises(ValueError):
                            permit.check(dict(row, cap=minimum-1))
                        with self.assertRaises(ValueError):
                            permit.check(dict(row, project="Anderes"))
                    with self.assertRaises(ValueError):
                        self.d.rights.automatic(self.p, kind, row)
                    with self.assertRaises(ValueError):
                        self.d.rights.voice(self.p, self.ident, kind, row, lambda: None)
                covered.add(kind)
        self.assertEqual(covered, {"ir", "wled", "shelly", "tuya", "equipment", "nodes", "vacuum", "ha", "cinema", "screen"})
        await self.end_devices()
        with self.assertRaises(ValueError):
            permit.check(row)
        self.unchanged()

    async def test_shelly_every_channel_without_persistent_grant_and_revocation_during_prepare(self):
        await self.unlock()
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(id=plug.ID, kind="shelly", via="mDNS", profiles=["Shelly"], visual="plugm")]))
        sent = []
        revoke = False
        async def simulate(service, op, **args):
            self.assertEqual(service, "shelly")
            sent.append(op)
            if op == "prepare":
                if revoke:
                    device_admin.end(self.s)
                return dict(ticket="t", values=plug.protocol.channels(plug.report(False)))
            return dict(board=dict(plug.BOARD), values=plug.protocol.channels(plug.report(op == "apply")))

        self.enterContext(patch.object(rpc, "call", simulate))
        with self.tab():
            await self.confirm(await self.desk("discovery", "save", id=plug.ID, name="Tisch", room="Labor"))
            preview = await self.desk("shelly", "pair", device=plug.ID, store=False)
            await self.confirm(preview, password="")
            self.assertEqual(sent, ["inspect"])
            rows = self.d.shelly.rows(self.p)
            self.assertEqual(len(rows), 2)
            for r in rows:
                read = await self.desk("shelly", "read", device=r["device"])
                self.assertIn("W", read["text"])
            target = rows[0]["device"]
            preview = await self.desk("shelly", "set", device=target, on=True)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertNotIn("prepare", sent)
        with self.tab():
            await self.confirm(await self.desk("shelly", "set", device=target, on=True))
            self.assertEqual(sent[-2:], ["prepare", "apply"])
            revoke = True
            with self.assertRaises(ValueError):
                await self.confirm(await self.desk("shelly", "set", device=target, on=True))
            self.assertEqual(sent[-1], "prepare")
            self.assertEqual(sent.count("apply"), 1)
        self.unchanged()

    async def test_home_manual_reading_of_sensors_overview_and_controls(self):
        await self.unlock()
        self.enterContext(patch.dict(os.environ, B1_CONNECT_ENABLED="true"))
        calls = []
        revoke = False
        config = dict(entities=["sensor.inside", "switch.plug"], url="https://synthetic.invalid")
        async def gateway(project, action, **kwargs):
            self.assertEqual(project, self.p)
            calls.append(action)
            if action == "options":
                return dict(entities=config["entities"])
            if action == "controls":
                return connections.controls(config)
            if action == "prepareLight":
                if revoke:
                    device_admin.end(self.s)
                return dict(ticket="t")
            self.assertIn(action, ("homeStatus", "light"))
            return dict(text="Simuliert")

        self.enterContext(patch.object(connections, "call", gateway))
        async def command(kind="light", **args):
            return await self.d.dispatch(self.p, self.s, dict(action="operate", kind=kind, **args))
        reading = dict(entity="sensor.inside", state="read")
        switch = dict(entity="switch.plug", state="on")
        with self.assertRaises(ValueError):
            await command(**reading)
        with self.tab():
            for data in (dict(entity="sensor.outside", state="read"), dict(reading, state="on"),
                         dict(reading, cap=1), dict(reading, auto=True)):
                with self.assertRaises(ValueError):
                    await command(**data)
            self.assertNotIn("light", calls)
            for data in (reading, dict(kind="homeStatus"), switch):
                preview = await command(**data)
                self.assertTrue(preview["sensitive"])
                self.assertIn("Simuliert", (await self.confirm(preview))["text"])
            self.assertEqual(calls.count("homeStatus"), 1)
            self.assertEqual(calls.count("light"), 2)
            revoke = True
            with self.assertRaises(ValueError):
                await self.confirm(await command(**switch))
            self.assertEqual(calls[-1], "prepareLight")
        self.unchanged()

    async def test_adapter_manual_cached_catalog_preverified_sensor_and_no_lease(self):
        await self.unlock()
        a = self.d.adapters
        dev = sensors.DEV
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(id=dev, kind="unknown", via="mDNS")]))
        path = Path(self.temp.name) / "reader.json"
        rpc.save(path, dict(at=time.monotonic(), targets={dev: sensors.target()}))
        reader = sensors.reader.Reader(path)
        contacted = self.enterContext(patch.object(sensors.reader, "get", AsyncMock(return_value=sensors.LIVE)))
        async def gateway(service, op, **args):
            self.assertEqual(service, "sensor")
            return await reader.request(op, args)
        a.call = gateway
        c, v = sensors.c, sensors.v
        doc = v.describe(sensors.DOC)
        plan = v.fallback(doc)
        family = c.digest(doc["family"])
        with a.db:
            a.db.execute("INSERT INTO adapter_docs VALUES(?,?,?)", (self.p, family, c.dump(doc)))
            a.db.execute("INSERT INTO adapter_library VALUES(?,?,?,?,?,?,?,?)",
                         (self.p, family, 1, c.digest(plan), c.dump(plan), "test", 37, int(time.time())))
        args = dict(device=dev, digest=c.digest(plan), monitor=False)
        with self.tab():
            await a.manual_catalog(self.p, self.s)
            self.assertFalse(a.state(self.p, setup=self.s)["devices"])
            await self.confirm(await self.desk("discovery", "save", id=dev, name="Wetter", room="Labor"))
            view = await (await self.api("desk?discovery=1")).json()
            item, = view["adapters"]["devices"]
            self.assertEqual(item["current"], c.digest(plan))
            self.assertTrue(view["adapters"]["manual"])
            for fields in (dict(monitor=True), dict(permanent=True), dict(digest="0"*64)):
                with self.assertRaises(ValueError):
                    await self.desk("adapter", "trial", **(args | fields))
            preview = await self.desk("adapter", "trial", **args)
            contacted.assert_not_awaited()
            self.assertTrue(preview["sensitive"])
            result = await self.confirm(preview)
            self.assertIn("20", result["text"])
            contacted.assert_awaited_once()
            self.assertFalse(a.notes or a.inflight or a.leases or a.background_rows())
            with self.assertRaises(ValueError):
                await self.desk("adapter", "trial", **args)
        with self.assertRaises(ValueError):
            await self.desk("adapter", "trial", **args)
        self.unchanged()

    async def test_wled_inspect_actuate_and_protect_brightness(self):
        await self.unlock()
        sim = light.Controller()
        self.d.wled.enabled = True
        self.d.wled.call = AsyncMock(side_effect=sim.call)
        self.enterContext(patch.object(light.gateway, "exchange", sim.exchange))
        with self.tab():
            await self.confirm(await self.desk("wled", "pair", **light.PAIR, cap=3, maximum=35))
            self.assertIn("ist", (await self.desk("wled", "view", device="ecke"))["text"])
            value = dict(op="solid", color="rot", brightness=30)
            with self.assertRaises(ValueError):
                await self.desk("wled", "command", device="ecke", command=dict(value, brightness=60))
            with self.assertRaises(ValueError):
                await self.desk("wled", "timer", device="ecke", minutes=5)
            self.assertFalse(sim.writes)
            await self.desk("wled", "command", device="ecke", command=value)
            self.assertTrue(sim.writes)
        self.unchanged()

    async def test_vacuum_map_and_simulation_do_not_start_a_cleaning_job(self):
        await self.unlock()
        sim = robot.Sim()
        self.d.vacuum.enabled = True
        self.d.vacuum.call = AsyncMock(side_effect=sim.call)
        with self.tab():
            preview = await self.desk("vacuum", "pair", device=robot.DEV, cap=2)
            self.assertIn("Für KI und Automatik gilt hier höchstens Stufe 0", preview["preview"])
            self.assertIn("bis Stufe 2 von Hand", preview["preview"])
            await self.confirm(preview)
            data = await self.d.vacuum.request(self.p, self.s, dict(verb="view", device=robot.DEV))
            self.assertEqual(data["battery"], 90)
            self.assertFalse(data["control"] or data["canArm"])
            args = dict(device=robot.DEV, command={"action": "start"})
            await self.desk("vacuum", "simulate", **args)
            with self.assertRaises(ValueError):
                await self.desk("vacuum", "command", **args)
            await self.confirm(await self.desk("vacuum", "limit", device=robot.DEV, cap=3))
            preview = await self.desk("vacuum", "command", **args)
            self.assertTrue(preview["sensitive"])
            self.assertFalse(sim.sent)
            device_admin.end(self.s)
            with self.assertRaises(ValueError):
                await self.confirm(preview)
            self.assertFalse(sim.sent)
        self.unchanged()

    async def test_vacuum_automatic_notice_always_needs_its_own_browser_permission(self):
        self.cap(4)
        self.policy = self.d.policy.view(self.p)
        vac, dev, sim = self.d.vacuum, robot.DEV, robot.Sim()
        vac.enabled, vac.call = True, AsyncMock(side_effect=sim.call)
        self.d.automation = True
        await self.unlock()
        with self.tab():
            await self.confirm(await self.desk("vacuum", "pair", device=dev, cap=3))
            await self.confirm(await self.desk("vacuum", "relay", device=dev, enabled=True))
        row = vac.get(self.p, dev)
        self.assertTrue(row["relay"])
        sim.feed.ingest(robot.v.STATUS, b"error")

        async def verify(visible, proof=None, *, locked=False):
            await vac.tick(vac.get(self.p, dev))
            state = await (await self.api("status", proof=proof)).json()
            notices = state.get("vacuumFaults", [])
            self.assertEqual(len(notices), int(visible))
            self.assertEqual(state["deviceAdmin"]["active"], proof is None)
            self.assertEqual(self.h.browser_mode(self.sid)[0], "locked" if locked else "verified")
            checked = await (await self.api("status?vacuum=notices", proof=proof)).json()
            self.assertEqual(checked, [] if locked else notices)
            if visible:
                self.assertEqual(notices[0]["kind"], "robot")
                self.assertTrue(notices[0]["speak"])

        with patch.object(self.d.life, "quiet", return_value=False):
            # Simulate the independent speech mode without opening any input.
            with patch.object(self.h, "state", return_value="verified"):
                await verify(False, proof="")
                await verify(False)
                allow(self.d, self.p, "vacuum", row, session=self.s)
                await verify(True)
                await verify(True, proof="")
            await verify(True, locked=True)
            self.d.rights.forget(self.p, "vacuum", row)
            with patch.object(self.h, "state", return_value="verified"):
                await verify(False)
            with self.tab():
                self.assertTrue(self.d.rights.allowed(self.p, self.s, "vacuum", row))
        self.assertFalse(sim.sent)
        self.unchanged()

    async def test_vacuum_volume_admin_at_zero_acknowledgement_and_no_automation(self):
        await self.unlock()
        vac, dev, sim = self.d.vacuum, robot.DEV, robot.Sim()
        vac.enabled, vac.call = True, AsyncMock(side_effect=sim.call)
        path = robot.v.COMMANDS["volume"]
        sim.feed.ingest(path + "/$settable", b"true", True)
        sim.feed.ingest(path, b"57")
        args = dict(device=dev, command=dict(action="volume", arg=0))
        with self.tab():
            await self.confirm(await self.desk("vacuum", "pair", device=dev, cap=2))
            with self.assertRaises(ValueError):
                await self.desk("vacuum", "command", **args)
            await self.confirm(await self.desk("vacuum", "limit", device=dev, cap=4))
            state = await vac.request(self.p, self.s, dict(verb="view", device=dev))
            self.assertTrue(state["control"])
            self.assertEqual(state["level"], 4)
            self.assertFalse(state["canArm"] or state["audio"]["canSchedule"] or state["audio"]["canConfigure"])
            self.assertFalse(state["survey"]["canTrack"])
            self.assertTrue({"volumeBasis", "volumeChanges", "seq", "connection"}.isdisjoint(state))
            with self.assertRaises(ValueError):
                await self.desk("vacuum", "quiet", device=dev, enabled=True, start=1320, end=420)
            with self.assertRaises(ValueError):
                await self.desk("vacuum", "relay", device=dev, enabled=True)
            draft = await self.desk("vacuum", "command", **args)
            self.assertIn("57 % → 0 %", draft["preview"])
            self.assertFalse(sim.sent)
            await self.confirm(draft)
        self.assertNotIn("previousVolume", vac.get(self.p, dev))
        sim.feed.ingest(path, b"0")
        await vac.tick(vac.get(self.p, dev))
        row = vac.get(self.p, dev)
        self.assertEqual(row["previousVolume"], 57)
        self.assertFalse(row.get("quiet") or row.get("relay") or vac.jobs or sim.g.leases)
        with self.tab():
            draft = await self.desk("vacuum", "command", device=dev, command=dict(action="restore"))
            self.assertIn("0 % → 57 %", draft["preview"])
            await self.confirm(draft)
        sim.feed.ingest(path, b"57")
        await vac.tick(vac.get(self.p, dev))
        self.assertFalse(vac.audio.pending)
        with self.tab():
            draft = await self.desk("vacuum", "command", **args)
            device_admin.end(self.s)
            with self.assertRaises(ValueError):
                await self.confirm(draft)
        self.assertEqual(sim.sent, [("valetudo/" + dev + "/" + path + "/set", x) for x in ("0", "57")])
        self.unchanged()

    async def test_cinema_registered_target_not_hidden_by_ai_limits(self):
        await self.unlock()
        media = self.d.cinema
        media.enabled = True
        target = dict(id="labor", type="samsung", name="Labor", room="Test", binding="b"*64,
                      actions=["mute", "pair", "probe"])
        async def gateway(a, op, **args):
            self.assertEqual(op, "state")
            return dict(targets=[target.copy()])
        self.enterContext(patch.object(media, "_rpc", gateway))
        self.assertEqual((await self.api("cinema", proof="", op="state")).status, 403)
        view = await self.api("cinema", op="state")
        self.assertEqual(view.status, 200)
        rows = (await view.json())["targets"]
        self.assertEqual([r["id"] for r in rows], ["browser", "labor"])
        self.assertEqual(rows[1]["actions"], ["mute"])
        self.assertNotIn("binding", rows[1])
        with self.tab():
            a = media.access(self.s)
            b = media.access(self.s, self.ident, self.h.serial)
            self.assertIsNone(b.admin)
            self.assertRaises(ValueError, a.check, lights=True)
            self.assertRaises(ValueError, b.check)
        await self.end_devices()
        self.assertRaises(ValueError, a.check)
        self.unchanged()

    async def test_camera_manual_ticket_requires_explicit_arm_and_allowlist(self):
        await self.unlock()
        self.front.rooms.enabled = True
        device = dict(id="labor", room="Labor", allow=["video","ptz","detect","follow"])
        self.enterContext(patch.object(cameras, "request", AsyncMock(return_value=[device])))
        body = dict(action="ticket", id="labor", cap=2, flags=["video", "ptz"])
        self.assertEqual((await self.api("rooms", **body)).status, 403)
        self.assertEqual((await self.api("rooms", action="arm", code=self.code)).status, 200)
        for invalid in (dict(cap=1), dict(flags=["listen"]), dict(flags=["video","detect"]),
                        dict(flags=["video","detect","ptz","follow"], cap=4)):
            self.assertEqual((await self.api("rooms", **(body | invalid))).status, 403)
        result = await self.api("rooms", **body)
        self.assertEqual(result.status, 200)
        ticket = (await result.json())["ticket"]
        grant = self.front.rooms.take(self.sid, ticket)
        self.front.rooms.validate(grant)
        await self.end_devices()
        self.assertRaises(ValueError, self.front.rooms.validate, grant)
        self.assertFalse(self.front.rooms.live)
        self.unchanged()

    async def test_wled_directory_room_keeps_manual_group_available_after_ai_change(self):
        sim = light.Controller()
        self.d.wled.enabled = True
        self.d.wled.call = AsyncMock(side_effect=sim.call)
        self.enterContext(patch.object(light.gateway, "exchange", sim.exchange))
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(id=sensors.DEV, kind="unknown", via="mDNS")]))
        self.cap(4)
        await self.unlock()
        with self.tab():
            await self.confirm(await self.desk("discovery", "save", id=sensors.DEV, name="Wetter", room="Labor"))
            await self.confirm(await self.desk("wled", "pair", device="ecke", name="leuchte labor", cap=3))
            member, = self.d.house.state(self.p, setup=self.s)["setup"]["lights"]
            self.assertEqual(member["room"], "Labor")
            steps = [dict(id=member["id"], command=dict(op="solid", brightness=20))]
            await self.confirm(await self.desk("house", "scene", name="lesen", members=steps))
        self.cap(0)
        self.policy = self.d.policy.view(self.p)
        await self.unlock()
        self.assertEqual(self.d.house.state(self.p, setup=self.s), {"level": 0})
        with self.tab():
            house = self.d.house.state(self.p, setup=self.s)
            self.assertEqual(house["level"], 0)
            self.assertEqual(house["setup"]["playable"], ["lesen"])
            self.assertEqual(self.d.wled.state(self.p, setup=self.s)["groups"], ["lesen"])
            self.assertFalse(sim.writes)
            await self.desk("house", "play", name="lesen")
            self.assertTrue(sim.writes)
            self.assertFalse(self.d.house.auto(self.p))
        with self.assertRaises(ValueError):
            await self.desk("house", "play", name="lesen")
        self.unchanged()

    async def test_tuya_admin_rule_tracks_the_verified_route_and_manual_channel(self):
        await self.unlock()
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(), status="ready", items=[]))
        gateway = smart.gateway.Gateway({})
        hints = {smart.ID: dict(smart.LAMP, profile="observe")}
        writes = []
        raw = {"20": False, "22": 200}

        async def route(service, op, **args):
            self.assertEqual(service, "tuya")
            return await gateway.request(op, args)

        async def sdk(row, password, data, account):
            self.assertTrue(password == smart.KEY)
            if data:
                raw.update(data)
                writes.append(data)
            return smart.protocol.project(row, raw)

        def rule():
            rows = self.d.discovery.state(self.p, setup=self.s)["devices"]
            return next(row["rule"] for row in rows if row["id"] == smart.ID)

        self.enterContext(patch.object(smart.transports, "execute", sdk))
        self.enterContext(patch.object(rpc, "call", route))
        self.enterContext(patch.object(smart.gateway, "announcements", lambda: hints))
        with self.tab():
            await self.d.tuya.refresh()
            await self.confirm(await self.desk("discovery", "save", id=smart.ID, name="Leuchte", room="Labor"))
            self.assertEqual(rule(), "Kanäle einrichten")
            preview = await self.desk("tuya", "pair", device=smart.ID, profile="light")
            await self.confirm(preview, password=smart.KEY, identity=smart.LAMP["id"])
            self.assertEqual(rule(), "Als Admin bedienen")
            channel, = self.d.tuya.rows(self.p)
            draft = await self.desk("tuya", "dim", device=channel["device"], brightness=39)
            self.assertFalse(writes)
            await self.confirm(draft)
            self.assertEqual(writes, [{"20": True, "22": 390}])
            hints[smart.ID] = dict(hints[smart.ID], ip="192.168.10.90")
            await self.d.tuya.refresh()
            self.assertIn("Zuordnung", rule())
            with self.assertRaises(ValueError):
                await self.desk("tuya", "read", device=channel["device"])
        self.assertEqual(len(writes), 1)
        self.unchanged()

    async def test_admin_playback_uses_regular_rights_first_when_available(self):
        media = self.d.cinema
        media.enabled = True
        target = dict(id="labor", type="samsung", name="Labor", room="Test", binding="b"*64,
                      actions=["mute"])
        browser = dict(id="browser", type="browser", name="Browser")
        await self.unlock()
        with self.tab():
            for row in (target, browser):
                temporary, permit = media.playback_access(media.access(self.s), row)
                self.assertIsNotNone(temporary.admin)
                temporary.check()
                if row is target:
                    self.assertIsNotNone(permit.admin)
                    permit.check(row, 2)
        await self.end_devices()
        with self.assertRaises(ValueError):
            temporary.check()
        self.cap(3)
        self.policy = self.d.policy.view(self.p)
        await self.unlock()
        with self.tab():
            regular, _ = media.playback_access(media.access(self.s), browser)
            self.assertIsNone(regular.admin)
            admin, permit = media.playback_access(media.access(self.s), target)
            self.assertIsNotNone(admin.admin)
            allow(self.d, self.p, "cinema", target, session=self.s)
            ordinary, saved = media.playback_access(media.access(self.s), target)
            self.assertIsNone(ordinary.admin)
            self.assertIsNone(saved.admin)
        await self.end_devices()
        regular.check()
        ordinary.check()
        saved.check(target, 2)
        with self.assertRaises(ValueError):
            permit.check(target, 2)
        self.d.rights.forget(self.p, "cinema", target)
        with self.assertRaises(ValueError):
            saved.check(target, 2)
        self.unchanged()

    async def test_manual_video_never_substitutes_for_camera_analysis_policy(self):
        self.cap(1)
        tools = self.d.policy.view(self.p)["tools"]
        self.front.rooms.enabled = True
        item = dict(id="labor", room="Labor", allow=["video"])
        self.enterContext(patch.object(cameras, "request", AsyncMock(return_value=[item])))
        self.enterContext(patch.object(cameras.vision, "enabled", return_value=True))
        for camera, vision in ((0, 1), (1, 0), (1, 1)):
            self.d.set_policy(self.p, 1, tools | dict(cameras=camera, vision=vision))
            self.policy = self.d.policy.view(self.p)
            await self.unlock()
            self.assertEqual((await self.api("rooms", action="arm", code=self.code)).status, 200)
            result = await self.api("rooms", action="ticket", id="labor", cap=1, flags=["video"])
            self.assertEqual(result.status, 200)
            grant = self.front.rooms.take(self.sid, (await result.json())["ticket"])
            self.front.rooms.validate(grant)
            # A busy analyzer lets the allowed case reach the policy boundary
            # without creating a worker, accessing a camera or running inference.
            stream = SimpleNamespace(hub=self.front.rooms, grant=grant, frame=(time.monotonic(), b""),
                                     check=lambda _: self.front.rooms.validate(grant),
                                     analysis=SimpleNamespace(done=lambda: False))
            if camera and vision:
                await cameras.Stream.inspect(stream, "Prüfbild")
            else:
                with self.assertRaises(ValueError):
                    await cameras.Stream.inspect(stream, "Prüfbild")
            await self.end_devices()
            self.unchanged()

    async def test_survey_manual_controls_available_without_starting_recurring_measurement(self):
        sim = robot.Sim()
        v = self.d.vacuum
        v.enabled = True
        v.call = AsyncMock(side_effect=sim.call)
        for level in (0, 1, 2):
            self.cap(level)
            self.policy = self.d.policy.view(self.p)
            await self.unlock()
            with self.tab():
                if not level:
                    await self.confirm(await self.desk("vacuum", "pair", device=robot.DEV, cap=3))
                data = await v.request(self.p, self.s, dict(verb="view", device=robot.DEV))
                self.assertEqual(data["level"], 3)
                self.assertEqual(data["survey"]["level"], 3)
                self.assertEqual(data["survey"]["canTrack"], level >= 2)
                if level < 2:
                    with self.assertRaises(ValueError):
                        v.survey.check(self.p, self.s, v.get(self.p, robot.DEV), 2, "start")
                    self.assertFalse(v.survey.active)
                self.assertFalse(sim.sent)
            self.unchanged()

    async def test_admin_esp_output_needs_confirmation_and_stops_on_revocation(self):
        import test_jarvis65 as esp

        self.cap(4)
        h = self.d.nodes
        fixture = SimpleNamespace(h=h, rows={}, calls=[], version="a"*32, assertEqual=self.assertEqual)
        fixture.device = lambda: h.get(self.p, esp.DEV)
        fixture.drain = lambda: esp.Devices.drain(fixture)
        fixture.feed = lambda n: esp.Devices.feed(fixture, n)

        async def save(verb, **args):
            return await self.confirm(await self.desk("nodes", verb, **args))

        fixture.save = save
        h.call = lambda service, op, **args: esp.Devices.transport(fixture, service, op, **args)
        await esp.Devices.install(fixture)
        await fixture.drain()
        self.cap(0)
        self.policy = self.d.policy.view(self.p)
        await fixture.drain()
        fixture.calls.clear()
        await self.unlock()
        with self.tab():
            if fixture.device()["state"] == "Pausiert":
                await save("resume", device=esp.DEV)
            await fixture.feed(3)
            await fixture.feed(4)
            self.assertEqual(fixture.device()["state"], "Bereit")
            row, = h.state(self.p, setup=self.s)["devices"]
            self.assertTrue(row["control"] and row["canSimulate"])
            self.assertFalse(row["firmwareLevel"])
            await self.desk("nodes", "simulate", device=esp.DEV, rule=esp.RULE)
            with self.assertRaises(ValueError):
                await self.desk("nodes", "rule", device=esp.DEV, rule=esp.RULE)
            self.assertFalse(row["canRecover"])
            firmware = await self.desk("nodes", "build", device=esp.DEV)
            self.assertTrue(firmware["sensitive"])
            self.assertNotIn("build", [op for op, _ in fixture.calls])
            fixture.version = "b" * 32
            await self.confirm(firmware)
            await fixture.drain()
            self.assertIn(fixture.version, [m["version"] for m in h.releases(fixture.device())])
            self.assertNotIn("flash", [op for op, _ in fixture.calls])
            preview = await self.desk("nodes", "set", **esp.TARGET)
            self.assertTrue(preview["sensitive"])
            self.assertNotIn("set", [op for op, _ in fixture.calls])
            await self.confirm(preview)
        await h.tick()
        op, message = fixture.calls[-1]
        self.assertEqual(op, "set")
        self.assertEqual(message["levels"], dict(led=30, fan=0, signal=0))
        await self.end_devices()
        await h.tick()
        await fixture.drain()
        self.assertFalse(h.lease)
        self.assertEqual(fixture.calls[-1][0], "stop")
        self.assertEqual([op for op, _ in fixture.calls].count("set"), 1)
        self.unchanged()

    async def test_typed_admin_login_still_requires_explicit_device_route(self):
        self.cap(4)
        self.policy = self.d.policy.view(self.p)
        self.assertTrue((await self.unlock("personalDevices"))["unlocked"])
        self.assertFalse(self.d.device_admin(self.p, self.s))
        self.assertNotIn("/api/chat", device_admin.ROUTES)
        self.assertNotIn("/api/voice-command", device_admin.ROUTES)
        self.assertNotIn("/api/terminal", device_admin.ROUTES)
        with self.tab():
            self.assertTrue(self.d.device_setup(self.p, self.s))
        await self.post("personal", action="lock")
        self.assertNotIn("personalAccess", self.s)
        self.assertNotIn("deviceGrant", self.s)
        self.unchanged()
