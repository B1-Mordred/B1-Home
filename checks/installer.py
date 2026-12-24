"""Black-box tests of the POSIX orchestration. Docker commands are recorded only."""
import os
from pathlib import Path
import tempfile
import shutil
import subprocess
import unittest


class Installer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for f in ("b1",".env.example"):
            shutil.copyfile(f,self.root/f)
        (self.root/"b1").chmod(0o700)
        self.trace=self.root/"trace"
        self.env={"TRACE":str(self.trace),"PATH":str(self.root)+":/usr/bin:/bin"}
        self.exe("docker", '''#!/bin/sh
echo "$@" >> "$TRACE"
if test "$1" = context; then echo unix:///var/run/docker.sock; fi
case "$*" in *--entrypoint*nvidia-smi*) if test -n "$GPU_FAIL"; then exit 1; fi ;; esac
exit 0
''')
        self.exe("nvidia-smi",'''#!/bin/sh
case "$*" in *driver_version*) echo 580.22.1;; *) echo 6144;; esac
''')

    def exe(self, name, text):
        p = self.root/name
        p.write_text(text)
        p.chmod(0o755)

    def invoke(self, step, success=True):
        self.trace.write_text("")
        r=subprocess.run(["/bin/sh","b1",step], cwd=self.root, env=self.env, capture_output=True)
        self.assertEqual(r.returncode==0,success,r.stderr.decode())
        return self.trace.read_text()

    def test_missing_vault_never_rekeys_existing_ciphertext(self):
        self.invoke("configure")
        key=self.root/".local/vault/master"
        self.assertEqual(len(key.read_text()),64)
        self.assertEqual(key.stat().st_mode & 0o777,0o600)
        key.unlink()
        self.invoke("start",False)
        self.assertFalse(key.exists())
        (key.parent/"initialized").unlink()
        (self.root/".local/state/memory.sqlite").write_bytes(b"encrypted-or-unknown")
        self.invoke("start",False)
        self.assertFalse(key.exists())
        self.invoke("stop")

    def test_order_and_offline(self):
        log = self.invoke("install")
        self.assertLess(log.index("assistant smoke"),log.index("build voice"))
        self.assertLess(log.index("assistant smoke"),log.index("pull strata"))
        self.assertNotIn("remote.yaml",log)
        self.assertIn("fetch gpu",log)
        self.assertIn("--wait-timeout 90 research",log)
        key=(self.root/".local/keys/login").read_text()
        self.assertEqual(len(key),48)
        self.assertNotIn(key,log)
        calls=self.invoke("start")
        self.assertNotIn(" fetch ",calls)
        self.assertNotIn(" pull ",calls)
        self.assertIn("--no-build",calls)
        self.assertEqual((self.root/".local/keys/login").read_text(),key)

    def test_cpu_usable_on_gpu_failure(self):
        self.env["GPU_FAIL"]="1"
        calls=self.invoke("install",False)
        self.assertIn("assistant smoke",calls)
        self.assertNotIn("fetch gpu",calls)
        self.assertIn("pull hermes",calls)
        self.assertNotIn("--wait-timeout 1800 strata",self.invoke("start"))

    def test_refuse_network_docker(self):
        self.env["DOCKER_HOST"]="tcp://host.invalid:2376"
        calls=self.invoke("install",False)
        self.assertNotIn("pull ",calls)

    def test_no_download_on_import(self):
        calls=self.invoke("offline-import")
        self.assertNotIn(" pull ",calls)
        self.assertNotIn(" build ",calls)
        self.assertIn("B1_IMPORT_ONLY=1",calls)
        self.assertNotIn("--wait-timeout 90 research",calls)

    def test_memory_and_idle_review(self):
        log=self.invoke("install")
        self.assertLess(log.index("fetch embeddings"),log.index("--wait-timeout 120 encoder"))
        self.assertIn("--wait-timeout 90 skill-lab",log)
        self.assertIn("--wait-timeout 120 encoder",self.invoke("start"))
        log=self.invoke("memory-check")
        self.assertIn("app.memorycheck --benchmark",log)
        self.assertIn("python -m app.review",log)
        self.env["B1_SKILL_REVIEW"]="false"
        self.assertNotIn("python -m app.review",self.invoke("memory-check"))
        self.env["B1_SKILLS_ENABLED"]="false"
        log=self.invoke("start")
        self.assertIn("stop skill-lab",log)
        self.assertIn("--wait-timeout 120 encoder",log)

    def test_memory_disabled(self):
        self.env["B1_MEMORY_ENABLED"]="false"
        log=self.invoke("install")
        self.assertIn("stop encoder skill-lab",log)
        self.assertNotIn("fetch embeddings",log)
        self.assertNotIn("--wait-timeout 90 skill-lab",log)
        self.assertNotIn("app.memorycheck",self.invoke("memory-check",False))

    def test_desk_profiles_and_local_checks(self):
        log=self.invoke("install")
        self.assertIn("build studio",log)
        self.assertIn("--wait-timeout 100 studio",log)
        self.assertIn("stop forge",log)
        self.assertIn("exec -T web python -m app.workcheck",self.invoke("work-check"))
        self.env["B1_WORKBENCH_ENABLED"]="false"
        log=self.invoke("start")
        self.assertIn("stop studio",log)
        self.assertNotIn("--wait-timeout 100 studio",log)
        self.invoke("work-check",False)

    def test_explicit_github_lease_and_offline(self):
        self.invoke("install")
        settings=self.root/".env"
        settings.write_text("B1_GITHUB_REPO=example/demo\nB1_GITHUB_BRANCH=main\n")
        self.assertNotIn("--wait-timeout 70 forge",self.invoke("start"))
        self.trace.write_text("")
        r=subprocess.run(["/bin/sh","b1","github-on"],cwd=self.root,env=self.env,input=b"FREIGEBEN\n",capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr.decode())
        self.assertIn("--wait-timeout 70 forge",self.trace.read_text())
        self.assertNotIn("--wait-timeout 70 forge",self.invoke("offline-import"))
        settings.write_text("B1_GITHUB_REPO=example/changed\n")
        self.assertNotIn("--wait-timeout 70 forge",self.invoke("start"))
        self.assertIn("stop forge",self.invoke("github-off"))

    def test_connections_require_consent_and_same_file(self):
        self.invoke("install")
        profile=self.root/".local/connections.json"
        profile.write_text('{"project":"A"}')
        self.assertNotIn("--wait-timeout 70 connect",self.invoke("start"))
        r=subprocess.run(["/bin/sh","b1","links-on"],cwd=self.root,env=self.env,
                         input=b"FREIGEBEN\n",capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr.decode())
        self.assertIn("--wait-timeout 70 connect",self.trace.read_text())
        self.assertEqual(profile.stat().st_mode & 0o777,0o600)
        self.assertNotIn("--wait-timeout 70 connect",self.invoke("offline-import"))
        profile.write_text('{"project":"B"}')
        self.assertNotIn("--wait-timeout 70 connect",self.invoke("start"))
        self.assertIn("stop connect",self.invoke("links-off"))

    def test_offline_start_overrides_egress_grants_without_download(self):
        self.invoke("install")
        (self.root/".local/remote.enabled").touch()
        (self.root/".local/github.enabled").write_text("/main")
        log=self.invoke("offline")
        self.assertIn("stop adapter forge connect research",log)
        for marker in (" pull "," fetch "," build ","--wait-timeout 70 forge","--wait-timeout 120 adapter",
                       "--wait-timeout 90 research","--wait-timeout 70 connect"):
            self.assertNotIn(marker,log)
        self.assertIn("--wait-timeout 120 web",log)
        self.assertIn("--wait-timeout 1800 strata",log)

    def test_isolated_search_disabled(self):
        self.env["B1_WEB_ENABLED"]="false"
        log=self.invoke("install")
        self.assertIn("stop research",log)
        self.assertNotIn("--wait-timeout 90 research",log)
        self.assertIn("--wait-timeout 90 web",log)


if __name__=="__main__":
    unittest.main()
