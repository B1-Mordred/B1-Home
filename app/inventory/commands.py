"""Bounded local inventory grammar. Neither model answers nor tools can confirm a posting."""
import re
import secrets
import time

from . import Inventory, Problem, key, place, prices, planning, catalog, language, workshop
from ..delegation.spec import clean
from ..speakers import capabilities, direct, profiles, routing

NUMBERS = {name: n for n, name in enumerate(
    "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn "
    "siebzehn achtzehn neunzehn zwanzig".split())}
NUMBERS.update(ein=1, eine=1, einen=1, dreissig=30, vierzig=40, fünfzig=50, hundert=100)
PREFIX = re.compile(r"^(?:(?:hey )?jarvis )?(?:bitte )?")
CONFIRM = "ich bestätige die buchung"


def parse(text):
    """Recognize private inventory questions before public search, including invalid requests."""
    simple = PREFIX.sub("", key(text))
    if special:=language.parse(simple,text):
        return special
    if simple.startswith(prices.CONFIRM):
        return "inventory","sendPrice",simple
    if simple in {"preissuche abbrechen","preisabfrage abbrechen"}:
        return "inventory","cancelPrice",""
    if simple in {"einkaufsliste","was steht auf der einkaufsliste","was müssen wir nachkaufen",
                  "zeige die einkaufsliste","was müssen wir einkaufen","was muss ich einkaufen"}:
        return "inventory","shopping",""
    if simple in {"was muss gewartet werden","wie lange reicht der vorrat","inventarprognose","was wird knapp"}:
        return "inventory","forecast",""
    if simple in {"setze die fehlenden teile auf die einkaufsliste"}:
        return "inventory","shopping",""
    if simple in {"materialbedarf","was fehlt für das projekt","was fehlt für mein projekt","habe ich alles"}:
        return "inventory","plan",""
    if m:=re.fullmatch(r"(?:habe ich|haben wir) alles für (?:den bau )?(?:meiner |meines |meine |mein |die |das |den )?(.+)", simple):
        return "inventory","plan",m[1]
    if m:=re.fullmatch(r"reich(?:en|t) (?:unsere? |meine? |die |das |der )?(.+?) für (?:die |das |den |mein |meine )?(.+)", simple):
        return "inventory","enough",(m[1],m[2])
    if simple in {"und wo liegen die","wo liegen die","und wo ist das","wo liegt das","wie viele davon",
                  "wie viele davon habe ich noch","wie viel davon","wo finde ich die","und wie viele sind frei",
                  "wie viele sind reserviert","wie lange reicht das"}:
        return "inventory","again",""
    if (re.match(r"^(?:(?:ich habe|wir haben) .+ (?:verbraucht|entnommen)|reserviere? .+|"
                 r"setze? .+ auf die einkaufsliste)$",simple)):
        return "booking","prepare",text
    if re.match(r"^(?:wie viele? |haben wir noch |habe ich noch )(?:offene )?"
                r"(?:zeit|uhr|termine?|aufgaben?|stunden?|minuten?|tage?|mails?|nachrichten|geld|kalorien)\b",simple):
        return None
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
        r"(?:haben wir|habe ich) noch (.+?)(?: auf lager| im lager| im inventar| vorrätig| übrig)?",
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
    if re.search(r"\b(?:inventar\w*|lagerbestand|mindestbestand|bestandsbuchung|einkaufsliste\w*|materialbedarf|preissuche)\b",simple):
        return "inventory", "help", ""
    return None


def find(items, query):
    def norm(text):
        return re.sub(r"(?<=[a-z]) +(?=\d)", "", key(text))
    needle = norm(query)
    check=language.code_check(query)
    matches=[]
    ambiguous=False
    for row in items:
        if needle and needle in map(norm,(row["code"],row["name"],*row.get("aliases",()))):
            matches.append(row)
        elif check and check(row):
            ambiguous=True
    if not matches:
        raise Problem("Kein passender Eintrag. Bitte genauen Artikelnamen oder Code nennen.")
    if len(matches) != 1:
        raise Problem("Mehrere Artikel passen. Bitte einen eindeutigen Artikelcode nennen.")
    if ambiguous:
        raise Problem("Ähnliche Artikelcodes. Bitte im Inventar den Artikel auswählen und vor der Buchung prüfen.")
    return matches[0]


def reference(inv,p,ref):
    if not ref or ref[0]!="item":
        raise Problem("Bitte zuerst einen eindeutigen Artikel nennen.")
    return inv.get(p,ref[1])


def project_check(inv,p,name):
    if not inv.d.partner.enabled or inv.d.policy.limit(p,"partner")<1:
        raise Problem("Für die Materialplanung bitte die Projektwerkstatt freigeben.")
    if name and key(name) not in (key(p),"projekt","aktuelle projekt","aktuelles projekt"):
        raise Problem("Bitte zuerst das gewünschte Projekt im Arbeitsbereich auswählen.")


