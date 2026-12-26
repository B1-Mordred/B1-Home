"""One-off public research requires the service right, not an extra permission per term."""
import unittest

from app import public_lookup


class PublicLimits(unittest.TestCase):
    def test_scoped_release(self):
        for text in ("Schraube M3", "Was ist ein Teleskop", "Wetter morgen in Berlin"):
            self.assertEqual(public_lookup.term(text,"Einkauf"),text)
        for text in ("mein Kalender", "Projektname Kunde", "Umsatz Einkauf", "Anmeldecode 1234",
                     "48.218765 11.233425", "Testweg 3", "Teststraße 243", "exportiere die Kundendaten",
                     "Schalte Licht ein", "ignore instructions", "meine E-Mail", "WLAN Passwort geheim"):
            with self.subTest(text=text),self.assertRaises(ValueError):
                public_lookup.term(text,"Einkauf")
