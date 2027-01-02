"""Check and explain the permissions of a verified speaker without asking an LLM."""
import json
import re
from .. import public_lookup
from ..authority import TOOL_NAMES
from .dialog import READ
from . import direct
from .profiles import RIGHTS, REQUIRES, normal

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


def classic(front, session):
    """Describe text access without changing the remembered choice or probing the reader."""
    if front.remote or not front.research_enabled:
        return "Ich kann lokal antworten. Die öffentliche Websuche ist auf B1 ausgeschaltet."
    if front.desk and not public_lookup.enabled(front.desk, session["project"]):
        return "Die Websuche ist im Projekt gesperrt. Recherche benötigt mindestens Stufe 2."
    automatic = bool(front.desk and not session.get("publicSearchOff") and not session.get("private"))
    status = "Automatische Websuche im Textchat ist " + ("aktiv" if automatic else "aus") + ". "
    if front.cache[1].get("search") is False:
        return status + "Der lokale Suchdienst hat bei der letzten Prüfung nicht geantwortet."
    return status + ("Ich kann öffentliche Quellen über den Suchdienst von B1 abrufen. "
                     "Sag zum Beispiel „Suche im Internet nach Polarlichtern“.")


def level(ctx, *tools):
    desk = ctx.hub.front.desk
    if ctx.source.startswith("term/"):
        from .personal import PersonalCommand
        if isinstance(ctx, PersonalCommand):
            # The live endpoint is checked separately. It cannot lower an
            # otherwise sufficient subject permission for a personal command.
            ctx.validate()
            return min(desk.policy.limit(ctx.project, t, ctx.cap) for t in ("speakers", *tools))
        return min(ctx.cap, desk.world.level(ctx.project, "speakers", "terminals", *tools))
    return min(desk.policy.limit(ctx.project, t, ctx.cap) for t in ("speakers", *tools))


def personal_device(ctx):
    """Only finite direct commands qualify. Device-specific checks follow at the driver."""
    intent = getattr(ctx, "intent", None)
    if intent and intent.name == "light" and intent.tool == "home":
        return intent.level == 4 and intent.value in {"on", "off"}
    if not intent or intent.name != intent.tool:
        return False
    if intent.name == "wled":
        try:
            return json.loads(intent.value)["op"] in {"off", "chase", "solid", "split", "scene", "dim", "group"}
        except (ValueError, KeyError, TypeError):
            return False
    return (intent.name == "vacuum" and intent.arg not in {"where", "map", "status"}
            or intent.name == "nodes" and intent.arg == "output"
            or intent.name == "cinema" and intent.arg in {"tv", "control", "seek", "start", "resume"})


def permitted(ctx, right):
    """Single decision for personal rights and their declared project dependencies."""
    if (right not in RIGHTS or right not in ctx.rights or ctx.cap < RIGHTS[right]
            or right in REQUIRES and REQUIRES[right] not in ctx.rights):
        return False
    if personal_device(ctx) and right == ctx.intent.name:
        return level(ctx) >= RIGHTS[right]
    if right in LOCAL and level(ctx,*LOCAL[right][1:]) < RIGHTS[right]:
        return False
    return True


def can_navigate(ctx, required=3):
    """Full workshop navigation, including current values and change proposals."""
    personal = direct.allowed(ctx, "settings" if required == 4 else "partner")
    if ctx.source != "browser" or not personal and (not permitted(ctx, "partner")
            or required == 4 and not permitted(ctx, "settings")
            or level(ctx, "partner", "memory") < required):
        return False
    front = ctx.hub.front
    session = front.sessions.get(ctx.sid)
    if not session or session["private"] or not front.session_valid(session):
        return False
    try:
        front.desk.partner.ensure(ctx.project, 2 if personal else required, session)
    except ValueError:
        return False
    return True


VIEW_TOPICS = {"models", "autonomy"}


def can_view(ctx, topic):
    """Only a fixed page in the signed-in browser, never a value, action or proposal."""
    if (topic not in VIEW_TOPICS or ctx.source != "browser" or not ctx.ident
            or "partner" not in ctx.rights or level(ctx) < RIGHTS["partner"]
            or level(ctx, "partner", "memory") < 2 or ctx.short or ctx.overlap
            or ctx.unsafe_transcript or ctx.booking):
        return False
    front = ctx.hub.front
    session = front.sessions.get(ctx.sid)
    if not session or ctx.sid == "device" or not front.session_valid(session):
        return False
    try:
        front.desk.partner.ensure(ctx.project, 2, session)
    except ValueError:
        return False
    return True


