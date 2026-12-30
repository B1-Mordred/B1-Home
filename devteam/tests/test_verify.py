"""Offline test gateway. Docker is replaced by a recorder inside the test container."""
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import unittest
from unittest.mock import patch

from devteam import board, store, verify
from devteam.checkout import Checkout, Snapshot
from devteam.resources import Capacity
from test_board import RepositoryFixture

IMAGE = "sha256:" + "a" * 64
ROOT = Path(__file__).resolve().parents[2]


class Isolation(unittest.TestCase):
    def test_select_suites(self):
        self.assertEqual(verify.select(["app/router.py"]), ["web"])
        self.assertEqual(verify.select(["app/static/foo.js"]), ["web", "browser"])
        self.assertEqual(verify.select(["checks/browser.py"]), ["web", "browser"])
        self.assertEqual(verify.select(["app/web.py"], browser=True), ["web", "browser"])
        self.assertEqual(verify.select(["devteam/tests/test_board.py"]), ["team"])
        self.assertEqual(verify.select(["devteam/board.py", "app/router.py"]), ["team", "web"])
        self.assertEqual(verify.select(["devteam/verify.py"]), ["team", "web", "browser"])

    def test_lower_reserve_does_not_change_model_admission(self):
        with patch.object(verify, "capacity", return_value=Capacity(7168, .1)):
            self.assertEqual(verify.test_budget("web", False), 3072)
        with patch.object(verify, "capacity", return_value=Capacity(7167, .1)):
            with self.assertRaisesRegex(ValueError, "7168 MiB"):
                verify.test_budget("web", False)
        available = Capacity(5248, .1, 2000, 0)
        available.require_test(1024 + 128)
        with self.assertRaisesRegex(ValueError, "6144 MiB"):
            available.require_scheduler()
        with self.assertRaisesRegex(ValueError, "6912 MiB"):
            available.require_hub()

    def test_compact_container_limits_match_admission(self):
        for suite, memory in (("team", 384), ("web", 512), ("browser", 1024)):
            path = verify.RECIPES[suite][0]
            raw = (ROOT / path).read_bytes()
            snap = Snapshot("test", {path: raw}, {path: 0})
            image = dict(tag=f"b1-dev-{suite}:" + "a" * 24, id=IMAGE,
                         recipe=hashlib.sha256(verify.recipe(suite, raw)[0]).hexdigest())
            required = 4096 + memory + 128
            with patch.object(verify, "capacity") as resources, patch.object(verify, "docker") as docker, \
                    patch("builtins.print"):
                resources.return_value = Capacity(required - 1, .1)
                with self.assertRaises(ValueError):
                    verify.test_budget(suite, True)
                resources.return_value = Capacity(required, .1)
                with self.assertRaises(ValueError):
                    verify.test_budget(suite, False)
                verify.run(suite, snap, image, verify.test_budget(suite, True))
                args = docker.call_args.args[0]
                for flag in (f"--memory={memory}m", f"--memory-swap={memory}m", "--cpus=1",
                             "--read-only", "--pull=never", "no-new-privileges"):
                    self.assertIn(flag, args)
                self.assertEqual(args[args.index("--network") + 1], "none")
                self.assertEqual("--shm-size=512m" in args, suite == "browser")
                self.assertNotIn("--memory=3g", args)
                with self.assertRaises(ValueError):
                    verify.run(suite, snap, image, 4096)

    def test_pinned_build_stages_receive_no_project_files(self):
        for suite, (path, _) in verify.RECIPES.items():
            raw = (ROOT / path).read_bytes()
            dockerfile, cmd = verify.recipe(suite, raw)
            for forbidden in [b"ADD ", b"COPY ", b".local", b"/run/secrets", b" --mount", b"openwakeword"]:
                self.assertNotIn(forbidden, dockerfile)
            self.assertIn(b"USER ", dockerfile)
            self.assertEqual(bool(cmd), suite == "browser")
            self.assertEqual(b"--no-install-recommends ffmpeg " in dockerfile, suite == "web")
            if suite == "web":
                for binary in (b"ffmpeg", b"ffprobe"):
                    self.assertLess(dockerfile.index(binary + b" -version"), dockerfile.index(b"USER "))
                self.assertTrue(dockerfile.endswith(b"USER 65532:65532\n"))
            with self.assertRaises(ValueError):
                verify.recipe(suite, raw + b"# unreviewed\n")

    def test_networkless_execution_and_bounded_context(self):
        files = {"tests/test_x.py": b"pass", "app/sample.py": b"pass", "checks/browser.py": b"pass",
                 ".env": b"private", ".git/b1-dev/board.json": b"private", "devteam/board.py": b"pass",
                 "notes.md": b"private", "config/models.json": b"{}"}
        for suite, (path, _) in verify.RECIPES.items():
            files[path] = (ROOT / path).read_bytes()
            snap = Snapshot("test", files, {name: 0o111 if name == "app/sample.py" else 0 for name in files})
            recipe, _ = verify.recipe(suite, files[path])
            image = dict(tag=f"b1-dev-{suite}:" + "b" * 24, id=IMAGE,
                         recipe=hashlib.sha256(recipe).hexdigest())
            with patch.object(verify, "docker") as docker, patch("builtins.print"):
                verify.run(suite, snap, image)
                args, payload, _ = docker.call_args.args
                self.assertEqual(args[args.index("--network")+1], "none")
                self.assertEqual(args[args.index("--cap-drop")+1], "ALL")
                for flag in ("--rm", "--read-only", "--pull=never", "no-new-privileges", IMAGE,
                             "--memory=3g", "--memory-swap=3g", "--cpus=2"):
                    self.assertIn(flag, args)
                for flag in ("-v", "--volume", "--mount", "--device", "--gpus", "-p", "--publish"):
                    self.assertNotIn(flag, args)
                self.assertEqual("--shm-size=512m" in args, suite == "browser")
                with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
                    names = archive.getnames()
                    self.assertNotIn(".env", names)
                    self.assertNotIn(".git/b1-dev/board.json", names)
                    self.assertNotIn("notes.md", names)
                    self.assertEqual("checks/browser.py" in names, suite == "browser")
                    self.assertEqual("devteam/board.py" in names, suite == "team")
                    if "app/sample.py" in names:
                        self.assertEqual(archive.getmember("app/sample.py").mode, 0o755)
                        self.assertEqual(archive.getmember("tests/test_x.py").mode, 0o644)
                    self.assertTrue(all(entry.isreg() for entry in archive))
                for wrong in (None, dict(image, tag="b1-home-web:3"), dict(image, id="main"),
                              dict(image, recipe="old")):
                    with self.assertRaises(ValueError):
                        verify.run(suite, snap, wrong)
                docker.assert_called_once()

    def test_no_environment_or_docker_context_inheritance(self):
        with patch.object(subprocess, "run") as run:
            verify.docker(["run"], b"synthetic", 15)
        self.assertEqual(run.call_args.args[0][:3], ["docker", "--host", "unix:///var/run/docker.sock"])
        self.assertEqual(set(run.call_args.kwargs["env"]), {"PATH", "HOME", "DOCKER_BUILDKIT"})
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_git_metadata_excluded_from_build(self):
        self.assertIn(".git", (ROOT / ".dockerignore").read_text().splitlines())


