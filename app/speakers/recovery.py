"""One-way transition from an unanswered local question to a public, read-only search."""
import re

from .. import dialogue, public_lookup
from ..protected_text import IMAGE_SECRET, CREDENTIAL
from . import capabilities, dialog, websearch
from .profiles import normal

MISS = re.compile(
    r"(?i)\b(?:(?:ich (?:weiß|weiss)|(?:weiß|weiss) ich) (?:es |das |darüber |leider |genau )*(?:nicht(?! nur)|nichts)|"
    r"(?:ich kenne|kenne ich) (?:die |diese |darauf die )?antwort (?:darauf |leider )?nicht|"
    r"(?:dafür |dazu |hierfür )?(?:bräuchte ich|ich bräuchte|benötige ich|ich benötige) "
    r"(?:aktuelle |weitere |verlässliche )?(?:quellen|recherche|informationen)|"
    r"ohne (?:weitere |zusätzliche )?recherche ist (?:das|dies) nicht (?:lösbar|zu beantworten)|"
    r"mein wissensstand reicht (?:hierfür |dafür |dazu )?nicht aus|"
    r"ist kein bekanntes (?:gerät|konzept)(?: oder konzept)?, das ich kenne|"
    r"(?:mir fehlen|fehlen mir|ich verfüge über keine|ich habe keinen zugriff auf) "
    r"(?:die |aktuelle[n]? |passende[n]? |genaue[n]? |nötige[n]? |weiteren? )*(?:daten|angaben|informationen|quellen)|"
    r"(?:ich bin|bin ich) (?:leider |da |mir )*(?:unsicher|nicht sicher)|"
    r"ich (?:bin|werde) mir (?:da )?nicht sicher|(?:ist|sind) mir (?:leider )?(?:nicht bekannt|unbekannt)|"
    r"(?:ich kann|kann ich|ich habe|habe ich|mir liegen|ich finde|gibt es|mir fehlen)[^.!?]{0,60}"
    r"(?:keine?\w* (?:\w+ ){0,3}(?:antwort|aussage|information\w*|daten|wissen|ergebnis\w*|angaben|quelle\w*)|"
    r"nicht (?:\w+ ){0,3}(?:sagen|erklären|beantworten|ermitteln|prüfen|helfen|bestimmen|bestätigen|nachsehen|finden))|"
    r"(?:keine|fehlende) (?:verlässlichen? |passenden? |aktuellen? )?(?:informationen|daten|angaben|antwort) "
    r"(?:vorhanden|gefunden|verfügbar|bekannt)|dazu fehlen mir)\b")
QUOTED = re.compile(r'''„[^“”]*[“”]|“[^”]*”|»[^«]*«|«[^»]*»|"[^"]*"|'[^']*'|‘[^’]*’|`[^`]*`''')
TOPIC = r" (?:ein(?:e[nrm]?)? |d(?:ie|as|er|en) )?([^\W\d_][\w+-]{2,28}(?: [^\W_][\w+-]{0,28}){0,5})"
STANDALONE = re.compile(
    r"(?i)(?:was (?:ist|sind|kostet|kosten|bedeutet|versteht man unter)|wie (?:(?:genau )?funktioniert|entsteht|entstand|"
    r"lange dauert|teuer ist|schnell ist|groß ist|hoch ist|alt ist|weit ist)|wer (?:erfand|entwickelte|entdeckte)|"
    r"wo liegt|wann (?:entstand|erschien|wurde)|woraus besteht|wofür (?:steht|braucht man)|"
    r"wodurch entstehen|warum (?:ist|sind|entstehen|beschlägt)|erkläre|erklär|was (?:weißt|weisst) du über|was kannst du über)"
    + TOPIC)
FORMS = (STANDALONE, re.compile(r"wer hat" + TOPIC + r" (?:erfunden|entwickelt|entdeckt)", re.I),
         re.compile(r"(?:wie lässt sich|wie kann man)" + TOPIC + r" (?:vermeiden|verhindern|beheben)", re.I),
         re.compile(r"(?:wie verhindert man|was hilft gegen)" + TOPIC, re.I))
