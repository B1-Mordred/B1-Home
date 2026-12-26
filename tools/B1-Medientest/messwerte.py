"""Feste Testfälle und Auswertung für synthetische B1-Medien."""
import math
import re
import statistics
import unicodedata


SAETZE = {
    "ja": "Ja.",
    "nein": "Nein.",
    "menge": "Nur drei.",
    "folge": "Und morgen?",
    "auswahl": "Die zweite.",
    "wiederholung": "Ja, ja.",
    "bauteil": "BME280",
    "lager": "Im Fach siebzehn liegen neun Schrauben.",
    "zeit": "Erinnere mich morgen um acht Uhr.",
    "stopp": "Stopp, bitte nichts buchen.",
    "negation": "Nein, öffne die Tür nicht.",
    "frage": "Wie viele rote Kabel sind im Regal?",
}
ZAHLEN = {"2": "zwei", "3": "drei", "8": "acht", "9": "neun", "17": "siebzehn"}


def woerter(text):
    text = unicodedata.normalize("NFC", text).casefold()
    text = re.sub(r"\bb\s*m\s*e\s*[- ]?\s*280\b", "bme280", text)
    return [ZAHLEN.get(w, w) for w in re.findall(r"[^\W_]+", text)]


def schutzwoerter(fall, erkannt):
    """Prüft nur die Wortpräsenz. Daraus folgt keine Freigabe oder Absicht."""
    if fall == "stopp":
        return {"stoppwort": any(w in ("stop", "stopp") for w in erkannt), "nichts": "nichts" in erkannt}
    if fall == "negation":
        return {"nein": "nein" in erkannt, "nicht": "nicht" in erkannt}
    return {}


def abstand(soll, ist):
    """Levenshtein-Distanz für Wörter oder Zeichen."""
    vorher = list(range(len(ist) + 1))
    for i, a in enumerate(soll, 1):
        zeile = [i]
        for j, b in enumerate(ist, 1):
            zeile.append(min(zeile[-1] + 1, vorher[j] + 1, vorher[j - 1] + (a != b)))
        vorher = zeile
    return vorher[-1]


def verteilung(werte):
    if not werte or any(not math.isfinite(x) or x < 0 for x in werte):
        raise ValueError("Keine gültige Stichprobe")
    sortiert = sorted(werte)
    n = len(werte)
    return dict(n=n, median=statistics.median(werte), maximum=sortiert[-1],
                p95=sortiert[math.ceil(0.95 * n) - 1] if n >= 20 else None)


def erkannte_woerter(soll, antwort):
    referenz = woerter(soll)
    erkannt = woerter(antwort["text"])
    unsicher = bool(antwort["uncertain"])
    fehler = abstand(referenz, erkannt)
    return dict(woerter=len(referenz), fehler=fehler, exakt=fehler == 0,
                leer=not erkannt, unsicher=unsicher,
                falsch_sicher=bool(erkannt and fehler and not unsicher))


def zeichentest(soll, text):
    def norm(s):
        return "".join(c for c in unicodedata.normalize("NFC", s).upper() if c.isalnum())
    a, b = norm(soll), norm(text)
    return dict(zeichen=len(a), fehler=abstand(a, b), exakt=a == b)


def bildantwort(soll, text):
    # Keine Teiltreffer bei zusätzlichen Alternativen oder Erklärungen.
    return " ".join(text.strip().rstrip(".!").casefold().split()) == soll.casefold()
