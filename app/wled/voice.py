"""Only explicit, complete German utterances can generate a bounded light plan."""

import json
import re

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
    target = ""
    if at := re.fullmatch(r"(.+) (?:an der|auf der|am) " + NAME, phrase):
        phrase, target = at[1], at[2]

    def intent(op, **values):
        return target, json.dumps(dict(op=op, **values))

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
            ctx.previous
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
    rows = [
        r
        for r in lights.rows(p)
        if not intent.arg or r["name"].casefold() == intent.arg
    ]
    if len(rows) != 1:
        return (
            "Bitte nenne eine eindeutige WLED-Leuchte."
            if rows
            else "Keine passende WLED-Leuchte eingerichtet."
        )
    r = rows[0]
    dev = r["device"]
    session = {"project": p, "voice": verify}
    lights.check(p, session, 2, r)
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
    result = await lights.request(p, session, {"verb": op, "value": data})
    verify()
    return result["text"]
