"""Synthetic laser grids, the real SQLCipher-backed desk and offline Sweet Home exports."""

import asyncio
import base64
import copy
import json
import unittest
import zlib
from io import BytesIO
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
import test_valetudo as robot

from app.valetudo import geometry as g
from app.valetudo import protocol as v
from app.valetudo import sweet

P, DEV = robot.P, robot.DEV
SETTINGS = {"orientation": 0, "position": False, "anchor": "Flur", "refs": []}


def grid(width=320, depth=220, angle=0, door=False, weak=False, obstacle=False, map_id="unten"):
    y, x = np.mgrid[:220, :220] + 0.5
    x, y = g.rotate(x - 110, y - 110, angle)
    w, d = width / 10, depth / 10
    inside = (abs(x) < w) & (abs(y) < d)
    wall = (abs(x) < w + 1.5) & (abs(y) < d + 1.5) & ~inside
    if weak:
        wall &= y < d
    if door:
        wall &= ~((abs(x) < 9) & (y >= d))
    if obstacle:
        obj = (x > 0) & (y > 0) & (x < 12) & (y < 11)
        inside &= ~obj
        wall |= obj

    def runs(mask):
        triples = []
        for j, row in enumerate(mask):
            ends = np.flatnonzero(np.diff(np.r_[False, row, False]))
            for a, b in ends.reshape(-1, 2):
                triples.extend([int(a), j, int(b - a)])
        return triples

    layers = [
        {"type": "segment", "metaData": {"segmentId": "19"}, "compressedPixels": runs(inside)},
        {"type": "wall", "compressedPixels": runs(wall)},
    ]
    return zlib.compress(
        json.dumps(
            {
                "metaData": {"version": 2, "mapId": map_id},
                "pixelSize": 5,
                "size": {"x": 1100, "y": 1100},
                "layers": layers,
                "entities": [{"type": "robot_position", "points": [500, 500]}],
            }
        ).encode()
    )


def sample(i, **kw):
    return dict(g.measure({"map": v.map_view(grid(**kw))}, {"Flur": {"id": "19"}}), run=f"run{i}", stamp=i)


def room(x=0, y=0, width=300, depth=200):
    return {"name": "Flur", "x": x, "y": y, "width": width, "depth": depth}


