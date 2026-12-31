"""Only explicit, unambiguous German phrases can prepare a switch."""
import re
import time

NAME = r"(?:die )?(?:steckdose|shelly|zwischenstecker) ([\wäöüß .()-]{1,60})"


def parse(text):
    text = " ".join(text.casefold().strip().rstrip(".!?").split()).removeprefix("bitte ")
    digits = {"eins":"1","zwei":"2","drei":"3","vier":"4","fünf":"5","sechs":"6","sieben":"7","acht":"8"}
    text = re.sub(r"\bkanal (\w+)\b", lambda m: "kanal " + digits.get(m[1], m[1]), text)
    if m := re.fullmatch(r"(?:dimme? |stelle? )?shelly ([\w .()-]{1,60}) auf ([1-9]\d?|100) ?(?:%|prozent)", text):
        return ("dim"+m[2], m[1])
    if m := re.fullmatch(r"(?:was|wie viel(?: strom)?) hat (?:der |die |das )?(?:steckdose |shelly )?([\w .()-]{1,60}) (heute|diese woche|diesen monat) verbraucht", text):
        return ({"heute": "today", "diese woche": "week", "diesen monat": "month"}[m[2]], m[1])
    if m := re.fullmatch(r"(?:schalte?|mach(?:e)?) " + NAME + r" (an|ein|aus)", text):
        return ("off" if m[2] == "aus" else "on", m[1])
    if m := re.fullmatch(r"(?:wie viel (?:strom )?verbraucht|was verbraucht|wie viel watt zieht|"
                         r"wie ist der status von|status(?: von)?|verbrauch(?: von)?) " + NAME, text):
        return ("read", m[1])
    if m := re.fullmatch("ist " + NAME + r" (?:an|ein|aus|eingeschaltet|ausgeschaltet)", text):
        return ("read", m[1])


async def handle(hub, ctx, intent):
    from ..speakers import privacy
    if (ctx.previous or ctx.overlap or ctx.short or ctx.unsafe_transcript or ctx.booking
            or not ctx.ident or privacy.shared_room(ctx) or ctx.source.startswith("term/")
            or not re.fullmatch(r"on|off|read|today|week|month|dim(?:[1-9][0-9]?|100)", intent.arg)):
        raise ValueError()
    ctx.check()
    desk, p = hub.front.desk, ctx.project
    driver = desk.tuya if intent.name == "tuya" else desk.shelly
    matches = [r for r in driver.rows(p)
               if intent.value in (r["name"].casefold(), (r["name"]+" im "+r["room"]).casefold())]
    if not matches and intent.arg in ("month", "week", "today"):
        names = driver.labels(p)
        matches = [r for r in driver.rows(p)
                   if r["key"].split(":")[0] in ("switch", "pm1", "em1", "em", "light")
                   and names[r["id"]][0].casefold() == intent.value]
    if len(matches) != 1:
        return f"Bitte den eindeutigen {driver.title}-Namen, gegebenenfalls mit Kanalnummer und Raum, nennen."
    r = matches[0]
    permit = desk.rights.command(ctx, driver.kind, r, ctx.check)
    if intent.arg in ("month", "week", "today"):
        from .energy import summary
        driver.check(p, r, permit)
        history = desk.house.items(p, driver.history_kind).get(r["device"], {})
        return r["name"] + " · " + summary(history, desk.house.clock(), intent.arg)
    if intent.arg == "read":
        return await driver.command(p, r, permit)
    if len(hub.pending) >= 6:
        raise ValueError()
    draft = {"project": p, "private": False}
    args = {"verb": "set", "value": {"device": r["device"], "on": intent.arg == "on"}}
    if intent.arg.startswith("dim"):
        args = {"verb": "dim", "value": {"device": r["device"], "brightness": int(intent.arg[3:])}}
    result = await driver.request(p, draft, args, permit=permit)
    permit.check(r)
    hub.pending[result["token"]] = (ctx, draft, result["preview"], time.monotonic()+60)
    return "Schaltvorschlag am B1 unter Stimmen innerhalb einer Minute prüfen und mit Anmeldecode bestätigen."
