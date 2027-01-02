"""Confirmed local configuration never doubles as a tool or speech permission."""

import json
import secrets
import ssl
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_adapters as adapters
import test_discovery as directory
import test_jarvis55 as base
import test_jarvis65 as nodes
import test_location as location
import test_valetudo as vac
import test_wled as light
from device_grants import allow

P = base.P


class DeviceSetup(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.s["expiry"] = time.monotonic() + 900
        self.f.session_valid = lambda s: s["expiry"] > time.monotonic()
        self.d.discovery.path = self.root / "directory.json"
        self.d.nodes.enabled = self.d.vacuum.enabled = self.d.wled.enabled = True
        self.light = light.Controller()
        self.d.wled.call = AsyncMock(side_effect=self.light.call)
        self.enterContext(patch.object(light.gateway, "exchange", self.light.exchange))
        self.vacuum = vac.Sim()
        self.d.vacuum.call = AsyncMock(side_effect=self.vacuum.call)
        self.d.nodes.call = AsyncMock(side_effect=AssertionError("unexpected device call"))
        self.d.adapters.call = AsyncMock(side_effect=AssertionError("unexpected sensor call"))
        for owner in (self.d.nodes, self.d.vacuum, self.d.wled):
            self.addAsyncCleanup(owner.shutdown)
        self.grant(4, wled=0, home=0, nodes=0, vacuum=0, adapters=0, firmware=0)

    async def req(self, action, verb, **value):
        return await self.d.dispatch(P, self.s, dict(action=action, verb=verb, value=value))

    async def setup_mode(self, verb="unlock", code="owner", session=None):
        return await self.d.dispatch(P, self.s if session is None else session,
                                     dict(action="deviceSetup", verb=verb, code=code))

    async def test_only_real_owner_session_can_unlock(self):
        with self.assertRaises(ValueError):
            await self.setup_mode(code="wrong")
        self.assertNotIn("deviceGrant", self.s)
        for obj, field, value in ((self.f, "remote", True), (self.d.policy, "stopped", True),
                                  (self.d.policy, "maximum", 3)):
            with patch.object(obj, field, value), self.assertRaises(ValueError):
                await self.setup_mode()
        for change in (dict(private=True), dict(project="Andere"), dict(voice=lambda: None), dict(expiry=0)):
            with patch.dict(self.s, change), self.assertRaises(ValueError):
                await self.setup_mode()
        with patch.dict(self.f.sessions, device=self.s), self.assertRaises(ValueError):
            await self.setup_mode()
        with self.assertRaises(ValueError):
            await self.setup_mode(session=dict(self.s))
        self.assertGreater((await self.setup_mode())["seconds"], 295)
        self.assertFalse(self.d.device_setup(P, dict(self.s)))
        self.assertFalse(self.d.device_setup("Andere", self.s))
        self.assertTrue(self.d.device_setup(P, self.s))
        self.grant(3)
        self.assertNotIn("deviceGrant", self.s)
        with self.assertRaises(ValueError):
            await self.setup_mode()

    async def test_lights_and_vacuum_configured_without_control(self):
        before = self.d.policy.view(P)
        for action, values in (("vacuum", dict(device=vac.DEV)), ("wled", light.PAIR)):
            with self.assertRaises(ValueError):
                await self.req(action, "pair", cap=3, **values)
        self.d.wled.call.assert_not_awaited()
        self.d.vacuum.call.assert_not_awaited()
        await self.setup_mode()
        for action, values in (("vacuum", dict(device=vac.DEV)), ("wled", light.PAIR)):
            service = getattr(self.d, action)
            pre = await self.req(action, "pair", cap=3, **values)
            self.assertIn("höchstens Stufe 0", pre["preview"])
            with self.assertRaises(ValueError):
                await self.confirm(pre, "wrong")
            self.assertFalse(service.rows(P))
            await self.confirm(await self.req(action, "pair", cap=3, **values))
            state = service.state(P, setup=self.s)
            self.assertTrue(state["setup"])
            row, = state["devices"]
            self.assertEqual((row["cap"], row["level"], state["level"]), (3, 0, 0))
            with self.assertRaises(ValueError):
                await self.req(action, "limit", cap=5, **values)
        self.assertFalse(self.d.vacuum.state(P)["devices"])
        for action, verb, value in (
            ("wled", "capture", dict(device="ecke", name="Licht")),
            ("wled", "command", dict(device="ecke", command=dict(op="solid", color="rot"))),
            ("wled", "schedule", dict(device="ecke", name="Licht", minutes=3)),
            ("vacuum", "command", dict(device=vac.DEV, command=vac.ROOM)),
            ("vacuum", "rule", dict(device=vac.DEV, command=vac.ROOM, schedule=vac.WINDOW)),
        ):
            with self.assertRaises(ValueError, msg=verb):
                await self.req(action, verb, **value)
        self.assertFalse(self.light.writes)
        self.assertFalse(self.vacuum.sent)
        self.assertEqual(self.d.policy.view(P), before)
        self.assertFalse(self.d.vacuum.arms)
        self.assertFalse(self.d.wled.pending)

    async def test_valetudo_from_lan_needs_a_choice_and_fresh_mqtt_at_both_steps(self):
        self.d.discovery.enabled = True
        await self.d.discovery.exclusions()
        self.d.vacuum.call.reset_mock()
        one, two = (directory.item("valetudo", n) | {"profiles": ["Eureka E20 Evo Plus"]}
                    for n in ("one", "two"))
        directory.announce(self.d.discovery, one, two)
        params = dict(source=two["id"], device=vac.DEV)
        before = self.d.policy.view(P)
        with self.assertRaises(ValueError):
            await self.req("vacuum", "checkPair", **params)
        self.d.vacuum.call.assert_not_awaited()
        await self.setup_mode()
        answer = await self.req("vacuum", "checkPair", **params)
        self.assertIn("Frische MQTT-Meldung", answer["text"])
        self.assertEqual(set(answer), {"text"})
        self.assertFalse(self.d.vacuum.rows())
        with self.assertRaises(ValueError):
            await self.req("vacuum", "pair", cap=3, **params)
        pre = await self.req("vacuum", "pair", cap=2, **params)
        self.assertIn(two["id"][:8], pre["preview"])
        self.assertNotIn(one["id"][:8], pre["preview"])
        self.vacuum.feed.reset()
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.vacuum.ready()
        pre = await self.req("vacuum", "pair", cap=2, **params)
        self.vacuum.feed.reset()
        self.vacuum.ready()
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.req("vacuum", "pair", cap=2, **params)
        directory.announce(self.d.discovery, one)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.d.vacuum.rows())
        directory.announce(self.d.discovery, one, two)
        await self.confirm(await self.req("vacuum", "pair", cap=2, **params))
        row, = self.d.vacuum.rows()
        self.assertEqual((row["source"], row["cap"]), (two["id"], 2))
        self.assertEqual(self.d.policy.view(P), before)
        self.assertFalse(self.vacuum.sent)
        self.assertFalse(self.d.vacuum.arms)
        self.assertFalse(self.d.rights.allowed(P, self.s, "vacuum", row))
        self.grant(4, nodes=4, home=4, vacuum=4)
        other = self.d.discovery.state("Anders")["devices"]
        self.assertNotIn(two["id"], {r["id"] for r in other})

    async def test_valetudo_discovery_rechecks_local_setup_and_project_before_binding(self):
        self.d.discovery.enabled = True
        await self.d.discovery.exclusions()
        item = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(self.d.discovery, item)
        params = dict(device=vac.DEV, source=item["id"], cap=2)
        await self.setup_mode()
        pre = await self.req("vacuum", "pair", **params)
        await self.setup_mode("lock")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.setup_mode()
        pre = await self.req("vacuum", "pair", **params)
        self.s["deviceGrant"] = (*self.s["deviceGrant"][:2], time.monotonic() - 1)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.setup_mode()
        pre = await self.req("vacuum", "pair", **params)
        self.s["project"] = "Anders"
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.d.vacuum.rows())
        self.assertFalse(self.vacuum.sent)

    async def test_mqtt_registration_sends_password_only_after_owner_confirmation(self):
        self.d.discovery.enabled = True
        await self.d.discovery.exclusions()
        robot = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(self.d.discovery, robot)
        password = secrets.token_hex(32)
        params = dict(source=robot["id"], device="unten", digest=vac.v.digest(password.encode()))
        registrations = []

        async def service(kind, op, **args):
            self.assertEqual(kind, "vacuum")
            if op == "setup":
                return dict(host="192.168.65.2", port=8884, ca=ssl.DER_cert_to_PEM_cert(bytes(256)))
            self.assertEqual(op, "register")
            self.assertTrue(secrets.compare_digest(args["robot"], password))
            self.assertEqual(args["scope"], vac.v.digest(["valetudo", P]))
            self.assertEqual(args["source"], robot["id"])
            self.assertTrue(0 < args["until"] - time.monotonic() <= 4)
            registrations.append(args["device"])
            return {"added": True}

        self.d.vacuum.call = service
        with self.assertRaises(ValueError):
            await self.req("vacuum", "register", **params)
        with self.assertRaises(ValueError):
            await self.req("vacuum", "setup", source=robot["id"])
        await self.setup_mode()
        info = await self.req("vacuum", "setup", source=robot["id"])
        self.assertEqual(set(info), {"ca", "port", "host"})
        with self.assertRaises(ValueError):
            await self.req("vacuum", "register", **params, robot=password)
        for variant in ("cancel", "wrong", "changed", "expired", "lost", "ok"):
            pre = await self.req("vacuum", "register", **params)
            self.assertNotIn(password, json.dumps(pre))
            self.assertNotIn(password, repr(self.s["deskPending"]))
            if variant == "cancel":
                await self.d.dispatch(P, self.s, dict(action="discard"))
            if variant == "expired":
                self.s["deskPending"][4]["deadline"] = time.monotonic() - 1
            if variant == "lost":
                directory.announce(self.d.discovery)
            data = dict(action="confirm", token=pre["token"],
                        code="wrong" if variant == "wrong" else "owner",
                        robot=secrets.token_hex(32) if variant == "changed" else password)
            if variant == "ok":
                result = await self.d.dispatch(P, self.s, data)
                self.assertEqual(set(result), {"text"})
                self.assertNotIn(password, result["text"])
                with self.assertRaises(ValueError):
                    await self.d.dispatch(P, self.s, data)
            else:
                with self.assertRaises(ValueError):
                    await self.d.dispatch(P, self.s, data)
                self.assertFalse(registrations)
            directory.announce(self.d.discovery, robot)
        self.assertEqual(registrations, ["unten"])
        self.assertFalse(self.d.vacuum.rows() or self.d.vacuum.jobs or self.d.vacuum.arms)

    async def test_registration_reply_does_not_restore_revoked_setup(self):
        self.d.discovery.enabled = True
        await self.d.discovery.exclusions()
        robot = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(self.d.discovery, robot)
        await self.setup_mode()
        password = secrets.token_hex(32)
        pre = await self.req("vacuum", "register", source=robot["id"],
                             device="oben", digest=vac.v.digest(password.encode()))

        async def late(*args, **kwargs):
            self.s.pop("deviceGrant", None)
            return {"added": True}

        self.d.vacuum.call = late
        with self.assertRaises(ValueError):
            await self.d.dispatch(P, self.s, dict(action="confirm", token=pre["token"],
                                                 code="owner", robot=password))
        self.assertFalse(self.d.vacuum.rows() or self.d.vacuum.jobs or self.d.vacuum.arms)
        self.assertFalse(self.s.get("deviceGrant"))

    async def test_mqtt_project_reservation_and_setup_revocation(self):
        self.d.discovery.enabled = True
        self.grant(4, vacuum=4, nodes=4, home=4)
        robot = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(self.d.discovery, robot)
        account = self.vacuum.g.accounts[vac.DEV]
        account.update(scope=vac.v.digest(["valetudo", "Anders"]), source=robot["id"])
        await self.d.discovery.robots()
        self.assertFalse(any(row["kind"] in ("vacuum", "valetudo") for row in self.d.discovery.state(P)["devices"]))
        self.d.discovery.reservations = None
        self.grant(4, vacuum=0, home=0, nodes=0)
        await self.setup_mode()
        # A previously confirmed foreign reservation is hidden even before
        # the first live RPC. The next test covers a fresh, empty cache.
        self.assertEqual(self.d.discovery.state(P, setup=self.s)["devices"], [])
        await self.d.discovery.exclusions()
        self.assertEqual(self.d.discovery.state(P, setup=self.s)["devices"], [])
        self.grant(4, vacuum=4, nodes=4, home=4)
        with self.assertRaises(ValueError):
            await self.req("vacuum", "pair", device=vac.DEV, cap=2)
        await self.setup_mode()
        with self.assertRaises(ValueError):
            await self.req("vacuum", "checkPair", source=robot["id"], device=vac.DEV)

        account.update(scope=vac.v.digest(["valetudo", P]))
        await self.d.discovery.robots()
        with self.assertRaises(ValueError):
            await self.req("vacuum", "pair", device=vac.DEV, cap=3)

        async def revoke(*args, **kwargs):
            self.s.pop("deviceGrant", None)
            return dict(host="192.168.65.2", port=8884, ca=ssl.DER_cert_to_PEM_cert(bytes(256)))

        self.d.vacuum.call = revoke
        with self.assertRaises(ValueError):
            await self.req("vacuum", "setup", source=robot["id"])
        self.assertFalse(self.d.vacuum.rows())

    async def test_mqtt_exclusions_recover_without_telemetry_at_zero(self):
        d = self.d.discovery
        d.enabled = True
        robot = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(d, robot)
        await self.setup_mode()
        call = self.d.vacuum.call = AsyncMock(side_effect=[ValueError(), {"reservations": {}}])
        with self.assertRaises(ValueError):
            await d.exclusions()
        state = d.state(P, setup=self.s)
        self.assertEqual(state["vacuumStatus"], "unavailable")
        self.assertFalse(state["devices"][0]["editable"])
        await d.exclusions()
        state = d.state(P, setup=self.s)
        self.assertEqual(state["vacuumStatus"], "setup")
        self.assertTrue(state["devices"][0]["editable"])
        self.assertEqual([x.args for x in call.await_args_list], [("vacuum", "reservations")] * 2)

    async def test_project_limit_marks_hidden_mqtt_choices_even_with_fresh_global_projection(self):
        d = self.d.discovery
        d.enabled = True
        robot = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(d, robot)
        for limit in (0, 1, 2):
            with self.subTest(limit=limit):
                self.grant(4, vacuum=limit, nodes=4, home=4)
                await self.setup_mode()
                # Discovery may have obtained fresh MQTT data for a different
                # active project. What is rendered depends on this project.
                await d.robots()
                state = d.state(P, setup=self.s)
                self.assertEqual(state["vacuumStatus"], "setup" if limit < 2 else "ready")
                choices = [r for r in state["devices"] if r["kind"] == "vacuum"]
                self.assertEqual(len(choices), int(limit >= 2))
                result = await self.req("vacuum", "checkPair", source=robot["id"], device=vac.DEV)
                self.assertIn("Frische", result["text"])
                self.assertFalse(self.d.vacuum.rows() or self.vacuum.sent)

    async def test_unbound_mqtt_exclusion_survives_restart_without_adapter(self):
        d = self.d.discovery
        d.enabled = True
        robot = directory.item("valetudo") | {"profiles": ["Valetudo"]}
        directory.announce(d, robot)
        await self.setup_mode()
        await d.exclusions()
        scope = vac.v.digest(["valetudo", "Anders"])
        with d.reserving(robot["id"], scope):
            await d.exclusions()  # a late, older projection must not release this source
        self.assertFalse(self.d.vacuum.rows())
        self.d.vacuum.enabled = False
        restarted = type(d)(self.d)
        restarted.enabled = True
        restarted.path = d.path
        self.assertEqual(restarted.state(P, setup=self.s)["devices"], [])
        self.d.vacuum.enabled = True
        self.d.vacuum.call = AsyncMock(side_effect=[ValueError(), {"reservations": {}}])
        with self.assertRaises(ValueError):
            await restarted.exclusions()
        self.assertEqual(restarted.state(P, setup=self.s)["devices"], [])
        await restarted.exclusions()
        self.assertEqual(restarted.find(P, robot["id"], setup=self.s)["id"], robot["id"])
        self.assertFalse(type(d)(self.d).saved_sources)
        self.assertFalse(self.vacuum.sent)

    async def test_setup_preserves_ordinary_control(self):
        self.grant(4, wled=2, home=2, nodes=2)
        await self.setup_mode()
        await self.confirm(await self.req("wled", "pair", **light.PAIR, cap=2))
        allow(self.d, P, "wled", self.d.wled.get(P, "ecke"), session=self.s)
        command = dict(device="ecke", command=dict(op="solid", color="rot", brightness=30))
        await self.req("wled", "command", **command)
        self.assertEqual(len(self.light.writes), 1)
        await self.setup_mode("lock")
        await self.req("wled", "command", **command)
        self.assertEqual(len(self.light.writes), 2)

    async def test_wled_rename_preserves_saved_cap(self):
        self.grant(4)
        await self.confirm(await self.req("wled", "pair", **light.PAIR, cap=3))
        self.grant(4, wled=2)
        change = dict(device="ecke", name="tischlicht", room="salon", cap=3, maximum=60)
        await self.confirm(await self.req("wled", "limit", **change))
        row = self.d.wled.get(P, "ecke")
        allow(self.d, P, "wled", row, session=self.s)
        self.assertEqual((row["cap"], row["room"], self.d.wled.level(P, row)), (3, "salon", 2))
        await self.req("wled", "command", device="ecke", command=dict(op="solid", color="rot"))
        for verb in ("unlock", "lock"):
            await self.setup_mode(verb)
            with self.assertRaises(ValueError):
                await self.req("wled", "limit", **change)
        self.assertEqual(len(self.light.writes), 1)
        with self.assertRaises(ValueError):
            await self.req("wled", "limit", **dict(change, cap=4))

    async def test_expiry_close_and_revocation_during_inspection(self):
        await self.setup_mode()
        pre = await self.req("nodes", "room", **nodes.ROOM)
        await self.setup_mode("lock")
        await self.setup_mode()
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.req("nodes", "room", **nodes.ROOM)
        self.s["deviceGrant"] = (P, self.d.policy.view(P)["epoch"], 0)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.d.nodes.rooms(P))
        await self.setup_mode()

        async def revoke(*args, **kwargs):
            self.s.pop("deviceGrant")
            return await self.light.call(*args, **kwargs)

        self.d.wled.call.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.req("wled", "pair", **light.PAIR, cap=2)
        self.assertFalse(self.d.wled.rows(P))

    async def test_local_site_editor_without_weather_or_routing(self):
        self.grant(4, location=0)
        service = self.d.locations
        service.pull = AsyncMock(side_effect=AssertionError("unexpected external request"))

        async def submit(verb, **args):
            return await self.d.dispatch(P, self.s, dict(action="location", verb=verb, slot="home", **args))

        sample = dict(location.HOME, mode="local", alerts=[])
        self.assertEqual(await submit("read"), {"setupOnly": True})
        with self.assertRaises(ValueError):
            await submit("configure", code="wrong")
        with self.assertRaises(ValueError):
            await submit("save", version="", code="wrong", config=sample)
        with self.assertRaises(ValueError):
            await submit("save", version="", code="owner", config=location.HOME)
        self.assertIsNone(service.get(P, "home")[2])
        await submit("save", version="", code="owner", config=sample)
        self.assertEqual(await submit("read"), {"setupOnly": True})
        data = await submit("configure", code="owner")
        self.assertEqual(data["config"]["city"], sample["city"])
        self.assertEqual(data["config"]["mode"], "local")
        for verb in ("refresh", "route", "delete"):
            with self.assertRaises(ValueError):
                await submit(verb, version=data["version"])
        with self.assertRaises(ValueError):
            await submit("save", version="", code="owner", config=sample)
        with patch.dict(self.s, private=True), self.assertRaises(ValueError):
            await submit("configure", code="owner")
        self.assertFalse(service.requests)
        self.assertFalse(service.active(P, self.d.policy.view(P)["epoch"], data["config"]))
        service.pull.assert_not_awaited()

    async def test_project_labels_rooms_and_inactive_adapter(self):
        directory.announce(self.d.discovery, directory.item())
        await self.setup_mode()
        desk = self.d
        self.assertEqual(desk.discovery.state(P)["devices"], [])
        row, = desk.discovery.state(P, setup=self.s)["devices"]
        await self.confirm(await self.req("discovery", "save", id=row["id"], name="Klima", room="Salon"))
        self.assertEqual(desk.discovery.state(P, setup=self.s)["devices"][0]["name"], "Klima")
        self.assertFalse(desk.discovery.state(P)["devices"])
        await self.confirm(await self.req("nodes", "room", **nodes.ROOM))
        self.assertIn(nodes.ROOM["name"], desk.nodes.rooms(P))
        await self.confirm(await self.req("adapter", "import", source=json.dumps(adapters.DOC)))
        self.assertIn(adapters.DOC["family"], [v["family"] for v in desk.adapters.documents(P).values()])
        self.assertFalse(desk.adapters.automatic(P))
        for action, verb in (("adapter", "trial"), ("nodes", "build")):
            with self.assertRaises((ValueError, KeyError)):
                await self.req(action, verb)
        desk.nodes.call.assert_not_awaited()
        desk.adapters.call.assert_not_awaited()

    async def test_usb_probe_requires_current_setup_and_never_flashes(self):
        with self.assertRaises(ValueError):
            await self.req("nodes", "probe")
        await self.setup_mode()
        preview = await self.req("nodes", "probe")
        self.assertIn("Neustart möglich", preview["preview"])
        self.d.nodes.call.assert_not_awaited()
        self.d.nodes.call = AsyncMock(return_value=dict(device=nodes.DEV, board="esp32dev"))
        result = await self.confirm(preview)
        self.d.nodes.call.assert_awaited_once_with("usb", "probe")
        self.assertEqual(result["probe"]["device"], nodes.DEV)
        from app.discovery.lan import key
        self.assertEqual(result["probe"]["catalogId"], key("esp", nodes.DEV.removeprefix("esp-")))
        self.assertEqual(self.d.policy.limit(P, "firmware"), 0)
        with self.assertRaises(ValueError):
            await self.req("nodes", "commission")

        async def change(*args):
            await self.setup_mode("lock")
            return dict(device=nodes.DEV, board="esp32dev")

        self.d.nodes.call.side_effect = change
        with self.assertRaises(ValueError):
            await self.confirm(await self.req("nodes", "probe"))
        self.assertNotIn("nodeProbe", self.s)

    async def test_camera_connection_test_has_no_ticket_and_ends_on_revoke(self):
        from types import SimpleNamespace
        from app.cameras import hub

        self.f.desk = self.d
        self.grant(4, cameras=0, vision=0)
        h = hub.Hub(self.f)
        h.enabled = True

        async def request(action, **args):
            return await h.api(SimpleNamespace(json=AsyncMock(return_value=dict(
                action=action, project=P, **args))), "sid")

        self.assertEqual((await request("probe", id="test")).status, 403)
        self.assertEqual((await request("arm", code="owner")).status, 200)
        with patch.object(hub, "request", AsyncMock(side_effect=[[dict(id="test")], {"ptz": False}])) as io:
            self.assertEqual((await request("probe", id="test")).status, 200)
            self.assertEqual((await request("ticket", id="test", flags=["video"], cap=3)).status, 403)
            self.assertEqual(io.await_count, 2)
            self.assertFalse(h.tickets)

        async def changed(op, project, ident=None):
            if op == "inventory":
                return [dict(id="test")]
            h.arms.clear()
            return {"ptz": True}

        with patch.object(hub, "request", changed):
            self.assertEqual((await request("probe", id="test")).status, 403)
        self.assertFalse(h.probes or h.tickets)
        self.grant(3, cameras=0, vision=0)
        self.assertEqual((await request("arm", code="owner")).status, 403)
