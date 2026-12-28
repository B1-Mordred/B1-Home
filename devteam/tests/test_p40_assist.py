"""Private development help. All credentials, git data, leases and replies are synthetic."""
from contextlib import chdir, redirect_stderr
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from devteam import benchmark, board, hub, p40, p40_access, store
from devteam.__main__ import dispatch, parser
from devteam.resources import Capacity
from test_board import RepositoryFixture
from test_hub import PROFILE, reply, row
from test_measurement import expiry
from test_p40 import large_worker, listing

WORKER = "lan-qwen-worker"
CONFIG = replace(PROFILE, p40_worker=WORKER)
ROW = large_worker(preferred_runtime=WORKER, preferred_runtime_override=WORKER, runtimes=[WORKER])
MODEL = hub.parse_model(CONFIG, hub.NANO, ROW, p40=True)
ACCESS = "b1k_" + "x" * 11 + "." + "z" * 43
FLAGS = ["--confirmed-p40", "--allow-load"]


class Helper(RepositoryFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(chdir(self.root))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home)))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "VertraulicherTitel", ["tests/demo.py"], 2)
            self.ident = job["id"]
            ticket = board.claim(job, self.repo, "analyse")["ticket"]
            board.complete(job, self.repo, ticket, "done", "LokaleNotiz")
        self.folder = store.state_dir(self.root)
        for name, value in (("hub.json", json.dumps(vars(CONFIG))), ("hub-ca.crt", "demo-ca")):
            path = self.folder / name
            path.write_text(value)
            path.chmod(0o600)
        self.cap = self.enterContext(patch.object(p40, "capacity", return_value=Capacity(8500, .1, None, None)))
        self.tls = self.enterContext(patch.object(hub, "tls"))
        self.login = self.enterContext(patch.object(hub.getpass, "getpass", return_value=ACCESS))
        self.conn = self.enterContext(patch.object(hub, "Loopback")).return_value
        self.conn.getresponse.side_effect = self.receive
        self.rows = [ROW]
        self.on_reply = {}
        self.fail = {}
        self.changes = {}
        self.answer = reply(MODEL)
        self.calls = []

    def receive(self):
        call = self.conn.request.call_args
        method, path = call.args
        self.calls.append(method)
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + ACCESS)
        if method in self.on_reply:
            self.on_reply[method]()
        response = reply(MODEL)
        if method in self.fail:
            response.status = self.fail[method]
            return response
        if method == "GET":
            self.assertEqual(path, "/v1/models")
            return listing(*self.rows)
        if method == "PUT":
            lease = json.loads(call.kwargs["body"])
            self.assertEqual(lease["model"], hub.NANO)
            renew = lease["operation"] == "renew"
            if renew:
                self.assertEqual((lease["acquisition_id"], lease["generation"]), (self.nonce, 27))
            else:
                self.assertEqual(lease["operation"], "acquire")
                self.nonce = lease["acquisition_id"]
                self.run_id = path.split("/")[3]
            content = dict(status="active", renewed=renew, lease_expires_at=expiry(300))
        elif method == "POST":
            self.assertEqual(path, "/v1/chat/completions")
            self.assertEqual(call.kwargs["headers"]["X-B1-Agent-Run"], self.run_id)
            self.body = json.loads(call.kwargs["body"])
            self.assertEqual(self.body["model"], hub.NANO)
            self.assertEqual(self.body["b1_tools"], [])
            return self.answer
        else:
            self.assertEqual(method, "DELETE")
            self.assertEqual(parse_qs(urlsplit(path).query)["acquisition_id"], [self.nonce])
            content = dict(status="released", released=True)
        self.assertEqual(urlsplit(path).path, f"/v1/agent-runs/{self.run_id}/lease")
        content.update(model=hub.NANO, runtime=WORKER, resolved_model=MODEL.resolved,
                       run_id=self.run_id, acquisition_id=self.nonce, generation=27, lease_protocol=2)
        content.update(self.changes.pop(method, {}))
        response.read.return_value = json.dumps(content).encode()
        return response

    def cli(self, *args, data=b""):
        with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(data))):
            return dispatch(parser().parse_args(args))

    def enable(self):
        result = self.cli("hub", "p40-on", *FLAGS, "--save-access")
        self.assertEqual(self.calls, ["GET"])
        self.calls.clear()
        self.assertNotIn(ACCESS, repr(result))
        self.assertTrue(result["enabled"])
        self.access = self.home / ".b1-home-entwicklung" / p40_access.filename(self.root)

    def claim(self, *opts, data=b"", role="tests"):
        return self.cli("claim", self.ident, "agent-" + role, "--role", role, *opts, data=data)

    def snapshot(self):
        with store.transaction(self.root) as db:
            return board.get(db, self.ident)

    def test_default_stays_offline(self):
        self.assertEqual(self.claim()["p40"]["state"], "off")
        self.login.assert_not_called()
        self.conn.connect.assert_not_called()
        self.assertFalse(self.cli("hub", "p40-status")["enabled"])

    def test_catalogue_only_activation_never_overwrites_or_blocks_on_build(self):
        with store.exclusive():
            self.enable()
            with self.assertRaises(ValueError):
                self.cli("hub", "p40-on", *FLAGS, "--save-access")
            result = self.claim()
        self.assertEqual(self.calls, [])
        self.assertEqual(result["p40"]["state"], "unavailable")
        self.assertEqual(board.assignment(self.snapshot(), result["ticket"]), "tests")
        self.login.assert_called_once()

    def test_unauthorized_hub_saves_nothing(self):
        self.fail["GET"] = 401
        with self.assertRaises(hub.HubStatusError):
            self.cli("hub", "p40-on", *FLAGS, "--save-access")
        self.assertEqual(self.calls, ["GET"])
        self.assertFalse(self.cli("hub", "p40-status")["enabled"])

    def test_draft_never_sends_or_enables(self):
        with patch.dict(os.environ, B1_AUTONOMY_MAX="1"):
            with self.assertRaises(ValueError):
                self.cli("hub", "p40-on", *FLAGS, "--save-access")
        self.login.assert_not_called()
        self.enable()
        self.cli("cancel", self.ident)
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "Entwurf", ["tests/demo.py"], 1)
            self.ident = job["id"]
            token = board.claim(job, self.repo, "analyse")["ticket"]
            board.complete(job, self.repo, token, "done", "Prüfen")
        self.assertEqual(self.claim()["p40"]["state"], "draft")
        self.assertEqual(self.calls, [])

    def test_clone_access_is_explicit_private_and_revocable_offline(self):
        for missing in range(3):
            flags = [True] * 3
            flags[missing] = False
            with self.assertRaises(ValueError):
                p40_access.enable(self.repo, confirmed=flags[0], allow_load=flags[1], save_access=flags[2])
        self.login.assert_not_called()
        self.enable()
        self.assertEqual(self.access.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.access.parent.stat().st_mode & 0o777, 0o700)
        self.assertNotIn(ACCESS, repr(p40_access.read(self.root)))
        self.assertTrue(self.cli("hub", "p40-status")["enabled"])
        self.assertNotIn("p40", self.claim("--no-p40"))
        other = self.home / "other"
        (other / ".git/b1-dev").mkdir(mode=0o700, parents=True)
        self.assertFalse(p40_access.status(other)["enabled"])
        (self.folder / "board.json").write_text("broken")
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"):
            self.assertFalse(self.cli("hub", "p40-off")["enabled"])
        self.assertFalse(self.access.exists())
        self.assertEqual(self.calls, [])

    def test_no_access_on_wrong_worker_or_ambiguous_route(self):
        for rows in ([row(hub.NANO)], [ROW, ROW], [dict(ROW, runtimes=[WORKER, "other"])]):
            self.rows = rows
            with self.assertRaises(ValueError):
                self.cli("hub", "p40-on", *FLAGS, "--save-access")
            self.assertFalse(p40_access.status(self.root)["enabled"])
        self.assertEqual(self.calls, ["GET"] * 3)

    def test_insecure_file_or_changed_ca_blocks_use(self):
        self.enable()
        self.access.chmod(0o644)
        self.assertEqual(self.cli("hub", "p40-status")["state"], "invalid")
        self.access.chmod(0o600)
        (self.folder / "hub-ca.crt").write_text("other-ca")
        self.assertEqual(self.claim()["p40"]["state"], "unavailable")
        self.assertEqual(self.calls, [])
        self.cli("hub", "p40-off")
        self.assertFalse(self.access.exists())

    def test_no_following_symlinks_or_hardlinks(self):
        self.enable()
        outside = self.home / "other"
        os.link(self.access, outside)
        self.assertFalse(p40_access.status(self.root)["enabled"])
        self.access.unlink()
        self.access.symlink_to(outside)
        self.assertFalse(p40_access.status(self.root)["enabled"])
        with self.assertRaises(ValueError):
            self.cli("hub", "p40-off")
        self.assertTrue(outside.is_file())

    def test_automatic_case_uses_no_metadata_and_no_untrusted_reply_is_stored(self):
        self.enable()
        claim = self.claim()
        self.assertEqual(claim["p40"]["unverified_hint"], "synthetisch")
        self.assertTrue(claim["p40"]["released"])
        self.assertEqual(self.calls, ["GET", "PUT", "GET", "POST", "DELETE"])
        self.assertEqual(self.body["messages"][1]["content"], p40.example([]))
        for private in (claim["ticket"], self.ident, "VertraulicherTitel", "LokaleNotiz", "demo.py", ACCESS):
            self.assertNotIn(private, repr(self.body))
        job = self.snapshot()
        self.assertEqual(job["advice"][0]["host"], "P40")
        for value in ("synthetisch", self.nonce, self.run_id, ACCESS, p40.example([])):
            self.assertNotIn(value, repr(job))
        self.assertEqual(p40.advise(self.repo, self.ident, claim["ticket"])["state"], "already_attempted")
        self.login.assert_called_once()

    def test_checked_review_after_check_stays_advisory(self):
        self.enable()
        ticket = self.claim("--no-p40")["ticket"]
        (self.root / "tests").mkdir()
        (self.root / "tests/demo.py").write_text("pass\n")
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, ticket, "done", "Test")
            job["checks"] = dict(state="passed", stamp=board.stamp(job, self.repo, lint=True).stamp)
        raw = b"def ratio(n, count): return n / count"
        claimed = self.claim("--checked-p40", role="review", data=raw)
        self.assertFalse(claimed["p40"]["automatic"])
        self.assertEqual(self.body["messages"][1]["content"], raw.decode())
        self.assertNotIn(raw.decode(), repr(self.snapshot()))
        self.assertEqual(self.snapshot()["state"], "active")

    def test_block_unsafe_stdin_before_claim(self):
        self.enable()
        for raw in (b"", b"x" * 8193, b"\xff", b"diff --git a b", b"USER: dialog", b"pin = 123",
                    b"http://test.invalid", b"demo@test.invalid", b"/home/demo", ACCESS.encode(),
                    b'{"role":"user","content":"synthetic"}'):
            with self.assertRaises(ValueError):
                self.claim("--checked-p40", data=raw)
        self.assertEqual(board.ready(self.snapshot()), ["tests"])
        self.assertEqual(self.calls, [])

    def test_scope_and_autonomy_rechecked_before_use(self):
        self.enable()
        ticket = self.claim("--no-p40")["ticket"]
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"):
            self.assertEqual(p40.advise(self.repo, self.ident, ticket)["state"], "unavailable")
        self.git("switch", "-c", "feature/other")
        self.assertEqual(p40.advise(self.repo, self.ident, ticket)["state"], "unavailable")
        self.assertEqual(self.calls, [])

    def test_only_fixed_examples_selected_from_paths(self):
        cases = {p40.example([prefix + "private-name.py"]) for prefix in
                 ("devteam/", "app/static/", "app/terminal", "deploy/", "tests/")}
        self.assertEqual(len(cases), 5)
        self.assertNotIn("private-name", repr(cases))

    def test_reject_unsafe_model_output_even_with_a_valid_route(self):
        self.enable()
        self.answer.read.return_value = self.answer.read.return_value.replace(b"synthetisch", b"password=fake")
        result = self.claim()["p40"]
        self.assertEqual(result["state"], "unavailable")
        self.assertTrue(result["released"])
        self.assertFalse(self.snapshot()["advice"])
        self.assertNotIn("password", repr(result))

    def test_one_time_explicit_input_no_storage(self):
        ticket = self.claim("--no-p40")["ticket"]
        result = self.cli("hub", "advise-p40", self.ident, ticket, *FLAGS, "--checked", data=b"synthetic case")
        self.assertEqual(result["state"], "answered")
        self.assertFalse(p40_access.status(self.root)["enabled"])
        self.assertFalse((self.home / ".b1-home-entwicklung").exists())

    def test_busy_scheduler_preserves_ticket_without_retry(self):
        self.enable()
        self.fail["PUT"] = 423
        claim = self.claim()
        self.assertEqual(claim["p40"]["state"], "busy")
        self.assertEqual(board.assignment(self.snapshot(), claim["ticket"]), "tests")
        self.assertEqual(self.calls, ["GET", "PUT"])
        self.assertFalse(self.snapshot()["advice"])

    def test_no_automatic_load_on_low_memory(self):
        self.enable()
        self.cap.return_value = Capacity(6100, .1, None, None)
        self.assertEqual(self.claim()["p40"]["state"], "unavailable")
        self.assertEqual(self.calls, [])

    def test_negative_same_role_measurement_vetoes_load(self):
        self.enable()
        with store.transaction(self.root, write=True) as db:
            board.get(db, self.ident)["benchmarks"] = [
                dict(host="P40", suite=benchmark.SUITE, model=hub.NANO, elapsed_ms=1200,
                     reference=MODEL.reference, runtime=WORKER, synthetic_only=True,
                     passed={key: False for key, *_ in benchmark.CASES})]
        self.assertEqual(self.claim()["p40"]["state"], "unsuitable")
        self.assertEqual(self.calls, ["GET"])

    def test_route_change_during_load_releases_without_post(self):
        self.enable()
        self.on_reply["PUT"] = lambda: self.rows.append(row(hub.NANO))
        self.assertEqual(self.claim()["p40"]["state"], "unavailable")
        self.assertEqual(self.calls, ["GET", "PUT", "GET", "DELETE"])

    def test_disable_while_waiting_drops_reply_and_releases(self):
        self.enable()
        self.on_reply["POST"] = lambda: p40_access.disable(self.repo)
        result = self.claim()["p40"]
        self.assertEqual(result, dict(state="discarded", released=True))
        self.assertEqual(self.calls[-1], "DELETE")
        self.assertFalse(self.snapshot()["advice"])
        self.assertEqual(self.snapshot()["p40_attempts"]["1-tests"]["state"], "discarded")

    def test_changed_files_before_chat_cancel_send(self):
        self.enable()
        self.on_reply["PUT"] = lambda: self.source.write_text("changed")
        self.assertEqual(self.claim()["p40"]["state"], "discarded")
        self.assertEqual(self.calls, ["GET", "PUT", "DELETE"])

    def test_expired_ticket_before_chat_cancel_send(self):
        self.enable()
        self.on_reply["PUT"] = lambda: self.cli("cancel", self.ident)
        self.assertEqual(self.claim()["p40"]["state"], "discarded")
        self.assertEqual(self.calls, ["GET", "PUT", "DELETE"])

    def test_release_error_suppresses_reply_and_warns(self):
        self.enable()
        self.changes["DELETE"] = dict(generation=28)
        self.assertEqual(self.claim()["p40"]["state"], "release_unconfirmed")
        self.assertIn("Rückgabe", self.errors.getvalue())
        self.assertFalse(self.snapshot()["advice"])

    def test_renewal_and_wrong_response_identity(self):
        self.enable()
        self.changes["PUT"] = dict(lease_expires_at=expiry(40))
        self.answer.headers["X-B1-Runtime"] = "other"
        self.assertEqual(self.claim()["p40"]["state"], "unavailable")
        self.assertEqual(self.calls, ["GET", "PUT", "PUT", "GET", "POST", "DELETE"])
        self.assertFalse(self.snapshot()["advice"])
