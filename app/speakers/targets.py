"""Short-lived, one-use consent for a locally classified personal read."""
from dataclasses import dataclass
import secrets
import time

from .. import model_control, model_status
from . import capabilities, privacy
from .profiles import ALPHABET, normal

LABELS = {
    "calendar": "Kalender lesen", "tasks": "offene Aufgaben lesen",
    "files": "Projektdateien zum angefragten Thema durchsuchen",
    "inventory": "Inventar zum angefragten Artikel lesen",
    "world": "persönlichen Arbeitsstand lesen", "vacuum": "Saugerstatus lesen",
    "departure": "Abfahrt mit dem nächsten Kalendereintrag prüfen",
    "forecast": "Wettervorhersage lesen", "umbrella": "Regenvorhersage lesen",
    "laundry": "Wetter zum Wäschetrocknen prüfen", "vent": "Lüftungszeit mit freigegebenen Raumwerten prüfen",
}
WEATHER = {"forecast", "umbrella", "laundry"}
CANCELLED = "Keine gültige Zielbestätigung. Keine Aktion ausgeführt."


@dataclass(frozen=True)
class Target:
    name: str
    args: tuple
    site: tuple = ()


@dataclass(frozen=True)
class Pending:
    target: Target
    scope: tuple
    phrase: str
    until: float


def scope(desk, project, target, ctx=None):
    """Check permissions again on confirmation, even when the policy epoch is unchanged."""
    if (target.name not in LABELS or desk.front.remote or desk.initiative.private(project)
            or target.name == "inventory" and target.args[0] != "lookup"):
        raise ValueError()
    cap = ctx.cap if ctx else 4
    prefs = model_control.settings(desk, project, cap)
    level = min(prefs["effective"], prefs["planLimit"])
    if target.site:
        slot, version = target.site
        if target.name not in WEATHER | {"departure","vent"} or desk.locations.get(project,slot)[0] != version:
            raise ValueError()
        tools = ("location", "research") + (("calendar",) if target.name == "departure" else ())
    else:
        if target.name in WEATHER | {"departure","vent"}:
            raise ValueError()
        tools = capabilities.LOCAL[target.name][1:]
    identity = ()
    if ctx:
        ctx.check()
        if (ctx.project != project or ctx.short or ctx.overlap or not ctx.ident
                or ctx.source.startswith("term/") and not ctx.workspace
                or "semantic" not in ctx.rights or privacy.shared_room(ctx)
                or ctx.hub.sound.muted() or getattr(ctx,"booking",None)):
            raise ValueError()
        level = min(level, capabilities.level(ctx, "plan"))
        identity = (ctx.ident, ctx.source, ctx.channel, ctx.serial, getattr(ctx,"sid",None),
                    getattr(ctx,"mic",None), getattr(ctx,"sharing_revision",None),
                    ctx.hub.sound.epoch, cap, frozenset(ctx.rights))
    if level < 2:
        raise ValueError()
    if level >= 3:
        for tool in tools:
            desk.policy.require(project, tool, 3, cap)
        if ctx and capabilities.level(ctx,*tools) < 3:
            raise ValueError()
        if ctx and not all(capabilities.permitted(ctx, k) for k in (
                ("location", "research", "calendar") if target.name=="departure"
                else ("location", "research") if target.site else (target.name,))):
            raise ValueError()
    return (level, project, desk.policy.view(project)["epoch"], prefs["version"], identity)


def offer(desk, project, target, *, session=None, ctx=None):
    """No executable request is left behind on level two."""
    binding = scope(desk, project, target, ctx)
    label = LABELS[target.name]
    if target.name == "calendar" and target.args[0] in ("heute", "morgen", "übermorgen"):
        label = "Kalender für " + target.args[0] + " lesen"
    prefix = "Vorschlag für diese Frage – " + label + ". "
    if binding[0] < 3:
        return prefix + "Nur ein Vorschlag. Die Ausführung erfordert Stufe 3."
    if target.name in WEATHER:
        return None  # Only an existing local weather cache, no personal read or new connection.
    phrase = "Bestätige Ziel " + " ".join(secrets.SystemRandom().sample(ALPHABET, 2))
    item = Pending(target, binding, normal(phrase), time.monotonic() + 60)
    if ctx:
        store = ctx.hub.dialog
        store.targets[store.key(ctx)] = item
    elif session is not None:
        session["targetChoice"] = item
    else:
        raise ValueError()
    return prefix + "Innerhalb von 60 Sekunden mit „" + phrase + "“ bestätigen oder mit „Nein“ abbrechen."


def response(text, previous):
    """Match only the complete new utterance. Never run this text through a model."""
    phrase = normal(text)
    if phrase.startswith("bestätige ziel"):
        # A quoted question, negation, or partial transcription is not consent.
        exact = " ".join(text.casefold().split())
        if (previous and text.isprintable() and time.monotonic() < previous.until
                and exact in (previous.phrase, previous.phrase+".", previous.phrase+"!")):
            return previous
        return CANCELLED
    if previous and phrase in {"ja","nein","abbrechen","abbruch","ok","mach das","mach es"}:
        return CANCELLED
    return None


async def approved(desk, project, pending, ctx=None):
    if pending.scope != scope(desk,project,pending.target,ctx):
        raise ValueError()
    # Recheck today's local qualification. Never rely on the score at proposal time.
    try:
        report = await model_status.query(desk.front)
        row = next(m for m in report.get("models",()) if m["name"]=="analysis")
        if not report["enabled"] or not model_control.reference_quality(row,"selection"):
            raise ValueError()
    except (*model_control.ERRORS, StopIteration):
        raise ValueError() from None
    if (time.monotonic() >= pending.until or pending.scope[0] < 3
            or scope(desk,project,pending.target,ctx) != pending.scope):
        raise ValueError()
    return pending.target
