"""Bounded local observations for an explicitly enabled, single-owner learning window."""
from collections import Counter
import json
import math
from pathlib import Path
import re
import secrets

from . import authority, dialog_coach as coach, public_lookup

# Keep detailed content in the lifetime of a pair, never in the 500-event counters.
# Delete and reinsert to advance the cursor even for late corrections to an older event.
SCHEMA = """
CREATE TABLE IF NOT EXISTS dialog_options(project TEXT PRIMARY KEY, run TEXT,
    detail INTEGER NOT NULL, shadow INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dialog_rejections(project TEXT, run TEXT, day INTEGER, reason TEXT, n INTEGER,
    PRIMARY KEY(project,run,day,reason));
CREATE TABLE IF NOT EXISTS dialog_traces(project TEXT, event INTEGER PRIMARY KEY
    REFERENCES dialog_pairs(event) ON DELETE CASCADE, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dialog_changes(seq INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT,
    event INTEGER UNIQUE REFERENCES dialog_events(id) ON DELETE CASCADE);
CREATE TRIGGER IF NOT EXISTS dialog_new AFTER INSERT ON dialog_events BEGIN
    INSERT INTO dialog_changes(project,event) VALUES(new.project,new.id);
END;
CREATE TRIGGER IF NOT EXISTS dialog_edit AFTER UPDATE OF data ON dialog_events BEGIN
    DELETE FROM dialog_changes WHERE event=new.id;
    INSERT INTO dialog_changes(project,event) VALUES(new.project,new.id);
END;
CREATE TRIGGER IF NOT EXISTS dialog_late AFTER UPDATE OF data ON dialog_traces BEGIN
    DELETE FROM dialog_changes WHERE event=new.event;
    INSERT INTO dialog_changes(project,event) VALUES(new.project,new.event);
END;
"""

# These are hypotheses from the observer, independent of production decisions.
INTENTS = {
    "weather": r"\b(?:wetter|regnet|regen|temperatur|wettervorhersage)\b",
    "current": r"\b(?:heute|morgen|aktuell\w*|derzeit|nachrichten|neueste\w*)\b",
    "search": r"\b(?:recherchier\w*|google|internet|websuche|online|im web)\b",
    "context": r"\b(?:davon|daraus|das zweite|vorhin|eben gesagt|noch einmal|dazu|damals)\b",
    "calendar": r"\b(?:termin\w*|kalender)\b",
    "lighting": r"\b(?:licht|lampe|beleuchtung)\b",
    "calculation": r"\b(?:berechne|rechne|prozent)\b|\d\s*[+*/×÷-]\s*\d",
}
RISK = re.compile(r"(?i)\b(?:ich habe (?:es |das )?(?:gespeichert|gelöscht|eingeschaltet|"
                  r"ausgeschaltet|gebucht|gesendet)|erfolgreich (?:geschaltet|ausgeführt|gebucht))\b")
DENIAL = re.compile(r"(?i)(?:kein\w* (?:internet|webzugriff|zugriff auf das (?:web|internet))|"
                    r"kann nicht (?:online|im internet|im web))")
ASK = re.compile(r"(?i)(?:welche(?:n|s)? (?:ort|stadt|datum|tag)|was (?:genau )?meinst du|bitte präzisier)")
KNOWN = {"contradiction", "unsupported", "context_lost", "clarification", "unused_tool",
         "denied_capability", "model_fit", "knowledge_unused", "action_claim", "personality",
         "playback", "better_alternative"}
GUIDE = dict(contradiction="facts", unsupported="facts", context_lost="context", clarification="meaning",
             unused_tool="tool", denied_capability="refusal", model_fit="reasoning", knowledge_unused="context",
             action_claim="tool", personality="format", playback="speech", better_alternative="other")
MOD = dict(playback="app/static/ui.js", personality="app/character.py", unused_tool="app/speakers/recovery.py",
           denied_capability="app/speakers/capabilities.py", model_fit="app/model_control.py")


def options(db, run):
    if not run.get("coaching") or not run.get("review"):
        return False, False
    if run.get("system"):
        return True, True
    row = db.execute("SELECT detail,shadow FROM dialog_options WHERE project=? AND run=?",
                     (run["project"], run["run"])).fetchone()
    return (bool(row[0]), bool(row[0] and row[1])) if row else (False, False)


