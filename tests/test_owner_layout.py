"""Code-confirmed configuration never authorizes readings, device use or rules."""

import unittest
from unittest.mock import patch

import test_device_rights as base
import test_shelly as shelly
from app import apartment
from app.nodes import twin

P = base.P


class Layout(unittest.IsolatedAsyncioTestCase):
    grant = base.DeviceRights.grant
    document = base.DeviceRights.document
    confirm = base.DeviceRights.confirm
    setup_mode = base.DeviceRights.setup_mode
    wled = base.DeviceRights.wled

    async def asyncSetUp(self):
        base.DeviceRights.setUp(self)
        self.grant(4, house=0, home=0, nodes=0, wled=0)
        self.d.discovery.path = self.root / "directory.json"
        self.d.nodes.store_room(P, twin.room(dict(name="Salon", width=400, depth=350)))
        self.house = self.d.house
        await self.setup_mode()
        await self.confirm(await self.wled("pair", device="ecke", name="eckleuchte",
                                           room="salon", cap=3, maximum=35))
        self.d.wled.call.reset_mock()
        lamp, = self.house.state(P, setup=self.s)["setup"]["lights"]
        self.scene = dict(name="abend", members=[dict(id=lamp["id"], command=dict(op="solid", brightness=25))])
        self.pose = dict(id=lamp["id"], room="Salon", x=75, y=32, z=120, angle=45, size=20)

    async def request(self, verb, **value):
        return await self.d.dispatch(P, self.s, dict(action="house", verb=verb, value=value))

    async def view(self, kind, **params):
        return await apartment.live(self.d, P, self.s, dict(project=P, apartment=kind, **params))

    async def test_layout_is_static_and_project_bound(self):
        self.assertEqual(self.house.state(P), {"level": 0})
        self.assertEqual(self.house.state(P, setup=dict(self.s)), {"level": 0})
        self.assertNotIn("setup", self.house.state("Andere", setup=self.s))
        shape = await self.view("geometry")
        with self.assertRaises(ValueError):
            await self.view("live", lights="1")
        with self.assertRaises(ValueError):
            await self.request("position", **dict(self.pose, x=400))
        await self.confirm(await self.request("position", **self.pose))
        plan = await self.view("layout", lights="1", robot="test")
        self.assertEqual(plan["basis"], shape["basis"])
        self.assertFalse(plan["sensors"] or plan["trail"] or plan["robots"])
        lamp, = plan["devices"]
        self.assertEqual(lamp["pose"], self.pose)
        self.assertIsNone(lamp["online"])
        self.assertNotIn("light", lamp)
        await self.confirm(await self.request("position", id=lamp["id"], room="Salon", remove=True))
        self.assertFalse(self.house.items(P, "position"))
        await self.setup_mode("lock")
        for kind in ("geometry", "layout"):
            with self.assertRaises(ValueError):
                await self.view(kind)
        self.d.wled.call.assert_not_awaited()

    async def test_scene_is_saved_without_activation_or_interrupting_other_work(self):
        before = self.d.policy.view(P)
        generation = self.house.generation.get(P)
        self.house.busy.add(P)
        await self.confirm(await self.request("scene", **self.scene))
        self.assertIn(P, self.house.busy)
        self.assertEqual(self.house.generation.get(P), generation)
        self.house.busy.remove(P)
        self.assertEqual(self.house.state(P, setup=self.s)["setup"]["scenes"], ["abend"])
        self.assertFalse(self.house.manual_scenes(P, self.s))
        self.assertFalse((await self.request("play", name="abend"))["complete"])
        with self.assertRaises(ValueError):
            await self.request("scene", **self.scene)
        with self.assertRaises(ValueError):
            await self.request("rule", scene="abend", trigger=dict(kind="clock", at="19:00"))
        self.assertFalse(self.house.items(P, "rule"))
        self.assertEqual(self.d.policy.view(P), before)
        self.d.wled.call.assert_not_awaited()

    async def test_preview_expires_with_grant_and_revision(self):
        for verb, data in (("position", self.pose), ("scene", self.scene)):
            with self.assertRaises(ValueError):
                await self.confirm(await self.request(verb, **data), "wrong")
            draft = await self.request(verb, **data)
            await self.setup_mode("lock")
            with self.assertRaises(ValueError):
                await self.request(verb, **data)
            await self.setup_mode()
            with self.assertRaises(ValueError):
                await self.confirm(draft)
            draft = await self.request(verb, **data)
            self.house.changed(P)
            with self.assertRaises(ValueError):
                await self.confirm(draft)
            draft = await self.request(verb, **data)
            with patch.object(self.d.policy, "stopped", True), self.assertRaises(ValueError):
                await self.confirm(draft)
            self.assertFalse(self.house.items(P, verb))
        self.d.wled.call.assert_not_awaited()


class Tariff(unittest.IsolatedAsyncioTestCase):
    grant = shelly.Driver.grant
    document = shelly.Driver.document
    confirm = shelly.Driver.confirm
    setup_mode = shelly.Driver.setup_mode
    call = shelly.Driver.call
    pair = shelly.Driver.pair
    send = shelly.Driver.send

    async def asyncSetUp(self):
        await shelly.Driver.asyncSetUp(self)
        self.protected = True
        await self.pair()
        self.grant(4, house=0, home=0, nodes=0)
        await self.setup_mode()
        self.history = dict(last=[100, "2026-01-01", 1000], days={"2026-01-01": [500, 0, 0, 2, 0, 0]})
        with self.db:
            self.d.house.put(P, "shellyEnergy", self.dev, self.history)
        self.sent.clear()

    async def test_price_without_channel_access_or_history_disclosure(self):
        await self.confirm(await self.send("tariff", self.dev, rate=299))
        unit = self.d.shelly.state(P, self.s)["units"][shelly.ID]
        first, second = unit["channels"]
        self.assertEqual(first["price"], dict(rate=299))
        self.assertFalse(first["allowed"] or first["reading"] or first["energy"] or second["price"])
        with self.assertRaises(ValueError):
            await self.send("read", self.dev)
        with self.assertRaises(ValueError):
            await self.send("tariff", self.second["device"], rate=300)
        await self.confirm(await self.send("tariff", self.dev, rate=None))
        self.assertEqual(self.d.house.items(P, "shellyEnergy")[self.dev], dict(self.history, tariff=None))
        self.assertFalse(self.sent)

    async def test_price_rechecks_owner_and_previous_rate(self):
        draft = await self.send("tariff", self.dev, rate=250)
        with self.db:
            self.d.house.put(P, "shellyEnergy", self.dev, dict(self.history, tariff=190))
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        draft = await self.send("tariff", self.dev, rate=250)
        await self.setup_mode("lock")
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        with self.assertRaises(ValueError):
            await self.send("tariff", self.dev, rate=250)
        self.assertEqual(self.d.house.items(P, "shellyEnergy")[self.dev]["tariff"], 190)
        self.assertFalse(self.sent)
