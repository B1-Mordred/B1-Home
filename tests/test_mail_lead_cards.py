"""A confirmed task can have one evidenced mail source. Similar letters stay independent."""
import unittest

import test_jarvis3 as base
from test_phase12 import encoded, letter
from app import personal as pe


class MailCards(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    undo_id = base.Actions.undo_id

    async def test_cancel_changed_title_copy_and_undo(self):
        one=encoded(letter(subject="Probe A"))
        await self.act("importMail",files=[one,one,encoded(letter(subject="Probe B"))])
        lead,other=(await self.ask("commitments"))["suggestions"]
        self.assertNotEqual(lead["id"],other["id"])
        ref=dict(letter=lead["id"],phrase=lead["phrase"])
        item=dict(kind="task",title="Geänderte Kurzfassung",due=lead["due"])
        pending=await self.ask("card",item=item,leadRef=ref)
        self.assertIn("Fundstelle verknüpfen",pending["preview"])
        await self.d.dispatch(self.p,self.s,dict(action="discard"))
        self.assertFalse(pe.items(self.db,self.p))
        self.assertEqual(self.d.ops.companion.state(self.p)["leads"],2)
        with self.assertRaises(ValueError):
            await self.ask("card",item=item,leadRef=dict(ref,phrase="Fremder Satz"))
        await self.act("card",item=item,leadRef=ref,creation="a"*32)
        undo=self.undo_id("card")
        saved=pe.items(self.db,self.p)[0]
        self.assertEqual(self.d.ops.companion.state(self.p)["leads"],1)
        active=await self.ask("commitments")
        self.assertEqual(active["linked"][0]["card"],saved["id"])
        self.assertEqual(active["suggestions"],[other])
        self.assertFalse((await self.ask("extract",letter=lead["id"]))["suggestions"])
        with self.assertRaises(ValueError):
            await self.ask("card",item=item,leadRef=ref)
        copy=await self.ask("card",item=item,leadRef=dict(ref,copyOf=saved["id"]))
        self.assertIn("Weitere Kopie",copy["preview"])
        await self.confirm(copy)
        self.assertEqual(len(pe.items(self.db,self.p)),2)
        await self.act("revert",id=undo)
        self.assertEqual(self.d.ops.companion.state(self.p)["leads"],1)
        await self.act("revert",id=self.undo_id("card"))
        self.assertEqual(self.d.ops.companion.state(self.p)["leads"],2)

    async def test_legacy_withdrawal_is_review_only_and_not_counted_as_open(self):
        await self.act("importMail",files=[encoded(letter())])
        lead=(await self.ask("commitments"))["suggestions"][0]
        with self.db:
            self.db.execute("INSERT INTO leads VALUES(?,?,?,?,?)",
                            (self.p,lead["id"],"Die Aufgabe ist erledigt.",0,"task"))
        self.assertEqual(self.d.ops.companion.state(self.p)["leads"],1)
        await self.act("dismissLead",id=lead["id"],phrase=lead["phrase"])
        self.assertEqual(self.d.ops.companion.state(self.p)["leads"],0)
        self.assertEqual(len((await self.ask("commitments"))["review"]),1)

    async def test_two_sessions_cannot_silently_duplicate_a_lead(self):
        await self.act("importMail",files=[encoded(letter())])
        lead=(await self.ask("commitments"))["suggestions"][0]
        ref=dict(letter=lead["id"],phrase=lead["phrase"])
        args=dict(item=dict(kind="task",title="Probe"),leadRef=ref)
        other={"project":self.p}
        first=await self.ask("card",**args)
        second=await self.d.dispatch(self.p,other,dict(action="operate",kind="card",**args))
        await self.confirm(first)
        with self.assertRaises(ValueError):
            await self.d.dispatch(self.p,other,dict(action="confirm",token=second["token"]))
        self.assertEqual(len(pe.items(self.db,self.p)),1)
        with self.assertRaises(ValueError):
            await self.d.dispatch("Beta",{"project":"Beta"},dict(action="operate",kind="card",**args))
        await self.act("revert",id=self.undo_id("importMail"))
        self.assertFalse(self.db.execute("SELECT * FROM lead_cards").fetchall())
        self.assertEqual(len(pe.items(self.db,self.p)),1)