PRIVATE = re.compile(
    r"(?i)\b(?:ich|wir|mir|mich|uns|euch|dein\w*|hier|dort|hierzu|davon|diese\w*|jener?|jenes|"
    r"nicht|keine?\w*|ohne|nur|lokal\w*|offline|vertraulich\w*|code\w*|netzwerk\w*|zugang\w*|"
    r"das|die|der|er|sie|es|ih[mnre]\w*|letzte\w*|zweite\w*|erste\w*|oben|vorhin|vorher\w*|"
    r"genannt\w*|besprochen\w*|andere\w*|privat\w*|mitarbeiter\w*|kund\w*|geheim\w*|"
    r"user\w*|kenn\w*|betreff\w*|pass\w*|gehalt\w*|projekt\w*|notiz\w*|dokument\w*|datei\w*|"
    r"partner\w*|patient\w*|gesund\w*|diagnos\w*|medikament\w*|kontakt\w*|person\w*|"
    r"familie\w*|freund\w*|haus\w*|wohn\w*|firma\w*|beruf\w*|kolleg\w*|nachbar\w*|"
    r"konferenz\w*|konto\w*|bank\w*|ticket\w*|arbeit\w*|server\w*|intern\w*|standort\w*|"
    r"adresse\w*|anmeldung\w*|geburt\w*|herr\w*|frau\w*|kind\w*|name\w*|b1\w*|jarvis|und dann)\b"
    r"|(?:straße|strasse|weg|platz)\b|[\d]{5}|[_@]")


_REFUSAL = re.compile(
    r"(?i)\b(?:sicherheitsgr[üu]nd\w*|sicherheitsrichtlinie\w*|datenschutz\w*|"
    r"privatsph[äa]re|vertraulich\w*|schutz personenbezogener daten|"
    r"(?:ich|wir) (?:darf|dürfen) (?:\w+ ){0,8}(?:nicht|kein\w*)|"
    r"(?:darf|dürfen) (?:ich|wir) (?:\w+ ){0,8}(?:nicht|kein\w*))\b")


# Only whole, content-free suggestions. A substantive or protective reply
# must never be treated as permission to send another request.
_SUGGESTION = re.compile(
    r"(?i)(?:eine recherche wäre (?:hier )?sinnvoll|"
    r"soll ich das (?:für dich )?nachschlagen|bitte prüfe eine aktuelle quelle)")


def _gap(reply):
    """Only unquoted admissions of a gap, without another substantive answer."""
    # A safety or privacy refusal is not permission to try a different provider.
    if _REFUSAL.search(reply):
        return ""
    reason = ""
    for sentence in re.split(r"[.!?\n]+", QUOTED.sub(" ", reply)):
        if re.search(r"\bnicht nur\b", sentence, re.I):
            return ""
        if capabilities.DENIAL.search(sentence):
            reason = "denial"
        elif MISS.search(sentence):
            reason = reason or "missing"
        elif len(sentence.split()) >= 4 and not _SUGGESTION.fullmatch(sentence.strip()):
            return ""
    return reason


def unanswered(reply):
    return bool(_gap(reply))


def denial(reply):
    return _gap(reply) == "denial"


def _ambiguous(subject):
    return PRIVATE.search(subject) or re.search(r"\b[A-ZÄÖÜ][a-zäöüß]+ [A-ZÄÖÜ][a-zäöüß]+\b", subject)


def fresh(text, project):
    # Reordering a version question can shorten the tail of a protected identifier.
    if IMAGE_SECRET.search(text) or CREDENTIAL.search(text):
        return ""
    if dialogue.search_restriction(text, explicit=True) or public_lookup.names_project(text, project):
        return ""
    if m:=re.fullmatch(r"(?:gibt es (?:etwas|was) neues|was gibts neues|was ist neu) (?:zu|über|bei) (.+?)\s*[?!.]*",text.strip(),re.I):
        if _ambiguous(m[1]):
            return ""
        return websearch.automatic("Nachrichten zu "+m[1])
    # Normalize only the version question's adjective, never the product name.
    clean = text.strip().rstrip(".?!")
    if match := (re.fullmatch(r"(?:was ist|welche ist|wie lautet) die (?:aktuelle|aktuellste|neueste) "
                              r"version von (.+)", clean, re.I)
                 or re.fullmatch(r"welche version von (.+) ist im moment aktuell", clean, re.I)
                 or re.fullmatch(r"welche version hat (.+) (?:gerade|derzeit|aktuell)", clean, re.I)):
        if _ambiguous(match[1]):
            return ""
        clean = "Was ist die aktuelle Version von " + match[1]
    return websearch.automatic(clean)


