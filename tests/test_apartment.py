"""Private apartment data stays outside Git. Only small synthetic fixtures here."""

import base64
import io
import unittest
import zipfile
import zlib
from unittest.mock import patch

import test_house as home
import test_speakers as speakers
import test_survey as survey

from app import apartment as plan
from app import apartment_import as importer
from app import storage
from app.nodes import twin

P = home.P
NAME = "Wohnzimmer"


def archive(width=410, model="models/chair.obj"):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as f:
        f.writestr(
            "Home.xml",
            f"""<home>
          <room name="{NAME}"><point x="0" y="0"/><point x="{width}" y="0"/>
          <point x="{width}" y="385"/><point x="0" y="385"/></room>
          <wall xStart="0" yStart="0" xEnd="{width}" yEnd="0" thickness="10"/>
          <doorOrWindow x="60" y="0" width="80" depth="10" height="200"/>
          <pieceOfFurniture name="privat" model="{model}" x="80" y="140"
            width="40" depth="40" height="60" modelMirrored="true" angle="0.5"/>
          </home>""",
        )
        f.writestr(
            "models/chair.obj", "v 0 0 0\nv 1 0 0\nv 0 1 1\nusemtl oak\nf -3 -2 -1\n"
        )
        f.writestr("models/wood.mtl", "newmtl oak\nKd 1 0.5 0\n")
    return raw.getvalue()


class Geometry(unittest.TestCase):
    def test_bounded_mesh(self):
        rooms = {NAME: twin.room({"name": NAME, "width": 410, "depth": 385})}
        scene = importer.convert(archive(), rooms)
        self.assertNotIn("privat", str(scene))
        self.assertEqual(len(scene["openings"]), 1)
        self.assertTrue(scene["pieces"][0][9])
        triangle = zlib.decompress(base64.b64decode(scene["shapes"][0]))
        self.assertEqual(len(triangle), 21)
        self.assertEqual(triangle[-3:], bytes([255, 128, 0]))
        for bad in (archive(411), archive(model="https://invalid.invalid/a")):
            with self.assertRaises(ValueError):
                importer.convert(bad, rooms)

    def test_robot_matching_and_map_revocation(self):
        data = survey.v.map_view(survey.grid())
        data["entities"].append(
            {"kind": "path", "points": [500, 500, 520, 510, 550, 550]}
        )
        view = {
            "ready": True,
            "map": data,
            "segments": {"19": "Test"},
            "frame": data["frame"],
            "mapped": ["19"],
            "current": data["current"],
            "rooms": {"Flur": {"id": "19", "frame": data["frame"], "name": "Test"}},
        }
        rooms = {"Flur": survey.room(80, 40, 320, 220)}
        self.assertNotIn("position", plan.trace(view, rooms))
        trace = plan.trace(view, rooms, "0")
        self.assertEqual(len(trace["paths"]), 1)
        self.assertAlmostEqual(trace["position"][0], 190, delta=4)
        self.assertAlmostEqual(trace["position"][1], 100, delta=4)
        with self.assertRaises(ValueError):
            plan.trace(dict(view, frame="changed"), rooms, "0")
        with self.assertRaises(ValueError):
            plan.trace(dict(view, segments={}), rooms, "0")


