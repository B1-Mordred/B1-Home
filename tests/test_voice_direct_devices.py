"""Explicit direct reads use only synthetic, scoped equipment and a verified voice."""
import json
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis45 as cameras
import test_speakers as speakers
import test_valetudo as robot
from app.initiative import settings
from device_grants import allow


class DirectDevices(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.d.set_policy(self.p, 4, dict(speakers=4, nodes=3, home=3, adapters=3, rules=3))
        self.before = self.d.policy.view(self.p)
        self.h.selection.delay = 0.001
        self.bypass_signal()
        self.i = 0

    async def enable(self, right, *dependencies):
        self.ident = self.register(rights=[right, *dependencies])
        state = await (await self.control("list")).json()
        offer = state["profiles"][0]["direct"]
        self.assertIn(right, offer["choices"])
        self.assertFalse(offer["selected"])
        saved = await self.control("direct", id=self.ident, revision=offer["revision"],
                                   rights=[right], confirm=True)
        self.assertEqual(saved.status, 200)
        await self.arm("browser")

    async def ask(self, text):
        self.text = text
        self.i += 1
        return await self.h.hear(self.sid, speakers.block(self.i), self.h.serial)

    async def asyncTearDown(self):
        self.assertEqual(self.d.policy.view(self.p), self.before)
        self.assertFalse(self.h.pending or self.up.requests)

    async def test_sensor_right_cannot_start_service_or_revive_a_stale_sample(self):
        await self.enable("adapterRead", "nodes")
        adapter = self.d.adapters
        self.assertEqual(adapter.level(self.p), 2)
        adapter.notes[self.p, "test"] = dict(at=time.monotonic(), rev=1)
        with patch.object(adapter, "state") as state, patch.object(adapter, "read") as read:
            self.assertIn("Stufe 3", await self.ask("Lies die Sensorwerte vor."))
            state.assert_not_called()
            read.assert_not_called()
        self.assertFalse(adapter.leases or adapter.automatic(self.p))
        with self.assertRaises(ValueError):
            adapter.spoken(self.p)

    async def test_only_current_room_observations(self):
        await self.enable("scene")
        self.rooms = self.front.rooms
        self.rooms.enabled = True
        self.addCleanup(self.rooms.live.clear)
        stream = cameras.LocalRooms.stream(self, flags=["video", "detect", "presence"])
        cameras.LocalRooms.occupied(self, stream)
        self.assertIn("Diele", await self.ask("Welche Räume sind belegt?"))
        self.assertFalse(self.h.dialog.deferred or self.h.dialog.places)
        stream.revoked = True
        self.assertNotIn("Diele", await self.ask("Wo ist jemand?"))
        stream.backend.send_json.assert_not_awaited()

    async def test_explanation_does_not_activate_initiative_or_reveal_a_title(self):
        await self.enable("initiative")
        engine = self.d.initiative
        self.assertIn("pausiert", await self.ask("Warum hast du das gemacht?"))
        self.assertFalse(engine.config(self.p)[1])
        payload = dict(epoch=self.before["epoch"], permissions={}, target="", title="Prüfstück")
        with self.d.db:
            self.d.db.execute("INSERT OR REPLACE INTO initiative VALUES(?,1,?,?,0)",
                              (self.p, self.before["epoch"], json.dumps(settings.DEFAULT)))
            self.d.db.execute(
                """INSERT INTO initiative_log(project,stamp,token,family,simulation,level,payload,outcome)
                   VALUES(?,?,'test','goal',1,2,?,'Test')""",
                (self.p, int(time.time()), json.dumps(payload)))
        with self.assertRaises(ValueError):
            await self.ask("Warum dieser Hinweis?")
        with self.d.db:
            self.d.db.execute("INSERT INTO initiative_voice VALUES(?,?,?)",
                              (self.p, self.ident, json.dumps(dict(cap=2, hints=False))))
        answer = await self.ask("Weshalb hast du das gemacht?")
        self.assertIn("simuliert", answer)
        self.assertNotIn("Prüfstück", answer)
        self.assertEqual(engine.config(self.p)[0], settings.DEFAULT)

    async def test_robot_needs_a_separate_device_grant_before_and_after_read(self):
        await self.enable("vacuum")
        control, sim = self.d.vacuum, robot.Sim()
        control.enabled = True
        control.call = AsyncMock(side_effect=sim.call)
        row = dict(project=self.p, device=robot.DEV, link="a" * 32, cap=3, rooms={}, zones={},
                   generation="start", last="")
        with self.d.db:
            self.d.db.execute("INSERT INTO vacuums VALUES(?,?,?)", (self.p, robot.DEV, json.dumps(row)))
        with self.assertRaises(ValueError):
            await self.ask("Sauger Status")
        control.call.assert_not_awaited()
        allow(self.d, self.p, "vacuum", row, voice=self.ident)
        self.assertIn("90 Prozent", await self.ask("Wo ist der Saugroboter?"))
        control.call.assert_awaited_once_with("vacuum", "view", device=robot.DEV, link=row["link"], map=False)

        async def revoke(*args, **kwargs):
            result = await sim.call(*args, **kwargs)
            self.d.rights.forget(self.p, "vacuum", row)
            return result

        control.call.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.ask("Zeige die Saugerkarte.")
        self.assertEqual(control.call.await_count, 2)
        self.assertFalse(sim.sent or control.jobs or control.arms)
