"""Local JARVIS help. Only complete user utterances can select fixed UI destinations."""
import re
from typing import NamedTuple

from .. import character, model_control, model_status
from . import adaptive, capabilities, profiles


PRODUCT = "JARVIS 14.5"


class Request(NamedTuple):
    kind: str
    topic: str
    value: str = ""


# The path remains useful on a voice-only client or if a control is unavailable.
PATHS = {
    "settings": "Einstellungen",
    "system": "Projekte → System → KI-Kontrollzentrum",
    "models": "Projekte → System → Modellwahl für dieses Projekt",
    "tests": "Projekte → System → Lokale Modelltests",
    "supply": "Einstellungen → System → Modellwarnung",
    "learning": "Projekte → System → Lernmodus für Dialoge",
    "rights": "Stimmen → Stimmprofil → Bearbeiten",
    "autonomy": "Projekte → Autonomie",
    "speech": "Stimmen → Stimmprofil → Sprachoptimierung",
    "diagnostics": "Stimmen → Dialogqualität",
    "profiles": "Stimmen → Stimmprofile",
    "audio": "Einstellungen → Audio → Eingabe",
    "output": "Einstellungen → Audio → Ausgabe",
    "read": "Einstellungen → Audio → Antworten vorlesen",
    "memory": "Einstellungen → Gedächtnis & Skills",
    "web": "Projekte → Wissen → Websuche",
    "character": "Einstellungen → Stimme & Persönlichkeit",
    **{key: "Einstellungen → Stimme & Persönlichkeit → " + label for key, label in {
        "voice": "Lokale Piper-Stimme", "wake": "Aktivierungstext", "tone": "Ton",
        "length": "Antwortlänge", "speed": "Sprechtempo", "volume": "Lautstärke",
        "wit": "Sarkastischer Unterton", "humor": "Humor"}.items()},
}
TOPICS = {
    "settings": "einstellungen|einstellung|optionen|konfiguration|systemeinstellungen",
    "system": "ki kontrollzentrum|ki kontroll zentrum|systemstatus",
    "models": ("modellwahl|modellauswahl|modellverwaltung|modellmanagement|modellsteuerung|modelle|modell|"
               "ki modell|ki modelle|sprachmodelle|sprachmodell|modellautomatik|modellwechsel|modelloptimierung|"
               "automatische modellwahl|automatische modellauswahl|automatische modellbewertung"),
    "tests": "modellvergleich|modelltests|modell tests|lokale modelltests|modelltest",
    "supply": "modellversorgung|modellwarnung|modellwarnungen|fehlenden modelle|fehlende modelle|modellstatus",
    "learning": "lernmodus|lern modus|dialog lernmodus|dialoglernen|lernmodus für dialoge|learning mode|lernen",
    "speech": ("spracherkennung|sprach erkennung|sprachoptimierung|sprachvergleich|spracherkennungsvergleich|"
               "automatische spracherkennung|automatischen spracherkennungsvergleich|asr|sprachtest|"
               "automatischer spracherkennungsvergleich|automatische sprachoptimierung"),
    "diagnostics": "dialogqualität|sprachdiagnose",
    "profiles": "stimmen|stimmprofile|stimmprofil|sprechererkennung|stimmprüfung|sprecherprüfung",
    "rights": "rechte|berechtigungen|freigaben|stimmrechte|werkzeugrechte|benutzerrechte|sprachberechtigungen",
    "autonomy": "autonomie|autonomiestufe|autonomiestufen|freigabelevel|projektstufe|projektfreigaben|projektberechtigungen",
    "character": "persönlichkeit|charakter|soul|stimme und persönlichkeit",
    "voice": "stimme|sprachsynthese|piper stimme",
    "wake": "aktivierungswort|aktivierungstext|wake word|wakeword|weckwort",
    "length": "antwortlänge|länge der antworten", "speed": "sprechtempo|sprechgeschwindigkeit",
    "volume": "lautstärke|sprachlautstärke", "tone": "tonfall|ton", "wit": "sarkasmus",
    "humor": "humor", "audio": "audio|mikrofon|mikrofone|mikrofoneingang|spracheinstellungen",
    "output": "lautsprecher|audioausgabe", "read": "vorlesen|sprachausgabe",
    "memory": "gedächtnis|gedächtnis und skills|langzeitgedächtnis",
    "web": "websuche|automatische websuche|internetsuche",
}
ALIASES = {alias: key for key, names in TOPICS.items() for alias in names.split("|")}
ARTICLE = r"(?:(?:mein(?:e[nmrs]?)?|dein(?:e[nmrs]?)?|die|den|das|der|dem|des|zur|zum) )?"
SCREEN = r"(?:auf (?:dem |meinem |deinem |den )?(?:bildschirm|screen|display|monitor)|am bildschirm|im browser|in der oberfläche)"
SHOW = re.compile(r"(?:zeig(?:e)?|öffne|öffne mir|blende|ruf(?:e)?|geh(?:e)? zu|navigiere zu)"
                  rf" (?:bitte )?(?:mir )?(?:bitte )?(?:{SCREEN} )?(.+)")
