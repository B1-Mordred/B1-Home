"""Synthetic departures, local cache changes, expiry and receipts."""
from datetime import datetime
import json
import time
import unittest
from unittest.mock import patch

import test_jarvis11 as base
from test_location import HOME, weather
from app import personal, webreports
from app.delegation import Board
from app.places import assistant

P = base.P
real_appointments = assistant.appointments


class RainOrders(unittest.IsolatedAsyncioTestCase):
    setUp = base.Orders.setUp
    grant = base.Orders.grant
    document = base.Orders.document
    req = base.Orders.req
    confirm = base.Orders.confirm
    save = base.Orders.save
    create = base.Orders.create
    w = base.Orders.w

    async def asyncSetUp(self):
        self.now = self.start = (int(time.time()) // 3600 + 1) * 3600
        self.enterContext(patch("time.time", side_effect=lambda: self.now))
        self.search = self.enterContext(patch.object(webreports, "report"))
        self.events = [dict(due=self.start + 49 * 60, place="Ziel", title="Beispiel")]

        def events(desk, project, day, now):
            return [e for e in self.events if day == datetime.fromtimestamp(e["due"], personal.ZONE).date()]

        self.enterContext(patch.object(assistant, "appointments", side_effect=events))
        cfg = dict(HOME, mode="manual", feeds=["route", "weather"], alerts=[], target="Ziel")
        self.d.locations.store(P, "home", cfg)
        self.job = await self.create(base.RAIN, quiet=True, restart=True)

    def inputs(self, risk=75, minutes=25):
        data = dict(weather(), at=self.now,
                    hours=[dict(at=self.start, humidity=42, temp=12, wind=14, rain=risk)])
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO location_cache VALUES(?,?,?,?,?,?,?,?)", [
                (P, "home", kind, self.now, self.now + 1800, 0, "", json.dumps(value))
                for kind, value in (("weather", data), ("route", dict(minutes=minutes, km=15)))])

    def inbox(self):
        messages = list(self.w.inbox(P, "", self.now))
        self.assertEqual(self.w.state(P)["orders"][0]["unread"], len(messages))
        self.assertEqual(len(messages), len({text for _, text, _ in messages}))
        self.search.assert_not_awaited()
        return messages

    async def test_midnight_overlap_is_one_departure_but_two_cards_conflict(self):
        from app.standing import checks
        self.now = self.start = int(datetime(2026, 3, 23, 22, 45, tzinfo=personal.ZONE).timestamp())
        self.inputs()
        item = dict(kind="event", title="Probe", place="Ziel", due=self.now+2700, end=self.now+6300)
        cfg = self.d.locations.get(P, "home")[2]
        with patch.object(assistant, "appointments", real_appointments):
            for expected in (1, 0):
                with self.db:
                    personal.save(self.db, P, item)
                result = checks.rain(self.d, P, dict(buffer=10, lead=15), cfg, self.now, {})
                self.assertEqual(len(result.departures), expected)

    async def test_only_departures_need_buffer(self):
        self.w.draft(P, base.RAIN)
        self.w.draft(P, base.RELEASE)
        rain, software = self.w.state(P)["drafts"]
        self.assertTrue(rain["departure"])
        self.assertFalse(software["departure"])
        for value in (0, 60):
            preview = await self.req("watchPreview", dict(draft=rain["token"], buffer=value))
            self.assertIn(f"{value} Minuten Puffer", preview["text"])
        for value in (-1, 61):
            with self.assertRaises(ValueError):
                await self.req("watchPreview", dict(draft=rain["token"], buffer=value))
        preview = await self.req("watchPreview", dict(draft=software["token"]))
        self.assertNotIn("Puffer", preview["text"])
        self.search.assert_not_awaited()

    async def test_unread_changes_in_place_dry_cancelled_and_expired(self):
        original = None
        for risk, minutes in ((60, 25), (60, 25), (80, 25), (80, 27), (0, 27), (85, 27)):
            self.inputs(risk, minutes)
            if original:
                self.assertEqual(bool(self.inbox()), bool(risk))
            await self.w.tick(self.now)
            if risk:
                (ident, text, _), = self.inbox()
                self.assertIn(f"{risk} %", text)
                departure = self.events[0]["due"] - (minutes + 10) * 60
                self.assertIn(personal.stamp(departure)[-5:], text)
                if original:
                    self.assertEqual(ident, original)
                original = ident
            else:
                self.assertFalse(self.inbox())
                original = None
            self.now += 10
        self.events[0]["due"] += 60
        self.inputs(85, 27)
        await self.w.tick(self.now)
        self.assertEqual(len(self.inbox()), 1)
        self.events[0]["place"] = "Entfällt"
        self.assertFalse(self.inbox())
        self.inputs()
        await self.w.tick(self.now)
        self.assertFalse(self.inbox())
        self.events[0]["place"] = "Ziel"
        self.inputs()
        await self.w.tick(self.now)
        self.assertEqual(len(self.inbox()), 1)
        self.now = self.events[0]["due"] - 35 * 60
        self.assertFalse(self.inbox())

    async def test_receipt_survives_forecast_route_and_restart(self):
        self.inputs()
        await self.w.tick(self.now)
        self.assertEqual(len(self.inbox()), 1)
        await self.req("watchRead", dict(id=self.job, code="owner"))
        self.b = self.d.board = Board(self.d)
        for risk in (76, 0, 85):
            self.now += 10
            self.inputs(risk, 27)
            await self.w.tick(self.now)
            self.assertFalse(self.inbox())

    async def test_nearby_departures_have_independent_receipts(self):
        self.events.extend(dict(self.events[0], due=self.start + m * 60) for m in (51, 53))
        self.inputs()
        for minute in range(9):
            self.now = self.start + minute * 60
            if minute == 5:
                self.b = self.d.board = Board(self.d)
            await self.w.tick(self.now)
            self.assertEqual(len(self.inbox()), 1 + (minute >= 1) + (minute >= 3))
        self.assertEqual(sum(r["unread"] for r in self.w.history(self.w.get(P, self.job))), 3)
        self.events.pop(0)
        self.assertEqual(len(self.inbox()), 2)
        self.inputs()
        await self.w.tick(self.now)
        self.assertEqual(len(self.inbox()), 2)
        await self.req("watchRead", dict(id=self.job, code="owner"))
        self.events[0]["due"] += 60
        self.inputs()
        await self.w.tick(self.now)
        self.assertEqual(len(self.inbox()), 1)
        self.events[0]["due"] = self.events[1]["due"]
        self.inputs()
        await self.w.tick(self.now)
        self.assertFalse(self.inbox())
        self.assertIn("unklar", self.w.history(self.w.get(P, self.job))[0]["text"])