def read(inv,p,op,query,ref=None,*,spoken=False):
    inv.ensure(p,1)
    if op=="choose":
        if not ref or ref[0]!="choice":
            raise Problem("Bitte zuerst einen Artikel auswählen.")
        row=language.choose(inv,p,ref,query)
        return describe(row),("item",row["id"],ref[1])
    if op=="other":
        if not ref or ref[0] not in ("item","choice"):
            raise Problem("Welche anderen Artikel meinst du? Bitte nenne den Namen oder Code.")
        if ref[0]=="choice":
            return "Welche Nummer oder welchen Code meinst du?",ref
        if len(ref)<3:
            raise Problem("Bitte nenne den anderen Artikel oder seinen Code.")
        others=tuple(v for v in ref[2] if v[0]!=ref[1])
        if len(others)!=1:
            return "Welchen anderen Artikel meinst du? Bitte nenne die ursprüngliche Nummer oder den Code.",("choice",ref[2])
        row=language.choose(inv,p,("choice",ref[2]),str(ref[2].index(others[0])+1))
        return describe(row),("item",row["id"],ref[2])
    if op=="back":
        ids=ref[1] if ref and ref[0]=="items" else [reference(inv,p,ref)["id"]]
        matches=[]
        for ident in ids:
            row=inv.get(p,ident)
            names=(row["name"],row["code"],*key(row["name"]).split(),*row.get("aliases",[]))
            if language.canonical(query) in [language.canonical(v) for v in names]:
                matches.append(row)
        if len(matches)!=1:
            raise Problem("Welchen Artikel meinst du genau?")
        if spoken and (check:=language.code_check(query)):
            if any(row["id"]!=matches[0]["id"] and check(row) for row in inv.items(p)):
                raise Problem("Welchen Artikel meinst du? Bitte nenne den eindeutigen Artikelnamen.")
        return describe(matches[0]),("item",matches[0]["id"])
    if op in ("document","properties"):
        row = reference(inv,p,ref)
        if op=="properties":
            data = row.get("properties",{})
            return (". ".join(f"{k} · {v}" for k,v in data.items()) or "Keine freigegebenen Eigenschaften."),ref
        inv.d.policy.require(p,"files",1)
        docs = {v["id"]:v for v in catalog.documents(inv,p)}
        attached = inv.get(p,row["id"],docs=docs).get("documents",[])
        if len(attached)!=1:
            raise Problem("Bitte ein eindeutiges, freigegebenes Datenblatt beim Artikel auswählen.")
        from ..speakers.dialog import safe
        part=inv.db.execute("SELECT body FROM parts WHERE doc=? ORDER BY id LIMIT 1",(attached[0]["id"],)).fetchone()
        return ("Datenblatt · "+safe(part[0],260) if part else "Kein freigegebener Auszug."),ref
    if op=="again":
        if ref and ref[0] in ("shopping","plan","forecast"):
            op,query=ref[0],""
        else:
            row=reference(inv,p,ref)
            return describe(row),ref
    if op in ("lookup","enough"):
        if op=="enough":
            query,project=query
            project_check(inv,p,project)
        clean(query,120)
        row,clarify=language.resolve(inv.items(p),query,spoken=spoken)
        if clarify:
            return clarify
        msg=describe(row)
        if op=="enough":
            if not row["need"]:
                msg="Kein verknüpfter Bedarf für diesen Artikel im aktiven Projekt. "+msg
            elif row["planned"]<row["need"]:
                msg=f"Es fehlen {row['need']-row['planned']} {row['unit']} für dieses Projekt. "+msg
            else:
                msg=f"Ja, für den Bedarf von {row['need']} {row['unit']} reicht der Vorrat. "+msg
        return msg, ("item",row["id"])
    if op in ("plan","weekend","alternatives"):
        project_check(inv,p,query)
        lines=workshop.parts(inv,p,inv.items(p))[1]
        answer=(inv.d.assistance.weekend(p,lines) if op=="weekend"
                else workshop.summary(lines,op=="alternatives"))
        return answer,("plan",)
    if op=="shopping":
        items=planning.shopping(inv.items(p))
        summary=", ".join(f"{r['amount']} {r['unit']} {r['name']}" for r in items[:4])
        return (f"Einkaufsliste mit {len(items)} Positionen. "+summary+"." if items else "Die Einkaufsliste ist leer."),("shopping",)
    if op=="forecast":
        notes=[r["name"]+" · "+note for r in inv.items(p) for note in r["advice"]]
        return " ".join(notes[:3]) or "Keine fällige Wartung oder absehbare Knappheit mit ausreichenden Verbrauchsdaten.",("forecast",)
    return overview(inv,p,op,query),None