ASK_SHOW = re.compile(rf"(?:kannst|könntest|würdest) du (?:mir )?(?:bitte )?(?:mir )?(?:{SCREEN} )?"
                      r"(.+?) (?:anzeigen|zeigen|öffnen|aufrufen|einblenden)")
EXPLAIN = re.compile(r"(?:(?:(?:erklär|beschreib|erzähl)[e]?|sag) (?:mir )?(?:bitte )?(?:etwas |mehr )?(?:über )?|"
                     r"was (?:ist|sind|bedeutet|macht|kann) |wie (?:funktionieren|funktioniert|ist|läuft|hoch ist|kann ich|arbeitest du mit) |"
                     r"welche[rns]? |wo (?:finde ich|ist|sind) |wo kann ich |ist |sind )(.+)")


def topic(words):
    words = re.sub(rf" {SCREEN}$", "", words)
    words = re.sub("^" + ARTICLE, "", words.removeprefix("bitte ").removeprefix("mal "))
    words = re.sub(r"^einstellung(?:en)? (?:für |zum |zur |von |der |des )?" + ARTICLE, "", words)
    words = re.sub(r" ?einstellung(?:en)?$", "", words) if words not in ALIASES else words
    return ALIASES.get(words)


def parse(text):
    if not text.isprintable() or len(text) > 250 or text.startswith("/"):
        return
    t = profiles.normal(text).removeprefix("hey jarvis ").removeprefix("jarvis ")
    t = t.removeprefix("bitte ").removesuffix(" bitte")
    if re.fullmatch(r"(?:zeig[e]? mir (?:bitte )?(?:das|diese einstellung|die einstellung dazu)"
                    rf"(?: {SCREEN})?|öffne (?:das|die einstellung dazu)|wo finde ich das)", t):
        return Request("follow", "")
    if re.fullmatch(r"was kannst du (?:mir )?über dich(?: selbst| selber)? (?:sagen|erzählen|erklären)", t):
        return Request("ask", "identity")
    if t in {"wer bist du", "wer bist du eigentlich", "was bist du", "was ist jarvis", "wer oder was bist du",
             "was weisst du über dich", "was weisst du über dich selbst", "erzähl mir von dir",
             "wie heisst du", "stell dich vor", "was ist b1 home", "wie funktionierst du eigentlich",
             "wer bist du und was kannst du", "was weisst du über dich selber", "stell dich mir vor", "wie funktionierst du",
             "erkläre dich selbst", "erkläre mir wie du funktionierst"} or re.fullmatch(
            r"(?:erzähl|erklär|sag)e? (?:mir )?(?:bitte )?(?:etwas |mehr |was )?über dich(?: selbst)?", t):
        return Request("ask", "identity")
    if re.fullmatch(r"(?:(?:sag|nenn)e? mir )?(?:(?:welche|was ist|wie lautet|wie ist) )?"
                    r"(?:(?:deine|die|deine aktuelle|jarvis|die aktuelle|deine software) )?"
                    r"version(?: von jarvis)?(?: hast du| bist du| nutzt du| läuft (?:hier|auf b1)| ist installiert)?", t):
        return Request("ask", "version")
    if re.fullmatch(r"(?:zeig|erklär|beschreib)e? (?:mir )?(?:bitte )?deine (?:funktionen|fähigkeiten|möglichkeiten)", t):
        return Request("ask", "abilities")
    if t in {"was kannst du", "was kannst du alles", "was kannst du für mich tun", "was kannst du für mich machen",
             "was sind deine möglichkeiten", "was sind deine funktionen", "was sind deine fähigkeiten", "was kannst du selbst",
             "was genau kannst du", "was kannst du für mich erledigen", "was kannst du eigentlich",
             "welche funktionen hast du", "welche fähigkeiten hast du", "erklär mir was du alles kannst",
             "erkläre mir was du alles kannst", "was darfst du", "was darf ich"}:
        return Request("ask", "abilities")
    if t in {"auf welcher version läufst du", "auf welchem versionsstand bist du",
             "welche jarvis version bist du", "welche version von jarvis bist du", "was ist deine versionsnummer"}:
        return Request("ask", "version")
    if t in {"wie lernst du", "lernst du gerade", "bist du im lernmodus", "lernst du mit", "ist der lernmodus an"}:
        return Request("ask", "learning")
    if re.fullmatch(r"(?:mit welchem|welches?|was für ein) (?:ki |sprach|ki sprach)?modell[e]?"
                    r" (?:nutzt|verwendest|benutzt|hast|bist|arbeitest) du(?: aktuell| gerade| im moment)?"
                    r"(?: (?:für|im) (?:den |die )?(?:sprachdialog|textchat|chat|dialog|sprache))?"
                    r"|welches modell (?:ist aktiv|läuft(?: gerade)?)", t):
        return Request("ask", "models")
    if re.fullmatch(r"welche (?:ki )?modelle (?:fehlen(?: dir)?|sind (?:installiert|vorhanden|verfügbar)|"
                    r"hast du installiert|stehen dir zur verfügung)(?: auf b1)?", t):
        return Request("ask", "supply")
    if t in {"wie wählst du deine modelle aus", "wie wechselst du das modell",
             "welches modell verwendest du für sprachantworten", "wie entscheidest du welches modell du nutzt",
             "welche ki nutzt du", "welche modelle sind aktiv"}:
        return Request("ask", "models")
    if t in {"wie erkennst du mich", "wie erkennst du meine stimme"}:
        return Request("ask", "profiles")
    if t in {"welchen spracherkenner nutzt du", "wie erkennst du sprache", "wie verstehst du mich",
             "wie läuft der auto spracherkennungsvergleich und aktivierung ab",
             "wie läuft der automatische spracherkennungsvergleich und die aktivierung ab",
             "wie läuft der automatische spracherkennungsvergleich ab", "welche spracherkennung verwendest du"}:
        return Request("ask", "speech")
    if t in {"welche stufe habe ich", "welche freigaben habe ich aktuell", "was darf ich per sprache",
             "welche rechte hat mein stimmprofil", "welche rechte hast du hier", "was darfst du für mich tun"}:
        return Request("ask", "rights")
    if t in {"was ist dein aktivierungswort", "wie aktiviere ich dich", "wie funktioniert die sprachaktivierung"}:
        return Request("ask", "wake")
    if t in {"welche einstellungen kann ich per sprache ändern", "was kann ich per sprache ändern",
             "kann ich einstellungen per sprache ändern", "wie ändere ich deine einstellungen",
             "welche einstellungen gibt es", "welche einstellungen kann ich ändern"}:
        return Request("ask", "settings")
    if m := SHOW.fullmatch(t) or ASK_SHOW.fullmatch(t):
        words = re.sub(r" (?:an|auf|ein)$", "", m[1])
        if key := topic(words):
            return Request("show", key)
        if re.search(r"\b\w*einstellung(?:en)?\b", words):
            return Request("ask", "unknown")
    if m := re.fullmatch(r"(?:kannst|könntest|würdest) du (?:mir )?(?:bitte )?(.+) erklären", t):
        t = "erkläre " + m[1]
    if m := re.fullmatch(r"(?:erklär|sag)e? mir (?:bitte )?(wie .+|was .+)", t):
        t = m[1]
    if m := re.fullmatch(r"(?:(?:kannst|könntest) du mir (?:bitte )?erklären )?wie (.+) funktioniert", t):
        t = "wie funktioniert " + m[1]
    if m := EXPLAIN.fullmatch(t):
        words = re.sub(r" (?:habe ich|hast du|nutzt du|verwendest du|ist aktiv|aktiv|aktiviert|eingeschaltet|"
                       r"eingestellt|konfiguriert|gerade eingeschaltet|ändern|einstellen|finden|ab|gerade aktiv|aktuell aktiv)$", "", m[1])
        if key := topic(words):
            return Request("ask", key)


