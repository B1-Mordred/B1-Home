"""Finite personal commands. A second authenticated request must confirm B1 changes."""
from copy import deepcopy
from dataclasses import dataclass
import re
import secrets
import time

from . import capabilities, preferences, profiles
from .. import model_profile
from .self_help import Request, navigation

PERSONAL = {
    "antworte mir kurz": "kurze antworten", "antworte mir ausführlich": "ausführliche antworten",
    "sprich mit mir langsamer": "langsamere sprache", "sprich mit mir schneller": "schnellere sprache",
    "antworte mir sachlich": "sachliche antworten", "duze mich": "duzen", "sieze mich": "siezen",
}
NUMERIC = {"lautstärke": ("volume", 35, 100), "sprechtempo": ("speed", 80, 120),
           "sprechgeschwindigkeit": ("speed", 80, 120), "sarkasmus": ("wit", 0, 25)}
OPTIONS = {
    "antwortlänge": ("length", {"kurz":"brief", "normal":"normal", "ausführlich":"explain", "erläuternd":"explain"}),
    "tonfall": ("tone", {"direkt":"direct", "natürlich":"natural", "trocken":"dry"}),
    "humor": ("humor", {"sanft":"gentle", "trocken":"dry", "dezent":"light"}),
}
LABELS = {v[0]: k.capitalize() for k,v in {**NUMERIC, **OPTIONS}.items()}
NUMBERS = {name: 10*i for i, name in enumerate(
    "null zehn zwanzig dreissig vierzig fünfzig sechzig siebzig achtzig neunzig hundert".split())}
UNITS = "ein zwei drei vier fünf sechs sieben acht neun".split()
NUMBERS.update({unit+"und"+word: tens+i for word,tens in NUMBERS.items() if 20<=tens<100
                for i,unit in enumerate(UNITS, 1)})
NUMBERS.update({name:i for i,name in enumerate(("null eins zwei drei vier fünf sechs sieben acht neun "
               "zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn").split())})
NUMBERS.update({prefix+name:100+i for prefix in ("hundert","einhundert")
                for name,i in NUMBERS.items() if 1<=i<=20})
NUMBERS["einhundert"]=100
MODELS = {"automatisch":"auto", "automatik":"auto", "cpu":"fast",
          "qwen4":"analysis", "qwen 4":"analysis"}
DENIED = ("Unverändert. Für B1-Einstellungen brauchst du Stufe 4 und im Stimmprofil die Rechte "
          "für Navigation und B1-Einstellungen.")
CANCELLED = "Keine gültige Bestätigung für diese Einstellung. Nichts geändert."


@dataclass(frozen=True)
class Pending:
    until: float
    scope: tuple
    phrase: str
    change: Request
    revision: int | str


def parse(text):
    if not text.isprintable() or len(text) > 200:
        return
    t = " ".join(text.casefold().split())
    if profiles.normal(t).startswith("bestätige einstellung"):
        return Request("confirm", "", t.removesuffix(".").removesuffix("!"))
    t = re.sub(r"^(?:hey )?jarvis,? ", "", t.rstrip(".!")).removeprefix("bitte ")
    t = t.removesuffix(" bitte")
    if t in PERSONAL:
        return Request("personal", "settings", PERSONAL[t])
    if re.fullmatch(r"(?:stoppe?|beende|deaktiviere) (?:den )?lernmodus|schalte (?:den )?lernmodus (?:ab|aus)", t):
        return Request("change", "learning", "stop")
    if re.fullmatch(r"(?:starte|aktiviere) (?:den )?lernmodus|schalte (?:den )?lernmodus (?:an|ein)", t):
        return Request("review", "learning")
    if re.fullmatch(r"(?:gib|erhöhe|ändere|setze|stell[e]?|erlaube) (?:mir |meine |die |deine |das )?"
                    r".*\b(?:\w*rechte\b|\w*berechtigung\w*|freigabe\w*|autonomie\w*|stufe \d).*", t) and not re.search(
                    r"\b(?:spracherkennung|sprachoptimierung)\b", t):
        return Request("blocked", "rights")
    m = re.fullmatch(r"(?:stell[e]?|setz[e]?|ändere) (?:bitte )?(?:(?:den|die|das|dein[e]?[ns]?) )?"
                     r"(.+?) auf (.+?)(?: ein)?", t)
    if not m:
        return
    key, value = m.groups()
    if key in NUMERIC:
        field, low, high = NUMERIC[key]
        raw = re.sub(r"(?: prozent| ?%)$", "", value)
        number = int(raw) if re.fullmatch(r"[0-9]{1,3}", raw) else NUMBERS.get(raw, -1)
        if low <= number <= high:
            return Request("change", field, str(number))
        return Request("invalid", field, f"{low} bis {high} Prozent")
    if key in OPTIONS:
        field, choices = OPTIONS[key]
        if value in choices:
            return Request("change", field, choices[value])
        return Request("invalid", field, ", ".join(choices))
    if key in {"modell", "textmodell", "sprachdialog", "sprachmodell", "textdialog"}:
        names = ({"lfm3", "lfm 3"} if model_profile.cpu()=="chat-default" else
                 {"granite", "granite 4.1", "granite 4.1 8b", "granite 4 1 8b"})
        if value in names:
            value = "cpu"
        if value in MODELS:
            return Request("review", "models", ("voice" if key=="sprachdialog" else "dialog") + "/" + MODELS[value])
        return Request("blocked", "models")
    if key in {"spracherkennung", "sprachoptimierung"}:
        if value.startswith("stufe "):
            level = value.removeprefix("stufe ")
            if level in {"0","1","2","3","4"} or NUMBERS.get(level, 5) <= 4:
                return Request("review", "speech", str(NUMBERS.get(level, level)))
        return Request("blocked", "speech")
    if key in {"aktivierungswort", "stimme", "lernmodus", "websuche", "passwort", "anmeldecode"}:
        return Request("blocked", "settings")


