"""Small, report-local reference resolver. IDs refer to the displayed order."""
from datetime import date
from decimal import Decimal
import re

ORDINALS = ("erst", "zweit", "dritt", "viert", "fünft", "sechst", "siebt", "acht")
NUMBER = r"((?:" + "|".join(ORDINALS) + r")e[rnsm]?|[1-8])"
ITEM = r"(?:(?:de[mnrs]|das|die) )?" + NUMBER + r"(?: (?:angebot|anbieter|treffer|modell|ergebnis))?"
RELATION = r"(?:gegenüber|mit|zu|als|und|im vergleich (?:zu|mit))"
LEAD = (r"(?:vergleich[e]?|vergleiche bitte|was ist der unterschied zwischen|wie viel günstiger ist|"
        r"wie viel spare ich (?:beim|bei|mit)|wie viel beträgt die differenz zwischen|"
        r"wie viel teurer ist|ist|was ist günstiger|welches ist günstiger)")
SHIPPING = re.compile(
    r"(?i)\b(?:versandkostenfrei|inklusive[mr]? versand|kostenloser versand|gratisversand|versand (?:gratis|kostenlos))\b"
    r"|\b(?:versand(?:kosten)?(?: betragen| kostet)?\s*[:=]?\s*)(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:Euro\b|EUR\b|€)"
    r"|(?<![\d.,])(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:Euro\b|EUR\b|€)\s*versand(?:kosten)?\b"
    # „275 EUR Versandkosten: 10 EUR“ labels the following amount.
    r"(?!\s*(?:(?:betragen|kostet)\s*)?[:=]?\s*\d)")
STAMP = re.compile(r"(?i)\b(?:aktualisiert|stand|veröffentlicht|updated|published)(?: am)?\s*[:.]?\s*"
                   r"(?:(20\d\d)-(\d\d)-(\d\d)|(\d{1,2})\.(\d{1,2})\.(20\d\d))\b")


PRICE = re.compile(r"(?<![\d.,])(\d{1,6}(?:[,.]\d{1,2})?)\s*(?:Euro\b|EUR\b|€)", re.I)
UNSAFE_PRICE = re.compile(
    r"(?i)\b(?:ab|bis|statt|rabatt|monat\w*|jährlich|raten\w*|gutschein\w*|uvp|usd|chf|gebraucht|"
    r"pro|ersparnis|sparen|zzgl|zuzüglich|netto|stückpreis)\b|[$£]|\d[.,]\d{3}\b")


def money(number):
    return (str(int(number)) if number == int(number) else f"{number:.2f}".replace(".", ",")) + " EUR"


def index(word):
    if word.isdecimal():
        return int(word)
    return next(i for i, stem in enumerate(ORDINALS, 1) if word.startswith(stem))


def resolve(text):
    t = text.removeprefix("und ").removeprefix("bitte ")
    if m := re.fullmatch(rf"{LEAD} {ITEM} {RELATION} {ITEM}(?: günstiger| teurer)?", t):
        return f"pair{index(m[1])}{index(m[2])}"
    if m := re.fullmatch(rf"(?:wie viel spare ich (?:beim|bei|mit)|vergleiche) {ITEM}", t):
        return f"base{index(m[1])}"
    if m := re.fullmatch(rf"(?:(?:wie viel spare ich|wie viel günstiger ist (?:es|das|der)) )?{RELATION} {ITEM}", t):
        return f"other{index(m[1])}"
    if t in {"was kostet es", "wie teuer ist es", "was kostet der", "was sagt der", "und der",
             "wie teuer ist der", "was kostet das", "was kostet das denn", "wie viel kostet es"}:
        return "selected"
    if re.fullmatch(r"(?:auch )?(?:inklusive|mit|plus|samt) (?:dem )?versand(?:kosten)?"
                    r"|(?:was ist )?wenn (?:ich|wir) (?:den |die )?versand(?:kosten)? "
                    r"(?:einrechne[n]?|berücksichtige[n]?|dazurechne[n]?)|was kostet (?:es|das) mit versand", t):
        return "shipping"
    if t in {"wie viel ist das weniger", "wie groß ist der unterschied", "was macht das aus",
             "wie viel macht das aus", "um wie viel", "wie viel günstiger", "und die beiden"}:
        return "saving"
    return ""


def dated(row, today):
    """Do not infer a publication date from a product year or retrieval date."""
    days = set()
    for iso, month, day, d, m, y in STAMP.findall(row.get("title","")+" "+row["excerpt"]):
        try:
            days.add(date(int(iso or y), int(month or m), int(day or d)))
        except ValueError:
            return "unplausibel"
    if not days:
        return "unbekannt"
    if len(days) > 1:
        return "mehrdeutig"
    when = days.pop()
    if when > today:
        return "unplausibel"
    row["asOf"] = when.isoformat()
    return "älter als 30 Tage" if (today - when).days > 30 else "innerhalb von 30 Tagen"