def follow(reference):
    if reference and reference[0] == "help" and reference[1] in PATHS:
        return Request("show", reference[1])
    return Request("ask", "unknown")


def navigation(front, session, topic, ctx=None):
    if topic in {"rights", "speech", "profiles", "diagnostics"} and not front.speakers.available:
        return "Die Stimmverwaltung ist auf diesem B1 nicht verfügbar.", None
    target = dict(topic=topic, project=session["project"])
    if ctx and topic in {"rights", "speech", "profiles"}:
        target["profile"] = ctx.ident
    return "Du findest die Einstellung unter " + PATHS[topic] + ".", target


def named(model):
    from ..model_profile import cpu_label
    return {"fast": cpu_label(), "analysis": "Qwen4", "auto": "automatisch"}.get(model, model)


async def models(front, p, ctx):
    from .commands import quality_allowed
    prefs = model_control.settings(front.desk, p, ctx.cap if ctx else 4)
    line = (f"Für Text ist {named(prefs['dialog'])} eingestellt, für Sprache {named(prefs['voice'])}. "
            f"Die Modellwahl reicht bis Stufe {prefs['effective']}. ")
    try:
        report = await model_status.query(front)
        if prefs != model_control.settings(front.desk, p, ctx.cap if ctx else 4):
            return "Die Modellauswahl wurde gerade geändert. Bitte frag noch einmal."
        if report.get("enabled"):
            dialog = model_control.choose(report, prefs, "dialog")
            voice = model_control.choose(report, prefs, "voice", allow_quality=not ctx or quality_allowed(front, ctx))
            auto = "aktiv" if report.get("automatic") and front.desk.automation else "pausiert"
            return (line + f"Der Router würde für kurzen Text {named(dialog.name)} und für Sprache "
                    f"{named(voice.name)} wählen. {voice.reason if ctx else dialog.reason}. "
                    f"Der automatische Vergleich von Qualität und Antwortzeit ist {auto}.")
        if report.get("enabled") is False:
            return line + "Die dynamische Modellwahl ist ausgeschaltet."
    except model_control.ERRORS:
        pass
    return line + "Die aktuelle Route konnte ich nicht prüfen."