def answer(inv,p,op,query):
    return read(inv,p,op,query)[0]


def overview(inv, p, op, query):
    inv.ensure(p, 1)
    if op == "cancel":
        return ("Im Textchat wurde keine Buchung ausgelöst. Eine offene Sprachvorschau wurde hier "
                "nicht abgebrochen. Sage am selben Eingang „Buchung abbrechen“ oder lasse die Vorschau ablaufen.")
    if op in ("prepare", "confirm", "correct", "batch"):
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
    raise ValueError()


def describe(item):
    locations = [f"{k} · {v}" for k, v in item["bins"].items()]
    result = f"{item['name']} · {item['stock']} {item['unit']}."
    if locations:
        result += " Lagerorte " + ", ".join(locations[:3]) + (" und weitere." if len(locations)>3 else ".")
    if item["missing"]:
        result += f" Fehlmenge bis zum Mindestbestand · {item['missing']} {item['unit']}."
    result+=f" Frei {item['stock']-item['reserved']} {item['unit']}."
    if item["reserved"] or item["demand"]:
        result += (f" Reserviert {item['reserved']}, davon hier {item['mine']}. "
                   f"Für dieses Projekt verfügbar {item['available']} {item['unit']}. Gesamtbedarf {item['demand']}.")
    else:
        result+=" Keine Reservierung."
    if item["advice"]:
        result += " " + item["advice"][0]
    return result


def booking(inv, p, text, ref=None):
    # Parse the original number without normalizing punctuation, signs or decimal points away.
    s = re.sub(r"^(?:(?:hey )?jarvis,? )?(?:bitte )?(?:inventar[:,]? )?", "",
               " ".join(text.casefold().strip().rstrip(".!?").split()))
    s = re.sub(r"^(?:ich habe|wir haben) (.+) (?:verbraucht|entnommen)$", r"verbrauche \1",s)
    s = re.sub(r"^setze? (.+) auf die einkaufsliste$",r"einkauf \1",s)
    match = re.fullmatch(r"(buche?|lagere?|verschiebe?|entnimm|verbrauche|reserviere?|einkauf) (\w+) (.+)", s)
    if not match:
        raise Problem("Bitte eine ganze Menge, Artikel und Buchungsrichtung nennen.")
    verb, number, phrase = match.groups()
    qty = int(number) if re.fullmatch("[0-9]{1,7}", number) else NUMBERS.get(number)
    if not qty or qty > 1000000:
        raise Problem("Bitte eine positive ganze Menge nennen.")
    target = ""
    if verb.startswith(("reservier","einkauf")):
        op = "reserve" if verb.startswith("reservier") else "shop"
        name,src = phrase,""
    elif verb.startswith(("lager", "verschieb")):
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
    term = unit[2] if unit else name
    item = reference(inv,p,ref) if term in {"davon","davon bitte"} else find(inv.items(p),term)
    if unit and {"stück":"Stück", "gramm":"g", "milliliter":"ml", "millimeter":"mm", "meter":"m",
                 "rollen":"Rollen", "packungen":"Packungen"}[unit[1]] != item["unit"]:
        raise Problem("Einheit stimmt nicht mit dem Artikel überein.")
    if op in ("reserve","shop"):
        return op, dict(id=item["id"], rev=item["rev"], amount=qty)
    if not src:
        if len(item["bins"]) != 1:
            raise Problem("Bitte den Lagerort ausdrücklich nennen.")
        src = next(iter(item["bins"]))
    a = dict(id=item["id"], rev=item["rev"], amount=qty, place=place(src, item["bins"]))
    if target:
        a["target"] = place(target, item["bins"])
    return op, a


class _PersonalStock(Inventory):
    """Request-local projection. Never elevate the desk ledger or a shared item."""

    def __init__(self, ctx):
        self.ctx, self.intent, self.project = ctx, ctx.intent, ctx.project
        self.d = ctx.hub.front.desk
        self.db = self.d.inventory.db

    def level(self, p):
        if p != self.project or self.ctx.project != p or self.ctx.intent is not self.intent:
            return 0
        self.ctx.check()
        if super().level(p) < 2 or not direct.allowed(self.ctx, self.intent.name):
            return 0
        return profiles.RIGHTS[self.intent.name]

    def items(self, p, ident=None, *, archived=False, docs=None):
        return super().items(p, ident, archived=archived, docs=docs, own_only=True)

    def prepare(self, p, op, a, *, voice=False, photo=None):
        # Also called inside post's transaction, after the second full voice proof.
        if not voice or self.intent.name != "booking" or op not in {"in", "out", "move", "reserve", "shop"}:
            raise ValueError()
        return super().prepare(p, op, a, voice=True)


