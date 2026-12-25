"""Explain the effective permissions of the current, verified channel without asking an LLM."""
import re
from .profiles import normal

ACCESS = re.compile(
    r"(?:(?:warum|wieso|weshalb) )?(?:(?:hast|kannst|darfst|bist|kommst|verfügst|greifst) du|"
    r"welche (?:informations)?quellen (?:nutzt|hast|kennst|verwendest) du|"
    r"auf welche (?:informations)?quellen (?:hast du zugriff|kannst du zugreifen)|"
    r"wie (?:aktuell|neu) (?:ist dein wissen|sind deine daten)|ist (?:deine |die )?websuche)\b"
    r"(?: \w+){0,14}")
SUBJECT = re.compile(r"\b(?:internet\w*|web|www|websuche|online|netz|recherchieren|"
                     r"informationsquellen|informationen|quellen|datenquellen|werkzeuge[n]?|tools|wissen|daten|suchmaschine\w*)\b")
DENIAL = re.compile(
    r"(?i)\b(?:ich|mir|als (?:ki|sprachmodell)|leider|mein)\b[^.!?]{0,110}\b"
    r"(?:kein\w*|nicht|fehlt|ohne|weder)\b[^.!?]{0,80}\b"
    r"(?:zugriff|zugang|internetzugang|internetzugriff|internet|websuche|online|web|"
    r"informationsquellen|echtzeit\w*|aktuelle[nr]? (?:daten|informationen))\b"
    r"|\b(?:ich kann|ich darf)\b[^.!?]{0,70}\b(?:internet|online|web)\b[^.!?]{0,30}\bnicht\b")


def question(text):
    t = normal(text).removeprefix("jarvis ").removeprefix("bitte ")
    if t in {"auf welche tools hast du zugriff", "auf welche werkzeuge hast du zugriff",
             "welche tools hast du", "welche tools kannst du nutzen", "welche werkzeuge hast du",
             "welche werkzeuge kannst du nutzen", "welche quellen kannst du nutzen", "was kannst du",
             "welche quellen stehen dir zur verfügung", "welche tools stehen dir zur verfügung",
             "was weisst du denn eigentlich", "worauf hast du zugriff", "auf was hast du zugriff", "auf welche daten hast du zugriff",
             "hast du überhaupt zugriff auf informationsquellen", "bist du mit dem internet verbunden",
             "internetstatus", "webstatus", "quellenstatus", "welche informationsquellen stehen dir zur verfügung"}:
        return True
    if re.fullmatch(r"(?:kannst|könntest|würdest) du (?:bitte )?.+ (?:im internet|im web|online) "
                    r"(?:nachsehen|nachschauen|recherchieren|suchen|prüfen)", t):
        return False
    if re.search(r"\b(?:erklär\w*|erzähl\w*|funktioniert|bedeutet|aufgebaut|entstanden|beschreib\w*)\b", t):
        return False
    if not ACCESS.fullmatch(t) or not SUBJECT.search(t):
        return False
    # Keep topical research requests in the normal public-term parser.
    return not re.search(r"\b(?:nach (?!informationen suchen$)|zu |über (?!einen? |das internet|internet)|"
                         r"wie viel|welche version|wer |was |wann |ob |wetter|preis\w*)", t) and not re.search(
                         r"\b(?:suchen|nachsehen|nachschauen|recherchieren|prüfen) .+", t)


def classic(front):
    if not front.research_enabled:
        return "Ich kann lokal antworten. Die öffentliche Websuche ist auf B1 ausgeschaltet."
    if front.cache[1].get("search") is False:
        return "Websuche ist aktiviert. Der lokale Suchdienst hat bei der letzten Prüfung nicht geantwortet."
    return ("Ich kann öffentliche Quellen über den Suchdienst von B1 abrufen. "
            "Sag zum Beispiel „Suche im Internet nach Polarlichtern“. Die Verbindung ist noch nicht geprüft.")


def level(ctx, *tools):
    desk = ctx.hub.front.desk
    if ctx.source.startswith("term/"):
        return min(ctx.cap, desk.world.level(ctx.project, "speakers", "terminals", *tools))
    return min(desk.policy.limit(ctx.project, t, ctx.cap) for t in ("speakers", *tools))


