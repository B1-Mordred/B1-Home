"""CPU-Test mit flüchtigem PCM, ohne Mikrofon, Benutzerprofile oder Aktionen."""
import base64
import io
import time
import wave
from pathlib import Path

from messwerte import SAETZE, erkannte_woerter, schutzwoerter, woerter


def ms(start):
    return round((time.perf_counter() - start) * 1000, 2)


def sprache(modelle, paar=False):
    import numpy as np
    import onnxruntime as ort
    from faster_whisper import WhisperModel
    from faster_whisper.audio import decode_audio
    from piper import PiperVoice, SynthesisConfig
    from app.speakers.transcript import decode

    ordner = Path(modelle)
    ort.set_seed(42)
    start = time.perf_counter()
    stt = WhisperModel(str(ordner / "whisper"), device="cpu", compute_type="int8",
                       cpu_threads=3, local_files_only=True)
    ladezeit = ms(start)
    zeilen, kontrollen, stimmen = [], [], []
    transfer = []

    def eingang(daten, **kennung):
        pcm = np.rint(np.clip(daten, -1, 1) * 32767).astype("<i2")
        if paar:
            transfer.append(dict(pcm=base64.b64encode(pcm.tobytes()).decode(), **kennung))
        return pcm.astype(np.float32) / 32768

    for stimme, speaker in (("thorsten", 0), ("thorsten_emotional", 4)):
        start = time.perf_counter()
        tts = PiperVoice.load(str(ordner / f"de_DE-{stimme}-medium.onnx"), use_cuda=False)
        geladen = ms(start)
        if tts.config.sample_rate != 22050 or speaker >= tts.config.num_speakers:
            raise ValueError("Stimmprofil nicht kompatibel")
        cfg = SynthesisConfig(speaker_id=speaker, length_scale=1.0, volume=0.95,
                              noise_scale=min(.88, tts.config.noise_scale * 1.035),
                              noise_w_scale=min(.95, tts.config.noise_w_scale * 1.04))

        def laut(text):
            start = time.perf_counter()
            stuecke = []
            for block in tts.synthesize(text, syn_config=cfg):
                pcm = block.audio_int16_bytes
                if not pcm:
                    continue
                if not stuecke:
                    erster = ms(start)
                stuecke.append(pcm)
            if not stuecke:
                raise ValueError("Leere Sprachausgabe")
            pcm = b"".join(stuecke)
            dauer = ms(start)
            signal = np.frombuffer(pcm, "<i2").astype(np.int32)
            if not np.max(np.abs(signal)):
                raise ValueError("Stumme Ausgabe")
            metrik = dict(pcm_ms=erster, tts_ms=dauer, laenge_ms=round(len(signal) / 22.05, 2),
                          samples=len(signal), anschlag=int(np.count_nonzero(np.abs(signal) >= 32767)))
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setparams((1, 2, 22050, 0, "NONE", "NONE"))
                w.writeframes(pcm)
            buf.seek(0)
            return decode_audio(buf, sampling_rate=16000), metrik

        warm, _ = laut("Das ist die Aufwärmprobe.")
        decode(stt, np.pad(warm, (4800, 6400)))
        stimmen.append(dict(stimme=stimme, speaker=speaker, laden_ms=geladen))
        for runde in range(1, 4):
            for i, (fall, text) in enumerate(SAETZE.items()):
                sauber, tts_daten = laut(text)
                rng = np.random.default_rng(100 * runde + i)
                pegel = np.sqrt(np.mean(sauber ** 2))
                sauber = np.pad(sauber, (4800, 6400))
                rauschen = rng.standard_normal(len(sauber)).astype(np.float32)
                lautstaerke = pegel / (np.sqrt(np.mean(rauschen ** 2)) * np.sqrt(10.))
                befunde = {}
                for name, daten in (("klar", sauber), ("rauschen", sauber + rauschen * lautstaerke)):
                    pcm = eingang(daten, stimme=stimme, runde=runde, fall=fall, modus=name)
                    start = time.perf_counter()
                    antwort = decode(stt, pcm)
                    zeit = ms(start)
                    befunde[name] = dict(asr_ms=zeit, **erkannte_woerter(text, antwort),
                                         **schutzwoerter(fall, woerter(antwort["text"])))
                zeilen.append(dict(stimme=stimme, runde=runde, fall=fall, **tts_daten, **befunde))
        del tts

    for runde in range(1, 4):
        for name, signal in (("stille", np.zeros(48000, dtype=np.float32)),
                             ("rauschen", np.random.default_rng(runde).normal(0, .02, 48000).astype(np.float32))):
            pcm = eingang(signal, runde=runde, fall=name)
            start = time.perf_counter()
            antwort = decode(stt, pcm)
            kontrollen.append(dict(fall=name, runde=runde, asr_ms=ms(start),
                                   ausgabe=bool(antwort["text"].strip())))
    return dict(whisper_laden_ms=ladezeit, stimmen=stimmen, messungen=zeilen,
                kontrollen=kontrollen, transfer=transfer)