def rights(front, p, ctx):
    if ctx:
        from . import direct
        writable = capabilities.can_navigate(ctx, 4)
        if ctx.source == "browser" and direct.verified(ctx, "settings"):
            try:
                front.desk.partner.ensure(p, 2, front.sessions[ctx.sid])
                writable = True
            except ValueError:
                pass
        elif ctx.source != "browser":
            from .personal import PersonalCommand
            if isinstance(ctx, PersonalCommand) or ctx.source == "device" or getattr(ctx, "stream", None):
                writable = direct.verified(ctx, "settings") or (
                    capabilities.permitted(ctx, "settings") and capabilities.level(ctx, "partner", "memory") == 4)
        control = "B1-Einstellungen mit Bestätigung erlaubt. " if writable else "B1-Einstellungen hier gesperrt. "
        if not writable:
            why = capabilities.voice_limit_hint(ctx, "settings")
            if why:
                control += why + " "
        who = "Dein Profil" if getattr(ctx, "written", False) else "Deine Stimme"
        return f"{who} ist bis Stufe {capabilities.level(ctx)} freigegeben. " + control + capabilities.status(ctx)
    policy = front.desk.policy
    return (f"Dieses Projekt erlaubt höchstens Stufe {policy.view(p)['level']}. "
            f"Sprachbefehle liegen bei {policy.limit(p,'speakers')}, Aufträge bei {policy.limit(p,'plan')} "
            f"und Gedächtnis bei {policy.limit(p,'memory')}. "
            "Im Textchat ist keine Stimme zugeordnet. Persönliche Rechte stehen unter Stimmen.")


