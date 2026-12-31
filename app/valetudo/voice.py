"""Finite German grammar. A voice can stop, read or propose, never approve a start."""

import re
import time

from ..speakers import direct
from ..speakers.profiles import normal
from .protocol import STATES

FIXED = {
    "sauger status": "status",
    "saugroboter status": "status",
    "wo ist der saugroboter": "where",
    "zeige mir den saugroboter": "map",
    "zeige die saugerkarte": "map",
    "starte den saugroboter": "start",
    "starte die reinigung": "start",
    "sauger starten": "start",
    "sauger stopp": "stop",
    "stoppe den saugroboter": "stop",
    "stoppe die reinigung": "stop",
    "pausiere den saugroboter": "pause",
    "pausiere die reinigung": "pause",
    "schicke den saugroboter zur station": "home",
    "sauger zur station": "home",
    "leere den staubbehälter": "empty",
    "finde den saugroboter": "locate",
    "saugroboter stumm": "mute",
    "schalte den saugroboter stumm": "mute",
    "sauger stumm": "mute",
    "saugerlautstärke wiederherstellen": "restore",
    "stelle die lautstärke des saugroboters wieder her": "restore",
}


def parse(simple):
    match = re.fullmatch(r"(?:saugerlautstärke|lautstärke des saugroboters) (?:auf )?(0|[1-9][0-9]?|100) ?(?:%|prozent)", simple)
    if match:
        return "volume", match[1]
    phrase = normal(simple)
    if phrase in FIXED:
        return FIXED[phrase], ""
    match = re.fullmatch(
        r"(saug|sauge|wisch|wische|reinige) (?:bitte )?(?:(?:den|die|das|im) )?(zone )?([\w ]{1,44})",
        phrase,
    )
    if match:
        mode = "vacuum" if match[1].startswith("saug") else "mop" if match[1].startswith("wisch") else ""
        return "zone" if match[2] else "room", mode + "|" + match[3]
    match = re.fullmatch(r"(saugstufe|wassermenge) (?:auf )?(niedrig|mittel|hoch|maximal)", phrase)
    if match:
        return ("fan" if match[1] == "saugstufe" else "water"), {
            "niedrig": "low",
            "mittel": "medium",
            "hoch": "high",
            "maximal": "max",
        }[match[2]]


async def handle(hub, ctx, intent):
    from ..speakers.personal import PersonalCommand
    control = hub.front.desk.vacuum
    p = ctx.project
    if (
        ctx.previous
        or ctx.overlap
        or "vacuum" not in ctx.rights
        or ctx.cap < 3
        or not ctx.ident
        or ctx.source.startswith("term/") and not isinstance(ctx, PersonalCommand)
    ):
        raise ValueError()
    ctx.check()
    # Ambiguity must never silently select the first robot.
    (r,) = control.rows(p)
    dev = r["device"]
    op = intent.arg
    session = {"project": p, "private": False}
    if op == "stop":
        return (await control.halt(p, dev))["text"]
    if op in ("status", "where", "map"):
        permit = None
        if control.level(p, r) < 3:
            if not direct.allowed(ctx, "vacuum"):
                raise ValueError()
            permit = control.d.rights.command(ctx, "vacuum", r, ctx.check)
        state = await control.inspect(p, session, dev, False, permit=permit)
        ctx.check()
        if permit:
            permit.check(r, 3)
        if not state["ready"]:
            return "Keine aktuelle Rückmeldung."
        if op == "map" and ctx.source == "browser":
            ctx.nav = "nodes"
        room = next(
            (
                k
                for k, t in state["rooms"].items()
                if t["id"] == state["current"]
                and t["frame"] == state["frame"]
                and state["segments"].get(t["id"]) == t["name"]
            ),
            None,
        )
        battery = state["battery"]
        return (
            STATES[state["state"]]
            + ". "
            + (room + ". " if room else "Raum unbekannt. ")
            + (f"Akku {battery} Prozent." if battery is not None else "")
            + (f" Lautstärke {state['volume']} Prozent." if state.get("volume") is not None else "")
        )
    permit = control.d.rights.command(ctx, "vacuum", r, ctx.check)
    command = {"action": op}
    if op in ("mute", "volume"):
        command = {"action": "volume", "arg": 0 if op == "mute" else int(intent.value)}
    if op in ("room", "zone"):
        mode, name = intent.value.split("|", 1)
        (target,) = [key for key in r["rooms" if op == "room" else "zones"] if normal(key) == name]
        command.update(arg=target, mode=mode or None)
    elif op in ("fan", "water"):
        command["arg"] = intent.value
    if len(hub.pending) >= 6:
        raise ValueError()
    draft = await control.request(
        p, session, {"verb": "command", "value": {"device": dev, "command": command}}, permit=permit
    )
    ctx.check()
    session["deskPending"][4]["voice"] = ctx
    hub.pending[draft["token"]] = (ctx, session, draft["preview"], time.monotonic() + 60)
    return "Vorschlag am B1 unter Stimmen innerhalb einer Minute prüfen und mit Anmeldecode bestätigen."
