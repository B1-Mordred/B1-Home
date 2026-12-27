"""Simulate the private Hub and its P40 route without connecting to a runtime."""
from contextlib import chdir, nullcontext
from dataclasses import replace
import hashlib
import json
import os
import time
from unittest import TestCase
from unittest.mock import patch

from devteam import benchmark, board, hub, models, store
from devteam.__main__ import dispatch, parser
from devteam.resources import Capacity, P40Capacity
from test_board import RepositoryFixture
from test_hub import PROFILE, listed, reply, row

FREE = Capacity(14000, .2, 2000, 0)
ANSWERS = dict(grenze=8, widerruf=False, reihenfolge=2, teilung="ZeroDivisionError")
VRAM_DECISION = dict(accepted=False, label="incompatible", reason="estimated VRAM exceeds physical GPU memory")


def worker(**changes):
    data = dict(b1_inference_host="P40", preferred_runtime=PROFILE.p40_worker,
                preferred_runtime_override=PROFILE.p40_worker, runtimes=[PROFILE.p40_worker])
    return row(hub.NANO, **(data | changes))


def large_worker(**changes):
    profile = dict(resource_label="incompatible", resource_decision=VRAM_DECISION.copy())
    return worker(**(profile | changes))


P40 = hub.parse_model(PROFILE, hub.NANO, worker(), p40=True)
LOCAL = hub.parse_model(PROFILE, hub.NANO, row(hub.NANO))
QWEN = hub.parse_model(PROFILE, hub.QWEN, row())


def listing(*rows):
    response = reply(P40)
    response.read.return_value = json.dumps(listed(*rows)).encode()
    return response


def answer(model=P40, **changes):
    response = reply(model)
    text = json.dumps(dict(ANSWERS, **changes))
    response.read.return_value = json.dumps(dict(choices=[
        dict(finish_reason="stop", message=dict(role="assistant", content=text))])).encode()
    return response


