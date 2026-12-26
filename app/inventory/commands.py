"""Bounded local inventory grammar. Neither model answers nor tools can confirm a posting."""
import re
import secrets
import time

from . import Problem, key, place
from ..delegation.spec import clean
from ..speakers import capabilities, profiles

NUMBERS = {name: n for n, name in enumerate(
    "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn "
    "siebzehn achtzehn neunzehn zwanzig".split())}
NUMBERS.update(ein=1, eine=1, einen=1, dreissig=30, vierzig=40, fünfzig=50, hundert=100)
PREFIX = re.compile(r"^(?:(?:hey )?jarvis )?(?:bitte )?")
CONFIRM = "ich bestätige die buchung"


def parse(text):
    """Recognize private inventory questions before public search, including invalid requests."""
    simple = PREFIX.sub("", key(text))
    if simple.startswith(CONFIRM) or simple in {"buchung abbrechen", "inventarbuchung abbrechen"}:
        return "booking", "confirm" if simple.startswith(CONFIRM) else "cancel", simple
    if re.match(r"^(?:inventar )?(?:buche? |lagere? |entnimm |verbrauche |verschiebe? .+ von .+ nach )", simple):
        return "booking", "prepare", text
    if simple in {"was fehlt im inventar", "was ist knapp", "was ist im inventar knapp",
                  "was muss ich nachkaufen", "inventar fehlmengen", "mindestbestände", "was fehlt im lager"}:
        return "inventory", "low", ""
    if simple in {"inventar", "mein inventar", "zeige mein inventar", "öffne inventar", "zeige mir das inventar",
                  "was ist im inventar", "öffne das inventar", "lagerbestand"}:
        return "inventory", "list", ""
    if match := re.fullmatch(r"(?:inventar (?:in|im)|was lagert (?:in|im)|was ist im inventar (?:in|im)) (.+)", simple):
        return "inventory", "place", match[1]
    for pattern in (
        r"(?:suche? |finde )?(?:im )?(?:inventar|lagerbestand|bestand)(?: von| für| nach)? (.+)",
        r"wie (?:viele?|viel) (.+?) (?:habe ich|haben wir|sind|ist)(?: noch)?(?: auf lager| im lager| im inventar| vorrätig| übrig| vorhanden)?",
        r"(?:habe ich|haben wir) (?:noch )?(.+?) (?:auf lager|im lager|im inventar|vorrätig|übrig)",
        r"wo (?:ist|liegt|sind|liegen|finde ich) (?:(?:mein|meine|der|die|das) )?(.+?) (?:im inventar|im lager)",
        r"wo (?:lagert|lagern|finde ich im inventar) (?:(?:mein|meine|der|die|das) )?(.+)",
        r"wo (?:ist mein|ist meine|liegt mein|liegt meine|sind meine|liegen meine) (.+)",
        r"wie (?:hoch|gross) ist (?:der )?(?:lager)?bestand (?:von |an )?(.+)",
    ):
        if match := re.fullmatch(pattern, simple):
            return "inventory", "lookup", match[1]
    if re.search(r"\b(?:inventar\w*|lagerbestand|mindestbestand|bestandsbuchung)\b", simple):
        return "inventory", "help", ""
    return None


def find(items, query):
    def norm(text):
        return re.sub(r"(?<=[a-z]) +(?=\d)", "", key(text))
    needle = norm(query)
    matches = [r for r in items if needle in (norm(r["code"]), norm(r["name"]))]
    if not matches:
        raise Problem("Kein passender Eintrag. Bitte genauen Artikelnamen oder Code nennen.")
    if len(matches) != 1:
        raise Problem("Mehrere Artikel passen. Bitte einen eindeutigen Artikelcode nennen.")
    return matches[0]


def answer(inv, p, op, query):
    inv.ensure(p, 1)
    if op in ("prepare", "confirm", "cancel"):
        return "Buchungen bitte im Inventar oder mit freigegebener Stimmprüfung bestätigen."
    if op == "help":
        return "Sag zum Beispiel „Inventar M3-Schrauben“ oder „Was fehlt im Inventar?“."
    rows = list(inv.items(p))
    if op == "list":
        return f"{len(rows)} aktive Artikel. {sum(bool(r['missing']) for r in rows)} unter Mindestbestand."
    if op == "low":
        low = [f"{r['name']} · {r['missing']} {r['unit']}" for r in rows if r["missing"]]
        if not low:
            return "Kein Mindestbestand unterschritten." if rows else "Noch keine Artikel im Inventar."
        return "Fehlmengen bis zum Mindestbestand. " + ", ".join(low[:3]) + (f" und {len(low)-3} weitere Positionen." if len(low)>3 else ".")
    if op == "place":
        clean(query, 100)
        found = [f"{r['name']} · {n} {r['unit']}" for r in rows
                 for location, n in r["bins"].items() if key(location) == key(query)]
        if not found:
            return "Für diesen Lagerort ist kein Bestand erfasst."
        return "Hier lagern " + ", ".join(found[:3]) + (f" und {len(found)-3} weitere Positionen." if len(found)>3 else ".")
    if op != "lookup":
        raise ValueError()
    clean(query, 120)
    item = find(rows, query)
    locations = [f"{k} · {v}" for k, v in item["bins"].items()]
    result = f"{item['name']} · {item['stock']} {item['unit']}."
    if locations:
        result += " Lagerorte " + ", ".join(locations[:3]) + (" und weitere." if len(locations)>3 else ".")
    if item["missing"]:
        result += f" Fehlmenge bis zum Mindestbestand · {item['missing']} {item['unit']}."
    return result


