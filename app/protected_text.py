"""Shared secret patterns used by offline processing and public search."""
import re


# Public lookup, images, learning and personal data retain the original rule.
_COMMON = (r"\b(?:passwo?r[dt]|kennwort|(?:api|local)[ _-]?key|token|secret|pin|otp|tan|"
           r"wiederherstellungscode|zugangscode|anmeldecode|einmalcode|private[ _-]?key|bearer|"
           r"kundennummer|iban|kreditkarte|cvv|password|verification[ ]code|authenticator|seed[ ]phrase)\b"
           r"|[\w.+-]+\s*@\s*[\w.-]+\.[a-z]{2,}|(?:\d[ -]?){12,}")
_CODE = r"(?:ghp_|github_pat_|sk-|AKIA|eyJ)[\w.-]{5,}|[-_a-z\d]{35,}|\b\d{6}\b"
_PREFIX = r"[A-Z]{2}\s?"
_TAIL = r"[\sA-Z\d]{13,}"
IMAGE_SECRET = re.compile(r"(?ix)(?:" + _COMMON + "|" + _PREFIX + r"\d{2}" + _TAIL + "|" + _CODE + ")")
_NON_BANK = re.compile(_COMMON + "|" + _CODE, re.I | re.X)
# A lookahead keeps a long match from swallowing a second, sensitive identifier.
_BANK = re.compile(_PREFIX + r"(?P<number>\d{2})(?=" + _TAIL + ")", re.I)
# Compact codes have no word boundary between their label and the digits.
CREDENTIAL = re.compile(
    r"\b(?:pin|otp|tan|cvv|iban|token|secret|passwo?r[dt]|kennwort|"
    r"(?:anmelde|einmal|zugangs|sicherheits|verifizierungs|zahlen|vertrauens|tür|tuer|wiederherstellungs)[\W_]*code|"
    r"geheim[\W_]*(?:zahl|code|wort|nummer)|kontonummer|kundennummer|(?:api|local)[\W_]*key|kreditkarte|"
    r"bearer|private[\W_]*key|verification[\W_]*code|authenticator|seed[\W_]*phrase)(?=\b|\d)", re.I
)
# Only a small, separated amount with its unit or an ordinary count. A sequence
# of arbitrary lower-case words is insufficient evidence of an amount.
_MEASURE = re.compile(
    r"\b[a-zA-ZäöüÄÖÜß]{1,39}[a-zäöüß]{2} (?P<number>[1-9][0-9]{1,2}) "
    r"(?=(?P<unit>(?i:kilogramm|gramm|milligramm|kg|mg|g|liter|milliliter|ml|meter|kilometer|km|"
    r"sekunden?|minuten?|stunden?|uhr|tage?|wochen?|monate?|jahre?|grad|euro|cent|prozent|stück|portion(?:en)?))\b)"
)
_COUNT = re.compile(
    r"\b(?:[Ss]ind|[Bb]leiben|[Vv]erbleiben|[Ll]iegen|[Hh]ast|[Hh]aben|[Nn]och|[Ii]nsgesamt|[Zz]usammen) "
    r"(?P<number>[1-9][0-9]{1,2}) (?=(?P<unit>(?:[a-zäöüß]{2,18} ){0,2}[A-ZÄÖÜ][a-zäöüß]{2,34})\b)"
)
_TIME = re.compile(r"\b(?:[Uu]m|[Ii]n) (?P<number>[0-9]{2}) (?=(?P<unit>Uhr|Minuten|Sekunden|Stunden)\b)")
# Spaces and hyphens between digits must not turn a numeric identifier into
# a measurement followed by unrelated short groups.
_GROUPED = re.compile(r"\b\d{2,3} (?:[A-Za-z]{1,9} )?\d(?:[\s-]?\d){3}")
_TRAILING_DIGITS = re.compile(r"[\s-]+\d(?:[\s-]*\d){3}")
_PART = re.compile(r"\b[a-zA-Z]{3,8}(?P<number>[0-9]{3,5})\b")


def spoken_secret(text, *, part=""):
    """Local conversation or an exact stock lookup, never an outbound query."""
    if CREDENTIAL.search(text) or _NON_BANK.search(text) or _GROUPED.search(text):
        return True
    if part:
        # Exactly one short part number in the entire question. The parser must
        # independently identify the same item as the sole object of a read.
        code = _PART.search(text)
        if (not code or code[0].casefold() != part or
                re.search(r"\d", text[:code.start()] + text[code.end():])):
            return True
        allowed = {code.start("number")}
    else:
        # Only a separate number embedded in ordinary words. A packed identifier
        # or a stand-alone bank prefix must still block the whole utterance.
        allowed = set()
        for pattern in (_MEASURE, _COUNT, _TIME):
            for m in pattern.finditer(text):
                # Use the actual end of the phrase, including long units and adjectives.
                if _TRAILING_DIGITS.match(text, m.end("unit")):
                    return True
                allowed.add(m.start("number"))
    return any(m.start("number") not in allowed for m in _BANK.finditer(text))


DOCUMENT_SECRET=re.compile(r"(?i)(?:-----BEGIN .*KEY|(?:passwort|password|api[_-]?key|token|secret|pin)"
                     r"\s*[:=]|(?:github_pat_|ghp_|sk-)[a-z0-9_-]{8,})")
