"""Exercise the Hub lease protocol with a synthetic checkout and an in-memory peer."""
from contextlib import chdir, redirect_stderr
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from devteam import benchmark, board, hub, measurement, models, store
from devteam.__main__ import dispatch, parser
from devteam.resources import Capacity
from test_board import RepositoryFixture
from test_hub import PROFILE, reply, row
from test_p40 import QWEN, answer, large_worker, listing, worker

FREE = Capacity(7920, .1, 1117, 0)
ROUTES = replace(PROFILE, p40_ref="demo-nano@v2")
P40 = replace(hub.parse_model(PROFILE, hub.NANO, worker(), p40=True), resolved=ROUTES.p40_ref)
SERIES = ["GET", "PUT", "POST", "DELETE"]


def expiry(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


class Measurement(RepositoryFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(chdir(self.root))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "Demo", ["tests/demo.py"], 1)
            analysis = board.claim(job, self.repo, "analysis")
            board.complete(job, self.repo, analysis["ticket"], "done", "Geprüft")
            self.ticket = board.claim(job, self.repo, "terminal", "tests")["ticket"]
            self.ident = job["id"]
        self.cap = self.enterContext(patch.object(measurement, "capacity", return_value=FREE))
        self.enterContext(patch.object(hub, "tls"))
        self.enterContext(patch.object(hub, "routes", return_value=ROUTES))
        self.login = self.enterContext(patch.object(hub, "credential", return_value="demo-safe-synthetic"))
        self.conn = self.enterContext(patch.object(hub, "Loopback")).return_value
        self.conn.getresponse.side_effect = self.receive
        self.active = None
        self.responses = {}
        self.acquire = {}
        self.renew = {}
        self.release = {}
        self.drop = None
        self.inactive = False
        name, version = P40.resolved.split("@")
        self.worker = large_worker(root=name, resolved_model=dict(id=name, version=version))

    def measure(self, target="both"):
        args = ["hub", "measure", self.ident, self.ticket, target, "--confirmed-local", "--allow-load"]
        if target != "b1":
            args.append("--confirmed-p40")
        return dispatch(parser().parse_args(args))

    def cancel(self):
        with store.transaction(self.root, write=True) as db:
            board.cancel(board.get(db, self.ident), self.repo)

    def snapshot(self):
        with store.transaction(self.root) as db:
            return board.get(db, self.ident)

    def calls(self):
        return [c.args[0] for c in self.conn.request.call_args_list]

    def receive(self):
        request = self.conn.request.call_args
        method, path = request.args
        if method == "GET":
            self.assertEqual(path, "/v1/models")
            self.assertIsNone(self.active)
            return listing(row(), self.worker)
        if method in self.responses:
            response = reply(P40)
            response.status = self.responses[method]
            return response
        if method == "PUT" and self.active:
            self.assertEqual(path, self.path)
            self.assertEqual(json.loads(request.kwargs["body"]), dict(
                model=self.active.alias, acquisition_id=self.nonce, operation="renew", generation=27))
            content = dict(status="active", renewed=True, lease_expires_at=expiry(300))
            changes = self.renew
        elif method == "PUT":
            body = json.loads(request.kwargs["body"])
            self.assertEqual(set(body), {"model", "operation", "acquisition_id"})
            self.assertEqual(body["operation"], "acquire")
            self.active = P40 if body["model"] == hub.NANO else QWEN
            self.path, self.nonce, self.run_id = path, body["acquisition_id"], path.split("/")[3]
            self.assertRegex(path, r"^/v1/agent-runs/dev-[a-f0-9]{32}/lease$")
            content = dict(status="active", renewed=False, lease_expires_at=expiry(300))
            changes = self.acquire
        elif method == "POST":
            self.assertEqual(path, "/v1/chat/completions")
            self.assertEqual(request.kwargs["headers"].get("X-B1-Agent-Run"), self.run_id)
            digest = hub.P40_REQUEST_SHA256 if self.active == P40 else hub.QWEN_REQUEST_SHA256
            self.assertEqual(hashlib.sha256(request.kwargs["body"]).hexdigest(), digest)
            if self.drop == method:
                raise TimeoutError
            response = answer(self.active)
            data = json.loads(response.read.return_value)
            data["usage"] = dict(completion_tokens=37, prompt_tokens=140, extra="raw-987-synthetic",
                                 prompt_tokens_details=dict(cached_tokens=0),
                                 completion_tokens_details=dict(reasoning_tokens=True))
            response.read.return_value = json.dumps(data).encode()
            return response
        else:
            self.assertEqual(method, "DELETE")
            self.assertEqual(urlsplit(path).path, self.path)
            query = parse_qs(urlsplit(path).query)
            self.assertEqual(query["acquisition_id"], [self.nonce])
            self.assertEqual(query["model"], [self.active.alias])
            content = dict(status="released", released=True)
            changes = self.release
        if self.drop == method:
            raise TimeoutError
        content.update(model=self.active.alias, runtime=self.active.runtime, resolved_model=self.active.resolved,
                       run_id=self.run_id, acquisition_id=self.nonce, generation=27, lease_protocol=2)
        content.update(changes)
        if self.inactive and method == "DELETE":
            content.pop("generation")
            content["already_inactive"] = True
        response = reply(self.active)
        response.read.return_value = json.dumps(content).encode()
        if method == "DELETE":
            self.active = None
        return response

    def test_pair_one_credential_two_distinct_runs_no_project_data(self):
        records = self.measure()
        self.assertEqual(self.calls(), SERIES * 2)
        self.login.assert_called_once()
        puts = [r for r in self.conn.request.call_args_list if r.args[0] == "PUT"]
        self.assertNotEqual(puts[0].args[1], puts[1].args[1])
        job = self.snapshot()
        self.assertEqual(records, job["benchmarks"])
        self.assertTrue(all(info["released"] is True for info in job["warm_attempts"].values()))
        self.assertEqual([r["host"] for r in records], ["P40", "B1"])
        for r in records:
            self.assertTrue(r["valid_format"])
            self.assertEqual(sum(r["passed"].values()), 4)
            self.assertEqual(r["usage"], dict(prompt_tokens=140, completion_tokens=37, cached_tokens=0))
            self.assertEqual(r["synthetic_only"], r["host"] == "P40")
            self.assertGreaterEqual(r["elapsed_ms"], 0)
            self.assertGreaterEqual(r["prepare_ms"], 0)
        for word in ("demo-safe-synthetic", "ZeroDivisionError", self.nonce, self.run_id, "raw-987-synthetic"):
            self.assertNotIn(word, json.dumps(job) + self.errors.getvalue())
        for role in models.compare(job, self.repo)["roles"].values():
            self.assertEqual(role["suggested"], QWEN.reference)
            self.assertEqual(len(role["results"]), 2)
            self.assertTrue(all("prepare_ms" in r for r in role["results"]))
        with self.assertRaisesRegex(ValueError, "bereits"):
            self.measure()
        self.assertEqual(self.calls().count("POST"), 2)

    def test_just_p40_then_resume_only_the_missing_model(self):
        self.measure("p40")
        self.assertFalse(benchmark.latest(self.snapshot()))
        self.assertEqual(self.calls(), SERIES)
        self.assertEqual([r["host"] for r in self.measure()], ["B1"])
        self.assertEqual(self.calls(), SERIES * 2)

    def test_missing_target_is_blocked_if_an_earlier_attempt_is_unconfirmed(self):
        self.responses["DELETE"] = 503
        with self.assertRaisesRegex(ValueError, "Rückgabe"):
            self.measure("p40")
        with self.assertRaisesRegex(ValueError, "Ungeklärt"):
            self.measure("b1")
        self.assertEqual(self.calls(), SERIES)
        self.login.assert_called_once()

    def test_b1_alone_when_idle_model_uses_most_vram(self):
        self.cap.return_value = replace(FREE, vram_mib=100)

        def after_load():
            if self.conn.connect.call_count == 3:
                self.cap.return_value = FREE

        self.conn.connect.side_effect = after_load
        self.assertEqual(self.measure("b1")[0]["reference"], QWEN.reference)
        self.assertEqual(self.calls(), SERIES)
        self.assertEqual(self.snapshot()["warm_attempts"]["B1"]["b1_vram_before_mib"], 100)

    def test_failure_after_p40_preserves_its_evaluation_and_skips_duplicate(self):
        def changed_before_second_chat():
            if self.conn.connect.call_count == 7:
                self.cap.return_value = replace(FREE, vram_mib=1023)

        self.conn.connect.side_effect = changed_before_second_chat
        with self.assertRaisesRegex(ValueError, "VRAM"):
            self.measure()
        self.assertEqual(self.calls(), SERIES + ["GET", "PUT", "DELETE"])
        job = self.snapshot()
        self.assertEqual([r["host"] for r in job["benchmarks"]], ["P40"])
        self.assertIsNone(models.compare(job, self.repo)["roles"]["tests"]["suggested"])
        self.assertTrue(job["warm_attempts"]["B1"]["released"])
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, self.ticket, "release", "")
            self.ticket = board.claim(job, self.repo, "again", "tests")["ticket"]
        with self.assertRaisesRegex(ValueError, "Ungeklärt"):
            self.measure()
        self.login.assert_called_once()

    def test_p40_uses_its_own_gpu(self):
        self.cap.return_value = replace(FREE, vram_mib=100)
        self.assertEqual(self.measure("p40")[0]["reference"], P40.reference)

    def test_refuse_before_credential_prompt(self):
        for low in (replace(FREE, free_mib=6143), replace(FREE, gpu_busy=1), replace(FREE, vram_mib=None),
                    replace(FREE, load=1.0)):
            self.cap.return_value = low
            with self.assertRaises(ValueError):
                self.measure()
        self.login.assert_not_called()

    def test_insufficient_ram_after_preparation_sends_no_chat(self):
        self.cap.return_value = replace(FREE, free_mib=6510)
        with self.assertRaisesRegex(ValueError, "RAM"):
            self.measure("b1")
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])
        self.assertFalse(self.snapshot()["warm_attempts"]["B1"]["attempted"])

    def test_old_protocol_and_unconfirmed_release_never_rank(self):
        self.acquire["lease_protocol"] = 1
        with self.assertRaisesRegex(ValueError, "Zuteilung"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])
        self.assertNotIn("benchmarks", self.snapshot())

    def test_wrong_version_or_host_no_lease(self):
        for wrong in (worker(), worker(b1_inference_host="other")):
            self.worker = wrong
            with self.assertRaises(ValueError):
                self.measure()
        self.assertEqual(self.calls(), ["GET", "GET"])
        self.assertNotIn("warm_attempts", self.snapshot())

    def test_route_changed_during_acquisition(self):
        self.acquire["resolved_model"] = "other@v2"
        with self.assertRaisesRegex(ValueError, "Zuteilung"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])
        self.assertNotIn("benchmarks", self.snapshot())

    def test_busy_before_preparation_never_retries(self):
        self.responses["PUT"] = 409
        with self.assertRaisesRegex(ValueError, "409"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT"])
        self.assertEqual(self.snapshot()["warm_attempts"]["P40"]["http"], 409)
        with self.assertRaisesRegex(ValueError, "Ungeklärt"):
            self.measure()
        self.login.assert_called_once()

    def test_post_rejected_still_surrenders_this_run(self):
        self.responses["POST"] = 423
        with self.assertRaisesRegex(ValueError, "423"):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())
        self.assertTrue(self.snapshot()["warm_attempts"]["P40"]["released"])

    def test_uncertain_release_stops_next_measurement(self):
        self.responses["DELETE"] = 503
        with self.assertRaisesRegex(ValueError, "Rückgabe"):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())
        with self.assertRaisesRegex(ValueError, "Ungeklärt"):
            self.measure()
        self.assertEqual(self.calls().count("PUT"), 1)

    def test_prepare_timeout_returns_nonce_without_guessing_a_generation(self):
        self.drop = "PUT"
        with self.assertRaisesRegex(ValueError, "Hub-Verbindung"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])
        self.assertNotIn("generation", parse_qs(urlsplit(self.conn.request.call_args.args[1]).query))
        self.assertTrue(self.snapshot()["warm_attempts"]["P40"]["released"])

    def test_timeout_with_already_finished_acquisition(self):
        self.drop = "PUT"
        self.inactive = True
        with self.assertRaisesRegex(ValueError, "Hub-Verbindung"):
            self.measure()
        state = self.snapshot()["warm_attempts"]["P40"]
        self.assertTrue(state["released"])
        self.assertFalse(state["attempted"])
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])

    def test_timeout_does_not_repeat_post(self):
        self.drop = "POST"
        with self.assertRaises(ValueError):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        self.assertTrue(self.snapshot()["warm_attempts"]["P40"]["attempted"])
        self.assertNotIn("benchmarks", self.snapshot())

    def test_renew_only_the_current_generation_after_a_long_start(self):
        self.acquire["lease_expires_at"] = expiry(90)
        self.measure("b1")
        self.assertEqual(self.calls(), ["GET", "PUT", "PUT", "POST", "DELETE"])
        self.assertEqual(len(self.snapshot()["benchmarks"]), 1)

    def test_suspend_during_chat_cannot_count_as_model_time(self):
        with patch.object(hub, "boottime", side_effect=[10, 11, 12, 193]), self.assertRaisesRegex(
                ValueError, "Zeitfenster"):
            self.measure("b1")
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())

    def test_clock_expiry_during_chat_prevents_scoring(self):
        with patch.object(hub, "time", wraps=time) as clock:
            clock.time.return_value = time.time()

            def after_deadline():
                if self.calls()[-1] == "POST":
                    clock.time.return_value += 301
                return self.receive()

            self.conn.getresponse.side_effect = after_deadline
            with self.assertRaisesRegex(ValueError, "Zeitfenster"):
                self.measure("b1")
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())

    def test_idle_after_renewal_before_post(self):
        self.acquire["lease_expires_at"] = expiry(90)

        def sample_after_renew():
            if self.calls() == ["GET", "PUT", "PUT"]:
                self.cap.side_effect = [replace(FREE, gpu_busy=41), FREE, FREE]
            return self.receive()

        self.conn.getresponse.side_effect = sample_after_renew
        with patch.object(measurement, "time", wraps=time) as clock:
            clock.sleep.return_value = None
            self.assertEqual(len(self.measure("b1")), 1)
            clock.sleep.assert_called_once_with(0.5)
        self.assertEqual(self.calls(), ["GET", "PUT", "PUT", "POST", "DELETE"])

    def test_busy_after_renewal_never_sends_or_reacquires(self):
        self.acquire["lease_expires_at"] = expiry(90)

        def busy():
            if self.calls() == ["GET", "PUT", "PUT"]:
                self.cap.return_value = replace(FREE, gpu_busy=41)
            return self.receive()

        self.conn.getresponse.side_effect = busy
        with patch.object(measurement, "time", wraps=time) as clock:
            clock.sleep.return_value = None
            with self.assertRaisesRegex(ValueError, "GPU"):
                self.measure("b1")
            self.assertEqual(clock.sleep.call_count, 10)
        self.assertEqual(self.calls(), ["GET", "PUT", "PUT", "DELETE"])

    def test_expired_even_on_renewal(self):
        self.acquire["lease_expires_at"] = self.renew["lease_expires_at"] = expiry(0)
        with self.assertRaisesRegex(ValueError, "abgelaufen"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "PUT", "DELETE"])
        self.assertFalse(self.snapshot()["warm_attempts"]["P40"]["attempted"])

    def test_revocation_before_renewal_returns_lease_without_refreshing_it(self):
        self.acquire["lease_expires_at"] = expiry(70)
        self.cancel_at(3)
        with self.assertRaises(ValueError):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])
        self.assertNotIn("benchmarks", self.snapshot())

    def test_wrong_generation_on_renewal_releases_original(self):
        self.acquire["lease_expires_at"] = expiry(90)
        self.renew["generation"] = 28
        with self.assertRaisesRegex(ValueError, "Zuteilung"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "PUT", "DELETE"])
        self.assertEqual(parse_qs(urlsplit(self.conn.request.call_args.args[1]).query)["generation"], ["27"])

    def test_inactive_without_generation_after_chat_stops_comparison(self):
        self.inactive = True
        with self.assertRaisesRegex(ValueError, "Rückgabe"):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        job = self.snapshot()
        self.assertEqual(job["warm_attempts"]["P40"]["state"], "unconfirmed")
        self.assertNotIn("benchmarks", job)
        self.assertFalse(models.compare(job, self.repo)["roles"]["review"]["results"])

    def test_conflicting_release_flags_stop_comparison(self):
        self.release["already_inactive"] = True
        with self.assertRaisesRegex(ValueError, "Rückgabe"):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())

    def test_unrelated_release_rejected(self):
        self.release["acquisition_id"] = "other"
        with self.assertRaisesRegex(ValueError, "Rückgabe"):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())

    def cancel_at(self, n):
        def revoke():
            if self.conn.connect.call_count == n:
                self.cancel()
        self.conn.connect.side_effect = revoke

    def test_release_warning_survives_revocation(self):
        self.responses["DELETE"] = 503
        self.cancel_at(4)
        with self.assertRaises(ValueError):
            self.measure()
        self.assertIn("Zuteilung unklar", self.errors.getvalue())
        self.assertNotIn("benchmarks", self.snapshot())

    def test_revoke_before_acquisition(self):
        self.cancel_at(2)
        with self.assertRaises(ValueError):
            self.measure()
        self.assertEqual(self.calls(), ["GET"])

    def test_revoke_before_post(self):
        self.cancel_at(3)
        with self.assertRaises(ValueError):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])
        self.assertNotIn("benchmarks", self.snapshot())

    def test_keyboard_interrupt_during_post_releases_and_records_uncertainty(self):
        def interrupt():
            if self.conn.request.call_args.args[0] == "POST":
                raise KeyboardInterrupt
            return self.receive()

        self.conn.getresponse.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        state = self.snapshot()["warm_attempts"]["P40"]
        self.assertEqual(state["state"], "unconfirmed")
        self.assertTrue(state["released"])
        self.assertTrue(state["attempted"])

    def test_revoke_after_post_discards_response(self):
        self.cancel_at(4)
        with self.assertRaises(ValueError):
            self.measure()
        self.assertEqual(self.calls(), SERIES)
        self.assertNotIn("benchmarks", self.snapshot())

    def test_fixed_payload_even_on_b1(self):
        with patch.object(benchmark, "prompt", return_value="other"), self.assertRaisesRegex(ValueError, "Fallkatalog"):
            self.measure("b1")
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])

    def test_suspend_after_preparation_is_rejected(self):
        with patch.object(measurement, "boottime", side_effect=[0, 1, 2, 18]), self.assertRaisesRegex(
                ValueError, "Bereitschaft"):
            self.measure()
        self.assertEqual(self.calls(), ["GET", "PUT", "DELETE"])

    def test_reject_review_ticket_before_credentials(self):
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, self.ticket, "done", "Prüfung")
            job["checks"] = dict(state="passed", stamp=board.stamp(job, self.repo).stamp)
            self.ticket = board.claim(job, self.repo, "reviewer")["ticket"]
        with self.assertRaisesRegex(ValueError, "Testticket"):
            self.measure("b1")
        self.login.assert_not_called()

    def test_expired_catalog_never_posts(self):
        with patch.object(measurement, "boottime", side_effect=[0, 61]), self.assertRaisesRegex(ValueError, "aktuell"):
            self.measure()
        self.assertEqual(self.calls(), ["GET"])

    def test_no_login_after_branch_change(self):
        self.git("switch", "-c", "feature/other")
        with self.assertRaises(ValueError):
            self.measure()
        self.login.assert_not_called()

    def test_level_zero_or_released_assignment(self):
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"), self.assertRaisesRegex(ValueError, "Autonomiestufe"):
            self.measure()
        with store.transaction(self.root, write=True) as db:
            board.complete(board.get(db, self.ident), self.repo, self.ticket, "release", "")
        with self.assertRaisesRegex(ValueError, "Zuweisung"):
            self.measure()
        self.login.assert_not_called()