def _question(text):
    clean = re.sub(r"^bitte[, ]+", "", text.strip().rstrip(".?!"), flags=re.I)
    for form in FORMS:
        if match := form.fullmatch(clean):
            return clean, match[1]
    return clean, ""


def public_question(text, project=""):
    """Only original, independently meaningful questions. Context is never interpolated."""
    if IMAGE_SECRET.search(text) or CREDENTIAL.search(text):
        return ""
    clean, subject = _question(text)
    if (not subject or len(clean)>120 or _ambiguous(subject) or websearch.PUBLIC_SECRET.search(clean)
            or dialogue.search_restriction(text, explicit=True)):
        return ""
    topic = normal(subject)
    if topic in {"eins", "zwei", "mehr", "hier", "denn", "noch", "genau", "jetzt", "dies", "dazu", "etwas"}:
        return ""
    if public_lookup.names_project(subject, project):
        return ""
    try:
        return websearch.public(clean)
    except ValueError:
        return ""


def project_fact(ctx,text):
    """Only exact, confirmed, fresh project entities. Never pass any of these to the model."""
    if (ctx.short or ctx.overlap or ctx.source.startswith("term/") or
            not {"partner","semantic"}<=set(ctx.rights) or
            capabilities.level(ctx,"partner","plan","memory")<3):
        return ""
    _,term=_question(text)
    if not term or len(term)<3:
        return ""
    d=ctx.hub.front.desk
    if not d.partner.enabled or d.initiative.private(ctx.project):
        return ""
    rows=d.assistance.read(ctx.project,term,files=capabilities.permitted(ctx,"files"))
    found=[r for r in rows if r["source"]=="partner" and normal(r["subject"])==normal(term)]
    if not found:
        return ""
    if any(v["trust"]=="Widerspruch" for v in found):
        return "Im Projekt gibt es widersprüchliche Angaben. Bitte die Belege im Wissensnetz prüfen."
    return "Im Projekt. "+" ".join(f"{r['subject']} {r['relation']} {r['target']}." for r in found[:2])


def local_document(ctx, text):
    """Opted-in project search. No document excerpt ever enters the model or the web."""
    if ("files" not in ctx.rights or "semantic" not in ctx.rights or ctx.short or ctx.overlap
            or ctx.source.startswith("term/") or capabilities.level(ctx, "files", "plan") < 3):
        return ""
    _, term = _question(text)
    if not term:
        return ""
    shelf = ctx.hub.front.desk.shelf
    if not shelf.epoch(ctx.project) or not shelf.relevant(ctx.project, term):
        return ""
    needed = {w for w in normal(term).split() if len(w)>=4}
    for row in shelf.find(ctx.project, term, count=5):
        if row["name"].startswith(("@","Notiz/")) or not row["body"]:
            continue
        passage = dialog.safe(row["body"],190)
        if needed and needed <= set(normal(passage).split()) and websearch.supports(text, passage):
            return "Projektquelle " + dialog.safe(row["name"].split("/")[-1],45) + ". Auszug. " + passage
    return ""


def eligible(ctx, text):
    if (ctx.short or ctx.overlap or normal(text) in dialog.REFINE
            or dialog.CORRECT.match(text) or dialog.SHIFT.match(text)
            or not public_lookup.voice_auto(ctx) or capabilities.reason(ctx, True)):
        return ""
    return public_question(text, ctx.project)


def explain(ctx, text, failure):
    if ctx.short or ctx.overlap:
        return failure + " Bitte stelle eine vollständige Frage."
    reason = capabilities.reason(ctx, True)
    if reason:
        return failure + " " + reason
    if not public_question(text, ctx.project):
        return failure + " Für eine Websuche brauche ich ein eigenständiges, öffentliches Thema. Nenne bitte nur den Suchbegriff."
    return failure + " Bitte nenne die Frage noch einmal vollständig."