class Measurements(unittest.TestCase):
    def compare(self, inputs, **kwargs):
        return g.compare(inputs, {"Flur": room()}, dict(SETTINGS, **kwargs))

    def test_tilt_clutter_and_repeatable_openings(self):
        for angle in (0, -11, 32):
            a = sample(1, angle=angle, door=True, obstacle=True)
            b = sample(2, angle=angle, door=True)
            r = self.compare([a, b])
            self.assertAlmostEqual(r["angle"], angle, delta=1)
            row = r["rows"][0]
            self.assertFalse(row["warnings"])
            self.assertAlmostEqual(row["new"]["width"], 320, delta=5)
            self.assertAlmostEqual(row["new"]["depth"], 220, delta=5)
            self.assertEqual(row["votes"]["width"], 2)
            if angle == 0:
                self.assertEqual(row["gaps"], [{"side": "unten", "width": 90}])

    def test_partial_walls_and_rejected_outlier(self):
        r = self.compare([sample(1, weak=True), sample(2, weak=True)])["rows"][0]
        self.assertIn("depth", r["reasons"])
        self.assertEqual((r["new"]["width"], r["new"]["depth"]), (320, 200))
        r = self.compare([sample(1), sample(2, width=410), sample(3)])["rows"][0]
        self.assertEqual(r["new"]["width"], 320)
        self.assertFalse(r["reasons"])
        changed = self.compare([sample(1), sample(2), sample(3, width=410)])["rows"][0]
        self.assertIn("width", changed["reasons"])

    def test_scale_and_repeated_changes(self):
        data = [sample(1), sample(2), sample(3, width=340), sample(4, width=340)]
        refs = [{"name": "Flur", "axis": "width", "cm": 357}, {"name": "Flur", "axis": "depth", "cm": 231}]
        r = self.compare(data, refs=refs)
        self.assertAlmostEqual(r["scale"], 1.05)
        self.assertEqual(r["rows"][0]["change"], [21, 0])
        self.assertEqual(r["rows"][0]["new"]["width"], 357)
        for bad in ([refs[0]], refs[:1] * 2, refs + [refs[0]], [refs[0], dict(refs[1], cm=200)]):
            with self.assertRaises(ValueError):
                self.compare(data, refs=bad)

    def test_ambiguous_axis_swap_needs_a_manual_turn(self):
        floor = {"Flur": room(width=300, depth=300)}
        readings = [sample(1), sample(2)]
        guessed = g.compare(readings, floor, dict(SETTINGS, orientation="auto"))
        self.assertTrue(guessed["rows"][0]["warnings"])
        draft = {"Flur": room(width=400, depth=350)}
        aligned = g.compare(readings, draft, dict(SETTINGS, orientation="auto"))
        self.assertFalse(aligned["rows"][0]["warnings"])
        self.assertEqual(aligned["rows"][0]["new"]["width"], 320)
        chosen = g.compare(readings, floor, dict(SETTINGS, orientation=1))
        self.assertFalse(chosen["rows"][0]["warnings"])
        self.assertEqual(chosen["rows"][0]["new"]["width"], 220)

    def test_registration_translation_and_rotation(self):
        rooms = {"Flur": room(80, 60, 220, 320), "Büro": dict(room(320, 60, 220, 320), name="Büro")}
        scans = [sample(1), sample(2)]
        for t in scans:
            geo = t["rooms"]["Flur"]
            extra = copy.deepcopy(geo)
            extra["box"][1] -= 230
            t["rooms"]["Büro"] = extra
        out = g.compare(scans, rooms, dict(SETTINGS, position=True, orientation="auto"))
        self.assertEqual(out["quarter"], 1)
        self.assertFalse(out["ambiguous"])
        desk = next(r for r in out["rows"] if r["name"] == "Büro")
        self.assertEqual(desk["new"]["x"], 310)
        self.assertEqual(desk["new"]["width"], 220)
        self.assertEqual(desk["new"]["depth"], 320)

    def test_only_visited_rooms_vote_and_floor_change_is_tentative(self):
        floor = {"Flur": room(), "Büro": dict(room(350), name="Büro")}
        scans = [sample(i) for i in range(4)]
        for t in scans[2:]:
            t["rooms"]["Flur"]["floor"] -= 1.5
        row = g.compare(scans, floor, SETTINGS)
        self.assertEqual(row["missing"], ["Büro"])
        self.assertAlmostEqual(row["rows"][0]["floorChange"], -1.5)
        self.assertIsNone(row["rows"][0]["change"])
        scans[0]["rooms"]["Büro"] = copy.deepcopy(scans[0]["rooms"]["Flur"])
        out = g.compare(scans, floor, SETTINGS)
        other = next(a for a in out["rows"] if a["name"] == "Büro")
        self.assertEqual(other["votes"]["width"], 1)
        self.assertEqual(other["new"], other["old"])
        with self.assertRaises(g.SurveyError):
            g.compare(
                scans,
                floor,
                dict(
                    SETTINGS,
                    refs=[
                        {"name": "Büro", "axis": "width", "cm": 320},
                        {"name": "Flur", "axis": "depth", "cm": 220},
                    ],
                ),
            )

    def test_rotation_across_diagonal_respects_weak_wall(self):
        readings = [sample(1, weak=True), sample(2, weak=True)]
        first = readings[0]
        first["angle"] = -44.8
        readings[1]["angle"] = 44.8
        first["rooms"]["Flur"] = g.align(first["rooms"]["Flur"], 1)
        row = self.compare(readings)["rows"][0]
        self.assertEqual(row["votes"], {"width": 2, "depth": 0})
        self.assertEqual(row["new"]["depth"], 200)

    def test_bounded_work_before_allocation(self):
        geo = v.map_view(grid())
        geo["layers"][0]["runs"].extend([18000, 18000, 1])
        with self.assertRaises(g.SurveyError):
            g.measure({"map": geo}, {"Flur": {"id": "19"}})

    def test_xml_shared_wall_door_and_labels(self):
        floor = {
            "a": dict(
                room(),
                objects=[{"kind": "door", "name": "Tür", "x": 290, "y": 30, "width": 10, "depth": 90}],
            ),
            "b": dict(room(300, 0), name="Küche"),
        }
        with ZipFile(BytesIO(sweet.build(floor, 248, 11))) as zipfile:
            self.assertEqual(zipfile.namelist(), ["Home.xml"])
            doc = ET.fromstring(zipfile.read("Home.xml"))
        self.assertEqual([x.get("name") for x in doc.findall("room")], ["Flur", "Küche"])
        self.assertEqual(doc.findtext("label/text"), "Tür")
        self.assertEqual(len(doc.findall("dimensionLine")), 4)
        self.assertTrue(
            all(w.get("height") == "248" and w.get("thickness") == "11" for w in doc.findall("wall"))
        )
        shared = [
            (w.get("yStart"), w.get("yEnd"))
            for w in doc.findall("wall")
            if w.get("xStart") == w.get("xEnd") == "300"
        ]
        self.assertEqual(shared, [("0", "30"), ("120", "200")])


