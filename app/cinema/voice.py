"""Direct and locally classified media commands on the verified-speaker path."""

import json
import re
import time

from . import language, onboarding
from .library import Problem, words

ORDINALS = ["ersten", "zweiten", "dritten", "vierten", "fünften"]
TRANSPORT = {
    "pausiere den film": "pause",
    "film pausieren": "pause",
    "pausiere die wiedergabe": "pause",
    "wiedergabe pausieren": "pause",
    "film weiter": "play",
    "wiedergabe fortsetzen": "play",
    "setze die wiedergabe fort": "play",
    "stoppe den film": "stop",
    "beende den film": "stop",
    "stoppe die wiedergabe": "stop",
    "wiedergabe stoppen": "stop",
}
TV = {
    "an": "wake",
    "ein": "wake",
    "aus": "off",
    "lauter": "louder",
    "leiser": "quieter",
    "stumm": "mute",
}


def seek_phrase(text):
    # A two-digit interval adjacent to letters can look like an IBAN.
    return isinstance(text, str) and re.fullmatch(
        r"(?i)(?:bitte )?spule? \d{1,3} sekunden (vor|zurück)[.!?]?", text.strip()
    )


def parse(text):
    t = language.normalized(text)
    if not language.safe(t):
        return
    if onboarding.matches(text):
        return "setup", text
    direct = _direct(t)
    if direct:
        verb = direct[0]
        if verb == "start" and (
            re.search(
                r"\b(?:plex|nas|netzlaufwerk|netzwerkspeicher|auf meinem|auf unserem|mir|uns)\b", t
            )
            or re.match(r"spiele? (?:den film |im |auf dem |in der )", t)
            or re.search(r"\bim .+ auf (?:dem|den|der|die) ", t)
        ):
            return "interpret", text
        if verb not in {"start", "list", "resume"} or not re.search(
            r"\b(?:bitte|doch|mal|gern|gerne|von plex|vom nas|aus der)\b", t
        ):
            return direct
    if language.candidate(t):
        return "interpret", text
    return direct


def _direct(t):
    if t in TRANSPORT:
        return "control", TRANSPORT[t]
    if m := re.fullmatch(r"spule? (\d{1,3}) sekunden (vor|zurück)", t):
        return "seek", str(int(m[1]) * (1000 if m[2] == "vor" else -1000))
    display = language.DISPLAY
    if m := re.fullmatch(
        rf"(?:schalte|stelle) {language.ARTICLE}({display}(?: {language.PLACE} .+?)?) (ein|an|aus|lauter|leiser|stumm)",
        t,
    ):
        return "tv", json.dumps([TV[m[2]], m[1]])
    if m := re.fullmatch(
        rf"öffne plex (?:auf {language.ARTICLE}({display}(?: {language.PLACE} .+)?)|im (.+))", t
    ):
        return "tv", json.dumps(["plex", m[1] or m[2]])
    if t in {
        "welche neuen filme gibt es",
        "zeig mir neue filme",
        "zeige mir neue filme",
        "welche filme sind neu",
    }:
        return "list", json.dumps({"kind": "movie", "order": "new"})
    if t in {"empfiehl mir einen film", "ich möchte heute abend einen film schauen"}:
        return "list", json.dumps({"kind": "movie", "order": "suggest"})
    if m := re.fullmatch(
        r"(?:suche (?:in (?:plex|der mediathek)|auf dem nas)(?: nach)?|zeige? mir filme (?:von|mit|über)) (.{1,120})",
        t,
    ):
        args = {"query": m[1]}
        if t.startswith("suche in plex"):
            args["provider"] = "plex"
        elif t.startswith("suche auf dem nas"):
            args["provider"] = "nas"
        elif t.startswith(("zeig mir filme ", "zeige mir filme ")):
            args["kind"] = "movie"
        return "list", json.dumps(args)
    if m := re.fullmatch(r"zeige? mir (.{1,45}?)[ -]filme(?: mit mindestens (\d{1,2}) punkten)?", t):
        return "list", json.dumps({"kind": "movie", "query": m[1], "rating": int(m[2] or 0)})
    if m := re.fullmatch(r"setze (?:meine letzte serie|meinen letzten film)(?: im (.+))? fort", t):
        return "resume", json.dumps(["episode" if "serie" in t else "movie", m[1]])
    if t == "schalte auf die deutsche tonspur":
        return "language", "de"
    if not t.startswith(("spiele ", "spiel ")):
        return
    explicit = t.endswith(" ab")
    kino = t.endswith((" im kinomodus", " und aktiviere den kinomodus"))
    t = t.removesuffix(" im kinomodus").removesuffix(" und aktiviere den kinomodus").removesuffix(" ab")
    german = " auf deutsch" in t
    t = t.replace(" auf deutsch", "").removesuffix(" ab")
    m = re.fullmatch(
        r"spiele? (.{1,120}?)(?: (?:auf dem|auf den|auf der|auf die|auf|im|in der) ([\w -]{1,44}))?", t
    )
    if m and (m[2] or explicit or kino or german):
        if re.search(r"\b(?:und|danach|anschließend|lösche|installiere|schalte|öffne)\b", t):
            return
        return "start", json.dumps([m[1], m[2], kino, german])


