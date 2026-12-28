"""Rehearse the operator handover without Git remotes, Docker or live state."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy import update_guard as gate

OLD = "a" * 40
NEW = "b" * 40
IMAGE = "sha256:" + "1" * 64
IDENT = "u" + "1" * 19


class Handover(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".local").mkdir(mode=0o700)
        for folder in ("vault", "keys", "workspace", "backups", "state"):
            (self.root / ".local" / folder).mkdir(mode=0o700, parents=True)
        (self.root / ".env.example").write_text("EXAMPLE=true")
        for name in (".env", ".local/keys/login", ".local/vault/master", ".local/state/memory.sqlite",
                     ".local/state/notes.sqlite", ".local/state/speakers.sqlite", ".local/connections.json"):
            (self.root / name).write_text("only-a-fixture")
            (self.root / name).chmod(0o600)
        self.during = lambda: None
        self.still_running = False
        self.base = OLD
        self.origin = NEW
        self.active = dict.fromkeys(gate.BASELINE, IMAGE)
        self.calls = []
        self.folder = self.root / ".local/backups" / ("transition-" + OLD + "-" + NEW)
        self.snap = IDENT
        self.fail_images = False

    def fake(self, *args, output=None, timeout=None):
        self.calls.append(args)
        if args[:len(gate.GIT)] == gate.GIT:
            cmd, *tail = args[len(gate.GIT):]
            if cmd == "-c" and "pull" in tail:
                self.assertEqual(tail[-6:], ["--ff-only", "--no-rebase", "--no-tags",
                                             "--no-recurse-submodules", ".", NEW])
                self.assertTrue((self.folder / "ready.json").is_file())
                self.during()
                self.base = NEW
                return ""
            if cmd == "symbolic-ref":
                return "refs/heads/main"
            if cmd == "status":
                return ""
            if cmd == "ls-files":
                return "H b1"
            if cmd == "ls-tree":
                return ""
            if cmd == "merge-base":
                return ""
            if cmd == "rev-parse":
                return {"HEAD": self.base, "--show-toplevel": str(self.root),
                        "refs/remotes/origin/main": self.origin, NEW + "^{commit}": NEW}[tail[-1]]
        if args[:len(gate.DOCKER)] == gate.DOCKER:
            cmd, *tail = args[len(gate.DOCKER):]
            if cmd == "ps":
                if tail[-1] == "{{.State}}":
                    return "running" if self.still_running else "exited"
                return "\n".join(f"{n:064x}" for n in range(len(self.active)))
            if cmd == "inspect":
                return "\n".join(f"{name} running healthy {img}" for name, img in self.active.items())
            if cmd == "image" and tail[0] == "inspect":
                return "1024"
            if cmd == "image" and tail[0] == "save":
                self.assertEqual(tail[1:], [IMAGE])
                output.write(b"fixture")
                if self.fail_images:
                    raise OSError("no space")
                return
        if args[:1] == ("/bin/sh",):
            if args[2:] == ("update-backup", NEW):
                return "Geprüfte Updatesicherung " + IDENT
            if args[2:] == ("update-config", IDENT):
                return f"Konfiguration {IDENT} {OLD} {NEW}"
            if args[2:] == ("update-compare", IDENT):
                return f"Geprüft {self.snap} {OLD} {NEW} 1234 mit-Gedächtnis"
        raise AssertionError(args)

    def call(self, step):
        with patch.object(gate, "run", side_effect=self.fake), \
                patch.object(gate.Path, "cwd", return_value=self.root), \
                patch.object(gate, "FLOOR", 0), redirect_stdout(io.StringIO()):
            gate.main([step, OLD, NEW])

    def test_exact_commit_cycle_and_previous_images(self):
        self.call("prepare")
        self.assertEqual((self.folder / "images.tar").read_bytes(), b"fixture")
        self.assertFalse((self.folder / "ready.json").exists())
        self.call("transfer")
        self.assertEqual(json.loads((self.folder / "ready.json").read_bytes())["archive"], IDENT)
        self.assertEqual(json.loads((self.folder / "restored.json").read_bytes())["repaired"], 0)
        self.base = OLD
        self.assertRaises(ValueError, self.call, "finish")
        self.base = NEW
        self.active["web"] = "sha256:" + "2" * 64
        self.call("finish")
        self.assertNotIn("only-a-fixture", (self.folder / "before.json").read_text())
        self.assertTrue((self.folder / "after.json").exists())

    def test_stale_review_and_failed_export(self):
        self.origin = "c" * 40
        self.assertRaises(ValueError, self.call, "prepare")
        self.assertFalse(self.folder.exists())
        self.origin = NEW
        self.fail_images = True
        self.assertRaises(OSError, self.call, "prepare")
        self.assertFalse(self.folder.exists())

    def test_configuration_or_service_change_never_passes(self):
        self.call("prepare")
        self.call("transfer")
        self.base = NEW
        self.active["research"] = IMAGE
        self.assertRaises(ValueError, self.call, "finish")
        self.active.pop("research")
        (self.root / ".env").write_text("changed")
        self.assertRaises(ValueError, self.call, "finish")
        self.assertFalse((self.folder / "after.json").exists())

    def test_wrong_checkpoint_and_damaged_images(self):
        self.call("prepare")
        self.snap = "u" + "3" * 19
        self.assertRaises(ValueError, self.call, "transfer")
        self.snap = IDENT
        (self.folder / "images.tar").write_bytes(b"corrupt")
        self.assertRaises(ValueError, self.call, "transfer")
        self.assertFalse((self.folder / "ready.json").exists())

    def test_complete_reinstatement_before_first_start(self):
        env = self.root / ".env"
        env.write_bytes("# Test\r\nORT=Grüße\nLEER=\nENDE=lokal".encode())
        before = {p: p.read_bytes() for p in gate.settings(self.root)}
        def loss():
            for path in before:
                if path == env:
                    path.write_bytes((self.root / ".env.example").read_bytes())
                else:
                    path.unlink()
        self.during = loss
        self.call("prepare")
        self.call("transfer")
        self.assertEqual(before, {p: p.read_bytes() for p in gate.settings(self.root)})
        self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in before))
        restored = (self.folder / "restored.json").read_text()
        self.assertEqual(json.loads(restored)["repaired"], len(before))
        self.assertNotIn("Grüße", restored)
        self.call("finish")
        self.assertRaises(ValueError, self.call, "transfer")

    def test_missing_env_and_unmodified_keys(self):
        env = self.root / ".env"
        login = self.root / ".local/keys/login"
        self.during = env.unlink
        previous = login.stat()
        self.call("prepare")
        self.call("transfer")
        self.assertEqual(env.read_text(), "only-a-fixture")
        self.assertTrue(os.path.samestat(previous, login.stat()))
        self.assertEqual(login.stat().st_mtime_ns, previous.st_mtime_ns)

    def test_public_parent_stops_before_transfer(self):
        self.call("prepare")
        (self.root / ".local").chmod(0o755)
        self.assertRaisesRegex(ValueError, "privater Datenordner", self.call, "transfer")
        self.assertEqual(self.base, OLD)
        self.assertFalse((self.folder / "ready.json").exists())

    def test_parallel_rotation_and_revocation_win(self):
        login = self.root / ".local/keys/login"
        data = self.root / ".local/state/memory.sqlite"
        def revoke():
            login.write_text("changed")
            data.write_text("emergency")
        self.during = revoke
        self.call("prepare")
        self.assertRaises(ValueError, self.call, "transfer")
        self.assertEqual(login.read_text(), "changed")
        self.assertEqual(data.read_text(), "emergency")
        self.assertFalse((self.folder / "restored.json").exists())
        self.assertRaises(FileNotFoundError, self.call, "finish")

    def test_no_old_grant_or_link_and_no_concurrent_writer(self):
        grant = self.root / ".local/cameras.enabled"
        grant.write_text("fixture")
        self.during = grant.unlink
        self.call("prepare")
        self.still_running = True
        self.assertRaises(ValueError, self.call, "transfer")
        self.assertTrue(grant.exists())
        self.still_running = False
        self.assertRaises(ValueError, self.call, "transfer")
        self.assertFalse(grant.exists())
        self.assertFalse((self.folder / "restored.json").exists())

    def test_unexpected_settings_replacement_fails_closed(self):
        env = self.root / ".env"
        def changed():
            env.unlink()
            env.symlink_to(self.root / ".env.example")
        self.during = changed
        self.call("prepare")
        self.assertRaises(ValueError, self.call, "transfer")
        self.assertTrue(env.is_symlink())
        self.assertFalse((self.folder / "restored.json").exists())

    def test_active_listener_needs_an_explicit_stop(self):
        rows = [f"{n} running healthy {IMAGE}" for n in gate.BASELINE]
        rows.append(f"listener running - {IMAGE}")
        ids = "\n".join(f"{n:064x}" for n in range(len(rows)))
        with patch.object(gate, "run", side_effect=[ids, "\n".join(rows)]):
            self.assertRaises(ValueError, gate.services)
        with patch.object(gate, "run", side_effect=[ids, "\n".join(rows)]):
            self.assertEqual(gate.services(preview=True), self.active)

    def test_preview_and_repeat_export_at_exact_disk_limit(self):
        self.active["studio"] = IMAGE
        self.call("prepare")
        previous = self.folder / "images.tar"
        other = self.folder.parent / "next"
        other.mkdir()
        self.calls.clear()
        with patch.object(gate, "run", side_effect=self.fake), \
                patch.object(gate.shutil, "disk_usage") as disk, redirect_stdout(io.StringIO()) as out:
            disk.return_value.free = gate.FLOOR + 2 * 1024
            gate.preview_space(self.folder.parent)
            self.assertIn("Anzahl Images: 1 · 1024 Byte", out.getvalue())
            self.assertIn("Fehlender Platz für den Export: 1 Byte", out.getvalue())
            self.assertRaises(ValueError, gate.save_images, other, self.active)
            self.assertFalse(any("save" in cmd for cmd in self.calls))
            self.assertFalse((other / "images.tar").exists())
            disk.return_value.free += 1
            gate.preview_space(self.folder.parent)
            self.assertIn("Mindestanforderung: 0 Byte", out.getvalue())
            gate.save_images(other, self.active)
            self.assertFalse(previous.samefile(other / "images.tar"))
            self.assertEqual(previous.read_bytes(), (other / "images.tar").read_bytes())
            self.assertEqual(previous.read_bytes(), b"fixture")

    def test_preview_without_a_running_project_has_no_estimate(self):
        with patch.object(gate, "run", return_value=""), redirect_stdout(io.StringIO()) as out:
            gate.preview_space(self.folder.parent)
        self.assertIn("Byte frei", out.getvalue())
        self.assertIn("Vorschau nicht verfügbar", out.getvalue())
        self.assertNotIn("mindestens", out.getvalue())

    def test_premature_finish_and_duplicate_attempt(self):
        self.call("prepare")
        self.assertRaises(ValueError, self.call, "prepare")
        self.base = NEW
        self.assertRaises(FileNotFoundError, self.call, "finish")
        self.assertFalse((self.folder / "after.json").exists())
