"""Synthetic model files only. No real network, models, Hub or speech input."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import model_status
from bootstrap import assistant
from deploy import model_supply as supply


class SupplyTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.root = Path(cache.name)
        # Model storage is separate from the deliberately small test tmpfs.
        storage = patch.object(supply.shutil, "disk_usage")
        storage.start().return_value.free = 8 * supply.LIMIT
        self.addCleanup(storage.stop)
        self.blobs = self.root / "blobs"
        self.blobs.mkdir()
        self.specs = supply.catalog(Path(__file__).resolve().parents[1] / "config")
        self.data = b"synthetic"
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.one = {"vision": {"model.gguf": {"sha256": self.sha, "url": "https://huggingface.co/example"}}}
        self.dest = self.root / "assets/vision/model.gguf"
        self.status = self.root / "progress/models.json"

    def run_supply(self, online=False):
        return supply.supply(self.root, self.one, ["vision"], self.blobs, online=online)["vision"]

    def test_selected_only(self):
        env = dict(B1_MEMORY_ENABLED="true", B1_VISION_ENABLED="true")
        def select():
            return set(supply.selection(self.root, "start", env))
        self.assertFalse(select())
        for name in ("web", "voice", "gpu"):
            (self.root / (name+".ready")).touch()
        expected = {"nano", "2b", "whisper", "wake", "piper", "embeddings", "vision", "gpu"}
        self.assertEqual(select(),expected)
        env.update(B1_ASR="nano",B1_MEMORY_ENABLED="false",B1_VISION_ENABLED="false")
        self.assertEqual(select(),{"nano","wake","whisper","piper","gpu"})
        env.update(B1_ASR="whisper")
        self.assertNotIn("nano",select())
        env.update(B1_ASR="auto",B1_ENDPOINT_MODE="remote")
        self.assertEqual(select(),{"wake","whisper","piper"})
        self.assertNotIn("voices",select())
        self.assertEqual(supply.selection(self.root,"voices-install",env),["voices"])

    def test_sources_are_revocable_and_bound_to_catalog(self):
        with redirect_stdout(io.StringIO()):
            self.assertFalse(supply.approved(self.root,self.specs))
            supply.consent(self.root,self.specs,"allow")
            self.assertTrue(supply.approved(self.root,self.specs))
            self.specs["2b"]["config.json"]["sha256"]="0"*64
            self.assertFalse(supply.approved(self.root,self.specs))
            supply.consent(self.root,self.specs,"off")
            self.assertFalse((self.root/"model-sources").exists())
            (self.root/"model-sources").symlink_to(self.blobs)
            self.assertFalse(supply.approved(self.root,self.specs))

    def test_local_before_download_and_independent_copy(self):
        with patch.object(supply.request,"build_opener",side_effect=AssertionError()):
            self.assertEqual(self.run_supply(),"missing")
            src = self.blobs / self.sha
            src.write_bytes(self.data)
            self.assertEqual(self.run_supply(),"ready")
            src.write_bytes(b"changed")
            self.assertEqual(self.dest.read_bytes(),self.data)
            self.assertEqual(self.run_supply(True),"ready")

    def test_bad_import_no_overwrite_even_with_network(self):
        src = self.root / "import/vision/model.gguf"
        src.parent.mkdir(parents=True)
        src.write_bytes(b"wrong")
        with patch.object(supply.request,"build_opener",side_effect=AssertionError()):
            self.assertEqual(self.run_supply(True),"invalid")
            self.assertFalse(self.dest.exists())
            (self.blobs/self.sha).write_bytes(self.data)
            self.assertEqual(self.run_supply(),"ready")
            self.dest.write_bytes(b"existing")
            self.assertEqual(self.run_supply(),"invalid")
            self.assertEqual(self.dest.read_bytes(),b"existing")

    def test_linked_sources_and_destinations(self):
        src = self.blobs / self.sha
        other = self.root / "external"
        other.write_bytes(self.data)
        src.symlink_to(other)
        self.assertEqual(self.run_supply(),"invalid")
        src.unlink()
        src.write_bytes(self.data)
        (self.root/"assets").symlink_to(self.blobs)
        self.assertEqual(self.run_supply(),"invalid")
        self.assertFalse((self.blobs/"vision").exists())

    def test_only_verified_downloads_are_visible(self):
        for body,result in ((b"invalid","invalid"),(self.data,"ready")):
            stream = io.BytesIO(body)
            stream.status = 200
            with patch.object(supply.request,"build_opener") as client:
                client.return_value.open.return_value = stream
                self.assertEqual(self.run_supply(True),result)
                client.return_value.open.assert_called_once_with(self.one["vision"]["model.gguf"]["url"],timeout=45)
                self.assertEqual(self.dest.exists(),body==self.data)

    def test_redirect_must_stay_on_source_cdn(self):
        source = supply.request.Request("https://huggingface.co/example")
        dest = "https://us.aws.cdn.hf.co/model"
        for handler in (supply.Redirect(), assistant.HttpsOnly()):
            redirect = handler.redirect_request
            self.assertEqual(redirect(source,None,302,"",{},dest).full_url, dest)
            for url in ("http://huggingface.co/file","https://huggingface.co.invalid/x",
                        "https://user@huggingface.co/x","https://127.0.0.1/x",
                        "http://us.aws.cdn.hf.co/model","https://us.aws.cdn.hf.co.invalid/model",
                        "https://us.aws.cdn.hf.co@invalid.test/model","https://us.aws.cdn.hf.co:8080/model"):
                with self.subTest(handler=type(handler).__name__, url=url), self.assertRaises(ValueError):
                    redirect(source,None,302,"",{},url)

    def test_low_disk_space(self):
        (self.blobs/self.sha).write_bytes(self.data)
        with patch.object(supply.shutil,"disk_usage") as disk:
            disk.return_value.free = 768 * 1024**2
            self.assertEqual(self.run_supply(),"failed")
            self.assertFalse(self.dest.exists())

    def test_cohere_is_complete_and_exact(self):
        for k, entries in self.specs.items():
            if k not in supply.COHERE:
                continue
            self.assertEqual(len(entries),10)
            for name, spec in entries.items():
                sample = name.encode()
                spec["sha256"]=hashlib.sha256(sample).hexdigest()
                (self.blobs/spec["sha256"]).write_bytes(sample)
        def run():
            return supply.supply(self.root,self.specs,["nano","2b"],self.blobs)
        self.assertEqual(run(),{"nano":"ready","2b":"ready"})
        (self.root/"assets/cohere/2b/other").touch()
        self.assertEqual(run(),{"nano":"ready","2b":"invalid"})

    def test_report_contains_only_allowlisted_information(self):
        with redirect_stderr(io.StringIO()):
            supply.report(self.root,{"nano":"missing","whisper":"ready"},"offline")
            supply.report(self.root,{"cohere":"unavailable"},None,merge=True)
        row = model_status.supply(self.status)
        self.assertEqual(row["access"],"offline")
        self.assertEqual(row["models"],{"Cohere Nano":"missing","Whisper":"ready","Cohere-Dienst":"unavailable"})
        self.assertEqual(supply.NAMES, model_status.MODELS)
        bad = json.loads(self.status.read_bytes())
        bad["models"]["unexpected"]="private"
        self.status.write_text(json.dumps(bad))
        self.assertEqual(model_status.supply(self.status),{})
        self.status.write_bytes(b"?"*4096)
        self.assertEqual(model_status.supply(self.status),{})

    def test_worker_denies_missing_consent_and_offline(self):
        with patch.object(supply,"catalog",return_value=self.specs), patch.object(supply,"supply") as fetch:
            with patch.dict(os.environ,B1_IMPORT_ONLY="1"), self.assertRaises(ValueError):
                supply.main(["download",supply.stamp(self.specs),"nano"])
            with patch.dict(os.environ,B1_IMPORT_ONLY="0"), self.assertRaises(ValueError):
                supply.main(["download","wrong","nano"])
            fetch.assert_not_called()
