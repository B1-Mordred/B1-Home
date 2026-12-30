"""Synthetic voice-only exceptions must never change the normal inventory ledger's authority."""
import unittest
from unittest.mock import patch

from app import authority
from app.speakers import direct
from test_speakers import Rig


class PersonalInventory(Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.inv = self.d.inventory
        self.d.set_policy(self.p, 4, dict(dict.fromkeys(authority.TOOLS, 2), speakers=4))
        self.before = self.d.policy.view(self.p)
        self.ident = self.register(rights=["inventory", "booking", "context"])
        self.bypass_signal()
        self.h.selection.delay = .001
        self.item = self.create(self.p, "Muttern", "MU3", "Regal A")

    def create(self, project, name, code, place):
        data = dict(name=name, code=code, kind="supply", unit="Stück", amount=8, place=place, minimum=5)
        proof = self.inv.prepare(project, "create", data)
        return self.inv.post(project, "create", data, proof)["id"]

    async def enable(self, *rights):
        view = await (await self.control("list")).json()
        first = view["profiles"][0]
        self.assertEqual(first["id"], self.ident)
        result = await self.control("direct", id=self.ident, rights=list(rights), confirm=True,
                                    revision=first["direct"]["revision"])
        self.assertEqual(result.status, 200)
        self.assertEqual(self.d.policy.view(self.p), self.before)
        await self.arm("browser")

    async def say(self, i, text):
        self.text = text
        return (await (await self.speak(i)).json()).get("answer", "")

    async def proposal(self, i):
        result = await self.say(i, "Buche vier Muttern aus")
        self.assertIn("Regal A", result)
        self.assertEqual(self.inv.get(self.p, self.item)["stock"], 8)
        return "Ich bestätige die Buchung " + result.split("danach ")[1]

    async def test_only_own_stock_even_when_another_project_allows_booking(self):
        other = "Werkstatt"
        self.d.set_policy(other, 4, dict.fromkeys(authority.TOOLS, 4))
        foreign = self.create(other, "Scheiben", "SC3", "Regal B")
        grant = dict(id=foreign, rev=1, project=self.p, mode="book")
        self.inv.post(other, "grant", grant, self.inv.prepare(other, "grant", grant))
        self.assertEqual(self.inv.get(self.p, foreign)["mode"], "book")
        await self.enable("inventory", "booking")
        self.assertIn("Regal A", await self.say(1, "Inventar Muttern"))
        self.assertIn("1 aktive Artikel", await self.say(2, "Mein Inventar"))
        self.assertNotIn("Regal B", await self.say(3, "Inventar Scheiben"))
        self.assertNotIn("danach", await self.say(4, "Buche zwei Scheiben aus"))
        self.assertFalse(self.h.dialog.bookings)
        self.assertEqual(self.inv.get(other, foreign)["stock"], 8)

    async def test_read_only_no_price_batch_or_movement(self):
        await self.enable("inventory")
        with patch("app.inventory.prices.estimate", side_effect=AssertionError("unexpected price inquiry")) as web:
            self.assertIn("Regal A", await self.say(1, "Inventar Muttern"))
            await self.say(2, "Was würde das kosten?")
            self.assertNotIn("danach", await self.say(3, "Buche zwei Muttern aus"))
            web.assert_not_called()
        await self.enable("inventory", "booking")
        self.assertNotIn("danach", await self.say(4, "Reserviere die Stückliste"))
        self.assertFalse(self.h.dialog.bookings)
        self.assertEqual(self.inv.get(self.p, self.item)["stock"], 8)

    async def test_second_proof_required_and_ledger_stays_at_two(self):
        await self.enable("inventory", "booking")
        words = await self.proposal(1)
        self.assertIn("Gebucht", await self.say(2, words))
        self.h.last_words.clear()
        self.assertNotIn("Gebucht", await self.say(3, words))
        self.assertEqual(self.inv.get(self.p, self.item)["stock"], 4)
        self.assertEqual(self.d.policy.view(self.p), self.before)
        with self.assertRaises(ValueError):
            self.inv.prepare(self.p, "out", dict(id=self.item, rev=2, amount=1, place="Regal A"), voice=True)

    async def test_revoked_after_preview_and_renewed_does_not_restore_challenge(self):
        await self.enable("inventory", "booking")
        words = await self.proposal(1)
        await self.enable("inventory")
        await self.enable("inventory", "booking")
        self.assertNotIn("Gebucht", await self.say(2, words))
        self.assertEqual(self.inv.get(self.p, self.item)["stock"], 8)

    async def test_recheck_inside_posting_transaction(self):
        await self.enable("inventory", "booking")
        words = await self.proposal(1)
        allowed = direct.allowed
        rechecked = []

        def verify(ctx, right):
            if right == "booking" and self.inv.db.in_transaction:
                rechecked.append(right)
                return False
            return allowed(ctx, right)

        with patch.object(direct, "allowed", verify):
            self.assertNotIn("Gebucht", await self.say(2, words))
        self.assertTrue(rechecked)
        self.assertEqual(self.inv.get(self.p, self.item)["stock"], 8)
        self.assertEqual(self.inv.get(self.p, self.item)["rev"], 1)
