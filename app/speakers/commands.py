"""Small German command grammar. No generated text ever goes through the command parser."""

import json
import re
import time
from dataclasses import dataclass

import aiohttp

from .. import character, connections, dialogue, pixels, model_control, model_profile, model_trials
from ..cameras import speech
from ..initiative import WHY
from ..inventory import commands as stock
from ..assistance import knowledge as relations
from ..delegation import voice as work_voice
from .quality import WHY as DIAGNOSIS
from . import capabilities, dialog, self_help, voice_settings, preferences, recovery, rooms, routing, semantic, targets, websearch
from .model import ShortSpeech
from .. import public_lookup
from ..protected_text import CREDENTIAL, spoken_secret
from .profiles import normal
from . import direct

MINUTES = dict(
    zip(
        "eine einen zwei drei vier fünf sechs sieben acht neun zehn elf zwölf fünfzehn zwanzig dreißig".split(),
        [1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 15, 20, 30],
        strict=True,
    )
)
MOVES = {"links": "left", "rechts": "right", "oben": "up", "unten": "down", "heran": "in", "zurück": "out"}
UNSAFE = re.compile(
    r"\b(?:lösche\w*|entferne\w*|sende\w*|öffne\w*|entsperr\w*|starte\w*|schalte\w*|"
    r"installier\w*|überweis\w*|kaufe?\b|führe|beende|freigeben|bestätig\w*|passwort|"
    r"anmeldecode|alarm\w*|schloss|sudo|terminal|kamera|timer|aufgaben?|termine?|kalender|projektwissen|licht)\b"
)


# A declarative change in a departure time is not an imperative to start something.
# Check every subsequent word for the same disallowed operations as before.
SHIFTED_START = re.compile(
    r"(?:er|sie|es|der zug|die bahn|der bus|der flug|das flugzeug) startet "
    r"(?:(?:doch|nur|erst|um) ){0,2}(?:[0-9]{1,3}|" + "|".join(MINUTES) + r") "
    r"(?:sekunden?|minuten?|stunden?) (?:später|früher)\b"
)


class SourceUnavailable(ValueError):
    """Only fixed, local permission hints may be returned to a verified client."""


class WithheldAnswer(dialogue.NoFinalAnswer):
    """No rejected text, identity or filter details may reach the caller."""


class Incomplete(dialogue.NoFinalAnswer):
    """Local generation ran out of text. A rejected payload never enters this path."""


class UnclearFollowUp(ShortSpeech):
    """The short proof matched but the words do not identify a permitted follow-up."""


@dataclass(frozen=True)
class Intent:
    name: str
    level: int
    tool: str
    arg: str = ""
    value: str = ""


PAGES={"sprachmodus":"voice","arbeitsmodus":"sources","werkstatt":"partner","projektzwilling":"partner","kontrollzentrum":"controlCenter",
       "abläufe":"flows","mein tag":"personal","sehen":"eyes","räume":"rooms","diagnose":"partner",
       "anwendungen":"apps","wissen":"sources","system":"power","aufträge":"tasks"}

def parse(text, previous=""):
    from ..wled.voice import normalize_percent
    from ..cinema.voice import seek_phrase
    text=normalize_percent(text)
    if (
        not isinstance(text, str)
        or not text.isprintable()
        or not 1 <= len(text) <= 500
        or text.lstrip().startswith("/")
        or CREDENTIAL.search(text)
    ):
        raise ValueError()
    protected = pixels.SECRET.search(text) and not seek_phrase(text)
    if protected:
        item = stock.parse(text)
        if item and item[:2] == ("inventory", "lookup") and not spoken_secret(text, part=item[2]):
            return Intent("inventory", 3, "inventory", "lookup", item[2])
        if spoken_secret(text):
            raise ValueError()
    intent = _parse(text, previous)
    if protected and intent.name != "dialog":
        raise ValueError()
    return intent


