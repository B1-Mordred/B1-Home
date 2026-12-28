"""Read-only cross checks against fresh measurements, vision, voice and verified sources."""

import re
import time
from decimal import Decimal

from ..delegation import spec
from ..nodes import catalog as c
from ..speakers.profiles import normal
from .rooms import UNITS

DIMENSIONS = {"breite", "höhe", "länge", "tiefe", "dicke", "durchmesser", "radius", "abstand"}


def words(value):
    return {
        w
        for w in normal(value).split()
        if len(w) >= 3
        and w
        not in {
            "der",
            "den",
            "eine",
            "dem",
            "das",
            "und",
            "mit",
            "die",
            "ist",
            "mir",
            "ich",
            "von",
            "für",
            "auf",
            "ein",
            "was",
            "habe",
        }
    }


def measures(text, unit):
    numbers = re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*" + unit + r"\b", text, re.I)
    return {Decimal(value.replace(",", ".")) for value in numbers}


async def compare(life, p, s, a):
    c.fields(a, ("room", "subject", "document", "scan"))
    w, h = life.w, life.h
    w.require(p, 1, "journey", "plan", "home", "nodes")
    name = c.label(a["room"])
    room = h.rooms(p)[name]
    subject = spec.clean(a["subject"], 110)
    terms = words(subject)
    if not terms:
        raise ValueError()
    reasons = []
    conflicts = []
    sources = []
    if a.get("document"):
        doc = await w.request(p, s, dict(verb="open", value=a["document"]))
        w.require(p, 2, "files")
        sources.append("Dokument")
        matches = []
        # A coincidentally equal number is not evidence that the same part was measured.
        topics = {t for t in terms if not t.isdecimal()}
        for row in doc["rows"]:
            for line in re.split(r"[\r\n]+|[.!?;]\s+", row["body"][:3500]):
                line = line.strip()[:220]
                tokens = words(line)
                if topics & DIMENSIONS and tokens & DIMENSIONS and not topics & tokens & DIMENSIONS:
                    continue
                score = len(topics & tokens)
                if score:
                    matches.append((score, row["location"], line))
        if matches:
            best = max(score for score, _, _ in matches)
            related = [(loc, line) for score, loc, line in matches if score == best]
            reasons.extend(f"{doc['name']} · {loc} · {line}" for loc, line in related[:3])
            # Only compare exact, unambiguous units in the same context.
            for unit in ("mm", "cm"):
                requested = measures(subject, unit)
                documented = {v for _, line in related for v in measures(line, unit)}
                if not requested or not documented:
                    continue
                if len(requested) > 1 or len(documented) > 1:
                    conflicts.append("Maßangaben nicht eindeutig zuordenbar · " + unit)
                elif requested != documented:
                    conflicts.append("Maßangaben weichen ab · " + unit)
        else:
            reasons.append(doc["name"] + " · kein Textbezug in den ersten sechs Abschnitten.")
    if not w.valid(p, s) or h.rooms(p).get(name) != room:
        raise ValueError()
    w.require(p, 1, "journey", "plan", "home", "nodes")
    if a.get("scan"):
        w.require(p, 1, "vision")
        scan = s["worldScan"]
        if (
            scan["id"] != a["scan"]
            or scan["end"] <= time.monotonic()
            or scan["epoch"] != w.epoch(p)
            or scan["p"] != p
        ):
            raise ValueError()
        sources.append("Bild")
        obj = scan["candidate"]
        if obj:
            if obj not in {r["subject"] for r in w.references(p)}:
                raise ValueError()
            reasons.append("Bild ähnlich zu " + obj + " · keine Maßbestimmung")
            if not terms & words(obj):
                conflicts.append("Bild und Suchbegriff passen möglicherweise nicht zusammen.")
        else:
            conflicts.append("Bildzuordnung unklar.")
    occ = h.occupancy(p, room)
    if "Sprachhinweis" in occ["sources"]:
        sources.append("Sprache")
        reasons.append("Autorisierter Sprachhinweis im Raum · maximal 45 s")
    if "Kamerasignal" in occ["sources"]:
        sources.append("Kamera")
        reasons.append(
            "Kamera · "
            + ("Person erkannt" if occ["sources"]["Kamerasignal"] else "keine Person erkannt")
        )
    if occ["reason"] in ("Widerspruch", "Kamerasignal fehlt oder widerspricht sich"):
        conflicts.append("Anwesenheit nicht eindeutig. " + occ["reason"])
    if any(k.startswith("Sensor · ") for k in occ["sources"]):
        sources.append("Bewegung")
        reasons.append("Gemeinsame Anwesenheitsprüfung · " + occ["reason"])
    for node in h.devices(p):
        if node["room"] != name or h.level(p, node) < 1:
            continue
        try:
            values = h.ready(node)["values"]
        except ValueError:
            continue
        fields = [f"{values[k]} {unit}" for k, unit in UNITS.items() if k in values]
        if fields:
            if "Messung" not in sources:
                sources.append("Messung")
            reasons.append(node["name"] + " · " + ", ".join(fields))
        if "lux" in values and values["lux"] < 100 and a.get("scan"):
            conflicts.append("Wenig Licht im Raum. Bild unter besserer Beleuchtung prüfen.")
    hint = (
        "Quellen vor Ort prüfen"
        if conflicts
        else "Weiteren Beleg ergänzen"
        if len(sources) < 2
        else "Angaben gemeinsam prüfen"
    )
    return dict(
        sources=sources, reasons=reasons, conflicts=conflicts, summary=hint + " · keine Geräteaktion"
    )
