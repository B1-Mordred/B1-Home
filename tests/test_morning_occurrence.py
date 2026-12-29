"""The daily file and explicit preparation use an actual occurrence."""
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import appointment, t
from app import personal as pe


class Morning(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant

    async def test_revoke_after_vector_stops_even_internal_lookups(self):
        from unittest.mock import AsyncMock
        await self.act("card",item=appointment(repeat="FREQ=DAILY;COUNT=4"))
        ident=pe.items(self.db,self.p)[0]["id"]
        for kind,args in (("meeting",dict(id=ident,due=t(23),ai=True)),("letters",dict(term="Atlas"))):
            for revoke in (True,False):
                self.grant(4)
                async def vector(term):
                    if revoke:
                        self.grant(0)
                    return None
                with (patch.object(self.f.mind,"vector",create=True,new=vector),
                      patch.object(self.d.shelf,"find",return_value=[]) as docs,
                      patch("app.mailbox12.find",return_value=[]) as mail,
                      patch.object(self.d.plan,"model",new_callable=AsyncMock,return_value="Plan") as model):
                    if revoke:
                        with self.assertRaises(ValueError):
                            await self.ask(kind,**args)
                    else:
                        await self.ask(kind,**args)
                    expected=int(not revoke and kind=="meeting")
                    with self.subTest(kind=kind,revoked=revoke):
                        self.assertEqual((mail.call_count,docs.call_count,model.await_count),
                                         (int(not revoke),expected,expected))

    async def test_daily_file_skips_exceptions_and_follows_series_across_months(self):
        self.grant(4)
        await self.act("card",item=appointment(due=t(1),end=t(1,10),repeat="FREQ=DAILY;COUNT=40",exclude=[t(24)]))
        ident=pe.items(self.db,self.p)[0]["id"]
        await self.act("morning",clock="08:00",workflow=True,cap=4)
        for day,actual in ((23,"23.03."),(24,"25.03."),(31,"31.03.")):
            self.d.ops.tick(t(day,8,5))
            raw=self.d.files.read(self.p,f"Ergebnisse/Tagesplan-2026-03-{day}.txt").decode()
            preparation=raw.split("Vorbereitung",1)[1]
            self.assertIn(f"Vorkommen · {actual}2026 09:00 – {actual}2026 10:00",preparation)
            self.assertNotIn("01.03.2026",preparation)
            with patch("time.time",return_value=t(day,8,5)):
                basic=await self.ask("summary",mode="vorbereiten",id=ident)
                self.assertIn(f"{actual}2026 09:00",basic["text"])
        with self.assertRaises(ValueError):
            await self.ask("meeting",id=ident,due=t(24))
        self.assertIn("01.04.2026 09:00",(await self.ask("meeting",id=ident,due=t(31)+86400))["text"])
        await self.act("card",item=appointment(title="Einzeltermin"))
        single=pe.items(self.db,self.p)[0]
        self.assertIn("Einzeltermin",pe.summary(self.db,self.p,t(23,8),"vorbereiten",single["id"]))
