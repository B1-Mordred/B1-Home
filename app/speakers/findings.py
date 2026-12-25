"""Follow-up questions about already checked sources. No requests and no commands."""
import re
from decimal import Decimal
from .profiles import normal

ORDINALS = ("erst", "zweit", "dritt", "viert", "fünft", "sechst", "siebt", "acht")
PRICE = re.compile(r"(?<![\d.,])(\d{1,6}(?:[,.]\d{1,2})?)\s*(?:Euro\b|EUR\b|€)", re.I)
UNSAFE_PRICE = re.compile(
    r"(?i)\b(?:ab|bis|statt|rabatt|monat\w*|jährlich|raten\w*|gutschein\w*|uvp|usd|chf|gebraucht|"
    r"pro|ersparnis|sparen|zzgl|zuzüglich|netto|stückpreis)\b|[$£]|\d[.,]\d{3}\b")


def intent(text):
    """Match only questions about the report. Never reinterpret arbitrary commands."""
    t = normal(text)
    ordinal = re.fullmatch(
        r"(?:(?:was ist mit|und|was sagt|was steht (?:bei|in)|wie lautet|wie teuer ist|was kostet) )?"
        r"(?:(?:dem|der|das|die|den) )?(\w+)(?: (?:treffer|quelle|angebot|anbieter|ergebnis))?", t)
    if ordinal:
        for i, word in enumerate(ORDINALS, 1):
            if re.fullmatch(word + r"e(?:r|s|n|m)?|" + str(i), ordinal[1]):
                return f"row{i}"
    if re.fullmatch(r"(?:und )?(?:inklusive |inkl |mit |plus |wie hoch (?:ist|sind) (?:der |die )?)?versand(?:kosten)?", t):
        return "shipping"
    if re.fullmatch(r"(?:und )?(?:wie viel|wieviel|was) (?:spare ich|sparen wir|ist (?:die differenz|der preisunterschied))"
                    r"(?: (?:dabei|beim \w+ angebot|gegenüber dem \w+ angebot))?|(?:und )?(?:die )?(?:differenz|ersparnis|preisunterschied)", t):
        return "saving"
    if re.fullmatch(r"(?:und )?(?:welche[rs]?|was|wer)(?:s)?(?: (?:angebot|anbieter|davon|modell))? "
                    r"(?:(?:davon |ist |ist davon )?(?:am |das |der |die )?(?:günstig|billig|preiswert)\w*|kostet (?:am )?wenigsten)"
                    r"|(?:und )?(?:das )?(?:günstigste|billigste|günstiger)(?: angebot)?", t):
        return "cheaper"
    if re.fullmatch(r"(?:und )?(?:welche[nsr]?|was)(?: (?:angebot|modell|davon))? (?:würdest du|soll ich) "
                    r"(?:(?:mir|persönlich|davon) )?(?:nehmen|wählen|empfehlen)|(?:und )?(?:deine empfehlung|was empfiehlst du)", t):
        return "recommend"
    if re.fullmatch(r"(?:und )?(?:was|welche[rs]?)(?: davon| version)? ist (?:am neuesten|neuer|die neueste|aktueller)", t):
        return "version"
    if re.fullmatch(r"(?:und )?(?:was|welche[rs]?|wer)(?: davon)? (?:ist|hat) (?:lieferbar|verfügbar|auf lager)", t):
        return "stock"
    if t in {"kurz zusammenfassen", "fasse das zusammen", "was ist dein fazit", "fazit", "zusammenfassung"}:
        return "summary"
    return ""


def question(text, report):
    """Resolve unanticipated factual follow-ups by overlap with this report only."""
    t = normal(text)
    if not re.match(r"^(?:und|welche[rns]?|wie|wo|wer|was|gibt|ist|hat|haben|sind|warum|sag mir mehr)\b", t):
        return ""
    words = {w for w in t.split() if len(w) > 3} - {
        "welche","welcher","welches","welchen","wieso","warum","dazu","mehr","gibt","sind","haben",
        "eine","einen","einem","dabei","auch","steht","sagt","kann","können","noch","über","diese",
        "dieser","davon","hier","viele","viel","macht","mich","dein","deine"}
    matches = []
    for i, row in enumerate(report["sources"], 1):
        relevant = words.intersection(normal(row["claim"] + " " + row["host"]).split())
        if relevant:
            matches.append((len(relevant), -i))
    if matches:
        return "row" + str(-max(matches)[1])
    return ""


