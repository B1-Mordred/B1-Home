import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("assistant", ROOT / "bootstrap" / "assistant.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.data = b"stand-in model"
        self.model = Path(cache.name, "test.gguf")
        self.key = Path(cache.name, "key")
        self.source = dict(repository="example/model", revision="123", file="test.gguf",
                           sha256=hashlib.sha256(self.data).hexdigest())

    def prepare(self, fetch):
        with patch.object(app.shutil, "disk_usage", return_value=type("Usage", (), {"free": 4 << 30})):
            app.prepare(self.source, self.model, self.key, fetch)

    def test_verified_model_and_key_reused_offline(self):
        self.prepare(lambda *a, **k: io.BytesIO(self.data))
        old = self.key.read_bytes()
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o640)
        self.prepare(lambda *a, **k: self.fail("unexpected download"))
        self.assertEqual(self.model.read_bytes(), self.data)
        self.assertEqual(self.key.read_bytes(), old)

    def test_mismatch_never_replaces_existing_file(self):
        self.model.write_bytes(b"old")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.prepare(lambda *a, **k: io.BytesIO(b"wrong"))
        self.assertEqual(self.model.read_bytes(), b"old")
        self.assertFalse(self.key.exists())
        self.assertFalse(self.model.with_suffix(".partial").exists())

    def test_invalid_key_not_silently_overwritten(self):
        self.model.write_bytes(self.data)
        self.key.write_text("invalid")
        with self.assertRaises(ValueError):
            self.prepare(lambda *a, **k: self.fail("download"))
        self.assertEqual(self.key.read_text(), "invalid")

    def test_repair_only_adds_verified_missing_weights(self):
        with patch.object(app.shutil, "disk_usage") as disk:
            disk.return_value.free = 4 << 30
            app.prepare(self.source,self.model,self.key,lambda *a,**k:io.BytesIO(self.data),repair=True)
            self.assertEqual(self.model.read_bytes(),self.data)
            self.assertFalse(self.key.exists())
            self.model.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                app.prepare(self.source,self.model,self.key,lambda *a,**k:self.fail("download"),repair=True)
            self.assertEqual(self.model.read_bytes(),b"existing")

    def test_hide_reasoning_and_control_chars(self):
        self.assertEqual(app.visible({"content": "<think>a\nb</think>Alles\x07 gut",
                                      "reasoning_content": "internal"}), "Alles gut")
        with self.assertRaises(ValueError):
            app.visible({"content": "<think>unfinished"})

    def test_refuse_generated_tools(self):
        with self.assertRaises(ValueError):
            app.visible({"content": "run", "tool_calls": [{"name": "shell"}]})

    def test_small_alias_keeps_complete_turns(self):
        history = []
        response = {"choices": [{"message": {"content": "Hallo"}}]}
        with patch.object(app, "api", return_value=response) as call:
            for n in range(10):
                self.assertEqual(app.answer(str(n), history), "Hallo")
            path, data = call.call_args.args
            self.assertEqual(path, "/chat/completions")
            self.assertEqual(data["model"], "chat-default")
            self.assertFalse(data["chat_template_kwargs"]["enable_thinking"])
            self.assertNotIn("tools", data)
            self.assertEqual(len(history), 5)
            self.assertEqual(data["messages"][-2]["role"], "assistant")

    def test_no_remote_or_proxy_from_environment(self):
        self.key.write_text("test-only")
        with patch.object(app, "KEY", self.key), patch.dict(os.environ, {
            "OPENAI_BASE_URL": "https://example.invalid", "HTTP_PROXY": "http://example.invalid",
            "B1_HUB_URL": "https://example.invalid",
        }), patch.object(app.urllib.request, "build_opener") as build:
            build.return_value.open.return_value = io.BytesIO(b'{"data":[]}')
            self.assertEqual(app.api("/models"), {"data": []})
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "http://fast:8080/v1/models")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-only")
            self.assertEqual(build.call_args.args[0].proxies, {})
            with self.assertRaises(ValueError):
                build.call_args.args[1].redirect_request(None, None, 301, None, {}, "https://example.invalid")

    def test_oversized_input_stays_local(self):
        with patch.object(app, "api") as call, self.assertRaises(ValueError):
            app.answer("X" * (app.LIMIT + 1), [])
        call.assert_not_called()

    def test_reference_model_pins(self):
        models = json.loads(app.MANIFEST.read_text())
        self.assertEqual(models[app.ALIAS]["context"], 8192)
        agent = models["chat-quality"]
        self.assertGreaterEqual(agent["context"], 64000)
        self.assertEqual(agent["parallel"], 1)
        self.assertEqual(len(agent["files"]), 2)
        for obj in [models[app.ALIAS]] + agent["files"]:
            self.assertRegex(obj["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(obj["revision"], r"^[0-9a-f]{40}$")

    def test_voice_pins(self):
        for row in json.loads((ROOT / "config" / "voice.json").read_text()).values():
            self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(row["url"].startswith("https://"))

    def test_pinned_cpu_is_a_separate_local_import(self):
        profile = "granite-4.1-8b"
        row = json.loads(app.MANIFEST.with_name("cpu.json").read_text())[profile]
        self.assertEqual((row["source"],row["bytes"],row["context"]),("granite4.1:8b",5347914400,8192))
        self.assertEqual(row["sha256"],"ed902ac9eb6adce5a90c6a08c8ea201b50e23fdc5976d1cd0362006afac5309e")
        root = self.model.parent
        old, target = root/"chat-default.gguf", root/(profile+".gguf")
        old.write_bytes(b"old")
        (root/"cpu.json").write_text(json.dumps({profile:dict(row,bytes=len(self.data),sha256=self.source["sha256"])}))
        source = root/row["file"]
        with patch.dict(os.environ,B1_CPU_PROFILE=profile), patch.multiple(
                app,MODELS=root,IMPORT=root,MANIFEST=root/"models.json",KEY=self.key), patch.object(
                app.urllib.request,"build_opener",side_effect=AssertionError), patch.object(app.shutil,"disk_usage") as disk:
            disk.return_value.free = 7 << 30
            with self.assertRaises(ValueError):
                app.main("repair")
            source.symlink_to(old)
            with self.assertRaises(ValueError):
                app.main("repair")
            source.unlink()
            source.write_bytes(b"x"*len(self.data))
            with self.assertRaises(ValueError):
                app.main("repair")
            self.assertFalse(target.exists())
            source.write_bytes(self.data)
            disk.return_value.free = 1 << 30
            with self.assertRaises(OSError):
                app.main("repair")
            disk.return_value.free = 7 << 30
            app.main("repair")
            source.unlink()
            app.main("check-model")
            app.main("repair")
            self.assertEqual(target.read_bytes(),self.data)
            self.assertIn("Granite 4.1 8B",app.status())
            target.write_bytes(b"previous")
            source.write_bytes(self.data)
            for action in ("repair","prepare"):
                with self.assertRaises(ValueError):
                    app.main(action)
            self.assertEqual(target.read_bytes(),b"previous")
            self.assertEqual(old.read_bytes(),b"old")
            self.assertFalse(self.key.exists())

    def test_cpu_profile_is_an_identifier(self):
        for value in ("../other","chat-quality","granite",""):
            with patch.dict(os.environ,B1_CPU_PROFILE=value),self.assertRaises(ValueError):
                app.main("repair")

    def test_setup_chat_has_no_published_ports(self):
        compose = (ROOT / "compose.yaml").read_text()
        self.assertNotIn("docker.sock", compose)
        self.assertNotIn("ports:", compose)
        self.assertNotIn("network_mode: host", compose)
        self.assertIn("internal: true", compose)
        self.assertIn("networks: [private]", compose)


if __name__ == "__main__":
    unittest.main()
