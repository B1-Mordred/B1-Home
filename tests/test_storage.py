import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from app import authority, storage, memory, shelf
from app.nodes.catalog import digest
from deploy import backup
from app.initiative.settings import SCHEMA
from app.delegation.spec import SCHEMA as BOARD
from app.partner.coach import SCHEMA as PARTNER


@unittest.skipUnless(storage.cipher,"SQLCipher im Docker-Image")
class Vault(unittest.TestCase):
    def restore_policies(self, saved, current, *, stopped=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for folder in ("keys", "state", "backups"):
            (root / folder).mkdir()
        (root / "keys/login").write_bytes(b"fixture")
        key = root / "master"
        key.write_text("ac" * 32)
        env = root / "env"
        env.write_bytes(b"SETTINGS=LOCAL")
        path = root / "state/memory.sqlite"

        def write_state(rows, emergency=False):
            with closing(storage.sealed(path, key)) as db, db:
                db.executescript(memory.SCHEMA)
                if rows is not None:  # Older databases may predate the policy tables.
                    db.executescript(authority.TABLES)
                    db.executemany("INSERT INTO authority VALUES(?,?,?,?)", [
                        (project, level, json.dumps(tools), epoch)
                        for project, (level, tools, epoch) in rows.items()
                    ])
                if emergency:
                    db.execute("INSERT INTO emergency VALUES(1)")

        with patch.multiple(backup, root=root, dest=root / "backups", settings=env), patch.object(storage, "MASTER", key):
            write_state(saved)
            backup.snapshot()
            snap, = (root / "backups").iterdir()
            path.unlink()
            write_state(current, stopped)
            backup.restore(snap.name)
        self.assertFalse(storage.plain(path))
        db = storage.sealed(path, key)
        self.addCleanup(db.close)
        with patch.dict(os.environ, B1_AUTONOMY_MAX="4"):
            return authority.Policy(db)

    def test_restore_keeps_a_new_global_emergency_stop(self):
        policy = self.restore_policies(
            {"Nord": (4, {"files": 4}, 12)}, {"Nord": (0, {"files": 4}, 13)}, stopped=True
        )
        self.assertTrue(policy.stopped)
        self.assertEqual(policy.rules["Nord"][0], 0)
        self.assertGreater(policy.view("Nord")["epoch"], 13)
        self.assertEqual(policy.limit("Neu", "files"), 0)

    def test_restore_intersects_project_and_tool_limits_and_invalidates_both_epochs(self):
        saved = {
            "Nord": (4, {"files": 4, "mail": 0, "rules": 4}, 9),
            "Sued": (4, {"files": 0, "mail": 4}, 32),
            "NurAlt": (1, {"files": 1, "home": 4}, 15),
        }
        current = {
            "Nord": (3, {"files": 1, "mail": 4, "rules": 3}, 41),
            "Sued": (1, {"files": 4, "mail": 1}, 7),
            "NurAktuell": (0, {"files": 0, "home": 3}, 55),
        }
        policy = self.restore_policies(saved, current)
        self.assertFalse(policy.stopped)
        self.assertEqual(set(policy.rules), set(saved) | set(current))
        for project, level, files, mail, epoch in (
            ("Nord", 2, 1, 0, 41),
            ("Sued", 1, 0, 1, 32),
            ("NurAlt", 1, 1, 2, 15),
            ("NurAktuell", 0, 0, 2, 55),
        ):
            with self.subTest(project=project):
                view = policy.view(project)
                self.assertEqual(view["level"], level)
                self.assertEqual(view["tools"], dict.fromkeys(authority.TOOLS, 2) | {"files": files, "mail": mail})
                self.assertGreater(view["epoch"], epoch)
        self.assertEqual(policy.limit("OhneEintrag", "files"), 2)

    def test_restore_missing_policy_tables_default_to_two_in_either_state(self):
        limited = {"Nord": (4, {"files": 0, "rules": 4}, 12)}
        for saved, current in ((limited, None), (None, limited)):
            with self.subTest(missing="saved" if saved is None else "current"):
                policy = self.restore_policies(saved, current)
                view = policy.view("Nord")
                self.assertEqual(view["level"], 2)
                self.assertEqual(view["tools"]["files"], 0)
                self.assertEqual(view["tools"]["rules"], 2)
                self.assertGreater(view["epoch"], 12)

    def test_restore_does_not_reopen_shares_scans_or_revoked_devices(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for name in ("keys", "state", "backups"):
                (base / name).mkdir()
            (base / "keys/login").write_bytes(b"synthetic-login")
            env = base / "settings"
            env.write_bytes(b"B1_AUTONOMY_MAX=4")
            key = base / "master"
            key.write_text("ac" * 32)
            path = base / "state/memory.sqlite"
            with closing(storage.sealed(path, key)) as db, db:
                db.executescript(memory.SCHEMA + shelf.SCHEMA + """
                    CREATE TABLE vacuums(project TEXT,device TEXT PRIMARY KEY,body TEXT);
                    CREATE TABLE node_devices(project TEXT,device TEXT PRIMARY KEY,body TEXT);
                    CREATE TABLE node_revoke(device TEXT PRIMARY KEY,binding TEXT);
                    CREATE TABLE wled_lights(project TEXT,device TEXT PRIMARY KEY,mac TEXT UNIQUE,body TEXT);
                    CREATE TABLE wled_excluded(mac_hash TEXT PRIMARY KEY);
                    INSERT INTO wled_lights VALUES('A','old','aabbcc000001','{"cap":4}');
                    INSERT INTO wled_excluded VALUES('lifted');
                    CREATE TABLE node_releases(project TEXT,device TEXT,version TEXT PRIMARY KEY,body TEXT,tested INTEGER);
                    INSERT INTO node_releases VALUES('A','dev','removed','{}',1);
                    INSERT INTO node_devices VALUES('A','kept','{"cap":4,"active":"v1"}');
                    INSERT INTO node_releases VALUES('A','kept','v1','{}',1);
                    INSERT INTO items(id,project,kind,body,source,created) VALUES(7,'A','fact','Test','demo',1);
                    INSERT INTO shared VALUES(7,'B');
                    INSERT INTO shelves VALUES('A','s1');
                    INSERT INTO docs(id,project,name) VALUES(3,'A','stand');
                    INSERT INTO parts(id,doc,body) VALUES(8,3,'Inhalt');
                    INSERT INTO edges VALUES(8,'A','hat','B');
                    INSERT INTO node_devices VALUES('A','dev','{"cap":4}');
                    INSERT INTO vacuums VALUES('A','vac','{"cap":4}');
                    INSERT INTO vacuums VALUES('B','lock','{"cap":4}');
                """)
            with patch.multiple(backup, root=base, dest=base/"backups", settings=env), \
                    patch.object(storage, "MASTER", key):
                backup.snapshot()
                snap, = (base / "backups").iterdir()
                env.write_bytes(b"B1_AUTONOMY_MAX=0")
                with closing(storage.sealed(path, key)) as db, db:
                    db.executescript("""DELETE FROM shared;
                        DELETE FROM shelves;
                        DELETE FROM docs;
                        DELETE FROM vacuums WHERE device='vac';
                        DELETE FROM wled_lights;
                        INSERT INTO wled_lights VALUES('B','new','aabbcc000002','{"cap":1}');
                        DELETE FROM wled_excluded;
                        INSERT INTO wled_excluded VALUES('revoked');
                        UPDATE vacuums SET body='{"cap":0}';
                        DELETE FROM node_devices WHERE device='dev';
                        UPDATE node_devices SET body='{"cap":4,"active":"v2"}';
                        DELETE FROM node_releases;
                        INSERT INTO node_releases VALUES('A','kept','v2','{}',1);
                        INSERT INTO node_revoke VALUES('dev','binding');""")
                backup.restore(snap.name)
            self.assertEqual(env.read_bytes(), b"B1_AUTONOMY_MAX=0")
            with closing(storage.sealed(path, key)) as db:
                for table in ("shared", "shelves", "docs", "edges", "parts", "passages"):
                    self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0, table)
                self.assertEqual(db.execute("SELECT device,version,tested FROM node_releases").fetchall(),
                                 [("kept", "v2", 1)])
                self.assertEqual(db.execute("""SELECT device,json_extract(body,'$.active'),json_extract(body,'$.state'),
                                             json_extract(body,'$.cap') FROM node_devices""").fetchall(),
                                 [("kept", "v2", "Pausiert", 2)])
                self.assertEqual(db.execute("SELECT project FROM items").fetchall(), [("A",)])
                self.assertEqual(db.execute("SELECT * FROM node_revoke").fetchall(), [("dev", "binding")])
                self.assertEqual(db.execute("SELECT * FROM wled_lights").fetchall(),
                                 [('B','new','aabbcc000002','{"cap":1}')])
                self.assertEqual(set(db.execute("SELECT * FROM wled_excluded")),
                                 {("revoked",), (digest("aabbcc000001"),)})
                self.assertEqual(db.execute("SELECT project, device, json_extract(body, '$.cap') FROM vacuums")
                                 .fetchall(), [("B", "lock", 0)])

    def test_restore_cannot_reactivate_archived_plex_grants(self):
        from app.cinema import nightly

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            key = root / "master"
            key.write_text("ab" * 32)
            with (closing(storage.sealed(root / "old.db", key)) as old,
                  closing(storage.sealed(root / "current.db", key)) as current):
                for db in (old, current):
                    db.executescript(nightly.SCHEMA)
                old.executemany("INSERT INTO cinema_catalogs VALUES(?,?,?,?,?,?,?)", [
                    ("A", "discarded", "test1", "a" * 64, 1, "", 0),
                    ("B", "kept", "test2", "b" * 64, 1, "", 0),
                ])
                active = ("B", "kept", "test3", "c" * 64, 0, "2026-12-01", 100)
                current.execute("INSERT INTO cinema_catalogs VALUES(?,?,?,?,?,?,?)", active)
                backup.current_devices(old, current)
                self.assertEqual(old.execute("SELECT * FROM cinema_catalogs").fetchall(), [active])
                backup.current_devices(old)
                self.assertEqual(old.execute("SELECT count(*) FROM cinema_catalogs").fetchone()[0], 0)

    def test_older_restore_cannot_auto_enroll_without_live_wled_tables(self):
        import sqlite3
        with closing(sqlite3.connect(":memory:")) as db:
            backup.current_devices(db)
            db.execute("INSERT INTO wled_lights VALUES('A','old','aabbcc000003','{}')")
            db.execute("INSERT INTO wled_excluded VALUES('blocked')")
            backup.current_devices(db)
            self.assertFalse(db.execute("SELECT 1 FROM wled_lights").fetchall())
            self.assertEqual(set(db.execute("SELECT * FROM wled_excluded")),
                             {("blocked",), (digest("aabbcc000003"),)})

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
                db.executescript(SCHEMA+BOARD+PARTNER)
                with db:
                    db.execute("INSERT INTO partner_skills(project,status,epoch) VALUES('abc','Aktiv',17)")
                    db.execute("INSERT INTO partner_models(project,title) VALUES('abc','Werkstattmodell')")
                    db.execute("INSERT INTO partner_links(project,target) VALUES('abc','def')")
                    db.execute("INSERT INTO partner_signals(project) VALUES('abc')")
                    db.execute("INSERT INTO mandates(project,state,spec) VALUES('abc','Bereit','Druckteil kontrollieren')")
                    db.execute("INSERT INTO mandate_runs(project,files) VALUES('abc','Ausgabedatei')")
                    db.execute("INSERT INTO initiative VALUES('abc',1,0,'{}',0)")
                    db.execute("INSERT INTO initiative_voice VALUES('abc','demo','{}')")
                    db.execute("INSERT INTO initiative_rules(project,kind,data) VALUES('abc','goal','Testziel')")
            self.assertFalse(storage.plain(dbpath))
            self.assertNotIn(b"Lieblingsprojekt",dbpath.read_bytes())
            self.assertNotIn(b"Testziel",dbpath.read_bytes())
            self.assertNotIn(b"Werkstattmodell",dbpath.read_bytes())
            self.assertNotIn(b"Druckteil kontrollieren",dbpath.read_bytes())
            with patch.multiple(backup,root=base,dest=base/"backups",settings=env),patch.object(storage,"MASTER",key):
                backup.snapshot()
                snap=next((base/"backups").iterdir())
                self.assertNotIn(b"SETTINGS", (snap/"secrets.sqlite").read_bytes())
                dbpath.unlink()
                env.write_bytes(b"SETTINGS=NEW")
                (base/"keys/login").write_bytes(b"rotated")
                backup.restore(snap.name)
                self.assertEqual(env.read_bytes(), b"SETTINGS=NEW")
                self.assertEqual((base/"keys/login").read_bytes(), b"rotated")
                backup.recover_settings(snap.name)
                recovered = base/"backups"/("recovery-" + snap.name)
                self.assertEqual((recovered/"settings").read_bytes(), b"SETTINGS=LOCAL")
                self.assertEqual((recovered/"keys/login").read_bytes(), b"privat")
                self.assertEqual((recovered/"keys/login").stat().st_mode & 0o777, 0o600)
                self.assertRaises(ValueError, backup.recover_settings, snap.name)
                self.assertEqual((base/"keys/login").read_bytes(), b"rotated")
                with closing(storage.connect(dbpath,master=key)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],1)
                    self.assertEqual(db.execute("SELECT active FROM initiative").fetchone()[0],0)
                    self.assertEqual(db.execute("SELECT state FROM mandates").fetchone()[0],"Pausiert")
                    self.assertEqual(db.execute("SELECT files FROM mandate_runs").fetchone()[0],"[]")
                    self.assertFalse(db.execute("SELECT * FROM initiative_voice").fetchone())
                    self.assertEqual(tuple(db.execute("SELECT status,epoch FROM partner_skills").fetchone()),("Geprüft",-1))
                    self.assertEqual(db.execute("SELECT title FROM partner_models").fetchone()[0],"Werkstattmodell")
                    self.assertFalse(db.execute("SELECT * FROM partner_links").fetchone())
                    self.assertFalse(db.execute("SELECT * FROM partner_signals").fetchone())
                    self.assertEqual(db.execute("SELECT data FROM initiative_rules").fetchone()[0],"Testziel")
            key.write_text("ef"*32)
            with self.assertRaises(storage.ERRORS):
                storage.connect(dbpath,master=key)
            self.assertFalse(storage.plain(dbpath))
