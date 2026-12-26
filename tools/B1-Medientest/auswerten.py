#!/usr/bin/env python3
"""Berechnet Gruppenwerte aus den numerischen Ergebnisdateien, ohne Modellzugriff."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from messwerte import SAETZE, schutzwoerter, verteilung, woerter


def pruefe(zeilen, schluessel, erwartet):
    if Counter(tuple(r[k] for k in schluessel) for r in zeilen) != Counter(erwartet):
        raise ValueError("Fehlende, doppelte oder unerwartete Fälle")


def auswahl(zeilen, **werte):
    return [z for z in zeilen if all(z[k] == v for k, v in werte.items())]


def treffer(zeilen, zeit):
    return dict(n=len(zeilen), exakt=sum(z["exakt"] for z in zeilen),
                ms=verteilung([z[zeit] for z in zeilen]))


def woerter_pruefen(reihe):
    # Die ursprünglichen Berichte haben keine getrennten Wortindikatoren.
    if not any(k in r for r in reihe for k in ("stoppwort", "nichts", "nein", "nicht")):
        return {}
    indikatoren = Counter()
    for r in reihe:
        for k in schutzwoerter(r["fall"], []):
            if type(r.get(k)) is not bool or (r["exakt"] and not r[k]) or (r["leer"] and r[k]):
                raise ValueError("Unvollständige oder widersprüchliche Wortindikatoren")
            indikatoren[k] += int(r[k])
    return {"worttreffer": dict(indikatoren)}


def audio(daten):
    stimmen = ("thorsten", "thorsten_emotional")
    arten = ("klar", "rauschen")
    saetze = [(s, r, f) for s in stimmen for r in (1, 2, 3) for f in SAETZE]
    zeilen = daten["messungen"]
    pruefe(zeilen, ("stimme", "runde", "fall"), saetze)
    weitere = {name: daten[name] for name in ("vosk", "nano", "2b") if name in daten}
    for result in weitere.values():
        pruefe(result["messungen"], ("stimme", "runde", "fall", "modus"),
               [(*k, a) for k in saetze for a in arten])
    gruppen = {}
    for name in stimmen:
        s = auswahl(zeilen, stimme=name)
        gruppen[name] = dict(pcm_ms=verteilung([r["pcm_ms"] for r in s]),
                             tts_ms=verteilung([r["tts_ms"] for r in s]),
                             echtzeitfaktor=sum(r["tts_ms"] for r in s) / sum(r["laenge_ms"] for r in s),
                             anschlag=sum(r["anschlag"] for r in s))
        for art in arten:
            reihen = {"whisper": [dict(fall=r["fall"], **r[art]) for r in s]}
            for modell, result in weitere.items():
                reihen[modell] = auswahl(result["messungen"], stimme=name, modus=art)
            for modell, reihe in reihen.items():
                if any(r["woerter"] != len(woerter(SAETZE[r["fall"]])) or
                       r["exakt"] != (r["fehler"] == 0) or r["fehler"] < 0 for r in reihe):
                    raise ValueError("Widersprüchliche Wortwertung")
                werte = treffer(reihe, "asr_ms")
                werte.update(wer_prozent=100 * sum(r["fehler"] for r in reihe) / sum(r["woerter"] for r in reihe),
                             leer=sum(r["leer"] for r in reihe))
                werte.update(woerter_pruefen(reihe))
                if modell in ("nano", "2b"):
                    werte["ohne_ende"] = sum(r["ohne_ende"] for r in reihe)
                if modell == "whisper":
                    werte.update(unsicher=sum(r["unsicher"] for r in reihe),
                                 falsch_sicher=sum(r["falsch_sicher"] for r in reihe))
                gruppen[f"{name}-{art}-{modell}"] = werte
    for name, result in {"whisper": daten, **weitere}.items():
        tests = result["kontrollen"]
        pruefe(tests, ("runde", "fall"), [(r, f) for r in (1, 2, 3) for f in ("stille", "rauschen")])
        gruppen[name + "-ausgaben-ohne-sprache"] = sum(z["ausgabe"] for z in tests)
        if name in ("nano", "2b"):
            gruppen[name + "-kontrollen-ohne-ende"] = sum(z["ohne_ende"] for z in tests)
    return gruppen


def video(daten):
    beschriftungen = [f"etikett-{n}-{art}" for n in range(1, 7) for art in ("gross", "klein")]
    clips = [(f, q) for f in ("links", "rechts", "leer", "steht") for q in (3, 26)]
    folgen = [f"video-{f}-q{q}" for f, q in clips]
    pruefe(daten["clips"], ("fall", "q"), clips)
    pruefe(daten["schutz"], ("fall",), [("warnen",), ("schwaerzen",)])
    if any(c["bilder"] != 12 or not 0 <= c["treffer"] <= 12 for c in daten["clips"]):
        raise ValueError("Ungültige Bildanzahl")
    gruppen = dict(frames_ok=sum(c["treffer"] for c in daten["clips"]),
                   schutz_ok=sum(c["ok"] for c in daten["schutz"]))
    for art, alle in (("ocr", beschriftungen), ("bildmodell", beschriftungen + folgen)):
        pruefe(daten[art], ("runde", "fall"), [(r, f) for r in (1, 2, 3) for f in alle])
        for gruppe in ("etikett", "video"):
            z = [r for r in daten[art] if r["fall"].startswith(gruppe + "-")]
            if z:
                werte = treffer(z, "ms")
                if art == "ocr":
                    werte["cer_prozent"] = 100 * sum(r["fehler"] for r in z) / sum(r["zeichen"] for r in z)
                gruppen[f"{art}-{gruppe}"] = werte
    return gruppen


def auswerten(daten):
    if daten["version"] != 1 or daten["profil"] not in ("audio", "video"):
        raise ValueError("Unbekanntes Format")
    return audio(daten) if daten["profil"] == "audio" else video(daten)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dateien", type=Path, nargs="+")
    for datei in parser.parse_args().dateien:
        print(json.dumps(auswerten(json.loads(datei.read_bytes())), indent=2))
