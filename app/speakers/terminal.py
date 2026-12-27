"""Verified room speech with scoped reads and separately confirmed stock movements."""
from dataclasses import dataclass
import time

from .. import pixels
from ..inventory import commands as stock
from .. import public_lookup
from . import privacy, capabilities, commands, dialog, recovery, routing, semantic, targets, websearch
from .profiles import normal
from .quality import WHY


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
    workspace: bool
    stream = None
    short = False
    overlap = False
    edit = ""
    route = "room"
    intent = None
    report = None
    previous = ""


async def answer(world, hub, r, person, text, check, before, *, workspace, booking=None, target=None):
    """Called after complete authentication and replay check on every utterance."""
    from ..wled import voice
    text=voice.normalize_percent(text)
    p = r["p"]
    source = "term/" + r["name"]
    channel = source + "/" + r["identity"]
    rights = person.rights
    ctx = RoomTurn(hub, p, person, source, channel, check, hub.serial, person.ident, person.level, rights, workspace)
    phrase = normal(text)
    if not phrase or len(text) > 500 or not text.isprintable() or text.startswith("/") or pixels.SECRET.search(text):
        raise ValueError()
    ctx.booking=booking
    ctx.sharing_revision=r.get("sharing_revision",0)
    approved=await commands.voice_confirmation(ctx,text,target)
    if approved:
        if r.get("shared") or not workspace or before!=hub.sound.epoch:
            raise ValueError()
        if isinstance(approved,str):
            return approved,None,ctx
        if approved.site:
            world.require(p,3,"speakers","terminals","location")
            result=commands.location_reply(ctx,approved.args[0],False,(approved.site[0],approved.name))
        elif approved.name in dialog.READ:
            world.require(p,3,"speakers","terminals",approved.name)
            ctx.intent=commands.Intent(approved.name,3,approved.name,*approved.args)
            capabilities.enforce(ctx)
            result=dialog.read(ctx,ctx.intent)
            routing.remember(ctx, ("read", ctx.intent))
        else:
            raise ValueError()
        return result,None,ctx
    text=routing.corrected(text)
    if workspace and (private:=privacy.route(ctx,text,r.get("shared",False))):
        return private,None,ctx
    if r.get("shared") or normal(text).startswith("antworte privat "):
        raise ValueError()
    phrase=normal(text)
    store = getattr(hub, "dialog", None)
    if store:
        store.expire()
    key = dialog.Dialogue.key(ctx)
    previous = store.room_reports.pop(key,None) if store else None
    ctx.reference = routing.begin(ctx,text)
    from ..discovery import voice as directory
    if workspace and not booking and before==hub.sound.epoch:
        if answer:=directory.reply(ctx,text):
            return answer,None,ctx
        if op:=directory.parse(text):
            ctx.intent=commands.Intent("nodes",3,"nodes","directory",op)
            return directory.handle(ctx,op),None,ctx
    if action:=(voice.reply(ctx,text) or voice.parse(text)):
        if booking or before!=hub.sound.epoch:
            raise ValueError()
        ctx.intent=commands.Intent("wled",2,"wled",*action)
        return await voice.handle(hub,ctx,ctx.intent),None,ctx
    if steps:=routing.plan(text):
        if not workspace or before!=hub.sound.epoch:
            raise ValueError()
        return routing.speak_plan(ctx,steps,world.require),None,ctx
    if not booking and (reply:=await commands.situational_reply(ctx,text,False)):
        if before!=hub.sound.epoch:
            raise ValueError()
        world.require(p,3,"speakers","terminals","location")
        return reply,None,ctx
    follow_intent = routing.follow(text, ctx.reference)
    if stock.parse(text) or dialog.count_query(text) or follow_intent:
        if not workspace or before != hub.sound.epoch:
            raise ValueError()
        ctx.intent = follow_intent or commands.parse(text)
        if ctx.intent.name in dialog.READ:
            capabilities.enforce(ctx)
            world.require(p, 3, "speakers", "terminals", ctx.intent.tool)
            result = dialog.read(ctx, ctx.intent)
            routing.remember(ctx, ("read", ctx.intent))
            return result, None, ctx
        if ctx.intent.name not in {"inventory", "booking"}:
            raise ValueError()
        ctx.booking = booking
        reply = await stock.handle(ctx)
        return reply[:380], ctx.report, ctx
    if phrase in {"prüfe meine werkzeuge","welche werkzeuge sind erreichbar","werkzeugstatus","werkzeugkatalog"}:
        ctx.intent=commands.Intent("capabilities",1,"speakers","catalogue")
        return capabilities.describe(ctx)[:380],None,ctx
    if query:=commands.relations.QUERY.fullmatch(phrase):
        if not workspace:
            raise ValueError()
        ctx.intent=commands.Intent("partner",3,"partner","knowledge",query[1])
        capabilities.enforce(ctx)
        world.require(p,3,"speakers","terminals","partner","memory")
        rows=hub.front.desk.assistance.read(p,query[1],inventory=capabilities.permitted(ctx,"inventory"),
                                            files=capabilities.permitted(ctx,"files"))
        return commands.relations.reply(rows,query[1])[:380],None,ctx
    if phrase in WHY:
        ctx.intent = commands.Intent("capabilities", 1, "speakers", "diagnosis")
        capabilities.enforce(ctx)
        return hub.quality.explain(p, channel), None, ctx
    if capabilities.question(text):
        return capabilities.status(ctx), None, ctx
    if phrase in dialog.TAKE | dialog.RESUME:
        return store.handoff(ctx, phrase in dialog.TAKE), None, ctx
    if phrase in {"gespräch beenden", "dialog beenden", "vergiss dieses gespräch"} and "context" in rights:
        store.forget(ctx.project,ctx.ident)
        return "Gespräch hier beendet.", None, ctx
    query = websearch.term(text)
    if query == "":
        return websearch.CLARIFY, None, ctx
    # Explicit and current requests take precedence over word overlap with an old result.
    fresh = recovery.fresh(text,p) if not query else ""
    auto = bool(fresh and public_lookup.voice_auto(ctx))
    if auto:
        query = fresh
    follow = ""
    if (not query and not fresh and previous and previous[1] == ctx.ident and "context" in rights
            and store.allowed(ctx) and previous[2] == ctx.serial):
        follow = websearch.follow_up(text, previous[3])
        if not follow and "research" in rights and not recovery.public_question(text, p):
            name = await semantic.select(ctx, text, semantic.REPORT)
            if name in semantic.REPORT:
                ctx.classified_report=True
                follow = name
    if query or follow:
        if before != hub.sound.epoch:
            raise ValueError()
        ctx.intent = commands.Intent("web", 3, "research", query or "", follow)
        ctx.report = previous[3] if follow else None
        reply = await commands.research_answer(hub, ctx, ctx.intent, auto)
        report = ctx.report
        if report and store and store.allowed(ctx):
            store.room_reports[key] = (time.monotonic() + dialog.WINDOW, ctx.ident, ctx.serial, report)
        return reply, report, ctx
    # Optional local classification may choose only a pre-authorized workspace read.
    read = dialog.query(phrase.removeprefix("bitte "), "")
    if not read and workspace and not booking and phrase not in dialog.REFINE and semantic.enabled(ctx,proposal=True):
        reads=semantic.candidates(ctx,text)
        options=[key for key in reads if key in dialog.READ and capabilities.permitted(ctx,key)]
        if options:
            name=await semantic.select(ctx,text,options,proposal=True)
            if before!=hub.sound.epoch or hub.sound.muted():
                raise ValueError()
            if name in options:
                return commands.offer_target(ctx,targets.Target(name,reads[name])),None,ctx
    if read and read[0] in dialog.READ:
        if not workspace:
            raise ValueError()
        tool, arg = read
        ctx.intent = commands.Intent(tool, 3, tool, arg)
        capabilities.enforce(ctx)
        world.require(p, 3, "speakers", "terminals", tool)
        result = dialog.read(ctx, ctx.intent)
        routing.remember(ctx, ("read", ctx.intent))
        return result, None, ctx
    if "handoff" not in rights:
        # Preserve the closed, fixed room vocabulary for existing display grants.
        raise KeyError("Unbekannte Raumabfrage")
    if not store.advanced(ctx, "handoff"):
        raise ValueError()
    if store.continue_elsewhere(ctx,text):
        ctx.edit=""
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
        world.require(p, 3, "speakers", "terminals", "research")
        if ctx.report:
            store.room_reports[key] = (time.monotonic() + dialog.WINDOW, ctx.ident, ctx.serial, ctx.report)
        return reply, ctx.report, ctx
    if hasattr(hub,"optimizer"):
        hub.optimizer.feedback(ctx,getattr(ctx,"feedback_kind",""))
    store.finish(ctx, text, reply)
    hub.prepare_delivery(ctx, text, reply)
    return reply, None, ctx
