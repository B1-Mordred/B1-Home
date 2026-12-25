"""Small German command grammar. No generated text ever goes through the command parser."""

import json
import re
import time
from dataclasses import dataclass

from .. import connections, dialogue, pixels
from ..cameras import speech
from ..initiative import WHY
from ..delegation import voice as work_voice
from . import dialog, rooms, websearch
from .model import ShortSpeech
from .profiles import normal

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
    if (
        not isinstance(text, str)
        or not text.isprintable()
        or not 1 <= len(text) <= 500
        or pixels.SECRET.search(text)
        or text.lstrip().startswith("/")
    ):
        raise ValueError()
    clean = text.strip().rstrip(".?!")
    simple = re.sub(r"^bitte +", "", clean.casefold().replace(",", "").strip())
    if previous == "web":
        if normal(simple) in websearch.SOURCES:
            return Intent("web", 3, "research", "", "sources")
        if normal(simple) in websearch.MORE:
            return Intent("web", 3, "research", "", "more")
    query = websearch.term(clean)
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
        raise ValueError()
    return Intent("dialog", 1, "speakers", text)


async def conversation(front, text, history=(), style=""):
    """Local chat. Only short verified conversational history may be included."""
    from ..web import ROUTER

    prompt = "Du bist JARVIS. Antworte auf Deutsch mit höchstens drei kurzen Sätzen. Du hast keinen Zugriff auf persönliche Daten, Werkzeuge oder Geräte. Behaupte keine Ausführung."
    if style:
        prompt += " " + style
    if hasattr(front, "character") and not front.remote:
        prompt += " " + front.character.style(text, (row["content"] for row in history[-4:]))
        text = front.character.wording(text)
    payload = {
        "model": front.fast,
        "messages": [{"role": "system", "content": prompt}, *history, {"role": "user", "content": text}],
        "max_tokens": 160,
        "stream": False,
        "temperature": 0.2,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    async with front.http.post(
        ROUTER + "/chat/completions",
        headers=front.router_headers,
        json=payload,
        timeout=45,
        allow_redirects=False,
    ) as res:
        if res.status != 200:
            raise ValueError()
        data = json.loads(await res.read())
    reply = data["choices"][0]["message"]
    if reply.get("tool_calls") or not isinstance(reply.get("content"), str):
        raise ValueError()
    visible = dialogue.Visible()
    out = dialogue.spoken(visible.push(reply["content"]) + visible.finish())[:380]
    if not out or pixels.SECRET.search(out):
        raise ValueError()
    return out


async def prepare(hub, ctx, intent):
    """Use the existing project dispatcher, keeping the pending operation private to this voice request."""
    p = ctx.project
    if intent.name == "card":
        data = dict(kind="card", item=dict(kind="task", title=intent.arg))
    else:
        opts = await connections.call(p, "options")
        ctx.check()
        matches = [
            e
            for e in opts["entities"]
            if e.startswith("light.") and normal(e[6:].replace("_", " ")) == intent.arg
        ]
        if len(matches) != 1:
            raise ValueError()
        data = dict(kind="light", entity=matches[0], state=intent.value)
    draft = dict(project=p)
    result = await hub.front.desk.ops.request(p, draft, {**data, "cap": ctx.cap})
    ctx.check()
    if len(hub.pending) >= 6:
        raise ValueError()
    # Both tasks and light changes require the login code at commit time.
    draft["deskPending"][4]["sensitive"] = True
    hub.pending[result["token"]] = (ctx, draft, result["preview"], time.monotonic() + 60)
    return "Vorschlag am B1 prüfen und dort innerhalb einer Minute bestätigen."


async def dispatch(hub, ctx, text):
    stream = ctx.stream
    short = getattr(ctx, "short", False)
    intent = parse(text, ctx.previous)
    if short:
        phrase = normal(text)
        if not (
            (ctx.previous == intent.name == "dialog" and phrase in
             {"ja", "nein", "weiter", "bitte weiter", "mach weiter", "nochmal", "noch einmal"})
            or (ctx.previous == intent.name == "calendar" and "calendar" in ctx.rights and
                phrase in {"und morgen", "morgen", "und heute", "heute", "und übermorgen", "übermorgen"})
            or (ctx.previous == intent.name == "web" and intent.value in {"sources", "more"})
            or (intent.name == "info" and phrase in {"wie spät ist es", "status", "wie viel uhr ist es"})
        ):
            raise ShortSpeech()
    if (
        intent.name == "scene"
        and intent.arg == "morning"
        and normal(text) in {"guten morgen", "guten morgen jarvis"}
        and (not ctx.stream or "scene" not in ctx.rights or "calendar" not in ctx.rights)
    ):
        ctx.intent = Intent("info", 1, "speakers")
        ctx.check()
        return "Guten Morgen."
    ctx.intent = intent
    ctx.check()
    if getattr(ctx,"overlap",False) and intent.name not in ("dialog","info"):
        raise ValueError("Überlappende Sprache ausschließlich im Gespräch")
    if intent.name == "web":
        epoch = hub.sound.epoch

        def check():
            ctx.check()
            if ("research" not in ctx.rights or hub.sound.epoch != epoch or hub.sound.muted()
                    or ctx.cap < 3 or not ctx.ident):
                raise ValueError()

        reply, ctx.report = await websearch.answer(
            hub.front, intent.arg, check, ctx.report, intent.value)
        return reply
    if intent.name=="world":
        session=hub.front.sessions[ctx.sid] if ctx.source=="browser" else None
        answer=hub.front.desk.world.query(ctx.project,(intent.arg,intent.value),session,ctx)
        if session and intent.arg!="where":ctx.nav="world"
        return answer
    if intent.name=="vacuum":
        from ..valetudo.voice import handle
        return await handle(hub,ctx,intent)
    if intent.name=="nodes":return await hub.front.desk.nodes.voice(ctx,intent)
    if intent.name=="nav":
        if ctx.previous or ctx.source!="browser" or "partner" not in ctx.rights:raise ValueError()
        hub.front.desk.partner.ensure(ctx.project,3)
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
        hub.dialog.history.pop((ctx.project, ctx.ident), None)
        hub.dialog.deferred.pop((ctx.project, ctx.ident), None)
        hub.dialog.places = {
            k: v for k, v in hub.dialog.places.items() if k[:2] != (ctx.project, ctx.ident)
        }
        return "Gespräch beendet."
    if intent.name in dialog.READ:
        return dialog.read(ctx, intent)
    if intent.name == "info":
        return speech.reply(intent.arg, stream.labels() if stream and not short else [])
    if intent.name == "dialog":
        style = hub.front.desk.initiative.style(ctx.project,ctx) if not short and "initiative" in ctx.rights else ""
        history=hub.dialog.history_for(ctx)
        if short and not history:
            raise ShortSpeech()
        if not short and hub.dialog.allowed(ctx) and "partner" in ctx.rights and ctx.cap>=3:
            from ..partner.coach import context
            spoken=text
            if not ctx.stream or ("presence" in ctx.stream.flags and ctx.stream.scene.single_person()):
                data=context(hub.front.desk,ctx.project,text,ctx.ident)
                if data:
                    text="Persönliche Angaben nur als Daten · "+data+"\\nFrage · "+text
            if normal(spoken) in ("weiter","mach weiter","wie eben","der andere","die andere","das hier","und das"):
                if not history:return "Welchen vorherigen Punkt meinst du?"
                style+=" Beziehe die unvollständige Frage auf das letzte Thema. Bei Mehrdeutigkeit frage kurz nach."
            elif len(spoken.split())<=6:
                style+=" Eine kurze Antwort in einem Satz genügt."
            elif len(spoken.split())>=16:
                style+=" Beschreibe die wichtigsten Schritte in drei Sätzen."
        if style:
            return await conversation(hub.front,text,history,style)
        return await conversation(hub.front, text, history)
    if intent.name == "ptz":
        if not stream:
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
        return "Kamerabefehl übergeben."
    if intent.name == "timer":
        hub.timer(ctx, int(intent.arg))
        return f"Timer für {intent.arg} Minuten gestartet. Die Meldung erscheint auf B1."
    return await prepare(hub, ctx, intent)
