"""Synthetic repositories only. No user Git configuration or remote access."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from devteam import board, store
from devteam.checkout import Checkout, read_source


class RepositoryFixture(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, B1_AUTONOMY_MAX="2"))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.git("init", "--initial-branch=main")
        (self.root / ".gitignore").write_text("__pycache__/\n")
        (self.root / "app").mkdir()
        self.source = self.root / "app/mod.py"
        self.source.write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-m", "Basis")
        self.git("switch", "-c", "feature/demo")
        self.repo = Checkout(self.root)
        self.db = {"jobs": {}}

    def git(self, *args):
        env = dict(PATH=os.defpath, HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", *args],
                       env=env, cwd=self.root, check=True, capture_output=True)


class BoardTests(RepositoryFixture):
    def plan(self, *extra, level=2):
        return board.create(self.db, self.repo, "Änderung", ["app/mod.py", *extra], level)

    def handoff(self, job):
        for role in ("analysis", "code"):
            claim = board.claim(job, self.repo, role, role)
            board.complete(job, self.repo, claim["ticket"], "done", "Erledigt")
        self.assertEqual(board.ready(job), ["check"])
        with self.assertRaises(ValueError):
            board.claim(job, self.repo, "qa", "review")
        job["checks"] = dict(state="passed", stamp=board.stamp(job, self.repo, lint=True).stamp)
        return board.claim(job, self.repo, "qa", "review")["ticket"]

    def test_tool_suites_belong_to_tests_even_without_app_changes(self):
        suites = ["tools/B1-Medientest/test_medien.py", "tools/B1-Modellvergleich/test_optimierung.py",
                  "tools/B1-Modellvergleich/test_qualitaet.py", "tools/B1-Modellvergleich/test_vergleich.py"]
        job = board.create(self.db, self.repo, "Werkzeugtests", suites, 2)
        step = board.claim(job, self.repo, "a")
        board.complete(job, self.repo, step["ticket"], "done", "Prüfumfang geklärt")
        self.assertEqual(board.ready(job), ["tests"])
        self.assertEqual(board.claim(job, self.repo, "t")["write"], suites)
        self.assertEqual(board.owner("tools/B1-Medientest/lauf.py"), "code")
        self.assertEqual(board.owner("tools/B1-Modellvergleich/QUALITAET.md"), "docs")

    def test_analysis_unlocks_disjoint_work_and_release_preserves_ownership(self):
        job = self.plan("tests/test_mod.py", "docs/mod.md", "app/static/mod.js")
        self.assertEqual(board.ready(job), ["analysis"])
        a = board.claim(job, self.repo, "a")
        self.assertEqual(a["write"], [])
        board.complete(job, self.repo, a["ticket"], "done", "Grenzfälle prüfen")
        self.assertCountEqual(board.ready(job), ["code", "ui", "tests", "docs"])
        code = board.claim(job, self.repo, "c", "code")
        self.assertEqual(code["write"], ["app/mod.py"])
        self.assertEqual(code["handoff"]["analysis"], "Grenzfälle prüfen")
        with self.assertRaises(ValueError):
            board.claim(job, self.repo, "c", "tests")
        with self.assertRaises(ValueError):
            board.claim(job, self.repo, "d", "code")
        tests = board.claim(job, self.repo, "t", "tests")
        self.assertEqual(tests["write"], ["tests/test_mod.py"])
        board.complete(job, self.repo, code["ticket"], "release", "")
        self.assertEqual(board.claim(job, self.repo, "d", "code")["write"], code["write"])
        self.assertEqual(board.assignment(job, tests["ticket"]), "tests")

    def test_changes_requested_invalidate_evidence_and_require_independent_review(self):
        job = self.plan()
        qa = self.handoff(job)
        board.complete(job, self.repo, qa, "revise", "Randfall ergänzen")
        self.assertFalse(job["checks"])
        self.assertEqual(board.ready(job), ["code"])
        new = board.claim(job, self.repo, "fix")
        self.assertEqual(new["feedback"][0]["message"], "Randfall ergänzen")
        board.complete(job, self.repo, new["ticket"], "done", "Ergänzt")
        job["checks"] = dict(state="passed", stamp=board.stamp(job, self.repo).stamp)
        for contributor in ("analysis", "code", "fix"):
            with self.assertRaises(ValueError):
                board.claim(job, self.repo, contributor, "review")
        fresh = board.claim(job, self.repo, "qa", "review")["ticket"]
        with self.assertRaises(ValueError):
            board.complete(job, self.repo, qa, "approve", "Altes Ticket")
        board.complete(job, self.repo, fresh, "approve", "Geprüft")
        self.assertEqual(job["state"], "approved")
        self.assertEqual(board.ready(job), [])
        self.source.write_text("x = 2\n")
        self.assertEqual(board.status(job, self.repo)["state"], "stale")

    def test_review_bound_to_untracked_file_index_and_scope(self):
        new = self.root / "app/new.py"
        new.write_text("x = 2\n")
        job = self.plan("app/new.py")
        qa = self.handoff(job)
        new.write_text("x = 3\n")
        with self.assertRaises(ValueError):
            board.complete(job, self.repo, qa, "approve", "Zu spät")
        new.write_text("x = 2\n")
        self.git("add", "app/new.py")
        with self.assertRaises(ValueError):
            board.checked(job, self.repo)
        foreign = self.root / "README.md"
        foreign.write_text("Fremde Arbeit\n")
        with self.assertRaises(ValueError):
            board.stamp(job, self.repo)
        self.assertEqual(foreign.read_text(), "Fremde Arbeit\n")

    def test_old_local_ref_is_reported_without_reset_or_branch_leak(self):
        job = self.plan()
        with self.assertRaises(ValueError):
            self.plan()
        self.git("switch", "main")
        self.git("commit", "--allow-empty", "-m", "Weiter")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        with self.assertRaises(ValueError):
            Checkout(self.root).require_branch()
        self.git("switch", "-c", "feature/other")
        other = Checkout(self.root)
        with self.assertRaises(ValueError):
            board.claim(job, other, "a")
        with self.assertRaises(ValueError):
            board.cancel(job, other)
        self.git("switch", "feature/demo")
        self.source.write_text("x = 5\n")
        info = Checkout(self.root).info()
        self.assertTrue(info["stale"])
        self.assertEqual(info["behind"], 1)
        self.assertEqual(info["head"], job["base"])
        self.assertEqual(self.source.read_text(), "x = 5\n")

    def test_expired_ticket_cannot_finish_the_next_role(self):
        job = self.plan()
        a = board.claim(job, self.repo, "same")["ticket"]
        board.complete(job, self.repo, a, "done", "Erste Rolle")
        code = board.claim(job, self.repo, "same")["ticket"]
        with self.assertRaises(ValueError):
            board.complete(job, self.repo, a, "done", "Zu spät")
        self.assertEqual(board.assignment(job, code), "code")

    def test_file_mode_and_partially_staged_changes(self):
        job = self.plan()
        self.handoff(job)
        self.source.chmod(0o755)
        with self.assertRaises(ValueError):
            board.checked(job, self.repo)
        self.source.write_text("a = 1\n")
        self.git("add", "app/mod.py")
        self.source.write_text("a = 2\n")
        with self.assertRaisesRegex(ValueError, "Index und Arbeitsbaum"):
            board.stamp(job, self.repo, lint=True)

    def test_recreated_branch_cannot_use_an_old_grant(self):
        self.git("commit", "--allow-empty", "-m", "Alter Stand")
        self.repo = Checkout(self.root)
        job = self.plan()
        self.git("branch", "-m", "feature/old")
        self.git("switch", "-c", "feature/demo", "main")
        self.git("commit", "--allow-empty", "-m", "Andere Historie")
        with self.assertRaises(ValueError):
            board.claim(job, Checkout(self.root), "a")

    def test_draft_only_at_original_state(self):
        job = self.plan("app/new.py", level=1)
        ticket = self.handoff(job)
        self.source.write_text("x = 2\n")
        with self.assertRaises(ValueError):
            board.complete(job, self.repo, ticket, "approve", "Änderung")
        self.source.write_text("x = 1\n")
        board.complete(job, self.repo, ticket, "approve", "Nur Entwurf")
        self.assertEqual(job["state"], "draft-reviewed")

    def test_draft_only_and_revocation_survive_raised_ceiling(self):
        job = self.plan(level=1)
        a = board.claim(job, self.repo, "a")
        board.complete(job, self.repo, a["ticket"], "done", "Entwurf")
        code = board.claim(job, self.repo, "c")
        self.assertEqual(code["write"], [])
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"):
            with self.assertRaises(ValueError):
                board.complete(job, self.repo, code["ticket"], "done", "Gesperrt")
            board.cancel(job, self.repo)
        with self.assertRaises(ValueError):
            board.complete(job, self.repo, code["ticket"], "done", "Widerrufen")
        self.assertEqual(board.ready(job), [])

    def test_reject_private_paths_and_links(self):
        for path in ("app/nodes/local.h", "checks/other.cpp", "gateway.local.yaml", ".local/gateway/client/account.json",
                     "deploy/Tuyafile.bak", "tuya.local.yaml", ".local/tuya/config/devices.json",
                     "../app/mod.py", "/tmp/file.py", ".env", "app/keys/file.py", ".git/b1-dev/board.json",
                     "terminals/esp32/src/station.local.h", "terminals/android/key.p12", "terminals/other.cpp"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.plan(path)
        alias = self.root / "app/alias.py"
        alias.symlink_to(self.source)
        with self.assertRaises((ValueError, OSError)):
            read_source(self.root, "app/alias.py")
        alias.unlink()
        alias.hardlink_to(self.source)
        with self.assertRaises(ValueError):
            read_source(self.root, "app/alias.py")

    def test_persistent_claim_has_exactly_one_winner(self):
        with store.transaction(self.root, write=True) as db:
            ident = board.create(db, self.repo, "Parallel", ["app/mod.py"], 2)["id"]
        start = Barrier(2, timeout=5)

        def claim(agent):
            start.wait()
            try:
                with store.transaction(self.root, write=True) as db:
                    ticket = board.claim(board.get(db, ident), self.repo, agent, "analysis")["ticket"]
                return ticket
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [a for a in pool.map(claim, ("eins", "zwei")) if a]
        self.assertEqual(len(winners), 1)
        with store.transaction(self.root) as db:
            self.assertEqual(board.assignment(board.get(db, ident), winners[0]), "analysis")
        self.assertEqual(self.repo.changed(), [])

    def test_board_is_outside_worktree_even_without_ignore_file(self):
        self.git("rm", ".gitignore")
        self.git("commit", "-m", "Ohne Ausschlüsse")
        with store.transaction(self.root, write=True) as db:
            board.create(db, Checkout(self.root), "Beispiel", ["app/mod.py"], 2)
        self.assertTrue((self.root / ".git/b1-dev/board.json").is_file())
        self.assertFalse((self.root / ".b1-dev").exists())
        self.git("add", "-A")
        self.assertEqual(Checkout(self.root).changed(), [])

    def test_private_state_directory_cannot_redirect_writes(self):
        other = self.root / "target"
        other.mkdir(mode=0o700)
        (self.root / ".git/b1-dev").symlink_to(other)
        with self.assertRaises((OSError, ValueError)), store.transaction(self.root, write=True):
            pass
        self.assertFalse(list(other.iterdir()))

    def test_store_rejects_foreign_checkout_and_insecure_mode(self):
        with store.transaction(self.root, write=True):
            pass
        path = self.root / ".git/b1-dev/board.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        other = self.root / "other"
        (other / ".git/b1-dev").mkdir(mode=0o700, parents=True)
        copy = other / ".git/b1-dev/board.json"
        copy.write_bytes(path.read_bytes())
        copy.chmod(0o600)
        with self.assertRaises(ValueError), store.transaction(other):
            pass
        path.chmod(0o644)
        with self.assertRaises(ValueError), store.transaction(self.root):
            pass

    def test_heavy_work_lock_released_after_exception(self):
        with self.assertRaises(RuntimeError), store.exclusive():
            with self.assertRaises(ValueError), store.exclusive():
                pass
            raise RuntimeError("Abbruch")
        with store.exclusive():
            pass
