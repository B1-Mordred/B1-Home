"""Public, read-only terms. Never a grant for private sources, writes or background jobs."""
import re

from .protected_text import CREDENTIAL, DOCUMENT_SECRET, IMAGE_SECRET

PRIVATE = re.compile(
    r"(?i)\b(?:mein(?:e[nrms]?)?|unser(?:e[nrms]?)?|passwort|kennwort|zugangsdaten|"
    r"anmeldecode|privat\w*|kalender\w*|termine?|aufgaben?|projekt\w*|notizen?|"
    r"inventar\w*|lagerbestand|lagerort\w*|mindestbestand|bestandsbuchung|einkaufsliste\w*|reservierung\w*|materialbedarf|seriennummer\w*|datei\w*|adresse|telefonnummer|konto\w*|intern(?:e[nrms]?)?|intranet|b1[- ]home|"
    r"schlüssel|token|pin|iban|e[- ]?mail)\b")
CONTROL = re.compile(
    r"(?i)\b(?:schalte|starte|öffne|lösche|bestätige|überweise|sende|entsperre|"
    r"drücke|klicke|führe|installiere|befiehl|aktiviere|deaktiviere)\b")
PUBLIC_SECRET = re.compile(
    r"(?i)\b(?:passwo?r[dt]|kennwort|api[ _-]?key|token|secret|pin|otp|tan|"
    r"anmeldecode|einmalcode|bearer|iban|kreditkarte|cvv|private[ _-]?key)\b|"
    r"\b[a-z]{2}\s?\d{2}(?:\s?[a-z\d]{4}){3,7}\b")

# Exclude private identifiers even when the caller says it is just a search.
PRIVATE_DATA=re.compile(
    r"(?i)\b(?:kunden(?:daten|nummer|liste|name)|mitarbeiter(?:daten|nummer|liste)|"
    r"patient\w*|vertraulich\w*|diagnos\w*|kontonummer|personalnummer|geburtsdatum|"
    r"wohnadresse|standortdaten|gps[- ]?koordinaten|zugangscode|seriennr|zugangsschlüssel)\b|"
    r"\b\w+(?:straße|strasse|weg|platz|allee|gasse|str\.?)\s*\d+\w?\b|"
    r"(?<!\d)[+-]?\d{1,2}[.,]\d{3,}\s*[,;\s/]\s*[+-]?\d{1,3}[.,]\d{3,}\b|"
    r"\b(?:exportiere|bestelle|buche|übertrage|versende|veröffentliche|bezahle|kaufe)\b")


def names_project(text,project):
    if not project:
        return False
    def words(value):
        return " " + " ".join(re.findall(r"\w+",value.casefold())) + " "
    return words(project) in words(text)


def term(value,project=""):
    """Validate an isolated term, never extract one from an arbitrary context."""
    from . import research
    value=research.query(value)
    if (len(value)<2 or not value.isprintable() or names_project(value,project)
            or any(rx.search(value) for rx in (research.SUSPICIOUS,IMAGE_SECRET,DOCUMENT_SECRET,CREDENTIAL,
                                                PRIVATE,CONTROL,PUBLIC_SECRET,PRIVATE_DATA))):
        raise ValueError("Nur öffentliche Suchbegriffe ohne persönliche Daten oder Handlungsauftrag verwenden.")
    return value


def enabled(desk,p):
    return bool(desk and desk.front.research_enabled and not desk.front.remote
                and desk.policy.limit(p,"research")>=2)


def session_grant(desk,p,s):
    """Reuse the server-side switch for one conversation. An explicit veto always wins."""
    if (not enabled(desk,p) or s.get("publicSearchOff") or s.get("private")
            or p!=s.get("project")):
        return None
    current=(p,desk.policy.view(p)["epoch"])
    if s.get("autoResearch")!=current:
        s["autoResearch"]=current
    return s["autoResearch"]


def voice_auto(ctx):
    """All microphone types share the same personal permission and opt-out."""
    return "research" in ctx.rights and "manualWeb" not in ctx.rights