async def handle(ctx):
    """The next fresh recording consumes the sole outstanding proposal, even on a mismatch."""
    hub, p = ctx.hub, ctx.project
    inv = hub.front.desk.inventory
    intent = ctx.intent
    if ctx.overlap or (ctx.short and not routing.brief_choice(ctx,intent)):
        raise ValueError()
    ctx.check()
    capabilities.enforce(ctx)
    if intent.name in {"inventory", "booking"} and direct.allowed(ctx, intent.name):
        if intent.arg == "again" and ctx.reference and ctx.reference[0] not in {"item", "shopping", "forecast"}:
            raise ValueError()
        inv = _PersonalStock(ctx)
    elif capabilities.level(ctx, "inventory", "memory") < intent.level:
        raise ValueError()
    try:
        if intent.name == "inventory":
            ctx.report = None
            ref = ctx.reference
            if intent.arg=="document" and not capabilities.permitted(ctx,"files"):
                raise Problem("Für das Datenblatt fehlt die persönliche Freigabe für Projektwissen.")
            if intent.arg=="cancelPrice":
                return "Keine Preissuche ausgeführt."
            op = intent.arg
            target = ref[3] if ref and ref[0]=="quote" else ref
            if op in ("plan","enough","weekend","alternatives") or (target and target[0]=="plan" and op in ("again","price","sendPrice")):
                if "partner" not in ctx.rights or capabilities.level(ctx,"partner")<3:
                    raise Problem("Für die Materialplanung fehlt die persönliche Werkstattfreigabe.")
            if op=="weekend" and not capabilities.permitted(ctx,"calendar"):
                raise Problem("Für die Wochenendplanung fehlt die persönliche Kalenderfreigabe.")
            if op in ("price","sendPrice"):
                epoch = hub.sound.epoch
                policy = inv.d.policy.view(p)["epoch"]
                def check():
                    ctx.check()
                    if (not hub.dialog.allowed(ctx) or epoch!=hub.sound.epoch or hub.sound.muted()
                            or policy!=inv.d.policy.view(p)["epoch"] or capabilities.level(ctx,"inventory","memory")<3):
                        raise Problem("Für die Preisfreigabe ist ein gültiger persönlicher Gesprächskontext nötig.")
                    if why:=capabilities.reason(ctx):
                        raise Problem(why)
                result, new, sources = await prices.estimate(inv,p,op,intent.value,ref,check)
                if sources:
                    ctx.report = dict(sources=sources)
            else:
                result, new = read(inv,p,op,intent.value,ref,spoken=True)
            routing.remember(ctx,new)
            return result
        from_inventory = intent.arg in ("prepare","batch") and ctx.previous=="inventory" and ctx.reference
        if intent.name != "booking" or (ctx.previous and not from_inventory) or "inventory" not in ctx.rights:
            raise ValueError()
        if intent.arg == "cancel":
            return "Keine Buchung vorgenommen."
        binding = (p, ctx.ident, ctx.channel, getattr(ctx, "sid", ""), getattr(ctx, "mic", ""),
                   ctx.serial, inv.d.policy.view(p)["epoch"])
        batch = intent.arg=="batch" or (ctx.booking and ctx.booking[3]=="batch")
        if batch and not capabilities.permitted(ctx,"partner"):
            raise Problem("Für die Stückliste fehlt die Werkstattfreigabe.")
        if intent.arg in ("prepare","correct","batch"):
            if intent.arg=="batch":
                op,args="batch",{}
            elif intent.arg=="correct":
                op,args=language.correct(ctx.booking,intent.value,binding,time.monotonic(),NUMBERS)
                if ctx.booking[5]!=inv.prepare(p,op,ctx.booking[4],voice=True):
                    raise Problem("Freigabe geändert. Bitte neu beginnen.")
            else:
                op, args = booking(inv, p, intent.value,ctx.reference)
            proof = inv.prepare(p, op, args, voice=True)
            words = " ".join(secrets.SystemRandom().sample(profiles.ALPHABET, 3))
            if intent.arg=="correct" and key(words)==ctx.booking[2]:
                words=" ".join(reversed(words.split()))
            message = proof[1] + ". Zur Freigabe sag „Ich bestätige die Buchung“ und danach " + words + "."
            if len(message) > 380:
                return "Die Buchung ist für eine Sprachbestätigung zu lang. Bitte im Inventar prüfen."
            hub.dialog.bookings[hub.dialog.key(ctx)] = (binding, time.monotonic() + 60, key(words), op, args, proof)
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
        if op=="batch":
            return f"Gebucht. {result['positions']} Positionen der Stückliste reserviert."
        if op in ("reserve","shop"):
            return f"Gebucht. {result['name']} · {args['amount']} {result['unit']} " + (
                "reserviert." if op=="reserve" else "als Einkaufsbedarf eingetragen.")
        return f"Gebucht. Neuer Bestand für {result['name']} · {result['stock']} {result['unit']}."
    except Problem as exc:
        return str(exc)
