"""One-way transition from an unanswered local question to a public, read-only search."""
import re

from . import capabilities, dialog, websearch
from .profiles import normal

MISS = re.compile(
    r"(?i)\b(?:(?:ich (?:weiß|weiss)|(?:weiß|weiss) ich) (?:es |das |darüber |leider |genau )*(?:nicht|nichts)|"
    r"(?:mir fehlen|fehlen mir|ich verfüge über keine|ich habe keinen zugriff auf) "
    r"(?:die |aktuelle[n]? |passende[n]? |genaue[n]? |nötige[n]? |weiteren? )*(?:daten|angaben|informationen|quellen)|"
    r"(?:ich bin|bin ich) (?:leider |da |mir )*(?:unsicher|nicht sicher)|"
    r"ich (?:bin|werde) mir (?:da )?nicht sicher|(?:ist|sind) mir (?:leider )?(?:nicht bekannt|unbekannt)|"
    r"(?:ich kann|kann ich|ich habe|habe ich|mir liegen|ich finde|gibt es|mir fehlen)[^.!?]{0,60}"
    r"(?:keine?\w* (?:\w+ ){0,3}(?:antwort|aussage|information\w*|daten|wissen|ergebnis\w*|angaben|quelle\w*)|"
    r"nicht (?:\w+ ){0,3}(?:sagen|beantworten|ermitteln|prüfen|helfen|bestimmen|bestätigen|nachsehen|finden))|"
    r"(?:keine|fehlende) (?:verlässlichen? |passenden? |aktuellen? )?(?:informationen|daten|angaben|antwort) "
    r"(?:vorhanden|gefunden|verfügbar|bekannt)|dazu fehlen mir)\b")
STANDALONE = re.compile(
    r"(?i)(?:was (?:ist|sind|kostet|kosten|bedeutet|versteht man unter)|wie (?:funktioniert|entsteht|entstand|"
    r"lange dauert|teuer ist|schnell ist|groß ist|hoch ist|alt ist|weit ist)|wer (?:erfand|entwickelte|entdeckte)|"
    r"wo liegt|wann (?:entstand|erschien|wurde)|woraus besteht|wofür (?:steht|braucht man)|"
    r"wodurch entstehen|warum (?:ist|sind|entstehen)|erkläre|erklär|was (?:weißt|weisst) du über|was kannst du über)"
    r" (?:ein(?:e[nrm]?)? |d(?:ie|as|er|en) )?([^\W\d_][\w+-]{2,28}(?: [^\W_][\w+-]{0,28}){0,5})")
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


def names_project(text, project):
    return bool(project and " " + normal(project) + " " in " " + normal(text) + " ")


def fresh(text, project):
    return "" if names_project(text, project) else websearch.automatic(text)


def public_question(text, project=""):
    """Only original, independently meaningful questions. Context is never interpolated."""
    clean = text.strip().rstrip(".?!")
    match = STANDALONE.fullmatch(clean)
    if not match or len(clean)>120 or PRIVATE.search(match[1]) or websearch.PUBLIC_SECRET.search(clean):
        return ""
    topic = normal(match[1])
    if topic in {"eins", "zwei", "mehr", "hier", "denn", "noch", "genau", "jetzt"}:
        return ""
    if names_project(match[1], project):
        return ""
    # Ambiguous proper names need an explicit public request.
    if re.search(r"\b[A-ZÄÖÜ][a-zäöüß]+ [A-ZÄÖÜ][a-zäöüß]+\b", match[1]):
        return ""
    try:
        return websearch.public(clean)
    except ValueError:
        return ""


def local_document(ctx, text):
    """Opted-in project search. No document excerpt ever enters the model or the web."""
    if ("files" not in ctx.rights or "semantic" not in ctx.rights or ctx.short or ctx.overlap
            or ctx.source.startswith("term/") or capabilities.level(ctx, "files", "plan") < 3):
        return ""
    match = STANDALONE.fullmatch(text.strip().rstrip(".?!"))
    if not match:
        return ""
    shelf = ctx.hub.front.desk.shelf
    term = match[1]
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
    if (ctx.short or ctx.overlap or dialog.CORRECT.match(text) or dialog.SHIFT.match(text)
            or "autoWeb" not in ctx.rights or capabilities.reason(ctx, True)):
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
