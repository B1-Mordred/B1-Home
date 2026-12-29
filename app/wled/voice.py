"""Only explicit, complete German utterances can generate a bounded light plan."""

import json
import re
import time

from ..nodes import catalog as c
from . import protocol as v

COLORS = {name.casefold(): name for name in v.COLORS if name != "aus"}
COLOR = "(" + "|".join(COLORS) + ")"
NUMBERS = dict(
    zip(
        [
            "zehn",
            "zwanzig",
            "dreissig",
            "vierzig",
            "fünfzig",
            "sechzig",
            "siebzig",
            "achtzig",
            "neunzig",
            "hundert",
        ],
        range(10, 101, 10),
    )
)
NUMBER = r"([0-9]{1,3}|" + "|".join(NUMBERS) + ")"
PERCENT = NUMBER + r" *(?:%|prozent)"
NAME = r"([a-zäöü][a-zäöü0-9 ]{0,39})"
TARGET = (
    r"(?:(?:die|das|den) )?(?:wled "
    + NAME
    + r"|([a-zäöü0-9]{0,30}(?:leuchte|lampe|lichtstreifen))|wled)"
)


def number(value):
    return NUMBERS[value] if value in NUMBERS else int(value)


def normalize_percent(text):
    """Keep 'auf 30 Prozent Warmweiß' from resembling an IBAN in the shared secret filter."""
    if (
        isinstance(text, str)
        and len(text) <= 160
        and "prozent" in text.casefold()
        and parse(text)
    ):
        return re.sub(r"(?i)\b(\d{1,3}) *prozent\b", r"\1%", text)
    return text


def parse(text):
    if not text.isprintable() or len(text) > 160:
        return
    phrase = " ".join(text.casefold().replace(",", " ").strip().rstrip(".!").split())
    phrase = (
        phrase.removeprefix("hey jarvis ")
        .removeprefix("jarvis ")
        .removeprefix("bitte ")
    )
    if re.search(r"\b(?:nicht|kein\w*|oder|statt|danach|dann|nein)\b", phrase):
        return
    phrase = re.sub(r"\bw[- ]?led\b-?", "wled ", phrase).replace("  ", " ").strip()
    if re.fullmatch(
        r"(?:(?:such|suche|finde|zeige|erkenne) (?:mir )?(?:nach )?(?:alle |neue |neuen )?|welche )?wled"
        r"(?: (?:controllern?|leuchten|geräten?|suche|erkennung))?(?: hast du gefunden| gibt es)?"
        r"(?: im (?:lokalen )?(?:netzwerk|netz|wlan))?",
        phrase.rstrip("?"),
    ):
        return "", json.dumps({"op": "discover"})
    if group := re.fullmatch(
        r"(?:starte|aktiviere) (?:die )?gruppenszene " + NAME, phrase
    ):
        if not re.search(r"\b(?:und|auch|sowie|aber)\b", group[1]):
            return "", json.dumps(dict(op="group", name=group[1]))
        return
    room = ""
    match = re.search(
        r" (?:im|in der) ([a-zäöü0-9]+(?: [a-zäöü0-9]+){0,2}?)(?= auf | (?:an|ein|aus|in [0-9]+ minuten aus)$|$)",
        phrase,
    )
    if match:
        room = match[1]
        phrase = phrase[: match.start()] + phrase[match.end() :]
    target = ""
    if at := re.fullmatch(r"(.+) (?:an der|auf der|am) " + NAME, phrase):
        phrase, target = at[1], at[2]

    def intent(op, **values):
        return target, json.dumps(dict(op=op, room=room, **values))

    if not target and (halo := re.fullmatch(r"(?:(?:dimme?|stelle?) )?(?:die |den )?halo auf " + PERCENT, phrase)):
        level = number(halo[1])
        if 1 <= level <= 100:
            target = "halo"
            return intent("dim", brightness=level)
        return
    if m := re.fullmatch(
        r"(?:starte |aktiviere )(?:(?:das|ein) )?(?:"
        + COLOR
        + r"(?:es)? )?lauflicht(?: von (unten nach oben|oben nach unten))?(?: (?:mit |auf )?"
        + PERCENT
        + r")?",
        phrase,
    ):
        cmd = {"reverse": m[2] == "oben nach unten"}
        if m[1]:
            cmd["color"] = COLORS[m[1]]
        if m[3]:
            cmd["brightness"] = number(m[3])
        return intent("chase", **cmd)
    if m := re.fullmatch(
        r"beleuchte (?:nur )?die (obere|untere) hälfte(?: (?:in )?" + COLOR + r")?",
        phrase,
    ):
        return intent("solid", half=m[1], **({"color": COLORS[m[2]]} if m[2] else {}))
    if m := re.fullmatch(
        r"(?:beleuchte |mache? )?unten " + COLOR + " und oben " + COLOR, phrase
    ):
        return intent("split", color=COLORS[m[1]], second=COLORS[m[2]])
    if m := re.fullmatch(
        r"(?:aktiviere|starte) (?:die )?(?:(?:lichtszene|wled szene) "
        + NAME
        + r"|(kinoatmosphäre))",
        phrase,
    ):
        return intent("scene", name=m[1] or m[2])
    if phrase in ("wled status", "lichtstatus"):
        return intent("view")
    if target:
        return
    if m := re.fullmatch(
        r"(?:(?:schalte|schalt|mach|mache) )?"
        + TARGET
        + r"(?: in "
        + NUMBER
        + r" minuten)? (an|ein|aus)",
        phrase,
    ):
        target = m[1] or m[2] or ""
        if m[3]:
            return intent("timer", minutes=number(m[3])) if m[4] == "aus" else None
        return intent("off" if m[4] == "aus" else "solid")
    if m := re.fullmatch(
        r"(?:stell|stelle|setz|setze|dimm|dimme) " + TARGET + r" auf (.+)", phrase
    ):
        target = m[1] or m[2] or ""
        arg = m[3].replace("warm weiss", "warmweiss")
        if value := re.fullmatch(PERCENT + r"(?: " + COLOR + r")?", arg):
            n = number(value[1])
            if value[2]:
                return intent("solid", brightness=n, color=COLORS[value[2]])
            return intent("dim", brightness=n) if n else intent("off")
        if value := re.fullmatch(
            COLOR + r"(?: (?:mit |bei |auf )?" + PERCENT + r")?", arg
        ):
            return intent(
                "solid",
                color=COLORS[value[1]],
                **({"brightness": number(value[2])} if value[2] else {}),
            )


