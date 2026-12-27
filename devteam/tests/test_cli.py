"""Public CLI across fresh processes and one synthetic local repository."""
import json
import os
from pathlib import Path
import subprocess
import sys

from test_board import RepositoryFixture
from devteam.__main__ import parser


class Cli(RepositoryFixture):
    def cli(self, *args, code=0, level="2", data=None):
        env = dict(PATH=os.defpath, HOME=str(self.root), B1_AUTONOMY_MAX=level,
                   PYTHONPATH=str(Path(__file__).resolve().parents[2]))
        result = subprocess.run([sys.executable, "-B", "-m", "devteam", *args], input=data,
                                capture_output=True, timeout=10, cwd=self.root, env=env)
        self.assertEqual(result.returncode, code, result.stderr.decode())
        self.assertNotIn(b"Traceback", result.stderr)
        if code:
            return result.stderr.decode()
        return json.loads(result.stdout)

    def test_persistent_session_claim_release_and_cancel(self):
        self.assertEqual(self.cli("status")["jobs"], [])
        self.assertFalse((self.root / ".git/b1-dev").exists())
        job = self.cli("plan", "Projektwechsel", "app/mod.py", "tests/test_mod.py", "docs/mod.md")
        ident = job["id"]
        a = self.cli("claim", ident, "analyse")
        self.assertEqual(a["role"], "analysis")
        self.assertFalse(a["hub_suggestion_only"]["automatic"])
        self.assertEqual(self.cli("status", ident)["jobs"][0]["roles"]["analysis"]["ticket"], a["ticket"])
        self.cli("done", ident, a["ticket"], "Der Abbruch muss erhalten bleiben")
        c = self.cli("claim", ident, "code", "--role", "code")
        t = self.cli("claim", ident, "tests", "--role", "tests")
        self.assertEqual(t["hub_suggestion_only"]["model"], "qwen4-35b-a3b-strata-compact")
        self.assertEqual(c["write"], ["app/mod.py"])
        self.assertEqual(t["write"], ["tests/test_mod.py"])
        self.cli("release", ident, c["ticket"])
        self.cli("done", ident, c["ticket"], "Verspätet", code=1)
        self.assertCountEqual(self.cli("status")["jobs"][0]["ready"], ["code", "docs"])
        self.cli("forget", ident, "--confirm", code=1)
        self.cli("cancel", ident, level="0")
        self.cli("done", ident, t["ticket"], "Verspätet", code=1)
        self.assertEqual(self.cli("status", ident)["jobs"][0]["state"], "cancelled")
        self.cli("forget", ident, "--confirm", level="0", code=1)
        self.cli("forget", ident, "--confirm")
        self.assertFalse(self.cli("status")["jobs"])
        self.assertEqual(self.source.read_text(), "x = 1\n")

    def test_no_implicit_consent(self):
        self.cli("plan", "Auftrag", "app/mod.py", level="0", code=1)
        self.cli("plan", "Auftrag", "app/mod.py", "--level", "3", code=1)
        self.cli("plan", "api_key=synthetic", "app/mod.py", code=1)
        self.cli("prepare", "team", code=2)
        self.cli("prepare", "team", "--build", level="1", code=1)
        self.cli("test", "team", code=2)
        self.cli("advise", "job", "ticket", "--checked", code=2, data=b"x=1")
        self.cli("advise", "job", "ticket", "--confirmed-local", code=2, data=b"x=1")
        self.cli("advise", "job", "ticket", "--confirmed-local", "--checked",
                 code=1, data=b"secret=synthetic")
        self.assertEqual(self.repo.changed(), [])

    def test_local_inventory_without_socket(self):
        (self.root / "config").mkdir()
        meta = {"small": {"file": "synthetic.gguf", "backend": "test", "context": 8192}}
        (self.root / "config/models.json").write_text(json.dumps(meta))
        result = self.cli("inventory")
        self.assertEqual(result["jarvis_config"]["small"]["model"], "synthetic.gguf")
        self.assertEqual(result["advisor"], "aus")
        self.assertNotIn("listed", result)

    def test_hub_cases_are_offline_and_do_not_disclose_the_answer_key(self):
        catalog = self.cli("hub", "cases", level="0")
        self.assertTrue(catalog["suite"])
        cases = catalog["cases"]
        self.assertEqual({row["role"] for row in cases}, {"tests", "review"})
        self.assertEqual(len({row["id"] for row in cases}), len(cases))
        for row in cases:
            self.assertEqual(set(row), {"id", "role", "prompt"})
            self.assertTrue(row["prompt"].strip())
        self.assertFalse((self.root / ".git/b1-dev").exists())

    def test_hub_requires_explicit_consent_and_exact_readiness(self):
        # Parse the valid status form only. Never dispatch a live status request.
        status = parser().parse_args(["hub", "status", "--confirmed-local"])
        self.assertTrue(status.confirmed_local)
        self.cli("hub", "status", code=2)
        self.cli("hub", "status", "--confirmed", code=2)
        ready = ("--ready", "mistral5-nano-mxfp4-eval=demo@v1")
        for op, extra in (("bench", ()), ("advise", ("--checked",))):
            cmd = ("hub", op, "job", "ticket", *extra)
            self.cli(*cmd, *ready, code=2)
            self.cli(*cmd, "--confirmed-local", code=2)
        self.cli("hub", "advise", "job", "ticket", "--confirmed-local", *ready, code=2)

    def test_hub_measure_requires_target_consent_and_no_free_payload(self):
        base = ("hub", "measure", "job", "ticket")
        consent = ("--confirmed-local", "--allow-load")
        self.cli(*base, *consent, code=2)
        self.cli(*base, "b1", "--confirmed-local", code=2)
        self.cli(*base, "b1", "--allow-load", code=2)
        self.cli(*base, "b1", "--allow-load", "--confirmed-loc", code=2)
        self.cli(*base, "b1", *consent, "--ready", "demo", code=2)
        self.cli(*base, "both", *consent, "--confirmed-p40", "--prompt", "test", code=2)
        for target in ("p40", "both"):
            error = self.cli(*base, target, *consent, code=1)
            self.assertIn("--confirmed-p40", error)
        self.assertIn("--confirmed-p40", self.cli(*base, "b1", *consent, "--confirmed-p40", code=1))
        self.assertIn("unbekannt", self.cli(*base, "both", *consent, "--confirmed-p40", code=1))
        self.assertFalse((self.root / ".git/b1-dev").exists())

    def test_p40_benchmark_requires_explicit_options_and_a_live_ticket(self):
        ident = self.cli("plan", "Messung", "tests/test_mod.py")["id"]
        cmd = ("hub", "bench-p40", ident, "falsch")
        options = [("--confirmed-p40",), ("--ready", "mistral5-nano-mxfp4-eval=demo-nano@v1"),
                   ("--free-ram-mib", "8192"), ("--free-vram-mib", "2048")]
        args = [arg for option in options for arg in option]
        parsed = parser().parse_args([*cmd, *args])
        self.assertEqual((parsed.free_ram_mib, parsed.free_vram_mib), (8192, 2048))
        self.assertIn("Zuweisung", self.cli(*cmd, *args, code=1))
        for flag, *value in options:
            with self.subTest(flag=flag):
                rest = [arg for option in options if option[0] != flag for arg in option]
                self.cli(*cmd, *rest, code=2)
                self.cli(*cmd, *rest, flag[:-1], *value, code=2)
        for flag in ("--free-ram-mib", "--free-vram-mib"):
            self.cli(*cmd, flag, "1", *args, code=2)

    def test_p40_probe_requires_separate_load_permission_and_cannot_take_free_text(self):
        cmd = ("hub", "probe-p40", "job", "ticket")
        flags = ("--confirmed-p40", "--allow-load")
        args = parser().parse_args([*cmd, *flags])
        self.assertTrue(args.allow_load and args.confirmed_p40)
        for extra in [flags[:1], flags[1:], ("--confirmed-p40", "--allow"),
                      ("--confirmed-local", "--allow-load"), (*flags, "text"),
                      (*flags, "--ready", "name=demo@v1"), (*flags, "--checked")]:
            self.cli(*cmd, *extra, code=2)
        self.cli("hub", "bench-p40", "job", "ticket", *flags, code=2)

    def test_p40_accepts_no_free_text_or_local_confirmation(self):
        ready = ("--ready", "mistral5-nano-mxfp4-eval=demo-nano@v1")
        cmd = ("hub", "bench-p40", "job", "ticket", *ready, "--free-ram-mib", "8192",
               "--free-vram-mib", "2048")
        self.cli(*cmd, "--confirmed-local", code=2)
        self.cli(*cmd, "--confirmed-p40", "Freitext", code=2)
        self.cli(*cmd, "--confirmed-p40", "--checked", code=2)
        for op, extra in (("bench", ()), ("advise", ("--checked",))):
            self.cli("hub", op, "job", "ticket", *ready, *extra,
                     "--confirmed-local", "--confirmed-p40", code=2)

    def test_hub_refuses_before_access_and_does_not_store_input(self):
        ident = self.cli("plan", "Testideen", "tests/test_mod.py")["id"]
        analysis = self.cli("claim", ident, "analyse")["ticket"]
        ready = ("--confirmed-local", "--ready", "mistral5-nano-mxfp4-eval=demo@v1")
        both = (*ready, "--ready", "qwen4-35b-a3b-strata-compact=demo@v2")
        self.assertIn("Zuweisung", self.cli("hub", "bench", ident, "falsch", *ready, code=1))
        self.assertIn("Rollen", self.cli("hub", "advise", ident, analysis, "--checked", *both,
                                        code=1, data=b"x=1"))
        self.cli("done", ident, analysis, "Grenzwert prüfen")
        tests = self.cli("claim", ident, "tests")["ticket"]
        self.assertIn("Autonomiestufe", self.cli("hub", "bench", ident, tests, *ready, code=1, level="0"))
        self.assertIn("genau eine", self.cli("hub", "bench", ident, tests, *both, code=1))
        error = self.cli("hub", "advise", ident, tests, "--checked", *ready,
                         code=1, data=b"api_key=synthetic")
        self.assertIn("bereinigte", error)
        self.assertNotIn("synthetic", error)
        self.assertNotIn(b"synthetic", (self.root / ".git/b1-dev/board.json").read_bytes())

    def test_hub_credentials_cannot_be_saved_in_job_notes(self):
        synthetic = "b1k_" + "x" * 11 + "." + "y" * 43
        self.assertNotIn(synthetic, self.cli("plan", synthetic, "app/mod.py", code=1))
        ident = self.cli("plan", "Testauftrag", "app/mod.py")["id"]
        ticket = self.cli("claim", ident, "analyse")["ticket"]
        for key in ("Authorization", "cookie", "Passwort", "credentials"):
            error = self.cli("done", ident, ticket, json.dumps({key: "synthetic-field"}), code=1)
            self.assertNotIn("synthetic-field", error)
        self.assertNotIn(b"synthetic-field", (self.root / ".git/b1-dev/board.json").read_bytes())
        error = self.cli("done", ident, ticket, "Hinweis " + synthetic, code=1)
        self.assertNotIn(synthetic, error)
        self.assertNotIn(synthetic.encode(), (self.root / ".git/b1-dev/board.json").read_bytes())
        self.assertNotIn("done", self.cli("status", ident)["jobs"][0]["roles"]["analysis"])

    def test_reopen_after_missing_image_without_access_to_docker(self):
        (self.root / "deploy").mkdir()
        recipe = Path(__file__).resolve().parents[2] / "deploy/Dockerfile"
        (self.root / "deploy/Dockerfile").write_bytes(recipe.read_bytes())
        self.git("add", "deploy/Dockerfile")
        self.git("commit", "-m", "Synthetische Testbasis")
        ident = self.cli("plan", "Auftrag", "app/mod.py")["id"]
        for role in ("analysis", "code"):
            ticket = self.cli("claim", ident, "dev")["ticket"]
            self.cli("done", ident, ticket, "Geprüft")
        self.cli("check", ident, code=1)
        failed = self.cli("status", ident)["jobs"][0]
        self.assertEqual(failed["checks"]["state"], "failed")
        self.cli("claim", ident, "qa", "--role", "review", code=1)
        self.cli("reopen", ident, "code", "Ergänzung")
        again = self.cli("claim", ident, "dev")
        self.assertEqual(again["feedback"][0]["message"], "Ergänzung")
        self.assertEqual(again["role"], "code")