def description(request):
    if request.topic == "learning":
        return "Lernmodus für dieses Projekt stoppen und die dauerhafte Lernfreigabe entfernen"
    if request.value.isdecimal():
        value = request.value + " Prozent"
    else:
        choices = OPTIONS[LABELS[request.topic].casefold()][1]
        value = next(k for k,v in choices.items() if v == request.value)
    return f"{LABELS[request.topic]} im aktiven Profil für ganz B1 auf {value} setzen"


def handle(ctx, session, request):
    from .commands import Intent
    from . import direct

    hub, p = ctx.hub, ctx.project
    desk = hub.front.desk
    if request.kind == "blocked":
        return "Diese Änderung ist per Sprache gesperrt. Bitte prüfe die Einstellung selbst am B1."
    if request.kind == "personal":
        desired = Intent("preference", 3, "memory", "save:" + request.value)
        direct.bind(ctx, desired)
        if not preferences.allowed(ctx) and getattr(ctx, "direct_intent", None) is not desired:
            return (capabilities.voice_limit_hint(ctx, "preferences") or
                    "Für persönliche Vorlieben brauchst du Gesprächsrechte, Antwortvorlieben und Stufe 3.")
        ctx.intent = desired
        return preferences.apply(ctx, "save:" + request.value)
    previous = ctx.intent
    ctx.intent = Intent("settings", 4, "partner")
    direct.bind(ctx, ctx.intent)
    # Only the finite character settings travel with the authenticated person.
    # No owner UI, consent changes or profile administration on an audio channel.
    if session is None:
        if (request.kind not in {"change", "invalid", "confirm"} or request.topic == "learning"
                or not direct.allowed(ctx, "settings") and not (
                    capabilities.permitted(ctx, "settings") and capabilities.level(ctx, "partner", "memory") == 4)):
            ctx.intent = previous
            return DENIED
    elif not capabilities.can_navigate(ctx, 4):
        ctx.intent = previous
        why = capabilities.voice_limit_hint(ctx, "settings")
        return "Unverändert. " + why if why else DENIED
    ctx.check()
    if request.kind == "invalid":
        return f"Unverändert. Für {LABELS[request.topic]} gilt {request.value}."
    if request.kind == "review":
        if request.topic == "models" and desk.policy.limit(p, "plan", ctx.cap) < 2:
            return "Die Modellwahl braucht mindestens Planungsstufe 2. Nichts geändert."
        if request.topic == "learning" and not desk.dialog_learning.allowed(p):
            return ("Der persönliche Lernmodus ist hier gesperrt. Den systemweiten Lernmodus verwaltet "
                    "ein Systemadministrator in der Verwaltung. Nichts geändert.")
        if request.topic == "speech" and "context" not in ctx.rights:
            return "Für Sprachoptimierung fehlen die Gesprächsrechte. Nichts geändert."
        hint, ctx.setting = navigation(hub.front, session, request.topic, ctx)
        if ctx.setting and request.value:
            ctx.setting["proposal"] = request.value
        return "Noch nichts geändert. Bitte prüfe die Auswahl und bestätige sie in der Verwaltung. " + hint

    scope = (ctx.sid, ctx.serial, p, desk.policy.view(p)["epoch"], ctx.ident, ctx.channel, ctx.mic)
    pending = ctx.pending_setting
    if request.kind == "confirm":
        if (not pending or pending.scope != scope or time.monotonic() >= pending.until
                or pending.phrase != request.value):
            return CANCELLED
        change = pending.change
    elif request.kind == "change":
        change = request
    else:
        raise ValueError()
    character = hub.front.character
    if change.topic == "learning":
        if session is None:
            return DENIED
        state = desk.dialog_learning.state(p, session)
        if state.get("system"):
            return "Der systemweite Lernmodus lässt sich nur in der Verwaltung mit Bestätigungscode ausschalten."
        if not state["projectActive"]:
            return "Der Lernmodus ist bereits aus."
        revision = state["run"]
    else:
        revision = character.revision
    if request.kind == "change":
        words = " ".join(secrets.SystemRandom().sample(profiles.ALPHABET, 3))
        phrase = "Bestätige Einstellung " + words
        hub.dialog.settings[hub.dialog.key(ctx)] = Pending(
            time.monotonic()+60, scope, phrase.casefold(), change, revision)
        return (description(change) + "? Beginne innerhalb von 60 Sekunden eine neue Anfrage mit „" +
                phrase + "“. Sonst bleibt alles unverändert.")
    if pending.revision != revision:
        return "Die Einstellung wurde inzwischen geändert. Bitte erneut anfordern."
    ctx.check()
    if change.topic == "learning":
        desk.dialog_learning.request(p, session, dict(verb="stop", project=p, run=revision))
        return "Lernmodus im Projekt gestoppt. Die dauerhafte Lernfreigabe wurde entfernt."
    data = deepcopy(character.data)
    value = int(change.value) if change.value.isdecimal() else change.value
    data["profiles"][data["active"]][change.topic] = value
    character.save(data)
    ctx.character_changed = (change.topic, value)
    return "Gespeichert. " + description(change).removesuffix(" setzen") + "."
