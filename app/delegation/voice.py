"""Short verified commands, with neutral replies only. A speaker cannot activate a job."""

import re
from time import time
from . import visual, tomorrow, spec

COMMANDS = {
    "notstopp": "panic",
    "notstopp alle projekte": "panic",
    "stoppe alle projektaufträge": "stop",
    "kümmere dich darum": "offer",
    "mach dort weiter wo wir aufgehört haben": "continue",
    "mach dort weiter wo wir aufgehört haben bitte": "continue",
    "frag mich nur bei problemen": "quiet",
    "lass das bis morgen liegen": "tomorrow",
    "welche entscheidungen stehen noch aus": "status",
    "was brauchst du noch von mir": "status",
    "projektstand": "status",
    "projektbericht": "status",
    "was hast du über nacht erledigt": "status",
    "mach bitte die übliche auswertung": "usual",
    "mach die übliche auswertung": "usual",
    "schau mir jetzt zu": "demo",
    "ich zeige dir wie ich diese excel auswertung erstelle": "demo",
}


def parse(simple):
    if simple in COMMANDS:
        return COMMANDS[simple], ""
    if simple in visual.SPOKEN:
        return "picture", visual.SPOKEN[simple]
    match = re.fullmatch(r"(?:kümmere dich (?:bitte )?um |delegiere |projektauftrag )(.{3,240})", simple)
    return ("draft", match[1]) if match else None


async def respond(ctx, action, arg):
    ctx.check()
    if not ctx.ident or "delegation" not in ctx.rights:
        raise ValueError()
    p = ctx.project
    d = ctx.hub.front.desk
    board = d.board
    if not board.enabled:
        raise ValueError()
    if action == "panic":
        d.initiative.emergency(p)
        return ""
    if d.initiative.private(p) or ctx.previous and action not in ("status", "picture", "offer"):
        raise ValueError()
    if action in ("standing","watchStatus","watchStop","watchInbox","watchQuiet"):
        from ..standing.grammar import Problem
        from ..speakers import privacy
        if ctx.short or ctx.overlap or privacy.shared_room(ctx) or getattr(ctx,"booking",None):
            raise ValueError()
        try:
            return board.standing.voice(ctx,action,arg)
        except Problem:
            return "Dauerauftrag nicht übernommen. Bitte Bedingung, Quellen und Freigaben im Kontrollzentrum prüfen."
    if action == "picture":
        if "files" not in ctx.rights:
            raise ValueError()
        return await visual.camera(ctx.stream, arg, ctx)
    if action == "draft":
        return board.draft(p, arg)
    if action == "offer":
        history = ctx.hub.dialog.history_for(ctx)
        if not history:
            return "Bitte nenne das Ziel des Projektauftrags."
        goal = next((msg["content"] for msg in reversed(history) if msg["role"] == "user"), "")
        return board.draft(p, goal[:240])
    if action == "demo":
        return "Bitte im Kontrollzentrum das Beispielblatt auswählen und Lernen starten."
    if action == "usual":
        recipes = board.db.execute(
            "SELECT id FROM mandate_lessons WHERE project=? LIMIT 2", (p,)
        ).fetchall()
        if len(recipes) != 1:
            return (
                "Bitte im Kontrollzentrum eine einzelne Vorlage wählen oder eine Auswertung vormachen."
            )
        return board.draft(
            p, "Übliche Tabellenauswertung mit freigegebener Vorlage", recipe=recipes[0][0]
        )
    rows = [
        board.get(p, i) for (i,) in board.db.execute("SELECT id FROM mandates WHERE project=?", (p,))
    ]
    rows = [r for r in rows if r["state"] not in spec.CLOSED and r["spec"]["cap"] <= ctx.cap]
    if action == "status":
        if ctx.stream and ("presence" not in ctx.stream.flags or not ctx.stream.scene.single_person()):
            return "Der Projektstand liegt auf B1 vor."
        n = sum(
            r["state"] in ("Prüfen", "Pausiert", "Fehler")
            or len(r["steps"]) < len(r["spec"]["milestones"])
            for r in rows
        )
        recent = sum(
            board.get(p, j)["spec"]["cap"] <= ctx.cap
            for (j,) in board.db.execute(
                "SELECT DISTINCT job FROM mandate_runs WHERE project=? AND stamp>=? AND status='Geprüft'",
                (p, int(time()) - spec.DAY),
            )
        )
        opened = (
            "Ein offener Projektauftrag." if len(rows) == 1 else f"{len(rows)} offene Projektaufträge."
        )
        waiting = "Eine Entscheidung steht aus." if n == 1 else f"{n} Entscheidungen stehen aus."
        report = (
            "Für einen Auftrag liegt ein geprüftes Ergebnis vor."
            if recent == 1
            else f"Für {recent} Aufträge liegen geprüfte Ergebnisse vor."
        )
        return f"{opened} {waiting} Rückblick auf die letzten 24 Stunden. {report} Details auf B1."
    if action == "continue":
        pending = [r for r in rows if r["state"] in ("Pausiert", "Prüfen", "Fehler")]
        if len(pending) != 1:
            return "Bitte den Auftrag im Kontrollzentrum auswählen."
        row = pending[0]
        board.draft(p, row["spec"]["title"], handoff=row["id"])
        return "Der Auftrag liegt mit dem nächsten Schritt im Kontrollzentrum. Bitte dort prüfen."
    if action == "stop":
        board.standing.stop(p,ctx.ident)
        with board.db:
            for r in rows:
                board.stop(p, r["id"])
        return "Die freigegebenen Projektaufträge wurden angehalten."
    if len(rows) != 1:
        return "Bitte den Auftrag im Kontrollzentrum auswählen."
    row = rows[0]
    if row["state"] not in spec.ACTIVE:
        raise ValueError()
    if action == "tomorrow":
        with board.db:
            board.stop(p, row["id"], until=tomorrow())
        return "Der Auftrag ruht bis morgen um acht."
    if action == "quiet" and row["state"] != "Läuft":
        with board.db:
            board.db.execute(
                "UPDATE mandates SET spec=?,rev=rev+1 WHERE id=?",
                (spec.dump(dict(row["spec"], quiet=True)), row["id"]),
            )
            board.log(p, row["id"], "Stimme · nur bei Problemen melden")
        d.revision[p] = d.revision.get(p, 0) + 1
        return "Ich melde mich nur bei Problemen."
    raise ValueError()