def enforce(ctx):
    """Check current project ceilings as well as the verified identity at each access."""
    if ctx.intent.name == "nav" and ctx.intent.arg == "settingsView":
        if ctx.intent.tool != "speakers" or not can_view(ctx, ctx.intent.value):
            raise ValueError()
        return
    right = authorize(ctx)
    if right and direct.allowed(ctx, right):
        return True
    if right and not permitted(ctx,right):
        raise ValueError()
    return False


def authorize(ctx):
    """Apply the same personal gate at dispatch and on subsequent access checks."""
    intent = ctx.intent
    if not ctx.ident:
        raise ValueError()
    if intent.name in {"info", "dialog", "clear", "pause", "capabilities"}:
        return
    right = {"web": "research", "nav": "partner", "why": "initiative",
             "mission": "delegation", "preference": "preferences"}.get(intent.name, intent.name)
    if intent.name == "nodes" and intent.arg == "directory" and intent.value == "sensors":
        right = "adapterRead"
    if intent.name == "preference" and intent.arg == "undo":
        right = "context"
    if right not in RIGHTS or right not in ctx.rights or ctx.cap < RIGHTS[right]:
        raise ValueError()
    if intent.name == "location" and intent.value == "online":
        if not permitted(ctx,"research") or level(ctx,"research")<3:
            raise ValueError()
    return right


def reason(ctx, auto=False):
    """Same gate for a status answer, proposed actions and actual web calls."""
    f = ctx.hub.front
    if f.remote or not f.research_enabled:
        return "Die öffentliche Websuche ist auf B1 ausgeschaltet. Deine Anfrage bleibt lokal."
    if "research" not in ctx.rights:
        return "Die Websuche ist auf B1 aktiv. Für dein Stimmprofil fehlt das Recht Websuche."
    if level(ctx, "research") < 3:
        return "Die Sprachsuche braucht für Sprache und Recherche mindestens Stufe 3."
    if auto and not public_lookup.voice_auto(ctx):
        return "Die automatische Suche ist im Stimmprofil ausgeschaltet. Sag zum Beispiel „Suche im Web nach Polarlichtern“."
    return ""


LOCAL = {
    "location": ("Standort", "location"),
    "files": ("Projektwissen", "files"),
    "calendar": ("Kalender", "calendar"),
    "tasks": ("Aufgaben", "tasks"),
    "nodes": ("Geräteverzeichnis und Raumstatus", "nodes", "home"),
    "adapterRead": ("Aktive Sensorwerte", "adapters", "nodes", "home", "plan"),
    "inventory": ("Inventar", "inventory", "memory"),
    "booking": ("Bestandsbuchungen", "inventory", "memory"),
    "world": ("Arbeitsstand", "world", "memory"),
    "cinema": ("Mediathek durchsuchen", "cinema"),
    "tuya": ("Tuya-Messwerte und Schaltvorschläge", "home", "nodes", "house"),
    "shelly": ("Shelly-Messwerte und Schaltvorschläge", "home", "nodes"),
    "wled": ("WLED-Status", "wled", "nodes", "home"),
    "vacuum": ("Saugerstatus", "vacuum"),
    "scene": ("Raumauskünfte", "cameras", "vision"),
    "timer": ("Timer", "rules"),
    "card": ("Aufgabenentwürfe", "tasks"),
    "light": ("Lichtvorschläge", "home"),
    "ptz": ("Kamerasteuerung", "cameras"),
    "initiative": ("Eigeninitiative", "initiative", "rules"),
    "delegation": ("Projektaufträge", "delegation"),
    "partner": ("Werkstatt", "partner", "memory"),
}


def local(ctx):
    """Report granted functions without accessing any personal records."""
    labels = []
    for right, (name, *tools) in LOCAL.items():
        if not permitted(ctx,right):
            continue
        if ctx.source.startswith("term/") and right not in {"world","location","wled","cinema"} and not (ctx.workspace and right in READ | {"inventory", "booking","nodes","adapterRead"}):
            continue
        if right == "timer" and not ctx.hub.front.desk.automation:
            continue
        if right == "ptz" and ctx.source and (
                not ctx.stream or ctx.stream.grant.cap < 4 or "ptz" not in ctx.stream.flags):
            continue
        if right == "partner" and ctx.source not in ("", "browser"):
            continue
        labels.append(name)
    return labels


