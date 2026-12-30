"""Per-person speech policy, optional guided trials and local rolling comparisons."""
from collections import deque
from dataclasses import dataclass, field
import os
import time
from statistics import median

import aiohttp

from .. import authority
from ..personal import fingerprint
from ..protected_text import CREDENTIAL, IMAGE_SECRET
from . import adaptive, experiment

TTL = 24 * 3600
DEFAULT = 3


@dataclass
class Record:
    created: float
    epoch: int
    stats: dict = field(default_factory=dict)
    winner: str = ""
    revision: str = ""
    scope: tuple | None = None
    live: adaptive.Evidence = field(default_factory=adaptive.Evidence)
    recent: deque = field(default_factory=lambda:deque(maxlen=12))
    corrections: deque = field(default_factory=lambda:deque(maxlen=8))
    paused: str = ""
    used: str = ""
    last_reply: float = 0
    latency: deque = field(default_factory=lambda:deque(maxlen=5))
    # A granted learning run may add weak, transient signals. No question,
    # answer, intent name or permission survives a session here.
    learning: tuple = ()
    outcomes: deque = field(default_factory=lambda:deque(maxlen=12))

    def signals(self, revision, grant):
        if self.learning != grant:
            self.learning=grant
            self.outcomes.clear()
        signals={}
        for name in experiment.MODELS:
            item=signals[name]={}
            test=self.stats.get(name)
            if revision and self.revision==revision and test and test["count"]==12:
                item["known"]=100*test["passed"]/12
            events=[e for e in self.outcomes if name in e["engines"]]
            if events:
                item["understood"]=100*sum(e["answered"] for e in events)/len(events)
                # Only explicit corrections count. Silence is not praise.
                if any(e["correction"] for e in events):
                    item["feedback"]=0
        return signals

    def slow(self):
        return len(self.latency)>=3 and median(self.latency)>3500

    def observe(self,result,ms,selected):
        self.used=result.get("engine") if result.get("engine") in experiment.MODELS else "standard"
        bad=bool(result.get("uncertain") or result.get("conflict") or not result.get("text","").strip())
        self.recent.append((ms,bad))
        if not selected or self.paused:
            return
        tail=list(self.recent)[-3:]
        if result.get("fallback") or self.used!=selected:
            self.paused="Erkenner nicht verfügbar"
        elif result.get("conflict"):
            self.paused="Widersprüchliche Transkripte"
        elif len(tail)==3 and all(ms>4000 for ms,_ in tail):
            self.paused="Drei langsame Erkennungen"
        elif len(tail)==3 and sum(bad for _,bad in tail)>=2:
            self.paused="Wiederholt unklare Sprache"

    def feedback(self,kind):
        self.corrections.append(kind)
        if list(self.corrections)[-2:]==["correct","correct"]:
            self.paused="Mehrere Korrekturen"

    def preference(self):
        for kind in ("shorter","example","simpler"):
            if list(self.corrections)[-4:].count(kind)>=2:
                return kind
        return ""


def source_kind(channel):
    return {"browser":"Browser / USB","device":"B1 · ALSA","term":"Raumterminal","cam":"Kamera"}.get(
        channel.split("/")[0],"Lokal")


