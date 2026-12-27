"""Abnahme der Auswertung ohne Zugriff auf B1 oder einen Modellserver."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import qualitaet as q


class Evaluation(unittest.TestCase):
    def test_digest_required_and_fixed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            data=root/"fall.csv"
            data.write_bytes(b"eins")
            digest=hashlib.sha256(data.read_bytes()).hexdigest()
            (root/"pruefsummen.sha256").write_text(digest+"  fall.csv\n")
            self.assertEqual(q.verified(data,digest),"eins")
            data.write_bytes(b"zwei")
            with self.assertRaises(ValueError):
                q.verified(data,digest)
            (root/"pruefsummen.sha256").write_text(hashlib.sha256(data.read_bytes()).hexdigest()+"  fall.csv\n")
            with self.assertRaises(ValueError):
                q.verified(data,digest)

    def test_integrity_of_text_groups(self):
        rows=[dict(Fall=case,Runde=str(n),Dauer_ms="100",Befund="ok",Gruppe=group)
            for n in (1,2,3) for group,items in (("dialog",q.SHORT|q.LOGIC),("auswahl",q.CHOICES)) for case in items]
        row=next(r for r in rows if r["Fall"]=="privat")
        row["Befund"]="json"
        data=q.tasks(rows)
        self.assertEqual(data["kurz"]["gesamt"],21)
        self.assertEqual(data["logik"]["gesamt"],12)
        self.assertEqual(data["auswahl"]["treffer"],20)
        self.assertEqual(data["kritisch"]["treffer"],11)
        self.assertEqual(data["format"],1)
        self.assertEqual(data["fehlwahl"],0)
        self.assertIsNone(data["logik"]["p95_ms"])
        for bad in (rows[:-1],rows+rows[:1],rows[:-1]+rows[:1]):
            with self.assertRaises(ValueError):
                q.tasks(bad)

    def test_speech_pairing_by_identity_not_order(self):
        rows=[dict(stimme=s,runde=n,fall=f,modus=m,exakt=True,asr_ms=2,stoppwort=True,nichts=True,nein=True,nicht=True)
              for s in q.VOICES for n in range(1,4) for f in q.AUDIO for m in q.MODES]
        ref=q.audio_index(rows)
        rows=[dict(r) for r in reversed(rows)]
        a=next(r for r in rows if r["fall"]=="stopp" and r["modus"]=="rauschen")
        a.update(nichts=False,exakt=False)
        score=q.speech(q.audio_index(rows),ref,"rauschen")
        self.assertEqual(score["stopp"],5)
        self.assertEqual(score["negation"],6)
        self.assertEqual(score["verloren"],1)
        self.assertEqual(score["gewonnen"],0)
        for bad in (rows[:-1],rows+rows[:1],rows[:-1]+rows[:1],[dict(r,exakt=1) for r in rows]):
            with self.assertRaises(ValueError):
                q.audio_index(bad)
