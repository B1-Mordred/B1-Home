"""Role-preserving local model comparison. No public backend selector or agent access."""
import asyncio
from collections import deque
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import time

import aiohttp

from . import local_profiles, model_context, model_profile, model_trials, resources
from .common import auth

CATALOG = Path("/model-meta/approved.json")
LINKS = Path("/model-links")
CACHE = Path("/model-results")
POOL = "http://candidates:8080/v1"
ROUNDS = 3
TRIALS = model_trials.CASES * ROUNDS
REFERENCE = ("fast","analysis")
RATING_VERSION = 5
ERRORS = (aiohttp.ClientError, OSError, TimeoutError, ValueError, TypeError, KeyError,
          AttributeError, IndexError, RecursionError, OverflowError)


@dataclass(frozen=True)
class Candidate:
    name: str
    scope: str
    sha: str
    size: int

    @property
    def stem(self):
        return f"{self.scope}-{self.name}-{self.sha}"

    @property
    def mib(self):
        return math.ceil(self.size / (1<<20))


def approved(stamp):
    if not stamp:
        return {}
    if not re.fullmatch("[a-f0-9]{64}", stamp) or CATALOG.stat().st_size>8192:
        raise ValueError()
    raw = CATALOG.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=stamp:
        raise ValueError()
    data = json.loads(raw)
    if not isinstance(data,dict) or len(data)>8:
        raise ValueError()
    result = {}
    for name,row in data.items():
        item = Candidate(name, **row)
        if (not re.fullmatch("[a-z][a-z0-9-]{0,30}",name) or name in (*REFERENCE,"both")
                or item.scope not in (*REFERENCE,"both") or not re.fullmatch("[a-f0-9]{64}",item.sha)
                or type(item.size) is not int or not 4 < item.size < 1<<38):
            raise ValueError()
        result[name] = item
    return result


def percentile(values, p):
    return sorted(values)[math.ceil(p*len(values))-1]


def group_result(rows, task, complete=True):
    subset = [row for case,row in zip(TRIALS,rows) if case.task==task]
    times = [r[2] for r in subset]
    hits = sum(r[0] for r in subset)
    tail = percentile(times,.95) if times else None
    quality = score = None
    if complete:
        quality = 65*hits/len(subset) + 35*sum(r[0] for r in rows)/len(rows)
        penalty = min(25, tail / (250 if task in ("voice","selection") else 1200))
        score = round(quality - penalty, 2)
        quality = round(quality, 2)
    return dict(done=len(subset), passed=hits, hard=sum(bool(r[1]) for r in subset),
                median=statistics.median(times) if times else None, p95=tail, quality=quality, score=score)


def grade(rows, task):
    return group_result(rows,task)["score"]


def better(candidate, current, task):
    """Compare eligible models only. A faster, better answer always meets both limits."""
    if task in ("dialog","voice") and all(
            group.get(k) is not None for group in (candidate,current) for k in ("quality","median","p95")):
        if candidate["quality"] != current["quality"]:
            higher, lower = sorted((candidate,current),key=lambda g:g["quality"],reverse=True)
            if higher["median"] <= lower["median"]+250 and higher["p95"] <= lower["p95"]+500:
                return higher is candidate
    return candidate["score"] > current["score"]+1


def selection_passes(hits, total):
    """Strictly above 95 percent, before any rounding for display."""
    return (type(hits) is int and type(total) is int and 0 < hits <= total
            and 100 * hits > 95 * total)


def global_error(reason):
    # Unknown exclusion reasons, including unclassified old flags, fail closed.
    return bool(reason) and reason not in model_trials.LOCAL_ERRORS


def valid_result(case, row):
    if not isinstance(row,list) or len(row)!=3:
        return False
    passed, reason, ms = row
    return (type(passed) is bool and type(ms) is int and 0<=ms<=60000
            and isinstance(reason,str) and (not reason or not passed)
            and (passed or not case.critical or bool(reason))
            and (not reason or reason in model_trials.GLOBAL_ERRORS or reason=="format"
                 or case.critical and reason==("selection" if case.task=="selection" else "critical")))