class Flow(unittest.IsolatedAsyncioTestCase):
    grant = robot.Desk.grant
    document = robot.Desk.document
    confirm = robot.Desk.confirm
    row = robot.Desk.row
    req = robot.Desk.req
    save = robot.Desk.save
    setup_room = robot.Desk.setup_room
    tick = robot.Desk.tick

    async def asyncSetUp(self):
        robot.Desk.setUp(self)
        self.feed = self.sim.feed
        self.feed.ingest(v.MAP, grid())
        await self.setup_room()
        self.survey = self.vac.survey

    async def request(self, verb, **fields):
        return await self.d.dispatch(
            P, self.s, {"action": "survey", "verb": verb, "value": dict(device=DEV, **fields)}
        )

    async def do(self, verb, **fields):
        return await self.confirm(await self.request(verb, **fields))

    async def finish(self, **kw):
        self.feed.ingest(v.STATUS, b"cleaning")
        self.feed.ingest(v.MAP, grid(**kw))
        for status in (b"returning", b"docked"):
            self.feed.ingest(v.STATUS, status)
        self.assertIsNone(self.feed.view()["surveyRun"])
        self.feed.ingest(v.MAP, grid(**kw))
        await self.tick()
        await asyncio.gather(*tuple(self.vac.tasks))

    def snapshots(self):
        return self.survey.data(self.row())["samples"]

    async def collect(self):
        await self.do("start")
        await self.finish()
        await self.finish()

    async def propose(self):
        report = await self.request("report", settings=SETTINGS)
        return await self.request("apply", settings=SETTINGS, tag=report["tag"], selected=["Flur"])

    async def test_incomplete_cycles_and_map_changes_never_certify_stale_rooms(self):
        await self.do("start")
        for during in (None, grid(map_id="oben"), b"invalid"):
            self.feed.ingest(v.STATUS, b"cleaning")
            self.feed.ingest(v.MAP, grid(), retained=True)
            if during:
                self.feed.ingest(v.MAP, grid())
                self.sim.g.receive("valetudo/" + DEV + "/" + v.MAP, during, False)
            self.feed.ingest(v.STATUS, b"docked")
            self.feed.ingest(v.MAP, grid())
            self.assertFalse(self.feed.view()["surveyRun"])
            await self.tick()
            await asyncio.gather(*tuple(self.vac.tasks))
        self.assertFalse(self.snapshots())
        await self.finish()
        self.assertEqual(len(self.snapshots()), 1)
        self.assertNotIn("surveyRooms", await self.vac.inspect(P, self.s, DEV))

    async def test_retention_lease_expiry_and_stop(self):
        await self.do("start")
        for _ in range(13):
            await self.finish()
        self.assertEqual(len(self.snapshots()), 12)
        last = self.snapshots()[-1]
        self.survey.active[DEV]["until"] = 0
        await self.finish()
        self.assertEqual(last, self.snapshots()[-1])
        self.assertFalse(self.survey.active)
        await self.do("start")
        self.d.initiative.emergency(P)
        await asyncio.gather(*tuple(self.vac.tasks))
        self.assertFalse(self.survey.active)
        with self.assertRaises(ValueError):
            await self.request("report", settings=SETTINGS)

    async def test_no_collection_without_grant_and_no_duplicates(self):
        await self.finish()
        self.assertFalse(self.snapshots())
        await self.do("capture")
        with self.assertRaises(ValueError):
            await self.do("capture")
        await self.do("start")
        for _ in range(3):
            self.feed.ingest(v.STATUS, b"docked")
            self.feed.ingest(v.MAP, grid())
            await self.tick()
        await asyncio.gather(*tuple(self.vac.tasks))
        self.assertEqual(len(self.snapshots()), 1)
        self.assertNotIn("runs", json.dumps(self.snapshots()))
        self.assertFalse(self.sim.sent)
        await self.do("pause")
        await self.finish()
        self.assertEqual(len(self.snapshots()), 1)

    async def test_live_preview_then_apply_revert_and_export(self):
        dry = await self.request("report", settings=SETTINGS)
        self.assertEqual(dry["passes"], 0)
        self.assertTrue(dry["rows"][0]["warnings"])
        self.assertFalse(self.snapshots())
        await self.collect()
        preview = await self.propose()
        self.assertIn("320 × 220", preview["preview"])
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 300)
        await self.confirm(preview)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertFalse(self.survey.active)
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 320)
        self.assertEqual(self.row()["rooms"]["Flur"]["id"], "19")
        data = await self.do("export", height=255, thickness=12)
        with ZipFile(BytesIO(base64.b64decode(data["blob"]))) as f:
            xml = f.read("Home.xml")
        self.assertIn(b'x="320"', xml)
        self.assertNotIn(self.row()["link"].encode(), xml)
        await self.do("undo")
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 300)
        with self.assertRaises(ValueError):
            await self.do("undo")
        self.assertFalse(self.sim.sent)

    async def test_conflicts_and_injected_values_rejected(self):
        await self.collect()
        result = await self.request("report", settings=SETTINGS)
        for bad in (
            {"selected": ["Other"]},
            {"selected": ["Flur"], "width": 500},
            {"selected": []},
            {"selected": ["Flur", "Flur"]},
        ):
            with self.assertRaises(ValueError):
                await self.request("apply", tag=result["tag"], settings=SETTINGS, **bad)
        with self.db:
            self.d.nodes.store_room(P, dict(room(305), name="Bad", objects=[], camera=False, voice=False))
        with self.assertRaises(g.SurveyError):
            await self.propose()
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 300)

    async def test_only_confirmed_geometry_exported_and_stale_undo_blocked(self):
        await self.collect()
        preview = await self.propose()
        export = await self.do("export", height=240, thickness=12)
        with ZipFile(BytesIO(base64.b64decode(export["blob"]))) as f:
            self.assertIn(b'x="300"', f.read("Home.xml"))
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        await self.confirm(await self.propose())
        with self.db:
            self.d.nodes.store_room(P, dict(room(500), name="Büro", objects=[], camera=False, voice=False))
        with self.assertRaises(g.SurveyError):
            await self.request("undo")

    async def test_objects_and_active_jobs_block_shrinking(self):
        obj = {"kind": "furniture", "name": "Sofa", "width": 40, "depth": 40, "x": 260, "y": 0}
        with self.db:
            self.d.nodes.store_room(P, dict(room(), objects=[obj], camera=False, voice=False))
        await self.do("start")
        await self.finish(width=250)
        await self.finish(width=250)
        with self.assertRaises(g.SurveyError):
            await self.propose()
        await self.finish()
        await self.finish()
        self.vac.pending.add(DEV)
        try:
            with self.assertRaises(g.SurveyError):
                await self.propose()
        finally:
            self.vac.pending.discard(DEV)
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 300)

    async def test_no_silent_change_on_map_or_authority_loss(self):
        await self.collect()
        pre = await self.propose()
        self.feed.ingest(v.MAP, grid(map_id="oben"))
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.feed.ingest(v.MAP, grid())
        pre = await self.propose()
        self.grant(1)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        with self.assertRaises(ValueError):
            await self.request("export", height=250, thickness=10)
        self.assertFalse(self.survey.active)
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 300)

    async def test_recheck_preview_code_and_private_mode(self):
        await self.collect()
        pre = await self.propose()
        with self.assertRaises(ValueError):
            await self.confirm(pre, "bad")
        pre = await self.propose()
        await self.finish(width=350)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.request("report", settings=SETTINGS)
        await self.tick()
        self.assertFalse(self.survey.active)
        self.assertEqual(self.d.nodes.rooms(P)["Flur"]["width"], 300)

    async def test_revoke_during_analysis_and_clear(self):
        await self.do("start")
        original = self.survey.measure

        async def change(*args):
            result = await original(*args)
            self.grant(1)
            return result

        with patch.object(self.survey, "measure", change):
            await self.finish()
        self.assertFalse(self.snapshots())
        self.grant(4)
        await self.collect()
        await self.do("clear")
        self.assertFalse(self.snapshots())
        await self.collect()
        await self.save("forget")
        self.assertIsNone(self.db.execute("SELECT 1 FROM vacuum_surveys").fetchone())
