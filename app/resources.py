"""Local read-only sensors and cooperative admission control for background work."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from . import model_context, model_profile

METER=Path("/meter/gpu.json")
DEMAND=Path("/demand/analysis")
BENCH="""CREATE TABLE IF NOT EXISTS benchmarks(
 config TEXT,engine TEXT,created INT,ms INT,correct INT,total INT,observed TEXT,
 PRIMARY KEY(config,engine));"""


def gpu():
    try:
        if METER.stat().st_size>512:
            return {}
        d=json.loads(METER.read_text())
        if (d["mode"] in ("ready","idle","waiting","loading","draining","stopped") and 0<=time.time()-d["at"]<25):
            return {k:v for k,v in d.items() if k=="mode" or k in ("used","total","free","busy") and type(v) is int}
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        pass
    return {}


def priority_available():
    """A local arbiter can reclaim a busy GPU. This never authorizes a model launch."""
    try:
        info=METER.with_name("priority.ready").lstat()
        return (stat.S_ISREG(info.st_mode) and info.st_size==0 and info.st_nlink==1
                and 0<=time.time()-info.st_mtime<5)
    except OSError:
        return False


async def lease():
    try:
        while True:
            DEMAND.touch()
            await asyncio.sleep(6)
    finally:
        # Count the quiet period from the last completed or cancelled request.
        # Never recreate a withdrawn request or follow a replaced path on exit.
        try:
            if priority_available():
                os.utime(DEMAND,follow_symlinks=False)
        except OSError:
            pass


async def while_idle(idle,request):
    """Cancel even a pending HTTP call on voice activity or emergency stop."""
    call=asyncio.create_task(request)
    try:
        while not call.done():
            await asyncio.wait({call},timeout=.25)
            if not idle():
                return None
        return call.result()
    finally:
        call.cancel()
        await asyncio.gather(call,return_exceptions=True)


def sensors(prev=None):
    current=None
    cpu=None
    ram=None
    battery=None
    try:
        ticks=list(map(int,Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
        current=sum(ticks),ticks[3]+ticks[4]
        if prev and current[0]>prev[0]:
            cpu=max(0,min(100,round(100*(1-(current[1]-prev[1])/(current[0]-prev[0])))))
        mem={k:int(v) for k,v in re.findall(r"^(\w+):\s+(\d+)",Path("/proc/meminfo").read_text(),re.M)}
        ram=mem["MemAvailable"]//1024
        for path in Path("/sys/class/power_supply").glob("*/status"):
            if path.read_text().strip()=="Discharging":
                battery=True
                break
            battery=False
    except (ValueError,KeyError,IndexError,OSError):
        pass
    return dict(cpu=cpu,free=ram,battery=battery,gpu=gpu()),current


class Governor:
    def __init__(self,front):
        self.front=front
        self.ceiling=model_context.configured(getattr(front, "remote", False))
        self.context=self.ceiling
        self.data,self.prev=sensors()
        self.voice_until=0
        self.last=0

    def voice(self):
        self.voice_until=time.monotonic()+6

    def view(self):
        now=time.monotonic()
        if now-self.last>4:
            self.data,self.prev=sensors(self.prev)
            self.last=now
        g=self.data["gpu"]
        pressure=(self.data["free"] is not None and self.data["free"]<4096 or
                  (self.data["cpu"] or 0)>90 or g.get("busy",0)>94 or
                  g.get("total",0)>0 and g["total"]-g.get("used",0)<256)
        voice=now<self.voice_until
        eco=bool(self.data["battery"]) and os.getenv("B1_BATTERY_SAVER","true")=="true"
        return dict(self.data,priority="Sprache" if voice else "Akku" if eco else "Last" if pressure else "Normal",
                    fast=3700 if eco or pressure else 7000,analysis=16000 if eco or pressure else min(48000, self.context-4096),
                    context=self.context,constrained=bool(eco or pressure))

    def idle(self):
        return self.view()["priority"]=="Normal" and not any(s.get("busy") for s in self.front.sessions.values())

    async def yield_voice(self):
        while time.monotonic()<self.voice_until:
            await asyncio.sleep(.2)

    def config(self):
        params=[self.context,self.front.fast,self.front.agent,self.view()["gpu"].get("total"),
                *(os.getenv(k,"") for k in ("B1_FAST_THREADS","B1_STRATA_IMAGE","B1_VRAM_RESERVE",
                  "B1_KV","B1_STRATA_ID","B1_GPU_IDLE_SECONDS","B1_BENCH_PROFILE"))]
        path=Path("/srv/config/models.json")
        if path.is_file():
            params.append(path.read_text())
        model_profile.stamp(params)
        return hashlib.sha256(json.dumps(params).encode()).hexdigest()[:16]

    def benchmark_due(self,plan,engine):
        stamp=self.config()
        if not plan.db.execute("SELECT 1 FROM benchmarks WHERE config=? AND engine=?",(stamp,engine)).fetchone():
            return stamp

    async def benchmark(self,plan,engine, *, idle=None):
        def available():
            return (not plan.executing and (idle or self.idle)()
                    and (engine!="analysis" or self.view()["gpu"].get("mode")=="ready"))

        db=plan.db
        stamp=self.benchmark_due(plan,engine)
        if not stamp or not available():
            return  # The router handles cold starts separately from measured requests.
        then=time.monotonic()
        before=self.view()
        passed=0
        for prompt,answer in [("Wie viel ist 19 mal 7?","133"),("Sortiere aufsteigend. Ausgabe mit Kommas. 8, 3, 5","3,5,8"),
                              ("Gib nur das zweite Wort aus. rot grün blau","grün")]:
            if not available():
                return
            result=await while_idle(available,plan.model(engine,"Antworte nur mit dem Ergebnis.",
                                                         prompt,benchmark=True))
            if result is None or not available():
                return
            passed+=int(result.strip().lower().replace(" ","").rstrip(".")==answer)
        elapsed=int((time.monotonic()-then)*1000)
        after,_=sensors(self.prev)
        with db:
            db.execute("INSERT OR REPLACE INTO benchmarks VALUES(?,?,?,?,?,?,?)",
                       (stamp,engine,int(time.time()),elapsed,passed,3,json.dumps([before,after])))
            db.execute("DELETE FROM benchmarks WHERE rowid NOT IN (SELECT rowid FROM benchmarks ORDER BY created DESC LIMIT 20)")
