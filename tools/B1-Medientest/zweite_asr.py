"""Vergleich auf denselben PCM-Blöcken wie der JARVIS-Decoder."""
import base64
import json
import time

from messwerte import SAETZE, abstand, schutzwoerter, woerter


def erkennen(daten):
    from vosk import Model, KaldiRecognizer, SetLogLevel

    SetLogLevel(-1)
    start = time.perf_counter()
    model = Model("modelle")
    geladen = round((time.perf_counter() - start) * 1000, 2)

    def decode(pcm):
        beginn = time.perf_counter()
        rec = KaldiRecognizer(model, 16000.)
        rec.SetWords(False)
        saetze = []
        for i in range(0, len(pcm), 8000):
            if rec.AcceptWaveform(pcm[i:i + 8000]):
                saetze.append(json.loads(rec.Result())["text"])
        saetze.append(json.loads(rec.FinalResult())["text"])
        return " ".join(saetze).strip(), round((time.perf_counter() - beginn) * 1000, 2)

    zeilen, kontrollen = [], []
    for i, eintrag in enumerate(daten):
        pcm = base64.b64decode(eintrag["pcm"], validate=True)
        if i == 0:
            decode(pcm)
        text, dauer = decode(pcm)
        fall, runde = eintrag["fall"], eintrag["runde"]
        if "stimme" not in eintrag:
            kontrollen.append(dict(fall=fall, runde=runde, asr_ms=dauer, ausgabe=bool(text)))
            continue
        soll, ist = woerter(SAETZE[fall]), woerter(text)
        zeilen.append(dict(stimme=eintrag["stimme"], runde=runde, fall=fall, modus=eintrag["modus"],
                           asr_ms=dauer, woerter=len(soll), fehler=abstand(soll, ist),
                           exakt=soll == ist, leer=not ist, **schutzwoerter(fall, ist)))
    if len(zeilen) != 144 or len(kontrollen) != 6:
        raise ValueError("Unvollständige PCM-Übergabe")
    return dict(laden_ms=geladen, messungen=zeilen, kontrollen=kontrollen)