def booking(inv, p, text):
    # Parse the original number without normalizing punctuation, signs or decimal points away.
    s = re.sub(r"^(?:(?:hey )?jarvis,? )?(?:bitte )?(?:inventar[:,]? )?", "",
               " ".join(text.casefold().strip().rstrip(".!?").split()))
    match = re.fullmatch(r"(buche?|lagere?|verschiebe?|entnimm|verbrauche) (\w+) (.+)", s)
    if not match:
        raise Problem("Bitte eine ganze Menge, Artikel und Buchungsrichtung nennen.")
    verb, number, phrase = match.groups()
    qty = int(number) if re.fullmatch("[0-9]{1,7}", number) else NUMBERS.get(number)
    if not qty or qty > 1000000:
        raise Problem("Bitte eine positive ganze Menge nennen.")
    target = ""
    if verb.startswith(("lager", "verschieb")):
        m = re.fullmatch(r"(.+?) von (.+?) nach (.+?)(?: um)?", phrase)
        if not m:
            raise Problem("Bitte Ausgangsort und Zielort nennen.")
        op = "move"
        name, src, target = m.groups()
    else:
        if verb in ("entnimm", "verbrauche"):
            op = "out"
        elif phrase.endswith((" ein", " aus")):
            phrase, action = phrase.rsplit(" ", 1)
            op = "in" if action == "ein" else "out"
        else:
            raise Problem("Sag zum Beispiel „Buche vier M3-Schrauben aus“.")
        name, _, src = phrase.partition(" in " if op == "in" else " aus ")
    unit = re.match(r"^(stück|gramm|milliliter|millimeter|meter|rollen|packungen) (.+)", name)
    item = find(inv.items(p), unit[2] if unit else name)
    if unit and {"stück":"Stück", "gramm":"g", "milliliter":"ml", "millimeter":"mm", "meter":"m",
                 "rollen":"Rollen", "packungen":"Packungen"}[unit[1]] != item["unit"]:
        raise Problem("Einheit stimmt nicht mit dem Artikel überein.")
    if not src:
        if len(item["bins"]) != 1:
            raise Problem("Bitte den Lagerort ausdrücklich nennen.")
        src = next(iter(item["bins"]))
    a = dict(id=item["id"], rev=item["rev"], amount=qty, place=place(src, item["bins"]))
    if target:
        a["target"] = place(target, item["bins"])
    return op, a


def handle(ctx):
    """The next fresh recording consumes the sole outstanding proposal, even on a mismatch."""
    hub, p = ctx.hub, ctx.project
    inv = hub.front.desk.inventory
    intent = ctx.intent
    if ctx.short or ctx.overlap:
        raise ValueError()
    ctx.check()
    capabilities.authorize(ctx)
    if capabilities.level(ctx, "inventory", "memory") < intent.level:
        raise ValueError()
    try:
        if intent.name == "inventory":
            return answer(inv, p, intent.arg, intent.value)
        if intent.name != "booking" or ctx.previous or "inventory" not in ctx.rights:
            raise ValueError()
        if intent.arg == "cancel":
            return "Keine Buchung vorgenommen."
        binding = (p, ctx.ident, ctx.channel, getattr(ctx, "sid", ""), getattr(ctx, "mic", ""),
                   ctx.serial, inv.d.policy.view(p)["epoch"])
        if intent.arg == "prepare":
            op, args = booking(inv, p, intent.value)
            proof = inv.prepare(p, op, args, voice=True)
            words = " ".join(secrets.SystemRandom().sample(profiles.ALPHABET, 3))
            message = proof[1] + ". Zur Freigabe sag „Ich bestätige die Buchung“ und danach " + words + "."
            if len(message) > 380:
                return "Die Buchung ist für eine Sprachbestätigung zu lang. Bitte im Inventar prüfen."
            hub.booking = (binding, time.monotonic() + 60, key(words), op, args, proof)
            return message
        pending = ctx.booking
        ctx.booking = None
        if not pending or pending[0] != binding or time.monotonic() >= pending[1] or (
                intent.arg != "confirm" or intent.value != CONFIRM + " " + pending[2]):
            return "Keine gültige Bestätigung. Bitte die Buchung neu beginnen."
        _, _, _, op, args, proof = pending
        ctx.check()
        result = inv.post(p, op, args, proof, voice=True)
        ctx.stock_changed = True
        return f"Gebucht. Neuer Bestand für {result['name']} · {result['stock']} {result['unit']}."
    except Problem as exc:
        return str(exc)
