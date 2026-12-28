"""Owner session and verified, expiring speech turns for the local setup wizard."""

import re
import secrets
import time

from .. import authority
from .library import Problem

SETUP = re.compile(
    r"\b(?:verbind\w*|koppel\w*|kopple|einrichten|einbinden|hinzufügen|"
    r"registrier\w*|richte|füge|anschliessen|anbinden)\b"
)
DEVICE = re.compile(
    r"\b(?:fernseh\w*|tv|smarttv|samsung|philips|lg|chromecast|lautsprecher|"
    r"receiver|mediengerät|plex|nas|netzlaufwerk|glotze)\b"
)
DENY = re.compile(
    r"\b(?:nicht|ohne|statt|danach|kein\w*|und|lösche|öffne|ignoriere|passwort|code|pin)\b"
)
OPTIONS = ("eins", "zwei", "drei", "vier", "fünf")
WORDS = ("adler", "anker", "birke", "delfin", "falke", "komet", "mond", "nord", "stern", "wolke")
NAMES = {"samsung": "Samsung", "dlna": "DLNA-Gerät", "cast": "Chromecast"}


def allowed(d, p):
    directory = d.discovery
    if directory.level(p, "media") < 3:
        return []
    state = directory.state(p)
    if state["status"] != "ready":
        return []
    return [
        v["id"]
        for v in state["devices"]
        if v["kind"] == "media" and v["online"] and v["via"] in ("SSDP", "mDNS")
    ]


def profiles(d, p):
    if d.policy.limit(p, "speakers") < 3 or not d.front.speakers.available:
        return []
    return [
        {"id": v.ident, "name": v.name}
        for v in d.front.speakers.vault.profiles(p)
        if "cinema" in v.rights and not v.review and v.level >= 3
    ]


def acknowledge(d, p, ref):
    if ref and ref in allowed(d, p):
        d.discovery.note(p, [ref])


async def browser(service, a, data):
    d, p, s = service.d, a.project, a.session
    a.check(3)
    d.policy.require(p, "home", 3)
    if a.voice or s is d.front.sessions.get("device"):
        raise ValueError()
    action = data["action"]
    if action == "unlock":
        try:
            authority.credentials(d.front, data.get("code", ""))
        except ValueError as exc:
            raise Problem(
                "Anmeldecode prüfen. Nach mehreren Fehlversuchen bitte eine Minute warten."
            ) from exc
        s["mediaGrant"] = (p, a.epoch, a.generation, time.monotonic() + 300, secrets.token_urlsafe(24))
        return {"grant": s["mediaGrant"][-1]}
    grant = s.get("mediaGrant")
    if (
        not grant
        or grant[:3] != (p, a.epoch, a.generation)
        or grant[3] <= time.monotonic()
        or data.get("grant") != grant[4]
    ):
        raise Problem("Einrichtungsfreigabe abgelaufen. Bitte erneut anmelden.")
    if action == "lock":
        s.pop("mediaGrant", None)
        return {}
    args = data.get("args", {})
    if not isinstance(args, dict) or action not in (
        "discover",
        "overview",
        "register",
        "rights",
        "remove",
        "test",
        "plexLogin",
        "plexServers",
    ):
        raise ValueError()
    if action == "discover":
        args = {"allowed": allowed(d, p)}
    if action in ("register", "rights"):
        ids = args.get("voices", [])
        if not isinstance(ids, list) or not set(ids) <= {v["id"] for v in profiles(d, p)}:
            raise ValueError()
        args["voices"] = sorted(set(ids))
        if args.get("ticket") and args["group"] == "targets":
            args["allowed"] = allowed(d, p)
    answer = await service.call(a, "setup", action=action, scope=grant[4], args=args)
    if s.get("mediaGrant") != grant:
        raise ValueError()
    if action == "overview":
        answer["profiles"] = profiles(d, p)
        answer["discovery"] = d.discovery.level(p, "media") >= 3
    if action == "register":
        acknowledge(d, p, answer.get("ref"))
    return answer


