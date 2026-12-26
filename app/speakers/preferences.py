"""Finite voice preferences. No model output, recordings or free-form notes are persisted."""
import re
from .dialog import Dialogue
from .profiles import normal

OPTIONS = {
    "kurze antworten": ("length", "Fasse dich in einem Satz kurz."),
    "ausführliche antworten": ("length", "Erkläre die wichtigsten Schritte in drei Sätzen."),
    "beispiele": ("examples", "Gib ein konkretes Beispiel, wenn es zur Frage passt."),
    "sachliche antworten": ("tone", "Bleibe sachlich und verzichte auf Humor und Sarkasmus."),
    "trockenen humor": ("tone", ""),
    "keine floskeln": ("opening", "Beginne unmittelbar mit der Information. Lasse Begrüßung und Schlussformel weg."),
    "erst das ergebnis": ("order", "Nenne das Ergebnis im ersten Satz, danach bei Bedarf die Begründung."),
    "langsamere sprache": ("pace", ""),
    "schnellere sprache": ("pace", ""),
    "deutliche pausen": ("pause", ""),
    "duzen": ("address","Sprich mich mit du an."),
    "siezen": ("address","Sprich mich mit Sie an."),
    "automatische gesprächsübergabe": ("transfer",""),
    "ruhe beim arbeiten": ("work","Antworte kurz und ohne zusätzliche Vorschläge."),
    "lockere antworten": ("tone", "Formuliere gelassen und persönlich."),
}
READ = {"welche vorlieben hast du gespeichert", "was hast du dir über mich gemerkt",
        "was sind meine antwortvorlieben", "zeige meine vorlieben"}


def parse(phrase):
    if phrase in READ:
        return "list"
    if phrase in {"vergiss meine vorlieben", "vergiss alle meine vorlieben"}:
        return "clear"
    if phrase in {"vergiss die letzte antwort", "vergiss den letzten beitrag"}:
        return "undo"
    m = re.fullmatch(r"(merke dir|vergiss) (?:bitte )?(?:dass ich |ich )?(?:mag |bevorzuge |meine vorliebe für )?"
                     r"(.+?)(?: mag| bevorzuge)?", normal(phrase))
    if m and m[2] in OPTIONS:
        return ("save:" if m[1]=="merke dir" else "drop:") + m[2]
    return ""


def allowed(ctx):
    return (not ctx.short and not ctx.overlap and ctx.ident and Dialogue.advanced(ctx, "preferences")
            and (not ctx.stream or "presence" in ctx.stream.flags and ctx.stream.scene.single_person()))


def values(ctx, *, source=None):
    db = ctx.hub.vault.db
    return [v for v, in db.execute("""SELECT value FROM voice_preferences
            WHERE id=? AND (source=? OR source='*' AND kind='address') ORDER BY kind""",
            (ctx.ident,ctx.source if source is None else source)) if v in OPTIONS]


def apply(ctx, action):
    ctx.check()
    store = ctx.hub.dialog
    if action == "undo" and store.allowed(ctx) and not ctx.short and not ctx.overlap:
        key = store.key(ctx)
        store.transfers.pop((ctx.project, ctx.ident), None)
        if key not in store.history:
            return "Hier ist kein Gespräch gespeichert."
        turns = store.history[key][1]
        turns.pop()
        if not turns:
            del store.history[key]
        return "Die letzte Frage und Antwort sind aus diesem Gespräch entfernt."
    if not allowed(ctx):
        raise ValueError()
    if action == "list":
        prefs = values(ctx)
        return ("Hier habe ich mir gemerkt, dass du " + " und ".join(prefs) + " magst.") if prefs else "Hier sind keine Vorlieben gespeichert."
    db = ctx.hub.vault.db
    key = ctx.ident, ctx.source
    with db:
        if action == "clear":
            db.execute("DELETE FROM voice_preferences WHERE id=? AND (source=? OR source='*' AND kind='address')",key)
            store.revoke_automatic(ctx)
            return "Die Antwortvorlieben für diesen Eingang sind gelöscht."
        op, value = action.split(":")
        kind = OPTIONS[value][0]
        if kind=="address":
            key=ctx.ident,"*"
        if op == "drop":
            changed = db.execute("DELETE FROM voice_preferences WHERE id=? AND source=? AND value=?",(*key,value))
            if kind == "transfer":
                store.revoke_automatic(ctx)
            return "Diese Vorliebe ist gelöscht." if changed.rowcount else "Diese Vorliebe war nicht gespeichert."
        if op != "save":
            raise ValueError()
        db.execute("INSERT OR REPLACE INTO voice_preferences VALUES(?,?,?,?)", (*key,kind,value))
        if kind=="address":
            return "Die Ansprache ist für dein Stimmprofil gespeichert."
        return f"Ich merke mir für diesen Eingang deine Vorliebe für {value}."