class Routes(TestCase):
    def test_only_exact_b1_vram_profile_is_specific_to_main_appliance(self):
        model = hub.parse_model(PROFILE, hub.NANO, large_worker(), p40=True)
        self.assertTrue(model.b1_vram_mismatch)
        self.assertFalse(model.on_b1)
        for alias in (hub.NANO, hub.QWEN):
            local = row(alias, resource_label="incompatible", resource_decision=VRAM_DECISION)
            self.assertNotIn(alias, hub.catalog(PROFILE, listed(local))[0])
        for decision in (None, {}, {"accepted": False}, dict(VRAM_DECISION, accepted=0),
                         dict(VRAM_DECISION, accepted=True), dict(VRAM_DECISION, label="blocked"),
                         dict(VRAM_DECISION, reason="estimated RAM exceeds physical host memory"),
                         dict(VRAM_DECISION, reason="P40 unavailable"), dict(VRAM_DECISION, extra=True)):
            with self.subTest(decision=decision):
                self.assertFalse(hub.catalog(PROFILE, listed(large_worker(resource_decision=decision)), p40=True)[0])
        for opts in (dict(resource_label=None), dict(resource_label="expected"), dict(b1_inference_host="B1"),
                     dict(preferred_runtime_override=None), dict(runtimes=[PROFILE.p40_worker, "localai"])):
            self.assertFalse(hub.catalog(PROFILE, listed(large_worker(**opts)), p40=True)[0])

    def test_strict_separation_same_alias_same_version(self):
        data = listed(worker(), row())
        self.assertEqual(hub.catalog(PROFILE, data)[0], {hub.QWEN: QWEN})
        self.assertIn("P40", hub.catalog(PROFILE, data)[1][hub.NANO])
        self.assertEqual(hub.catalog(PROFILE, data, p40=True)[0], {hub.NANO: P40})
        self.assertEqual(P40.reference, LOCAL.reference)
        self.assertFalse(P40.on_b1)
        self.assertTrue(LOCAL.on_b1)
        for rows in ([row(hub.NANO)], [worker(), worker()], [row(hub.NANO), worker()], [row()], []):
            self.assertFalse(hub.catalog(PROFILE, listed(*rows), p40=True)[0])
        with self.assertRaises(ValueError):
            hub.parse_model(PROFILE, hub.QWEN, row(), p40=True)

    def test_no_fallback_missing_override_or_unapproved_worker(self):
        for change in (dict(b1_inference_host="B1"), dict(b1_inference_host=None),
                       dict(preferred_runtime="localai"), dict(preferred_runtime_override=None),
                       dict(preferred_runtime_override="lan-localai-worker"),
                       dict(runtimes=[PROFILE.p40_worker, "localai"]), dict(runtimes=["lan-localai-worker"]),
                       dict(id="other"), dict(owned_by="unknown"), dict(status="available"),
                       dict(enabled=1), dict(operations=["embeddings"]), dict(root="unknown"),
                       dict(resource_decision={"accepted": 1}), dict(resolved_model=None),
                       dict(b1_context_budget={"schema": "b1.context-budget.v1", "context_tokens": True})):
            with self.subTest(change=change):
                self.assertFalse(hub.catalog(PROFILE, listed(worker(**change)), p40=True)[0])
        missing = worker()
        del missing["preferred_runtime_override"]
        self.assertFalse(hub.catalog(PROFILE, listed(missing), p40=True)[0])

    def test_current_operator_readings_and_reserves(self):
        P40Capacity(6912, 1024).require()
        for ram, vram in ((6911, 1500), (9999, 1023), (None, 1024), (8192, None),
                          (True, 1234), (7200, 1550.0), (-1, 1200)):
            with self.subTest(ram=ram, vram=vram), self.assertRaises(ValueError):
                P40Capacity(ram, vram).require()
        data = P40Capacity(6912, 1024)
        with patch("devteam.resources.time.clock_gettime", return_value=data.started + 121) as clock:
            with self.assertRaisesRegex(ValueError, "abgelaufen"):
                data.require()
            clock.assert_called_once_with(time.CLOCK_BOOTTIME)
        with patch("devteam.resources.time.clock_gettime", side_effect=OSError):
            with self.assertRaisesRegex(ValueError, "nicht sicher messbar"):
                P40Capacity(6912, 1024)

    def test_chat_cannot_send_text_to_p40_even_on_direct_call(self):
        with patch.object(hub, "routes", return_value=PROFILE), patch.object(hub, "tls"), \
                patch.object(hub, "credential", return_value="demo"):
            client = hub.Client(None)
        with patch.object(client, "_request") as send:
            for model in (P40, replace(P40, host="B1"), replace(LOCAL, host="P40")):
                with self.assertRaises(ValueError):
                    client.chat(model, "system", "arbitrary snippet", nullcontext())
            for wrong in (LOCAL, QWEN, replace(P40, alias=hub.QWEN)):
                with self.assertRaises(ValueError):
                    client.p40_benchmark(wrong, nullcontext())
            with patch.object(benchmark, "prompt", return_value="changed synthetic case"):
                with self.assertRaisesRegex(ValueError, "Fallkatalog"):
                    client.p40_benchmark(P40, nullcontext())
            send.assert_not_called()