def reason(ctx, auto=False):
    """Same gate for a status answer, proposed actions and actual web calls."""
    f = ctx.hub.front
    if f.remote or not f.research_enabled:
        return "Die öffentliche Websuche ist auf B1 ausgeschaltet. Deine Anfrage bleibt lokal."
    if "research" not in ctx.rights:
        return "Die Websuche ist auf B1 aktiv. Für dein Stimmprofil fehlt hier das Recht Websuche."
    if level(ctx, "research") < 3:
        return "Die Sprachsuche braucht für Sprache und Recherche mindestens Stufe 3."
    if ctx.source == "device" and not ctx.hub.stations.device:
        return "Für das ALSA-Mikrofon fehlt die Gerätezuordnung. Die Anfrage bleibt lokal."
    if ctx.source == "browser":
        if "offline" + ctx.channel.split("/")[-1] in ctx.rights:
            return "Die Websuche ist für diesen Mikrofonplatz gesperrt."
        if not ctx.hub.web_input(ctx):
            return "Dieses Mikrofon hat keine Webfreigabe. Unter Stimmen kannst du die Mikrofonzuordnung prüfen."
    if auto and ("autoWeb" not in ctx.rights or level(ctx, "research", "rules") < 4):
        return "Die automatische Suche erfordert eine eigene Freigabe und Stufe 4 für Sprache, Recherche und Regeln."
    return ""


def local(ctx):
    labels = []
    for right, tool, name in (("files","files","Projektwissen"), ("calendar","calendar","Kalender"),
                              ("tasks","tasks","Aufgaben"), ("nodes","nodes","Raumstatus"),
                              ("world","world","Arbeitsstand"), ("vacuum","vacuum","Saugerstatus"),
                              ("scene","cameras","Raumauskünfte")):
        if right in ctx.rights and level(ctx, tool) >= 3:
            labels.append(name)
    return labels


def status(ctx):
    sources = local(ctx)
    intro = ("Lokal freigegeben sind " + ", ".join(sources) + ". " if sources else
             "Ich kann lokal antworten. ")
    blocked = reason(ctx)
    if blocked:
        return intro + blocked
    detail = ("Automatische Suche bei aktuellen Fragen und Wissenslücken ist aktiv." if not reason(ctx, True) else
              "Bitte fordere die Suche ausdrücklich an.")
    last = ctx.hub.quality.last_web(ctx.project) if hasattr(ctx.hub, "quality") else ""
    if ctx.hub.front.cache[1].get("search") is False and not last:
        return intro + "Websuche ist freigegeben. Der lokale Suchdienst hat bei der letzten Prüfung nicht geantwortet."
    return (intro + "Ich kann öffentliche Quellen über B1 abrufen. " + detail +
            " Sag zum Beispiel „Suche im Web nach Polarlichtern“. " +
            (last or "Die Verbindung ist noch nicht geprüft."))[:380]


def audit(hub, project, person, registered):
    """Owner view of configured ceilings. No probe, device name or data access."""
    from .hub import Access
    result = []
    for source, rights in person.rights.items():
        cap = person.cap(source)
        if hub.project == project and hub.stations.config:
            cap = min(cap, hub.stations.config["sources"].get(source, 4))
        ctx = Access(hub, hub.owner, project, source, hub.serial, cap=cap, rights=rights)
        entries = local(ctx)
        if "research" in rights:
            if not hub.front.research_enabled:
                entries.append("Webdienst aus")
            elif level(ctx, "research") < 3:
                entries.append("Web durch Stufenbegrenzung gesperrt")
            elif source == "browser" and not any("offline"+k not in rights for k in registered):
                entries.append("kein Mikrofon mit Webfreigabe")
            elif source == "device" and not hub.stations.device:
                entries.append("keine ALSA-Zuordnung")
            else:
                entries.append("Web auf Anfrage")
                if "autoWeb" in rights:
                    entries.append("automatisch" if level(ctx,"research","rules") >= 4 else "Automatik unter Stufe 4")
        if "semantic" in rights:
            entries.append("KI-Auswahl" if level(ctx,"plan") >= 3 else "KI-Auswahl durch Planung gesperrt")
        if entries:
            result.append(f"{source} · Freigaben nach Stufenprüfung · " + ", ".join(entries))
    return result
