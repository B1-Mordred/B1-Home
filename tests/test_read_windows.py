"""Synthetic local reads. No calendar, speaker or model connection."""
from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app import personal
from app.speakers import commands, dialog, routing


class Windows(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 11, 14, 30, tzinfo=personal.ZONE)
        self.desk = SimpleNamespace(initiative=Mock(), policy=Mock(), db=None)
        self.desk.initiative.private.return_value = False
        self.rows = []
        self.enterContext(patch.object(personal, "items", return_value=self.rows))

    def add(self, title, hour, day=0, hours=0, done=False):
        at = self.now.replace(hour=hour or 0, minute=0) + timedelta(days=day)
        self.rows.append(dict(id=len(self.rows)+1, priority=1, title=title, done=done,
                              kind="event" if hours else "task", due=int(at.timestamp()) if hour is not None else 0,
                              end=int((at+timedelta(hours=hours)).timestamp())))

    def ask(self, phrase, previous=None):
        intent = routing.follow(phrase, ("read", previous)) if previous else commands.parse(phrase)
        return intent, dialog.local_read(self.desk, "Test", intent, int(self.now.timestamp()))

    def test_only_due_day_and_same_scope_for_followup(self):
        self.add("Rückstand", 4, -1)
        self.add("Heute", 0)
        self.add("Erledigt", 8, done=True)
        self.add("Skizze", 12, 1)
        self.add("Probe", 23, 1)
        self.add("Später", 0, 3)
        self.add("Frei", None)
        self.assertEqual(self.ask("Wie viele Aufgaben habe ich noch?")[1], "6 offene Aufgaben.")
        count, answer = self.ask("Wie viele Aufgaben habe ich heute noch?")
        self.assertIn("Eine offene Aufgabe", answer)
        count, answer = self.ask("Und morgen?", count)
        self.assertIn("2 offene Aufgaben", answer)
        listed = self.ask("Welche denn?", count)[1]
        self.assertIn("Skizze", listed)
        self.assertIn("Probe", listed)
        self.assertNotIn("Rückstand", listed)
        count, answer = self.ask("Wie viele Aufgaben habe ich übermorgen?")
        self.assertIn("0 offene Aufgaben", answer)
        self.assertIn("Keine offenen", self.ask("Welche denn?", count)[1])

    def test_remaining_list_matches_count(self):
        for hour in (7, 10, 12, 14, 18):
            self.add("Eintrag" + str(hour), hour, hours=1)
        count, answer = self.ask("Wie viele Termine habe ich heute noch?")
        self.assertIn("noch ein Termin", answer)
        for listed in (self.ask("Welche denn?", count)[1], self.ask("Habe ich heute noch Termine?")[1]):
            self.assertIn("Eintrag18", listed)
            self.assertNotIn("Eintrag7", listed)
            self.assertNotIn("Eintrag14", listed)
        self.assertIn("Eintrag7", self.ask("Welche Termine habe ich heute?")[1])
        self.assertIn("5 Termine", self.ask("Wie viele Termine habe ich heute?")[1])

    def test_overnight_overlap_is_not_a_second_start(self):
        self.add("Spätdienst", 22, hours=3)
        count, answer = self.ask("Wie viele Termine habe ich morgen?")
        self.assertIn("ein Termin", answer)
        for text in (self.ask("Welche Termine habe ich morgen?")[1], self.ask("Welche denn?", count)[1]):
            self.assertIn("Seit 11.01. 22 Uhr 00 bis 12.01. 01 Uhr 00", text)
        self.assertIn("22 Uhr 00 bis 12.01.", self.ask("Welche Termine habe ich heute?")[1])
        self.assertIn("11.01. 22 Uhr 00", self.ask("Was ist mein nächster Termin?")[1])

    def test_next_group_rechecks_access_and_scope(self):
        for i in range(7):
            self.add(f"Farbe{i}", 9+i, 1, 1)
            self.add(f"Auftrag{i}", 9+i, 1)
        for word, label in (("Termine", "Farbe"), ("Aufgaben", "Auftrag")):
            count, _ = self.ask(f"Wie viele {word} habe ich morgen?")
            first, a = self.ask("Welche denn?", count)
            second, b = self.ask("Und die restlichen?", first)
            third, c = self.ask("Die nächsten drei bitte.", second)
            self.assertIn("3 von 7", a)
            self.assertIn("6 von 7", b)
            self.assertEqual((a+b+c).count(label), 7)
            for i in range(7):
                self.assertEqual((a+b+c).count(label + str(i)), 1)
            self.assertIn("Keine weiteren", self.ask("Die nächsten drei", third)[1])
            self.desk.initiative.private.return_value = True
            with self.assertRaises(ValueError):
                self.ask("Die nächsten drei", first)
            self.desk.initiative.private.return_value = False
        self.assertIsNone(routing.follow("Die nächsten drei", None))
