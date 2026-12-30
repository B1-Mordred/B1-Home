"""Synthetic part numbers and speech. Do not query an inventory or use a real voice."""
import unittest
from unittest.mock import AsyncMock, patch

from app import pixels, public_lookup
from app.protected_text import spoken_secret
from app.speakers import commands, recovery
from test_speakers import Rig


class Numbers(unittest.TestCase):
    def test_inventory_part_vs_account(self):
        for code in ("BME280", "BME208", "BME680"):
            for phrase in (f"Wie viele {code} sind noch auf Lager?", f"Haben wir {code} noch da?"):
                intent = commands.parse(phrase)
                self.assertEqual(intent.name, "inventory")
                self.assertIn(code.casefold(), str(intent).casefold())
        for synthetic in ("DE00000000000000000000", "de 00 ABCD 1234 5678 9012",
                          "xGB00TEST1122TEST33", "AB00 MOCK TEST FAKE", "AB00 t t t 1 t 2 u x s t a b",
                          "BME280 Kennwort", "Code 123456", "Kontakt person@example.invalid"):
            with self.subTest(synthetic=synthetic):
                self.assertTrue(spoken_secret(synthetic))
                self.assertTrue(pixels.SECRET.search(synthetic))
                with self.assertRaises(ValueError):
                    commands.parse(synthetic)
                with self.assertRaises(ValueError):
                    public_lookup.term(synthetic)

    def test_ordinary_number_never_masks_a_second_identifier(self):
        prefix = "Du brauchst 50 Gramm Reis und "
        self.assertFalse(spoken_secret(prefix + "noch 20 Minuten zum Kochen."))
        for extra in ("DE00TESTBANKTESTBANK", "gb 00 abcd efgh ijkl mno", "xDE00 ABC DEF GHI JK LM",
                      "AB00 t t t 1 t 2 u x s t a b", "BME280 sind noch auf Lager", "123456",
                      "Kennwort", "API-Key", "1234-5678-9876", "Test@example.invalid"):
            with self.subTest(extra=extra):
                self.assertTrue(spoken_secret(prefix + extra))
        for bad in ("BME280 und BME680", "AB280", "BME123456", "BME280 12", "BME280 PIN"):
            self.assertTrue(spoken_secret(f"Wie viele {bad} sind noch auf Lager?", part="bme280"))
        for verb in ("Buche", "Reserviere", "Suche nach"):
            with self.assertRaises(ValueError):
                commands.parse(verb + " BME280 aus dem Lager in diesem Raum")

    def test_compact_credentials_and_grouped_codes_are_not_counts(self):
        for phrase in ("Die Geheimzahl lautet 1234 und muss geheim bleiben.",
                       "xnl 00 test 0000 0000 00", "xnl 23 test 1234 5678 90",
                       "xnl 00 Test Bank Beispiel", "xnl 27 Minuten 1234 5678 90", "Code 2485 am Telefon angeben",
                       "Die PIN1234 muss geheim bleiben.", "OTP1234 ist der Code.",
                       "Die Kennung ist 00 ABCD EFGH IJKL"):
            with self.subTest(phrase=phrase):
                self.assertTrue(spoken_secret(phrase))
        for code in ("PIN1234", "OTP1234", "TAN3456", "IBAN1234", "CVV233", "TOKEN123"):
            with self.subTest(code=code):
                for phrase in (f"Wie viele {code} sind noch auf Lager?", f"Haben wir {code} noch da?"):
                    with self.assertRaises(ValueError):
                        commands.parse(phrase)

    def test_compact_access_codes_never_become_public_terms(self):
        for kind in ("Wiederherstellungscode", "Türcode", "Tür-Code", "Tuercode",
                     "Tür\u2011Code", "Tür - Code", "Wiederherstellungs\u2010code", "Tür_Code",
                     "Anmelde Code", "Vertrauenscode", "Geheim - Zahl", "OTP", "PIN"):
            for separator in ("", " "):
                term = kind + separator + "1234"
                with self.subTest(term=term):
                    self.assertTrue(spoken_secret(term))
                    with self.assertRaises(ValueError):
                        public_lookup.term(term)
                    with self.assertRaises(ValueError):
                        commands.parse("Suche im Web nach " + term)
        self.assertEqual(public_lookup.term("Bauteil BME280"), "Bauteil BME280")
        self.assertFalse(spoken_secret("Eine Tür mit Codecs für Sprache."))

    def test_grouping_does_not_change_the_decision_after_a_unit(self):
        units = ("Kilogramm Gramm Milligramm kg mg g Liter Milliliter ml Meter Kilometer km Sekunde Sekunden "
                 "Minute Minuten Stunde Stunden Uhr Tag Tage Woche Wochen Monat Monate Jahr Jahre Grad Euro "
                 "Cent Prozent Stück Portion Portionen").split()
        prefixes = ["Versuch 23 " + unit for unit in units]
        prefixes.extend(("xnl 23 Tage", "xnl 23 Milligramm", "Es bleiben 23 rote Kugeln",
                         "Es sind 23 schöne rote Würfel", "Es sind 23 Knöpfe", "um 12 Uhr", "In 20 Minuten"))
        for prefix in prefixes:
            for tail in ("1234567890", "1234 5678 90", "12 34 56 78 90", "1 2 3 4 5 6 7 8 9 0",
                         "12-34-56-78-90", "12 3 45 67 89 0", "  1234  5678  90", "-1234-5678-90"):
                with self.subTest(prefix=prefix, tail=tail):
                    self.assertTrue(spoken_secret(prefix + " " + tail))
        for phrase in ("Der Versuch dauert 23 Tage und weitere 12 Stunden.",
                       "Es bleiben 23 rote Kugeln nach dem Versuch.", "Für 23 Milliliter genügen zwei Löffel.",
                       "Es sind 23 schöne rote Würfel und 18 grüne Kugeln.",
                       "Nutze für 23 Portionen größere Schüsseln."):
            with self.subTest(phrase=phrase):
                self.assertFalse(spoken_secret(phrase))

    def test_local_repair_does_not_relax_ocr_or_external_queries(self):
        phrase = "Wie viele BME280 sind noch auf Lager?"
        self.assertFalse(spoken_secret(phrase, part="bme280"))
        for text in (phrase, "Du brauchst 50 Gramm Reis pro Portion."):
            self.assertTrue(pixels.SECRET.search(text))
            with self.assertRaises(ValueError):
                public_lookup.term(text)


