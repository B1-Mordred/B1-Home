"""Approval cadence and local sensor transitions, without device commands."""
from datetime import datetime
import json
import unittest
from unittest.mock import patch

import test_jarvis11 as base
from app import personal
from app.delegation import Board
from app.standing import checks

P = base.P
DAILY = base.DEVICES.replace("regelmäßig", "täglich")


def local(month, day, hour=2):
    return int(datetime(2027, month, day, hour, 30, tzinfo=personal.ZONE).timestamp())


class DeviceOrders(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    req = base.Orders.req
    confirm = base.Orders.confirm
    save = base.Orders.save
    create = base.Orders.create
    w = base.Orders.w

    def setUp(self):
        base.Orders.setUp(self)
        nodes = self.d.nodes
        nodes.enabled = True
        self.devices = [dict(project=P, device=k, name="Sensor " + k, state="Bereit", cap=4)
                        for k in ("A", "B")]
        self.off = self.enterContext(patch.object(nodes, "off"))
        self.enterContext(patch.object(nodes, "devices", return_value=self.devices))
        self.failed = set()

        def read(row):
            if row["device"] in self.failed:
                raise ValueError()

        self.read = self.enterContext(patch.object(nodes, "ready", side_effect=read))

    async def test_daily_preview_approval_dst_restart_and_recovery(self):
        start = local(3, 27)
        with patch("time.time", return_value=start):
            self.w.draft(P, DAILY)
            value = dict(draft=self.w.state(P)["drafts"][0]["token"], restart=True, quiet=True)
            preview = await self.req("watchPreview", value)
            pending = await self.req("watchCreate", value)
            for message in (preview["text"], pending["preview"]):
                self.assertIn("täglich", message)
                self.assertIn("Folgetag", message)
            self.read.assert_not_called()
            result = await self.confirm(pending)
            ident = result["id"]
            self.assertIn("02:30", result["text"])
            self.assertIn("täglich um 02:30", self.w.state(P)["orders"][0]["schedule"])
            self.assertEqual(json.loads(self.w.get(P, ident)["spec"])["cadence"], "daily")
            self.failed.add("A")
            for minute in range(0, 61, 5):
                await self.w.tick(start + minute * 60)
            self.assertEqual(self.read.call_count, 2)
            await self.req("watchPause", dict(id=ident))
            await self.save("watchResume", dict(id=ident))
            self.b = self.d.board = Board(self.d)
            # Missing local time on 28 March. Do not retain the shift on the 29th.
            second = local(3, 28, 3)
            self.assertEqual(self.w.get(P, ident)["due"], second)
            await self.w.tick(second - 1)
            self.assertEqual(self.read.call_count, 2)
            await self.w.tick(second)
            row = self.w.get(P, ident)
            self.assertEqual(row["due"], local(3, 29))
            self.assertTrue(self.w.history(row)[0]["unread"])
            self.failed.clear()
            await self.w.tick(row["due"] + 600)
            row = self.w.get(P, ident)
            self.assertEqual(row["due"], local(3, 30))
            self.assertEqual(row["runs"], 3)
            self.assertIn("wieder aktuelle", self.w.history(row)[0]["text"])
            self.off.assert_not_called()
            self.grant(4, nodes=0)
            await self.w.tick(row["due"])
            self.assertEqual(self.read.call_count, 6)
            self.assertEqual(self.w.get(P, ident)["state"], "Pausiert")

    def test_autumn_first_occurrence_without_drift(self):
        start = local(10, 30)
        first = checks.next_device_day(start, start)
        self.assertEqual(first, local(10, 31))
        self.assertEqual(checks.next_device_day(start, first) - first, 25 * 3600)

    async def test_regular_and_existing_approvals_do_not_change_rate(self):
        plan = await self.req("watchPreview", dict(text=base.DEVICES))
        self.assertIn("5 Minuten", plan["text"])
        ident = await self.create(base.DEVICES, restart=True)
        row = self.w.get(P, ident)
        spec = json.loads(row["spec"])
        self.assertEqual(spec.pop("cadence"), "regular")
        with self.db:
            self.db.execute("UPDATE standing_jobs SET spec=? WHERE id=?", (json.dumps(spec), ident))
        self.b = self.d.board = Board(self.d)
        self.assertIn("5 Minuten", self.w.state(P)["orders"][0]["schedule"])
        await self.w.tick(row["due"])
        self.assertEqual(self.w.get(P, ident)["due"], row["due"] + 300)
        with self.assertRaises(ValueError):
            await self.create(DAILY)
        with self.assertRaises(ValueError):
            await self.req("watchCreate", dict(text=base.DEVICES, cadence="daily"))

    async def test_once_takes_precedence(self):
        plan = await self.req("watchPreview", dict(text=DAILY, cap=3))
        self.assertNotIn("täglich", plan["text"])
        ident = await self.create(DAILY, cap=3)
        self.failed.add("B")
        now = self.w.get(P, ident)["due"]
        await self.w.tick(now)
        await self.w.tick(now + 600)
        self.assertEqual(self.w.get(P, ident)["state"], "Erledigt")
        self.assertEqual(self.read.call_count, 2)

    async def test_other_sensor_suspect_does_not_consume_recovery(self):
        ident = await self.create(base.DEVICES, quiet=True)

        async def sample(failed):
            self.failed = set(failed)
            await self.w.tick(self.w.get(P, ident)["due"])
            return self.w.history(self.w.get(P, ident))[0]

        for _ in range(2):
            self.assertFalse((await sample("A"))["unread"])
            self.assertTrue((await sample("A"))["unread"])
            pending = await sample("B")
            self.assertFalse(pending["unread"])
            self.assertIn("Wieder bereit · Sensor A", pending["steps"])
            self.assertIn("Kontrolle ausstehend · Sensor B", pending["steps"])
            await self.req("watchPause", dict(id=ident))
            await self.save("watchResume", dict(id=ident))
            healthy = await sample("")
            self.assertTrue(healthy["unread"])
            self.assertIn("wieder aktuelle", healthy["text"])
            self.assertFalse((await sample(""))["unread"])
        self.assertEqual(sum(r["unread"] for r in self.w.history(self.w.get(P, ident))), 4)
        for failed in ("A", "A", "B", "B", "B"):
            self.assertNotIn("wieder aktuelle", (await sample(failed))["text"])
        self.assertIn("wieder aktuelle", (await sample(""))["text"])
        self.assertFalse((await sample("B"))["unread"])
        self.assertFalse((await sample(""))["unread"])
