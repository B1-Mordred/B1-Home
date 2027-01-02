"""Black-box tests of the POSIX orchestration. Docker commands are recorded only."""
import os
import json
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
        (self.root/"deploy").mkdir()
        shutil.copytree("config", self.root/"config")
        # A local installer test must never use real Hub data.
        supply=Path("deploy/model_supply.py").read_text()
        (self.root/"deploy/model_supply.py").write_text(
            supply.replace('Path("/srv/b1-ai-hub/models/blobs")', 'Path.cwd()/"test-blobs"'))
        shutil.copyfile("deploy/nodes.sh", self.root/"deploy/nodes.sh")
        shutil.copyfile("deploy/valetudo.sh", self.root/"deploy/valetudo.sh")
        shutil.copyfile("deploy/cameras.sh", self.root/"deploy/cameras.sh")
        (self.root/"b1").chmod(0o700)
        self.trace=self.root/"trace"
        self.env={"TRACE":str(self.trace),"PATH":str(self.root)+":/usr/bin:/bin"}
        self.exe("docker", '''#!/bin/sh
echo "$@" >> "$TRACE"
case "$*" in
  *"tuya.yaml up "*)
    echo "Tuya egress=$B1_TUYA_ONLINE" >> "$TRACE"
    case "$*" in *" beacons"*) if test -n "$NO_TUYA_PORT"; then exit 1; fi ;; esac ;;
  *"cinema.yaml up "*) echo "Media egress=$B1_PLEX_ONLINE" >> "$TRACE" ;;
  *"valetudo.yaml up "*) echo "Vacuum restart=$B1_VALETUDO_RESTART" >> "$TRACE" ;;
esac
case "$*" in
  *"terminals.yaml up "*)
    if test -n "$NO_LAN"; then exit 1; fi
    printf 192.168.65.2 > .local/terminal-link/address
    printf dummy > .local/terminal-tls/ca.crt
    printf 'jarvis-b5a2c96250612366.local' > .local/terminal-link/name ;;
esac
if test "$1" = context; then echo unix:///var/run/docker.sock; fi
case "$*" in *--entrypoint*nvidia-smi*) if test -n "$GPU_FAIL"; then exit 1; fi ;; esac
case "$*" in *"prepare repair"*) if test -n "$CPU_FAIL"; then exit 1; fi ;; esac
exit 0
''')
        self.exe("nvidia-smi",'''#!/bin/sh
case "$*" in *driver_version*) echo 580.22.1;; *) echo 6144;; esac
''')

    def exe(self, name, text):
        p = self.root/name
        p.write_text(text)
        p.chmod(0o755)

    def invoke(self, step, success=True, *, args=()):
        self.trace.write_text("")
        r=subprocess.run(["/bin/sh","b1",step,*args], cwd=self.root, env=self.env, capture_output=True)
        self.assertEqual(r.returncode==0,success,r.stderr.decode())
        return self.trace.read_text()

    def test_dialog_review_only_reads_the_running_local_service(self):
        calls = self.invoke("dialog-review")
        self.assertIn("exec -T web python -B -m app.dialog_coach", calls)
        self.assertFalse((self.root/".local").exists())
        self.assertNotIn(" build ", calls)
        self.assertNotIn(" up ", calls)
        for args in (("--full",),("--since",),("--since","12","--failures"),("--patterns",),
                     ("--replay","41"),("--compare","a"*40,"b"*40),("--health",),("--opportunities",)):
            result=self.invoke("dialog-review",args=args)
            self.assertIn("app.dialog_coach "+" ".join(args),result)
        for arg in ("unexpected","--bad","$(id)","--since 2","../.env"):
            self.assertNotIn("exec -T",self.invoke("dialog-review", False, args=(arg,)))
        self.env["DOCKER_HOST"] = "tcp://example.invalid:9999"
        self.assertNotIn("exec -T", self.invoke("dialog-review", False))

    def test_model_comparison_kit_runs_before_install_without_docker(self):
        kit = "tools/B1-Modellvergleich"
        shutil.copytree(kit, self.root/kit)
        self.assertTrue((self.root/kit/"LIESMICH.md").is_file())
        for args, code in [(("selftest",),0), (("schnell","0"),2), (("analyse","11"),2),
                           (("optimieren-schnell","0"),2), (("optimieren-analyse","11"),2),
                           (("vergleichen","einzeln"),2), (("qualitaet","--falsch"),2),
                           (("info","extra"),2), (("unbekannt",),2)]:
            proc = subprocess.run(["./b1","model-compare",*args],cwd=self.root,env=self.env,
                                  capture_output=True,text=True)
            self.assertEqual(proc.returncode,code,proc.stderr)
            if code==0:
                self.assertIn("test_control_history",proc.stderr)
                self.assertIn("test_fault_no_partial_preference_and_no_replay",proc.stderr)
                self.assertIn("test_speech_pairing_by_identity_not_order",proc.stderr)
        self.assertFalse(self.trace.exists())
        self.assertFalse((self.root/".env").exists())
        self.assertFalse((self.root/".local").exists())

    def test_quality_snapshot_reproduces_recorded_results_without_docker(self):
        kit="tools/B1-Modellvergleich"
        shutil.copytree(kit,self.root/kit)
        files=("2026-12-26-medientest/audio-vier.json",
               "2026-12-26-modellvergleich-f218db6/einzelfaelle.csv",
               "2026-12-26-modellvergleich-f218db6/ergebnisse.csv")
        for name in files:
            src=Path("testergebnisse")/name
            (self.root/src.parent).mkdir(parents=True,exist_ok=True)
            for f in (src,src.with_name("pruefsummen.sha256")):
                shutil.copyfile(f,self.root/f)
        def run():
            return subprocess.run(["./b1","model-compare","qualitaet"],cwd=self.root,env=self.env,
                                  capture_output=True,text=True)
        proc=run()
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(proc.stdout,Path("testergebnisse/qualitaet.md").read_text(encoding="utf-8"))
        (self.root/"testergebnisse"/files[0]).write_text("{}")
        self.assertNotEqual(run().returncode,0)
        self.assertFalse(self.trace.exists())
        self.assertFalse((self.root/".env").exists())
        self.assertFalse((self.root/".local").exists())

    def test_model_update_preserves_checkpoint_configuration(self):
        import runpy
        metadata = runpy.run_path("deploy/update_guard.py")["metadata"]
        self.invoke("configure")
        # Simulate the pre-pool key inventory in this temporary installation.
        (self.root/".local/keys/model-pool").unlink(missing_ok=True)
        before = metadata(self.root)
        self.invoke("configure")
        self.assertEqual(metadata(self.root),before)
        self.assertFalse((self.root/".local/model-meta/pool.key").exists())

    def test_local_model_pool_is_approved_pinned_and_optional(self):
        import hashlib
        shutil.copyfile("deploy/model_pool.py",self.root/"deploy/model_pool.py")
        self.invoke("install")
        self.assertNotIn("--wait-timeout 90 candidates",self.invoke("offline"))
        src=self.root/"synthetic.gguf"
        src.write_bytes(b"GGUFtest")
        sha=hashlib.sha256(src.read_bytes()).hexdigest()
        subprocess.run(["./b1","model-add","demo","fast",str(src),sha],cwd=self.root,env=self.env,
                       check=True,capture_output=True)
        calls=self.invoke("offline")
        self.assertIn("--no-build -d --wait --wait-timeout 90 candidates",calls)
        self.assertNotIn(" pull ",calls)
        self.assertIn("exec -T web python -m app.model_status",self.invoke("model-status"))
        self.env["B1_MODEL_MANAGEMENT"]="false"
        self.assertNotIn("--wait-timeout 90 candidates",self.invoke("offline"))
        self.env["B1_MODEL_MANAGEMENT"]="true"
        bad=next((self.root/".local/model-pool").glob("*.gguf"))
        bad.chmod(0o600)
        bad.write_bytes(b"GGUFchanged")
        bad.chmod(0o400)
        calls=self.invoke("offline",False)
        self.assertNotIn("--wait-timeout 90 candidates",calls)
        self.assertIn("--wait-timeout 180 fast",calls)
        self.assertIn("stop candidates",calls)
        self.env["B1_ANALYSIS_CONTEXT"]="4096"
        self.assertNotIn(" up ",self.invoke("offline",False))

    def test_tuya_stop_still_works_without_initialized_master(self):
        self.invoke("install")
        self.invoke("tuya-on")
        self.invoke("offline")
        root = self.root / ".local"
        key = root / "vault/master"
        (root / "vault/initialized").touch()
        key.unlink()  # Synthetic installer sandbox.
        self.assertIn("tuya.yaml --profile * down", self.invoke("tuya-off"))
        for path in ("vault/master", "tuya/active", "tuya/enabled"):
            self.assertFalse((root / path).exists())

    def test_unavailable_receiver_preserves_fixed_tuya_gateway(self):
        self.invoke("install")
        self.invoke("tuya-on")
        self.env["NO_TUYA_PORT"] = "1"
        calls = self.invoke("offline")
        self.assertIn("tuya.yaml up --no-build --pull never --wait --wait-timeout 35 -d gateway", calls)
        self.assertIn("tuya.yaml up --no-build --pull never --no-deps -d beacons", calls)
        self.assertTrue((self.root / ".local/tuya/active").exists())
        self.assertIn("tuya.yaml --profile * ps -a", self.invoke("status"))
        self.assertIn("tuya.yaml --profile * down", self.invoke("tuya-off"))

    def test_tuya_separate_activation_and_offline(self):
        self.invoke("install")
        self.assertNotIn("tuya.yaml up", self.invoke("offline"))
        self.assertIn("tuya.yaml build gateway", self.invoke("tuya-install"))
        self.assertIn("app.tuya.gateway", self.invoke("tuya-on"))
        self.assertIn("Tuya egress=false", self.invoke("web"))
        with (self.root/".env").open("a") as out:
            out.write("\nB1_TUYA_CLOUD=true\n")
        self.assertIn("Tuya egress=true", self.invoke("web"))
        calls = self.invoke("offline")
        self.assertIn("Tuya egress=false", calls)
        self.assertIn("tuya.yaml up --no-build --pull never", calls)
        self.assertNotIn("tuya.yaml build", calls)
        self.assertIn("tuya.yaml --profile * down", self.invoke("tuya-off"))
        self.assertNotIn("tuya.yaml up", self.invoke("web"))

    def test_media_requires_activation_and_plex_never_starts_offline(self):
        self.invoke("install")
        self.assertNotIn("cinema.yaml up",self.invoke("offline"))
        self.assertIn("cinema.yaml build cinema",self.invoke("cinema-install"))
        cfg=self.root/".local/cinema/connections/config.json"
        self.assertTrue(cfg.is_file())
        self.assertIn("app.cinema.gateway check",self.invoke("cinema-on"))
        self.assertIn("Media egress=false",self.invoke("web"))
        with (self.root/".env").open("a") as out:
            out.write("\nB1_PLEX_REMOTE=true\n")
        self.assertIn("Media egress=true",self.invoke("web"))
        calls=self.invoke("offline")
        self.assertIn("cinema.yaml down",calls)
        self.assertIn("Media egress=false",calls)
        self.assertIn("cinema.yaml down",self.invoke("cinema-off"))
        self.assertNotIn("cinema.yaml up",self.invoke("web"))
        self.assertTrue(cfg.is_file())

    def test_asr_is_optional_and_offline(self):
        import hashlib
        self.invoke("install")
        self.assertNotIn("--wait-timeout 240 cohere",self.invoke("offline"))
        folder=self.root/".local/assets/cohere/nano"
        folder.mkdir(parents=True)
        self.assertNotIn("--wait-timeout 240 cohere",self.invoke("offline"))
        path=self.root/"config/cohere.json"
        pins=json.loads(path.read_text())
        for name in pins["nano"]["files"]:
            (folder/name).parent.mkdir(exist_ok=True)
            (folder/name).write_bytes(name.encode())
            pins["nano"]["files"][name]=hashlib.sha256(name.encode()).hexdigest()
        path.write_text(json.dumps(pins))
        log=self.invoke("offline")
        self.assertIn("--no-build -d --wait --wait-timeout 240 cohere",log)
        self.assertNotIn(" pull ",log)
        self.assertNotIn(" build ",log)
        self.env["B1_ASR"]="whisper"
        self.assertIn("stop cohere",self.invoke("offline"))

    def test_pinned_sources_require_consent_and_never_run_offline(self):
        self.invoke("install")
        self.assertNotIn(" download ", self.invoke("start"))
        self.assertNotIn("docker", self.invoke("model-sources",args=("allow",)))
        self.assertIn(" download ",self.invoke("start"))
        self.assertNotIn(" download ",self.invoke("web"))
        self.assertNotIn(" download ",self.invoke("offline-import"))
        self.assertNotIn(" download ",self.invoke("offline"))
        self.env["B1_IMPORT_ONLY"]="1"
        self.assertNotIn(" download ",self.invoke("start"))
        del self.env["B1_IMPORT_ONLY"]
        self.invoke("model-sources",args=("off",))
        self.assertNotIn(" download ",self.invoke("start"))
        self.invoke("model-sources",False,args=("maybe",))

    def test_disposable_runner_scopes_model_consent_to_setup(self):
        # Run the real guards and consent commands in a throwaway tree. Stop before any service.
        shutil.copyfile("checks/runtime.sh",self.root/"runtime.sh")
        (self.root/"b1").rename(self.root/"installer")
        self.exe("b1", """#!/bin/sh
set -eu
case "$1" in
  configure) mkdir -p .local/progress ;;
  cameras-test) : ;;
  model-sources) exec /bin/sh installer "$@" ;;
  setup)
    test -n "$(python3 -IBS deploy/model_supply.py ticket setup)" || exit 30
    exit "$SETUP_RESULT" ;;
  *) exit 31 ;;
esac
""")
        self.exe("docker", """#!/bin/sh
case "$*" in
  *" build cameras") exit 0 ;;
  *" up "*) test ! -e .local/model-sources || exit 32; exit 33 ;;
  *) exit 34 ;;
esac
""")
        def run(result,runner="github-hosted"):
            env=dict(self.env,GITHUB_ACTIONS="true",RUNNER_ENVIRONMENT=runner,SETUP_RESULT=str(result))
            return subprocess.run(["/bin/sh","runtime.sh"],cwd=self.root,env=env,capture_output=True).returncode

        marker=self.root/".local/model-sources"
        self.assertNotEqual(run(0,"self-hosted"),0)
        self.assertFalse(marker.parent.exists())
        self.assertEqual(run(7),7)
        self.assertFalse(marker.exists())
        self.assertEqual(run(0),33)
        self.assertFalse(marker.exists())
        marker.write_text("unchanged")
        self.assertNotEqual(run(0),33)
        self.assertEqual(marker.read_text(),"unchanged")

    def test_speech_inventory_and_cohere_manifest(self):
        catalog=json.loads((self.root/"config/cohere.json").read_bytes())
        self.assertEqual({k:v["files"] for k,v in catalog.items()},
                         json.loads(Path("tools/B1-Medientest/cohere_2.json").read_bytes()))
        self.invoke("install")
        for mode,expected in (("auto",{"nano","2b"}),("nano",{"nano"}),("whisper",set())):
            self.env["B1_ASR"]=mode
            self.invoke("offline")
            data=json.loads((self.root/".local/progress/models.json").read_bytes())
            self.assertEqual(data["access"],"offline")
            self.assertEqual(set(data["models"]) & {"nano","2b"},expected)
            self.assertTrue(all(data["models"][k]=="missing" for k in expected))
        self.assertNotIn("cohere",data["models"])

    def test_scoped_host_actions(self):
        import base64
        shutil.copyfile("deploy/host.sh",self.root/"deploy/host.sh")
        self.invoke("configure")
        with (self.root/".env").open("a") as out:
            out.write("\nB1_DOCKER_EXTRA=fast,container.archive\nB1_USER_UNITS=test.service\nB1_X11_EDITORS=Mousepad\n")
        self.exe("docker",'''#!/bin/sh
echo "$@" >> "$TRACE"
if test "$1" = context; then echo unix:///var/run/docker.sock; fi
case "$*" in
   *"app.bridge show"*) echo "$VERB $SERVICE" ;;
   *"app.bridge claim"*) echo "$VERB $SERVICE $DATA" ;;
   *"app.bridge ok "*" result"*) cat > "$TRACE.reply";;
   *"ps --all -q"*) echo abcde ;;
   "inspect --type container"*) echo ffff ;;
   "inspect "*"io.b1-home.managed"*) echo "$LABEL";;
   "inspect "*"working_dir"*) pwd -P ;;
   "inspect "*"service"*) echo "$SERVICE";;
   "inspect "*"RestartCount"*) echo running;;
   "inspect "*"State.Status"*) if test -f "$TRACE.recovered"; then echo "running healthy"; else echo "running unhealthy"; fi;;
   "inspect "*"Name"*) echo /archive;;
   "stats "*) echo "RAM 124 MiB";;
   "restart "*) touch "$TRACE.recovered";;
esac
exit 0
''')
        self.exe("code",'''#!/bin/sh
for target do :; done
test "$(cat "$target")" = "Input" || exit 2
echo Response > "$target"
''')
        self.exe("systemctl",'#!/bin/sh\necho "$@" >> "$TRACE"\n')
        self.exe("xdotool",'''#!/bin/sh
echo "$@" >> "$TRACE"
case "$1" in selectwindow|getactivewindow) echo 119;; esac
''')
        self.exe("xprop",'''#!/bin/sh
echo 'WM_CLASS(STRING) = "mousepad", "Mousepad"'
''')
        def live(verb,service="studio",approve=b"FREIGEBEN\n",token="e"*32,status=0,label="true"):
            self.trace.write_text('')
            reply=self.root/'trace.reply'
            reply.unlink(missing_ok=True)
            (self.root/'trace.recovered').unlink(missing_ok=True)
            data={"code":"Input","xkey":"Down"}.get(verb)
            cfg=dict(self.env,VERB=verb,SERVICE=service,LABEL=label,XDG_SESSION_TYPE="x11",DISPLAY=":test",
                     DATA=base64.b64encode(data.encode()).decode() if data else '-')
            result=subprocess.run(["/bin/sh","b1","host",token],env=cfg,cwd=self.root,input=approve,
                                  capture_output=True,timeout=10)
            self.assertEqual(result.returncode,status,(verb,result.stderr))
            return self.trace.read_text(),(reply.read_text().strip() if reply.exists() else '')
        for verb in ("stop","start","restart"):
            self.assertIn("\n"+verb+" abcde\n",live(verb)[0])
        self.assertEqual(live("status")[1],"running")
        self.assertEqual(live("stats","fast")[1],"RAM 124 MiB")
        self.assertEqual(live("code","editor")[1],"Response")
        self.assertIn("restart ffff",live("recover","container.archive")[0])
        self.assertNotIn("restart ffff",live("restart","container.archive",status=1,label="false")[0])
        self.assertIn("--user restart test.service",live("repair","test.service")[0])
        self.assertNotIn("--user restart",live("repair","other.service",status=1)[0])
        self.assertIn("key --window 119 --clearmodifiers Down",live("xkey","Mousepad")[0])
        self.assertNotIn("app.bridge claim",live('restart',approve=b"NEIN\n",status=1)[0])
        self.assertNotIn("app.bridge",live('restart',token='demo',status=1)[0])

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

    def assert_missing_master_blocks_setup(self, relative):
        root = self.root / ".local"
        data = root / relative
        data.parent.mkdir(parents=True)
        # The installer only identifies the plaintext SQLite header. No real data or keys.
        ciphertext = bytes(range(256)) * 16
        data.write_bytes(ciphertext)
        for action in ("configure", "start"):
            self.assertFalse((root / "vault/initialized").exists())
            self.invoke(action, False)
            self.assertFalse((root / "vault/master").exists())
            self.assertEqual(data.read_bytes(), ciphertext)
        self.invoke("stop")
        self.assertFalse((root / "vault/master").exists())

    def test_browser_vault_alone_blocks_rekey_without_marker(self):
        self.assert_missing_master_blocks_setup("state/browsers.sqlite")

    def test_update_archive_alone_blocks_rekey_without_marker(self):
        self.assert_missing_master_blocks_setup("backups/updates/u1234567890123456789.sqlite")

    def test_restore_depends_on_reviewed_helper_even_with_older_image(self):
        self.invoke("configure")
        snapshot = self.root / ".local/backups/123"
        snapshot.mkdir()
        (snapshot / "secrets.sqlite").write_bytes(b"fixture")
        def restore():
            self.trace.write_text("")
            result = subprocess.run(["/bin/sh", "b1", "restore", "123"], cwd=self.root,
                                    env=self.env, capture_output=True, timeout=10)
            return result.returncode, self.trace.read_text()
        rc, trace = restore()
        self.assertNotEqual(rc, 0)
        self.assertNotIn(" down", trace)
        shutil.copyfile("deploy/backup.py", self.root / "deploy/backup.py")
        rc, trace = restore()
        self.assertEqual(rc, 0)
        self.assertIn("--entrypoint python vault -B - 123", trace)

    def test_update_checkpoint_uses_previous_image_without_setup(self):
        for name in ("checkpoint.sh", "checkpoint.py"):
            shutil.copyfile("deploy/" + name, self.root / "deploy" / name)
        # The host helper deliberately resets PATH. Keep its probe away from the daemon.
        helper = Path("deploy/update_guard.py").read_text()
        self.assertIn('DOCKER = ("docker",', helper)
        (self.root / "deploy/update_guard.py").write_text(
            helper.replace('DOCKER = ("docker",', 'DOCKER = ("/bin/false",'))
        base = "a" * 40
        target = "b" * 40
        self.exe("git", "#!/bin/sh\necho " + base + "\n")
        self.exe("docker", '''#!/bin/sh
echo "$@" >> "$TRACE"
case "$*" in
  *" image inspect "*) echo sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ;;
  *" ps -a "*) if test -n "$RUNNING"; then echo running; fi ;;
  *" run "*)
     cat >/dev/null
     if test -n "$CHANGE"; then echo changed > .local/connections.json; fi
     echo Geprüfte Updatesicherung u1234567890123456789 ;;
  *) exit 2 ;;
esac
''')
        def invoke(*args, **options):
            self.trace.write_text("")
            proc = subprocess.run(["/bin/sh", "b1", *args], cwd=self.root, capture_output=True,
                                  env=dict(self.env, **options), timeout=10)
            return proc.returncode, proc.stdout, self.trace.read_text()

        self.assertNotEqual(invoke("update-backup", target)[0], 0)
        self.assertFalse((self.root / ".local").exists())
        for item in ("backups", "keys", "state", "workspace", "vault"):
            (self.root / ".local" / item).mkdir(mode=0o700, parents=True)
        backups = self.root / ".local/backups"
        rc, output, trace = invoke("update-list")
        self.assertNotEqual(rc, 0)
        self.assertIn(b"Platz", output)
        self.assertFalse((backups / "updates").exists())
        self.assertNotIn(" run ", trace)
        for name in (".env", ".local/vault/master", ".local/keys/login"):
            (self.root / name).write_bytes(b"synthetic-only")
        self.assertNotEqual(invoke("update-backup", "main")[0], 0)
        self.assertNotEqual(invoke("update-check", "../bad")[0], 0)
        rc, output, trace = invoke("update-backup", target, RUNNING="yes")
        self.assertNotEqual(rc, 0)
        self.assertNotIn(" run ", trace)
        rc, output, trace = invoke("update-backup", target)
        self.assertEqual(rc, 0)
        self.assertIn(b"Gepr", output)
        self.assertNotIn("synthetic-only", trace)
        self.assertIn("--network none --read-only --cap-drop ALL", trace)
        self.assertIn("--pull=never", trace)
        self.assertIn("dst=/input/workspace,readonly", trace)
        self.assertIn("dst=/run/b1/master,readonly", trace)
        self.assertIn("update-backup " + base + " " + target, trace)
        self.assertNotIn(" compose ", trace)
        self.assertFalse((self.root / ".local/vault/initialized").exists())
        rc, output, trace = invoke("update-backup", target, CHANGE="yes")
        self.assertNotEqual(rc, 0)
        self.assertNotIn(b"Gepr", output)
        for letter in "bcd":
            folder = backups / ("transition-" + base + "-" + letter * 40)
            folder.mkdir(mode=0o700)
            for name in ("before.json", "ready.json", "restored.json", "after.json", "images.tar"):
                if (letter, name) in (("c", "after.json"), ("d", "images.tar")):
                    continue
                (folder / name).write_bytes(b"synthetic-only")
                (folder / name).chmod(0o600)
        rc, output, trace = invoke("update-list")
        self.assertEqual(rc, 0)
        self.assertIn("Abschlussmarker vollständig · Export vorhanden", output.decode())
        self.assertIn("Abschluss unklar · Export vorhanden", output.decode())
        self.assertIn("Abschlussmarker vollständig · Export fehlt", output.decode())
        self.assertIn(b"Vorschau nicht", output)
        self.assertNotIn(b"synthetic-only", output)
        self.assertIn("backups/updates,dst=/store", trace)
        self.assertNotIn("transition-", trace)
        self.assertNotIn("backups,dst=", trace)
        self.assertNotIn("master", trace)
        self.assertNotIn("/input", trace)
        (folder / "images.tar").symlink_to(self.root / ".env")
        rc, _, trace = invoke("update-list")
        self.assertNotEqual(rc, 0)
        self.assertNotIn(" run ", trace)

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

    def test_pinned_granite_precedes_start_even_in_cli(self):
        self.env.update(B1_CPU_PROFILE="granite-4.1-8b",B1_PREFER_GPU="true",B1_GPU_IDLE_SECONDS="0")
        for action in ("offline","chat"):
            calls=self.invoke(action)
            self.assertLess(calls.index("B1_IMPORT_ONLY=1 prepare repair"),calls.index("--wait-timeout 180 fast"))
            self.assertNotIn(" download ",calls)
            self.assertNotIn(" pull ",calls)
            self.env["CPU_FAIL"]="1"
            self.assertNotIn("--wait-timeout 180 fast",self.invoke(action,False))
            del self.env["CPU_FAIL"]
        self.assertIn("B1_IMPORT_ONLY=1 prepare prepare",self.invoke("offline-import"))
        for key,bad in (("B1_CPU_PROFILE","../unknown"),("B1_PREFER_GPU","ture")):
            previous=self.env[key]
            self.env[key]=bad
            self.assertNotIn("--wait-timeout 180 fast",self.invoke("offline",False))
            self.invoke("status")
            self.invoke("stop")
            self.env[key]=previous

    def test_local_research_profile_and_pairing_admin(self):
        self.invoke("install")
        self.env["B1_WEB_ENABLED"] = "false"
        self.assertIn("--wait-timeout 90 research", self.invoke("web"))
        self.env["B1_WEB_ENABLED"] = "true"
        self.assertNotIn("--wait-timeout 90 research", self.invoke("offline"))
        self.assertIn("fetch voices", self.invoke("voices-install"))
        self.assertIn("exec web python -m app.browser_access trust", self.invoke("trust"))
        self.assertIn("exec -T web python -m app.browser_access forget", self.invoke("forget-browsers"))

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

    def test_terminal_offline_and_revoke(self):
        self.invoke("install")
        self.assertIn("-d gateway lan", self.invoke("start"))
        self.assertIn("-d gateway lan", self.invoke("offline"))
        self.assertIn("-d gateway lan", self.invoke("web"))
        self.assertNotIn("terminals.yaml down", self.invoke("web-reload"))
        self.invoke("terminals-off")
        self.assertNotIn("-d gateway", self.invoke("offline"))
        self.env["NO_LAN"]="1"
        self.assertIn("--wait-timeout 120 web", self.invoke("offline-terminals",False))
        del self.env["NO_LAN"]
        with (self.root/".env").open("a") as f:f.write("\nB1_IOT_ADDRESS=192.168.65.2\n")
        self.assertIn("terminals.yaml build gateway",self.invoke("terminals-install"))
        log=self.invoke("offline-terminals")
        self.assertLess(log.index("stop adapter forge connect research"),log.index("-d gateway"))
        self.assertIn("up --no-build --pull never --wait --wait-timeout 35 -d gateway lan",log)
        self.assertNotIn("devices.yaml",log)
        linked=self.invoke("web-terminals")
        self.assertIn("-d gateway",linked)
        self.assertIn("--wait-timeout 90 research",linked)
        self.assertNotIn("--wait-timeout 120 adapter",linked)
        self.assertIn("terminals.yaml down",self.invoke("offline"))
        self.assertIn("-d gateway lan",self.invoke("start"))
        with (self.root/".env").open("a") as f:f.write("\nB1_TERMINALS_ENABLED=false\n")
        self.assertNotIn("-d gateway", self.invoke("offline"))

    def test_local_lights_default_on_and_explicit_revoke(self):
        log=self.invoke("install")
        self.assertIn("-d lights announcements",log)
        settings=self.root/".env"
        self.assertIn("B1_WLED_ENABLED=true",settings.read_text())
        self.assertIn("B1_WLED_MDNS=true",settings.read_text())
        # Existing installations require no WLED configuration or special offline flag.
        settings.write_text("\n".join(line for line in settings.read_text().splitlines() if not line.startswith("B1_WLED_"))+"\n")
        for mode in ("offline","start"):
            log=self.invoke(mode)
            self.assertIn("-d lights announcements",log)
            self.assertIn("wled.yaml up --no-build --pull never",log)
        with settings.open("a") as f:
            f.write("B1_WLED_MDNS=false\n")
        self.assertNotIn("-d lights",self.invoke("offline"))
        with settings.open("a") as f:
            f.write("B1_WLED_DEVICES=ecke=192.168.65.40\n")
        for mode in ("offline","start"):
            log=self.invoke(mode)
            self.assertIn("wled.yaml up --no-build --pull never",log)
            self.assertNotIn("-d lights announcements",log)
            self.assertLess(log.index("-d lights"),log.index("120 web"))
            self.assertNotIn("wled.yaml build",log)
        with settings.open("a") as f:
            f.write("\nB1_WLED_ENABLED=false\n")
        log=self.invoke("offline")
        self.assertIn("wled.yaml --profile * down",log)
        self.assertNotIn("-d lights",log)
        self.assertNotIn("wled.yaml",self.invoke("start"))
        self.env.update(B1_WLED_ENABLED="true",B1_WORKBENCH_ENABLED="false")
        self.assertNotIn("-d lights",self.invoke("offline"))

    def test_adapter_development_legacy_offline_and_opt_out(self):
        self.invoke("install")
        settings=self.root/".env"
        self.assertIn("B1_ADAPTERS_ENABLED=true",settings.read_text())
        settings.write_text("\n".join(line for line in settings.read_text().splitlines()
                                       if not line.startswith("B1_ADAPTERS_"))+"\n")
        log=self.invoke("offline")
        self.assertIn("-d directory reader",log)
        self.assertIn("skill-lab",log)
        self.assertNotIn("discovery.yaml build",log)
        target=self.root/".local/adapter-targets/http.json"
        target.write_text("{}")
        self.env["B1_ADAPTERS_ENABLED"]="false"
        log=self.invoke("offline")
        self.assertNotIn("-d directory reader",log)
        self.assertIn("-d directory",log)
        self.assertFalse(target.exists())
        self.env.update(B1_ADAPTERS_ENABLED="true",B1_SKILLS_ENABLED="false")
        self.assertNotIn("-d directory reader",self.invoke("offline"))

    def test_directory_local_by_default_without_device_grants(self):
        self.invoke("install")
        settings=self.root/".env"
        self.assertIn("B1_DISCOVERY_ENABLED=true",settings.read_text())
        settings.write_text("\n".join(line for line in settings.read_text().splitlines()
                                       if not line.startswith("B1_DISCOVERY_"))+"\nB1_WLED_ENABLED=false\n")
        for mode in ("start","offline"):
            log=self.invoke(mode)
            self.assertIn("discovery.yaml up --no-build --pull never",log)
            self.assertLess(log.index("-d directory"),log.index("120 web"))
            self.assertNotIn("-d lights",log)
            self.assertNotIn("discovery.yaml build",log)
        snapshot=self.root/".local/discovery/services.json"
        snapshot.write_text("{}")
        self.env["B1_DISCOVERY_ENABLED"]="false"
        log=self.invoke("offline")
        self.assertIn("discovery.yaml down",log)
        self.assertNotIn("-d directory",log)
        self.assertFalse(snapshot.exists())
        self.env.update(B1_DISCOVERY_ENABLED="true",B1_WORKBENCH_ENABLED="false")
        self.assertNotIn("-d directory",self.invoke("offline"))

    def test_valetudo_offline_and_revoke(self):
        self.invoke("install")
        self.invoke("offline-valetudo",False)
        with (self.root/".env").open("a") as f:
            f.write("\nB1_IOT_ADDRESS=192.168.65.2\nB1_VALETUDO_ENABLED=true\n")
        self.assertIn("valetudo.yaml build vacuum",self.invoke("valetudo-install"))
        self.assertIn("--network none",self.invoke("valetudo-test"))
        first=self.invoke("offline-valetudo",False)
        self.assertIn("provision app.valetudo.registry initialize",first)
        self.assertNotIn("stop web",first)
        retry=self.invoke("offline-valetudo",False)
        self.assertIn("provision app.valetudo.registry initialize",retry)
        ca=self.root/".local/valetudo/broker/ca.crt"
        ca.write_text("test")
        previous=self.invoke("offline-valetudo",False)
        self.assertNotIn("registry initialize",previous)
        self.assertEqual(ca.read_text(),"test")
        (self.root/".local/valetudo/keys/valetudo").write_bytes(bytes(32))
        log=self.invoke("offline-valetudo")
        self.assertIn("Vacuum restart=no",log)
        self.assertNotIn("registry initialize",log)
        self.assertEqual((self.root/".local/valetudo/setup").stat().st_mode & 0o777, 0o700)
        self.assertLess(log.index("stop adapter forge connect research"),log.index("-d vacuum"))
        self.assertIn("up --no-build --pull never --wait --wait-timeout 60 -d vacuum",log)
        self.assertNotIn("devices.yaml",log)
        self.assertNotIn(" build ",log)
        self.assertIn("valetudo.yaml --profile * down",self.invoke("offline"))
        (self.root/".local/valetudo.autostart").touch(mode=0o600)
        self.assertIn("Vacuum restart=unless-stopped",self.invoke("offline-valetudo"))
        self.assertIn("valetudo.yaml --profile * down",self.invoke("offline"))
        self.invoke("valetudo-signal",False)
        self.assertNotIn("valetudo.yaml",self.invoke("start"))

    def test_gateway_is_opt_in_lan_without_wifi_and_explicit_join(self):
        self.invoke("install")
        with (self.root/".env").open("a") as f:
            f.write("\nB1_IOT_ADDRESS=192.168.65.2\n")
        self.assertIn("wifi app.nodes.vault lan", self.invoke("nodes-lan"))
        for kind in ("registry", "archive", "signer", "wifi"):
            (self.root/(".local/device-keys/"+kind)).write_bytes(bytes(32))
        self.assertNotIn("gateway.yaml", self.invoke("offline-devices"))
        self.invoke("gateway-start", False)
        self.assertIn("pull zigbee2mqtt", self.invoke("gateway-install"))
        self.invoke("gateway-setup", False)
        setup = self.invoke("gateway-setup", False, args=("192.168.65.4",))
        self.assertIn("znp-setup app.nodes.znp setup 192.168.65.4", setup)
        (self.root/".local/gateway/configured").touch()
        self.assertIn("app.nodes.znp refresh", self.invoke("gateway-on"))
        self.invoke("tuya-on")
        calls = self.invoke("offline-devices")
        self.assertIn("-f tuya.yaml -f gateway.yaml", calls)
        self.assertNotIn(" pull ", calls)
        self.assertNotIn(" join ", calls)
        self.assertNotIn("-d zigbee2mqtt", calls)
        self.assertIn("--no-deps zigbee2mqtt", self.invoke("gateway-start"))
        self.assertIn("app.nodes.znp list", self.invoke("gateway-list"))
        for seconds in ("60", "120", "0"):
            self.assertIn("app.nodes.znp join "+seconds, self.invoke("gateway-join", args=(seconds,)))
        for bad in ("-1", "61", "0 120", "forever"):
            self.assertNotIn("znp-operator", self.invoke("gateway-join", False, args=(bad,)))
        self.assertIn("stop zigbee2mqtt", self.invoke("gateway-stop"))
        self.invoke("gateway-off", False)
        self.assertIn("gateway.yaml --profile * down", self.invoke("tuya-off"))
        self.invoke("gateway-off")
        self.assertNotIn("gateway.yaml", self.invoke("tuya-on"))

    def test_device_offline_and_explicit_usb(self):
        self.invoke("install")
        self.invoke("offline-devices",False)
        with (self.root/".env").open("a") as f:f.write("\nB1_IOT_ADDRESS=192.168.65.2\n")
        self.invoke("nodes-wifi")
        for k in ("registry","archive","signer","wifi"):
            (self.root/(".local/device-keys/"+k)).write_bytes(bytes(32))
        (self.root/".local/nodes/wireless/wifi.json").write_bytes(b"fixture")
        log=self.invoke("offline-devices")
        self.assertIn("up --no-build --pull never --wait --wait-timeout 90 -d bus build",log)
        self.assertNotIn("recreate -d usb",log)
        self.assertLess(log.index("stop adapter forge connect research"),log.index("-d bus build"))
        self.assertIn("exec -T bus python -m app.nodes.telemetry add fenster Allgemein",self.invoke("mqtt-add",args=("fenster",)))
        self.assertIn("exec -T bus python -m app.nodes.telemetry remove fenster Allgemein",self.invoke("mqtt-remove",args=("fenster",)))
        self.invoke("nodes-usb",False)
        self.assertIn("rm -sf usb",self.invoke("nodes-detach"))
        self.assertIn("devices.yaml --profile * down",self.invoke("offline"))
        self.assertNotIn("devices.yaml",self.invoke("start"))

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

    def test_local_vision_starts_without_download_then_cpu_and_disabled(self):
        log=self.invoke("install")
        self.assertIn("fetch vision",log)
        self.assertIn("--wait-timeout 35 vision-cuda",log)
        self.assertIn("app.visioncheck",self.invoke("vision-check"))
        log=self.invoke("offline")
        for marker in (" pull "," fetch "," build "):
            self.assertNotIn(marker,log)
        self.assertIn("--wait-timeout 35 vision",log)
        self.env["B1_VISION_GPU"]="off"
        self.assertIn("stop vision-cuda",self.invoke("start"))
        self.env["B1_VISION_ENABLED"]="false"
        log=self.invoke("install")
        self.assertNotIn("fetch vision",log)
        self.assertIn("stop vision vision-cuda",log)
        self.assertNotIn("app.visioncheck",self.invoke("vision-check",False))

    def test_camera_opt_in_scoped_links_and_offline_modes(self):
        self.invoke("install")
        path = self.root/".local/cameras.json"
        path.write_text('[{"id":"test","password":"unique-fixture-password"}]')
        self.assertNotIn("--wait-timeout 75 cameras",self.invoke("start"))
        self.invoke("offline-cameras",False)
        self.exe("docker", '''#!/bin/sh
echo "$@" >> "$TRACE"
if test "$1" = context; then echo unix:///var/run/docker.sock; fi
case "$*" in *"cameras app.cameras.config") echo '{"test":{"host":"192.168.10.11","http":80,"rtsp":554}}';; esac
exit 0
''')
        def approve(value):
            return subprocess.run(["/bin/sh","b1","cameras-on"], cwd=self.root, env=self.env,
                                  input=value+b"\n", capture_output=True)
        self.assertNotEqual(approve(b"NEIN").returncode,0)
        self.assertFalse((self.root/".local/cameras.enabled").exists())
        self.trace.write_text("")
        ok = approve(b"FREIGEBEN")
        self.assertEqual(ok.returncode,0,ok.stderr.decode())
        self.assertNotIn("unique-fixture-password",self.trace.read_text())
        self.assertNotIn(b"unique-fixture-password",ok.stdout)
        self.assertIn("--wait-timeout 75 cameras",self.trace.read_text())
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        for action in ("offline","offline-import"):
            log = self.invoke(action)
            self.assertIn("stop cameras cam-link",log)
            self.assertNotIn("--wait-timeout 75 cameras",log)
        log = self.invoke("offline-cameras")
        for marker in (" build "," pull "," fetch ","--wait-timeout 90 research","--wait-timeout 70 connect"):
            self.assertNotIn(marker,log)
        self.assertIn("--wait-timeout 40 cam-link",log)
        self.assertIn("--wait-timeout 75 cameras",log)
        path.write_text("changed")
        self.assertNotIn("--wait-timeout 75 cameras",self.invoke("start"))
        self.assertIn("stop cameras cam-link",self.invoke("cameras-off"))
        self.assertFalse((self.root/".local/cameras.enabled").exists())

    def test_camera_images_never_build_on_normal_start(self):
        self.invoke("install")
        self.assertIn("build web voice cameras", self.invoke("cameras-install"))
        calls = self.invoke("cameras-test")
        self.assertIn("--pull never -T camera-test", calls)
        self.assertNotIn(" build ", calls)

    def test_speaker_upgrade_and_offline(self):
        self.invoke("install")
        self.assertIn("build web voice",self.invoke("speakers-install"))
        (self.root/".local/cameras.enabled").write_text("grant")
        build=self.invoke("speakers-install")
        self.assertIn("build web voice cameras",build)
        self.assertIn("--pull never -T camera-test",build)
        offline=self.invoke("offline")
        self.assertNotIn(" build ",offline)
        self.assertNotIn(" pull ",offline)
        self.assertNotIn(" listener",offline)

    def test_isolated_search_disabled(self):
        self.env["B1_WEB_ENABLED"]="false"
        log=self.invoke("install")
        self.assertIn("stop research",log)
        self.assertNotIn("--wait-timeout 90 research",log)
        self.assertIn("--wait-timeout 90 web",log)

    def test_listener_station_requires_explicit_command_and_valid_alsa_selection(self):
        self.invoke("configure")
        self.env["B1_AUDIO_INPUT"]="not-an-alsa-pair"
        self.assertNotIn("--wait-timeout 90 listener",self.invoke("listener-station",False))
        self.env["B1_AUDIO_INPUT"]="plughw:0,0"
        self.env["B1_AUDIO_OUTPUT"]="plughw:1,0"
        # Stand in for character devices only in the temporary copy. Docker is a recorder.
        script=self.root/"b1"
        script.write_text(script.read_text().replace('test -c "$dev"', 'test -c /dev/null')
                          .replace('stat -c \'%g\' "/dev/snd/controlC$B1_CAPTURE_CARD"', "stat -c '%g' /dev/null"))
        self.exe("docker",'''#!/bin/sh
echo "$@ $B1_STATION_LISTENER/$B1_LISTENER_RESTART $B1_AUDIO_BIND" >> "$TRACE"
if test "$1" = context; then echo unix:///var/run/docker.sock; fi
''')
        background=self.invoke("listener-station")
        self.assertIn("audio-output.yaml",background)
        self.assertRegex(background,r"--wait-timeout 90 listener 1/unless-stopped [0-9a-f]{64}")
        self.assertIn("--wait-timeout 90 listener 0/no",self.invoke("listener-on"))
        self.assertIn("stop listener",self.invoke("listener-off"))


if __name__=="__main__":
    unittest.main()
