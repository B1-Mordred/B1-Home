"""Local GPU admission with a real temporary lock, synthetic measurements and no engine."""
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from app import resources
from deploy import gpu_idle as idle


def sample(used):
    return dict(total=6144, used=used, free=6144-used, busy=0)


class Admission(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        enter = self.stack.enter_context
        root = Path(enter(tempfile.TemporaryDirectory()))
        lock = root / "vram.lock"
        lock.touch()
        self.other = enter(lock.open("rb"))
        enter(patch.multiple(idle, LOCK=lock, STATE=root/"meter", REQUEST=root/"demand",
                             VISION=root/"vision", STOP=False))
        enter(patch.object(resources, "METER", idle.STATE))
        enter(patch.dict(os.environ, {"STRATA_SET":"vram-reserve-mib=1024",
                                      "B1_GPU_IDLE_SECONDS":"120"}, clear=True))
        enter(patch.object(idle.signal, "signal"))
        enter(patch.object(idle, "battery", return_value=False))
        self.clock = 10
        enter(patch.object(idle.time, "monotonic", lambda: self.clock))
        self.metrics = sample(4238)
        self.gpu = enter(patch.object(idle, "gpu", side_effect=lambda: self.metrics))
        self.proc = Mock()
        self.proc.poll.return_value = None
        self.start = enter(patch.object(idle.subprocess, "Popen", return_value=self.proc))
        self.health = enter(patch.object(idle.subprocess, "run", return_value=Mock(returncode=0)))
        self.sleep = enter(patch.object(idle.time, "sleep"))

    def tick(self, *steps):
        it = iter(steps)
        def advance(_):
            step = next(it, None)
            self.assertIsNotNone(step, "supervisor did not stop")
            step()
        self.sleep.side_effect = advance
        self.assertEqual(idle.supervise(), 0)
        self.assertFalse(list(it))
        self.assertEqual(resources.gpu(), {"mode":"stopped"})
        self.free_lock()

    def free_lock(self):
        fcntl.flock(self.other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(self.other, fcntl.LOCK_UN)

    def waiting(self):
        self.assertEqual(resources.gpu()["mode"], "waiting")
        self.assertEqual(idle.check(), 1)
        self.free_lock()

    def test_initial_coordinated_request_expires_while_measuring(self):
        idle.STATE.with_name("priority.ready").touch()
        idle.REQUEST.touch()
        def expire():
            idle.REQUEST.unlink()
            return sample(120)
        self.gpu.side_effect=expire
        self.tick(idle.stop)
        self.start.assert_not_called()

    def test_keep_resident_mode_ignores_both_hints(self):
        os.environ["B1_GPU_IDLE_SECONDS"]="0"
        self.metrics=sample(120)
        for marker in ("priority.ready","priority.release"):
            idle.STATE.with_name(marker).touch()
        def ready():
            self.assertEqual(resources.gpu()["mode"],"ready")
            self.assertFalse(json.loads(idle.STATE.read_text())["yieldOnIdle"])
            self.proc.terminate.assert_not_called()
            self.start.assert_called_once()
            idle.stop()
        self.tick(ready)

    def test_priority_requires_recent_empty_unlinked_regular_file(self):
        target=idle.STATE.with_name("priority.ready")
        def check(value):
            self.assertIs(resources.priority_available(),value)
            self.assertIs(idle.priority_signal(target.name),value)
        check(False)
        target.symlink_to(idle.LOCK)
        check(False)
        target.unlink()
        target.write_text("invalid")
        check(False)
        target.write_bytes(b"")
        check(True)
        link=target.with_name("alias")
        os.link(target,link)
        check(False)
        link.unlink()
        with patch.object(idle.time,"time",return_value=100):
            for stamp,value in ((95,False),(96,True),(101,False)):
                os.utime(target,(stamp,stamp))
                check(value)

    def test_priority_wakes_only_on_demand_and_waits_for_real_capacity(self):
        idle.STATE.with_name("priority.ready").touch()
        def silent():
            self.assertEqual(resources.gpu()["mode"],"idle")
            self.assertEqual(idle.check(),0)
            self.start.assert_not_called()
            self.free_lock()
            idle.REQUEST.touch()
        def blocked():
            self.waiting()
            self.start.assert_not_called()
            self.metrics=sample(133)
        def loaded():
            self.start.assert_called_once_with(idle.START)
            self.assertEqual(resources.gpu()["mode"],"ready")
            idle.STATE.with_name("priority.release").touch()
        def active():
            self.proc.terminate.assert_not_called()
            idle.REQUEST.unlink()
        def released():
            self.proc.terminate.assert_called_once()
            self.assertEqual(resources.gpu()["mode"],"idle")
            self.free_lock()
            idle.stop()
        self.tick(silent,blocked,loaded,active,released)

    def test_request_during_release_cancels_shutdown(self):
        self.metrics=sample(133)
        idle.STATE.with_name("priority.release").touch()
        def running():
            self.proc.terminate.assert_not_called()
            self.assertEqual(resources.gpu()["mode"],"ready")
            idle.stop()
        with patch.object(idle,"requested",side_effect=[False,True]):
            self.tick(running)

    def test_wait_release_and_start_once(self):
        def blocked():
            self.start.assert_not_called()
            self.waiting()
            self.metrics = sample(133)
        def ready():
            self.start.assert_called_once_with(idle.START)
            self.assertEqual(resources.gpu()["mode"], "ready")
            with self.assertRaises(BlockingIOError):
                self.free_lock()
            idle.stop()
        self.tick(blocked, ready)
        self.proc.terminate.assert_called_once()

    def test_other_local_owner_then_cancel_on_unknown_telemetry(self):
        fcntl.flock(self.other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.metrics = sample(133)
        def release():
            self.start.assert_not_called()
            fcntl.flock(self.other, fcntl.LOCK_UN)
            self.metrics = {}
        def stop():
            self.waiting()
            idle.stop()
        self.tick(release, stop)
        self.start.assert_not_called()

    def test_wakeup_uses_new_measurement_and_expires_with_demand(self):
        self.metrics = sample(133)
        def loaded():
            self.clock += 121
        def wake():
            self.assertEqual(resources.gpu()["mode"], "idle")
            self.metrics = sample(4238)
            idle.REQUEST.touch()
        def cancel():
            self.waiting()
            idle.REQUEST.unlink()
            self.metrics = sample(133)
        def stopped():
            self.assertEqual(resources.gpu()["mode"], "idle")
            idle.stop()
        self.tick(loaded, wake, cancel, stopped)
        self.start.assert_called_once()

    def test_measure_again_after_failed_launch_without_masking_other_errors(self):
        self.metrics = sample(133)
        self.proc.poll.return_value = self.proc.returncode = 6
        self.start.side_effect = lambda _: self.competing_start()
        def blocked():
            self.waiting()
            self.start.assert_called_once()
            idle.stop()
        self.tick(blocked)
        idle.STOP = False
        self.metrics = sample(133)
        self.start.side_effect = None
        self.assertEqual(idle.supervise(), 6)
        self.free_lock()

    def competing_start(self):
        self.metrics = sample(4238)
        return self.proc

    def test_existing_reserve_and_exact_boundary(self):
        os.environ["STRATA_SET"]="vram-reserve-mib=1152"
        self.assertEqual(idle.required_mib(),5760)
        self.metrics=sample(385)
        def below():
            self.start.assert_not_called()
            self.waiting()
            self.metrics=sample(384)
        self.tick(below,idle.stop)
        self.start.assert_called_once()

    def test_stop_during_probe_does_not_start_engine(self):
        def probe():
            idle.stop()
            return sample(133)
        self.gpu.side_effect=probe
        self.assertEqual(idle.supervise(),0)
        self.start.assert_not_called()
        self.free_lock()

    def test_expired_wake_while_measuring_releases_lock(self):
        self.metrics=sample(133)
        def loaded():
            self.clock+=121
        def expire():
            idle.REQUEST.unlink()
            return self.metrics
        def wake():
            idle.REQUEST.touch()
            self.gpu.side_effect=expire
        def check_idle():
            self.assertEqual(resources.gpu()["mode"],"idle")
            self.free_lock()
            idle.stop()
        self.tick(loaded,wake,check_idle)
        self.start.assert_called_once()

    def test_unrelated_exit_is_not_a_memory_wait(self):
        self.metrics=sample(133)
        self.proc.poll.return_value=self.proc.returncode=3
        self.start.side_effect=lambda _:self.competing_start()
        self.assertEqual(idle.supervise(),3)
        self.free_lock()

    def test_stale_wait_is_not_published_by_the_web_service(self):
        with patch.object(idle.time,"time",return_value=100):
            idle.publish("waiting",sample(4238))
            self.assertEqual(resources.gpu()["mode"],"waiting")
        with patch.object(idle.time,"time",return_value=125):
            self.assertEqual(resources.gpu(),{})


class Reading(unittest.TestCase):
    def test_only_usable_driver_memory_is_counted(self):
        with patch.object(idle.subprocess,"check_output") as probe:
            probe.return_value="133, 6144, 5890, 0\n"
            self.assertEqual(idle.gpu()["free"],5890)
            probe.return_value="4238, 6144, 6000, 80\n"
            self.assertEqual(idle.gpu()["free"],1906)
            for reply in ("0, 6144, N/A, 0","-3, 6144, 6000, 0","0, 6144, 6666, 0",""):
                probe.return_value=reply
                self.assertEqual(idle.gpu(),{})
            probe.side_effect=OSError()
            self.assertEqual(idle.gpu(),{})


class VisionAdmission(unittest.TestCase):
    """Run the actual POSIX helper with a fake sensor, clock and synthetic ticket."""
    def sample(self,scenario,marker="fresh"):
        import subprocess
        import textwrap
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            source=(Path(__file__).resolve().parents[1]/"deploy/vision.sh").read_text()
            helper=source[source.index("capacity() {"):source.index("rm -f model.sock failed ready")]
            hint=folder/"priority.ready"
            (folder/"ticket").write_text("one")
            (folder/"clock").write_text("100")
            if marker=="link":
                hint.symlink_to(folder/"absent")
            elif marker!="absent":
                hint.write_text("invalid" if marker=="content" else "")
                stamp={"old":95,"future":101}.get(marker,100)
                os.utime(hint,(stamp,stamp))
            script=textwrap.dedent(r"""
                set -eu
                ticket=one
                B1_VRAM_RESERVE=1024
                lease() { cat ticket; }
                date() { cat clock; }
                sleep() { echo 101 >clock; }
                touch() { :; }
                timeout() {
                    test "$1" = -s && test "$2" = KILL && test "$4" = nvidia-smi || exit 10
                    echo "$3" >> probes
                    case "$scenario" in
                        late) echo 108 >clock; echo 5580 ;;
                        cancelled) echo two >ticket; echo 5580 ;;
                        timeout) return 124 ;;
                        bad) echo unknown ;;
                        boundary) echo 4224 ;;
                        delayed) if test "$3" = 6; then echo 4223; else echo 4224; fi ;;
                    esac
                }
            """)
            proc=subprocess.run(["/bin/sh","-eu","-c",script+helper+"\ncapacity\n"],
                                env={"PATH":"/usr/bin:/bin","scenario":scenario},cwd=name,timeout=3,
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            return proc.returncode,(folder/"probes").read_text().splitlines()

    def test_capacity_deadline_ticket_sensor_and_release(self):
        for case,expected in [("late",1),("cancelled",2),("timeout",1),("bad",1),("boundary",0)]:
            with self.subTest(case=case):
                self.assertEqual(self.sample(case),(expected,["6"]))
        self.assertEqual(self.sample("delayed"),(0,["6","5"]))

    def test_capacity_wait_depends_on_a_current_empty_marker(self):
        for kind in ("absent","old","future","link","content"):
            with self.subTest(kind=kind):
                self.assertEqual(self.sample("delayed",kind),(1,["6"]))