async def speech(front, ctx):
    intro = ("Ab Stufe 3 kann ich nach zwölf Vergleichen pro Stimme und Eingang den Erkenner wechseln. "
             "Mindestens elf Ergebnisse brauchen eine zweite Bestätigung. Bei kritischen Widersprüchen führe ich nichts aus. ")
    optimizer = front.speakers.optimizer
    if not ctx:
        status = await model_status.speech(front)
        if not optimizer.automatic():
            note = "Der automatische Vergleich ist ausgeschaltet."
        elif not isinstance(status, dict) or not isinstance(status.get("available"), list):
            note = "Welche Erkenner bereit sind, konnte ich nicht prüfen."
        elif status.get("mode") == "whisper" or not status["available"]:
            note = "Derzeit steht kein zusätzlicher Erkenner zum Vergleich bereit."
        else:
            note = "Zusätzlich zu Whisper verfügbar · " + ", ".join(
                label for k,label in (("nano","Cohere Nano"),("2b","Cohere 2B")) if k in status["available"]) + "."
        return intro + note + " " + PATHS["speech"] + "."
    level = optimizer.levels(ctx.project, ctx.person)[1]
    mode = ("aus", "nur messen", "empfehlen", "automatisch wählen", "zusätzlich aus Korrekturen lernen")[level]
    if level and not optimizer.automatic():
        mode += ", automatischer Vergleich pausiert"
    engine = {"whisper":"Whisper", "nano":"Cohere Nano", "2b":"Cohere 2B"}.get(ctx.recognizer)
    detail = f" Diese Frage erkannte {engine}." if engine else ""
    if level and optimizer.automatic():
        record = optimizer.records.get((ctx.project, ctx.ident, ctx.channel, ctx.mic))
        if record:
            counts = [] if record.live.legacy else [len(rows) for rows in record.live.samples.values()]
            if counts:
                detail += f" Am Eingang liegen bis zu {max(counts)} von {adaptive.WINDOW} Vergleichen vor."
    return intro + f"Für dich gilt Stufe {level}, {mode}." + detail


