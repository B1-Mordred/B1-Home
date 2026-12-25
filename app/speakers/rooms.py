"""Deterministic local room answers and single-use reminders. Never sent to a language model."""

from datetime import datetime
import re
import time

from .. import personal
from ..cameras import situations
from . import dialog, profiles

REPORT_RIGHTS = {"reports", "files", "context", "scene"}


def reports_allowed(ctx):
    return REPORT_RIGHTS.issubset(ctx.rights) and all(
        ctx.hub.front.desk.policy.limit(ctx.project, t, ctx.cap) >= 3 for t in ("plan", "files")
    )


def parse(simple):
    query = profiles.normal(simple)
    if query in {
        "welche räume sind belegt",
        "wo ist jemand",
        "wo ist jemand zu sehen",
        "wie ist die anwesenheit",
    }:
        return "presence", ""
    if query in {
        "was ist in den räumen passiert",
        "was ist passiert",
        "gibt es raumhinweise",
        "was war ungewöhnlich",
    }:
        return "events", ""
    if query in {"guten morgen", "guten morgen jarvis", "mein morgenüberblick"}:
        return "morning", ""
    if query in {
        "was liegt hier für mich vor",
        "lies die zusammenfassung vor",
        "was wolltest du mir sagen",
        "lies meine erinnerung vor",
    }:
        return "recall", ""
    marker = re.fullmatch(
        r"merke dir (?:(?:der|die|das|mein|meine|meinen|den) )?(\w{2,36}) (?:liegt |steht )?((?:auf|in|neben|unter|hinter|vor|am|im|bei) .{2,68})",
        query,
    )
    if marker:
        if marker[1] in ("person", "personen", "besucher", "gast"):
            raise ValueError()
        return "mark", marker.groups()
    found = re.fullmatch(
        r"(?:wo (?:ist|liegt|steht|war)|wo hast du|suche) (?:(?:der|die|das|mein|meine|meinen|den) )?([\w -]{2,52}?)(?: zuletzt gesehen| gesehen)?",
        query,
    )
    if found:
        if found[1] in ("person", "personen", "besucher", "gast"):
            raise ValueError()
        label = next((k for k in situations.OBJECTS if k.casefold() == found[1]), None)
        if label or (
            query.startswith(
                (
                    "wo ist mein",
                    "wo liegt mein",
                    "wo steht mein",
                    "wo ist der ",
                    "wo ist die ",
                    "wo ist das ",
                )
            )
            and " " not in found[1]
        ):
            return "locate", label or found[1]
    found = re.fullmatch(
        r"(?:(?:die zusammenfassung |lies (?:sie|das) )?erst|erinnere mich) (?:in der|im|in) (.{1,48}?)(?: daran| an (.{2,100}))?",
        query,
    )
    if found:
        return "defer", found.groups()
    if re.search(r"\b(?:anwesenheit|raumhinweise?|gesichtserkennung|raumwechsel|gesichtsprofil)\b", query):
        raise ValueError()
    return None


def access(ctx):
    ctx.check()
    if not ctx.ident or "scene" not in ctx.rights:
        raise ValueError()
    h = ctx.hub
    for tool in ("cameras", "vision", "speakers"):
        h.front.desk.policy.require(ctx.project, tool, 3, ctx.cap)
    rooms = h.front.rooms
    if not rooms.enabled:
        raise ValueError()
    if ctx.stream:
        scope = ctx.stream.grant.scope
    elif h.stations.config:
        scope = h.stations.scope()
    else:
        scope = rooms.scope(h.owner)
    return [
        v
        for v in situations.observations(rooms, scope, time.monotonic())
        if v.grant.cap >= 3
        and "scene" in ctx.person.rights.get("cam/" + v.grant.device, ())
        and ctx.person.cap("cam/" + v.grant.device) >= 3
    ]


def matching(ctx, rows):
    if not ctx.stream or not dialog.Dialogue.allowed(ctx):
        return None
    item = ctx.hub.dialog.deferred.get((ctx.project, ctx.ident))
    if not item or item["until"] <= time.monotonic() or item["to"] != ctx.stream.scene.key:
        return None
    both = {v.key for v in rows if "link" in v.flags}
    if not {item["from"], item["to"]} <= both:
        return None
    if not ctx.stream.scene.single_person():
        return None
    if item.get("report") and not reports_allowed(ctx):
        return None
    return item


def hint(ctx):
    if not ctx.stream or "scene" not in ctx.rights or not ctx.hub.dialog.deferred:
        return ""
    item = matching(ctx, access(ctx))
    if (
        item
        and not item["notified"]
        and not situations.quiet(ctx.stream.grant.quiet, datetime.now(personal.ZONE).hour)
    ):
        item["notified"] = True
        return " Hier liegt eine persönliche Erinnerung für dich vor."
    return ""


