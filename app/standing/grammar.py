"""Finite, read-only plans. Neither the model nor a remote page can define a step."""
import re
from .. import pixels, research, public_lookup


class Problem(ValueError):
    """Fixed local diagnostic safe for the owner view."""


LABELS = {
    "release": "Stabile Version",
    "rain": "Regen bei Abfahrt",
    "stock": "Vorrat",
    "offers": "Vorrat und Angebote",
    "devices": "Gerätezustand",
}
TOOLS = {
    "release": ("research",),
    "rain": ("location", "research", "calendar"),
    "stock": ("inventory",),
    "offers": ("inventory", "research"),
    "devices": ("nodes", "home"),
}
PLANS = {
    "release": ["Öffentliche Suche", "Produkt und stabilen Kanal prüfen", "Quellen vergleichen",
                "Version mit letztem Stand vergleichen"],
    "rain": ["Passenden Termin finden", "Fahrzeit und Puffer abziehen", "Regen zur Abfahrtsstunde prüfen",
             "Erinnerungszeit neu berechnen"],
    "stock": ["Artikel lesen", "Freien Bestand und Verbrauch prüfen", "Bedarf beurteilen"],
    "offers": ["Artikel lesen", "Bedarf prüfen", "Nur bei Bedarf öffentliche Angebote suchen",
               "Menge, Preis und Versand vergleichen"],
    "devices": ["Freigegebene Geräte lesen", "Aktualität und Fehler prüfen", "Störung zweimal bestätigen"],
}
# Public labels are validated again immediately before each search.
NAME = r"([^\W\d_][\w+-]{1,28}(?: [\w+-]{1,24}){0,3})"
WATCH = r"(?:beobachte|überwache|verfolge)"
RELEASE = re.compile(
    rf"(?:{WATCH} (?:die (?:veröffentlichungen|versionen|releases) von )?{NAME}"
    r"(?: und (?:informiere mich|gib mir bescheid|sag mir(?: bescheid)?|benachrichtige mich)"
    r" (?:sobald|wenn) (?:es )?eine (?:neue )?stabile (linux )?version(?: für (linux))?"
    r" (?:erscheint|gibt|verfügbar ist|veröffentlicht wird)| auf neue stabile (linux )?versionen(?: für (linux))?))",re.I)
STOCK = re.compile(
    rf"(?:behalte (?:meine[n]? |die |den )?(?:(?:vorräte|bestand|vorrat) (?:von |an )?)?{NAME}"
    r" im auge|(?:beobachte|überwache) (?:meinen |den )?(?:bestand|vorrat) (?:von |an )?"+NAME+r")"
    r"( und (?:suche|finde) (?:bei bedarf |bei knappheit )?(?:nach )?(?:günstige[n]? |passende[n]? )?angebote[n]?)?",re.I)
RAIN = re.compile(
    r"(?:erinnere|warne|benachrichtige) mich (?:rechtzeitig |eine viertelstunde |fünfzehn minuten |(\d{1,2}) minuten )?vor (?:der |meiner )?abfahrt "
    r"(?:falls|wenn) (?:ich (?:einen |den )?(?:regen)?schirm brauche|es (?:regnet|regnen soll|regnen könnte))",re.I)
DEVICES = re.compile(r"(?:(?:prüfe|kontrolliere) (?:regelmäßig |regelmaessig |regelmässig |(täglich) )?ob "
                     r"(?:meine |die )?geräte (?:noch )?(?:ordnungsgemäß |ordnungsgemäss |richtig )?funktionieren|"
                     r"(?:überwache|beobachte) (?:meine geräte|den gerätestatus|meine sensoren))",re.I)
STATUS = {"meine daueraufträge", "welche daueraufträge laufen", "status meiner daueraufträge",
          "wie ist der stand meiner daueraufträge"}
INBOX = {"was haben meine daueraufträge ergeben", "meine auftragshinweise", "lies meine auftragshinweise vor"}
STOP = {"stoppe meine daueraufträge", "pausiere meine daueraufträge"}
QUIET = {"kümmere dich darum und melde dich nur wenn du mich brauchst",
         "melde dich nur wenn du mich brauchst"}
VETO = re.compile(r"(?i)\b(?:nein|nie|nicht|nichts|kein\w*|ohne|statt|abbruch|stopp?|abbrechen|widerruf\w*|"
                  r"beende\w*|ignorier\w*|installier\w*|starte\w*|öffne\w*|lösch\w*|kaufe\w*|"
                  r"sende\w*|schicke\w*|schalte\w*|buch\w*|bestell\w*|exportier\w*)\b")
START = re.compile(r"^(?:dauerauftrag\b|behalte .+ im auge|(?:beobachte|verfolge|überwache) .*(?:version|bestand|vorrat|release)"
                   r"|(?:erinnere|warne|benachrichtige) mich .*vor .*abfahrt|(?:prüfe|kontrolliere) regelmä[sß]+ig )",re.I)


def clean(text):
    return " ".join(re.sub(r"[,!?–-]+(?= |$)|-(?=version)", " ",text.strip().rstrip(".!?"), flags=re.I).split()).removeprefix("Bitte ").removeprefix("bitte ")


def natural(text):
    """Route complete requests and prevent unsupported watch commands becoming auto-searches."""
    if not isinstance(text,str) or not text or len(text)>500 or text.startswith("/"):
        return
    t=clean(text)
    word=t.casefold()
    if word in STATUS:
        return "watchStatus"
    if word in INBOX:
        return "watchInbox"
    if word in STOP:
        return "watchStop"
    if word in QUIET:
        return "watchQuiet"
    if START.match(t) or any(rx.fullmatch(t) for rx in (RELEASE,RAIN,STOCK,DEVICES)):
        return "standing"


def parse(text):
    if (not isinstance(text,str) or not 1<=len(text)<=240 or not text.isprintable()
            or pixels.SECRET.search(text) or research.SUSPICIOUS.search(text) or VETO.search(text)):
        raise Problem("Bitte nur ein öffentliches Produkt oder eine unterstützte lokale Bedingung angeben.")
    t=re.sub(r"^dauerauftrag[: ]+","",clean(text),flags=re.I)
    if m:=RELEASE.fullmatch(t):
        if re.search(r"(?i)\b(?:und|oder|danach|dann|anschließend|beh(?:alte|alt)|überwache|speichere)\b",m[1]):
            raise Problem("Bitte nur ein Produkt angeben.")
        return dict(kind="release",subject=m[1],linux=any(m.groups()[1:]))
    if m:=RAIN.fullmatch(t):
        lead=int(m[1] or "15")
        if not 1<=lead<=60:
            raise Problem("Der Vorlauf muss zwischen einer und 60 Minuten liegen.")
        return dict(kind="rain",lead=lead)
    if m:=STOCK.fullmatch(t):
        name=re.sub(r"(?:s?vorräte|vorrat)$","",m[1] or m[2],flags=re.I).strip()
        if name:
            return dict(kind="offers" if m[3] else "stock",subject=name)
    if m:=DEVICES.fullmatch(t):
        return dict(kind="devices",cadence="daily" if m[1] else "regular")
    raise Problem("Bedingung unklar. Wähle im Kontrollzentrum ein Beispiel und formuliere genau einen Auftrag.")


def phrase(p, q):
    if q["kind"]=="release":
        topic=public_lookup.term(q["subject"],p)
        return public_lookup.term(topic+" stable release"+(" Linux" if q["linux"] else ""),p)
    if q["kind"]=="offers":
        return public_lookup.term(q["public"]+" Preis Versand",p)
    return ""