class ModelSources(RepositoryFixture):
    def test_explicit_code_and_frozen_results(self):
        generator = "tools/build_discovery_catalog.py"
        names = {generator, "wled.yaml", "discovery.yaml", "deploy/Coherefile", "app/local_profiles.py", "tools/B1-Modellvergleich/vergleich.py",
                 "tools/B1-Medientest/cohere_asr.py", "tools/B1-Medientest/cohere_2.json"}
        report = "testergebnisse/versuch/bericht.json"
        for name in names | {report}:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
        self.git("add", "--", *sorted(names), report)
        self.git("commit", "-m", "Synthetische Messung")
        repo = Checkout(self.root)
        snap = repo.snapshot([], repo.head, lint=True)
        self.assertTrue(names <= snap.files.keys())
        self.assertNotIn(report, snap.files)
        for suite in ("web", "team", "browser"):
            with tarfile.open(fileobj=io.BytesIO(verify.archive(suite, snap))) as src:
                self.assertNotIn(report, src.getnames())
                self.assertNotIn("wled.yaml", src.getnames())
                self.assertNotIn("discovery.yaml", src.getnames())
                self.assertNotIn(generator, src.getnames())
                self.assertEqual("tools/B1-Medientest/cohere_asr.py" in src.getnames(), suite == "web")
        for path in (report, "wled.override.yaml", "wled.local.yaml", "discovery.local.yaml", "discovery.override.yaml",
                     "deploy/Coherefile.local", "deploy/Otherfile", "app/local_notes.py", "app/local_profiles.local.py",
                     "tools/build_discovery_catalog.local.py", "tools/other.py",
                     "tools/B1-Modellvergleich/test_fremd.py", "tools/B1-Medientest/.env",
                     "tools/B1-Medientest/../audio.py", "tools/privat/lauf.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                repo.validate_paths([path])
        (self.root / report).write_text("neu")
        with self.assertRaises(ValueError):
            repo.snapshot([], repo.head)
        with self.assertRaises(ValueError):
            repo.snapshot([report], repo.head)

    def test_report_links_are_blocked_even_when_tracked(self):
        path = self.root / "testergebnisse/bericht.md"
        path.parent.mkdir()
        path.write_text("Testdaten")
        self.git("add", "testergebnisse")
        self.git("commit", "-m", "Daten")
        alias = self.root / ".git/dummy"
        alias.hardlink_to(path)
        repo = Checkout(self.root)
        with self.assertRaises(ValueError):
            repo.snapshot([], repo.head)
        alias.unlink()
        path.unlink()
        path.symlink_to("../README.md")
        self.git("add", "testergebnisse")
        self.git("commit", "-m", "Link")
        repo = Checkout(self.root)
        with self.assertRaises(ValueError):
            repo.snapshot([], repo.head)

    def test_no_link_exception_for_reviewed_names(self):
        repo = Checkout(self.root)
        name = "tools/B1-Modellvergleich/vergleich.py"
        path = self.root / name
        path.parent.mkdir(parents=True)
        path.symlink_to(self.root / "README.md")
        with self.assertRaises(ValueError):
            repo.validate_paths([name])
        path.unlink()
        (self.root / "probe").write_text("test")
        path.hardlink_to(self.root / "probe")
        with self.assertRaises(ValueError):
            repo.validate_paths([name])


class ModelManifests(RepositoryFixture):
    def test_tracked_model_manifests_only_enter_the_web_archive(self):
        names = {"config/voice.json", "config/voices.json", "config/cpu.json"}
        (self.root / "config").mkdir()
        for name in names:
            (self.root / name).write_text("{}\n")
        self.git("add", "config")
        self.git("commit", "-m", "Synthetische Sprachmanifeste")
        repo = Checkout(self.root)
        snap = repo.snapshot([], repo.head, lint=True)
        for suite in ("team", "web", "browser"):
            with self.subTest(suite=suite), tarfile.open(fileobj=io.BytesIO(verify.archive(suite, snap))) as archive:
                self.assertEqual(names.intersection(archive.getnames()), names if suite == "web" else set())
        for path in ("config/voices.local.json", "config/cpu.local.json", "config/sub/cpu.json",
                     "config/other.json", "config/sub/voices.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                repo.validate_paths([path])


class Gateway(RepositoryFixture):
    def setUp(self):
        super().setUp()
        with store.transaction(self.root, write=True) as db:
            db["images"]["web"] = dict(id=IMAGE)
            job = board.create(db, self.repo, "Synthetisch", ["app/mod.py"], 2)
            self.ident = job["id"]
            self.agent = board.claim(job, self.repo, "a")["ticket"]
        self.run_suite = self.enterContext(patch.object(verify, "run"))
        self.capacity = self.enterContext(patch.object(verify, "capacity", return_value=Capacity(18000, .2)))
        # Only replace the verifier's clock. Git subprocesses also call time.sleep while waiting.
        self.clock = self.enterContext(patch.object(verify, "time", wraps=verify.time))

    def finish(self):
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, self.agent, "done", "Prüfplan")
            code = board.claim(job, self.repo, "c")["ticket"]
            board.complete(job, self.repo, code, "done", "Quellstand")

    def test_no_approval_for_pending_or_failed_tests(self):
        with self.assertRaises(ValueError):
            verify.verify(self.repo, self.ident)
        self.run_suite.assert_not_called()
        self.finish()
        self.run_suite.side_effect = subprocess.CalledProcessError(1, ["test"])
        with self.assertRaises(subprocess.CalledProcessError):
            verify.verify(self.repo, self.ident)
        with store.transaction(self.root) as db:
            job = board.get(db, self.ident)
            self.assertEqual(job["checks"]["state"], "failed")
            with self.assertRaises(ValueError):
                board.claim(job, self.repo, "qa", "review")

    def test_success_and_an_active_review_are_bound_to_this_checkout(self):
        self.finish()
        result = verify.verify(self.repo, self.ident)
        self.assertTrue(result["suites"]["web"]["passed"])
        with store.transaction(self.root, write=True) as db:
            ticket = board.claim(board.get(db, self.ident), self.repo, "qa")["ticket"]
        with self.assertRaises(ValueError):
            verify.verify(self.repo, self.ident)
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, ticket, "approve", "Ohne Befund")
            self.assertEqual(board.status(job, self.repo)["state"], "approved")
        self.run_suite.assert_called_once()

    def test_no_start_under_pressure(self):
        self.finish()
        self.capacity.return_value = Capacity(7167, .1)
        with self.assertRaises(ValueError):
            verify.verify(self.repo, self.ident)
        self.run_suite.assert_not_called()
        with store.transaction(self.root) as db:
            blocked = board.get(db, self.ident)["checks"]["suites"]["web"]
            self.assertFalse(blocked["passed"])
            self.assertEqual(blocked["memory_mib"], 3072)
            self.assertIn("7168 MiB", blocked["blocked"])
        result = verify.verify(self.repo, self.ident, compact=True)
        self.assertEqual(result["suites"]["web"]["memory_mib"], 512)
        self.assertNotIn("blocked", result["suites"]["web"])
        self.assertEqual(self.run_suite.call_args.args[3], 512)

    def test_build_checks_four_gib_reserve_before_docker(self):
        path = verify.RECIPES["team"][0]
        (self.root / path).parent.mkdir(exist_ok=True)
        (self.root / path).write_bytes((ROOT / path).read_bytes())
        with patch.object(verify, "docker") as docker, patch("builtins.print"):
            self.capacity.return_value = Capacity(7167, .1)
            with self.assertRaisesRegex(ValueError, "7168 MiB"):
                verify.prepare(self.repo, ["team"])
            docker.assert_not_called()
            self.capacity.return_value = Capacity(7168, .1)
            docker.return_value.stdout = IMAGE.encode()
            self.assertEqual(verify.prepare(self.repo, ["team"])["team"]["id"], IMAGE)
            docker.assert_called_once()

    def test_wait_before_start_is_optional_bounded_and_observable(self):
        self.finish()
        for wait in (-1, 3601):
            with self.assertRaises(ValueError):
                verify.verify(self.repo, self.ident, wait=wait)

        def observe(seconds):
            self.assertLessEqual(seconds, 5)
            self.run_suite.assert_not_called()
            with store.transaction(self.root) as db:
                checks = board.get(db, self.ident)["checks"]
                self.assertEqual(checks["state"], "running")
                self.assertIn("blocked", checks["suites"]["web"])

        self.capacity.side_effect = [Capacity(6400, .1), Capacity(10000, .2)]
        self.clock.sleep.side_effect = observe
        with patch("builtins.print"):
            result = verify.verify(self.repo, self.ident, wait=30)
        self.clock.sleep.assert_called_once()
        self.run_suite.assert_called_once()
        self.assertNotIn("blocked", result["suites"]["web"])
        self.assertTrue(result["suites"]["web"]["passed"])

    def test_cancel_during_resource_wait_never_launches(self):
        self.finish()
        self.capacity.return_value = Capacity(10000, 1.0)

        def stop(_):
            with store.transaction(self.root, write=True) as db:
                board.cancel(board.get(db, self.ident), self.repo)

        self.clock.sleep.side_effect = stop
        with patch("builtins.print"):
            with self.assertRaisesRegex(ValueError, "widerrufen"):
                verify.verify(self.repo, self.ident, wait=10)
        self.run_suite.assert_not_called()
        with store.transaction(self.root) as db:
            self.assertEqual(board.get(db, self.ident)["checks"], {})

    def test_changed_files_during_wait_invalidate_the_snapshot(self):
        self.finish()
        self.capacity.side_effect = [Capacity(None, .1), Capacity(18000, .2)]
        self.clock.sleep.side_effect = lambda _: self.source.write_text("changed\n")
        with patch("builtins.print"), self.assertRaisesRegex(ValueError, "Wartezeit"):
            verify.verify(self.repo, self.ident, wait=30)
        self.run_suite.assert_not_called()

    def test_wait_timeout_cannot_mark_a_run_successful(self):
        self.finish()
        self.capacity.return_value = Capacity(6000, .1)
        self.clock.monotonic.side_effect = [100, 102]
        with self.assertRaises(ValueError):
            verify.verify(self.repo, self.ident, wait=1)
        self.run_suite.assert_not_called()
        with store.transaction(self.root) as db:
            self.assertEqual(board.get(db, self.ident)["checks"]["state"], "failed")

    def test_explicit_browser_requirement_survives_failure_and_rework(self):
        self.finish()
        self.run_suite.side_effect = [None, ValueError("Browser rot"), None, None]
        with self.assertRaisesRegex(ValueError, "Browser rot"):
            verify.verify(self.repo, self.ident, browser=True)
        with store.transaction(self.root, write=True) as db:
            db["images"]["browser"] = dict(id=IMAGE)
            job = board.get(db, self.ident)
            board.reopen(job, self.repo, "code", "Browser korrigieren")
            fix = board.claim(job, self.repo, "fix")
            board.complete(job, self.repo, fix["ticket"], "done", "Ergänzt")
        result = verify.verify(self.repo, self.ident)
        self.assertEqual(list(result["suites"]), ["web", "browser"])

    def test_no_green_after_change_while_running(self):
        self.finish()
        self.run_suite.side_effect = lambda *a: self.source.write_text("changed\n")
        with self.assertRaises(ValueError):
            verify.verify(self.repo, self.ident)
        with store.transaction(self.root) as db:
            self.assertEqual(board.get(db, self.ident)["checks"]["state"], "failed")

    def test_cancel_during_tests_allows_no_next_suite_or_result(self):
        self.finish()
        def cancel(*args):
            with store.transaction(self.root, write=True) as db:
                board.cancel(board.get(db, self.ident), self.repo)
        self.run_suite.side_effect = cancel
        with self.assertRaises(ValueError):
            verify.verify(self.repo, self.ident, browser=True)
        self.run_suite.assert_called_once()
        with store.transaction(self.root) as db:
            job = board.get(db, self.ident)
            self.assertEqual(job["state"], "cancelled")
            self.assertEqual(job["checks"], {})