def respond(ctx, action, arg):
    from .commands import Intent

    rows = access(ctx)
    d = ctx.hub.front.desk
    now = time.monotonic()
    key = (ctx.project, ctx.ident)
    if action == "presence":
        found = [dialog.safe(v.grant.room, 48) for v in rows if v.count]
        if found:
            return "Anwesenheit erkannt in " + ", ".join(sorted(set(found))) + "."
        return (
            "Aktuell keine Person sicher erkannt."
            if any(v.count == 0 for v in rows)
            else "Keine aktuelle Anwesenheitsinformation."
        )
    if action == "events":
        events = sorted(
            (
                (stamp, v.grant.room, text)
                for v in rows
                for stamp, kind, text in v.events_for(rows)
                if kind in {"unusual", "link"}
            ),
            reverse=True,
        )
        return (
            ". ".join(
                f"{dialog.safe(room, 48)} vor {int(now - t)} Sekunden. {dialog.safe(text, 100)}"
                for t, room, text in events[:2]
            )
            or "Keine aktuellen Raumhinweise."
        )
    if action == "locate":
        marked = ctx.hub.dialog.places.get((*key, arg.casefold()))
        if marked and marked[0] > now and dialog.Dialogue.allowed(ctx):
            source = next((v for v in rows if v.key == marked[1] and "locate" in v.flags), None)
            if source:
                return "Deine Ortsnotiz. " + dialog.safe(source.grant.room, 48) + ", " + marked[2] + "."
        found = sorted(
            [(v.sightings[arg][0], v.grant.room, v.sightings[arg]) for v in rows if arg in v.sightings],
            reverse=True,
        )
        if not found:
            return "Dazu gibt es keine aktuelle bestätigte Sichtung."
        t, room, (_, pos, _, n) = found[0]
        prefix = "Mehrere mögliche Treffer. " if n > 1 or len(found) > 1 else ""
        return (
            f"{prefix}{arg} zuletzt in {dialog.safe(room, 48)}, {pos} im Bild, vor {int(now - t)} Sekunden."
        )
    if not ctx.stream or ctx.stream.scene not in rows or not ctx.stream.scene.single_person():
        raise ValueError()
    if action == "mark":
        if not dialog.Dialogue.allowed(ctx) or "locate" not in ctx.stream.flags:
            raise ValueError()
        name, place = arg
        if dialog.safe(name + " " + place, 120) == "Inhalt gesperrt":
            raise ValueError()
        places = ctx.hub.dialog.places
        if len(places) >= 64:
            raise ValueError()
        places[(*key, name)] = (now + 900, ctx.stream.scene.key, place)
        return "Ortsnotiz für diese Verbindung vorgemerkt. Sie verfällt nach spätestens 15 Minuten."
    if action == "morning":
        if "calendar" not in ctx.rights:
            raise ValueError()
        d.policy.require(ctx.project, "calendar", 3, ctx.cap)
        agenda = dialog.read(ctx, Intent("calendar", 3, "calendar", "next"))
        answer = "Guten Morgen, " + dialog.safe(ctx.person.name, 36) + ". " + agenda
        if (
            reports_allowed(ctx)
            and "link" in ctx.stream.flags
            and dialog.Dialogue.allowed(ctx)
            and key not in ctx.hub.dialog.deferred
        ):
            report = d.db.execute(
                """SELECT id,created FROM plans WHERE project=? AND status='Abgeschlossen'
                              AND result<>'' AND created>=? ORDER BY created DESC,id DESC LIMIT 1""",
                (ctx.project, int(time.time()) - 86400),
            ).fetchone()
            if report:
                # Pass a reference only. Re-read after the next speaker and room checks.
                ctx.hub.dialog.deferred[key] = {
                    "from": ctx.stream.scene.key,
                    "to": ctx.stream.scene.key,
                    "until": now + 180,
                    "report": tuple(report),
                    "notified": True,
                }
                answer += " Ein Auftrag der letzten 24 Stunden ist fertig. Soll ich den Auszug hier oder in einem anderen Raum vorlesen?"
        return answer[:380]
    if not dialog.Dialogue.allowed(ctx) or "link" not in ctx.stream.flags:
        raise ValueError()
    if action == "defer":
        room, note = arg
        matches = [
            v
            for v in rows
            if v is not ctx.stream.scene
            and "link" in v.flags
            and "context" in ctx.person.rights.get("cam/" + v.grant.device, ())
            and profiles.normal(v.grant.room) == room
            and v.grant.room != ctx.stream.grant.room
        ]
        if len(matches) != 1:
            raise ValueError()
        if not note:
            offer = matching(ctx, rows)
            if offer and offer.get("report") and offer["from"] == offer["to"]:
                if not REPORT_RIGHTS.issubset(ctx.person.rights.get("cam/" + matches[0].grant.device, ())):
                    raise ValueError()
                offer.update(to=matches[0].key, notified=False)
                return "Ich erinnere dich dort bei deiner nächsten Ansprache an das Ergebnis."
            previous = ctx.hub.dialog.history_for(ctx)
            if not previous:
                raise ValueError()
            note = previous[-1]["content"]
        cleaned = dialog.safe(note, 300)
        if cleaned == "Inhalt gesperrt":
            raise ValueError()
        ctx.hub.dialog.deferred[key] = {
            "from": ctx.stream.scene.key,
            "to": matches[0].key,
            "until": now + 180,
            "note": cleaned,
            "notified": False,
        }
        return "Ich erinnere dich dort bei deiner nächsten Ansprache innerhalb von drei Minuten."
    if action == "recall":
        item = matching(ctx, rows)
        if item:
            del ctx.hub.dialog.deferred[key]
            if item.get("report"):
                row = d.db.execute(
                    """SELECT result FROM plans WHERE project=? AND id=? AND created=?
                                     AND status='Abgeschlossen'""",
                    (ctx.project, *item["report"]),
                ).fetchone()
                if not row or not row[0]:
                    return "Das Ergebnis ist nicht mehr verfügbar."
                return "Auszug aus dem Auftrag. " + dialog.safe(row[0], 280)
            return "Deine Erinnerung. " + item["note"]
        return "Für dich liegt hier nichts vor."
    raise ValueError()
