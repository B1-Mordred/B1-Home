"""Follow-up questions about already checked sources. No requests and no commands."""
import re
from .profiles import normal

from . import comparisons
from .comparisons import ORDINALS, money


def intent(text):
    """Match only questions about the report. Never reinterpret arbitrary commands."""
    t = normal(text)
    if t in {"sind die quellen aktuell", "wie aktuell sind die daten", "wie aktuell ist das",
             "gibt es widersprüche", "wie verlässlich ist das", "quellen prüfen", "wie sicher ist das"}:
        return "evidence"
    if ref := comparisons.resolve(t):
        return ref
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
                    r"(?: dabei)?|(?:und )?(?:die )?(?:differenz|ersparnis|preisunterschied)", t):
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
        price, _ = comparisons.amounts(row)
        if price is None:
            return []
        prices.append((price, row["host"]))
    return sorted(prices)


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
    report.pop("missingShipping", None)
    if question == "evidence":
        return comparisons.evidence(report)
    if question in {"selected", "shipping", "saving"} or question.startswith(("row", "base", "other", "pair")):
        return comparisons.compare(report, question)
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
    if question in {"cheaper", "recommend"}:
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
        tied = sum(p == low for p, _ in prices)
        if tied > 1:
            return f"{tied} Treffer teilen sich den niedrigsten genannten Preis von {money(low)}."
        order = sorted(range(1, len(rows)+1), key=lambda n: (comparisons.amounts(rows[n-1])[0], rows[n-1]["host"]))
        report["pair"] = tuple(order[:2])
        report["selected"] = order[0]
        if question == "recommend" and any(r.get("freshness") in {"älter als 30 Tage", "unplausibel", "mehrdeutig"} for r in rows):
            return "Die Datumsangaben sind zu alt oder unklar. Prüfe die Angebote vor einer Entscheidung erneut."
        prefix = "Wenn allein der Preis zählt, würde ich dieses Angebot prüfen. " if question == "recommend" else ""
        return (prefix + f"{seller} nennt mit {money(low)} den niedrigsten Preis. "
                f"Das sind {money(prices[1][0]-low)} weniger als beim nächsten Angebot. Ausstattung und Versand können abweichen.")
    raise ValueError()
