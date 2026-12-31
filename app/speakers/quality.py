"""Volatile voice diagnostics. Fixed categories only. No inputs or identifiers in samples."""
from collections import Counter, deque
from math import ceil
from statistics import median
import time


WHY = {"warum hast du gerade nicht auf mich reagiert", "warum hast du nicht auf mich reagiert",
       "warum hast du gerade nicht geantwortet", "warum hast du nicht geantwortet",
       "warum hast du mich nicht verstanden", "warum hast du nicht reagiert"}
CAUSES = {
    "switch":"Die Stimme passt nicht zum bisherigen Gespräch. Bitte starte eine neue Anfrage.",
    "identity":"Die Stimmprüfung war nicht eindeutig. Bitte sprich einen ganzen Satz.",
    "transcript":"Ich konnte die Worte nicht sicher verstehen. Bitte frage noch einmal.",
    "denied":"Die Prüfung der Freigaben oder des Befehls ist fehlgeschlagen.",
    "short":"Die Sprachprobe war zu kurz. Bitte wiederhole die ganze Frage.",
    "lost":"Das Zeitfenster für eine Rückfrage war abgelaufen.",
    "timeout":"Ein lokaler Dienst hat nicht rechtzeitig geantwortet.",
    "empty":"Ich habe keine sicher verwendbare Antwort erhalten.",
    "failed":"Ein beteiligter Dienst konnte den Auftrag nicht abschließen.",
    "cancelled":"Die Verarbeitung wurde abgebrochen.",
    "echo":"Eine laufende oder gerade beendete Wiedergabe hat die Aufnahme blockiert.",
    "replay":"Die Aufnahme wurde als mögliche Wiederholung oder Echo verworfen.",
    "busy":"Die Sprachverarbeitung war noch belegt.",
    "other":"Ein anderer Eingang hatte bei der Aufnahme Vorrang.",
}