class Manager:
    def __init__(self, router, pool_secret=None):
        self.router = router
        self.enabled = (not router.remote and not router.adapter
                        and os.getenv("B1_MODEL_MANAGEMENT","true")=="true")
        self.auto = self.enabled and os.getenv("B1_AUTO_BENCH","true")=="true"
        self.prefer_gpu = self.enabled and model_profile.prefer_gpu()
        self.secret = pool_secret
        reserve=os.getenv("B1_VRAM_RESERVE","1024")
        self.vram_reserve=max(1024,int(reserve)) if re.fullmatch(r"[0-9]{1,6}",reserve) else 1024
        self.url = POOL
        self.candidates = {}
        self.invalid = False
        self.job = None
        self.active = 0
        self.pool_busy = False
        self.blocked = {}
        self.pause_reasons = {}
        self.bench_after = 0
        self.agent_until = 0
        self.wake_after = 0
        self.prev = resources.sensors()[1]
        stamp = os.getenv("B1_MODEL_CATALOG","")
        if self.enabled and stamp:
            try:
                self.candidates = approved(stamp)
                if self.candidates and not self.secret:
                    raise ValueError()
            except ERRORS:
                self.invalid = True
                self.candidates = {}
        self.links={}
        self.clients={}
        self.link_hash=os.getenv("B1_LOCAL_PROFILES","")
        if self.enabled and self.link_hash:
            try:
                path=LINKS/"profiles.json"
                if path.is_symlink() or path.stat().st_size>8192:
                    raise ValueError()
                raw=path.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=self.link_hash:
                    raise ValueError()
                linked=local_profiles.profiles(raw)
                if self.candidates.keys() & linked.keys():
                    raise ValueError()
                self.links=linked
                self.candidates.update(linked)
            except ERRORS:
                self.invalid=True
        self.rows = {k:[] for k in (*REFERENCE,*self.candidates)}
        self.created = {}
        # Runtime counters never contain model text, project names or caller identifiers.
        self.recent = {name: deque(maxlen=32) for name in self.rows}
        self.reviewed = 0
        self.ready = None
        self.last_warm = 0
        self.saved = True
        self.review_due = set()
        self.legacy_dialog = set()
        config = [stamp,self.link_hash,router.context,repr(TRIALS),model_trials.SYSTEM,model_trials.SELECT,
                  *(os.getenv(k,"") for k in ("B1_BENCH_PROFILE","B1_FAST_THREADS","B1_STRATA_ID",
                    "B1_STRATA_IMAGE","B1_VRAM_RESERVE","B1_KV","B1_POOL_THREADS"))]
        manifest = Path("/srv/config/models.json")
        if manifest.is_file():
            config.append(manifest.read_text())
        # Version the scoring logic and the allowlist as well as model files and aliases.
        config.extend(["b1-local-models-v2",model_trials.PROMPTS])
        config.extend(repr(item) for item in self.links.values())
        self.base_signature = hashlib.sha256(json.dumps(config).encode()).hexdigest()
        model_profile.stamp(config)
        self.signature = hashlib.sha256(json.dumps(config).encode()).hexdigest()
        if self.enabled:
            self.restore()

    async def close(self,_):
        for client in self.clients.values():
            await client.close()

    def client(self,name):
        if name not in self.links:
            return self.router.http
        if name not in self.clients:
            path=LINKS/(name+"-"+self.link_hash[:12]+".sock")
            self.clients[name]=aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=str(path)),
                                                      trust_env=False,cookie_jar=aiohttp.DummyCookieJar())
        return self.clients[name]

    def restore(self):
        path = CACHE/"ratings.json"
        if not path.is_file():
            return
        try:
            if path.stat().st_size > 65536 or path.is_symlink():
                raise ValueError()
            data = json.loads(path.read_bytes())
            if data["config"] != self.signature:
                # When only the CPU changes, do not treat a previously blocked GPU
                # as an unmeasured first installation. Carry restrictions, never scores.
                if data.get("base", data["config"]) == self.base_signature:
                    prior = set(data["ratings"]) | set(data["pending"])
                    self.review_due.update(prior.intersection(self.rows) - {"fast"})
                return
            if data.get("grading") not in (3, 4, RATING_VERSION):
                # A retest removes the old scores first. On rollback its only
                # remaining evidence may be pending. Import restrictions only.
                pending = data.get("pending", [])  # earliest files only stored ratings
                if not isinstance(pending, list) or not isinstance(data["ratings"], dict):
                    raise ValueError()
                if not all(isinstance(name, str) for name in pending):
                    raise ValueError()
                self.review_due.update(self.rows.keys() & (set(data["ratings"]) | set(pending)))
                return
            # Versions 3 and 4 differ only in dialogue grading or instructions.
            # Validate the stored format before suspending all older dialogue scores.
            legacy = [] if data["grading"] == 3 else data["legacyDialog"]
            if not isinstance(legacy, list) or not set(legacy) <= data["ratings"].keys():
                raise ValueError()
            if data["grading"] in (3, 4):
                legacy = list(data["ratings"])
            pending=data["pending"]
            if not isinstance(pending,list) or not set(pending)<=self.rows.keys() or not isinstance(data["ratings"],dict):
                raise ValueError()
            self.review_due.update(pending)
            for name in self.rows:
                if name in self.review_due or name not in data["ratings"]:
                    continue
                entry=data["ratings"][name]
                if not isinstance(entry,list) or len(entry)!=2:
                    self.review_due.add(name)
                    continue
                at, rows = entry
                if (type(at) is not int or not 0 <= time.time()-at < 7*86400
                        or not isinstance(rows,list) or len(rows)!=len(TRIALS)
                        or not all(valid_result(c,r) for c,r in zip(TRIALS,rows))):
                    self.review_due.add(name)
                    continue
                self.rows[name],self.created[name] = rows,at
                if name in legacy:
                    self.legacy_dialog.add(name)
        except ERRORS:
            self.review_due.update(self.rows.keys()-self.created.keys())
            self.saved = False

    def save(self):
        if not CACHE.is_dir():
            self.saved=False
            return
        dest = CACHE/"ratings.json"
        tmp = dest.with_suffix(".tmp")
        # Fixed filename, private mount, no model responses or identifiers from upstream.
        try:
            payload = {n:[self.created[n],self.rows[n]] for n in self.created}
            with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600),"w") as f:
                json.dump({"config":self.signature, "base":self.base_signature, "grading":RATING_VERSION,
                           "legacyDialog": sorted(self.legacy_dialog.intersection(payload)),
                           "pending":sorted(self.review_due), "ratings":payload},f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp,dest)
            self.saved=True
        except OSError:
            self.saved=False

    def sample(self):
        sample,self.prev=resources.sensors(self.prev)
        return sample

    def permits(self, name, load, trial=False, *, confirmed=False):
        return not self.resource_block(name, load, trial, confirmed=confirmed)

    def resource_block(self, name, load, trial=False, *, confirmed=False):
        if self.blocked.get(name,0)>time.monotonic():
            return "cooldown"
        if load.get("battery"):
            return "battery"
        free=load.get("free")
        gpu=load.get("gpu",{})
        if free is None or free < 4096:
            return "ram"
        if (load.get("cpu") or 0) > (75 if trial else 90):
            return "cpu"
        if name=="fast":
            return ""
        if gpu.get("busy",0)>94:
            return "gpu_busy"
        mode=gpu.get("mode")
        if mode in ("loading","draining","waiting"):
            return "gpu_"+mode
        if name=="analysis":
            if mode != "ready" and not (confirmed and not mode):
                return "gpu_idle" if mode=="idle" else "gpu_unavailable"
            return "vram" if gpu.get("total") and gpu["total"]-gpu.get("used",0)<256 else ""
        item=self.candidates[name]
        if name in self.links and gpu.get("total") and gpu["total"]-gpu.get("used",0)<self.vram_reserve:
            return "vram"
        # File-backed pages are reclaimable. Leave 4 GiB for B1 and 2 GiB for KV/runtime.
        if self.pool_busy:
            return "pool_busy"
        if free < item.mib+6144:
            return "ram"
        return "gpu_reserved" if item.mib>8192 and mode=="ready" else ""

    def can_wake(self,load, *, trial=False):
        """Shared admission check. Strata rechecks free VRAM and takes the vision lock."""
        gpu=load.get("gpu",{})
        minimum=4608+self.vram_reserve
        if trial and (load.get("cpu") is None or gpu.get("free",0)<minimum):
            return False
        # Only foreground work can ask an optional coordinator to free the GPU.
        # Strata still needs the exclusive lock and a fresh measurement of usable VRAM.
        normal=gpu.get("busy",100)<80 and gpu.get("total",0)-gpu.get("used",999999)>=minimum
        reclaimable=(not trial and not normal and gpu.get("total",0)>=minimum
                     and type(load.get("cpu")) in (int,float) and 0<=load["cpu"]<75
                     and 0<=gpu.get("busy",-1)<=100 and 0<=gpu.get("free",-1)<=gpu.get("total",0)
                     and 0<=gpu.get("used",-1)<=gpu.get("total",0) and resources.priority_available())
        return (self.enabled and not self.router.slot.locked() and not self.pool_busy
                and self.blocked.get("analysis",0)<=time.monotonic() and not load.get("battery")
                and (load.get("free") or 0)>=20480 and (load.get("cpu") or 0)<75
                and gpu.get("mode")=="idle" and (normal or reclaimable))

    def complete(self,name):
        return (len(self.rows[name])==len(TRIALS) and name in self.created
                and 0 <= time.time()-self.created[name] < 7*86400)

    def excluded(self,name,task):
        if task == "dialog" and name in self.legacy_dialog:
            return True
        rows = self.rows[name]
        if name == "analysis" and task == "selection":
            # Only ordinary wrong labels may use the percentage tolerance.
            # A critical miss blocks selection even with an empty reason.
            if name in self.review_due or not self.complete(name):
                return True
            hits = total = 0
            for case, (passed, reason, _) in zip(TRIALS, rows):
                if global_error(reason):
                    return True
                if case.task == task:
                    if reason or (case.critical and not passed):
                        return True
                    total += 1
                    hits += passed
            return not selection_passes(hits, total)
        return name in self.review_due or any(
            reason and (case.task==task or global_error(reason))
            for case,(_,reason,_) in zip(TRIALS,rows))

    def qualified(self,name,task):
        if not self.complete(name) or task not in model_trials.TASKS or self.excluded(name,task):
            return False
        return (name == "analysis" and task == "selection"
                or all(row[0] for case,row in zip(TRIALS,self.rows[name]) if case.task==task))

    def prefer_fast(self):
        # Only a downgrade of an already authorized, optional detailed voice answer.
        # Explicit /analyse and agent tool loops are never reassigned here.
        if self.prefer_gpu or not self.enabled or not all(self.complete(e) for e in REFERENCE):
            return False
        fast,deep=self.rows["fast"],self.rows["analysis"]
        if self.excluded("fast","voice") or sum(r[0] for r in fast)<math.ceil(.9*len(TRIALS)):
            return False
        return (self.excluded("analysis","voice") or
                (grade(fast,"voice") > grade(deep,"voice")+8 and
                 grade(fast,"logic") >= grade(deep,"logic")))

    def eligible(self, name, engine, task, load, *, require_warm=True):
        return not self.candidate_block(name, engine, task, load, require_warm=require_warm)

    def candidate_block(self, name, engine, task, load, *, require_warm=True):
        if not self.enabled or name not in self.candidates or task not in model_trials.TASKS:
            return "unavailable"
        if self.candidates[name].scope not in (engine,"both"):
            return "scope"
        if not self.qualified(name,task):
            return "quality" if self.complete(name) else "unverified"
        if reason:=self.resource_block(name,load):
            return reason
        rows = self.rows[name]
        if sum(r[0] for r in rows) < math.ceil(.9*len(TRIALS)):
            return "quality"
        if task in ("dialog","voice","selection"):
            if max(r[2] for c,r in zip(TRIALS,rows) if c.task==task)>4000:
                return "latency"
            if require_warm and self.ready!=name:
                return "cold"
        return ""

    def winner(self, engine, task, load, *, require_warm=True):
        if ((self.prefer_gpu and require_warm) or not self.enabled or not self.candidates or not self.complete(engine)
                or task not in model_trials.TASKS):
            return engine
        base=self.rows[engine]
        best=group_result(base,task) if not self.excluded(engine,task) else None
        selected=engine
        for name in self.candidates:
            if not self.eligible(name,engine,task,load,require_warm=require_warm):
                continue
            group=group_result(self.rows[name],task)
            if best is None or better(group,best,task):
                selected,best=name,group
        return selected

    def record(self, name, duration, ok, interactive):
        history=self.recent.setdefault(name,deque(maxlen=32))
        history.append((max(0,round(duration*1000)),ok,interactive))
        # Never disable the CPU reserve. A slow long analysis is not a slow short answer.
        if name=="fast":
            return
        tail=[ms for ms,passed,short in history if short and passed][-3:]
        if not ok or (interactive and len(tail)==3 and min(tail)>4000):
            self.pause(name, reason="inference_failure" if not ok else "repeated_latency")

    def restart(self):
        if (not self.auto or self.active or self.job or self.pool_busy or self.router.slot.locked()
                or time.monotonic()<self.agent_until):
            raise ValueError()
        self.review_due.update(self.created)
        self.legacy_dialog.clear()
        self.created.clear()
        for rows in self.rows.values():
            rows.clear()
        self.ready=None
        self.save()

    def pause(self,name,seconds=300,*,reason="cooldown"):
        self.pause_reasons[name]=reason
        self.blocked[name]=time.monotonic()+seconds
        if name in self.candidates:
            self.ready=None

    async def resolve(self,name):
        item=self.candidates[name]
        if name in self.links:
            url="http://local"
            query=local_profiles.catalog_path(item)
            async with self.client(name).get(url+query,timeout=3,allow_redirects=False) as response:
                if response.status!=200:
                    raise ValueError()
                cap=local_profiles.verify(item,json.loads(await bounded(response)))
            return url+"/v1",None,item.model,cap
        async with self.router.http.get(self.url+"/models", headers=auth(self.secret),
                    allow_redirects=False,timeout=3) as response:
            if response.status!=200:
                raise ValueError()
            raw=await bounded(response)
        rows=json.loads(raw)["data"]
        if not isinstance(rows,list) or len(rows)>16:
            raise ValueError()
        matches=[row for row in rows if row["id"] in (item.stem,item.stem+".gguf")]
        if len(matches)!=1:
            raise ValueError()
        row=matches[0]
        cap=model_context.capacity(row,model_context.LOCAL,model_context.SMALL if item.scope=="fast" else model_context.LOCAL)
        return self.url,self.secret,row["id"],cap

    def enter(self):
        self.active+=1
        if self.job:
            self.job.cancel()

    def leave(self):
        self.active-=1
        self.bench_after=time.monotonic()+10

    def _wake_for_trial(self,load,now):
        # One short demand. Never hold the router or submit a prompt while loading.
        if now<self.wake_after or not self.can_wake(load,trial=True):
            return False
        try:
            resources.DEMAND.touch()
        except OSError:
            return False
        self.wake_after=now+90
        return True

    def trial_idle(self):
        return (not self.active and not self.job and time.monotonic()>=max(self.bench_after,self.agent_until)
                and not self.router.slot.locked() and not self.pool_busy)

    def pending(self,short_due=False):
        if not self.auto or not self.trial_idle():
            return None
        load=self.sample()
        now=time.monotonic()
        priority = ("analysis","fast",*self.candidates) if self.prefer_gpu else self.rows
        for name in priority:
            complete=self.complete(name)
            if name=="analysis" and (short_due or not complete) and self._wake_for_trial(load,now):
                return None
            if complete or not self.permits(name,load,True):
                continue
            if name in self.created:
                self.review_due.add(name)
                self.created.pop(name)
                self.rows[name]=[]
            return name
        # After restoring completed ratings, warm the preferred short-dialog model once.
        if now>=self.last_warm and not self.router.slot.locked():
            for task in ("voice","dialog","selection"):
                chosen=self.winner("fast",task,load,require_warm=False)
                if chosen!="fast":
                    if self.ready!=chosen and self.permits(chosen,load,True):
                        self.last_warm=now+300
                        return chosen
                    break
        return None

    async def probe_one(self, name):
        if name in REFERENCE:
            url,token,model,_=await self.router.discover(name=="fast")
            if name=="analysis" and not self.permits(name,self.sample(),True):
                return
        else:
            url,token,model,_=await self.resolve(name)
        rows=self.rows[name]
        warming=self.complete(name)
        case=TRIALS[0 if warming else len(rows)]
        if name in self.candidates:
            self.ready=None
        start=time.monotonic()
        async with self.client(name).post(url+"/chat/completions",headers=auth(token) if token else {},
                json=case.request(model), allow_redirects=False,timeout=45) as response:
            if response.status!=200:
                raise ValueError()
            obj=json.loads(await bounded(response))
        ms=round(1000*(time.monotonic()-start))
        if self.active or self.job is not asyncio.current_task():
            return
        passed,reason=case.assess(obj)
        if warming:
            if passed and not reason and ms<=4000:
                self.ready=name
            else:
                self.pause(name, reason="warmup_latency" if passed and not reason else "warmup_quality")
                if global_error(reason):
                    self.review_due.add(name)
                    self.created.pop(name)
                    self.rows[name]=[]
                    self.save()
            return True
        if name in self.candidates:
            self.ready=name
        rows.append([passed,reason,ms])
        if len(rows)==len(TRIALS):
            self.review_due.discard(name)
            self.legacy_dialog.discard(name)
            self.created[name]=int(time.time())
            self.save()
        elif global_error(reason) and name not in self.review_due:
            self.review_due.add(name)
            self.save()
        return True

    async def run_trial(self,name,run):
        # Both suites yield to foreground work without reserving the chat slot.
        lease=None
        if name=="analysis" and resources.DEMAND.parent.is_dir():
            try:
                resources.DEMAND.touch()
            except OSError:
                return None
            lease=asyncio.create_task(resources.lease())
        self.job=asyncio.create_task(run(name))
        try:
            return await self.job
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            return None
        finally:
            self.job=None
            if lease:
                lease.cancel()
                await asyncio.gather(lease,return_exceptions=True)

    async def tick(self, *, short_due=False):
        name=self.pending(short_due)
        if not name:
            return False
        try:
            return bool(await self.run_trial(name,self.probe_one))
        except ERRORS:
            self.pause(name, reason="trial_failure")
            return True

    def report(self):
        load=self.sample()
        result=[]
        for name,rows in self.rows.items():
            scope=self.candidates[name].scope if name in self.candidates else name
            origin="Dienst" if name in self.links else "GGUF" if name in self.candidates else "B1-Home"
            cap=self.links[name].context if name in self.links else (self.router.context if name=="analysis" else
                model_context.SMALL if name=="fast" else model_context.LOCAL)
            history=self.recent.get(name,())
            groups={}
            for task in model_trials.TASKS:
                groups[task]=group_result(rows,task,self.complete(name))
                groups[task]["excluded"]=self.excluded(name,task)
                if task == "dialog" and name in self.legacy_dialog:
                    groups[task]["legacy"] = True
            remaining = max(0, math.ceil(self.blocked.get(name,0) - time.monotonic()))
            result.append(dict(name=name,scope=scope,origin=origin,context=cap,done=len(rows),passed=sum(r[0] for r in rows),
                warm=self.ready==name if name in self.candidates else None,
                pauseReason=self.pause_reasons.get(name,"cooldown") if remaining else None, pauseSeconds=remaining,
                valid=self.complete(name),groups=groups,resourceBlock=self.resource_block(name, load),
                candidateBlocks={t:self.candidate_block(name,"fast",t,load) for t in model_trials.TASKS}
                    if name in self.candidates else {},
                runtime=dict(count=len(history),failed=sum(not ok for _,ok,_ in history),
                             p95=percentile([r[0] for r in history],.95) if history else None),
                eligible=[t for t in model_trials.TASKS if self.eligible(name,"fast",t,load)],
                hard=sum(bool(r[1]) for r in rows),total=len(TRIALS),at=self.created.get(name),
                globalHard=sum(global_error(r[1]) for r in rows),reviewDue=name in self.review_due,
                fitsConfirmed=name=="analysis" and self.permits(name,load,confirmed=True),
                median=int(statistics.median(r[2] for r in rows)) if rows else None,
                p95=percentile([r[2] for r in rows],.95) if rows else None,
                paused=bool(remaining),
                fits=self.permits(name,load)))
        choices={e:{t:self.winner(e,t,load) for t in model_trials.TASKS} for e in REFERENCE}
        return dict(enabled=self.enabled,automatic=self.auto,invalid=self.invalid,stored=self.saved,
                    cpuModel=model_profile.cpu_label(),preferGPU=self.prefer_gpu,
                    rounds=ROUNDS,busy=self.router.slot.locked(),wake=self.can_wake(load),reviews=self.reviewed,gpu=load.get("gpu",{}).get("mode"),
                    context=self.router.context,models=result,choices=choices,preferFast=self.prefer_fast(),config=self.signature[:12])


async def bounded(response):
    raw=bytearray()
    async for chunk in response.content.iter_chunked(16384):
        if len(raw)+len(chunk)>131072:
            raise ValueError()
        raw.extend(chunk)
    return bytes(raw)
