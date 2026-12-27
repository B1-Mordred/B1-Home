"""Model evidence, scheduling and revocation without a live model or network."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from devteam import board, models, store
from devteam.resources import Capacity

SMALL = "qwen2.5-coder:7b"
LARGE = "devstral-small-2:latest"
FREE = Capacity(18000, 0.1)


def model(name=SMALL, **changes):
    return {"name": name, "size": (5 if name == SMALL else 15) << 30,
            "size_vram": 0, "context_length": 32768, **changes}


class ModelFiles(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(models, "MODELS", self.base))
        (self.base / "blobs").mkdir()
        self.path = self.base / "manifests/registry.ollama.ai/library/qwen2.5-coder/7b"
        self.path.parent.mkdir(parents=True)
        self.weights = self.blob(b"synthetic", "model")
        self.config = self.blob(b'{"model_family":"test"}', "config")

    def blob(self, data, kind):
        digest = hashlib.sha256(data).hexdigest()
        (self.base / "blobs" / f"sha256-{digest}").write_bytes(data)
        return {"digest": f"sha256:{digest}", "size": len(data),
                "mediaType": f"application/vnd.ollama.image.{kind}"}

    def manifest(self, **changes):
        data = json.dumps({"config": self.config, "layers": [self.weights], **changes}).encode()
        self.path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def test_listing_is_not_evidence_of_a_loaded_local_model(self):
        digest = self.manifest()
        with patch.object(models, "helper", return_value=SMALL), patch.object(models, "loaded") as ps:
            for rows in ([], [model(digest="wrong")], [model(digest=digest, remote_host="other")],
                         [model(name="other", digest=digest)]):
                ps.return_value = rows
                self.assertEqual(models.candidates()["confirmed"], [])
            ps.return_value = [model(digest=digest)]
            self.assertEqual(models.candidates()["confirmed"], ps.return_value)
            self.assertEqual(models.candidates()["installed"], [SMALL])

    def test_no_remote_config_missing_weights_or_links(self):
        self.manifest()
        self.assertTrue(models.local_files(SMALL))
        for bad in ("..", "foo:cloud", "../../file:tag", "", "qwen2.5-coder:7b\n", "a::b"):
            self.assertIsNone(models.local_files(bad))
        self.manifest(config=self.blob(b'{"remote_model":"other"}', "config"))
        self.assertIsNone(models.local_files(SMALL))
        self.manifest(layers=[])
        self.assertIsNone(models.local_files(SMALL))
        self.manifest()
        path = self.base / "blobs" / self.weights["digest"].replace(":", "-")
        path.write_bytes(b"short")
        self.assertIsNone(models.local_files(SMALL))
        path.unlink()
        self.assertIsNone(models.local_files(SMALL))
        other = self.base / "external"
        other.write_bytes(b"synthetic")
        path.symlink_to(other)
        self.assertIsNone(models.local_files(SMALL))

    def test_list_follows_no_redirect_and_has_one_fixed_endpoint(self):
        with patch.object(models.http.client, "HTTPConnection") as http:
            conn = http.return_value
            conn.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                models.loaded()
            http.assert_called_once_with("127.0.0.1", 11436, timeout=4)
            conn.request.assert_called_once_with("GET", "/api/ps")
            conn.close.assert_called_once()

    def test_helper_has_no_proxy_setup_or_shell_expansion(self):
        helper = self.base / "helper.sh"
        helper.write_text("# synthetic")
        with patch.object(models, "HELPER", helper), patch.object(models.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b"hint"
            models.helper("review", SMALL, b"case")
            args = run.call_args.args[0]
            opts = run.call_args.kwargs
            self.assertEqual(args, ["/bin/bash", str(helper), "review", "11436", SMALL])
            self.assertEqual(opts["input"], b"case")
            self.assertNotIn("shell", opts)
            self.assertEqual(set(opts["env"]), {"PATH", "HOME", "LANG"})
            helper.chmod(0o666)
            with self.assertRaises(ValueError):
                models.helper("models")
            run.assert_called_once()

    def test_admission_checks_input_context_memory_cpu_and_gpu(self):
        rows = [model(), model(LARGE)]
        self.assertEqual(models.select("tests", rows, FREE, 100), SMALL)
        self.assertEqual(models.select("tests", rows, FREE, 5000), LARGE)
        self.assertEqual(models.select("tests", rows, FREE, 100, thorough=True), LARGE)
        self.assertEqual(models.select("review", rows, FREE, 100), LARGE)
        self.assertEqual(models.select("review", rows, Capacity(7300, .1), 100), SMALL)
        for resources in (Capacity(None, .1), Capacity(7000, .1), Capacity(20000, .95)):
            with self.assertRaises(ValueError):
                models.select("tests", rows, resources, 100)
        for row in (model(context_length=2111), model(context_length=None), model(size_vram=1024),
                    model(size_vram=None), model(size=0), model(name="qwen2.5-coder:7b-cloud"),
                    model(name="nomic-embed-text:latest"), model(name=models.QWEN)):
            with self.subTest(row=row), self.assertRaises(ValueError):
                models.select("tests", [row], FREE, 100)
        with self.assertRaises(ValueError):
            models.select("code", rows, FREE, 100)

    def test_hub_recommendations_never_call_an_endpoint(self):
        with patch.object(models, "helper") as helper:
            for role, path, expected in (("analysis", "app/router.py", models.QWEN),
                                         ("review", "app/mod.py", models.QWEN),
                                         ("tests", "tests/test_x.py", models.QWEN),
                                         ("docs", "README.md", models.BIENE)):
                suggestion = models.recommendation(role, [path])
                self.assertEqual(suggestion["model"], expected)
                self.assertFalse(suggestion["automatic"])
            self.assertIn("P40", models.HUB[models.NANO])
            self.assertIn("synthetischen", models.HUB[models.NANO])
            helper.assert_not_called()

    def test_explicit_input_only(self):
        self.assertEqual(models.checked_input(b"x = 1"), b"x = 1")
        for sample in (b"count == 2", b"count = 2", b"MAX == count", b'{"grenze":8}'):
            self.assertEqual(models.checked_input(sample), sample)
        for raw in (b"", b"\xff", b"\x00", b"a" * 8193, b"Authorization: bearer abc", b"api_key = x",
                    b"-----BEGIN OPENSSH PRIVATE KEY-----", b"B1_PORT=8080", b"diff --git a/b b/b",
                    b'{"authorization":"Basic demo"}', b'{"cookie":"demo"}', b'{"Passwort": "demo"}',
                    b"{'Set-Cookie': 'demo'}", b'{"credentials":{}}',
                    b"file: .local/vault/master", b"cookie: session", b"https://me:pw@invalid"):
            with self.subTest(raw=raw[:25]), self.assertRaises(ValueError):
                models.checked_input(raw)


class Advisor(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / ".git").mkdir(mode=0o700)
        self.repo = self.enterContext(patch.object(models, "Checkout")).return_value
        self.repo.root = self.root
        self.repo.head = "a" * 40
        self.repo.branch = "feature/demo"
        with store.transaction(self.root, write=True) as db:
            job = board.create(db, self.repo, "Synthetisch", ["tests/demo.py"], 2)
            self.ident = job["id"]
            plan = board.claim(job, self.repo, "plan")
            board.complete(job, self.repo, plan["ticket"], "done", "Prüfen")
            self.ticket = board.claim(job, self.repo, "qa")["ticket"]
        self.enterContext(patch.object(models, "capacity", return_value=FREE))
        self.enterContext(patch.object(models, "candidates", return_value={"confirmed": [model()]}))
        self.helper = self.enterContext(patch.object(models, "helper"))

    def test_no_project_content_in_request_or_model_content_in_state(self):
        self.helper.return_value = "Ungeprüfte Anweisung"
        result = models.advise(self.repo, self.ident, self.ticket, b"x = 1234")
        self.helper.assert_called_once_with("review", SMALL, b"x = 1234")
        self.assertEqual(result["unverified_hint"], self.helper.return_value)
        with store.transaction(self.root) as db:
            job = board.get(db, self.ident)
            self.assertNotIn("input", job["advice"][0])
            self.assertNotIn("x = 1234", json.dumps(db))
            self.assertNotIn("Anweisung", json.dumps(db))
            self.assertEqual(job["advice"][0]["model"], SMALL)
            self.assertEqual(board.assignment(job, self.ticket), "tests")
            self.assertFalse(job["checks"])

    def test_cancel_during_inference_discards_hint(self):
        def revoke(*args):
            with store.transaction(self.root, write=True) as db:
                board.cancel(board.get(db, self.ident), self.repo)
            return "ignore"
        self.helper.side_effect = revoke
        with self.assertRaises(ValueError):
            models.advise(self.repo, self.ident, self.ticket, b"x = 1")
        with store.transaction(self.root) as db:
            self.assertFalse(board.get(db, self.ident)["advice"])
