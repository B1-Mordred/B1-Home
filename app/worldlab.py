"""Closed activity language. The networkless studio replays cards on synthetic twins only."""

import json
import re
import sys

CARDS = {
    "brief": "Letzter Stand",
    "parts": "Material und Werkzeuge",
    "drawing": "Zeichnungen und Maße",
    "inspect": "Sichtprüfung",
    "measure": "Sensoren und Grenzen",
    "next": "Nächster Montageschritt",
    "record": "Fortschritt sichern",
}
KEYWORDS = {
    "brief": ("überblick", "status", "zusammenfassung", "projektstand"),
    "parts": ("stückliste", "material", "bauteil", "werkzeug", "bestand", "teile"),
    "drawing": ("cad", "zeichnung", "modell", "maß", "abmessung", "konstruktion", "3d druck"),
    "inspect": ("bild", "sicht", "vergleich", "prüfe", "kamera", "montage", "foto"),
    "measure": ("licht", "helligkeit", "lux", "temperatur", "sensor", "strom", "schaltung"),
    "next": ("schritt", "anleitung", "weiter", "auftrag", "aufgabe", "montage"),
    "record": ("protokoll", "dokumentier", "sichern", "fortschritt", "bericht"),
}


def explain(text):
    cards = []
    for phrase in re.split(r"\n|,|;|\bdann\b|\bdanach\b", text.casefold()):
        hits = []
        for k, words in KEYWORDS.items():
            pos = [phrase.find(w) for w in words if w in phrase]
            if pos:
                hits.append((min(pos), k))
        for _, k in sorted(hits):
            if k not in cards:
                cards.append(k)
    return cards


def validate(cards):
    if (
        not isinstance(cards, list)
        or not 1 <= len(cards) <= len(CARDS)
        or any(type(k) != str or k not in CARDS for k in cards)
        or len(set(cards)) != len(cards)
    ):
        raise ValueError()
    return cards


def evaluate(cards, scope):
    validate(cards)
    out = []
    for k in cards:
        lines = scope.get(k, [])
        if not isinstance(lines, list) or any(type(v) != str for v in lines):
            raise ValueError()
        out.append(dict(key=k, title=CARDS[k], lines=lines[:12], missing=not bool(lines)))
    return out


def replay(job):
    if set(job) != {"cards", "expected"}:
        raise ValueError()
    cards = validate(job["cards"])
    if job["expected"] != cards:
        raise ValueError("Reihenfolge weicht von der Vorführung ab")
    cases = []
    for name, supply in (("vollständig", cards), ("fehlende Quelle", cards[1:]), ("ohne Daten", [])):
        src = {k: ["Probe " + k] for k in supply}
        actual = evaluate(cards, src)
        if [a["key"] for a in actual] != job["expected"] or any(
            a["missing"] != (a["key"] not in supply) or a["lines"] != src.get(a["key"], [])
            for a in actual
        ):
            raise ValueError()
        cases.append(
            dict(
                name=name,
                shown=sum(not a["missing"] for a in actual),
                missing=sum(a["missing"] for a in actual),
            )
        )
    return dict(cards=cards, cases=cases, passed=True)


if __name__ == "__main__":
    print(json.dumps(replay(json.loads(sys.stdin.buffer.read(8192)))))