class Optimizer:
    def __init__(self,hub):
        self.hub=hub
        self.records={}
        self.room=None
        self.version=0
        self.archive=adaptive.Archive(hub)
        self.manage_models=os.getenv("B1_MODEL_MANAGEMENT","true")=="true"
        self.auto_bench=os.getenv("B1_AUTO_BENCH","true")=="true"

    def automatic(self):
        return self.manage_models and self.auto_bench and self.hub.front.desk.automation

    def levels(self,p,person):
        row=self.hub.vault.db.execute("SELECT level FROM voice_optimization WHERE id=?",(person.ident,)).fetchone()
        requested=row[0] if row else DEFAULT
        desk=self.hub.front.desk
        cap=desk.policy.limit(p,"speakers",person.level)
        if cap<2 or "context" not in person.rights or desk.policy.limit(p,"memory",person.level)<2:
            cap=0
        if not desk.automation or not self.manage_models:
            cap=min(2,cap)
        return requested,min(requested,cap)

    def expire(self):
        now=time.monotonic()
        self.archive.expire(now)
        for key,row in list(self.records.items()):
            if now-row.created>=TTL or row.epoch!=self.hub.front.desk.policy.view(key[0])["epoch"]:
                self.records.pop(key,None)
        if self.room and (self.room["expires"]<=now or self.room["serial"]!=self.hub.serial
                          or self.room["sid"]!=self.hub.owner):
            self.room=None

    def invalidate(self):
        self.version+=1
        front=self.hub.front
        probe=getattr(front.desk,"speech_probe",None)
        if probe:
            probe.fields.clear()
            front.desk.speech_probe=None
        for session in front.sessions.values():
            session.pop("speechHint",None)

    def clear(self,p,ident=None):
        self.archive.clear(p,ident)
        self.invalidate()
        for key in list(self.records):
            if key[0]==p and (ident is None or key[1]==ident):
                self.records.pop(key,None)
        if self.room and self.room["p"]==p and ident in (None,self.room["id"]):
            self.room=None
        enrollment=self.hub.enrollment
        if enrollment and enrollment.get("compare") and enrollment["p"]==p:
            self.hub.enrollment=None

    def setup_revision(self,p,person,session):
        desk=self.hub.front.desk
        if (not session or person.level<2 or "context" not in person.rights
                or not desk.owner_setup_eligible(p,session)):
            return None
        return fingerprint([p,desk.policy.view(p)["epoch"],self.hub.serial,self.version,
                            session.get("agent_id"),person.ident,person.name,person.role,
                            person.level,person.rights,self.levels(p,person)[0]])

    def manage(self,p,action,data,*,session=None):
        person=next((v for v in self.hub.vault.profiles(p) if v.ident==data["id"]),None)
        if not person:
            raise ValueError()
        if action=="speechReset":
            self.clear(p,person.ident)
            return {}
        level=authority.level(data["level"])
        if level:
            desk=self.hub.front.desk
            if data.get("consent") is not True or "context" not in person.rights or person.level<max(2,level):
                raise ValueError()
            if ("revision" in data or desk.policy.limit(p,"speakers")<max(2,level)
                    or desk.policy.limit(p,"memory")<2):
                revision=self.setup_revision(p,person,session)
                if not revision or data.get("revision")!=revision:
                    raise ValueError()
        with self.hub.vault.db:
            self.hub.vault.db.execute("INSERT OR REPLACE INTO voice_optimization VALUES(?,?)",
                                      (person.ident,level))
        # Moving from monitoring to automatic use keeps the completed, paired trial.
        if not level:
            self.clear(p,person.ident)
        else:
            self.invalidate()
            if level<4:
                for key,row in self.records.items():
                    if key[:2]==(p,person.ident):
                        row.corrections.clear()
                        row.last_reply=0
                        row.outcomes.clear()
        return {}

    def record(self,key):
        self.expire()
        if key not in self.records:
            if len(self.records)>=64:
                self.records.pop(next(iter(self.records)))
            self.records[key]=Record(time.monotonic(),self.hub.front.desk.policy.view(key[0])["epoch"])
        return self.records[key]

    def finish(self,key,rows,*,room=False,revision=""):
        stats,winner=experiment.score(rows,room)
        record=Record(time.monotonic(),self.hub.front.desk.policy.view(key[0])["epoch"],stats,winner,revision)
        self.record(key)
        self.records[key]=record

    def report(self,p,person):
        self.expire()
        level,effective=self.levels(p,person)
        series=[]
        if effective:
            for (project,ident,channel,_),row in self.records.items():
                if (project,ident)!=(p,person.ident):
                    continue
                times=sorted(ms for ms,_ in row.recent)
                series.append(dict(input=source_kind(channel),models=row.stats,
                    recommended=row.winner if effective>=2 and not row.paused else "",
                    selected=row.winner if effective>=3 and not row.paused else "",
                    pause=row.paused,last=row.used,total=len(times),unclear=sum(bad for _,bad in row.recent),
                    ms=round(median(times)) if times else None,corrections=len(row.corrections),
                    faster=row.slow() and effective>=4 and not row.paused,
                    style=row.preference() if effective>=4 and not row.paused else ""))
        live=[]
        if effective:
            def add(channel,state,persistent):
                live.append(dict(input=source_kind(channel),persistent=persistent,
                    models=state.summary(),pause=state.reason,
                    recommended=state.winner if effective>=2 else "",
                    selected=state.winner if effective>=3 and self.automatic() else ""))
            for channel,state in self.archive.rows(p,person.ident):
                add(channel,state,True)
            for key,row in self.records.items():
                if key[:2]==(p,person.ident) and not row.scope and row.live.version:
                    add(key[2],row.live,False)
        return dict(level=level,effective=effective,series=series,automatic=live,
                    collecting=bool(effective and self.automatic()))

    async def hear(self,key,person,raw,check,*,eligible=True,full=True,browser="",ctx=None,trace=None):
        """Route only after the voice proof. A failed submitted clip is never replayed."""
        p=key[0]
        if not person or not eligible:
            return await self.hub.worker("stt",raw)
        effective=self.levels(p,person)[1]
        if not effective:
            return await self.hub.worker("stt",raw)
        row=self.record(key)
        version=self.version
        collect=full and self.automatic()
        if collect:
            scope=self.archive.scope(key,browser)
            if row.scope!=scope:
                row.outcomes.clear()
            if scope or row.scope!=scope:
                row.live=self.archive.read(p,scope)
            row.scope=scope
        state=row.live
        # A guided trial can also qualify short turns. Ordinary comparisons
        # never grant a short reply more authority or train from a brief proof.
        manual=row.winner if not row.paused else ""
        selected=(manual or (state.winner if collect else "")) if effective>=3 else ""
        expected=row.revision if manual else state.version
        def valid():
            check()
            self.expire()
            if (version!=self.version or self.records.get(key) is not row or
                    effective!=self.levels(p,person)[1]):
                raise ValueError()
        valid()
        start=time.monotonic()
        request=adaptive.REQUEST.set((expected or "observe") if collect or selected else None)
        try:
            result=await self.hub.worker("stt-"+selected if selected else "stt",raw)
        except (ValueError,OSError,TimeoutError,aiohttp.ClientError):
            if selected:
                valid()
                row.paused="Sprachdienst ausgefallen"
                state.reset(row.paused)
                self.archive.save(p,row.scope,state)
            raise
        finally:
            adaptive.REQUEST.reset(request)
        valid()
        elapsed=round((time.monotonic()-start)*1000)
        data=result.pop("comparison",None)
        text=result.get("text","")
        sensitive=IMAGE_SECRET.search(text) or CREDENTIAL.search(text) or text.casefold().strip().startswith("antworte privat ")
        sample=adaptive.validate(data) if data is not None and not sensitive else None
        if sample and row.revision and sample[0]!=row.revision:
            row.winner=row.revision=""
            row.stats.clear()
            row.paused=""
            selected=""
        row.observe(result,elapsed,selected)
        if collect and sample:
            grant=()
            if (trace and ctx and effective>=4 and self.coaching(ctx,trace)
                    and self.learned(ctx) is row):
                grant=(ctx.sid,ctx.serial,trace.run,trace.generation,sample[0])
                ctx.comparison=(row,grant,version,tuple(sample[2]))
            signals=row.signals(sample[0],grant)
            state.observe(sample,selected,row.paused if selected else "",elapsed,row.recent[-1][1],signals)
            if state.reason and selected:
                row.paused=state.reason
            if row.paused:
                row.winner=""
                if state.winner:
                    row.paused=""
                    row.recent.clear()
            self.archive.save(p,row.scope,state)
        elif selected and row.paused:
            state.reset(row.paused)
            self.archive.save(p,row.scope,state)
        return result

    def coaching(self,ctx,trace):
        from ..dialog_learning import ERRORS
        front=self.hub.front
        s=trace.session
        if (not trace.detail or not trace.coaching or ctx.short or ctx.overlap
                or front.sessions.get(ctx.sid) is not s or s.get("private")
                or not s.get("voiceMemory") or s.get("project")!=ctx.project or trace.p!=ctx.project
                or s.get("dialogConsent")!=trace.run or s.get("dialogGeneration",0)!=trace.generation):
            return False
        try:
            if not front.session_valid(s):
                return False
            state=front.desk.dialog_learning.state(ctx.project,s)
            return state.get("run")==trace.run and all(state.get(k) for k in
                    ("active","joined","voice","detail","coaching","review"))
        except ERRORS:
            return False

    def outcome(self,ctx,trace,final):
        """A completed route is evidence of usability, not a confirmed transcript."""
        comparison=getattr(ctx,"comparison",None)
        if not comparison or final not in ("answered","transcript"):
            return
        row,grant,version,engines=comparison
        if (row.learning!=grant or self.version!=version or not self.coaching(ctx,trace)
                or self.learned(ctx) is not row):
            return
        target = getattr(ctx, "feedback_target", None)
        if (target is not None and final == "answered" and
                (ctx.edit in ("correct","repeat") or getattr(ctx,"feedback_kind","")=="correct")):
            for outcome in reversed(row.outcomes):
                if outcome.get("signal") is target:
                    outcome["correction"]=True
                    break
        row.outcomes.append(dict(engines=engines,answered=final=="answered",correction=False,
                                 signal=getattr(ctx,"feedback_signal",None)))

    def learned(self,ctx):
        from . import preferences
        if (not getattr(ctx,"person",None) or not preferences.allowed(ctx)
                or self.levels(ctx.project,ctx.person)[1]<4
                or self.hub.front.desk.policy.limit(ctx.project,"memory",ctx.cap)<4):
            return
        self.expire()
        row=self.records.get((ctx.project,ctx.ident,ctx.channel,getattr(ctx,"mic","") or ""))
        return row if row and not row.paused else None

    def feedback(self,ctx,kind,elapsed=None):
        row=self.learned(ctx)
        if row is None:
            return
        now=time.monotonic()
        if kind and row.last_reply and now-row.last_reply<=90:
            row.feedback(kind)
            if row.paused:
                row.live.reset(row.paused)
                self.archive.save(ctx.project,row.scope,row.live)
        if elapsed is not None:
            row.latency.append(round(elapsed*1000))
        row.last_reply=now

    def start_room(self,sid,p,data):
        """A temporary, visibly armed test mode on one already authorized station."""
        h=self.hub
        person=next((v for v in h.vault.profiles(p) if v.ident==data["id"]),None)
        source=data["source"]
        if (not person or data.get("consent") is not True or not self.levels(p,person)[1]
                or h.front.desk.policy.limit(p,"speakers",person.level)<3 or sid!=h.owner
                or p!=h.project or h.state(sid)!="verified" or source=="browser" or source not in h.sources
                or source in person.face_devices or h.busy or h.inflight or h.selection.batch
                or h.enrollment or self.room):
            raise ValueError()
        stores=(h.dialog.history,h.dialog.bookings,h.dialog.targets,h.dialog.references)
        channels={key[2] for store in stores for key in store}
        for channel in channels | set(h.dialog.windows) | {source}:
            if channel==source or channel.startswith(source+"/"):
                h.dialog.disconnect(channel)
        self.room=dict(p=p,sid=sid,id=person.ident,source=source,serial=h.serial,rows=[],
                       expires=time.monotonic()+600,channel=None)
        return self.room_status(sid,p)

    def room_status(self,sid,p):
        self.expire()
        r=self.room
        if not r or r["sid"]!=sid or r["p"]!=p:
            return {}
        count=len(r["rows"])
        return dict(source=r["source"],count=count,total=len(experiment.ROOM),
                    phrase=experiment.ROOM[count] if count<len(experiment.ROOM) else "")

    async def room_sample(self,r,channel,person,raw,check):
        h=self.hub
        epoch=h.sound.epoch
        def valid():
            check()
            if (self.room is not r or r["expires"]<=time.monotonic() or h.serial!=r["serial"]
                    or h.local(r["sid"])!=r["p"] or r["sid"]!=h.owner or epoch!=h.sound.epoch
                    or not person or person.ident!=r["id"] or not self.levels(r["p"],person)[1]
                    or r["channel"] not in (None,channel)):
                raise ValueError()
        valid()
        r["channel"]=channel
        index=len(r["rows"])
        if index>=len(experiment.ROOM):
            return
        result=await h.worker("stt-trial",bytes([len(experiment.BROWSER)+index])+raw)
        valid()
        r["rows"].append(experiment.unpack(r,result))
        if len(r["rows"])==len(experiment.ROOM):
            self.finish((r["p"],r["id"],channel,""),r["rows"],room=True,revision=r.get("revision",""))