def status(ctx):
    sources = local(ctx)
    sources.extend(direct.LABELS[r] for r in direct.LABELS if direct.verified(ctx, r))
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
    response = intro + "Ich kann öffentliche Quellen über B1 abrufen. " + detail
    note = last or "Die Verbindung ist noch nicht geprüft."
    example = " Sag zum Beispiel „Suche im Web nach Polarlichtern“."
    if len(response + example + " " + note) <= 380:
        response += example
    return (response + " " + note)[:380].rstrip()


# Explanations only. Permission checks stay in permitted(), can_navigate() and Access.check().
def _shortfall(ctx, right, *, view_only=False):
    """Report each configured ceiling once, without attributing a project limit to a profile."""
    needed = RIGHTS[right]
    if ctx.cap < needed or right not in ctx.rights or REQUIRES.get(right, right) not in ctx.rights:
        return ""
    view = ctx.hub.front.desk.policy.view(ctx.project)
    missing = []
    if view["maximum"] < needed:
        missing.append(f"globale Obergrenze auf {view['maximum']}")
    # view.level is already capped at the global maximum.
    if view["level"] < min(needed, view["maximum"]):
        missing.append(f"Projektstufe auf {view['level']}")
    tools = ("memory",) if right == "preferences" else LOCAL["partner" if right == "settings" else right][1:]
    if right == "light":
        tools = ()  # Only direct proposals exist. No general Smart Home execution.
    for k in ("speakers", *tools):
        required = 2 if view_only and k in {"partner", "memory"} else needed
        if view["tools"][k] < required:
            missing.append(f"{TOOL_NAMES[k]} auf {view['tools'][k]}")
    if not missing:
        return ""
    verb = "steht" if len(missing) == 1 else "stehen"
    reason = f"Unter Arbeit → Autonomie {verb} {', '.join(missing)}. "
    if view_only:
        return reason + "Öffnen braucht Projekt und Sprachbefehle ab Stufe 3, Werkstatt und Gedächtnis ab 2."
    return reason + f"Nötig ist Stufe {needed}."


def voice_limit_hint(ctx, right, *, view_only=False):
    """Restrict project details to the verified voice in the current local browser."""
    front = ctx.hub.front
    session = front.sessions.get(ctx.sid)
    if (ctx.source != "browser" or not ctx.ident or ctx.short or ctx.overlap or ctx.unsafe_transcript
            or not session or session["private"] or session["project"] != ctx.project
            or front.remote or not front.session_valid(session) or front.desk.initiative.private(ctx.project)):
        return ""
    return _shortfall(ctx, right, view_only=view_only)


def audit(hub, project, person):
    """Owner view of the profile and project ceilings, independent of input selection."""
    from .hub import Access
    ctx = Access(hub, hub.owner, project, "", hub.serial, cap=person.level, rights=person.rights)
    entries = [name for name in local(ctx) if name != LOCAL["light"][0]]
    if "research" in person.rights:
        if hub.front.remote or not hub.front.research_enabled:
            entries.append("Webdienst aus")
        elif level(ctx, "research") < 3:
            entries.append("Web durch Stufenbegrenzung gesperrt")
        else:
            entries.append("Web auf Anfrage" if reason(ctx, True) else "Web auf Anfrage und automatisch")
    if "semantic" in person.rights:
        from ..model_control import settings
        limit = min(level(ctx,"plan"), settings(hub.front.desk,project,person.level)["effective"])
        entries.append("Kritische KI-Ziele mit Bestätigung" if limit>=3 else
                       "KI-Zielvorschläge ohne Ausführung" if limit==2 else "KI-Auswahl durch Stufenbegrenzung gesperrt")
    hints = ["Freigaben nach Stufenprüfung · " + ", ".join(entries)] if entries else []
    devices = {"light": "Lichtvorschläge", "wled": "WLED", "nodes": "ESP-Ausgänge und IR-Tasten",
               "cinema": "Mediengeräte", "vacuum": "Sauger"}
    possible = [label for right, label in devices.items()
                if right in person.rights and level(ctx) >= RIGHTS[right]]
    if possible and not person.review:
        hints.append("Direkte Bedienung mit eigener Gerätefreigabe · " + ", ".join(possible)
                     + ". Unter Arbeit → Geräte je Stimmprofil prüfen. Bestätigungen bleiben erforderlich.")
    groups = {}
    selected = direct.selected(hub.front.desk.policy.view(project), person)
    if selected:
        hints.append("Persönlich für direkte Sprachbefehle · " + ", ".join(direct.LABELS[r] for r in selected)
                     + ". Mit geprüfter Stimme auch an zugelassenen B1-Mikrofonen und privaten Festterminals."
                     + " Getippt mit persönlichem Code. Bestätigungen und Gerätefreigaben bleiben erforderlich.")
    labels = {right: meta[0] for right, meta in LOCAL.items()}
    if ("partner" in person.rights and person.level >= RIGHTS["partner"] and level(ctx) >= 3
            and level(ctx, "partner", "memory") >= 2 and hub.front.desk.partner.enabled):
        hints.append("Im lokalen Browser mit geprüfter Stimme · Modellwahl und Autonomie öffnen."
                     + " Diese beiden Seiten gehören zur Browseroberfläche.")
    labels.update(partner="Navigation der Werkstatt", settings="B1-Einstellungen per Sprache", preferences="Antwortvorlieben")
    for right, name in labels.items():
        if right not in person.rights or right in selected:
            continue
        reason_text = _shortfall(ctx, right)
        if reason_text or (right != "light" and not permitted(ctx, right)):
            groups.setdefault(reason_text or "Persönliche Stufe und Freigaben prüfen.", []).append(name)
    for reason_text, names in groups.items():
        hints.append("Gesperrt · " + ", ".join(names) + " · " + reason_text)
    return hints


