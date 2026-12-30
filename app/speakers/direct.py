"""Opt-in exceptions for individual, deterministic commands of one authenticated profile.

No changes to Policy, planner, models, source grants or background permissions.
A command is bound to the exact parsed Intent, never to a session or an async task.
"""
import hashlib
import json

from . import profiles


LABELS = {
    "files": "Projektwissen lesen",
    "calendar": "Kalender lesen",
    "tasks": "Aufgaben lesen",
    "card": "Aufgaben entwerfen und am B1 bestätigen",
    "adapterRead": "Aktive Werte vorlesen, Sensorbetrieb separat ab Stufe 3",
    "inventory": "Eigenen Projektbestand abfragen",
    "booking": "Einzelbuchung im Projekt nach erneuter Sprachbestätigung",
    "world": "Arbeitsstand und bestätigte Ablageorte",
    "vacuum": "Saugerstatus mit Gerätefreigabe",
    "scene": "Bereits freigegebene Raumbeobachtungen",
    "ptz": "Manuelle Bewegung einer freigegebenen Kamera",
    "initiative": "Eigeninitiative erklären",
    "delegation": "Projektstand, Entwürfe und Stopp",
    "partner": "Werkstatt und Navigation",
    "settings": "B1-Einstellungen mit Bestätigung für ganz B1",
    "preferences": "Persönliche Antwortvorlieben",
}


def tools(right):
    from .capabilities import LOCAL

    return ("memory",) if right == "preferences" else LOCAL["partner" if right == "settings" else right][1:]


def eligible(view, person, right):
    if (getattr(person, "role", None) != "admin" or person.level != 4 or person.review
            or view["level"] != 4 or view["tools"]["speakers"] != 4
            or right not in LABELS or right not in person.rights
            or profiles.REQUIRES.get(right, right) not in person.rights):
        return False
    # Disabled and observation-only tools remain closed. A normal permission
    # that already suffices should never depend on an extra opt-in.
    return 2 <= min(view["tools"][key] for key in tools(right)) < profiles.RIGHTS[right]


def selected(view, person):
    if getattr(person, "direct_epoch", -1) != view["epoch"]:
        return ()
    return tuple(r for r in person.direct if eligible(view, person, r))


def options(hub, project, person):
    view = hub.front.desk.policy.view(project)
    choices = {r: label for r, label in LABELS.items() if eligible(view, person, r)}
    if not choices:
        return None
    active = selected(view, person)
    # Discard stale forms even across a restart, a rename or a second owner window.
    state = (hub.serial, hub.direct_changes.get((project, person.ident), 0),
             project, view["epoch"], person.ident, person.name, person.rights,
             person.face_devices, list(choices), active)
    revision = hashlib.sha256(json.dumps(state).encode()).hexdigest()
    return dict(choices=choices, selected=active, revision=revision)


def change(hub, sid, project, data):
    desk = hub.front.desk
    desk.require_owner_session(project, hub.front.sessions[sid])
    person = next((v for v in hub.vault.profiles(project) if v.ident == data.get("id")), None)
    offer = options(hub, project, person)
    rights = data.get("rights")
    if (not offer or data.get("confirm") is not True or data.get("revision") != offer["revision"]
            or not isinstance(rights, list) or len(rights) > len(offer["choices"])
            or any(not isinstance(r, str) or r not in offer["choices"] for r in rights)
            or len(set(rights)) != len(rights)):
        raise ValueError()
    if set(rights) == set(offer["selected"]):
        return False
    if set(rights) - set(offer["selected"]) and desk.initiative.private(project):
        raise ValueError()
    db = hub.vault.db
    with db:
        raw, = db.execute("SELECT rights FROM voice_rights WHERE id=?", (person.ident,)).fetchone()
        stored = json.loads(raw)
        if rights:
            stored["direct"] = dict(project=project, epoch=desk.policy.view(project)["epoch"],
                                    rights=sorted(rights))
        else:
            stored.pop("direct", None)
        db.execute("UPDATE voice_rights SET rights=? WHERE id=?", (json.dumps(stored), person.ident))
    return True


def command(intent):
    """Only finite direct operations. In particular no model calls or standing rules."""
    name, arg = intent.name, intent.arg
    if name == "capabilities" and arg == "self":
        return "partner"
    if name == "nodes" and arg == "directory" and intent.value == "sensors":
        return "adapterRead"
    if name == "nav":
        return "partner"
    if name == "why":
        return "initiative"
    if name == "preference" and arg != "undo":
        return "preferences"
    if name == "mission" and arg in {"status", "draft", "stop", "panic", "offer", "continue", "usual"}:
        return "delegation"
    if name in {"files", "tasks", "calendar", "card", "ptz", "settings"}:
        return name
    if arg in {
        "inventory": ("lookup", "list", "low", "place", "properties", "again", "other",
                      "back", "choose", "help", "forecast", "shopping"),
        "booking": ("prepare", "correct", "confirm", "cancel"),
        "vacuum": ("status", "where", "map"),
        "world": ("next", "resume", "where"),
        "scene": ("presence", "events", "locate"),
    }.get(name, ()):
        return name


def verified(ctx, right):
    """Never infer identity or additional rights from a transcript or a request parameter."""
    if right not in getattr(getattr(ctx, "person", None), "direct", ()):
        return False
    from .privacy import monitored

    hub, p = ctx.hub, ctx.project
    if ctx.source.startswith("term/") or getattr(ctx, "written", False):
        from .personal import PersonalCommand
        if not isinstance(ctx, PersonalCommand):
            return False
        ctx.validate()
        return (ctx.cap >= profiles.RIGHTS[right] and right in ctx.rights
                and right in selected(hub.front.desk.policy.view(p), ctx.person))
    if (ctx.ident != ctx.person.ident or ctx.serial != hub.serial or ctx.cap < profiles.RIGHTS[right]
            or ctx.grant_version < hub.direct_changes.get((p, ctx.ident), 0)
            or right not in ctx.rights or ctx.short or ctx.overlap or ctx.unsafe_transcript
            or ctx.cancelled or hub.project != p or hub.state(ctx.sid) != "verified"
            or ctx.source not in hub.sources or hub.front.desk.initiative.private(p)):
        return False
    if hub.stations.config and ctx.source != "browser":
        if hub.stations.config["sources"].get(ctx.source, 0) < profiles.RIGHTS[right]:
            return False
    if ctx.stream and (ctx.stream.grant.cap < profiles.RIGHTS[right] or not monitored(ctx)
                       or ctx.room_epoch is None or ctx.stream.scene.presence_epoch is not ctx.room_epoch
                       or not ctx.stream.scene.single_person()):
        return False
    return right in selected(hub.front.desk.policy.view(p), ctx.person)


def bind(ctx, intent):
    right = command(intent)
    if right and verified(ctx, right):
        ctx.direct_intent = intent
        if ctx.stream:
            ctx.private_reply = True


def allowed(ctx, right):
    intent = getattr(ctx, "direct_intent", None)
    return bool(intent is not None and intent is ctx.intent and command(intent) == right
                and verified(ctx, right))