class SyntheticOnly(RepositoryFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(chdir(self.root))
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "Unrelated project data", ["tests/demo.py"], 2)
            self.ident = job["id"]
            first = board.claim(job, self.repo, "plan")
            board.complete(job, self.repo, first["ticket"], "done", "Do not send")
            self.ticket = board.claim(job, self.repo, "testing")["ticket"]
        self.enterContext(patch.object(hub, "tls"))
        self.enterContext(patch.object(hub, "routes", return_value=PROFILE))
        self.login = self.enterContext(patch.object(hub, "credential", return_value="demo-access-key"))
        self.transport = self.enterContext(patch.object(hub, "Loopback"))
        self.conn = self.transport.return_value
        self.resources = self.enterContext(patch.object(models, "capacity", return_value=FREE))

    def run_cli(self, *args):
        return dispatch(parser().parse_args(["hub", *args]))

    def run_nano(self, reference=P40.reference):
        return self.run_cli("bench-p40", self.ident, self.ticket, "--confirmed-p40", "--ready", reference,
                            "--free-ram-mib", "8192", "--free-vram-mib", "2048")

    def probe(self):
        return self.run_cli("probe-p40", self.ident, self.ticket, "--confirmed-p40", "--allow-load")

    def snapshot(self):
        with store.transaction(self.root) as db:
            return board.get(db, self.ident)

    def test_b1_vram_warning_visible_on_status_and_resident_measurement(self):
        self.conn.getresponse.side_effect = [listing(large_worker()), listing(large_worker()), answer()]
        status = self.run_cli("status", "--confirmed-local")
        self.assertTrue(status["synthetic_only"][hub.NANO]["b1_vram_mismatch"])
        self.assertNotIn(hub.NANO, status["models"])
        self.assertTrue(self.run_nano()["b1_vram_mismatch"])
        self.assertNotIn("hub_start", self.snapshot())

    def test_probe_once_with_fixed_request_never_ranks_or_stores_text(self):
        self.conn.getresponse.side_effect = [listing(large_worker()), answer(grenze=7)]
        result = self.probe()
        self.assertEqual(result["state"], "answered")
        self.assertTrue(result["b1_vram_mismatch"] and result["synthetic_only"])
        self.assertEqual((result["host"], result["runtime"], result["reference"]),
                         ("P40", PROFILE.p40_worker, P40.reference))
        self.assertEqual(sum(result["passed"].values()), 3)
        self.assertEqual([c.args for c in self.conn.request.call_args_list],
                         [("GET", "/v1/models"), ("POST", "/v1/chat/completions")])
        body = self.conn.request.call_args.kwargs["body"]
        self.assertEqual(hashlib.sha256(body).hexdigest(), hub.P40_REQUEST_SHA256)
        job = self.snapshot()
        self.assertEqual(job["hub_start"], result)
        for private in ("ZeroDivisionError", "demo-access-key", "Entwicklungsaufgaben"):
            self.assertNotIn(private, json.dumps(job))
        self.assertNotIn("benchmarks", job)
        self.assertFalse(benchmark.latest(job))
        for ranking in models.compare(job, self.repo)["roles"].values():
            self.assertEqual(ranking["results"], [])
        with self.assertRaisesRegex(ValueError, "bereits vermerkt"):
            self.probe()
        self.login.assert_called_once()

    def assert_probe_error_once(self, status):
        response = answer()
        response.status = status
        self.conn.getresponse.side_effect = [listing(worker()), response]
        with self.assertRaisesRegex(hub.HubStatusError, str(status)):
            self.probe()
        response.read.assert_not_called()
        result = self.snapshot()["hub_start"]
        self.assertEqual((result["state"], result["http"]), ("http_error", status))
        self.assertNotIn("passed", result)
        with self.assertRaisesRegex(ValueError, "bereits vermerkt"):
            self.probe()
        self.assertEqual(self.conn.request.call_count, 2)

    def test_probe_busy(self):
        self.assert_probe_error_once(409)

    def test_probe_locked(self):
        self.assert_probe_error_once(423)

    def test_probe_unavailable(self):
        self.assert_probe_error_once(503)

    def test_probe_checks_b1_resources_again_before_post(self):
        self.conn.getresponse.return_value = listing(worker())
        self.resources.side_effect = [FREE, FREE, replace(FREE, gpu_busy=1)]
        with self.assertRaisesRegex(ValueError, "GPU"):
            self.probe()
        self.assertEqual(self.conn.request.call_count, 1)
        self.assertNotIn("passed", self.snapshot()["hub_start"])

    def test_probe_does_not_post_to_ambiguous_routes_or_on_other_resource_denials(self):
        for response in (listing(large_worker(), worker()), listing(row(hub.NANO)), listing(worker(
                resource_decision={"accepted": False})), listing(large_worker(
                    resource_decision=dict(VRAM_DECISION, reason="P40 busy")))):
            self.conn.getresponse.return_value = response
            with self.assertRaisesRegex(ValueError, "Kein Start"):
                self.probe()
            self.assertNotIn("hub_start", self.snapshot())
        self.assertEqual([c.args[0] for c in self.conn.request.call_args_list], ["GET"] * 4)

    def test_probe_rechecks_lock_ticket_limits_and_permissions(self):
        for confirmed, load in ((False, True), (True, False), (1, True), (True, 1)):
            with self.assertRaises(ValueError):
                models.probe_p40(self.repo, self.ident, self.ticket, confirmed=confirmed, allow_load=load)
        with store.exclusive(), self.assertRaises(ValueError):
            self.probe()
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"), self.assertRaises(ValueError):
            self.probe()
        self.resources.return_value = replace(FREE, gpu_busy=1)
        with self.assertRaises(ValueError):
            self.probe()
        self.login.assert_not_called()
        self.transport.assert_not_called()

    def test_probe_aborts_on_expired_catalog_and_marks_attempt(self):
        self.conn.getresponse.return_value = listing(worker())
        with patch.object(models, "boottime", side_effect=[1, 1, 122]), self.assertRaisesRegex(ValueError, "abgelaufen"):
            self.probe()
        self.assertEqual(self.snapshot()["hub_start"]["state"], "unconfirmed")
        self.assertEqual(self.conn.request.call_count, 1)

    def test_probe_revoke_during_tls_blocks_post(self):
        def connect():
            if self.conn.connect.call_count == 2:
                with store.transaction(self.root, write=True) as db:
                    board.cancel(board.get(db, self.ident), self.repo)
        self.conn.connect.side_effect = connect
        self.conn.getresponse.return_value = listing(worker())
        with self.assertRaisesRegex(ValueError, "inaktiv"):
            self.probe()
        self.assertEqual(self.conn.request.call_count, 1)
        self.assertNotIn("passed", self.snapshot()["hub_start"])

    def test_probe_released_ticket_discards_late_response(self):
        def receive():
            if self.conn.getresponse.call_count == 1:
                return listing(worker())
            with store.transaction(self.root, write=True) as db:
                board.complete(board.get(db, self.ident), self.repo, self.ticket, "release", "")
            return answer()
        self.conn.getresponse.side_effect = receive
        with self.assertRaisesRegex(ValueError, "Zuweisung"):
            self.probe()
        self.assertEqual(self.conn.request.call_count, 2)
        self.assertEqual(self.snapshot()["hub_start"]["state"], "pending")
        self.assertNotIn("passed", self.snapshot()["hub_start"])

    def test_probe_wrong_runtime_never_stores_result_or_retries(self):
        self.conn.getresponse.side_effect = [listing(worker()), answer(LOCAL)]
        with self.assertRaisesRegex(ValueError, "Route"):
            self.probe()
        result = self.snapshot()["hub_start"]
        self.assertEqual(result["state"], "unconfirmed")
        self.assertNotIn("passed", result)
        with self.assertRaisesRegex(ValueError, "bereits vermerkt"):
            self.probe()
        self.assertEqual(self.conn.request.call_count, 2)

    def test_status_separates_worker_and_never_uses_inference(self):
        self.conn.getresponse.side_effect = [listing(row(), worker(notes="do not disclose")),
                                             listing(worker(preferred_runtime_override=None))]
        status = self.run_cli("status", "--confirmed-local")
        self.assertEqual(set(status["models"]), {hub.QWEN})
        self.assertIn(hub.NANO, status["blocked"])
        self.assertEqual(status["synthetic_only"][hub.NANO],
                         dict(reference=P40.reference, host="P40", runtime=PROFILE.p40_worker,
                              context=32768, loaded=None))
        self.assertNotIn("do not disclose", json.dumps(status))
        invalid = self.run_cli("status", "--confirmed-local")
        self.assertFalse(invalid["synthetic_only"])
        self.assertIn("gesperrt", invalid["blocked"][hub.NANO])
        self.assertEqual([c.args for c in self.conn.request.call_args_list], [("GET", "/v1/models")] * 2)

    def test_one_fixed_payload_filtered_record_and_no_recommendation(self):
        self.conn.getresponse.side_effect = [listing(worker()), answer()]
        result = self.run_nano()
        self.assertEqual([c.args for c in self.conn.request.call_args_list],
                         [("GET", "/v1/models"), ("POST", "/v1/chat/completions")])
        self.assertTrue(all(c.args == (PROFILE.server_name, 443) for c in self.transport.call_args_list))
        body = self.conn.request.call_args.kwargs["body"]
        self.assertEqual(hashlib.sha256(body).hexdigest(), hub.P40_REQUEST_SHA256)
        payload = json.loads(body)
        self.assertEqual(payload, dict(model=hub.NANO, stream=False, temperature=0, b1_tools=[],
                                       max_tokens=1024, messages=[
                                           dict(role="system", content=benchmark.INSTRUCTION),
                                           dict(role="user", content=benchmark.prompt())]))
        self.assertEqual(result["host"], "P40")
        self.assertTrue(result["synthetic_only"])
        self.assertEqual(sum(result["passed"].values()), 4)
        job = self.snapshot()
        self.assertEqual(job["benchmarks"], [result])
        self.assertFalse(job["advice"])
        for secret in ("ZeroDivisionError", "demo-access-key", "Entwicklungsaufgaben"):
            self.assertNotIn(secret, json.dumps(job))
        self.assertFalse(benchmark.latest(job))
        for role, ranking in self.run_cli("compare", self.ident)["roles"].items():
            self.assertEqual(ranking["results"][0]["passed"], 2)
            self.assertIsNone(ranking["suggested"])
            self.assertEqual(models.handoff(job, self.repo, role)["model"], hub.QWEN)
        with self.assertRaises(ValueError):
            models.rank_hub(job, "tests", [P40], FREE, 12)

    def test_no_lan_score_in_b1_assignment_even_when_lan_is_better(self):
        self.conn.getresponse.side_effect = [listing(row(hub.NANO)), answer(LOCAL, grenze=7),
                                             listing(worker()), answer()]
        self.run_cli("bench", self.ident, self.ticket, "--confirmed-local", "--ready", LOCAL.reference)
        self.run_nano()
        job = self.snapshot()
        ranking = models.compare(job, self.repo)["roles"]["tests"]
        self.assertEqual([(r["host"], r["passed"]) for r in ranking["results"]], [("P40", 2), ("B1", 1)])
        self.assertEqual([r["host"] for r in models.handoff(job, self.repo, "tests")["evidence"]], ["B1"])
        self.assertEqual(len(benchmark.latest(job)), 1)
        self.assertEqual(models.rank_hub(job, "tests", [QWEN, LOCAL], FREE, 12)[0], LOCAL)

    def test_no_p40_route_for_local_bench_or_advice(self):
        self.conn.getresponse.return_value = listing(worker())
        for data in (None, b"example for a reviewer"):
            with self.assertRaisesRegex(ValueError, "B1-Route"):
                models.hub_run(self.repo, self.ident, self.ticket, [P40.reference], data)
        self.assertEqual([c.args for c in self.conn.request.call_args_list], [("GET", "/v1/models")] * 2)
        with self.assertRaises(ValueError):
            models.hub_run(self.repo, self.ident, self.ticket, [P40.reference], b"free text",
                           p40=P40Capacity(8192, 2048))
        self.assertEqual(self.conn.request.call_count, 2)

    def test_invalid_confirmation_lock_access_level_and_limits_block_before_login(self):
        with self.assertRaisesRegex(ValueError, "Referenz"):
            self.run_cli("bench", self.ident, self.ticket, "--confirmed-local", "--ready", hub.QWEN + "=other@v1")
        for ref in (QWEN.reference, "other=no@v", hub.NANO + "=bad", hub.NANO + "=other@v2"):
            with self.assertRaises(ValueError):
                self.run_nano(ref)
        with self.assertRaises(ValueError):
            models.hub_run(self.repo, self.ident, self.ticket, [P40.reference], p40=P40Capacity(6000, 2048))
        with store.exclusive(), self.assertRaises(ValueError):
            self.run_nano()
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"), self.assertRaises(ValueError):
            self.run_nano()
        self.resources.return_value = replace(FREE, gpu_busy=1)
        with self.assertRaises(ValueError):
            self.run_nano()
        self.login.assert_not_called()
        self.transport.assert_not_called()

    def test_p40_refuses_a_real_review_ticket(self):
        (self.root / "tests").mkdir()
        (self.root / "tests/demo.py").write_text("x = 1\n")
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, self.ticket, "done", "Prüfung")
            job["checks"] = dict(state="passed", stamp=board.stamp(job, self.repo).stamp)
            self.ticket = board.claim(job, self.repo, "reviewer")["ticket"]
        with self.assertRaisesRegex(ValueError, "Testticket"):
            self.run_nano()
        with self.assertRaisesRegex(ValueError, "Testticket"):
            self.probe()
        self.login.assert_not_called()

    def test_readings_expire_during_checkout_before_login(self):
        with patch("devteam.resources.time.clock_gettime", return_value=200) as clock:
            def slow_checkout(_):
                clock.return_value += 121
                return self.repo

            with patch("devteam.__main__.Checkout", side_effect=slow_checkout):
                with self.assertRaisesRegex(ValueError, "abgelaufen"):
                    self.run_nano()
        self.login.assert_not_called()
        self.transport.assert_not_called()

    def test_suspend_during_tls_setup_expires_readings_before_post(self):
        readings = P40Capacity(8192, 2048)
        self.conn.getresponse.return_value = listing(worker())
        def suspended(clock):
            self.assertEqual(clock, time.CLOCK_BOOTTIME)
            return readings.started + (121 if self.conn.connect.call_count >= 2 else 1)

        with patch("devteam.resources.time.clock_gettime", side_effect=suspended):
            with self.assertRaisesRegex(ValueError, "abgelaufen"):
                models.hub_run(self.repo, self.ident, self.ticket, [P40.reference], p40=readings)
        self.conn.request.assert_called_once()
        self.assertNotIn("benchmarks", self.snapshot())

    def test_no_post_on_wrong_version_placement_budget_or_busy_b1(self):
        for entry in (row(hub.NANO), worker(resolved_model={"id": "demo-nano", "version": "v2"}),
                      worker(b1_context_budget=dict(schema="b1.context-budget.v1", context_tokens=2600))):
            self.conn.getresponse.return_value = listing(entry)
            with self.assertRaises(ValueError):
                self.run_nano()
        self.resources.side_effect = [FREE, FREE, replace(FREE, gpu_busy=9)]
        self.conn.getresponse.return_value = listing(worker())
        with self.assertRaisesRegex(ValueError, "GPU"):
            self.run_nano()
        self.assertEqual([c.args for c in self.conn.request.call_args_list], [("GET", "/v1/models")] * 4)

    def test_late_revocation_no_post_after_tls(self):
        def revoke():
            if self.conn.connect.call_count == 2:
                with store.transaction(self.root, write=True) as db:
                    board.cancel(board.get(db, self.ident), self.repo)
        self.conn.connect.side_effect = revoke
        self.conn.getresponse.return_value = listing(worker())
        with self.assertRaisesRegex(ValueError, "inaktiv"):
            self.run_nano()
        self.conn.request.assert_called_once()
        self.assertEqual(self.conn.request.call_args.args, ("GET", "/v1/models"))

    def test_branch_change_between_listing_and_post_aborts(self):
        def reassign():
            self.git("switch", "-c", "feature/other")
            return listing(worker())
        self.conn.getresponse.side_effect = reassign
        with self.assertRaisesRegex(ValueError, "Branch"):
            self.run_nano()
        self.conn.request.assert_called_once()
        self.assertNotIn("benchmarks", self.snapshot())

    def test_synthetic_result_does_not_replace_preexisting_b1_measurement(self):
        legacy = dict(model=LOCAL.alias, reference=LOCAL.reference, runtime=LOCAL.runtime,
                      **benchmark.evaluate("{}", 2300))
        with store.transaction(self.root, write=True) as db:
            board.get(db, self.ident)["benchmarks"] = [legacy]
        self.conn.getresponse.side_effect = [listing(worker()), answer()]
        self.run_nano()
        job = self.snapshot()
        self.assertEqual(benchmark.latest(job), {(LOCAL.reference, LOCAL.runtime): legacy})
        for role, ranking in models.compare(job, self.repo)["roles"].items():
            self.assertIsNone(ranking["suggested"])
            self.assertIsNone(models.handoff(job, self.repo, role)["model"])
            with self.assertRaises(ValueError):
                models.rank_hub(job, role, [LOCAL], FREE, 12)

    def test_no_result_on_wrong_header_or_release_before_response(self):
        def finish():
            with store.transaction(self.root, write=True) as db:
                board.complete(board.get(db, self.ident), self.repo, self.ticket, "release", "")
            return answer()
        self.conn.getresponse.side_effect = [listing(worker()), answer(LOCAL)]
        with self.assertRaisesRegex(ValueError, "Route"):
            self.run_nano()
        self.conn.getresponse.side_effect = lambda: listing(worker()) if self.conn.request.call_count == 3 else finish()
        with self.assertRaisesRegex(ValueError, "Zuweisung"):
            self.run_nano()
        self.assertNotIn("benchmarks", self.snapshot())
        self.assertEqual(self.conn.request.call_count, 4)