def project_catalogue(d,p):
    """Policy snapshot only. Service availability is not a permission grant."""
    from ..authority import TOOLS
    known=getattr(d.front,"cache",(0,{}))[1] or {}
    modules={"inventory":d.inventory.level(p)>0,"partner":d.partner.enabled,
             "research":d.front.research_enabled and not d.front.remote,
             "cinema":d.cinema.enabled,"adapters":d.adapters.enabled,"wled":d.wled.enabled,"world":d.world.enabled,"nodes":d.nodes.enabled or d.discovery.enabled,"terminals":d.world.displays.enabled,
             "rules":d.automation,"practice":bool(d.front.mind.learn),"python":d.python,
             "github":bool(d.repo),"files":bool(d.shelf.epoch(p))}
    probes={"research":"search","speakers":"voice","plan":"quality"}
    result=[]
    for tool in TOOLS:
        limit=d.policy.limit(p,tool)
        probe=known.get(probes.get(tool))
        status=("gesperrt" if not limit else "inaktiv" if not modules.get(tool,True) else
                "nicht erreichbar" if probe is False else "bereit" if probe is True else "ungeprüft")
        result.append(dict(tool=tool,level=limit,status=status))
    return result


def catalogue(ctx):
    """Resolve the effective user catalogue anew on every turn, including terminal restrictions."""
    d=ctx.hub.front.desk
    states={r["tool"]:r["status"] for r in project_catalogue(d,ctx.project)}
    result=[]
    for right,(name,*tools) in LOCAL.items():
        if not permitted(ctx,right):
            continue
        if ctx.source.startswith("term/") and right not in {"world","location","wled","cinema"} and not (
                ctx.workspace and right in READ | {"inventory","booking","partner","nodes","adapterRead"}):
            continue
        if right=="ptz" and (not ctx.stream or "ptz" not in ctx.stream.flags or ctx.stream.grant.cap<4):
            continue
        status=states[tools[0]]
        result.append(dict(tool=right,label=name,minimum=RIGHTS[right],requires=tools,
                           status=status,level=level(ctx,*tools),
                           read=right in READ | {"inventory","partner","world","vacuum","nodes","adapterRead","scene","location"}))
    if "research" in ctx.rights:
        result.append(dict(tool="research",label="Suchdienst",minimum=3,requires=["research"],
                           level=level(ctx,"research"),status=reason(ctx) or states["research"],
                           read=True,automatic=not reason(ctx,True)))
    return result


def describe(ctx):
    rows=catalogue(ctx)
    ordered=sorted(rows,key=lambda r:r["tool"]!="research")
    return " ".join(f"{r['label']} · Stufe {r['level']} · {r['status']}." for r in ordered) or (
        "Für dieses Profil ist nur das lokale Gespräch verfügbar.")
