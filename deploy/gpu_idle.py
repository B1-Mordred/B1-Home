"""PID 2 inside the pinned Strata container. No host commands, Docker API, or network control."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

STATE=Path("/meter/gpu.json")
REQUEST=Path("/demand/analysis")
HEALTH="/opt/strata/healthcheck.sh"
START=["/opt/strata/entrypoint.sh","run"]
STOP=False


def publish(mode,metrics):
    tmp=STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(metrics,mode=mode,at=int(time.time()))))
    os.replace(tmp,STATE)


def gpu():
    try:
        text=subprocess.check_output(["nvidia-smi","--query-gpu=memory.used,memory.total,utilization.gpu",
              "--format=csv,noheader,nounits","--id=0"],text=True,timeout=3)
        used,total,busy=map(int,text.strip().split(","))
        return dict(used=used,total=total,busy=busy)
    except (ValueError,subprocess.SubprocessError,OSError):
        return {}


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
        if data.get("mode")=="idle" and 0<=time.time()-data["at"]<25:
            return 0
    except (ValueError,OSError,KeyError):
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


def supervise():
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    idle=int(os.getenv("B1_GPU_IDLE_SECONDS","900"))
    if idle and not 120<=idle<=86400:
        raise ValueError()
    mode="loading"
    proc=None
    last=next_probe=0
    metrics={}
    try:
        while not STOP:
            now=time.monotonic()
            if now>=next_probe:
                metrics=gpu()
                next_probe=now+8
            active=requested()
            if proc is None and (mode=="loading" or active):
                mode="loading"
                publish(mode,metrics)
                proc=subprocess.Popen(START)
                last=now
            if proc is not None:
                if proc.poll() is not None:
                    return proc.returncode or 1
                if mode=="loading":
                    try:
                        if subprocess.run([HEALTH],timeout=7).returncode==0:
                            mode="ready"
                            last=now
                    except subprocess.TimeoutExpired:
                        pass
                if active:
                    last=now
                if mode=="ready" and idle and now-last>=(min(idle,180) if os.getenv("B1_BATTERY_SAVER","true")=="true" and battery() else idle) and not requested():
                    publish("draining",metrics)
                    shutdown(proc)
                    mode="idle"
                    proc=None
            publish(mode,metrics)
            time.sleep(2 if mode!="loading" else 5)
    finally:
        if proc and proc.poll() is None:
            shutdown(proc)
        publish("stopped",{})
    return 0


if __name__=="__main__":
    sys.exit(check() if sys.argv[1:]==["check"] else supervise())