def _parse(text, previous):
    from ..wled.voice import parse as light_intent
    from ..discovery.voice import parse as directory_intent
    from ..cinema.voice import parse as media_intent
    from ..shelly.voice import parse as shelly_intent
    from ..tuya.voice import parse as tuya_intent
    from ..nodes.infrared import parse as ir_intent
    if ir:=ir_intent(text):return Intent("nodes",3,"nodes","infrared",ir)
    if switch:=tuya_intent(text):return Intent("tuya",3,"home",*switch)
    if switch:=shelly_intent(text):return Intent("shelly",3,"home",*switch)
    if media:=media_intent(text):return Intent("cinema",3,"cinema",*media)
    if operation:=directory_intent(text):
        return Intent("nodes",3,"nodes","directory",operation)
    if output := re.fullmatch(
            r"(?:bitte )?setze (led|lüfter|signal) an ([\wäöüß -]{1,40}) auf (\d{1,3}) ?(?:%|prozent) für (\d{2,3}) sekunden[.!]?",
            text.casefold()):
        return Intent("nodes",3,"nodes","output",json.dumps(output.groups()))
    if light:=light_intent(text):
        return Intent("wled",2,"wled",*light)
    clean = text.strip().rstrip(".?!")
    simple = re.sub(r"^bitte +", "", clean.casefold().replace(",", "").strip())
    phrase = normal(simple)
    from ..standing.grammar import natural
    if op:=natural(clean):
        return Intent("mission",3,"delegation",op,clean if op=="standing" else "")
    if phrase in {"prüfe meine werkzeuge","welche werkzeuge sind erreichbar","werkzeugstatus","werkzeugkatalog"}:
        return Intent("capabilities",1,"speakers","catalogue")
    if query:=relations.QUERY.fullmatch(phrase):
        return Intent("partner",3,"partner","knowledge",query[1])
    if phrase in DIAGNOSIS:
        return Intent("capabilities",1,"speakers","diagnosis")
    if count := dialog.count_query(text):
        return Intent(count[0],3,count[0],count[1])
    if (local := stock.parse(text)) and not (
        local[1] == "lookup" and phrase.startswith(("wo ist mein", "wo liegt mein")) and rooms.parse(simple)
    ):
        name, op, arg = local
        return Intent(name, 4 if name == "booking" else 3, "inventory", op, arg)
    if preference := preferences.parse(phrase):
        return Intent("preference", 2 if preference == "undo" else 3, "memory", preference)
    if previous == "web" and phrase in websearch.SOURCES:
        return Intent("web", 3, "research", "", "sources")
    if capabilities.question(phrase):
        return Intent("capabilities", 1, "speakers")
    if phrase in dialog.TAKE | dialog.RESUME:
        return Intent("handoff", 3, "memory", "take" if phrase in dialog.TAKE else "resume")
    if previous in ("dialog","web") and phrase in dialog.STOP:
        return Intent("pause", 1, "speakers")
    if previous == "dialog" and phrase in dialog.BRIEF | dialog.REPEAT:
        return Intent("dialog", 1, "speakers", text)
    if previous == "web" and (follow := websearch.follow_up(simple)):
        return Intent("web", 3, "research", "", follow)
    query = websearch.term(clean)
    if query == "":
        return Intent("capabilities", 1, "speakers", "missingSearch")
    if query:
        return Intent("web", 3, "research", query)
    from ..valetudo.voice import parse as vacuum_intent
    vacuum=vacuum_intent(simple)
    if vacuum:return Intent("vacuum",3,"vacuum",*vacuum)
    from ..world.model import intent as world_intent
    world=world_intent(simple)
    if world and (world[0]!="where" or "hingelegt" in simple or "abgelegt" in simple):
        return Intent("world",3,"world",*world)
    node=re.fullmatch(r"(raumstatus|ich bin im|gerätestopp) ([\w ]{1,44})",normal(simple))
    if node:return Intent("nodes",3,"nodes",node[1],node[2])
    if normal(simple) == "zurück zum sprachmodus":
        return Intent("nav", 3, "partner", "voice")
    nav=re.fullmatch(r"(?:zeige|zeig|öffne) (?:mir )?(?:(?:die|den|das) )?(.+)",normal(simple))
    if nav and (match := re.fullmatch(r"massvergleich(?: für (.+))?", nav[1])):
        return Intent("nav", 3, "partner", "dimensions", match[1] or "")
    if nav and nav[1] in PAGES:return Intent("nav",3,"partner",PAGES[nav[1]])
    delegation=work_voice.parse(normal(simple))
    if delegation:
        return Intent("mission",3,"delegation",*delegation)
    if normal(simple) in WHY:
        return Intent("why",3,"initiative")
    if speech.reply(simple, []):
        return Intent("info", 1, "speakers", simple)
    scene = rooms.parse(simple)
    if scene:
        action, details = scene
        if action in ("defer", "mark") and UNSAFE.search(simple):
            raise ValueError()
        return Intent("scene", 3, "cameras", action, details)
    reading = dialog.query(simple, previous)
    if reading:
        tool, arg = reading
        if tool == "clear":
            return Intent("clear", 1, "speakers")
        return Intent(tool, 3, tool, arg)
    m = re.fullmatch(
        r"(?:(?:stelle?|setze?|starte?) (?:einen? |den )?)?timer (?:auf |für )?(\w+) minuten?", simple
    )
    if m:
        minutes = MINUTES.get(m[1], int(m[1]) if m[1].isdecimal() else 0)
        if 1 <= minutes <= 120:
            return Intent("timer", 2, "rules", str(minutes))
        raise ValueError()
    m = re.fullmatch(r"(?:neue aufgabe|aufgabe|erinnere mich an)\s*[:,]?\s+(.{2,160})", clean, re.I)
    if m:
        return Intent("card", 3, "tasks", m[1].strip())
    m = re.fullmatch(
        r"(?:schalte |mach(?:e)? )?(?:das )?licht (?:im |in der )?([\wäöü -]{1,60}) (an|ein|aus)", simple
    )
    if m:
        return Intent("light", 4, "home", normal(m[1]), "off" if m[2] == "aus" else "on")
    m = re.fullmatch(
        r"(?:schwenke (?:die )?)?kamera (?:nach )?(links|rechts|oben|unten|heran|zurück|stopp?)", simple
    )
    if m:
        return Intent("ptz", 4, "cameras", MOVES.get(m[1], "stop"))
    if UNSAFE.search(simple):
        correction = dialog.CORRECT.match(simple)
        shift = correction and SHIFTED_START.match(simple, correction.end())
        if not shift or not dialog.CORRECT.match(text) or UNSAFE.search(simple, shift.end()):
            raise ValueError()
    return Intent("dialog", 1, "speakers", text)


def analysis_allowed(front, ctx):
    """The personal grant covers local answers only. It never grants a tool."""
    return (ctx and not front.remote and not ctx.short and not ctx.overlap and "deep" in ctx.rights
            and front.desk.policy.limit(ctx.project, "plan", ctx.cap) >= 2
            and front.desk.policy.limit(ctx.project, "speakers", ctx.cap) >= 2)


def quality_allowed(front, ctx):
    return (analysis_allowed(front, ctx)
            and not ctx.hub.quality.slow(ctx.project, "deep")
            and front.governor.view()["gpu"].get("mode") not in {"idle","loading","waiting","draining","stopped"})


async def detailed(front, ctx, text):
    """Only ready local inference, subject to both voice and planner policy."""
    if (not analysis_allowed(front,ctx)
            or not (dialogue.COMPLEX.search(text) or len(text.split()) >= 28 or
                    re.search(r"(?i)\b(?:vor-? und nachteile|schritt für schritt|begründe|ausführlich)\b", text))):
        return False
    load = front.governor.view()
    if (load.get("constrained", load["analysis"] <= 16000) or load["gpu"].get("mode") in {"loading","draining","idle","stopped"}
            or ctx.hub.quality.slow(ctx.project, "deep")):
        return False
    try:
        return bool((await front.state()).get("quality")) and not getattr(front.governor,"prefer_fast_voice",False)
    except (OSError, aiohttp.ClientError, TimeoutError):
        return False


