import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from app import storage, memory
from deploy import backup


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
            self.assertFalse(storage.plain(dbpath))
            self.assertNotIn(b"Lieblingsprojekt",dbpath.read_bytes())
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
            key.write_text("ef"*32)
            with self.assertRaises(storage.ERRORS):
                storage.connect(dbpath,master=key)
            self.assertFalse(storage.plain(dbpath))
