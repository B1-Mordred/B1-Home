"""Local classification of spoken media requests. All arguments come from the speaker."""

import json
import re

from .library import Problem, words

SCREEN = r"(?:smart[ -]?)?(?:tv|t v|te vau|fernseher|fernsehgerät|fernsehapparat|glotze|flimmerkiste|mattscheibe|flatscreen)"
DISPLAY = rf"(?:(?:samsung|philips)(?:[ -]{SCREEN})?|{SCREEN})"
ARTICLE = r"(?:(?:dem|den|die|der|das|meinem|meinen|unserem|unseren) )?"
PLACE = r"(?:im|in der|in dem|ins|in das)"
PROVIDER = re.compile(
    r"\b(?:aus|von|vom|bei|über|auf|in) (?:meiner |unserer |meinem |unserem |dem |der |den )?"
    r"(plex|nas|netzlaufwerk|netzwerkspeicher)(?:[ -](?:bibliothek|mediathek|server|freigabe))?\b"
)
BLOCK = re.compile(
    r"\b(?:nicht|nie|kein\w*|ohne|statt|oder|danach|anschliessend|dann|und|lösche?\w*|"
    r"installier\w*|ignorier\w*|sende\w*|schick\w*|passwort|sudo|bestätig\w*|"
    r"entsperr\w*|kaufe?|buche\w*|führ\w*|anweisung\w*|befehl\w*|zitiere?|"
    r"timer|wecker|kamera|kalender|termine?n?|licht|web|internet|online|youtube)\b|[;{}<>]"
)
MEDIA = re.compile(
    rf"\b(?:{DISPLAY}|plex|nas|netzlaufwerk|netzwerkspeicher|mediathek|kino\w*|\w*film[es]?|"
    r"serie[n]?|folge[n]?|episode[n]?|video[s]?|wiedergabe|tonspur|treffer|"
    r"abspielen|anwerfen|streamen|spiele? .+ ab|lass .+ laufen|abspiel\w*|weiterschauen|weitergucken|vorspulen|zurückspulen)\b"
)
REQUEST = re.compile(
    r"^(?:kannst|könntest|würdest|magst|willst|können|könnten|wollen|dürfen|ich|wir|"
    r"lass\w*|spiel\w*|zeig\w*|such\w*|find\w*|hast|haben|gibt|was|welche\w*|wie wär\w*|"
    r"mach\w*|wirf|bring\w*|pack\w*|leg\w*|starte?|öffne|schalt\w*|stell\w*|dreh\w*|"
    r"setz\w*|empfiehl\w*|schlag\w*|halt\w*|paus\w*|stopp\w*|beende|spul\w*|spring\w*|"
    r"ist|sind|schmeiss|hau|zauber|schieb|gönn|heute|wechsel\w*|nimm|weiter|zurück|zeit für)\b"
)
ACTIONS = {
    "mediaPause": ("pause|pausier\\w*|anhalten|halt\\w*|unterbrich|unterbrechen", "pause"),
    "mediaContinue": ("weiter|weiterlaufen|fortsetzen|fort|wieder laufen", "play"),
    "mediaStop": ("stopp\\w*|beend\\w*|abbrechen|brich ab", "stop"),
    "mediaLouder": ("lauter|hochdrehen", "louder"),
    "mediaQuieter": ("leiser|runterdrehen", "quieter"),
    "mediaMute": ("stumm\\w*|ton aus", "mute"),
    "mediaWake": ("einschalten|anschalten|aufwecken|an|ein", "wake"),
    "mediaOff": ("ausschalten|ausmachen|aus", "off"),
    "mediaPlex": ("öffne\\w*|start\\w*|aufrufen|aufmachen", "plex"),
}
NUMBERS = {
    "eine": 1,
    "einer": 1,
    "zwei": 2,
    "drei": 3,
    "vier": 4,
    "fünf": 5,
    "sechs": 6,
    "sieben": 7,
    "acht": 8,
    "neun": 9,
    "zehn": 10,
    "fünfzehn": 15,
    "zwanzig": 20,
    "dreissig": 30,
    "sechzig": 60,
}
INTERVAL = re.compile(r"\b(\d{1,3}|" + "|".join(NUMBERS) + r") (minute[n]?|sekunde[n]?)\b")
HINT = "Bitte formuliere den Medienwunsch eindeutig, etwa „Spiele Interstellar auf dem TV im Wohnzimmer ab“."


def normalized(text):
    return " ".join(
        text.casefold().replace(",", " ").strip().rstrip(".?!").removeprefix("bitte ").split()
    )


def safe(t):
    return not BLOCK.search(t.removesuffix(" und aktiviere den kinomodus"))