def select(targets, name, default=None):
    if not name and default:
        targets = [v for v in targets if v["id"] == default]
    elif name:
        display = language.DISPLAY
        m = re.fullmatch(rf"({display})(?: {language.PLACE} (.+))?", name.casefold())
        suffix = re.fullmatch(rf"(.+?)[ -]({display})", name.casefold())
        if m or suffix:
            screen, room = m.groups() if m else (suffix[2], suffix[1])
            targets = [
                v
                for v in targets
                if language.screen_matches(v, screen)
                and (not room or words(room) in {words(v["room"]), words(v["name"]), words(v["id"])})
            ]
        else:
            targets = [
                v for v in targets if words(name) in {words(v["name"]), words(v["room"]), words(v["id"])}
            ]
        if len(targets) > 1 and sum(t["type"] != "terminal" for t in targets) == 1:
            targets = [t for t in targets if t["type"] != "terminal"]
    if len(targets) != 1:
        raise Problem("Bitte nenne ein eindeutiges Wiedergabegerät.")
    return targets[0]


async def handle(hub, ctx, intent):
    from ..speakers import capabilities, privacy, semantic

    if (
        ctx.overlap
        or ctx.short
        or getattr(ctx, "unsafe_transcript", False)
        or getattr(ctx, "booking", None)
        or privacy.shared_room(ctx)
        or not capabilities.permitted(ctx, "cinema")
    ):
        raise ValueError()
    ctx.check()
    desk = hub.front.desk
    service = desk.cinema
    if not service.enabled:
        return "Der Mediendienst ist ausgeschaltet."
    p = ctx.project
    origin = None
    if ctx.source.startswith("term/"):
        origin = service.stations(p).get("term." + ctx.source[5:])
        if not origin:
            raise ValueError()
        session = origin["s"]
    else:
        session = hub.front.sessions.get(ctx.sid)
        if not session or session.get("project") != p:
            session = hub.front.sessions.get(hub.owner)
        if not session or session.get("project") != p:
            raise ValueError()
    a = service.access(session, ctx.ident, hub.serial, origin)
    if getattr(ctx, "written", False):
        a.typed = ctx
    if capabilities.personal_device(ctx):
        await service.direct_access(a, remote=intent.arg == "tv")
    a.check()
    key = (p, ctx.ident, ctx.channel)
    verb = intent.arg
    value = intent.value
    active_room, filters, targets = None, {}, None
    try:
        if verb == "setup":
            return await onboarding.speak(service, a, ctx, value)
        if verb == "interpret":
            if not semantic.enabled(ctx):
                return "Für freie Medienbefehle fehlt die lokale KI-Freigabe. " + language.HINT
            raw = language.normalized(value)
            if not language.safe(raw):
                raise ValueError()
            before = hub.sound.epoch
            choices = language.choices(raw)
            label = await semantic.select(ctx, value, choices)
            ctx.check()
            a.check()
            if before != hub.sound.epoch or hub.sound.muted():
                raise ValueError()
            if label not in choices:
                return language.HINT
            if label not in ("mediaSearch", "mediaSuggest"):
                targets = (await service.state(a))["targets"]
            verb, value, active_room, filters = language.resolve(raw, label, targets)
            ctx.check()
        if verb == "list":
            # Never apply an ordinal to an older search after an interrupted one.
            service.choices.pop(key, None)
            if ctx.source == "browser":
                session.pop("cinemaCue", None)
            args = json.loads(value)
            data = await service.browse(a, args)
            ctx.check()
            rows = data["items"][:5]
            if not rows:
                return "Keine passenden Medien gefunden." if not data["errors"] else data["errors"][0]
            service.choices = {k: v for k, v in service.choices.items() if v[0] > time.monotonic()}
            service.choices[key] = (time.monotonic() + 90, rows, a.epoch, a.serial)
            if ctx.source == "browser":
                session["cinemaCue"] = (time.monotonic() + 12, a, rows)
            return "Gefunden habe ich " + ", ".join(v["title"][:57] for v in rows) + "."
        if verb in {"control", "seek", "language"}:
            players = [
                v for v in service.active.values() if v.access.project == p and v.access.voice == a.voice
            ]
            if active_room:
                target = select([v.target for v in players], active_room)
                players = [v for v in players if v.target is target]
            if len(players) != 1:
                return "Keine eindeutige eigene Wiedergabe aktiv."
            v = players[0]
            if verb != "language":
                if verb == "seek":
                    return (await service.control(v, "seek", int(value), relative=True))["text"]
                return (await service.control(v, value, v.result["position"]))["text"]
            row = v.result["item"] | {"offset": v.result["position"]}
            t = v.target
            cinema, german = v.cinema, True
        else:
            if targets is None:
                targets = (await service.state(a))["targets"]
            if verb == "tv":
                op, room = json.loads(value)
                t = select([r for r in targets if op in r["actions"]], room)
                ctx.check()
                return (await service.device(a, t["id"], op))["text"]
            default = "term." + origin["name"] if origin else "browser" if ctx.source == "browser" else None
            if verb == "resume":
                kind, room = json.loads(value)
                t = select(targets, room, default)
                result = await service.browse(a, {"order": "resume", "kind": kind, **filters})
                if result.get("limited") or result["errors"]:
                    return "Die Auswahl ist unvollständig. Bitte den Titel in der Mediathek auswählen."
                items = result["items"]
                if not items:
                    return "Keine angefangene Wiedergabe gefunden."
                row = items[0]
                cinema, german = False, False
            else:
                title, room, cinema, german = json.loads(value)
                t = select(targets, room, default)
                if m := re.fullmatch(r"den (\w+) (?:film|titel|treffer)", title):
                    cached = service.choices.get(key)
                    if (
                        not cached
                        or cached[0] <= time.monotonic()
                        or cached[2:] != (a.epoch, a.serial)
                        or m[1] not in ORDINALS
                    ):
                        return "Bitte suche den Titel erneut."
                    idx = ORDINALS.index(m[1])
                    if idx >= len(cached[1]):
                        return "Diesen Treffer gibt es nicht."
                    row = cached[1][idx]
                else:
                    found = await service.browse(a, filters or {"query": title})
                    if found.get("limited") or found["errors"]:
                        return "Die Auswahl ist unvollständig. Bitte den Titel in der Mediathek auswählen."
                    exact = (
                        []
                        if "spoken" in filters
                        else [v for v in found["items"] if words(v["title"]) == words(title)]
                    )
                    if len(exact) == 1:
                        row = exact[0]
                    elif found["total"] == 1:
                        row = found["items"][0]
                    else:
                        return "Kein eindeutiger Treffer. Bitte nenne den vollständigen Titel."
        audio = 0
        if german:
            details = await service.call(a, "details", id=row["id"], source=row["source"])
            audio = next(
                (
                    i
                    for i, l in enumerate(details["audio"])
                    if l.casefold().split(" ")[0] in {"ger", "de", "deu", "deutsch", "german"}
                ),
                None,
            )
            if audio is None:
                return "Keine deutsche Tonspur ausgewiesen."
        ctx.check()
        await service.start(
            a,
            {
                "target": t["id"],
                "id": row["id"],
                "source": row["source"],
                "audio": audio,
                "mode": "convert" if german else "original",
                "position": row["offset"],
                "cinema": cinema,
                "room": t["room"],
            },
        )
        return "Start angefordert auf " + t["name"] + "."
    except Problem as exc:
        return str(exc)
