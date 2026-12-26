"""Local read routing and expiring references, shared by browser, voice and room terminals."""
import re
import time
from . import dialog, profiles

TTL = 120
# Repeatable read-only requests. Never retain or redispatch an action or a model response.
READS = {"calendar","tasks","files","inventory","world","nodes","vacuum","scene","why","info","capabilities"}
REPLAY = {"noch einmal","nochmal","noch mal","wiederhole das","prüfe das erneut","aktualisiere das"}
PRICE = {"was würde das kosten","was kostet das","wie teuer ist das","und was kostet das",
         "was kosten die","was würde das insgesamt kosten","was kosten die fehlenden teile"}


def readonly(intent):
    if intent.name not in READS:
        return False
    return (intent.name != "nodes" or intent.arg=="raumstatus") and (
        intent.name != "scene" or intent.arg in {"presence","events","locate"}) and (
        intent.name != "world" or intent.arg in {"where","next"}) and (
        intent.name != "vacuum" or intent.arg=="status") and (
        intent.name!="inventory" or intent.arg not in {"price","sendPrice","cancelPrice"})


def scope(ctx):
    return (*dialog.Dialogue.key(ctx), getattr(ctx,"sid",""), getattr(ctx,"mic",""), ctx.serial)


def begin(ctx):
    store = getattr(ctx.hub, "dialog", None)
    if not store or not ctx.ident:
        return None
    store.expire()
    saved = store.references.pop(scope(ctx), None)
    if not dialog.Dialogue.allowed(ctx):
        return None
    epoch = ctx.hub.front.desk.policy.view(ctx.project)["epoch"]
    return saved[2] if saved and saved[1]==epoch else None


def remember(ctx, ref):
    if not ref or not dialog.Dialogue.allowed(ctx) or not getattr(ctx.hub,"dialog",None):
        return
    epoch = ctx.hub.front.desk.policy.view(ctx.project)["epoch"]
    refs = ctx.hub.dialog.references
    if len(refs)>=128:
        refs.pop(next(iter(refs)))
    refs[scope(ctx)] = (time.monotonic()+TTL, epoch, ref)


def typed(session, policy, project):
    saved = session.pop("toolRef", None)
    if (saved and saved[0]>time.monotonic() and saved[1:3]==(project,policy.view(project)["epoch"])
            and policy.limit(project,"memory")>=2):
        return saved[3]


def follow(text, ref):
    """References carry stable IDs or a safe read intent, never a permission."""
    if not ref:
        return
    from .commands import Intent
    t = profiles.normal(text)
    if ref[0] == "read":
        previous = ref[1]
        if t in REPLAY and readonly(previous):
            return previous
        if previous.name in ("calendar","tasks") and t.removeprefix("und ") in ("welche","welche denn","zeige sie","welche sind das"):
            return Intent(previous.name,3,previous.name,previous.arg.removeprefix("count-") if previous.name=="calendar" else "")
        if previous.name=="calendar" and t in ("und morgen","und heute","und übermorgen"):
            day = t.split()[-1]
            return Intent("calendar",3,"calendar",("count-" if previous.arg.startswith("count-") else "")+day)
        if previous.name=="files" and (m:=re.fullmatch(r"und (?:was steht dort )?(?:zu|über) (.{2,100})",t)):
            return Intent("files",3,"files",m[1])
    if ref[0]=="item":
        if t in {"was steht im datenblatt","was steht im datenblatt dazu","lies das datenblatt","was steht dazu im datenblatt"}:
            return Intent("inventory",3,"inventory","document")
        if t in {"welche eigenschaften hat das","welche eigenschaften hat der artikel","was sind die eigenschaften"}:
            return Intent("inventory",3,"inventory","properties")
    if ref[0] in ("item","shopping","plan","forecast"):
        if t in PRICE and ref[0]!="forecast":
            return Intent("inventory",3,"inventory","price")
        if t in REPLAY or t in {"und welche fehlen","welche fehlen","was fehlt davon"}:
            return Intent("inventory",3,"inventory","again")