def question(ctx, lights, *, automatic=False):
    """Offer one local device at a time to a verified administrator, never to a room at large."""
    from ..speakers import capabilities, privacy

    if (
        getattr(getattr(ctx, "person", None), "role", "") != "admin"
        or not ctx.ident
        or ctx.short
        or ctx.overlap
        or getattr(ctx, "booking", None)
        or ctx.previous
        or not capabilities.permitted(ctx, "wled")
        or privacy.shared_room(ctx)
    ):
        return ""
    ctx.check()
    p = ctx.project
    discovery = lights.discovery
    rows = discovery.unnamed(p)
    if not rows:
        return ""
    r = rows[0]
    dev = r["device"]
    if automatic and dev in discovery.announced:
        return ""
    discovery.announced.add(dev)
    now = time.monotonic()
    discovery.questions = {k: v for k, v in discovery.questions.items() if v[0] > now}
    if directory := getattr(lights.d, "discovery", None):
        directory.questions.pop((p, ctx.ident, ctx.channel), None)
    discovery.questions[(p, ctx.ident, ctx.channel)] = (
        now + 45,
        ctx.serial,
        dev,
        c.digest(r),
    )
    ctx.wled_question = True
    b = r["board"]
    kind = "RGBW" if b["white"] else "RGB"
    return f"Ich habe {r['name']} mit {b['pixels']} {kind}-Pixeln gefunden. Wie soll sie heißen und in welchem Raum ist sie?"


def label(text):
    """Narrow naming grammar, used only while a matching prompt is pending."""
    if len(text) > 112 or not text.isprintable():
        return
    words = " ".join(text.lower().replace(",", " ").strip().rstrip(".!").split())
    if re.search(
        r"\b(?:und|oder|dann|nicht|nein|keine?|aus|an|ein|abbrechen|stopp|schalte|starte|mach|stelle|dimme|system|passwort|code|wled|wie|was|warum|wer|wann|wo)\b",
        words,
    ):
        return
    m = re.fullmatch(
        r"(?:(?:nenne sie|nenn sie|sie heißt|sie heisst|sie soll) )?([a-zäöüß][a-zäöüß0-9 ]{0,39}?) (?:im|in der) ([a-zäöüß][a-zäöüß0-9 ]{0,39})",
        words,
    )
    if m:
        return (v.name(m[1]), v.name(m[2]))


def reply(ctx, text):
    from .. import pixels

    lights = getattr(getattr(ctx.hub.front, "desk", None), "wled", None)
    if not lights or not lights.enabled:
        return
    prompt = lights.discovery.questions.pop((ctx.project, ctx.ident, ctx.channel), None)
    if (
        not prompt
        or prompt[0] < time.monotonic()
        or prompt[1] != ctx.serial
        or pixels.SECRET.search(text)
    ):
        return
    if names := label(text):
        return "", json.dumps(
            {
                "op": "assign",
                "name": names[0],
                "room": names[1],
                "device": prompt[2],
                "proof": prompt[3],
            }
        )