class SpokenNumbers(Rig, unittest.IsolatedAsyncioTestCase):
    async def test_local_quantity_cannot_be_rephrased_into_a_search(self):
        self.register(rights=["context", "research", "autoWeb"])
        self.front.research_enabled = True
        self.bypass_signal()
        await self.arm()
        self.h.selection.delay = .001
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))) as fetch:
            self.text = "Welche Version hat Firmware 20 beta aktuell?"
            self.assertTrue(pixels.SECRET.search(self.text))
            self.assertFalse(recovery.fresh(self.text, self.p))
            self.assertFalse(recovery.public_question(self.text, self.p))
            self.assertEqual((await self.speak(1)).status, 403)
            self.text = "Die Fahrt dauert 30 Minuten bis zum Bahnhof. Was bedeutet das?"
            self.assertTrue(pixels.SECRET.search(self.text))
            self.up.message = {"content": "Der Zug kommt später an."}
            with patch("app.speakers.recovery.fresh", side_effect=AssertionError("no conversion")):
                self.assertEqual((await (await self.speak(2)).json())["answer"], self.up.message["content"])
            self.assertEqual(len(self.up.requests), 1)
            fetch.assert_not_awaited()

    async def test_number_and_word_pairs_in_voice_and_history(self):
        person = self.register(rights=["context"])
        self.bypass_signal()
        await self.arm()
        cases = (
            ("Wie viel Reis brauche ich pro Portion?", "Du brauchst 50 Gramm Reis pro Portion.", "50", "fünfzig"),
            ("Wie viel Zeit spare ich?", "Du sparst 15 Minuten mit der schnelleren Linie.", "15", "fünfzehn"),
            ("Wie lange dauert die Fahrt?", "Die Fahrt dauert 35 Minuten und endet am Bahnhof.", "35", "fünfunddreißig"),
            ("Wie viel Reis brauche ich insgesamt?", "Dafür sind 240 Gramm Reis erforderlich.", "240", "zweihundertvierzig"),
            ("Wie viele rote Kugeln bleiben übrig?", "Es bleiben 13 rote Kugeln in der Schachtel.", "13", "dreizehn"),
        )
        clip = 0
        for question, reply, digits, word in cases:
            for answer in (reply, reply.replace(digits, word)):
                clip += 1
                self.h.last_words.clear()
                self.text = question
                self.up.message = {"content": answer}
                res = await self.speak(clip)
                self.assertEqual(res.status, 200, answer)
                self.assertEqual((await res.json())["answer"], answer)
                turns = self.h.dialog.history[self.p, person, "browser/0"][1]
                self.assertEqual(turns[-1], (question, answer))
        self.assertEqual(len(self.up.requests), clip)