class Live(unittest.IsolatedAsyncioTestCase):
    setUp = home.House.setUp
    grant = home.House.grant
    document = home.House.document
    setup = home.House.setup
    confirm = home.House.confirm
    req = home.House.req

    async def read(self, kind="live", **kw):
        return await plan.live(self.d, P, self.s, dict(project=P, apartment=kind, **kw))

    async def test_install_without_node_service(self):
        self.grant(2)
        self.d.nodes.enabled = False
        scene = importer.convert(archive(), self.d.nodes.rooms(P))
        self.assertEqual(importer.install(self.d.db, P, scene), "Gespeichert")
        self.assertEqual(importer.install(self.d.db, P, scene), "Bereits aktuell")
        self.assertTrue(self.house.state(P)["hasScene"])
        self.assertEqual((await self.read("geometry"))["scene"], scene)
        self.assertEqual((await self.read())["sensors"], {})
        self.assertEqual(
            plan.navigation(self.d, P, "Jarvis, zeig mir das Wohnzimmer!")["room"], NAME
        )
        self.assertIsNone(
            plan.navigation(self.d, P, "Zeig mir das Wohnzimmer und öffne das Fenster")
        )
        with self.assertRaises(ValueError):
            importer.install(self.d.db, P, dict(scene, id="neu"))
        with self.d.db:
            self.d.nodes.store_room(
                P, twin.room({"name": NAME, "width": 500, "depth": 385})
            )
        self.assertIsNone((await self.read("geometry"))["scene"])
        with self.assertRaises(ValueError):
            importer.install(self.d.db, P, scene)
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.read("geometry")

    async def test_confirmed_placement_wled_read_only(self):
        await self.setup(3, False)
        data = {
            "id": self.ids[0],
            "room": NAME,
            "x": 40,
            "y": 50,
            "z": 120,
            "angle": 70,
            "size": 30,
        }
        with self.assertRaises(ValueError):
            await self.req("position", **dict(data, x=410))
        before = await self.req("position", **data)
        self.assertNotIn(
            "pose",
            next(x for x in (await self.read())["devices"] if x["kind"] == "wled"),
        )
        await self.confirm(before)
        self.sim.state["on"] = True
        result = await self.read(lights="1")
        lamp = next(x for x in result["devices"] if x["kind"] == "wled")
        self.assertEqual(lamp["pose"], data)
        self.assertEqual(lamp["light"]["rgb"], [255, 0, 0])
        self.assertEqual(lamp["light"]["brightness"], 25)
        self.sim.state["on"] = False
        off = await self.read(lights="1")
        self.assertEqual(
            next(x for x in off["devices"] if x["kind"] == "wled")["light"][
                "brightness"
            ],
            0,
        )
        self.assertFalse(self.sim.writes)
        await self.confirm(
            await self.req("position", id=self.ids[0], room=NAME, remove=True)
        )
        self.assertFalse(self.house.items(P, "position"))
        with self.assertRaises(ValueError):
            await plan.live(
                self.d, P, self.s, {"project": "Anderes", "apartment": "live"}
            )

    async def test_light_power_is_independent_of_rounded_brightness(self):
        await self.setup(3, False)

        async def sample():
            rows = (await self.read(lights="1"))["devices"]
            return next(row["light"] for row in rows if row["kind"] == "wled")

        for on, raw, expected in (
            (True, 0, 0), (True, 1, 0.4), (True, 2, 1),
            (True, 166, 65), (False, 166, 0), (False, 1, 0),
        ):
            with self.subTest(on=on, raw=raw):
                self.sim.state.update(on=on, bri=raw)
                light = await sample()
                self.assertIs(light["on"], on)
                self.assertEqual(light["brightness"], expected)

        # An unsupported segment layout still allows a plain status reading.
        self.sim.state.update(on=True, bri=1)
        self.sim.state["seg"][0]["grp"] = 2
        self.assertEqual(await sample(), {"on": True, "brightness": 0.4, "rgb": None})
        with patch.object(self.d.wled, "inspect", side_effect=ValueError()):
            self.assertIsNone(await sample())
        self.assertFalse(self.sim.writes)

    async def test_aggregate_only_fresh_permitted_values(self):
        await self.setup(3, False)
        rooms, devices = self.house.sources(P)
        base = devices[self.sensor]
        for index, (v, level, fresh) in enumerate(
            [(21, 3, True), (24, 3, True), (80, 2, True), (50, 3, False)]
        ):
            devices[str(index)] = dict(
                base,
                id=str(index),
                level=level,
                online=fresh,
                values={"temperature": v, "humidity": 54},
            )
        with patch.object(self.house, "sources", return_value=(rooms, devices)):
            result = await self.read()
        self.assertEqual(result["sensors"][NAME]["temperature"], 22.5)
        self.assertEqual(result["sensors"][NAME]["humidity"], 54)

    async def test_revocation_while_light_is_being_read(self):
        await self.setup(3, False)

        async def revoke(*args):
            self.s["private"] = True
            return {"brightness": 40, "rgb": [0, 0, 255]}

        with (
            patch.object(plan, "light_sample", side_effect=revoke),
            self.assertRaises(ValueError),
        ):
            await self.read(lights="1")


