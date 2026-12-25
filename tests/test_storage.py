import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from app import storage, memory
from deploy import backup
from app.initiative.settings import SCHEMA
from app.delegation.spec import SCHEMA as BOARD


@unittest.skipUnless(storage.cipher,"SQLCipher im Docker-Image")
class Vault(unittest.TestCase):
    def test_upgrade_export_and_restore(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            key=base/"master"
            key.write_text("ac"*32)
            for name in ("keys","state","backups"):
                (base/name).mkdir()
            (base/"keys/login").write_bytes(b"privat")
            env=base/"env"
            env.write_bytes(b"SETTINGS=LOCAL")
            dbpath=base/"state/memory.sqlite"
            store=memory.Store(base/"state")
            store.entry("abc","fact","Mein Lieblingsprojekt ist B1")
            store.close()
            self.assertTrue(storage.plain(dbpath))
            with closing(storage.connect(dbpath,master=key,rows=True)) as db:
                self.assertEqual(db.execute("SELECT * FROM items").fetchone()["project"],"abc")
                db.executescript(memory.SCHEMA)
                db.executescript(SCHEMA+BOARD)
                with db:
                    db.execute("INSERT INTO mandates(project,state,spec) VALUES('abc','Bereit','Druckteil kontrollieren')")
                    db.execute("INSERT INTO mandate_runs(project,files) VALUES('abc','Ausgabedatei')")
                    db.execute("INSERT INTO initiative VALUES('abc',1,0,'{}',0)")
                    db.execute("INSERT INTO initiative_voice VALUES('abc','demo','{}')")
                    db.execute("INSERT INTO initiative_rules(project,kind,data) VALUES('abc','goal','Testziel')")
            self.assertFalse(storage.plain(dbpath))
            self.assertNotIn(b"Lieblingsprojekt",dbpath.read_bytes())
            self.assertNotIn(b"Testziel",dbpath.read_bytes())
            self.assertNotIn(b"Druckteil kontrollieren",dbpath.read_bytes())
            with patch.multiple(backup,root=base,dest=base/"backups",settings=env),patch.object(storage,"MASTER",key):
                backup.snapshot()
                snap=next((base/"backups").iterdir())
                self.assertNotIn(b"SETTINGS", (snap/"secrets.sqlite").read_bytes())
                dbpath.unlink()
                env.write_bytes(b"NEW")
                backup.restore(snap.name)
                self.assertEqual(env.read_bytes(),b"SETTINGS=LOCAL")
                with closing(storage.connect(dbpath,master=key)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],1)
                    self.assertEqual(db.execute("SELECT active FROM initiative").fetchone()[0],0)
                    self.assertEqual(db.execute("SELECT state FROM mandates").fetchone()[0],"Pausiert")
                    self.assertEqual(db.execute("SELECT files FROM mandate_runs").fetchone()[0],"[]")
                    self.assertFalse(db.execute("SELECT * FROM initiative_voice").fetchone())
                    self.assertEqual(db.execute("SELECT data FROM initiative_rules").fetchone()[0],"Testziel")
            key.write_text("ef"*32)
            with self.assertRaises(storage.ERRORS):
                storage.connect(dbpath,master=key)
            self.assertFalse(storage.plain(dbpath))