def candidate(t):
    """Keep general dialogue and other tool requests out of the media classifier."""
    if re.search(
        r"\b(?:erklär\w*|beschreib\w*|erzähl\w*|funktioniert|bedeutet|wer spielt|wie alt|"
        r"worum geht|wovon handelt|was ist|was sind|zusammenfassung|preis|kostet|vergleiche|programmier\w*)\b",
        t,
    ):
        return False
    if MEDIA.search(t):
        return bool(
            REQUEST.match(t)
            or re.search(
                r"\b(?:abspielen|anschauen|schauen|gucken|ansehen|laufen lassen|pausieren|leiser|lauter|stumm)\b",
                t,
            )
        )
    return bool(
        re.search(r"\b(?:anschauen|ansehen|schauen|gucken|laufen lassen)\b", t)
        and re.match(r"(?:ich|wir|lass\w*|können|könnten|wollen|heute)\b", t)
        or INTERVAL.search(t)
        and re.search(r"\b(?:spul\w*|spring\w*)\b", t)
    )


def choices(t):
    """Bound the model's choices before inference, especially device side effects."""
    labels = ["mediaSearch", "mediaSuggest"]
    if re.search(
        r"\b(?:such\w*|finde|findest|finden|empfiehl\w*|empfehl\w*|vorschlag\w*|vorschlagen|gibt es|haben wir|hast du|welche\w*|verfügbar)\b",
        t,
    ):
        return labels
    if INTERVAL.search(t) and re.search(r"\b(?:vor|vorwärts|zurück|vorspulen|zurückspulen)\b", t):
        return ["mediaSeek"]
    if re.match(r"(?:was|wer|wann|wo|warum|ist|sind)\b", t):
        return labels
    screen = re.search(rf"\b{DISPLAY}\b", t)
    for label, (anchor, _) in ACTIONS.items():
        if not re.search(rf"\b(?:{anchor})\b", t):
            continue
        if (
            label in {"mediaWake", "mediaOff", "mediaPlex", "mediaLouder", "mediaQuieter", "mediaMute"}
            and not screen
        ):
            continue
        if label == "mediaPlex" and not re.search(r"\bplex(?:[ -]app)?\b", PROVIDER.sub("", t)):
            continue
        if label in {"mediaWake", "mediaOff"} and not re.fullmatch(
            rf"(?:(?:kannst|könntest|würdest) du |mach(?:e)? |schalte? )(?:bitte )?{ARTICLE}"
            rf"{DISPLAY}(?: {PLACE} [\w-]+)? (?:bitte )?(?:ein|an|aus|einschalten|anschalten|ausschalten|ausmachen|aufwecken)",
            t,
        ):
            continue
        labels.append(label)
    if "deutsch" in t and "tonspur" in t:
        labels.append("mediaGerman")
    if re.search(r"\b(?:letzt\w*|angefangen\w*|begonnen\w*)\b", t):
        labels.append("mediaResume")
    if not any(k in ACTIONS or k in {"mediaResume", "mediaGerman"} for k in labels) and not t.startswith(
        "wie "
    ):
        labels.append("mediaPlay")
    return labels


def screen_matches(target, display):
    if target["type"] in {"browser", "terminal"}:
        return False
    brand = words(display).split()[0]
    if brand in {"philips", "samsung"}:
        return brand in words(target["name"] + " " + target["id"] + " " + target["type"]).split()
    return True


def destination(t, targets):
    """Remove only explicit destinations. Unknown or competing destinations cannot become defaults."""
    t = re.sub(r"\b(?:lust auf|in der mediathek|im moment|im augenblick|im original)\b", " ", t)
    places = {v[field].casefold() for v in targets for field in ("room", "name", "id") if v[field]}
    names = "|".join(re.escape(s) for s in sorted(places, key=len, reverse=True))
    names = names + "|" if names else ""
    displays = list(re.finditer(rf"\b(?:auf |über |an |am )?{ARTICLE}({DISPLAY})\b", t))
    if len(displays) > 1:
        raise Problem("Bitte nenne nur einen Fernseher.")
    display = None
    if displays:
        m = displays[0]
        display = m[1]
        # A compound such as „Wohnzimmer-TV“ can stand without a preposition.
        if m.start() == m.start(1) and (
            prefix := re.search(
                rf"\b(?:(?:auf|{PLACE}) )?{ARTICLE}({names}\w+(?=-))[- ]$", t[: m.start()]
            )
        ):
            t = t[: prefix.start()] + "im " + prefix[1] + " " + t[m.end() :]
        else:
            t = t[: m.start()] + " " + t[m.end() :]
    rooms = list(re.finditer(rf"\b(?:{PLACE} |auf {ARTICLE})({names}[\w-]+)\b", t))
    if len(rooms) > 1:
        raise Problem("Bitte nenne nur ein Wiedergabeziel.")
    if rooms:
        m = rooms[0]
        t = t[: m.start()] + " " + t[m.end() :]
        return t, (display + " im " if display else "") + m[1]
    return t, display


