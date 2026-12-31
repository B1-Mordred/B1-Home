"""Synthetic organizer scenarios without external services."""
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import encoded, letter, t
from app import dayplan, personal as pe


class Organizer(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def test_german_time_and_mail_round_trip(self):
        for phrase,hour,minute in (("9 Uhr",9,0),("09:00 Uhr",9,0),("9.30 Uhr",9,30),("0 Uhr",0,0),("23:59 Uhr",23,59)):
            body=f"Bitte die Unterlagen bis morgen um {phrase} abgeben."
            with self.subTest(phrase=phrase),patch("time.time",return_value=t(23,8)):
                found=(await self.ask("extract",body=body))["suggestions"][0]
                self.assertEqual(found["due"],t(24,hour,minute))
                self.assertIn(phrase,found["timing"])
                await self.act("importMail",files=[encoded(letter(body))])
                archived=(await self.ask("commitments"))["suggestions"][0]
                self.assertEqual(archived["due"],found["due"])
                await self.act("card",item=dict(kind="task",title=found["phrase"],due=found["due"],lead=15))
                saved=pe.items(self.db,self.p)[0]
                self.assertEqual(saved["due"]-saved["lead"]*60,t(24,hour,minute)-900)

    async def test_deadline_before_or_after_meeting_in_text_mail_and_document(self):
        self.d.shelf.enable(self.p)
        for n,body in enumerate(("Bitte nach dem Gespräch um 10:00 bis morgen um 15:00 liefern.",
                                 "Bitte bis morgen um 15:00 liefern, Besprechung heute um 09:00.",
                                 "Bitte morgen nach dem Gespräch um 10:00 spätestens 15:00 liefern.")):
            with self.subTest(body=body),patch("time.time",return_value=t(23,8)):
                with self.db:
                    self.d.shelf.add(self.p,f"Probe{n}.md","1",f"sha{n}",[["Seite 1",body]])
                doc=next(d["id"] for d in self.d.shelf.summary(self.p) if d["name"]==f"Probe{n}.md")
                await self.act("importMail",files=[encoded(letter(body))])
                latest=(await self.ask("commitments"))["suggestions"][0]
                self.assertEqual(latest["due"],t(24,15))
                for source in (dict(doc=doc),dict(body=body),dict(letter=latest["id"])):
                    hint=(await self.ask("extract",**source))["suggestions"][0]
                    self.assertEqual(hint["due"],t(24,15))
                    self.assertIn("15:00",hint["timing"])
        self.assertFalse(pe.items(self.db,self.p))

    def test_multiple_deadlines_never_splice_date_and_clock(self):
        for body in ("Bitte bis morgen um 10:00 prüfen und bis 15:00 senden.",
                     "Bitte bis heute um 10:00 prüfen und bis morgen um 15:00 senden.",
                     "Bitte morgen um 10:00 oder um 15:00 senden."):
            info=dayplan.deadline(body,t(23))
            self.assertEqual(info["due"],0)
            for value in ("10:00","15:00"):
                self.assertIn(value,info["timing"])
        moved="Bitte vom 23.03.2026 auf den 27.03.2026 verschieben."
        self.assertEqual(dayplan.due_date(moved,t(23)),t(27,17))

    def test_separate_meeting_time_is_not_a_delivery_time(self):
        for phrase in ("Bitte bis morgen liefern, Besprechung um 09:00.",
                       "Besprechung um 09:00, bitte bis morgen liefern."):
            self.assertEqual(dayplan.deadline(phrase,t(23))["due"],0)
        self.assertEqual(dayplan.deadline("Bitte bis morgen um 09:00 liefern.",t(23))["due"],t(24,9))

    def test_alternative_dates_and_parts_of_day_stay_open(self):
        for phrase in ("04.01.2027 oder 05.01.2027","04.01.2027 um 9 Uhr oder 05.01.2027",
                       "heute oder alternativ morgen","morgen Mittag","heute Morgen",
                       "morgen früh","morgen am Nachmittag","morgen Abend"):
            with self.subTest(phrase=phrase):
                info=dayplan.deadline("Bitte bis "+phrase+" abgeben.",t(23,8))
                self.assertEqual(info["due"],0)
                self.assertIn("Entwurf",info["timing"])

    def test_only_date_without_time_gets_the_default(self):
        default=dayplan.deadline("Bitte bis morgen liefern.",t(23))
        self.assertIn("Voreinstellung",default["timing"])
        self.assertEqual(default["due"],t(24,17))
        for value in ("morgen vor 12 Uhr","morgen um 24 Uhr","morgen um 9.75 Uhr",
                      "29.03.2026 um 2.30 Uhr","25.10.2026 um 02:15","09.03. um 9 Uhr"):
            with self.subTest(value=value):
                info=dayplan.deadline("Bitte bis "+value+" liefern.",t(23))
                self.assertEqual(info["due"],0)
                self.assertTrue(info["timing"])
        self.assertEqual(dayplan.due_date("Bitte bis morgen um 9 Uhr abgeben.",0),0)
