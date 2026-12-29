"""Fresh inventory receipts, including personal speech and reservations."""
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis11 as base
from app import webreports
from app.standing import checks

STOCK = "Behalte meinen Filamentvorrat im Auge."


class PersonalStock(base.voice.base.Rig, unittest.IsolatedAsyncioTestCase):
    talk = base.Authenticated.talk
    token = base.Authenticated.token
    enable = base.Authenticated.enable
    make = base.Authenticated.make

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = .001
        self.bypass_signal()
        self.index = self.number = 0
        self.d = self.front.desk
        self.s = self.front.sessions[self.sid]
        self.w = self.d.board.standing
        self.enterContext(patch.object(self.w, "busy", return_value=False))
        self.search = self.enterContext(patch.object(webreports, "report"))
        await self.enable(["delegation", "inventory", "context"])
        created = await self.apply("create", code="PLA", name="Filament", kind="supply",
                                   unit="Stück", minimum=10, amount=6, place="Regal")
        self.item = created["id"]
        self.assertIn("Entwurf", await self.talk(STOCK))
        draft, = self.w.state(self.p)["drafts"]
        self.job = await self.make(dict(draft=draft["token"], quiet=True))
        await self.w.tick()

    async def apply(self, verb, **data):
        inv = self.d.inventory
        if verb != "create":
            data.update(id=self.item, rev=inv.get(self.p, self.item)["rev"])
        pre = inv.request(self.p, self.s, dict(verb=verb, value=data))
        return await self.d.confirm(self.p, self.s, dict(token=pre["token"], code=self.code))

    def check_balance(self, free):
        messages = list(self.w.inbox(self.p, self.person, int(time.time())))
        count = int(free < 10)
        self.assertEqual(self.w.state(self.p)["orders"][0]["unread"], count)
        self.assertEqual(len(messages), count)
        if count:
            self.assertIn(f"{10 - free} Stück fehlen", messages[0][1])
            self.assertIn(f"Frei {free} Stück", messages[0][1])
            self.assertIn("Mindestbestand 10 Stück", messages[0][1])
        self.assertFalse(list(self.w.inbox(self.p, "other", int(time.time()))))
        self.search.assert_not_awaited()

    async def test_stock_changes_then_voice_after_recovery(self):
        self.check_balance(6)
        for amount in (3, 12, 8, 11):
            await self.apply("count", amount=amount, place="Regal")
            await self.w.tick()
            self.check_balance(amount)
        self.assertIn("keine neuen", await self.talk("Lies meine Auftragshinweise vor"))
        history = self.w.history(self.w.get(self.p, self.job))
        self.assertFalse(any(row["unread"] for row in history))
        for shortage in (4, 7, 2):
            self.assertTrue(any(f"{shortage} Stück fehlen" in row["text"] for row in history))

    async def test_reservation_and_release_before_next_tick(self):
        await self.apply("count", amount=12, place="Regal")
        self.check_balance(12)
        await self.w.tick()
        await self.apply("reserve", amount=5)
        await self.w.tick()
        self.check_balance(7)
        await self.apply("reserve", amount=0)
        self.check_balance(12)
        self.cap(0)
        self.assertFalse(list(self.w.inbox(self.p, self.person, int(time.time()))))
        self.search.assert_not_awaited()

    async def test_discarded_price_check_is_not_evidence_of_replenishment(self):
        self.check_balance(6)
        item = self.d.inventory.get(self.p, self.item)
        offer = dict(kind="offers", public="PLA", query="PLA Preis Versand")
        with patch.object(checks, "current", return_value=dict(item, rev=item["rev"] + 1)):
            result = await checks.inventory_check(self.d, self.p, offer, item, {}, AsyncMock(return_value=[]))
        self.assertIn("verworfen", result.text)
        with self.d.db:
            self.w.record_stock(self.w.get(self.p, self.job), result, int(time.time()))
        self.check_balance(6)