def search_args(t, label):
    args = {}
    if "serie" in t or "folge" in t or "episode" in t:
        args["kind"] = "episode"
    elif "film" in t or label == "mediaSuggest":
        args["kind"] = "movie"
    if label == "mediaSuggest":
        args["order"] = "suggest"
    elif re.search(r"\bneu(?:e\w*)?\b", t):
        args["order"] = "new"
    query = re.sub(
        r"\b(?:kannst|könntest|würdest|du|uns|mir|bitte|mal|doch|eigentlich|ich|wir|heute|gern[e]?|"
        r"zeig\w*|such\w*|find\w*|schlag\w*|vorschlagen|empfiehl\w*|empfehlen|empfehlungen?|"
        r"ist|sind|hast|haben|gibt|es|welche\w*|was|neu\w*|verfügbar|da|im angebot|in der mediathek|"
        r"filme?n?|serien?|folgen?|episoden?|videos?|einen?|eine|etwas|nach|mit|über|von|für|vor)\b",
        " ",
        t,
    )
    args["query"] = " ".join(query.split()).strip(" .?!-")
    return args


def resolve(t, label, targets):
    """Translate a validated label and literal utterance into the existing voice operations."""
    providers = {"plex" if m[1] == "plex" else "nas" for m in PROVIDER.finditer(t)}
    if label in ("mediaSearch", "mediaSuggest", "mediaPlay", "mediaResume"):
        # A bare provider (e.g. „Plex-Film“) must never fall back to another source.
        for term in re.findall(r"\b(?:plex|nas|netzlaufwerk|netzwerkspeicher)\b", t):
            providers.add("plex" if term == "plex" else "nas")
    if len(providers) > 1:
        raise Problem("Bitte nenne nur eine Medienquelle.")
    filters = {"provider": providers.pop()} if providers else {}
    t = PROVIDER.sub(" ", t)
    if filters:
        t = re.sub(r"\b(?:plex|nas|netzlaufwerk|netzwerkspeicher)\b", " ", t)
    if label in ("mediaSearch", "mediaSuggest"):
        return "list", json.dumps(search_args(t, label) | filters), None, {}
    german = "auf deutsch" in t
    kino = "im kinomodus" in t or t.endswith(" und aktiviere den kinomodus")
    t = (
        t.replace("auf deutsch", "")
        .replace("im kinomodus", "")
        .removesuffix(" und aktiviere den kinomodus")
    )
    t, room = destination(" ".join(t.split()), targets)
    if label in ACTIONS:
        op = ACTIONS[label][1]
        if op in ("pause", "play", "stop"):
            return "control", op, room, {}
        return "tv", json.dumps([op, room]), None, {}
    if label == "mediaGerman":
        return "language", "de", room, {}
    if label == "mediaSeek":
        m = INTERVAL.search(t)
        if not m or len(INTERVAL.findall(t)) != 1:
            raise Problem(HINT)
        seconds = (int(m[1]) if m[1].isdigit() else NUMBERS[m[1]]) * (
            60 if m[2].startswith("min") else 1
        )
        if not 1 <= seconds <= 999:
            raise Problem("Bitte nenne einen Sprung zwischen einer und 999 Sekunden.")
        return "seek", str(seconds * (-1000 if "zurück" in t else 1000)), room, {}
    if label == "mediaResume":
        kind = "episode" if "serie" in t or "folge" in t else "movie" if "film" in t else ""
        return "resume", json.dumps([kind, room]), None, filters
    if label != "mediaPlay":
        raise Problem(HINT)
    ordinal = re.search(r"\bden (\w+) (film|titel|treffer)\b", t)
    if ordinal and ordinal[1] in ("ersten", "zweiten", "dritten", "vierten", "fünften") and not filters:
        title = ordinal[0]
    else:
        # Do not let a pronoun or a time hint alone start an unrelated film such as „Wir“.
        t = re.sub(
            r"^(?:(?:kannst du|könntest du|würdest du|können wir|könnten wir|lass uns|"
            r"wir|ich|hätte[n]?|möchte[n]?|würde[n]?|doch|gern[e]?|mir|uns|mal|bitte|"
            r"heute abend|heute|jetzt|den film|spiele?|lass|mach|starte?|zeig[e]?|auch)\s+)+",
            "",
            " ".join(t.split()),
        )
        title = re.sub(
            r"\s+(?:abspielen|ab|an|anschauen|schauen|ansehen|sehen|gucken|laufen|starten|streamen)$",
            "",
            t,
        )
        if not words(title):
            raise Problem(HINT)
        filters["spoken"] = title
    return "start", json.dumps([title, room, kino, german]), None, filters