def offers(rows):
    prices = []
    for row in rows:
        text = row["excerpt"]
        if UNSAFE_PRICE.search(text):
            return []
        numbers = {Decimal(s.replace(",", ".")) for s in PRICE.findall(text)}
        if len(numbers) != 1 or min(numbers) <= 0:
            return []
        prices.append((numbers.pop(), row["host"]))
    return sorted(prices)


def money(number):
    return (str(int(number)) if number == int(number) else f"{number:.2f}".replace(".", ",")) + " EUR"


def conclusion(rows, focus):
    """Verify the model's comparison using only facts present in both cited excerpts."""
    if focus == "Preis" and (prices := offers(rows)):
        (a, first), (b, second) = prices
        if a == b:
            return f"{first} und {second} nennen beide {money(a)}. Ausstattung und Versand sind ungeprüft."
        return (f"{first} nennt {money(a)}, {second} nennt {money(b)}. "
                f"Der Preisunterschied beträgt {money(b-a)}. Ausstattung und Versand können abweichen.")
    if focus in ("Version","Produkt"):
        values = [r["values"][focus] for r in rows]
        if all(len(x) == 1 for x in values):
            label = "Version" if focus == "Version" else "Verfügbarkeit"
            facts = ". ".join(f'{r["host"]} nennt {v[0]}' for r,v in zip(rows,values,strict=True))
            result = "stimmen überein" if values[0] == values[1] else "weichen voneinander ab"
            return f"{facts}. Die Angaben zur {label} {result}."
    return ""


def answer(report, question):
    rows = report["sources"]
    if re.fullmatch(r"row[1-8]", question):
        i = int(question[-1]) - 1
        if i >= len(rows):
            return f"Ich habe nur {len(rows)} Treffer."
        row = rows[i]
        return f'{row["host"]} schreibt „{row["claim"].rstrip(".")}“.'
    if question == "shipping":
        if all(re.search(r"\b(?:versandkostenfrei|inklusive versand|kostenloser versand)\b", r["excerpt"], re.I)
               for r in rows):
            return "Alle genannten Treffer weisen kostenlosen oder enthaltenen Versand aus."
        return "Ich kann die Gesamtkosten inklusive Versand aus diesen Quellen nicht sicher vergleichen."
    if question == "stock":
        return " ".join(f'{r["host"]} meldet {r["values"]["Produkt"][0]}.' for r in rows[:3]
                        if len(r["values"]["Produkt"]) == 1) or "Zur Verfügbarkeit fehlen eindeutige Angaben."
    if question == "version":
        versions = [(tuple(map(int, v.lower().lstrip("v").split("."))), v, r["host"])
                    for r in rows for v in r["values"]["Version"]]
        if versions:
            _, label, host = max(versions)
            return f"Die höchste genannte Versionsnummer ist {label} bei {host}. Den Freigabestatus habe ich nicht geprüft."
        return "Hier fehlen vergleichbare Versionsnummern."
    if question in {"saving", "cheaper", "recommend"}:
        prices = offers(rows)
        if len(prices) < 2:
            return "Für eine Empfehlung fehlen mir eindeutig vergleichbare Europreise. Welche Angebote meinst du?"
        if question == "recommend" and any(re.search(r"\b(?:ausverkauft|nicht verfügbar|out of stock)\b",
                                                    r["excerpt"], re.I) for r in rows):
            return "Mindestens ein Angebot ist als nicht verfügbar gekennzeichnet. Kläre zuerst die Lieferbarkeit."
        low, seller = prices[0]
        highest = prices[-1][0]
        if highest == low:
            return f"Die genannten Preise sind mit {money(low)} gleich."
        if question == "saving":
            return f"Zwischen dem niedrigsten und dem höchsten genannten Preis liegen {money(highest-low)}. Versand ist nicht geprüft."
        tied = sum(p == low for p, _ in prices)
        if tied > 1:
            return f"{tied} Treffer teilen sich den niedrigsten genannten Preis von {money(low)}."
        prefix = "Wenn allein der Preis zählt, würde ich dieses Angebot prüfen. " if question == "recommend" else ""
        return (prefix + f"{seller} nennt mit {money(low)} den niedrigsten Preis. "
                f"Das sind {money(prices[1][0]-low)} weniger als beim nächsten Angebot. Ausstattung und Versand können abweichen.")
    raise ValueError()