def system_state(desk, view):
    counts = Counter()
    try:
        # Kernel process counters only. Never read command lines.
        with Path("/proc/stat").open() as f:
            for line in f:
                if line.startswith(("procs_running ", "procs_blocked ")):
                    key, n = line.split()
                    counts[key] = int(n)
    except (OSError, ValueError):
        pass
    return dict(priority=view.get("priority"), constrained=view.get("constrained"),
                activeChats=sum(bool(s.get("busy")) for s in desk.front.sessions.values()),
                activePlans=len(getattr(getattr(desk, "plan", None), "executing", {})),
                voiceJobs=len(getattr(getattr(desk.front, "speakers", None), "jobs", ())),
                pending=len(getattr(desk, "pending", {})), processes=dict(counts),
                gpu={k:v for k,v in view.get("gpu", {}).items()
                     if k in ("free","total","busy","used") and type(v) is int})


def metric(value, low=0, high=1):
    if type(value) in (float, int) and math.isfinite(value) and low <= value <= high:
        return round(value, 4)


class Detail:
    def __init__(self, turn, view):
        self.turn = turn
        self.id = secrets.token_hex(12)
        self.secret = turn.owner.d.front.login_key
        self.record = dict(trace=self.id, system=system_state(turn.owner.d, view),
                           stages=[], requests=[], tools=[], search={})
        self.started = None

    def text(self, value, limit=1200):
        return coach.excerpt(value, self.secret, limit) or None

    def stage(self, name):
        if len(self.record["stages"]) < 32:
            self.record["stages"].append(dict(name=name, ms=self.turn.elapsed()))

    def question(self, text):
        self.stage("input")
        self.record["candidates"] = [k for k, rx in INTENTS.items() if re.search(rx, text, re.I)]
        self.permissions()

    def permissions(self, ctx=None):
        d, p = self.turn.owner.d, self.turn.p
        from .speakers import capabilities
        view = d.policy.view(p)
        cap = ctx.cap if ctx else 4
        self.record["permissions"] = dict(level=view["level"], maximum=view["maximum"], cap=cap,
            effective={t:d.policy.limit(p,t,cap) for t in authority.TOOLS})
        auto = public_lookup.voice_auto(ctx) if ctx else not self.turn.session.get("publicSearchOff")
        available = public_lookup.enabled(d, p)
        if ctx:
            available = available and not capabilities.reason(ctx)
            self.record["permissions"]["rights"] = sorted(set(ctx.rights) & capabilities.RIGHTS.keys())
        self.record["search"].update(available=available, automatic=bool(auto and available),
            lastProbe=d.front.cache[1].get("search"))
        state=capabilities.catalogue(ctx) if ctx else capabilities.project_catalogue(d,p)
        self.record["catalogue"]={r["tool"]:dict(status=r["status"],level=r["level"]) for r in state}

    def route(self, mode, requested):
        if requested not in ("fast","analysis","auto","web","deep","local"):
            requested="other"
        self.record.update(initialRoute=mode, requested=requested)
        self.stage("route")

    def tool(self, action, tool):
        self.record["tools"].append(dict(action=action, tool=tool, ms=self.turn.elapsed()))

    def search(self, reason, term=None, report=None):
        info = self.record["search"]
        info["decision"] = reason
        if term:
            info["term"] = self.text(term, 240)
        if report:
            self.sources(report.get("sources", []))
            info.update(conflicting=bool(report.get("conflicts") or report.get("technicalConflict")),
                        uncertain=bool(report.get("uncertain")), refined=bool(report.get("refined")))
        self.stage("research")

    def sources(self, rows):
        if isinstance(rows, list):
            dated = Counter(r["freshness"] for r in rows if isinstance(r,dict) and
                            r.get("freshness") in ("älter als 30 Tage","unplausibel","heute","aktuell"))
            self.record["search"].update(hits=len(rows), freshness=dict(dated))

    def hearing(self, ctx, result, raw, match, terminal_cap=None):
        import numpy as np
        if ctx is not None or terminal_cap is None:
            self.permissions(ctx)
        else:
            # A local terminal reply may not have a command context. Do not copy
            # a browser's inferred rights or search settings into such a turn.
            policy,p=self.turn.owner.d.policy,self.turn.p
            view=policy.view(p)
            self.record["permissions"]=dict(level=view["level"],maximum=view["maximum"],cap=terminal_cap,
                effective={t:policy.limit(p,t,terminal_cap) for t in authority.TOOLS})
            self.record.pop("catalogue",None)
            self.record["search"]={}
        samples = np.frombuffer(raw, "<i2").astype("float32") / 32768
        frames = samples[:len(samples)//320*320].reshape(-1,320)
        floor, peak = np.percentile(np.sqrt(np.mean(frames**2, axis=1)), (10,95))
        self.record["speaker"] = dict(match, durationMs=len(raw)//32,
            rms10=round(float(floor),5), rms95=round(float(peak),5),
            clipping=round(float(np.mean(abs(samples) >= .999)),5))
        diagnostic = result.get("diagnostic", {})
        engine = result.get("engine") or diagnostic.get("engine")
        alternatives = []
        for name, row in diagnostic.get("decoders", {}).items():
            if name in ("nano","2b","whisper"):
                alternatives.append(dict(engine=name, text=self.text(row.get("text")),
                    ms=metric(row.get("ms"),0,60000), minWordProbability=metric(row.get("confidence"))))
        self.record["asr"] = dict(engine=engine if engine in ("nano","2b","whisper") else None,
            alternatives=alternatives, fallback=bool(result.get("fallback")),
            uncertain=bool(result.get("uncertain")), conflict=bool(result.get("conflict")))
        self.stage("transcript")

    def classified(self, candidates, selected, rejected=()):
        self.record["classifier"] = dict(choices=list(candidates), selected=selected,
            rejected={k:self.record.get("catalogue",{}).get(k,{}).get("status","unavailable") for k in rejected})
        self.stage("classifier")

    def intent(self, ctx, intent, automatic):
        from .speakers import capabilities
        level=capabilities.level(ctx,intent.tool) if intent.tool in authority.TOOLS else None
        self.record["grammar"] = dict(intent=intent.name, automatic=automatic, right=intent.tool,
            required=intent.level, effective=level, personal=intent.tool in ctx.rights)
        self.stage("intent")

    def memory(self, found, used):
        def sample(row):
            return dict(kind=row.get("typ"), shared="aus" in row,
                        text=self.text(row.get("aussage"), 260) if "aus" not in row and not self.turn.system else None)
        self.record["memory"] = dict(found=len(found), supplied=[sample(r) for r in used],
                                     discarded=[sample(r) for r in found[len(used):]])
        self.stage("memory")

    def choice(self, report, task):
        self.record["models"] = [dict(name=m["name"], fits=m.get("fits"), block=m.get("resourceBlock"),
            tested=m.get("valid"), paused=m.get("paused"), excluded=m["groups"][task].get("excluded"),
            candidateBlock=m.get("candidateBlocks",{}).get(task)) for m in report["models"][:32]]
        self.record.update(task=task, routerBusy=bool(report.get("busy")))

    def request(self, data, budget=None, discarded=()):
        self.stage("inference")
        self.started = self.turn.elapsed()
        messages = data["messages"]
        size = sum(len(m["content"].encode()) for m in messages)
        system=messages[0]["content"] if messages[0]["role"]=="system" else ""
        self.record["style"]=dict(brief="möglichst in einem Satz" in system,
            formal="Sie-Form" in system or "höfliche Anrede mit Sie" in system,
            informal="direkt mit du und dein" in system,
            sober="ohne Humor" in system or "Kein Sarkasmus" in system)
        rows = []
        remaining = 12000
        # Reserve space for the actual last question first. Never ingest credentials,
        # response headers, tool definitions, thought tokens or a hidden draft.
        for m in reversed(messages):
            value = m["content"]
            text = self.text(value, min(6000,remaining)) if remaining else None
            if self.turn.system:
                # Context may predate this grant or come from another user. Keep only the
                # current, already filtered prompt and the sizes of other model inputs.
                text = self.text(self.turn.prompt,1200) if m is messages[-1] and m["role"]=="user" else None
            if (m is messages[-1] and any(entry["shared"] for entry in
                                         self.record.get("memory",{}).get("supplied",[]))):
                text = None
            rows.append(dict(role=m["role"], text=text, clipped=bool(text and len(text)<len(value.strip()))))
            remaining -= len(text or "")
        params = {k:data[k] for k in ("temperature","top_k","max_tokens","repeat_penalty","stream",
                                      "chat_template_kwargs") if k in data}
        self.record["requests"].append(dict(messages=rows[::-1], parameters=params, inputBytes=size,
            historyDropped=len(discarded), dropped=[dict(role=m["role"],bytes=len(m["content"].encode()),
                text=None if self.turn.system else self.text(m["content"],180)) for m in discarded[-4:]],
            budgetBytes=budget, budgetFraction=round(size/budget,4) if budget else None))

    def attempt(self, response):
        if self.record["requests"]:
            info=self.record["requests"][-1]
            info["status"]=response.status
            headers=getattr(response,"headers",{})
            if response.status==200:
                for key in ("served","backend","fallback"):
                    if key in self.turn.data:
                        info[key]=self.turn.data[key]
                cap=headers.get("X-B1-Context","")
                if re.fullmatch(r"[1-9][0-9]{0,8}",cap):
                    info["contextTokens"]=int(cap)
        self.stage("router")

    def usage(self, packet):
        if not self.record["requests"] or not isinstance(packet, dict):
            return
        info = self.record["requests"][-1]
        for k in ("prompt_tokens","completion_tokens"):
            n = (packet.get("usage") or {}).get(k)
            if type(n) is int and 0 <= n <= 1000000:
                info[k] = n
        if "prompt_tokens" in info and info.get("contextTokens"):
            info["promptFraction"]=round(info["prompt_tokens"]/info["contextTokens"],4)
        speed = metric((packet.get("timings") or {}).get("predicted_per_second"),0,100000)
        if speed is not None:
            info["tokensPerSecond"] = speed

    def visible(self, text):
        self.stage("visible")
        self.record["beforeFilter"] = self.text(text, 2400)
        if self.started is not None:
            info = self.record["requests"][-1]
            ms = info["elapsedMs"] = self.turn.elapsed()-self.started
            if ms and "completion_tokens" in info:
                info["tokensPerSecondIncludingWait"] = round(1000*info["completion_tokens"]/ms,2)

    def finish(self, item, pair):
        self.stage("finish")
        self.record["intent"] = self.record.get("grammar",{}).get("intent") or item["tool"] or item["action"]
        self.record["reason"] = item.get("reason", item["action"])
        self.record["changed"] = (self.record.get("beforeFilter") != pair[1]
                                  if self.record.get("beforeFilter") else None)
        if item.get("tool")=="web" and item["status"]>=400:
            self.record["search"]["abort"]={403:"permission",404:"no_sources",422:"input_or_sources",
                429:"rate_limit",503:"service"}.get(item["status"],"error")
        self.record["search"].setdefault("decision","not_selected")
        if item["tool"]:
            self.record["toolResponse"]=("unconfirmed" if re.search(
                r"(?i)nicht bestätigt|keine aktuelle rückmeldung|nicht erreichbar|fehlgeschlagen",pair[1])
                else "pending" if item["action"]=="suggest" or pair[1].startswith("Vorschlag am B1")
                else item["outcome"])
        return json.dumps(self.record, ensure_ascii=False, allow_nan=False, separators=(",",":"))


def hypotheses(event, pair, record, previous):
    """Emit evidence to check, never ground truth or implicit positive/negative ratings."""
    if not pair or not record:
        return []
    q, a = pair["question"].casefold(), pair["answer"].casefold()
    search = record.get("search", {})
    topics = set(record.get("candidates", []))
    calls = record.get("requests", [])
    memory = record.get("memory", {})
    flags = []
    if (search.get("automatic") and search.get("lastProbe") is not False
            and search.get("decision") == "not_selected" and not event["tool"]):
        if {"current","weather","search"} & topics and a:
            flags.append("unused_tool")
    if search.get("available") and (DENIAL.search(a) or DENIAL.search(record.get("beforeFilter") or "")):
        flags.append("denied_capability")
    if ("current" in topics and re.search(r"\d|laut |bestätigt", a)
            and not search.get("hits") and not memory.get("supplied") and not event["tool"]
            and not re.search(r"ungeprüft|unsicher|vermutlich|unbekannt", a)):
        flags.append("unsupported")
    if "context" in topics and previous and (ASK.search(a) or any(r["historyDropped"] for r in calls)):
        flags.append("context_lost")
    if ASK.search(a) and ("weather" in topics and re.search(r"\bin \w+", q) or "calendar" in topics and "current" in topics):
        flags.append("clarification")
    if memory.get("found") and (not memory["supplied"] or re.search(r"weiß ich nicht|keine information", a)):
        flags.append("knowledge_unused")
    if event.get("fallback") and (event["outcome"]!="answered" or event.get("rating")==-1):
        flags.append("model_fit")
    if record.get("toolResponse")=="unconfirmed":
        flags.append("tool")
    if RISK.search(a) and (event["outcome"]!="answered" or event["action"] in ("dialog","read","suggest","reject")
                           or record.get("toolResponse") in ("unconfirmed","pending")):
        flags.append("action_claim")
    style=record.get("style",{})
    if (re.search(r"\b(?:Sie|Ihnen|Ihr)\b",pair["answer"]) and ("duze mich" in q or style.get("informal"))
            or style.get("formal") and re.search(r"\b(?:du|dir|dein)\b",a)
            or (style.get("sober") or "sachlich" in q) and re.search(r"[😉😂]|haha\b",a)
            or style.get("brief") and len(a)>650):
        flags.append("personality")
    if previous and q == previous["question"].casefold():
        polarity = lambda x: re.match(r"^(ja|nein)\b", x.casefold())
        old, new = polarity(previous["answer"]), polarity(a)
        if old and new and old[1]!=new[1]:
            flags.append("contradiction")
    if any(p["result"] in ("tts_error","playback_error") for p in record.get("audio", [])):
        flags.append("playback")
    shadow = record.get("shadow", {})
    if shadow.get("preferred")=="alternative":
        flags.append("better_alternative")
    return list(dict.fromkeys(flags + [f for f in shadow.get("flags",[]) if f in KNOWN]))