async def conversation(front, text, history=(), style="", *, ctx=None, question=None):
    """Local, tool-free inference. An unavailable quality model can fall back once."""
    from ..web import ROUTER

    if getattr(front, "remote", False):
        raise ValueError()
    trace=getattr(ctx,"dialog_trace",None)
    long_answer = await detailed(front, ctx, text)
    deep = long_answer
    selected=None
    if (ctx and not ctx.short and not ctx.overlap and hasattr(front.desk,"db")
            and front.desk.policy.limit(ctx.project,"speakers",ctx.cap)>=2):
        permit=quality_allowed(front,ctx)
        # Report availability at selection, not the later GPU state at playback.
        ctx.analysis_idle = bool(not permit and analysis_allowed(front, ctx)
                                 and front.governor.view()["gpu"].get("mode") == "idle")
        task="logic" if deep or model_control.NUMERIC.search(text) else "voice"
        selected=await model_control.select(front.desk,ctx.project,task,cap=ctx.cap,allow_quality=permit,
                confirmed=deep and not front.governor.view()["gpu"].get("mode"),
                **({"trace":trace} if trace else {}))
        deep=selected.level>=2 and selected.name=="analysis"
    if ctx:
        ctx.check()
    prompt = "Du bist JARVIS. Antworte auf Deutsch in ein bis drei kurzen Sätzen."
    if hasattr(front, "character"):
        prompt = front.character.introduction()
    prompt += " " + dialogue.DIRECT_REPLY
    prompt += " " + model_trials.task_prompt(selected.task if selected else "voice")
    if ctx and getattr(ctx,"person",None) and hasattr(ctx.hub,"optimizer"):
        refinement=dialog.REFINE.get(normal(question or text),"") if history else ""
        ctx.feedback_kind="correct" if ctx.edit=="correct" else refinement
        observed=ctx.hub.optimizer.learned(ctx)
        if refinement:
            prompt+=" "+dialog.GUIDANCE[refinement]
        elif observed and not long_answer and not character.SERIOUS.search(text):
            habit=observed.preference()
            if habit and not preferences.values(ctx):
                prompt+=" "+dialog.GUIDANCE[habit]
            if observed.slow() and not habit and not preferences.values(ctx):
                prompt+=" Antworte zuerst mit dem Ergebnis in einem kurzen Satz. Bewahre wichtige Einschränkungen."
    if style:
        prompt += " " + style
    if hasattr(front, "character") and not front.remote:
        expressive = bool(ctx and "expression" in ctx.rights and
                          front.desk.policy.limit(ctx.project, "speakers",ctx.cap) >= 2)
        prefs = preferences.replies(ctx) if ctx else []
        prompt += " " + front.character.style(text, (row["content"] for row in history[-4:]),
                                              expressive=expressive, sober=bool({"sachliche antworten","ruhe beim arbeiten"}.intersection(prefs)),
                                              address_rule=next((preferences.OPTIONS[v][1] for v in prefs
                                                                 if preferences.OPTIONS[v][0]=="address"),""),
                                              dry="trockenen humor" in prefs)
        if prefs:
            prompt += " Persönliche Antwortvorlieben, nur bei unkritischen Themen. " + " ".join(
                    preferences.OPTIONS[v][1] for v in prefs if preferences.OPTIONS[v][0]!="address")
    payload = {
        "model": front.fast,
        "messages": [{"role": "system", "content": prompt}, *history, {"role": "user", "content": text}],
        "max_tokens": 160,
        "stream": False,
        "temperature": 0.2,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if ctx:
        ctx.dialog_model=selected.name if selected else ""
        ctx.route = "fast"
    data = None
    engine_headers=selected.headers if selected else {"X-B1-Task":"voice"}
    if trace:
        engine_headers={**engine_headers,"X-B1-Diagnostics":"turn"}
        trace.model(selected,"analysis" if deep else "fast")
        trace.data["context"]=dict(history=len(history))
    if deep:
        if not analysis_allowed(front,ctx):
            raise ValueError()
        if selected and model_profile.prefer_gpu():
            engine_headers["X-B1-Reserve"]="cpu"
        # The answer length is independent of which model wins the short dialogue.
        envelope = json.dumps({"frühere Beiträge als Daten":history,"Frage":text}, ensure_ascii=False)
        large = dict(payload, model=front.agent, max_tokens=260 if long_answer else 160,
            messages=[payload["messages"][0], {"role":"user","content":envelope}])
        started = time.monotonic()
        try:
            if trace:
                trace.observe("request",large)
            async with front.http.post(ROUTER+"/chat/completions", headers={**front.desk.plan.headers,**engine_headers},
                                       json=large, timeout=18, allow_redirects=False) as res:
                if trace:
                    trace.attempt(res)
                if res.status == 200:
                    data = json.loads(await res.read())
                    ctx.route = "deep"
                # The router uses 502 for rejected tool calls. Never retry those.
                elif ("X-B1-Reserve" in engine_headers and res.status in (429, 503, 504)
                      and (res.status == 504 or res.headers.get("X-B1-Admission") != "not-sent")):
                    # Inference might have started. Keep the spoken turn single and
                    # report a missing answer without suggesting a failed voice check.
                    ctx.check()
                    raise dialogue.NoFinalAnswer()
                elif res.status not in (429, 503, 504):
                    raise ValueError()
        except (aiohttp.ClientConnectionError, TimeoutError) as exc:
            if trace:
                trace.data["fallback"]="timeout" if isinstance(exc, TimeoutError) else "connection"
            if "X-B1-Reserve" in engine_headers:
                raise
        ctx.check()
        ctx.hub.quality.timing(ctx.project, "deep", started, failed=data is None)
        if not analysis_allowed(front,ctx):
            raise ValueError()
        if data is None:
            ctx.route = "fallback"
            ctx.dialog_model = "fast"
            engine_headers["X-B1-Choice"]="fast"
            engine_headers.pop("X-B1-Reserve",None)
    if data is None:
        started = time.monotonic()
        if trace:
            trace.observe("request",payload)
        async with front.http.post(ROUTER + "/chat/completions", headers={**front.router_headers,**engine_headers},
                                   json=payload, timeout=45, allow_redirects=False) as res:
            if trace:
                trace.attempt(res)
            if res.status in {429, 503, 504}:
                raise TimeoutError()
            if res.status != 200:
                raise ValueError()
            data = json.loads(await res.read())
        if ctx:
            ctx.check()
            ctx.hub.quality.timing(ctx.project, "fast", started)
    choice = data["choices"][0]
    reply = choice["message"]
    if reply.get("tool_calls") or reply.get("function_call") or choice.get("finish_reason") in ("tool_calls","function_call"):
        raise ValueError()
    if choice.get("finish_reason") not in (None, "stop", "length"):
        raise ValueError()
    content = reply.get("content")
    if content is None:
        raise Incomplete()
    if not isinstance(content, str) or re.search(r"(?i)<\s*/?\s*(?:tool_call|tool_response|function)\b", content):
        raise dialogue.NoFinalAnswer()
    clean = dialogue.spoken(content, complete=True)
    if spoken_secret(clean):
        if ctx:
            ctx.check()
        raise WithheldAnswer()
    if trace:
        trace.observe("usage",data)
        trace.observe("visible",dialogue.Visible.complete(content))
    if choice.get("finish_reason") == "length":
        raise Incomplete()
    clean = dialogue.direct_answer(question if question is not None else text, clean)
    if (selected and selected.level==4 and permit and not history and not recovery.unanswered(clean)
            and front.desk.policy.limit(ctx.project,"speakers",ctx.cap)==4):
        def guard():
            ctx.check()
            front.desk.policy.require(ctx.project,"speakers",4,ctx.cap)
            if model_control.settings(front.desk,ctx.project,ctx.cap)["effective"]<4:
                raise ValueError()
        clean=await model_control.check(front.desk,ctx.project,selected,text,clean,guard)
        guard()
    out = clean[:380].rstrip()
    if ctx and len(clean) > 380:
        ends = list(re.finditer(r"[.!?](?=\s)", clean[:381]))
        out = out[:ends[-1].end()] if ends else out[:379].rsplit(" ", 1)[0].rstrip() + "…"
    if not out:
        raise Incomplete()
    if ctx and len(clean)>8192:
        raise Incomplete()
    if ctx and len(clean)>len(out):
        ctx.display=(out,clean)
    return out


async def prepare(hub, ctx, intent):
    """Use the existing project dispatcher, keeping the pending operation private to this voice request."""
    p = ctx.project
    permit = None
    if intent.name == "card":
        data = dict(kind="card", item=dict(kind="task", title=intent.arg))
    elif intent.name == "light":
        opts = await connections.call(p, "options")
        ctx.check()
        matches = [
            e
            for e in opts["entities"]
            if e.startswith("light.") and normal(e[6:].replace("_", " ")) == intent.arg
        ]
        if len(matches) != 1:
            raise ValueError()
        (row,) = [r for r in await connections.call(p, "controls") if r["id"] == matches[0]]
        permit = hub.front.desk.rights.command(ctx, "ha", row, ctx.check)
        data = dict(kind="light", entity=matches[0], state=intent.value)
    else:
        raise ValueError()
    draft = dict(project=p)
    result = await hub.front.desk.ops.request(p, draft, {**data, "cap": ctx.cap}, permit=permit)
    ctx.check()
    if len(hub.pending) >= 6:
        raise ValueError()
    # Both tasks and light changes require the login code at commit time.
    draft["deskPending"][4]["sensitive"] = True
    hub.pending[result["token"]] = (ctx, draft, result["preview"], time.monotonic() + 60)
    return "Vorschlag am B1 prüfen und dort innerhalb einer Minute bestätigen."


async def research_answer(hub, ctx, intent, auto):
    """Single authority boundary for explicit requests, follow-ups and recovery."""
    policy = hub.front.desk.policy
    short = ctx.short
    epoch = hub.sound.epoch
    synthesis = "summary" in ctx.rights and capabilities.level(ctx, "plan") >= 3
    def check():
        ctx.check()
        if ctx.source.startswith("term/"):
            capabilities.enforce(ctx)
            hub.front.desk.world.require(ctx.project, 3, "speakers", "terminals", "research")
        policy.require(ctx.project, "research", 3, ctx.cap)
        if synthesis:
            policy.require(ctx.project, "plan", 3, ctx.cap)
        if hub.front.research_enabled and (why := capabilities.reason(ctx, auto)):
            raise SourceUnavailable(why)
        if ("research" not in ctx.rights or hub.sound.epoch != epoch or hub.sound.muted()
                or ctx.cap < 3 or not ctx.ident):
            raise ValueError()
    if intent.arg:
        public_lookup.term(intent.arg,ctx.project)
        if (hub.front.research_enabled and not hub.front.remote and
                websearch.doubtful_topic(intent.arg)):
            check()
            ctx.report = None
            return websearch.HEARING
    started = time.monotonic()
    trace=getattr(ctx,"dialog_trace",None)
    if trace:
        trace.observe("search","automatic" if auto else "explicit",intent.arg)
    reply, ctx.report = await websearch.answer(
        hub.front, intent.arg, check, ctx.report, intent.value, synthesis=synthesis,
        refine=not getattr(ctx,"classified_report",False) and public_lookup.voice_auto(ctx) and hub.dialog.allowed(ctx),
        full=not short and not ctx.overlap, automatic=auto)
    check()
    if trace:
        trace.observe("search",("automatic" if auto else "explicit") if ctx.report else "no_evidence",
                      intent.arg,ctx.report)
    if intent.arg and hub.front.research_enabled:
        hub.quality.timing(ctx.project, "search", started, failed=not ctx.report)
        hub.quality.web(ctx.project, bool(ctx.report))
    ctx.route = "follow" if intent.value else "auto" if auto else "web"
    return reply


async def free_answer(hub, ctx, text, question, history, style):
    # question is always the original speech transcript. text may contain local data.
    hub.dialog.begin_answer(ctx)
    epoch = hub.sound.epoch
    failure = "Lokal habe ich keine belastbare Antwort gefunden."
    try:
        reply = await conversation(hub.front, text, history, style, ctx=ctx, question=question)
    except Incomplete:
        if not recovery.eligible(ctx, question):
            raise
        failure = "Lokal blieb die Antwort unvollständig."
    except (TimeoutError, aiohttp.ClientConnectionError):
        failure = "Das lokale Modell antwortet gerade nicht."
    else:
        if recovery.denial(reply):
            if not recovery.public_question(question, ctx.project):
                ctx.intent = Intent("capabilities", 1, "speakers")
                return (failure + " " + capabilities.status(ctx))[:380].rstrip()
        elif not recovery.unanswered(reply):
            return reply
    ctx.check()
    if epoch != hub.sound.epoch or hub.sound.muted():
        raise ValueError()
    term = recovery.eligible(ctx, question)
    if not term:
        ctx.intent = Intent("capabilities",1,"speakers")
        return recovery.explain(ctx, question, failure)
    ctx.intent = Intent("web",3,"research",term)
    ctx.report = None
    ctx.check()
    response = await research_answer(hub, ctx, ctx.intent, True)
    return response if ctx.report else (failure + " " + response)[:380].rstrip()


async def situational_reply(ctx,text,shared):
    from . import privacy
    sites=getattr(getattr(ctx.hub.front,"desk",None),"locations",None)
    if not sites:
        return
    if shared or getattr(ctx,"booking",None) or ctx.short or ctx.overlap:
        return location_reply(ctx,text,shared)
    sound=getattr(ctx.hub,"sound",None)
    if sound is None:
        return
    epoch=sound.epoch
    selection=await sites.resolve(ctx.project,text,ctx.reference,ctx)
    if selection[1] and (privacy.shared_room(ctx) or ctx.hub.sound.epoch!=epoch or ctx.hub.sound.muted()):
        raise ValueError()
    if isinstance(selection[1],targets.Target):
        choice=selection[1]
        notice=offer_target(ctx,choice)
        if notice:
            return notice
        selection=(selection[0],choice.name)
    return location_reply(ctx,text,shared,selection)


def location_reply(ctx,text,shared,selection=None):
    from ..places.queries import LOCAL
    sites=getattr(getattr(ctx.hub.front,"desk",None),"locations",None)
    if not sites:
        return
    slot,kind=selection or sites.select(ctx.project,text,ctx.source)
    if not kind:
        return
    if shared or getattr(ctx,"short",False) or ctx.overlap or getattr(ctx,"booking",None):
        raise ValueError()
    ctx.intent=Intent("location",3,"location",kind,"local" if kind in LOCAL else "online")
    capabilities.enforce(ctx)
    ctx.check()
    ref=getattr(ctx,"reference",None)
    reply=sites.answer(ctx.project,slot,kind,text,ctx=ctx,ref=ref)
    ctx.check()
    if "context" in ctx.rights:
        routing.remember(ctx,sites.reference(ctx.project,slot,kind,text,ref))
    if slot=="home" and ctx.source.startswith("term/") and kind!="private":
        reply="Am Hauptstandort · "+reply
    return reply[:380].rstrip()


def offer_target(ctx, choice):
    # A proposal is not evidence that the speaker meant a different target.
    ctx.read_options=()
    ctx.intent=Intent("capabilities",1,"speakers")
    ctx.dialog_target=("suggest",choice.name)
    return targets.offer(ctx.hub.front.desk,ctx.project,choice,ctx=ctx)


async def voice_confirmation(ctx,text,previous):
    response=targets.response(text,previous)
    if response is None:
        return None
    ctx.intent=Intent("capabilities",1,"speakers")
    ctx.dialog_target=("reject","")
    if response==targets.CANCELLED:
        return targets.CANCELLED
    choice=await targets.approved(ctx.hub.front.desk,ctx.project,response,ctx)
    ctx.dialog_target=("confirm",choice.name)
    if not choice.site:
        ctx.read_options=(choice.name,)
    return choice


async def help_reply(hub, ctx, text, request, shared):
    ctx.intent = Intent("capabilities", 1, "speakers", "self")
    ctx.check()
    if ctx.short:
        raise UnclearFollowUp()
    if ctx.overlap or shared or getattr(ctx, "unsafe_transcript", False):
        return "Bitte stelle die Frage noch einmal einzeln. Nichts geändert."
    session = hub.front.sessions.get(ctx.sid)
    local = (ctx.source == "browser" and session and not session["private"]
             and session["project"] == ctx.project and not hub.front.remote
             and hub.front.session_valid(session))
    reference = routing.begin(ctx, text)
    follow = request.kind == "follow"
    if follow:
        request = self_help.follow(reference)
    fresh = not ctx.previous or (follow and ctx.previous == "capabilities")
    if not local and fresh and not ctx.booking and (ctx.source == "device" or ctx.stream) and (
            request.kind == "personal" or request.kind in ("change", "confirm", "invalid")):
        return voice_settings.handle(ctx, None, request)
    if request.kind != "ask" and (not local or not fresh or ctx.booking):
        return "Bitte als neue Anfrage mit geprüfter Stimme im lokalen B1-Browser stellen. Nichts geändert."
    if request.kind not in {"ask", "show"}:
        return voice_settings.handle(ctx, session, request)
    if local and fresh and not ctx.booking and not follow:
        # A named view or explanation, never a setting chosen by a model.
        direct.bind(ctx, ctx.intent)
    privileged = capabilities.can_navigate(ctx)
    if request.kind == "show":
        if not follow and capabilities.can_view(ctx, request.topic):
            ctx.intent = Intent("nav", 3, "speakers", "settingsView", request.topic)
            ctx.check()
            answer, ctx.setting = self_help.navigation(hub.front, session, request.topic)
            return answer
        if not privileged:
            view_only = not follow and request.topic in capabilities.VIEW_TOPICS
            reason = capabilities.voice_limit_hint(ctx, "partner", view_only=view_only)
            if not reason:
                reason = "Zum Öffnen brauchst du Navigation, Stufe 3 und die aktive Werkstatt."
            return reason + " " + self_help.PATHS[request.topic] + "."
        ctx.intent = Intent("nav", 3, "partner", "settings")
        if not follow:
            direct.bind(ctx, ctx.intent)
        ctx.check()
    allowed = privileged or request.topic in {"rights", "speech", "autonomy", "web", "settings"}
    answer, ctx.setting = await self_help.answer(hub.front, session or {"project":ctx.project}, request,
                                               ctx=ctx, local=allowed)
    ctx.check()
    if request.kind == "ask" and request.topic in self_help.PATHS and allowed:
        routing.remember(ctx, ("help", request.topic))
        if privileged and local:
            ctx.shortcut = dict(topic=request.topic, project=ctx.project)
    if len(answer) > 380:
        brief = answer[:379].rsplit(" ", 1)[0].rstrip() + "…"
        ctx.combined = True
        ctx.display = (brief, answer)
        return brief
    return answer


async def dispatch(hub, ctx, text):
    confirmed=await voice_confirmation(ctx,text,getattr(ctx,"target",None))
    if confirmed:
        if isinstance(confirmed,str):
            return confirmed
        if confirmed.site:
            return location_reply(ctx,confirmed.args[0],False,(confirmed.site[0],confirmed.name))
        intent=Intent(confirmed.name,3,confirmed.name,*confirmed.args)
        return await execute(hub,ctx,intent)

    from ..cinema import onboarding, voice as cinema
    if onboarding.next_turn(hub.front.desk.cinema,ctx,text):
        ctx.intent=Intent("cinema",3,"cinema","setup",text)
        return await cinema.handle(hub,ctx,ctx.intent)
    from ..wled import voice as lights
    from ..discovery import voice as directory
    if answer:=directory.reply(ctx,text):
        return answer
    if answer:=lights.reply(ctx,text):
        ctx.intent=Intent("wled",2,"wled",*answer)
        return await lights.handle(hub,ctx,ctx.intent)
    if ctx.previous in ("directory","wled"):
        # Only the existing emergency command can interrupt a naming prompt.
        # Continue through the normal speaker, role and permission checks.
        if work_voice.COMMANDS.get(normal(text).removeprefix("bitte "))!="panic":
            raise ValueError()
    stream = ctx.stream
    short = getattr(ctx, "short", False)
    from . import privacy
    shared = privacy.shared_room(ctx)
    if getattr(ctx, "pending_setting", None) and normal(text) in {"ja", "nein", "abbrechen", "ok", "mach das"}:
        ctx.intent = Intent("capabilities", 1, "speakers", "self")
        ctx.check()
        return voice_settings.CANCELLED
    # Match an exact configured room before any correction or model inference.
    if (ctx.source=="browser" and not shared and not short and not ctx.overlap
            and not ctx.previous and not ctx.booking and not getattr(ctx,"unsafe_transcript",False)
            and normal(text).startswith(("zeig","öffne","vergrößere","zoom","bitte ","jarvis ","hey jarvis "))):
        from ..apartment import navigation
        page = Intent("nav",3,"partner","apartment")
        direct.bind(ctx, page)
        if (capabilities.can_navigate(ctx) or getattr(ctx, "direct_intent", None) is page) and capabilities.permitted(ctx,"nodes"):
            target=navigation(hub.front.desk,ctx.project,text)
            if target:
                ctx.intent=page
                hub.front.desk.partner.ensure(ctx.project, 2 if direct.allowed(ctx, "partner") else 3,
                                              hub.front.sessions[ctx.sid])
                ctx.check()
                ctx.setting=target
                return "Hier ist der Grundriss."
    # A retraction must survive correction, references and optional semantic routing.
    restriction = dialogue.search_restriction(text)
    if restriction:
        stock_query = stock.parse(text)
        local = (("cinema" in ctx.rights and cinema.parse(text)) or
                 stock_query and stock_query[0] == "inventory" and stock_query[1] not in ("price", "sendPrice"))
        if restriction == dialogue.CANCEL_SEARCH or not local:
            ctx.intent = Intent("capabilities", 1, "speakers", "searchLimit")
            ctx.check()
            return restriction
    # Inspect the original utterance once, before correction, learned rules or inference.
    if request := voice_settings.parse(text) or self_help.parse(text):
        return await help_reply(hub, ctx, text, request, shared)
    if not short and not ctx.overlap:
        text=routing.corrected(text)
    if answer:=privacy.route(ctx,text,shared):
        return answer
    if shared and routing.plan(text):
        raise ValueError()
    ctx.reference = routing.begin(ctx,text)
    if steps:=routing.plan(text):
        return routing.speak_plan(ctx,steps)
    intent = parse(text, ctx.previous)
    # Bind before context, learned rules, targets or inference can replace the
    # command. A replacement gets no new permission, even for the same tool.
    if not shared and not short and not ctx.overlap:
        direct.bind(ctx, intent)
    if intent.name == "dialog" and (dialog.CORRECT.match(text) or pixels.SECRET.search(text)):
        # No classifier, learned tool, old search or location request for a local clarification.
        if short:
            raise UnclearFollowUp()
        if dialog.CORRECT.match(text) and hub.dialog.allowed(ctx) and (shared or not hub.dialog.can_correct(ctx)):
            ctx.check()
            raise dialog.MissingReference()
        return await execute(hub, ctx, intent, text=text, shared=shared)
    refine=intent.name=="dialog" and normal(text) in dialog.REFINE and ctx.previous in ("","dialog")
    if not refine and (reply:=await situational_reply(ctx,text,shared)):
        return reply
    if not short and not ctx.overlap and not refine:
        step = routing.follow(text,ctx.reference)
        if step:
            intent = step
            # Only a new full voice proof can page the same list or choose
            # among the already offered stock matches. No inherited grant.
            if not shared and (
                ctx.reference[0] == "read" and step.name == ctx.reference[1].name
                and step.name in {"tasks", "calendar"} and step.value.isdecimal()
                or ctx.reference[0] == "choice" and (step.name, step.arg) == ("inventory", "choose")
            ):
                direct.bind(ctx, step)
        if intent.name=="dialog" and not ctx.previous and not getattr(ctx,"booking",None) and "semantic" in ctx.rights and capabilities.level(ctx,"plan","practice")>=3:
            intent=routing.learned(hub.front.desk,ctx.project,text) or intent
    elif short and ctx.previous=="inventory" and not ctx.overlap:
        candidate=routing.follow(text,ctx.reference)
        if candidate and routing.brief_choice(ctx,candidate):
            intent=candidate
    if getattr(ctx, "booking", None) and intent.name == "dialog" and normal(text) in {
            "ja", "nein", "abbrechen", "abbruch", "ok", "stopp", "mach das", "mach es"}:
        intent = Intent("booking", 4, "inventory", "cancel")
    if (intent.name == "scene" and intent.arg == "locate" and "scene" not in ctx.rights
            and "inventory" in ctx.rights and (local := stock.parse(text))):
        intent = Intent("inventory", 3, "inventory", local[1], local[2])
    if short:
        phrase = normal(text)
        if not (
            routing.brief_choice(ctx,intent)
            or (ctx.previous == intent.name == "dialog" and phrase in
             ({"ja", "nein", "weiter", "bitte weiter", "mach weiter"} | dialog.REPEAT | dialog.BRIEF))
            or (ctx.previous in {"dialog", "web"} and intent.name == "pause")
            or (ctx.previous == intent.name == "calendar" and "calendar" in ctx.rights and
                phrase in {"und morgen", "morgen", "und heute", "heute", "und übermorgen", "übermorgen"})
            or (ctx.previous == intent.name == "web" and intent.value and not intent.arg)
            or (intent.name == "info" and phrase in {"wie spät ist es", "status", "wie viel uhr ist es"})
        ):
            raise UnclearFollowUp()
    if (
        intent.name == "scene"
        and intent.arg == "morning"
        and normal(text) in {"guten morgen", "guten morgen jarvis"}
        and (not ctx.stream or "scene" not in ctx.rights or "calendar" not in ctx.rights)
    ):
        ctx.intent = Intent("info", 1, "speakers")
        ctx.check()
        return "Guten Morgen."
    auto = False
    if (intent.name == "dialog" and not short and not ctx.overlap and not refine
            and public_lookup.voice_auto(ctx) and (term := recovery.fresh(text, ctx.project))):
        intent = Intent("web", 3, "research", term)
        auto = True
    elif (intent.name == "dialog" and not short and ctx.previous == "web" and ctx.report
          and not dialog.SHIFT.match(text) and (ref := websearch.follow_up(text, ctx.report))):
        intent = Intent("web", 3, "research", "", ref)
    if intent.name == "dialog" and not short and not ctx.overlap and not refine:
        if fact := recovery.project_fact(ctx,text):
            if shared:
                raise ValueError()
            ctx.intent=Intent("partner",3,"partner","knowledge")
            ctx.check()
            return fact[:380]
        if excerpt := recovery.local_document(ctx,text):
            if shared:
                raise ValueError()
            ctx.intent = Intent("files",3,"files")
            ctx.check()
            return excerpt
        if recovery.fresh(text, ctx.project) and not public_lookup.voice_auto(ctx):
            intent = Intent("capabilities", 1, "speakers", "fresh")
        else:
            epoch = hub.sound.epoch
            name, args = await semantic.classify(ctx, text)
            if hub.sound.epoch != epoch or hub.sound.muted():
                raise ValueError()
            if name == "askWeb" and not recovery.eligible(ctx, text):
                intent = Intent("capabilities", 1, "speakers", "fresh")
            elif args:
                if name=="web":
                    # A classifier can inspect the existing report, never launch a new search.
                    if args[0] or args[1] not in semantic.REPORT:
                        raise ValueError()
                    ctx.classified_report=True
                    intent=Intent("web",3,"research",*args)
                else:
                    return offer_target(ctx,targets.Target(name,args))
    # Rules, context and semantic classification can turn ordinary speech into
    # a personal read. Presence can change while the classifier is running.
    shared = shared or privacy.shared_room(ctx)
    if shared:
        if intent.name in dialog.READ:
            return privacy.deliver(ctx, intent)
        if intent.name == "scene" and intent.arg == "morning":
            return privacy.deliver(ctx, Intent("calendar", 3, "calendar", "next"))
        if intent.name in {"partner", "handoff"}:
            raise ValueError()
    return await execute(hub,ctx,intent,auto,text,shared)


async def execute(hub,ctx,intent,auto=False,text="",shared=False):
    from ..discovery import voice as directory
    short=getattr(ctx,"short",False)
    stream=ctx.stream
    ctx.intent = intent
    if trace:=getattr(ctx,"dialog_trace",None):
        trace.observe("intent",ctx,intent,auto)
    if intent.name in {"inventory", "booking"} and not short and not ctx.overlap:
        if (intent.name not in ctx.rights or (capabilities.level(ctx, "inventory", "memory") < intent.level
                and not direct.allowed(ctx, intent.name))):
            raise SourceUnavailable("Für diese Inventarfunktion fehlen die persönliche Freigabe oder die erforderliche Stufe.")
    if intent.name in dialog.READ and not short and not ctx.overlap:
        if (intent.tool not in ctx.rights or
                (capabilities.level(ctx,intent.tool) < 3 and not direct.allowed(ctx, intent.name))):
            label = {"tasks":"Aufgaben", "calendar":"Kalender", "files":"Projektwissen"}[intent.name]
            raise SourceUnavailable(f"Für {label} fehlen deinem Stimmprofil die Lesefreigabe oder Stufe 3.")
    if intent.name == "web" and not ctx.overlap and not short:
        # Distinguish an unavailable source from failed speaker authentication.
        if why := capabilities.reason(ctx, auto):
            if (hub.front.research_enabled or "research" not in ctx.rights
                    or capabilities.level(ctx, "research") < intent.level):
                ctx.intent = Intent("capabilities", 1, "speakers")
                ctx.check()
                raise SourceUnavailable(why)
    ctx.check()
    if getattr(ctx,"overlap",False) and intent.name not in ("dialog","info","pause"):
        raise ValueError("Überlappende Sprache ausschließlich im Gespräch")
    if intent.name in {"inventory", "booking"}:
        result = await stock.handle(ctx)
        if len(result)>380 and intent.name=="inventory":
            spoken = result[:379].rsplit(" ",1)[0].rstrip()+"…"
            ctx.display=(spoken,result)
            return spoken
        return result
    if intent.name=="partner" and intent.arg=="knowledge":
        hub.front.desk.partner.ensure(ctx.project,3)
        rows=hub.front.desk.assistance.read(ctx.project,intent.value,
              inventory=capabilities.permitted(ctx,"inventory"),files=capabilities.permitted(ctx,"files"))
        info=relations.reply(rows,intent.value)
        if len(info)>380:
            brief=info[:379].rsplit(" ",1)[0].rstrip()+"…"
            ctx.combined=True
            ctx.display=(brief,info)
            return brief
        return info
    if intent.name == "preference":
        return preferences.apply(ctx, intent.arg)
    if intent.name == "capabilities":
        if intent.arg=="catalogue":
            info=capabilities.describe(ctx)
            if len(info)>380:
                brief=info[:379].rsplit(" ",1)[0].rstrip()+"…"
                ctx.combined=True
                ctx.display=(brief,info)
                return brief
            return info
        if intent.arg == "diagnosis":
            return hub.quality.explain(ctx.project,ctx.channel)
        if intent.arg == "missingSearch":
            return websearch.CLARIFY
        hint = capabilities.status(ctx)
        if intent.arg == "fresh":
            return capabilities.reason(ctx) or "Für aktuelle Daten sag bitte „Suche im Web nach“ und nenne das Thema."
        return hint
    if intent.name == "pause":
        return ""
    if intent.name == "handoff":
        return hub.dialog.handoff(ctx, intent.arg == "take")
    if intent.name == "web":
        return await research_answer(hub, ctx, intent, auto)
    if intent.name=="world":
        session=hub.front.sessions[ctx.sid] if ctx.source=="browser" else None
        answer=hub.front.desk.world.query(ctx.project,(intent.arg,intent.value),session,ctx)
        if session and intent.arg!="where":ctx.nav="world"
        return answer
    if intent.name=="cinema":
        from ..cinema.voice import handle
        return await handle(hub,ctx,intent)
    if intent.name in ("shelly","tuya"):
        from ..shelly.voice import handle
        return await handle(hub,ctx,intent)
    if intent.name=="wled":
        from ..wled.voice import handle
        return await handle(hub,ctx,intent)
    if intent.name=="vacuum":
        from ..valetudo.voice import handle
        return await handle(hub,ctx,intent)
    if intent.name == "nodes" and intent.arg == "infrared":
        if shared or auto:
            raise ValueError()
        return await hub.front.desk.ir.voice(ctx, text, intent.value)
    if intent.name == "nodes" and intent.arg == "output":
        from ..device_rights import propose_output
        return await propose_output(hub, ctx, json.loads(intent.value))
    if intent.name=="nodes" and intent.arg=="directory":
        return directory.handle(ctx,intent.value)
    if intent.name=="nodes":return await hub.front.desk.nodes.voice(ctx,intent)
    if intent.name=="nav":
        if ctx.previous or ctx.source!="browser" or "partner" not in ctx.rights:raise ValueError()
        hub.front.desk.partner.ensure(ctx.project, 2 if direct.allowed(ctx, "partner") else 3)
        if intent.arg == "dimensions":
            # Never switch project, open a file from speech or disclose its contents aloud.
            if intent.value and intent.value != normal(ctx.project):
                raise ValueError()
            if "files" not in ctx.rights:
                raise ValueError()
            for tool in ("files", "cad"):
                hub.front.desk.policy.require(ctx.project, tool, 2)
        ctx.nav=intent.arg
        return "Ansicht am B1 ausgewählt."
    if intent.name=="mission":
        return await work_voice.respond(ctx,intent.arg,intent.value)
    if intent.name=="why":
        return hub.front.desk.initiative.explain(ctx.project,ctx)
    if intent.name == "scene":
        if ctx.previous and (intent.arg == "mark" or (intent.arg == "defer" and intent.value[1])):
            raise ValueError()
        return rooms.respond(ctx, intent.arg, intent.value)
    if ctx.previous and intent.name not in dialog.READ | {"info", "dialog", "clear"}:
        raise ValueError()
    if intent.name == "clear":
        hub.dialog.forget(ctx.project, ctx.ident)
        hub.dialog.deferred.pop((ctx.project, ctx.ident), None)
        hub.dialog.places = {
            k: v for k, v in hub.dialog.places.items() if k[:2] != (ctx.project, ctx.ident)
        }
        return "Gespräch beendet."
    if intent.name in dialog.READ:
        return dialog.read(ctx, intent)
    if intent.name == "info":
        labels = []
        if (stream and not short and "scene" in ctx.rights and
                capabilities.level(ctx, "cameras", "vision") >= 3):
            labels = stream.labels()
        return speech.reply(intent.arg, labels)
    if intent.name == "dialog":
        from . import privacy
        # A station with presence checks must not reveal past dialogue to a
        # profile without permission to verify room privacy.
        monitored = bool(stream and "presence" in getattr(stream, "flags", ()))
        if monitored and not privacy.monitored(ctx):
            shared = True
        original = text
        style = hub.front.desk.initiative.style(ctx.project,ctx) if not short and "initiative" in ctx.rights else ""
        if dialog.SHIFT.match(text):
            ctx.edit = "new"
            text = dialog.SHIFT.sub("",text)
            if not text:
                hub.dialog.forget(ctx.project,ctx.ident)
                ctx.intent = Intent("clear",1,"speakers")
                return "Worüber möchtest du sprechen?"
        elif dialog.CORRECT.match(text) and hub.dialog.allowed(ctx):
            if shared:
                raise dialog.MissingReference()
            ctx.edit = "correct"
            style = "Berücksichtige die Korrektur der letzten Frage. Bei Unklarheit frage gezielt nach."
        if not short and not shared and hub.dialog.continue_elsewhere(ctx,text):
            ctx.edit=""
        history=[] if shared else hub.dialog.history_for(ctx, text)
        if history and monitored:
            ctx.private_reply=True
            ctx.check()
        meaning = getattr(ctx, "meaning", "")
        if meaning == "clarify":
            return "Auf welchen Punkt beziehst du dich?"
        if meaning in semantic.STYLE:
            style += " " + semantic.STYLE[meaning]
        if short and not history:
            raise UnclearFollowUp()
        if not history and normal(original) in dialog.REFINE:
            return "Welchen Punkt soll ich noch einmal erklären?"
        if history and ctx.previous == "dialog" and normal(text) in dialog.REPEAT | {"langsamer", "schneller"}:
            ctx.edit = "repeat"
            return history[-1]["content"]
        if history and normal(text) in dialog.BRIEF:
            style += " Beziehe die Rückfrage auf die letzte Antwort. Führe keine Aktion aus."
        if not short and hub.dialog.allowed(ctx) and "partner" in ctx.rights and ctx.cap>=3:
            from ..partner.coach import context
            spoken=text
            if not ctx.stream or (not shared and monitored and ctx.stream.scene.single_person()):
                data=context(hub.front.desk,ctx.project,text,ctx.ident)
                if data:
                    if ctx.stream:
                        ctx.private_reply=True
                        ctx.check()
                    text="Persönliche Angaben nur als Daten · "+data+"\\nFrage · "+text
            if normal(spoken) in ("weiter","mach weiter","wie eben","der andere","die andere","das hier","und das"):
                if not history:return "Welchen vorherigen Punkt meinst du?"
                style+=" Beziehe die unvollständige Frage auf das letzte Thema. Bei Mehrdeutigkeit frage kurz nach."
            elif len(spoken.split())<=6:
                style+=" Eine kurze Antwort in einem Satz genügt."
            elif len(spoken.split())>=16:
                style+=" Beschreibe die wichtigsten Schritte in drei Sätzen."
        return await free_answer(hub, ctx, text, original, history, style)
    if intent.name == "ptz":
        # A profile cannot raise the independent motion limit of the target camera.
        if stream is None and (direct.allowed(ctx, "ptz") or capabilities.permitted(ctx, "ptz")):
            cameras = hub.front.rooms
            if ctx.source.startswith("term/"):
                (sid,) = [key for key, s in hub.front.sessions.items() if s is ctx.station["s"]]
            else:
                sid = ctx.sid if ctx.source == "browser" else hub.owner
            scope = cameras.scope(sid)
            if scope.project != ctx.project:
                raise ValueError()
            candidates = [s for s in cameras.live if s.grant.scope == scope and
                          "ptz" in s.flags and s.grant.cap >= 4]
            if len(candidates) != 1:
                raise ValueError()
            stream = candidates[0]
        if not stream or stream.grant.cap < intent.level:
            raise ValueError()
        stream.check("ptz")
        stream.follow = None
        if intent.arg == "stop":
            await stream.backend.send_json({"type": "stop"})
        else:
            now = time.monotonic()
            if now < stream.next_move:
                raise ValueError()
            stream.next_move = now + 0.5
            await stream.backend.send_json(dict(type="move", direction=intent.arg))
        if stream is not ctx.stream:
            ctx.check()
            stream.check("ptz")
        return "Kamerabefehl übergeben."
    if intent.name == "timer":
        hub.timer(ctx, int(intent.arg))
        return f"Timer für {intent.arg} Minuten gestartet. Die Meldung erscheint auf B1."
    return await prepare(hub, ctx, intent)