async def answer(front, session, request, *, ctx=None, local=False):
    key = request.topic
    if key in {"identity", "version"}:
        return (f"Ich bin {PRODUCT}, der lokale Assistent von B1-Home. Ich laufe in Docker auf B1. "
                "Ich kann meine Funktionen erklären und Einstellungen zeigen. Frag zum Beispiel „Wie funktioniert dein Lernmodus?“"), None
    if key == "unknown":
        return "Welchen Bereich meinst du? Ich kenne zum Beispiel Modellwahl, Spracherkennung, Lernmodus und Berechtigungen.", None
    if key == "abilities":
        intro = "Ich beantworte Fragen, erkläre meine Einstellungen und helfe bei Projekten und Hausautomation. "
        if ctx:
            return intro + rights(front, ctx.project, ctx), None
        return intro + capabilities.classic(front, session) + " Frag zum Beispiel „Zeig mir die Modellwahl“.", None
    if not local and request.kind=="ask" and ctx:
        info = {
            "models": "Ich wähle lokale Modelle nach Aufgabe, Qualität, Last und Freigabe aus.",
            "learning": "Der Lernmodus erfasst je nach Freigabe Probleme und Korrekturen zur lokalen Auswertung.",
            "character": "Ton, Antwortlänge und Humor orientieren sich am aktiven B1-Profil.",
        }
        return (info.get(key, "Der Bereich liegt unter " + PATHS[key] + ".") +
                " Für den aktuellen Stand brauche ich die freigegebene Navigation im lokalen Browser."), None
    if not local:
        return "Diese Einstellung kann ich nur in der lokalen, angemeldeten B1-Oberfläche prüfen. Es wurde nichts geändert.", None
    if request.kind == "show":
        return navigation(front, session, key, ctx)
    p = ctx.project if ctx else session["project"]
    if key == "supply":
        rows = model_status.supply(front.step.with_name("models.json")).get("models", {})
        if not rows:
            return "Mir fehlt der lokale Prüfbericht zu den Modelldateien. " + PATHS[key] + ".", None
        ready = [name for name,status in rows.items() if status == "ready"]
        warnings = [name for name,status in rows.items() if status != "ready"]
        result = "Bei der letzten Dateiprüfung war Folgendes bereit · " + (", ".join(ready) or "nichts") + ". "
        result += "Bitte prüfen · " + ", ".join(warnings) + "." if warnings else "Keine Modellwarnungen."
        return result + " Die aktuelle Modellwahl kann davon abweichen.", None
    if key == "models":
        return await models(front, p, ctx), None
    if key == "learning":
        state = front.desk.dialog_learning.state(p, session)
        if state.get("system"):
            status="Hier werden gefilterte Dialoge und Verarbeitungsdaten lokal ausgewertet." if state["active"] else "Hier ist die Erfassung gesperrt."
            return "Der Lernmodus ist auf ganz B1 eingeschaltet. "+status+" Ausschalten kann ihn ein Administrator in der Verwaltung.", None
        status = ("gesperrt" if not state["allowed"] else "global pausiert" if not state["master"]["enabled"] else
                  "ausgeschaltet" if not state["active"] else
                  "im Projekt aktiv, hier pausiert" if not state["joined"] else "hier aktiv")
        voice = " Für Sprache fehlt in dieser Sitzung die Freigabe." if state["joined"] and not state["voice"] else ""
        return (f"Der Dialog-Lernmodus ist {status}.{voice} Er erfasst je nach Freigabe Probleme und Korrekturen "
                "zur lokalen Auswertung. Die Modellgewichte bleiben unverändert. " + PATHS[key] + "."), None
    if key == "speech":
        return await speech(front, ctx), None
    if key in {"rights", "autonomy"}:
        return rights(front, p, ctx), None
    if key == "web":
        return (capabilities.status(ctx) if ctx else capabilities.classic(front, session)), None
    if key == "settings":
        return ("Sag „Zeig mir die Spracherkennung“. Für persönliche Vorlieben ab Stufe 3 sag „Antworte mir kurz“. "
                "Mit Stufe 4 und dem Recht für B1-Einstellungen kannst du zum Beispiel sagen „Stelle die Lautstärke auf 70 Prozent“."), None
    if key in {"character", "tone", "length", "speed", "volume", "wit", "humor", "voice"}:
        data = front.character.data
        row = data["profiles"][data["active"]]
        tone = {"direct":"direkt", "dry":"trocken", "natural":"natürlich"}[row["tone"]]
        length = {"brief":"kurz", "normal":"normal", "explain":"erläuternd"}[row["length"]]
        if key == "voice":
            return f"Ich spreche mit der lokalen Piper-Stimme {row['voice']}. {PATHS[key]}.", None
        humor = {"light":"dezent sarkastisch", "gentle":"sanft", "dry":"trocken"}[row["humor"]]
        return (f"Mein Ton ist {tone}, die Antwortlänge {length}, mein Humor {humor}. "
                f"Tempo {row['speed']} Prozent, Lautstärke {row['volume']} Prozent, Sarkasmus bis {row['wit']} Prozent. "
                f"Stilmerkmale · {character.summary(data)}. {PATHS[key]}."), None
    hint = {
        "tests": "Die lokalen Modelltests vergleichen Qualität und Antwortzeit an denselben Aufgaben.",
        "profiles": "Ich prüfe deine Stimme lokal gegen hinterlegte Stimmprofile. Die Rechte gehören zum Profil.",
        "wake": "Das Aktivierungswort startet eine Anfrage. Die Stimmprüfung entscheidet über die Freigabe.",
        "memory": "Hier kannst du gespeicherte Inhalte prüfen und die Nutzung von Sprache zum Lernen steuern.",
        "diagnostics": "Hier siehst du die Zeiten und Fehler der Spracherkennung.",
        "audio": "Hier wählst du das Mikrofon dieses Browsers.",
        "output": "Hier wählst du den Lautsprecher dieses Browsers.",
        "read": "Hier kannst du das Vorlesen in diesem Browser ein- oder ausschalten.",
        "system": "Hier siehst du Modellwahl, Lernmodus, Auslastung und lokale Tests.",
    }
    return hint[key] + " " + PATHS[key] + ".", None