async def handle(hub, ctx, intent):
    from ..speakers import capabilities, privacy

    lights = hub.front.desk.wled
    p = ctx.project
    cmd = json.loads(intent.value)
    op = cmd["op"]
    epoch = hub.sound.epoch

    def verify():
        ctx.check()
        if (
            (ctx.previous and not (ctx.previous == "wled" and op == "assign"))
            or ctx.overlap
            or ctx.short
            or getattr(ctx, "booking", None)
            or not ctx.ident
            or epoch != hub.sound.epoch
            or privacy.shared_room(ctx)
            or not capabilities.permitted(ctx, "wled")
            or (
                op == "timer"
                and capabilities.level(ctx, "rules", "wled", "nodes", "home") < 3
            )
        ):
            raise ValueError()

    verify()
    if not lights.enabled:
        return "Kein lokaler WLED-Dienst eingerichtet."
    discovery = lights.discovery
    if op == "group":
        house = lights.d.house
        if house.manual_level(p) < 2:
            raise ValueError()
        names = [
            name for name in house.items(p, "scene") if name.casefold() == cmd["name"]
        ]
        if len(names) != 1:
            return "Keine eindeutige Gruppenszene eingerichtet."
        result = await house.play(p, {"project": p, "voice": verify, "speaker": ctx.ident}, names[0])
        verify()
        return result["text"]
    if op == "discover":
        await discovery.refresh()
        verify()
        if prompt := question(ctx, lights):
            return prompt
        visible = [
            r["name"]
            for r in lights.rows(p)
            if lights.level(p, r) >= 2 and r["board"]["mac"] in discovery.seen
        ]
        if visible:
            return (
                "Erkannte Leuchten in diesem Projekt sind " + ", ".join(visible) + "."
            )[:360]
        if discovery.status == "disabled":
            return "Die automatische WLED-Erkennung ist ausgeschaltet."
        if discovery.status in ("error", "interface", "unavailable", "unverified"):
            return "Die WLED-Erkennung ist derzeit nicht verfügbar. Bitte prüfe unter Geräte die Verbindung."
        if discovery.status == "waiting":
            return "Die lokale WLED-Suche läuft noch."
        return "Keine neue Leuchte zugeordnet. Prüfe Geräte und das aktive Projekt."
    if op == "assign":
        if getattr(getattr(ctx, "person", None), "role", None) != "admin":
            raise ValueError()
        row = lights.get(p, cmd["device"])
        if c.digest(row) != cmd["proof"]:
            raise ValueError()
        await lights.inspect(row)
        verify()
        discovery.assign(p, row, cmd["name"], cmd["room"])
        return f"{row['name']} ist im Raum {row['room']} eingerichtet."
    room = cmd.pop("room", "")
    rows = [
        r
        for r in lights.rows(p)
        if (not intent.arg or r["name"].casefold() == intent.arg)
        and (not room or r.get("room", "").casefold() == room)
    ]

    if len(rows) != 1:
        return (
            "Bitte nenne eine eindeutige WLED-Leuchte."
            if rows
            else "Keine passende WLED-Leuchte eingerichtet."
        )
    r = rows[0]
    dev = r["device"]
    session = {
        "project": p,
        "voice": verify,
        "learnLight": (
            getattr(getattr(ctx, "person", None), "role", None) == "admin"
            and capabilities.permitted(ctx, "preferences")
            and capabilities.level(ctx, "wled", "memory", "house", "rules") >= 4
        ),
    }
    permit = lights.d.rights.voice(p, ctx.ident, "wled", r, verify)
    lights.check(p, session, 2, r, permit=permit)
    if op == "off":
        return (await lights.stop(p, dev))["text"]
    if op == "scene":
        names = [name for name in r["scenes"] if name.casefold() == cmd["name"]]
        if len(names) != 1:
            return "Dieses Lichtbild ist nicht hinterlegt."
        cmd["name"] = names[0]
    if "half" in cmd:
        cut = r["board"]["pixels"] // 2
        if not cut:
            return "Für zwei Hälften braucht die Leuchte mindestens zwei Pixel."
        cmd["start" if cmd.pop("half") == "obere" else "stop"] = cut
    if op in ("timer", "view"):
        data = dict(device=dev, **{k: v for k, v in cmd.items() if k != "op"})
    else:
        if not 1 <= cmd.get("brightness", 1) <= r["maximum"]:
            return f"Die Helligkeit muss zwischen 1 und {r['maximum']} Prozent liegen."
        data = {"device": dev, "command": cmd}
        op = "command"
    result = await lights.request(p, session, {"verb": op, "value": data}, permit=permit)
    verify()
    if op == "view" and r.get("unnamed") and (prompt := question(ctx, lights)):
        return result["text"] + " " + prompt
    return result["text"]