class Quality:
    def __init__(self):
        self.rows = {}
        self.searches = {}
        self.stages = {}
        self.tools = {}
        self.samples = {}
        self.last = {}

    def record(self, project, channel, reason):
        if reason not in CAUSES:
            return
        now = time.monotonic()
        self.last = {k:v for k,v in self.last.items() if v[0] > now}
        if len(self.last) >= 64:
            self.last.pop(next(iter(self.last)))
        self.last[project, channel] = now + 180, reason

    def explain(self, project, channel):
        until, reason = self.last.get((project, channel), (0, ""))
        if until <= time.monotonic():
            return "Für diesen Eingang liegt in den letzten drei Minuten kein erkannter Fehler vor."
        return CAUSES[reason]

    def tool(self, project, intent, outcome):
        if not intent or intent.name not in {"calendar","tasks","files","web","location","inventory","booking",
                "nodes","world","vacuum","cinema","wled","tuya","shelly","scene","nav","mission","why","timer","card","ptz","light"}:
            return
        if project not in self.tools and len(self.tools)>=32:
            self.tools.pop(next(iter(self.tools)))
        result = "answered" if outcome=="answered" else "denied" if outcome=="denied" else "other"
        self.tools.setdefault(project,deque(maxlen=120)).append((intent.name,result))

    def test(self,project,brief,ok):
        if project not in self.samples and len(self.samples)>=32:
            self.samples.pop(next(iter(self.samples)))
        self.samples.setdefault(project,deque(maxlen=400)).append((brief,ok))

    def timing(self, project, stage, started, *, failed=False):
        if stage not in {"fast","deep","identity","stt","search","speech","playback","cue","status"}:
            return
        if project not in self.stages and len(self.stages) >= 32:
            self.stages.pop(next(iter(self.stages)))
        now = time.monotonic()
        rows = self.stages.setdefault(project, {}).setdefault(stage, deque(maxlen=32))
        rows.append((now, max(0, round((now-started)*1000)), failed))

    def slow(self, project, stage):
        rows = list(self.stages.get(project, {}).get(stage, ()))
        if not rows or time.monotonic() - rows[-1][0] >= 90:
            return False
        return rows[-1][2] or (len(rows) >= 3 and median(r[1] for r in rows[-3:]) > 12000)

    def measures(self, project):
        result = {}
        for stage, rows in self.stages.get(project, {}).items():
            times = sorted(r[1] for r in rows if not r[2])
            if not times:
                continue
            n = len(times)
            result[stage] = dict(count=n, median=round(median(times)), p95=times[ceil(.95*n)-1])
            if n >= 10:
                ordered = [r[1] for r in rows if not r[2]]
                before, after = median(ordered[:-5]), median(ordered[-5:])
                result[stage]["slower"] = after > before*1.5 and after > before + 500
        return result

    def web(self, project, success):
        if len(self.searches) >= 32 and project not in self.searches:
            self.searches.pop(next(iter(self.searches)))
        self.searches[project] = (time.monotonic(), success)

    def last_web(self, project):
        stamp, ok = self.searches.get(project, (0, None))
        if ok is None or time.monotonic() - stamp > 600:
            return ""
        return "Die letzte Suche lieferte Belege." if ok else "Die letzte Suche lieferte keine nutzbaren Belege."

    def add(self, project, start, outcome, route="", follow=False):
        if outcome not in {"answered", "switch", "identity", "short", "transcript", "replay", "denied",
                           "failed", "empty", "pause", "cancelled", "timeout", "lost"}:
            return
        if route not in {"fast", "deep", "fallback", "web", "follow", "auto", "local", "room"}:
            route = "local"
        if project not in self.rows and len(self.rows) >= 32:
            self.rows.pop(next(iter(self.rows)))
        elapsed = max(0, round((time.monotonic() - start) * 1000))
        self.rows.setdefault(project, deque(maxlen=120)).append((outcome, route, elapsed, bool(follow)))

    def report(self, project):
        rows = self.rows.get(project, ())
        counts = Counter(row[0] for row in rows)
        times = sorted(row[2] for row in rows if row[0] == "answered")
        routes = Counter(row[1] for row in rows if row[0] == "answered")
        follow = [r for r in rows if r[3]]
        hints = []
        if counts["switch"]:
            hints.append(CAUSES["switch"])
        if counts["transcript"]>=3:
            hints.append("Mehrfach unklare Wörter. Prüfe Kurzantworten mit dem lokalen Sprachtest.")
        if counts["short"] + counts["identity"] >= 3:
            hints.append("Mehrere unsichere Stimmproben. Mikrofonabstand und Raumgeräusche prüfen.")
        if times and times[ceil(.95 * len(times))-1] > 8000:
            hints.append("Lange Antwortzeiten. Lokale Modelllast und Suchdienst prüfen.")
        if counts["empty"] or counts["failed"] or counts["timeout"]:
            hints.append("Antworten fehlen. Modell- und Dienststatus auf B1 prüfen.")
        if routes["fallback"]:
            hints.append("Das Analysemodell war ausgelastet oder vorübergehend nicht verfügbar.")
        stages = self.measures(project)
        if self.slow(project, "deep"):
            hints.append("Lokale Analyse pausiert vorübergehend. Der schnelle Dialog bleibt aktiv.")
        if any(s.get("slower") for s in stages.values()):
            hints.append("Die letzten fünf Messungen sind deutlich langsamer als die vorherigen.")
        tools = {}
        for name,result in self.tools.get(project,()):
            tools.setdefault(name,Counter())[result] += 1
        samples=[]
        for brief,target in ((False,97),(True,95)):
            results=[ok for short,ok in self.samples.get(project,()) if short==brief]
            samples.append(dict(short=brief,target=target,passed=sum(results),total=len(results)))
        return dict(samples=samples,tools=tools, stages=stages, web=self.last_web(project), total=len(rows), answered=len(times), counts=dict(counts), routes=dict(routes),
                    follow=len(follow), lost=sum(r[0] not in ("answered","pause") for r in follow),
                    median=round(median(times)) if times else None,
                    p95=times[ceil(.95 * len(times))-1] if times else None, hints=hints)