class Vacuum(unittest.IsolatedAsyncioTestCase):
    setUp = survey.robot.Desk.setUp
    grant = survey.robot.Desk.grant
    document = survey.robot.Desk.document
    req = survey.robot.Desk.req
    save = survey.robot.Desk.save
    setup_room = survey.robot.Desk.setup_room
    confirm = survey.robot.Desk.confirm

    async def test_read_only_registered_vacuum(self):
        self.sim.feed.ingest(survey.v.MAP, survey.grid())
        await self.setup_room()
        query = {
            "apartment": "live",
            "project": survey.P,
            "robot": survey.DEV,
            "turn": "0",
        }
        result = await plan.live(self.d, survey.P, self.s, query)
        self.assertIn(survey.DEV, result["robots"])
        self.assertEqual(result["trail"]["position"][2], "Flur")
        query["robot"] = "unbekannt"
        self.assertIsNone((await plan.live(self.d, survey.P, self.s, query))["trail"])
        self.assertFalse(self.sim.sent)


class Speech(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def test_open_specific_room_without_model(self):
        self.h.selection.delay = 0.001
        self.bypass_signal()
        d = self.front.desk
        d.house.enabled = True
        d.partner.enabled = True
        with d.db:
            d.nodes.store_room(
                self.p, twin.room({"name": NAME, "width": 300, "depth": 300})
            )
        self.register(rights=["partner", "nodes"])
        await self.arm("browser")
        self.text = "Jarvis, zeig mir das Wohnzimmer."
        result = await (await self.speak()).json()
        self.assertEqual(
            result.get("setting"),
            {"topic": "apartment", "project": self.p, "room": NAME},
            result,
        )
        self.assertFalse(self.up.requests)
        response = await self.post("chat", prompt="Öffne die Wohnung")
        self.assertIn('"apartment"', await response.text())
        self.assertFalse(self.up.requests)


class ModelLinks(unittest.IsolatedAsyncioTestCase):
    setUp = Live.setUp
    grant = Live.grant
    document = Live.document
    setup = Live.setup
    confirm = Live.confirm
    req = Live.req
    read = Live.read

    async def install_scene(self):
        await self.setup(3)
        self.d.discovery.enabled = True
        self.scene = importer.convert(archive(), self.d.nodes.rooms(P))
        self.scene["definitions"] = [{"piece": 0, "label": "WLED Leuchte"}]
        from app.nodes import catalog

        self.scene["id"] = catalog.digest(
            {k: v for k, v in self.scene.items() if k != "id"}
        )
        importer.install(self.d.db, P, self.scene)
        self.link = {"id": self.ids[0], "scene": self.scene["id"], "piece": 0}

    async def test_preview_confirmation_position_and_unlink(self):
        await self.install_scene()
        choice = await self.read("models", id=self.ids[0])
        self.assertTrue(choice["editable"])
        self.assertEqual(choice["models"][0]["match"], "Geräteklasse")
        self.assertNotIn("mesh", choice)
        part = await self.read("part", **dict(self.link, piece="0"))
        self.assertEqual(part["mesh"], self.scene["shapes"][0])
        self.assertTrue(part["mirrored"])
        self.assertEqual(part["dimensions"], [40, 40, 60])
        manual = {
            "id": self.ids[0],
            "room": NAME,
            "x": 90,
            "y": 20,
            "z": 20,
            "angle": 0,
            "size": 34,
        }
        await self.confirm(await self.req("position", **manual))
        pre = await self.req("twin", **self.link)
        self.assertTrue(pre["sensitive"])
        self.assertFalse(self.house.items(P, "twin"))
        self.assertIn("WLED Leuchte", pre["preview"])
        await self.confirm(pre)
        state = self.house.state(P)
        self.assertEqual(state["twins"][self.ids[0]]["piece"], 0)
        light = next(
            r for r in (await self.read())["devices"] if r["id"] == self.ids[0]
        )
        self.assertEqual(light["piece"], 0)
        self.assertEqual(light["pose"]["x"], 80)
        self.assertAlmostEqual(light["pose"]["angle"], 28.6478897565)
        self.assertEqual(
            (await self.read("models", id=self.ids[1]))["models"][0]["blocked"],
            "Belegt",
        )
        with self.assertRaises(ValueError):
            await self.req("twin", **dict(self.link, id=self.ids[1]))
        with self.assertRaises(ValueError):
            await self.req("position", **manual)
        await self.confirm(await self.req("twin", **dict(self.link, piece=None)))
        self.assertFalse(self.house.state(P)["twins"])
        r = next(r for r in (await self.read())["devices"] if r["id"] == self.ids[0])
        self.assertEqual(r["pose"], manual)
        self.assertFalse(self.sim.writes or self.second.writes)

    @unittest.skipUnless(storage.cipher, "SQLCipher im Docker-Image")
    async def test_existing_plan_through_encrypted_update(self):
        """Check the real memory schema, including the manual position behind a linked mesh."""
        from contextlib import closing
        from test_checkpoint import Checkpoint

        await self.install_scene()
        pose = dict(id=self.ids[0], room=NAME, x=45, y=55, z=20, angle=15, size=34)
        await self.confirm(await self.req("position", **pose))
        await self.confirm(await self.req("twin", **self.link))
        self.assertTrue(self.house.items(P, "position"))
        self.assertTrue(self.house.items(P, "twin"))
        self.assertTrue(self.house.items(P, "scene"))
        self.assertEqual(self.house.items(P, "apartment")["scene"], self.scene)

        def inventory(db):
            return [list(map(tuple, db.execute(sql))) for sql in (
                "SELECT * FROM node_rooms ORDER BY project,name",
                "SELECT * FROM house_data ORDER BY project,kind,name",
                "SELECT * FROM wled_lights ORDER BY project,device",
                "SELECT * FROM authority ORDER BY project",
                "SELECT * FROM emergency",
            )]

        before = inventory(self.d.db)
        # Reuse the disposable update fixture for its other databases and workspace.
        copy = Checkpoint()
        self.addCleanup(copy.doCleanups)
        copy.setUp()
        relative = "state/memory.sqlite"
        storage.export(self.root / "memory.sqlite", copy.source / relative, copy.master)
        copy.create()
        copy.call("update-check", copy.ident)
        copy.call("update-compare", copy.ident)
        copy.call("update-config", copy.ident)
        self.assertEqual(inventory(self.d.db), before)
        # Recovery is for inspection only. A newer revocation must still win.
        await self.confirm(await self.req("twin", **dict(self.link, piece=None)))
        self.grant(0)
        revoked = inventory(self.d.db)
        self.assertNotEqual(revoked, before)
        storage.export(self.root / "memory.sqlite", copy.source / relative, copy.master)
        self.assertRaises(ValueError, copy.call, "update-compare", copy.ident)
        copy.call("update-recover", copy.ident)
        for folder, expected in ((copy.source, revoked), (copy.output, before)):
            self.assertFalse(storage.plain(folder / relative))
            with closing(storage.sealed(folder / relative, copy.master)) as db:
                self.assertEqual(inventory(db), expected)
        self.assertEqual(inventory(self.d.db), revoked)
        self.assertFalse(self.sim.writes or self.second.writes)

    async def test_invalid_or_replaced_scene_and_revocation(self):
        await self.install_scene()
        for change in (
            {"piece": True},
            {"piece": -1},
            {"scene": "old"},
            {"piece": 0, "room": NAME},
        ):
            with self.assertRaises(ValueError):
                await self.req("twin", **dict(self.link, **change))
        pre = await self.req("twin", **self.link)
        with self.d.db:
            self.house.put(P, "apartment", "scene", dict(self.scene, id="a" * 64))
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.house.items(P, "twin"))
        with self.assertRaises(ValueError):
            await self.read("part", **dict(self.link, piece="0"))
        self.grant(1)
        with self.assertRaises(ValueError):
            await self.req("twin", **self.link)
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.read("models", id=self.ids[0])
