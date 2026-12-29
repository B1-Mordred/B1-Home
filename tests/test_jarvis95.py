"""JARVIS 9.5 end-to-end dialogue regressions. All data and voiceprints are synthetic."""
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis90 as base
from test_speakers import Rig, block
from app.inventory import commands as stock
from app.speakers import commands


class Dialogue(Rig,unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d=self.front.desk
        self.inv=self.d.inventory
        self.s=self.front.sessions[self.sid]

    draft=base.Suite.draft
    apply=base.Suite.apply
    create=base.Suite.create
    node=base.Suite.node
    say=base.Suite.say
    setup_voice=base.Suite.setup_voice
    row=base.Suite.row
    meta=base.Suite.meta

    async def chat(self,prompt):
        response=await self.post("chat",prompt=prompt)
        return await response.text()

    async def test_real_paraphrases_stay_in_the_right_domain(self):
        for question,op in [
                ("Was brauche ich noch für mein Projekt?","plan"),
                ("Wie viele M3-Schrauben brauche ich noch für die Montierung?","enough"),
                ("Wie viele M3-Schrauben sind noch frei?","lookup"),
                ("Und wie viele sind schon reserviert?","again"),
                ("Wo liegen die beiden anderen?","again")]:
            with self.subTest(question=question):
                intent=commands.parse(question)
                self.assertEqual((intent.name,intent.arg),("inventory",op))

    async def test_no_article_or_code_confusion(self):
        await self.create(name="BME280",code="SENSOR",amount=2)
        for text in ("Haben wir noch einen BME280?","Habe ich noch einen B M E 280?"):
            with self.subTest(text=text):
                self.assertIn("2 Stück",await self.chat(text))
        self.assertNotIn("Regal A",await self.chat("Haben wir noch einen BME281?"))

    async def test_project_not_household_basket(self):
        model=self.node(self.p,"M3-Schrauben",0,10)
        ident=await self.create(minimum=0)
        await self.apply("link",id=ident,rev=1,model=model,node="M3-Schrauben")
        await self.create(name="Batterien",code="BAT-A",amount=0,minimum=4)
        for text in ("Was fehlt für mein Projekt?","Was brauche ich noch für mein Projekt?"):
            result=await self.chat(text)
            self.assertIn("2 Stück M3-Schrauben",result)
            self.assertNotIn("Batterien",result)

    async def test_voice_correction_replaces_challenge(self):
        await self.setup_voice(["inventory","context","booking"])
        first=await self.say(1,"Reserviere vier M3X")
        second=await self.say(2,"Nimm doch nur zwei statt vier.")
        self.assertIn("auf 2 Stück",second)
        self.assertNotEqual(first.split("danach ")[1],second.split("danach ")[1])
        self.assertEqual(self.row()["mine"],0)
        self.assertIn("Gebucht",await self.say(3,"Ich bestätige die Buchung "+second.split("danach ")[1]))
        self.assertEqual(self.row()["mine"],2)

    async def test_inventory_and_calendar_do_not_overwrite_each_other(self):
        await self.setup_voice(["inventory","calendar","context"])
        await self.say(1,"Inventar M3X")
        await self.say(2,"Wie viele Termine habe ich heute noch?")
        self.assertIn("Regal A",await self.say(3,"Und wo liegen die Schrauben von vorhin?"))
        self.assertIn("morgen",await self.say(4,"Und die Termine morgen?"))
        self.assertFalse(self.h.dialog.history)

    async def test_two_objects_can_survive_another_question(self):
        await self.setup_voice(["inventory","context","calendar"])
        await self.create(code="BME280",name="Fühler",place="Werkbank")
        await self.say(1,"Inventar M3X")
        await self.say(2,"Inventar BME280")
        await self.say(3,"Wie viele Termine habe ich heute?")
        await self.say(4,"Was ist eine Banane?")
        self.assertIn("Regal A",await self.say(5,"Wo liegen die Schrauben von vorhin?"))
        self.assertIn("Werkbank",await self.say(6,"Wo liegen die Sensoren von vorhin?"))
        self.assertNotIn("Regal A",str(self.up.requests))
        self.assertNotIn("Werkbank",str(self.up.requests))

    async def test_combination_only_permitted_local_reads(self):
        from app.speakers import routing
        text="Welche Termine habe ich heute und was sind meine offenen Aufgaben und haben wir noch M3-Schrauben?"
        await self.setup_voice(["inventory","context","calendar","tasks"])
        self.assertEqual(len(routing.plan(text)),3)
        for result in (await self.chat(text),await self.say(1,text)):
            self.assertIn("Termin",result)
            self.assertIn("Aufgabe",result)
            self.assertIn("Regal A",result)
        self.assertIn("Termin",await self.say(2,"Und die Termine morgen?"))
        self.assertIn("arg='morgen'",str(self.h.dialog.references))
        self.assertFalse(self.up.requests)
        for unsafe in ("Termine heute und reserviere vier M3X","Weitere Aufgaben und buche zwei aus",
                       "Stückliste und suche im Web nach Schrauben"):
            self.assertFalse(routing.plan(unsafe))

    async def test_combined_read_missing_right_for_last_step_reads_nothing(self):
        await self.setup_voice(["context","inventory"])
        with patch("app.inventory.commands.read",side_effect=AssertionError("preflight failed")):
            res=await self.say(1,"Inventar M3X und welche Termine habe ich heute?")
            self.assertNotIn("Regal A",res)
            self.assertIn("Leserechte",res)
            self.assertFalse(self.up.requests)

    async def test_select_switch_and_recheck(self):
        await self.create()
        await self.create(name="M4-Schrauben",code="M4X",place="Box B")
        result=await self.chat("Haben wir noch Schrauben?")
        self.assertIn("Welchen Artikel",result)
        self.assertIn("Regal A",await self.chat("Die ersten."))
        self.assertIn("Box B",await self.chat("Nein, die anderen."))
        self.assertFalse(self.up.requests)
        await self.chat("Inventar Schrauben")
        await self.apply("reserve",id=1,rev=1,amount=1)
        self.assertIn("geändert",await self.chat("Die zweiten"))

    async def test_spoken_inventory_reference_also_checks_similar_codes(self):
        await self.setup_voice(["inventory","context","booking"])
        await self.create(code="BME280",name="Fühler",place="Werkbank")
        await self.create(code="BME208",name="Adapter",place="Tisch")
        self.assertIn("Werkbank",await self.say(1,"Inventar Fühler"))
        self.assertIn("Tisch",await self.say(2,"Inventar Adapter"))
        self.assertIn("Werkbank",await self.say(3,"Wo liegen die Fühler von vorhin?"))
        reply=await self.say(4,"Wo liegen die BME280 von vorhin?")
        self.assertIn("Welchen Artikel",reply)
        self.assertNotIn("Werkbank",reply)
        self.assertNotIn("Tisch",reply)
        self.assertFalse(self.h.dialog.bookings or self.up.requests)

    async def test_both_part_numbers_exist_clarify_before_voice_read_or_draft(self):
        await self.setup_voice(["inventory","context","booking"])
        await self.create(code="BME280",name="Fühler",place="Werkbank")
        await self.create(code="BME208",name="Adapter",place="Tisch")
        for i,term in enumerate(("BME280","B M E 2 0 8","BME 208"),1):
            reply=await self.say(i,"Inventar "+term)
            self.assertIn("Welchen Artikel",reply)
            self.assertIn("BME280",reply)
            self.assertIn("BME208",reply)
            self.assertNotIn("Werkbank",reply)
            self.assertNotIn("Tisch",reply)
        self.assertIn("Werkbank",await self.chat("Inventar BME280"))
        for i,term in enumerate(("BME280","BME208","BME281"),10):
            reply=await self.say(i,"Reserviere zwei "+term)
            self.assertNotIn("danach",reply)
            self.assertFalse(self.h.dialog.bookings)
        self.assertFalse(self.up.requests)
        self.assertFalse(any(row["mine"] for row in self.inv.items(self.p)))

    async def test_typo_only_for_read_clarification(self):
        await self.setup_voice(["inventory","context","booking"])
        self.assertIn("Welchen Artikel",await self.say(1,"Inventar M3-Schraubn"))
        self.assertNotIn("danach",await self.say(2,"Reserviere zwei M3-Schraubn"))
        first=await self.say(3,"Reserviere vier M3X")
        second=await self.say(4,"Nimm doch nur zwei")
        self.assertIn("auf 2 Stück",second)
        self.assertNotIn("Gebucht",await self.say(5,"Ich bestätige die Buchung "+first.split("danach ")[1]))
        self.assertEqual(self.row()["mine"],0)

    async def project(self):
        import time
        from app.partner import twin
        models={}
        for name, qty in (("Schrauben",10),("Muttern",4)):
            models[name]=twin.node(self.d,self.p,dict(name=name,value="3",unit="mm",
                area="Mechanik",reason="Test",stock=0,need=qty))
        with self.d.db:
            model=twin.save(self.d.db,self.p,models,"Test",int(time.time()))
        other=await self.create(name="Muttern",code="MUT",minimum=0)
        for ident,name in ((1,"Schrauben"),(other,"Muttern")):
            await self.apply("link",id=ident,rev=self.inv.get(self.p,ident)["rev"],model=model,node=name)
        return other

    async def test_weekend_combines_calendar_and_bom_then_reserves(self):
        await self.setup_voice(["context","inventory","booking","partner","calendar"])
        other=await self.project()
        with patch("app.webreports.report",AsyncMock(side_effect=AssertionError("local only"))):
            reply=await self.say(1,"Kann ich am Wochenende mein Projekt fertigbauen?")
            self.assertIn("Kalender",reply)
            self.assertIn("2 Stück M3-Schrauben",reply)
            draft=await self.say(2,"Reserviere schon mal das vorhandene Material")
            self.assertIn("danach",draft)
            self.assertEqual([self.inv.get(self.p,i)["mine"] for i in (1,other)],[0,0])
            result=await self.say(3,"Ich bestätige die Buchung "+draft.split("danach ")[1])
            self.assertIn("2 Positionen",result)
            self.assertEqual([self.inv.get(self.p,i)["mine"] for i in (1,other)],[8,4])
            self.assertFalse(self.up.requests)

    async def test_no_calendar_grant_no_calendar_result_or_partial_posting(self):
        await self.setup_voice(["context","inventory","booking","partner"])
        other=await self.project()
        self.assertIn("Kalenderfreigabe",await self.say(1,"Kann ich am Wochenende mein Projekt fertigbauen?"))
        draft=await self.say(2,"Reserviere die Stückliste")
        await self.apply("reserve",id=other,rev=self.inv.get(self.p,other)["rev"],amount=2)
        result=await self.say(3,"Ich bestätige die Buchung "+draft.split("danach ")[1])
        self.assertNotIn("Gebucht",result)
        self.assertEqual(self.inv.get(self.p,1)["mine"],0)
        self.assertEqual(self.inv.get(self.p,other)["mine"],2)
        self.assertFalse(self.h.dialog.bookings)

    async def test_alternatives_are_not_automatic(self):
        ident=await self.create()
        alt=await self.create(name="Zylinderschraube",code="ZYL",minimum=0)
        with self.assertRaises(ValueError):
            self.draft("catalog",**self.meta(alternatives=[ident]))
        await self.apply("catalog",**self.meta(alternatives=[alt]))
        await self.project()
        self.assertIn("2 × Zylinderschraube",await self.chat("Welche Alternativen gibt es im Lager?"))
        self.assertEqual(self.inv.get(self.p,alt)["mine"],0)
        self.assertEqual(self.inv.get(self.p,ident)["gap"],2)

    async def test_calibration_diagnosis_is_channel_scoped(self):
        await self.setup_voice(["context","inventory"])
        self.h.quality.record(self.p,"browser/0","transcript")
        self.assertIn("Worte",await self.say(1,"Warum hast du gerade nicht auf mich reagiert?"))
        self.assertIn("kein erkannter Fehler",await self.say(2,"Warum hast du nicht geantwortet?",device=True))
        await self.say(3,"Inventar M3X")
        await self.say(4,"Wie spät ist es?")
        details=(await (await self.control("list")).json())["quality"]
        self.assertIn(3,[c["samples"] for c in details["calibration"]])
        self.assertNotIn("browser/0",str(details))
        self.assertNotIn("M3X",str(details))
        self.h.lock()
        self.assertFalse(self.h.quality.last)
        self.assertEqual(self.h.selection.calibration.report(),[])

    async def test_verified_short_playback_keeps_final_text_and_no_raw_directive(self):
        await self.setup_voice(["context","preferences","expression"])
        await self.say(1,"Merke dir langsamere Sprache")
        self.text="Erkläre mir die Farbe der Banane."
        first="Die gelbe Farbe stammt von Carotinoiden."
        full=first+" Beim Reifen wird das Chlorophyll abgebaut."
        self.up.message={"content":"Geheimer Entwurf.</think>"+full}
        res=await self.client.post("/api/voice-command",data=block(2),headers={
            **self.origin,"X-B1-Voice":self.h.serial,"X-B1-Brief":"1"})
        data=await res.json()
        self.assertEqual((data["answer"],data["fullAnswer"]),(first,full))
        self.assertNotIn("Entwurf",str(data))
        self.assertIn(full,str(self.h.dialog.history))
        self.assertNotIn("langsamere sprache",str(self.up.requests).lower())

    async def test_long_text_kept_in_browser_past_speech_limit(self):
        await self.setup_voice(["context"])
        full="Ein längerer Satz zur Farbe einer Banane. "*17+"Das Ende."
        self.up.message={"content":"Entwurf.</think>"+full}
        res=await (await self.speak(1)).json()
        self.assertLessEqual(len(res["answer"]),380)
        self.assertEqual(res["fullAnswer"],full)
        self.assertTrue(full.startswith(res["answer"]))


class Offline(unittest.IsolatedAsyncioTestCase):
    async def test_mic_arbitration_ties_favor_verified_followup(self):
        import asyncio
        from app.speakers.acoustics import Selection
        pick=Selection(.005)
        raw=b"\0"*16000+b"\x00\x0f\x00\xf1"*24000
        accepted=await asyncio.gather(pick.enter("term/hall/ab",raw),
                                      pick.enter("browser/0",raw,priority=True))
        self.assertEqual(accepted,[False,True])
        self.assertNotIn("hall",str(pick.calibration.report()))

    async def test_adaptive_filter_and_empty_retry_no_effect(self):
        import numpy as np
        from app.speakers.model import attenuate
        from app.speakers.transcript import recover
        t=np.arange(16000)/16000
        voice=.08*np.sin(t*np.pi*440)*(t<.62)
        background=.012*np.sin(t*np.pi*2000)
        filtered=attenuate(voice+background)
        self.assertEqual(len(t),len(filtered))
        self.assertLess(np.std(filtered[-4000:]),np.std(background[-4000:])*.75)
        for text,ok in (("Timer fünf Minuten",False),("Suche im Web nach Optik",False),
                        ("Wie spät ist es?",True),("Reserviere vier Schrauben",False)):
            worker=AsyncMock(return_value={"text":text})
            result=await recover(worker,((voice+background)*32767).astype("<i2").tobytes())
            self.assertEqual(bool(result["text"]),ok)
            self.assertEqual(worker.await_count,1)

    def test_automatic_practice_includes_all_ten_checks(self):
        from app.speakers.diagnostics import practice
        self.assertEqual(practice(),dict(total=10,passed=10,failed=[]))

    def test_delivery_conflict_shipping_and_staleness(self):
        from app.inventory.prices import compare_offers
        entry=(1,3,3,"Schraube M3","")
        row=base.offers()["sources"][0]
        rows=[dict(row,excerpt=row["excerpt"]+" Lieferzeit 2–4 Werktage. Länge 10 mm."),
            dict(row,url="https://two.example/part",excerpt="3 EUR pro Stück, versandfrei. Länge 10 mm."),
            dict(row,url="https://old.example/",excerpt="1 EUR pro Stück, versandfrei. Stand 01.01.2015"),
            dict(row,url="https://unknown.example/",excerpt="1 EUR pro Stück.")]
        prices,note=compare_offers(entry,rows,{"Länge":"10 mm"})
        self.assertIn("Übereinstimmung",note)
        self.assertEqual([o[0] for o in prices],[8,9])
        self.assertIn("2–4 Werktage",prices[0][2]["delivery"])
        self.assertIn("offen",prices[1][2]["delivery"])
        prices,note=compare_offers(entry,rows,{"Länge":"15 mm"})
        self.assertEqual(prices,[])
        self.assertIn("Abweichung",note)
