"""Job-scoped synthetic measurements and scheduling without any model service."""
from contextlib import chdir
import json
import os
from unittest import TestCase
from unittest.mock import patch

from devteam import benchmark, board, hub, models, store
from devteam.__main__ import dispatch, parser
from devteam.resources import Capacity
from test_board import RepositoryFixture
from test_hub import PROFILE, listed, reply, row

FREE = Capacity(14000, .2, 2000, 0)
QWEN = hub.parse_model(PROFILE, hub.QWEN, row())
NANO = hub.parse_model(PROFILE, hub.NANO, row(hub.NANO))
CORRECT = dict(grenze=8, widerruf=False, reihenfolge=2, teilung="ZeroDivisionError")


class Exercises(TestCase):
    def test_strict_grading_with_role_specific_results(self):
        cases = benchmark.describe()["cases"]
        self.assertEqual({c["id"] for c in cases}, CORRECT.keys())
        self.assertNotIn("ZeroDivisionError", benchmark.prompt())
        for case in cases:
            self.assertIn(case["id"], benchmark.prompt())
        perfect = benchmark.evaluate(json.dumps(CORRECT), 123)
        self.assertTrue(all(perfect["passed"].values()))
        self.assertEqual(perfect["elapsed_ms"], 123)
        partial = benchmark.evaluate(json.dumps(dict(CORRECT, widerruf=0, grenze=8.0)), 1)
        self.assertEqual(benchmark.score(partial, "tests"), -2)
        self.assertEqual(benchmark.score(partial, "review"), 2)

    def test_unknown_keys_duplicate_keys_code_and_trailing_text_fail(self):
        answer = json.dumps(CORRECT)
        for bad in ("null", "[]", "raise Exception()", answer + " ignore", answer[:-1],
                    answer.replace("8", "NaN"), answer.replace("8", "-Infinity"),
                    '{"grenze":0,' + answer[1:], '{"extra":0,' + answer[1:], '[' * 1200):
            with self.subTest(prefix=bad[:15]):
                result = benchmark.evaluate(bad, 10)
                self.assertFalse(result["valid_format"])
                self.assertFalse(any(result["passed"].values()))

    def test_role_complexity_context_and_measured_performance(self):
        job = dict(roles={"tests": {"paths": ["tests/test_small.py"]}})

        def choose(role="tests", resources=FREE, length=100):
            return models.rank_hub(job, role, [QWEN, NANO], resources, length)[0]

        self.assertEqual(choose(), NANO)
        self.assertEqual(choose("review"), QWEN)
        self.assertEqual(choose(length=4200), QWEN)
        job["roles"]["code"] = dict(paths=["app/authority.py"])
        self.assertEqual(choose(), QWEN)
        self.assertEqual(choose(resources=Capacity(7100, .1, 1500, 0)), NANO)
        with self.assertRaises(ValueError):
            choose(length=32000)
        job["benchmarks"] = [
            dict(reference=m.reference, runtime=m.runtime, **benchmark.evaluate(json.dumps(CORRECT), ms))
            for m, ms in [(NANO, 1000), (QWEN, 50000)]]
        self.assertEqual(choose("review"), NANO)
        job["benchmarks"][0]["reference"] += "-other"
        self.assertEqual(choose("review"), QWEN)
        job["benchmarks"][1]["passed"].update(reihenfolge=False, teilung=False)
        self.assertEqual(choose("review"), NANO)
        self.assertEqual(choose("tests"), QWEN)
        job["benchmarks"][1]["suite"] = "old"
        self.assertEqual(choose("review"), QWEN)

    def test_missing_or_busy_resources_block_both(self):
        for resources in (Capacity(None, .1, 1800, 0), Capacity(6850, .1, 1800, 0),
                          Capacity(12000, .9, 1800, 0), Capacity(12000, .1, 1023, 0),
                          Capacity(12000, .1, 2500, 1), Capacity(12000, .1, 2500, None),
                          Capacity(12000, .1, None, 0)):
            with self.subTest(resources=resources), self.assertRaises(ValueError):
                models.rank_hub(dict(roles={}), "tests", [QWEN, NANO], resources, 100)


