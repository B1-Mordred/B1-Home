"""One explicit local command, with live revalidation of the actor and input."""
from dataclasses import dataclass

from . import capabilities, commands, direct, dialog, profiles, routing, self_help, voice_settings
from .hub import Access


@dataclass
class PersonalCommand(Access):
    # A terminal has no owner browser session. Its live connection is checked
    # by its own server-side guard, including during delivery and confirmation.
    guard: object = None
    written: bool = False
    workspace: bool = False
    screen: str | None = None
    station: object = None
    pending_reply: bool = False
    delivered: bool = False
    reminder: object = None

    def validate(self):
        hub = self.hub
        if (self.cancelled or self.short or self.overlap or self.unsafe_transcript
                or self.serial != hub.serial or self.ident != self.person.ident
                or self.rights != self.person.rights or self.cap != self.person.level
                or self.grant_version < hub.direct_changes.get((self.project, self.ident), 0)
                or not eligible(hub, self.project, self.person)):
            raise ValueError()
        self.guard()

    def check(self):
        self.validate()
        self.check_intent()


def eligible(hub, project, person):
    if getattr(person, "role", None) != "admin" or person.level != 4 or person.review:
        return False
    desk = hub.front.desk
    return (not hub.front.remote and hub.vault.protected and not hub.enrollment
            and desk.policy.limit(project, "speakers") == 4 and not desk.initiative.private(project))


def private_station(r):
    return (r.get("fixed") is True and r.get("talk") is True and not r.get("shared")
            and r.get("profile") in {"full", "compact"})


def turn(hub, p, person, source, channel, guard, version, *, sid="", written=False):
    ctx = PersonalCommand(hub, sid, p, source, hub.serial, ident=person.ident,
                          person=person, cap=person.level, rights=person.rights,
                          channel=channel, guard=guard, written=written, grant_version=version)
    ctx.validate()
    return ctx


def explicit(ctx, intent):
    """Use a closed list. An extra model action never inherits the code or voice grant."""
    if intent.name == "nav":
        return ctx.source == "browser"
    if direct.command(intent):
        return True
    if intent.name in {"wled", "cinema"}:
        # Keep the existing room voice paths, including their input-specific checks.
        if not ctx.written:
            return False
        ctx.intent = intent
        if not capabilities.personal_device(ctx):
            return False
        if intent.name == "wled":
            # A group uses its own automation path, outside endpoint grants.
            import json
            return json.loads(intent.value)["op"] != "group"
        return True
    if intent.name == "nodes":
        return intent.arg in {"raumstatus", "gerätestopp", "output"}
    if intent.name == "capabilities":
        return intent.arg in {"", "catalogue"}
    return intent.name in {"timer", "light", "tuya", "shelly", "vacuum"}


def follow_up(ctx, text):
    # Peek first. The ordinary room dialog must still see its own references.
    if not dialog.Dialogue.allowed(ctx) or dialog.SHIFT.match(text):
        return
    saved = ctx.hub.dialog.references.get(routing.scope(ctx))
    if not saved or saved[1] != ctx.hub.front.desk.policy.view(ctx.project)["epoch"]:
        return
    ref = routing.select(routing.active(saved[2]), text)
    step = routing.follow(text, ref)
    if step and ref and (
            ref[0] == "read" and step.name == ref[1].name
            and step.name in {"tasks", "calendar"} and step.value.isdecimal()
            or ref[0] == "choice" and (step.name, step.arg) == ("inventory", "choose")):
        return step


async def respond(ctx, text):
    """No free model output, automatic rule, learned shortcut or inferred target."""
    from .terminal import SCREEN_COMMANDS, terminal_settings

    ctx.validate()
    hub = ctx.hub
    hub.dialog.expire()
    ctx.pending_setting = hub.dialog.settings.pop(hub.dialog.key(ctx), None)
    phrase = profiles.normal(text).removeprefix("bitte ")
    room = ctx.source.startswith("term/")
    if not ctx.booking:
        request = voice_settings.parse(text) or self_help.parse(text)
        if room and (phrase in SCREEN_COMMANDS or request):
            if request and request.kind in ("personal", "confirm", "change", "invalid"):
                return voice_settings.handle(ctx, None, request)
            return await terminal_settings(ctx, text, bool(ctx.station and ctx.station.get("feed")))
        if request:
            return await commands.help_reply(hub, ctx, text, request, False)
    intent = commands.parse(text)
    if ctx.booking and intent.name != "booking":
        return "Keine Buchung vorgenommen. Bitte den neuen Befehl einzeln wiederholen."
    if not ctx.booking:
        intent = follow_up(ctx, text) or intent
    if not explicit(ctx, intent):
        return None
    ctx.reference = routing.begin(ctx, text)
    direct.bind(ctx, intent)
    answer = await commands.execute(hub, ctx, intent, text=text)
    ctx.check()
    if intent.name in dialog.READ:
        routing.remember(ctx, ("read", intent))
    return answer
