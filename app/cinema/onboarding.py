"""Owner session and verified, expiring speech turns for the local setup wizard."""

import re
import secrets
import time

from .. import authority
from . import display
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


def candidates(d, p, session=None):
    directory = d.discovery
    if not directory.enabled:
        return "disabled", []
    if session is None and directory.level(p, "media") < 3:
        return "locked", []
    state = directory.state(p, media_setup=session)
    if state["status"] != "ready":
        return state["status"], []
    return "ready", [
        v["id"] for v in state["devices"]
        if (v["kind"] == "media" or v.get("receiver")) and v["online"] and v["via"] in ("SSDP", "mDNS")
    ]


def allowed(d, p, session=None):
    return candidates(d, p, session)[1]


def profiles(d, p, session):
    # Assigning a source does not open a voice input or change its runtime limits.
    if (not d.front.speakers.available or
            d.policy.limit(p, "speakers") < 3 and not d.device_admin(p, session)):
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
    owner = a.setup()
    action = data["action"]
    if action == "unlock":
        try:
            authority.credentials(d.front, data.get("code", ""))
        except ValueError as exc:
            raise Problem(
                "Anmeldecode prüfen. Nach mehreren Fehlversuchen bitte eine Minute warten."
            ) from exc
        s.pop("mediaProfiles", None)
        s.pop("mediaCatalogs", None)
        s["mediaGrant"] = (p, a.epoch, a.generation, owner, time.monotonic() + 300,
                           secrets.token_urlsafe(24), a.admin)
        return {"grant": s["mediaGrant"][5]}
    grant = s.get("mediaGrant")
    if (
        not grant
        or grant[:4] != (p, a.epoch, a.generation, owner)
        or grant[4] <= time.monotonic()
        or data.get("grant") != grant[5]
        or grant[6] is not a.admin
    ):
        raise Problem("Einrichtungsfreigabe abgelaufen. Bitte erneut anmelden.")
    if action == "lock":
        s.pop("mediaGrant", None)
        s.pop("mediaProfiles", None)
        s.pop("mediaCatalogs", None)
        return {}
    args = data.get("args", {})
    if not isinstance(args, dict) or action not in (
        "pair",
        "probe",
        "discover",
        "overview",
        "catalog",
        "register",
        "rights",
        "remove",
        "test",
        "plexLogin",
        "plexServers",
    ):
        raise ValueError()
    # A retained media ticket is valid only for its originally verified scope.
    devices_only = a.devices_only()
    if devices_only and (action in ("plexLogin", "plexServers", "catalog")
                         or action in ("register", "rights", "remove") and args.get("group") != "targets"
                         or args.get("clearVoices")):
        raise ValueError()
    if action == "discover":
        args = {"allowed": allowed(d, p, s if owner else None)}
    if action in ("register", "rights"):
        ids = args.get("voices", [])
        visible = set() if devices_only else {v["id"] for v in profiles(d, p, s)}
        if not isinstance(ids, list) or not set(ids) <= visible:
            raise ValueError()
        args["voices"] = sorted(set(ids))
        if action == "rights":
            if s.get("mediaProfiles", visible) != visible:
                raise Problem("Sprachfreigaben geändert. Bitte die Übersicht erneut öffnen.")
            # Never infer revocation from a profile the editor could not display.
            args["visibleVoices"] = sorted(visible)
        if args.get("ticket") and args["group"] == "targets":
            args["allowed"] = allowed(d, p, s if owner else None)
    def recheck():
        if a.setup() != owner or s.get("mediaGrant") is not grant or grant[4] <= time.monotonic():
            raise ValueError()

    if action == "catalog":
        if not d.manual_setup_eligible(p, s):
            raise ValueError()
        answer = await service.catalogs.configure(a, args, recheck)
        recheck()
        return answer
    if action == "remove" and args.get("group") == "targets":
        current = await service._rpc(a, "state")
        recheck()
        (removed,) = [t for t in current["targets"] if t["id"] == args["id"]]
    if action in ("pair", "probe"):
        if set(args) != {"id"} or not isinstance(args["id"], str):
            raise ValueError()
        if action == "pair":
            # The TV can take 35 s. Keep its credentials inside the gateway until reauthorized.
            pending = await service._rpc(a, "setup", action="preparePair", scope=grant[5], args=args)
            recheck()
            answer = await service._rpc(a, "setup", action="savePair", scope=grant[5],
                                        args={"ticket": pending["ticket"], "until": grant[4]})
        else:
            answer = await service._rpc(a, "device", target=args["id"], command=action)
    else:
        if action == "test":
            await service.direct_access(a, remote=True)
            row, permit = await service.target(a, args["id"])
            recheck()
            pending = await service._rpc(a, "setup", action="prepareTest", scope=grant[5],
                                         args=dict(args, binding=row["binding"]))
            recheck()
            permit.check(row, 3)
            args = {"ticket": pending["ticket"]}
        if action in ("plexLogin", "plexServers"):
            # Reuse the same authenticated setup as for a local source. The
            # gateway still verifies its online profile and the scoped ticket.
            recheck()
        answer = await service._rpc(a, "setup", action=action, scope=grant[5], args=args)
    if action == "remove" and args.get("group") == "sources":
        service.catalogs.forget(p, args["id"])
    if action == "pair":
        d.rights.forget(p, "cinema", dict(id=args["id"], binding=answer.pop("previous")))
    if action == "remove" and args.get("group") == "targets":
        d.rights.forget(p, "cinema", removed)
    recheck()
    if action == "discover":
        status, current = candidates(d, p, s if owner else None)
        answer["discoveryStatus"] = status
        answer["devices"] = [row for row in answer["devices"]
                             if row["ref"] in current and row["ref"] in args["allowed"]]
        display.candidates(d, p, s if owner else None, answer["devices"])
    if action == "overview":
        if devices_only:
            answer = dict(devicesOnly=True, online=False, folders=[],
                          entries=[r for r in answer["entries"] if r["group"] == "targets"])
        s["mediaCatalogs"] = service.catalogs.describe(p, answer["entries"], d.manual_setup_eligible(p, s))
        display.configured([row for row in answer["entries"] if row["group"] == "targets"])
        answer["profiles"] = [] if devices_only else profiles(d, p, s)
        visible = {v["id"] for v in answer["profiles"]}
        s["mediaProfiles"] = frozenset(visible)
        for row in answer["entries"]:
            ids = row.get("voices", [])
            row["voices"] = [v for v in ids if v in visible or v == "*"]
            row["hiddenVoices"] = len(ids) != len(row["voices"])
        answer["discovery"] = d.discovery.enabled if owner else d.discovery.level(p, "media") >= 3
        answer["plexLogin"] = bool(answer["online"])
        targets = (await service._rpc(a, "state"))["targets"]
        recheck()
        available = {r["id"] for r in targets if d.rights.allowed(p, s, "cinema", r)
                     and (a.admin or d.policy.view(p)["level"] >= 3)}
        for entry in answer["entries"]:
            entry["canTest"] = entry["group"] == "targets" and entry["id"] in available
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
                pending = await request("preparePair", id=saved["id"])
                check()
                answer = await request("savePair", ticket=pending["ticket"], until=turn["expires"])
                d.rights.forget(p, "cinema", dict(id=saved["id"], binding=answer["previous"]))
            except Problem:
                return "Der Samsung ist registriert. Bitte wiederhole die Kopplung in der Mediathek."
        try:
            await service.call(a, "device", target=saved["id"], command="probe")
            check()
        except Problem:
            return "Das Gerät ist registriert. Den Wiedergabeempfänger konnte ich nicht bestätigen."
        what = "einen kurzen Testton" if turn["audio"] else "ein kurzes Testbild"
        return keep(
            "test",
            f"{name} im Raum {turn['room']} ist verbunden. Soll ich {what} abspielen? Sage „Test starten“.",
        )
    if turn["stage"] == "test" and t in ("test starten", "testwiedergabe starten", "ja test starten"):
        row, permit = await service.target(a, turn["target"])
        check()
        prepared = await request("prepareTest", id=turn["target"], audio=turn["audio"], binding=row["binding"])
        permit.check(row, 3)
        return (await request("test", ticket=prepared["ticket"]))["text"]
    return "Kein Test gestartet."
