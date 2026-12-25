"""Voice research sends only an explicit public query to the isolated search service."""
import asyncio
import re
from urllib.parse import urlsplit

from .. import dialogue, pixels, research, shelf, webreports
from .profiles import normal

PLACE = r"(?:im (?:internet|web|netz)|online)"
START = re.compile(
    rf"^(?:bitte )?(?:(?:such(?:e)?|schau(?:e)?|sieh)(?: mal)? {PLACE}(?: (?:mal )?nach)?|"
    rf"such(?:e)?(?: mal)? nach|recherchier(?:e)?(?: {PLACE})?(?: (?:zu|nach))?|websuche(?: nach)?|google(?: mal)?|"
    rf"vergleich(?:e)? {PLACE}|(?:kannst du |könntest du )(?:bitte )?{PLACE} "
    r"(?:nachsehen|nachschauen|suchen|prüfen|recherchieren))[\s,:]+(.+)$", re.I)
END = re.compile(
    rf"^(?:bitte )?(?:such(?:e)?(?: nach)?|vergleich(?:e)?|prüf(?:e)?) (.+?) {PLACE}$", re.I)
PRIVATE = re.compile(
    r"(?i)\b(?:mein(?:e[nrms]?)?|unser(?:e[nrms]?)?|passwort|kennwort|zugangsdaten|"
    r"anmeldecode|privat\w*|kalender\w*|termine?|aufgaben?|projekt\w*|notizen?|"
    r"datei\w*|adresse|telefonnummer|konto\w*|intern(?:e[nrms]?)?|intranet|b1[- ]home|"
    r"schlüssel|token|pin|iban|e[- ]?mail)\b")
CONTROL = re.compile(
    r"(?i)\b(?:schalte|starte|öffne|lösche|bestätige|überweise|sende|entsperre|"
    r"drücke|klicke|führe|installiere|befiehl|aktiviere|deaktiviere)\b")
PUBLIC_SECRET = re.compile(
    r"(?i)\b(?:passwo?r[dt]|kennwort|api[ _-]?key|token|secret|pin|otp|tan|"
    r"anmeldecode|einmalcode|bearer|iban|kreditkarte|cvv|private[ _-]?key)\b|"
    r"\b[a-z]{2}\s?\d{2}(?:\s?[a-z\d]{4}){3,7}\b")
SOURCES = {"quellen", "welche quellen", "welche quellen hast du", "woher weißt du das", "und die quellen"}
MORE = {"weiter", "mehr", "mehr dazu", "und die unterschiede", "unterschiede", "was sind die unterschiede",
        "vergleiche die ergebnisse", "werte die ergebnisse aus"}
STOP = set("mit und von das der die den eine einen ein ist was wie wann wo sind für bei welche gibt es aus".split())


def term(text):
    clean = text.strip().rstrip(".?!")
    match = re.fullmatch(
        rf"(?:kannst|könntest) du (?:bitte )?{PLACE} (?:nach )?(.+?) (?:suchen|nachsehen|nachschauen|recherchieren)",
        clean, re.I) or START.fullmatch(clean) or END.fullmatch(clean)
    if not match:
        return ""
    return public(match[1])


def public(value):
    value = research.query(value)
    if (len(value) < 2 or not value.isprintable()
            or any(rx.search(value) for rx in (research.SUSPICIOUS, pixels.SECRET, shelf.SENSITIVE, PRIVATE, CONTROL))):
        raise ValueError()
    return value


def evaluate(query, report):
    # Extract short, relevant claims locally. Neither tool calls nor model prompts
    # are constructed from web content. Distinguish hosts, not assumed independence.
    keys = set(normal(query).split()) - STOP
    ranked = []
    for row in report["sources"][:8]:
        url = research.target(row["url"])
        title = research.visible(row["title"], 125)
        excerpt = research.visible(row["excerpt"], 360)
        if not title or not excerpt or any(rx.search(title + " " + excerpt)
                for rx in (CONTROL, research.SENSITIVE, PUBLIC_SECRET, shelf.SENSITIVE)):
            continue
        def relevance(sentence):
            return len(keys.intersection(normal(sentence).split()))
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", excerpt) if len(s) >= 12]
        if not sentences or not relevance(title + " " + excerpt):
            continue
        best = max(sentences, key=lambda s: (relevance(s), bool(re.search(r"\d", s))))
        claim = dialogue.spoken(best)
        if not claim:
            continue
        if len(claim) > 155:
            claim = claim[:154].rsplit(" ", 1)[0] + "…"
        host = urlsplit(url).hostname
        if host and len(host) <= 64 and not research.SUSPICIOUS.search(host):
            ranked.append(dict(url=url, title=title, excerpt=excerpt, claim=claim))
    if not ranked:
        raise ValueError()
    return webreports.compare(query, ranked)


def spoken(report, follow=""):
    by_host = {}
    for row in report["sources"]:
        by_host.setdefault(row["host"], row)
    rows = list(by_host.values())
    hosts = ", ".join(r["host"] for r in rows[:4])
    if follow == "sources":
        return "Genutzt habe ich " + hosts + "."
    comparison = ""
    if len(rows) == 1:
        comparison = " Ich habe nur eine Website als Quelle."
    for kind in webreports.PATTERNS:
        claims = [(r["host"], r["values"][kind]) for r in rows if r["values"][kind]]
        if len(claims) > 1 and any(vals != claims[0][1] for _, vals in claims[1:]):
            comparison = {
                "Preis": " Die Preisangaben weichen voneinander ab.",
                "Version": " Die Websites nennen unterschiedliche Versionen.",
                "Produkt": " Die Angaben zur Verfügbarkeit unterscheiden sich.",
            }[kind]
            if follow:
                return comparison.strip() + " " + ". ".join(
                    host + " nennt " + ", ".join(vals[:3]) for host, vals in claims[:3]) + "."
            break
    if follow and len(rows) > 2:
        rows = rows[2:]
    elif follow:
        return "Ich finde keine weiteren vergleichbaren Angaben bei " + hosts + "."
    budget = (378 - len(comparison)) // 2
    parts = []
    for row in rows[:2]:
        prefix = row["host"] + " schreibt „"
        claim = row["claim"]
        if len(prefix + claim) > budget - 3:
            claim = claim[:budget - len(prefix) - 4].rsplit(" ", 1)[0] + "…"
        parts.append(prefix + claim.rstrip(".") + "“.")
    return " ".join(parts) + comparison


async def answer(front, query, check, report=None, follow=""):
    check()
    if follow:
        if not report or follow not in ("sources", "more"):
            raise ValueError()
        return spoken(report, follow), report
    query = public(query)
    if front.remote or not front.research_enabled:
        return "Die Internetsuche ist ausgeschaltet. Deine Anfrage bleibt lokal.", None
    try:
        data = await asyncio.wait_for(webreports.report(front, query), timeout=38)
        result = evaluate(query, data)
    except research.WEB_ERRORS:
        check()
        return "Ich konnte keine passenden Webquellen auswerten.", None
    check()
    return spoken(result), result