def matches(text):
    t = text.casefold()
    return bool(SETUP.search(t) and DEVICE.search(t) and not DENY.search(t))


def next_turn(service, ctx, text):
    key = (ctx.project, ctx.ident, ctx.channel)
    turn = service.setup_turns.get(key)
    if turn and turn["expires"] <= time.monotonic():
        service.setup_turns.pop(key, None)
        turn = None
    if turn and re.search(r"\b(?:notstopp|notstop|notaus|not aus|stoppe alles)\b", text.casefold()):
        service.setup_turns.pop(key, None)
        return False
    return bool(turn or matches(text))


async def speak(service, a, ctx, text):
    from .. import pixels
    from ..speakers import capabilities, privacy, semantic
    from ..speakers.profiles import normal

    hub = ctx.hub
    d, p = service.d, a.project
    key = (p, ctx.ident, ctx.channel)
    now = time.monotonic()
    service.setup_turns = {k: v for k, v in service.setup_turns.items() if v["expires"] > now}
    turn = service.setup_turns.pop(key, None)
    epoch = hub.sound.epoch

    def check():
        ctx.check()
        a.check()
        if (
            ctx.cap < 4
            or ctx.person.role != "admin"
            or ctx.short
            or ctx.overlap
            or privacy.shared_room(ctx)
            or getattr(ctx, "unsafe_transcript", False)
            or getattr(ctx, "booking", None)
            or getattr(ctx, "target", None)
            or ctx.source.startswith("cam/")
            or hub.sound.epoch != epoch
            or hub.sound.muted()
            or not all(capabilities.permitted(ctx, k) for k in ("settings", "cinema", "nodes"))
            or capabilities.level(ctx, "home", "cinema", "speakers", "nodes") < 3
        ):
            raise ValueError()

    check()
    if not text.isprintable() or len(text) > 300 or pixels.SECRET.search(text):
        raise ValueError()
    t = normal(text).removeprefix("bitte ")
    if t in ("abbrechen", "abbruch", "nein", "stopp", "nicht verbinden", "nein danke") or DENY.search(t):
        return "Einrichtung abgebrochen."
    if turn and (
        turn["epoch"] != a.epoch
        or turn["serial"] != hub.serial
        or turn["s"] is not a.session
        or turn["generation"] != a.generation
    ):
        raise ValueError()
    if not turn:
        if not matches(text):
            return "Bitte starte die Geräteeinrichtung erneut."
        turn = {
            "scope": secrets.token_urlsafe(24),
            "epoch": a.epoch,
            "serial": hub.serial,
            "s": a.session,
            "generation": a.generation,
            "stage": "start",
            "audio": bool(re.search(r"\b(?:receiver|lautsprecher)\b", t)),
        }

    def keep(stage, answer):
        check()
        service.setup_turns[key] = dict(turn, expires=time.monotonic() + 90, stage=stage)
        return answer

    async def request(action, **args):
        check()
        result = await service.call(a, "setup", action=action, scope=turn["scope"], args=args)
        check()
        return result

    if turn["stage"] == "start":
        source = bool(re.search(r"\b(?:nas|netzlaufwerk|plex)\b", t))
        if semantic.enabled(ctx):
            label = "mediaAddSource" if source else "mediaConnect"
            choice = await semantic.select(ctx, text, [label])
            check()
            if choice != label and not re.fullmatch(
                r"(?:verbinde|kopple|koppel) (?:meinen?|den|das) (?:fernseher|tv|samsung|lautsprecher|receiver)",
                t,
            ):
                return "Bitte sage eindeutig, welches Mediengerät du verbinden möchtest."
        elif not re.match(r"(?:verbinde|kopple|koppel|richte|füge|registriere)\b", t):
            return "Bitte sage zum Beispiel „Verbinde meinen Fernseher“."
        if source:
            if ctx.source == "browser":
                a.session["mediaSetupCue"] = (time.monotonic() + 15, a, "plex" if "plex" in t else "nas")
            return "Bitte bestätige die Quelle in der Mediathek unter Gerät oder Quelle hinzufügen. Zugangsdaten gehören nur in den Browser."
        devices = (await request("discover", allowed=allowed(d, p)))["devices"]
        for brand in ("samsung", "philips", "lg", "chromecast"):
            if re.search(rf"\b{brand}\b", t):
                devices = [
                    v
                    for v in devices
                    if brand
                    in " ".join((v["manufacturer"], v["model"], v["name"], NAMES[v["type"]])).casefold()
                ]
                break
        if not devices or len(devices) > 5:
            return "Kein eindeutiges neues Gerät gefunden. Bitte prüfe die Geräteliste in der Mediathek."
        turn["devices"] = devices
        if len(devices) > 1:
            options = ", ".join(f"{OPTIONS[i]} {NAMES[v['type']]}" for i, v in enumerate(devices))
            if len({v["type"] for v in devices}) < len(devices):
                return "Mehrere gleichartige Geräte gefunden. Bitte wähle das passende Modell in der Mediathek aus."
            return keep("select", f"Ich habe mehrere Geräte gefunden. {options}. Bitte sage die Nummer.")
        turn["device"] = devices[0]
    elif turn["stage"] == "select":
        m = re.fullmatch(r"(?:gerät |nummer )?(\w+)", t)
        if not m or m[1] not in OPTIONS or OPTIONS.index(m[1]) >= len(turn["devices"]):
            return "Auswahl unklar. Einrichtung abgebrochen."
        turn["device"] = turn["devices"][OPTIONS.index(m[1])]
    device = turn["device"]
    mode = device["type"]
    name = NAMES[mode]
    if turn["stage"] in ("start", "select"):
        return keep("room", f"Ich habe ein neues Gerät gefunden, {name}. In welchem Raum steht es?")
    if turn["stage"] == "room":
        room = re.sub(
            r"^(?:(?:der fernseher|er|es|das gerät) steht |steht )?(?:im |in der |in dem |raum )?", "", t
        )
        if (
            not re.fullmatch(r"[a-zäöü][a-zäöü0-9 -]{1,39}", room)
            or len(room.split()) > 3
            or re.search(
                r"\b(?:ja|nein|öffne|starte|spiele|schalte|bestätige|verbinde|abbrechen|bitte)\b", room
            )
        ):
            return "Raum unklar. Einrichtung abgebrochen."
        turn["room"] = room.title()
        turn["phrase"] = "verbinden " + secrets.choice(WORDS) + " " + secrets.choice(WORDS)
        extra = (
            " Lokale Fernbedienung unverschlüsselt. Bestätige danach am TV." if mode == "samsung" else ""
        )
        return keep(
            "approve",
            f"{name} im Raum {turn['room']} für dein Profil registrieren?{extra} Sage „{turn['phrase']}“ oder „Abbrechen“.",
        )
    if turn["stage"] == "approve":
        if t != turn["phrase"]:
            return "Bestätigung stimmt nicht. Nichts gespeichert."
        saved = await request(
            "register",
            group="targets",
            type=mode,
            name=name,
            room=turn["room"],
            voices=[ctx.ident],
            ticket=device["ticket"],
            allowed=allowed(d, p),
        )
        turn["target"] = saved["id"]
        acknowledge(d, p, saved.get("ref"))
        if mode == "samsung":
            try:
                await service.call(a, "device", target=saved["id"], command="pair")
                check()
            except Problem:
                return "Der Samsung ist registriert. Bitte wiederhole die Kopplung in der Mediathek."
        try:
            await service.device(a, saved["id"], "probe")
        except Problem:
            return "Das Gerät ist registriert. Den Wiedergabeempfänger konnte ich nicht bestätigen."
        what = "einen kurzen Testton" if turn["audio"] else "ein kurzes Testbild"
        return keep(
            "test",
            f"{name} im Raum {turn['room']} ist verbunden. Soll ich {what} abspielen? Sage „Test starten“.",
        )
    if turn["stage"] == "test" and t in ("test starten", "testwiedergabe starten", "ja test starten"):
        return (await request("test", id=turn["target"], audio=turn["audio"]))["text"]
    return "Kein Test gestartet."
