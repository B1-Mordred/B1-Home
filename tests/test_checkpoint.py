"""Synthetic tests only. No live inputs, device calls or external Docker required."""
from contextlib import closing, redirect_stdout
import fcntl
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import storage
from deploy import checkpoint as cp
from deploy import update_guard as gate


@unittest.skipUnless(storage.cipher, "SQLCipher im Docker-Image")
class Checkpoint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "input"
        self.store = self.root / "store"
        self.store.mkdir(mode=0o700)
        self.master = self.root / "master"
        self.master.write_text("ab" * 32)
        self.master.chmod(0o600)
        for folder in ("keys", "state", "workspace/projekt-A", "workspace/projekt-B/leer"):
            (self.source / folder).mkdir(parents=True)
        for name, value in (("settings", "SYNTHETISCH=LOKAL"), ("keys/login", "testzugang"),
                            ("keys/optional", ""), ("connections.json", "{}"), ("cameras.json", "{}"),
                            ("state/browsers.sqlite", "nicht archivieren")):
            (self.source / name).write_text(value)
        self.doc = self.source / "workspace/projekt-A/Grüße.txt"
        self.doc.write_bytes(b"synthetisch" * 59000)
        for name, table in cp.DATABASES.items():
            with closing(storage.sealed(self.source / name, self.master)) as db, db:
                db.execute(f"CREATE TABLE {table}(project TEXT)")
                db.execute(f"INSERT INTO {table} VALUES('projekt-A')")
        self.reserve = patch.object(cp, "RESERVE", 1024**2)
        self.reserve.start()
        self.addCleanup(self.reserve.stop)

    def call(self, cmd, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            cp.execute(cmd, list(args), self.store, self.master, self.source)
        return buf.getvalue()

    def create(self):
        self.ident = self.call("update-backup", "a" * 40, "b" * 40).split()[-1]
        self.file = self.store / (self.ident + ".sqlite")
        self.output = self.store / ("recovery-" + self.ident)

    def test_listing_separates_archives_and_exports_without_reading_contents(self):
        archive = self.store / ("u" + "1" * 19 + ".sqlite")
        archive.write_bytes(b"x" * 4096)
        archive.chmod(0o600)
        (self.store / ".partial-demo").mkdir(mode=0o700)
        (self.root / ".prepare-demo").mkdir(mode=0o700)
        exports = []
        for letter in "bcd":
            folder = self.root / ("transition-" + "a" * 40 + "-" + letter * 40)
            folder.mkdir(mode=0o700)
            for name in ("before", "ready", "restored", "after"):
                marker = folder / (name + ".json")
                marker.write_bytes(b"fixture")
                marker.chmod(0o600)
                if letter == "c":
                    break
            if letter != "d":
                image = folder / "images.tar"
                with image.open("xb") as file:
                    file.seek(1024**2 - 1)
                    file.write(b"x")
                image.chmod(0o600)
                exports.append(image)
        listing = self.call("update-list")
        self.assertIn("Verschlüsselte Updatesicherungen: 1 · 4096 Byte Dateigröße", listing)
        self.assertIn(f"{archive.stat().st_blocks * 512} Byte belegt", listing)
        self.assertIn("Temporäre Arbeitsverzeichnisse der Updatesicherung: 1", listing)
        self.assertNotIn("Image-Exporte", listing)
        out = io.StringIO()
        with redirect_stdout(out), patch.object(Path, "open", side_effect=AssertionError):
            gate.list_exports(self.root)
        text = out.getvalue()
        self.assertIn("bbbbbbbbbbbb · Abschlussmarker vollständig · Export vorhanden", text)
        self.assertIn("cccccccccccc · Abschluss unklar · Export vorhanden", text)
        self.assertIn("dddddddddddd · Abschlussmarker vollständig · Export fehlt", text)
        self.assertIn("Image-Exporte in Vorgangsordnern: 2 · 2097152 Byte Dateigröße", text)
        self.assertIn(f"{sum(p.stat().st_blocks for p in exports) * 512} Byte belegt", text)
        self.assertIn("Unklare Abschlüsse: 1 · Separate Arbeitsordner der Vorbereitung: 1", text)
        self.assertNotIn("fixture", text)

    def test_listing_rejects_linked_images_markers_and_directories(self):
        folder = self.root / ("transition-" + "a" * 40 + "-" + "b" * 40)
        folder.symlink_to(self.store)
        self.assertRaises(OSError, gate.list_exports, self.root)
        folder.unlink()
        folder.mkdir(mode=0o700)
        for name in ("images.tar", "after.json"):
            path = folder / name
            path.symlink_to(self.master)
            self.assertRaises(ValueError, gate.list_exports, self.root)
            path.unlink()
            path.hardlink_to(self.master)
            self.assertRaises(ValueError, gate.list_exports, self.root)
            path.unlink()
        (self.store / ".verify-demo").symlink_to(folder)
        self.assertRaises(ValueError, self.call, "update-list")

    def test_round_trip_without_reactivation(self):
        self.create()
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        for value in (b"testzugang", b"SYNTHETISCH", b"synthetisch", b"projekt-A"):
            self.assertNotIn(value, self.file.read_bytes())
        self.assertIn(self.ident, self.call("update-list"))
        self.assertIn("mit-Gedächtnis", self.call("update-check", self.ident))
        self.assertIn("a" * 40 + " " + "b" * 40, self.call("update-compare", self.ident))
        self.assertFalse(self.output.exists())
        original = self.doc.read_bytes()
        self.doc.write_bytes(b"neuerer Inhalt")
        (self.source / "keys/login").write_text("aktuell")
        self.assertRaises(ValueError, self.call, "update-compare", self.ident)
        self.call("update-recover", self.ident)
        self.assertEqual(self.doc.read_bytes(), b"neuerer Inhalt")
        self.assertEqual((self.source / "keys/login").read_text(), "aktuell")
        self.assertEqual((self.output / "keys/login").read_text(), "testzugang")
        self.assertEqual((self.output / self.doc.relative_to(self.source)).read_bytes(), original)
        self.assertTrue((self.output / "workspace/projekt-B/leer").is_dir())
        self.assertFalse((self.output / "state/browsers.sqlite").exists())
        self.assertFalse((self.output / "master").exists())
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o700)
        self.assertTrue(all(not p.stat().st_mode & 0o077 for p in self.output.rglob("*")))
        for name, table in cp.DATABASES.items():
            self.assertFalse(storage.plain(self.output / name))
            with closing(storage.sealed(self.output / name, self.master)) as db:
                self.assertEqual(db.execute(f"SELECT project FROM {table}").fetchall(), [("projekt-A",)])
        self.assertRaises(ValueError, self.call, "update-recover", self.ident)

    def test_after_restart_reads_only_settings_and_checks_same_size_changes(self):
        self.create()
        self.doc.write_bytes(b"edited")
        (self.source / "state/memory.sqlite-wal").touch()
        self.assertIn("Konfiguration", self.call("update-config", self.ident))
        (self.source / "keys/login").write_text("neu-zugang")
        self.assertRaises(ValueError, self.call, "update-config", self.ident)
        (self.source / "keys/login").write_text("testzugang")
        (self.source / "connections.json").unlink()
        self.assertRaises(ValueError, self.call, "update-config", self.ident)

    def test_missing_optional_memory_explicit(self):
        (self.source / "state/memory.sqlite").unlink()
        self.create()
        self.assertIn("ohne-Gedächtnis", self.call("update-check", self.ident))

    def test_still_busy_or_missing_database(self):
        for suffix in ("-wal", "-shm", "-journal"):
            journal = self.source / ("state/notes.sqlite" + suffix)
            journal.touch()
            self.assertRaises(ValueError, self.create)
            journal.unlink()
        (self.source / "state/notes.sqlite").unlink()
        self.assertRaises(ValueError, self.create)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_swapped_databases_and_plaintext(self):
        notes = self.source / "state/notes.sqlite"
        notes.write_bytes((self.source / "state/speakers.sqlite").read_bytes())
        self.assertRaises(ValueError, self.create)
        notes.write_bytes(b"SQLite format 3\0" + b"x" * 64)
        self.assertRaises(ValueError, self.create)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_no_links_pipes_or_devices(self):
        item = self.source / "workspace/link"
        for target in (self.doc, self.source / "keys"):
            item.symlink_to(target)
            self.assertRaises(ValueError, self.create)
            item.unlink()
        os.link(self.doc, item)
        self.assertRaises(ValueError, self.create)
        item.unlink()
        os.mkfifo(item)
        self.assertRaises(ValueError, self.create)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_traversal_and_unexpected_categories(self):
        for name in ("", "workspace/../x", "/tmp/file", "workspace//x", "keys/../file",
                     "state/browsers.sqlite", "vault/master", "workspace/a\nb", "workspace/a\\b"):
            self.assertFalse(cp.allowed(name, False))
        for ident in ("", "123", "../u" + "1" * 19, "u" + "1" * 18, "/"):
            self.assertRaises(ValueError, self.call, "update-recover", ident)

    def test_nested_mount_even_on_same_device(self):
        table = self.root / "mounts"
        for where in ("/input/workspace/sub", "/input/keys/file", "/store/sub"):
            table.write_text("1 2 3:4 / " + where + " rw - tmpfs tmpfs rw\n")
            self.assertRaises(ValueError, cp.no_submounts, Path("/store"), Path("/input"), table)
        table.write_text("1 2 3:4 / /input/workspace rw - tmpfs tmpfs rw\n")
        cp.no_submounts(Path("/store"), Path("/input"), table)

    def test_archive_permissions_sidecars_and_wrong_master(self):
        self.create()
        sidecar = Path(str(self.file) + "-wal")
        sidecar.touch()
        self.assertRaises(ValueError, self.call, "update-check", self.ident)
        sidecar.unlink()
        self.master.chmod(0o644)
        self.assertRaises(ValueError, self.call, "update-check", self.ident)
        self.master.chmod(0o600)
        self.master.write_text("ac" * 32)
        self.assertRaises(storage.ERRORS, self.call, "update-recover", self.ident)
        self.assertEqual(list(self.store.iterdir()), [self.file])

    def test_missing_chunks_never_publish_plaintext(self):
        self.create()
        with closing(storage.sealed(self.file, self.master)) as db, db:
            db.execute("DELETE FROM part WHERE n=1")
        self.assertRaises(ValueError, self.call, "update-recover", self.ident)
        self.assertEqual(list(self.store.iterdir()), [self.file])

    def test_content_change_before_publish(self):
        write = cp.write_archive

        def concurrent(*args):
            write(*args)
            self.doc.write_bytes(b"x" * self.doc.stat().st_size)

        with patch.object(cp, "write_archive", side_effect=concurrent):
            self.assertRaises(ValueError, self.create)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_low_disk_and_lock(self):
        with patch.object(cp, "RESERVE", 2**60):
            self.assertRaises(ValueError, self.create)
            self.assertRaises(ValueError, self.call, "update-list")
        fd = os.open(self.store, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertRaises(BlockingIOError, self.create)
        finally:
            os.close(fd)
        self.assertEqual(list(self.store.iterdir()), [])
