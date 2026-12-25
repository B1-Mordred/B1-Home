"""Volatile voice diagnostics. Fixed categories only. No inputs or identifiers in samples."""
from collections import Counter, deque
from math import ceil
from statistics import median
import time


class Quality:
    def __init__(self):
        self.rows = {}

    def add(self, project, start, outcome, route="", follow=False):
        if outcome not in {"answered", "identity", "short", "transcript", "replay", "denied",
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
        if counts["short"] + counts["identity"] >= 3:
            hints.append("Mehrere unsichere Stimmproben. Mikrofonabstand und Raumgeräusche prüfen.")
        if times and times[ceil(.95 * len(times))-1] > 8000:
            hints.append("Lange Antwortzeiten. Lokale Modelllast und Suchdienst prüfen.")
        if counts["empty"] or counts["failed"] or counts["timeout"]:
            hints.append("Antworten fehlen. Modell- und Dienststatus auf B1 prüfen.")
        if routes["fallback"]:
            hints.append("Das Analysemodell war ausgelastet oder vorübergehend nicht verfügbar.")
        return dict(total=len(rows), answered=len(times), counts=dict(counts), routes=dict(routes),
                    follow=len(follow), lost=sum(r[0] not in ("answered","pause") for r in follow),
                    median=round(median(times)) if times else None,
                    p95=times[ceil(.95 * len(times))-1] if times else None, hints=hints)
