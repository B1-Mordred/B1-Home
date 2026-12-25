"""A display grant may continue a conversation, never dispatch a spoken tool."""
from dataclasses import dataclass
import time

from .. import pixels
from . import capabilities, commands, dialog, recovery, semantic, websearch
from .profiles import normal


@dataclass
class RoomTurn:
    hub: object
    project: str
    person: object
    source: str
    channel: str
    check: object
    serial: str
    ident: str
    cap: int
    rights: tuple
    stream = None
    short = False
    overlap = False
    edit = ""
    route = "room"
    intent = None
    report = None
    previous = ""


async def answer(world, hub, r, person, text, check, before):
    """Called after complete authentication and replay check on every utterance."""
    p = r["p"]
    source = "term/" + r["name"]
    channel = source + "/" + r["identity"]
    rights = tuple(person.rights[source])
    ctx = RoomTurn(hub, p, person, source, channel, check, hub.serial, person.ident, person.cap(source), rights)
    phrase = normal(text)
    if not phrase or len(text) > 500 or not text.isprintable() or text.startswith("/") or pixels.SECRET.search(text):
        raise ValueError()
    store = getattr(hub, "dialog", None)
    if store:
        store.expire()
    if capabilities.question(text):
        return capabilities.status(ctx), None, ctx
    if phrase in dialog.TAKE | dialog.RESUME:
        return store.handoff(ctx, phrase in dialog.TAKE), None, ctx
    if phrase in {"gespräch beenden", "dialog beenden", "vergiss dieses gespräch"} and "context" in rights:
        store.disconnect(channel)
        return "Gespräch hier beendet.", None, ctx
    previous = store.room_reports.pop(channel, None) if store else None
    follow = ""
    if (previous and previous[1] == ctx.ident and "context" in rights
            and store.allowed(ctx) and previous[2] == ctx.serial):
        follow = websearch.follow_up(text, previous[3])
        if (not follow and "research" in rights and not websearch.term(text)
                and not recovery.fresh(text, p) and not recovery.public_question(text, p)):
            name = await semantic.select(ctx, text, semantic.REPORT)
            if name in semantic.REPORT:
                follow = name
    query = websearch.term(text)
    auto = False
    if not query and not follow and "autoWeb" in rights:
        query = recovery.fresh(text, p)
        auto = bool(query)
    if query or follow:
        if follow == "confirmShipping" and previous[3].get("auto"):
            auto = True
        synthesis = "summary" in rights and world.level(p, "plan") >= 3

        def web_check():
            check()
            world.require(p, 3, "research")
            if "research" not in rights or before != hub.sound.epoch:
                raise ValueError()
            if auto:
                world.require(p, 4, "research", "speakers", "rules", "terminals")
                if ctx.cap < 4:
                    raise ValueError()
            if synthesis:
                world.require(p, 3, "plan")

        reply, report = await websearch.answer(hub.front, query, web_check,
            previous[3] if follow else None, follow, synthesis=synthesis,
            refine="refine" in rights and store and store.allowed(ctx), automatic=auto)
        web_check()
        if query and hub.front.research_enabled and hasattr(hub, "quality"):
            hub.quality.web(p, bool(report))
        ctx.route = "follow" if follow else "auto" if auto else "web"
        if report and store and store.allowed(ctx):
            store.room_reports[channel] = (time.monotonic() + dialog.WINDOW, ctx.ident, ctx.serial, report)
        return reply, report, ctx
    if "handoff" not in rights:
        # Preserve the closed, fixed room vocabulary for existing display grants.
        raise KeyError("Unbekannte Raumabfrage")
    if not store.advanced(ctx, "handoff"):
        raise ValueError()
    history = store.history_for(ctx, text)
    if not history:
        raise ValueError("Keine bestätigte Gesprächsübergabe")
    ctx.intent = commands.parse(text, "dialog")
    if ctx.intent.name != "dialog":
        raise ValueError()
    if phrase in dialog.REPEAT | {"langsamer", "schneller"}:
        ctx.edit = "repeat"
        reply = history[-1]["content"]
    else:
        if dialog.CORRECT.match(text):
            ctx.edit = "correct"
        if dialog.SHIFT.match(text):
            ctx.edit = "new"
        reply = await commands.free_answer(hub, ctx, text, text, store.history_for(ctx, text), "")
    check()
    if hub.sound.epoch != before or not store.advanced(ctx, "handoff"):
        raise ValueError()
    if ctx.intent.name == "web":
        world.require(p, 4, "speakers", "terminals", "research", "rules")
        if ctx.report:
            store.room_reports[channel] = (time.monotonic() + dialog.WINDOW, ctx.ident, ctx.serial, ctx.report)
        return reply, ctx.report, ctx
    store.finish(ctx, text, reply)
    hub.prepare_delivery(ctx, text, reply)
    return reply, None, ctx