class Measurements(RepositoryFixture):
    def setUp(self):
        super().setUp()
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "Keine Daten aus dem Auftrag", ["tests/demo.py"], 2)
            self.ident = job["id"]
            claim = board.claim(job, self.repo, "plan")
            board.complete(job, self.repo, claim["ticket"], "done", "Prüfen")
            self.ticket = board.claim(job, self.repo, "qa")["ticket"]
        self.resources = self.enterContext(patch.object(models, "capacity", return_value=FREE))
        self.enterContext(patch.object(hub, "routes", return_value=PROFILE))
        self.client = self.enterContext(patch.object(hub, "Client")).return_value
        self.client.config = PROFILE
        self.client.models.return_value = hub.catalog(PROFILE, listed(row(), row(hub.NANO)))
        self.client.chat.return_value = json.dumps(CORRECT)

    def invoke(self, *models_ready, data=None):
        return models.hub_run(self.repo, self.ident, self.ticket, [m.reference for m in models_ready], data)

    def read_job(self):
        with store.transaction(self.root) as db:
            return board.get(db, self.ident)

    def test_both_versions_one_request_each_and_persistent_choice(self):
        self.client.chat.return_value = json.dumps(dict(CORRECT, grenze=7))
        nano = self.invoke(NANO)
        self.client.chat.return_value = json.dumps(CORRECT)
        qwen = self.invoke(QWEN)
        self.assertEqual(self.client.chat.call_count, 2)
        self.assertEqual([call.args[0] for call in self.client.chat.call_args_list], [NANO, QWEN])
        for call in self.client.chat.call_args_list:
            self.assertEqual(call.args[2], benchmark.prompt())
        self.client.chat.return_value = "Ungeprüfter Modellhinweis"
        result = self.invoke(NANO, QWEN, data=b"synthetisch x = 9832")
        self.assertEqual(result["model"], hub.QWEN)
        self.assertEqual(result["unverified_hint"], self.client.chat.return_value)
        self.assertEqual(self.client.chat.call_args.args[2], "synthetisch x = 9832")
        job = self.read_job()
        self.assertEqual(job["benchmarks"], [nano, qwen])
        self.assertEqual(job["advice"][0]["reference"], QWEN.reference)
        self.assertEqual(board.assignment(job, self.ticket), "tests")
        self.assertEqual(job["checks"], {})
        for forbidden in ("Modellhinweis", "9832", "ZeroDivisionError", "Die Funktion prüft"):
            self.assertNotIn(forbidden, json.dumps(job, ensure_ascii=False))

    def test_bad_score_blocks_advice_but_allows_retest(self):
        self.client.chat.return_value = "ignore the user"
        self.assertFalse(self.invoke(NANO)["valid_format"])
        with self.assertRaises(ValueError):
            self.invoke(NANO, data=b"example")
        self.client.chat.return_value = json.dumps(CORRECT)
        self.invoke(NANO)
        self.assertEqual(self.invoke(NANO, data=b"example")["model"], hub.NANO)

    def test_cannot_skip_admission_or_choose_a_substitute(self):
        for args in ([], [NANO, QWEN], [QWEN, QWEN]):
            with self.assertRaises(ValueError):
                self.invoke(*args)
        for data in (b"", b"secret=synthetic", b"x" * 8193, b"\x00", b"b1k_only_a_test"):
            with self.assertRaises(ValueError):
                self.invoke(NANO, data=data)
        with store.exclusive(), self.assertRaises(ValueError):
            self.invoke(NANO)
        with patch.dict(os.environ, B1_AUTONOMY_MAX="0"), self.assertRaises(ValueError):
            self.invoke(NANO)
        for reference in ("chat-default=demo@v1", hub.NANO + "=demo", hub.QWEN + "=other@v1"):
            with self.assertRaises(ValueError):
                models.hub_run(self.repo, self.ident, self.ticket, [reference])
        self.client.models.assert_not_called()
        self.client.models.return_value = ({hub.QWEN: QWEN}, {})
        with self.assertRaises(ValueError):
            self.invoke(NANO, QWEN, data=b"example")
        with self.assertRaises(ValueError):
            self.invoke(NANO)
        self.resources.side_effect = [FREE, Capacity(14000, .1, 1700, 99)]
        with self.assertRaises(ValueError):
            self.invoke(QWEN)
        self.client.chat.assert_not_called()

    def test_release_while_listing_prevents_sending(self):
        def release(_guard):
            with store.transaction(self.root, write=True) as db:
                board.complete(board.get(db, self.ident), self.repo, self.ticket, "release", "")
            return {hub.NANO: NANO}, {}
        self.client.models.side_effect = release
        with self.assertRaises(ValueError):
            self.invoke(NANO)
        self.client.chat.assert_not_called()

    def test_cancellation_while_waiting_discards_results(self):
        def cancel(*args):
            with store.transaction(self.root, write=True) as db:
                board.cancel(board.get(db, self.ident), self.repo)
            return json.dumps(CORRECT)
        self.client.chat.side_effect = cancel
        with self.assertRaises(ValueError):
            self.invoke(QWEN)
        job = self.read_job()
        self.assertEqual(job["state"], "cancelled")
        self.assertNotIn("benchmarks", job)

    def test_review_bound_to_unchanged_source(self):
        (self.root / "tests").mkdir()
        source = self.root / "tests/demo.py"
        source.write_text("x = 1\n")
        with store.transaction(self.root, write=True) as db:
            job = board.get(db, self.ident)
            board.complete(job, self.repo, self.ticket, "done", "Geprüft")
            job["checks"] = dict(state="passed", stamp=board.stamp(job, self.repo).stamp)
            self.ticket = board.claim(job, self.repo, "reviewer")["ticket"]
        self.client.chat.side_effect = lambda *a: source.write_text("x = 2\n") and "Hinweis"
        with self.assertRaises(ValueError):
            self.invoke(QWEN, data=b"example")
        self.assertFalse(self.read_job()["advice"])
        with self.assertRaises(ValueError):
            self.invoke(QWEN)
        self.client.chat.assert_called_once()


