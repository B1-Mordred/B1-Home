"""Small German command grammar. No generated text ever goes through the command parser."""

import json
import re
import time
from dataclasses import dataclass

from .. import connections, dialogue, pixels
from ..cameras import speech
from ..initiative import WHY
from ..delegation import voice as work_voice
from . import dialog, rooms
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
    intent = parse(text, ctx.previous)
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
        return speech.reply(intent.arg, stream.labels() if stream else [])
    if intent.name == "dialog":
        style = hub.front.desk.initiative.style(ctx.project,ctx) if "initiative" in ctx.rights else ""
        if style:
            return await conversation(hub.front,text,hub.dialog.history_for(ctx),style)
        return await conversation(hub.front, text, hub.dialog.history_for(ctx))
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