def assess(report):
    rows = report["sources"]
    today = date.today()
    distinct = set()
    for row in rows:
        row.pop("asOf", None)
        row["freshness"] = dated(row, today)
        key = (row["host"].removeprefix("www."), row["claim"].casefold())
        row["duplicate"] = any(h == key[0] or c == key[1] for h, c in distinct)
        distinct.add(key)
    report["conflicts"] = [name for name in ("Preis", "Version", "Produkt")
        if len({tuple(r["values"][name]) for r in rows if r["values"][name]}) > 1]
    report["checked"] = today.isoformat()
    from . import evidence
    evidence.assess(report)


def evidence(report):
    rows = report["sources"]
    unique = sum(not r.get("duplicate") for r in rows)
    recent = sum(r.get("freshness") == "innerhalb von 30 Tagen" for r in rows)
    fields = ", ".join(report.get("conflicts", []))
    differences = f"Abweichende Angaben bei {fields}." if fields else (
        "" if report.get("technicalConflict") else "Kein eindeutiger Widerspruch erkannt.")
    differences += " "+report.get("crosscheck","")
    return (f"{unique} verschiedene Quellen nach Website und Text, Unabhängigkeit ungeprüft. "
            f"{recent} von {len(rows)} Treffern nennen einen Stand aus den letzten 30 Tagen. {differences}")


def amounts(row):
    """Accept just one unambiguous product price and at most one explicit shipping price."""
    text = row["excerpt"]
    costs = list(SHIPPING.finditer(text))
    if (len(costs) > 1 or UNSAFE_PRICE.search(text) or
            re.search(r"(?i)\b(?:nicht|kein\w*|nur|außer|mindestens|abhängig|optional|je|zzgl)\b", text)):
        return None, None
    rest = SHIPPING.sub(" ", text)
    if re.search(r"(?i)\b(?:versand\w*|lieferkosten|porto|fracht\w*)\b", rest):
        return None, None
    prices = PRICE.findall(rest)
    if len(prices) != 1:
        return None, None
    price = Decimal(prices[0].replace(",", "."))
    fee = None
    if costs:
        value = costs[0][1] or costs[0][2] or "0"
        fee = Decimal(value.replace(",", "."))
    return (price, fee) if price > 0 else (None, None)


def compare(report, ref):
    rows = report["sources"]
    count = len(rows)
    pair = report.get("pair")
    selected = report.get("selected")
    if ref == "selected":
        if not selected:
            return "Welchen Treffer meinst du?"
        ref = f"row{selected}"
    if re.fullmatch(r"(?:row|base|other)[1-8]", ref):
        n = int(ref[-1])
        if n > count:
            return f"Ich habe nur {count} Treffer."
        if ref.startswith("row"):
            report["selected"] = n
            row = rows[n-1]
            return f'{row["host"]} schreibt „{row["claim"].rstrip(".")}“.'
        if ref.startswith("other"):
            pair = (selected, n) if selected else None
        else:
            report["selected"] = n
            if pair and n in pair:
                pair = (n, next(i for i in pair if i != n))
            elif count == 2:
                pair = (n, 3-n)
            else:
                pair = None
        if not pair:
            report.pop("pair", None)
            report["selected"] = n
            return f"Mit welchem anderen Treffer soll ich Angebot {n} vergleichen?"
    elif re.fullmatch(r"pair[1-8]{2}", ref):
        pair = tuple(map(int, ref[-2:]))
    elif ref in {"shipping", "saving"}:
        if not pair and count == 2:
            pair = (1, 2)
        if not pair:
            if ref == "shipping":
                return "Für welche beiden Angebote soll ich den Versand einrechnen?"
            return "Welche beiden Treffer soll ich vergleichen?"
    else:
        raise ValueError()
    if max(pair) > count or pair[0] == pair[1]:
        return f"Bitte nenne zwei verschiedene Treffer zwischen 1 und {count}."
    report["pair"] = pair
    report["selected"] = pair[0]
    result = []
    for i in pair:
        price, fee = amounts(rows[i-1])
        if price is None:
            return "Für diesen Vergleich fehlen eindeutige Europreise."
        if ref == "shipping" and fee is None:
            report["missingShipping"] = True
            return "Die Versandkosten sind unklar. Ich kann die Gesamtpreise noch nicht sicher vergleichen."
        result.append((price + (fee if ref == "shipping" else 0), i))
    (low, a), (high, b) = sorted(result)
    detail = "inklusive Versand" if ref == "shipping" else "ohne Prüfung des Versands"
    if high == low:
        return f"Beide Angebote kosten {money(low)} {detail}."
    return (f"Angebot {a} kostet {money(low)}, Angebot {b} {money(high)}. "
            f"Angebot {a} ist {money(high-low)} günstiger, {detail}. Die Ausstattung kann abweichen.")
