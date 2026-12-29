"""PID 2 inside the pinned Strata container. No host commands, Docker API, or network control."""
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time

STATE=Path("/meter/gpu.json")
REQUEST=Path("/demand/analysis")
HEALTH="/opt/strata/healthcheck.sh"
START=["/opt/strata/entrypoint.sh","run"]
# 4.5 GiB for B1's Qwen4 64K profile, before the configured driver/display reserve.
MODEL_MIB=4608
STOP=False


def publish(mode,metrics):
    tmp=STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(metrics,mode=mode,at=int(time.time()),
                                   yieldOnIdle=bool(int(os.getenv("B1_GPU_IDLE_SECONDS","900"))))))
    os.replace(tmp,STATE)


def gpu():
    try:
        text=subprocess.check_output(["nvidia-smi","--query-gpu=memory.used,memory.total,memory.free,utilization.gpu",
              "--format=csv,noheader,nounits","--id=0"],text=True,timeout=3)
        used,total,free,busy=map(int,text.strip().split(","))
        if not (0<=used<=total and 0<=free<=total and total>0 and 0<=busy<=100):
            return {}
        return dict(used=used,total=total,free=min(free,total-used),busy=busy)
    except (ValueError,subprocess.SubprocessError,OSError):
        return {}


def required_mib():
    # stack.yaml passes the existing B1_VRAM_RESERVE as a single Strata setting.
    key,_,value=os.getenv("STRATA_SET","vram-reserve-mib=1024").partition("=")
    if key!="vram-reserve-mib" or not value.isascii() or not value.isdecimal():
        raise ValueError("Invalid VRAM reserve")
    return MODEL_MIB+int(value)


def battery():
    for path in Path("/sys/class/power_supply").glob("*/status"):
        try:
            if path.read_text().strip()=="Discharging":
                return True
        except OSError:
            pass
    return False


def requested():
    try:
        return 0<=time.time()-REQUEST.stat().st_mtime<20
    except OSError:
        return False


def check():
    try:
        data=json.loads(STATE.read_text())
        if data["mode"] in ("idle","waiting") and 0<=time.time()-data["at"]<25:
            return 0 if data["mode"]=="idle" else 1
    except (ValueError,TypeError,OSError,KeyError):
        pass
    return subprocess.call([HEALTH])


def stop(*args):
    global STOP
    STOP=True


def shutdown(proc):
    proc.terminate()  # Strata's entrypoint drains its own inference engine.
    try:
        proc.wait(timeout=110)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise


LOCK=Path("/run/lock/b1-vram")
VISION=Path("/vision-request/request")


def wants_vision():
    try:
        return 0<=time.time()-VISION.stat().st_mtime<12
    except OSError:
        return False


def priority_signal(name):
    """Only fresh, empty local markers are hints. No commands or PIDs cross this boundary."""
    try:
        info=STATE.with_name(name).lstat()
        return (stat.S_ISREG(info.st_mode) and info.st_size==0 and info.st_nlink==1
                and 0<=time.time()-info.st_mtime<5)
    except OSError:
        return False


def wait_for_gpu(mutex,metrics):
    if mutex:
        fcntl.flock(mutex,fcntl.LOCK_UN)
    publish("waiting",metrics)
    time.sleep(5)


def supervise():
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    idle=int(os.getenv("B1_GPU_IDLE_SECONDS","900"))
    if idle and not 120<=idle<=86400:
        raise ValueError()
    minimum=required_mib()
    initial=True
    mode="idle"
    mutex=LOCK.open("rb") if LOCK.is_file() else None
    proc=None
    last=next_probe=0
    metrics={}
    try:
        while not STOP:
            now=time.monotonic()
            active=requested()
            if idle and initial and proc is None and priority_signal("priority.ready"):
                # Do not displace other work merely to warm the model on service startup.
                initial=False
            if proc is None and (initial or active):
                if mutex:
                    try:
                        fcntl.flock(mutex,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:
                        publish("waiting",{})
                        time.sleep(1)
                        continue
                # The vision lock is local to B1-Home. External workloads can
                # appear between two samples, so never reuse a cached reading.
                metrics=gpu()
                next_probe=now+8
                if STOP:
                    break
                if not initial and not requested():
                    # The demand can expire while the driver is answering.
                    if mutex:
                        fcntl.flock(mutex,fcntl.LOCK_UN)
                    publish("idle",metrics)
                    time.sleep(2)
                    continue
                if metrics.get("free",0)<minimum:
                    wait_for_gpu(mutex,metrics)
                    continue
                mode="loading"
                publish(mode,metrics)
                proc=subprocess.Popen(START)
                last=now
            elif now>=next_probe:
                metrics=gpu()
                next_probe=now+8
            if proc is not None:
                if proc.poll() is not None:
                    # Code 6 is a generic launch failure. Only defer a failed
                    # load if a new measurement independently shows contention.
                    if mode=="loading" and proc.returncode==6:
                        metrics=gpu()
                        if metrics and metrics["free"]<minimum:
                            proc=None
                            mode="idle"
                            wait_for_gpu(mutex,metrics)
                            continue
                    return proc.returncode or 1
                if mode=="loading":
                    try:
                        if subprocess.run([HEALTH],timeout=7).returncode==0:
                            mode="ready"
                            initial=False
                            last=now
                    except subprocess.TimeoutExpired:
                        pass
                if active:
                    last=now
                timeout=min(idle,180) if os.getenv("B1_BATTERY_SAVER","true")=="true" and battery() else idle
                due=idle and (wants_vision() or now-last>=timeout)
                if (idle and mode=="ready" and (due or priority_signal("priority.release"))
                        and not active and not requested()):
                    publish("draining",metrics)
                    shutdown(proc)
                    mode="idle"
                    proc=None
                    if mutex:
                        fcntl.flock(mutex,fcntl.LOCK_UN)
            publish(mode,metrics)
            time.sleep(2 if mode!="loading" else 5)
    finally:
        if proc and proc.poll() is None:
            shutdown(proc)
        if mutex:
            mutex.close()
        publish("stopped",{})
    return 0


if __name__=="__main__":
    sys.exit(check() if sys.argv[1:]==["check"] else supervise())