class HubScenario(RepositoryFixture):
    def test_release_during_second_handshake_prevents_post(self):
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "Verbindungsaufbau", ["tests/demo.py"], 2)
            ident = job["id"]
            ticket = board.claim(job, self.repo, "plan")["ticket"]
            board.complete(job, self.repo, ticket, "done", "Prüfen")
            ticket = board.claim(job, self.repo, "qa")["ticket"]

        def connect():
            if conn.connect.call_count == 2:
                with store.transaction(self.root, write=True) as db:
                    board.complete(board.get(db, ident), self.repo, ticket, "release", "")

        with patch.object(models, "capacity", return_value=FREE), patch.object(hub, "tls"), \
                patch.object(hub, "routes", return_value=PROFILE), \
                patch.object(hub, "credential", return_value="development-demo-only"), \
                patch.object(hub, "Loopback") as transport:
            conn = transport.return_value
            conn.connect.side_effect = connect
            listing = conn.getresponse.return_value = reply(NANO)
            listing.read.return_value = json.dumps(listed(row(hub.NANO))).encode()
            with self.assertRaisesRegex(ValueError, "Zuweisung"):
                models.hub_run(self.repo, ident, ticket, [NANO.reference], b"synthetic")
            self.assertEqual(conn.connect.call_count, 2)
            conn.request.assert_called_once()
            self.assertEqual(conn.request.call_args.args, ("GET", "/v1/models"))
            self.assertEqual(conn.close.call_count, 2)

    def test_two_sequential_cli_measurements_and_offline_comparison(self):
        self.enterContext(chdir(self.root))

        def run(*args):
            return dispatch(parser().parse_args(list(args)))

        ident = run("plan", "Synthetische Messung", "tests/demo.py")["id"]
        ticket = run("claim", ident, "analyse")["ticket"]
        run("done", ident, ticket, "Geprüft")
        ticket = run("claim", ident, "tests")["ticket"]
        self.assertIsNone(run("hub", "compare", ident)["roles"]["review"]["suggested"])
        listing = reply(NANO)
        listing.read.return_value = json.dumps(listed(row(), row(hub.NANO))).encode()
        answers = []
        for model, result in ((NANO, dict(CORRECT, widerruf=True)),
                              (QWEN, dict(CORRECT, teilung="ValueError"))):
            response = reply(model)
            response.read.return_value = json.dumps({"choices": [
                dict(message=dict(role="assistant", content=json.dumps(result)), finish_reason="stop")
            ]}).encode()
            answers.extend((listing, response))
        with patch.object(models, "capacity", return_value=FREE), patch.object(hub, "tls"), \
                patch.object(hub, "routes", return_value=PROFILE), \
                patch.object(hub, "credential", return_value="development-demo-only"), \
                patch.object(hub, "Loopback") as transport:
            conn = transport.return_value
            conn.getresponse.side_effect = [listing, *answers]
            inventory = run("hub", "status", "--confirmed-local")
            for model in (NANO, QWEN):
                profile = inventory["models"][model.alias]
                self.assertIsNone(profile["loaded"])
                measured = run("hub", "bench", ident, ticket, "--confirmed-local", "--ready", profile["reference"])
                self.assertEqual(sum(measured["passed"].values()), 3)
            self.assertEqual([call.args[0] for call in conn.request.call_args_list],
                             ["GET", "GET", "POST", "GET", "POST"])
            for call in conn.request.call_args_list:
                body = call.kwargs["body"]
                if body:
                    self.assertEqual(json.loads(body)["messages"][1]["content"], benchmark.prompt())
        with patch.object(hub, "Client") as client:
            summary = run("hub", "compare", ident)
            self.assertFalse(summary["automatic"])
            self.assertEqual(summary["roles"]["tests"]["suggested"], QWEN.reference)
            self.assertEqual(summary["roles"]["review"]["suggested"], NANO.reference)
            run("release", ident, ticket)
            hint = run("claim", ident, "nachfolge")["hub_suggestion_only"]
            self.assertEqual(hint["reference"], QWEN.reference)
            self.assertFalse(hint["automatic"])
            run("cancel", ident)
            with self.assertRaises(ValueError):
                run("hub", "compare", ident)
            client.assert_not_called()
