"""Cohere Transcribe 2 auf der CPU. Nur feste lokale Gewichte und PCM-Eingänge."""
import base64
import resource
import time
from pathlib import Path

from messwerte import SAETZE, abstand, schutzwoerter, woerter


def ms(start):
    return round((time.perf_counter() - start) * 1000, 2)


def erkennen(daten):
    import numpy as np
    import torch
    import transformers
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(42)
    start = time.perf_counter()
    lokal = dict(local_files_only=True, trust_remote_code=False)
    processor = AutoProcessor.from_pretrained("modelle", **lokal)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        "modelle", dtype=torch.float32, use_safetensors=True, **lokal,
    ).eval()
    geladen = ms(start)
    if model.config.model_type != "cohere_asr_v2" or model.device.type != "cpu":
        raise ValueError("Unpassende lokale ASR-Laufzeit")

    @torch.inference_mode()
    def decode(pcm):
        beginn = time.perf_counter()
        signal = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        inputs = processor.apply_transcription_request(
            signal, language="de", transcript_mode="verbatim",
        ).to(model.device, dtype=model.dtype)
        ids = model.generate(**inputs, return_alignment_logits=False, max_new_tokens=64, do_sample=False)
        text = processor.decode(ids, skip_special_tokens=True,
                                audio_chunk_index=inputs["audio_chunk_index"])[0].strip()
        ende = model.generation_config.eos_token_id
        beendet = bool((ids[:, -1] == ende).all().item())
        return text, ms(beginn), beendet

    zeilen, kontrollen = [], []
    for i, eintrag in enumerate(daten):
        pcm = base64.b64decode(eintrag["pcm"], validate=True)
        if i == 0:
            _, warm, _ = decode(pcm)
        text, dauer, beendet = decode(pcm)
        fall, runde = eintrag["fall"], eintrag["runde"]
        basis = dict(fall=fall, runde=runde, asr_ms=dauer, ohne_ende=not beendet)
        if "stimme" not in eintrag:
            # Auch bei Stille die tatsächliche Modellausgabe bewerten.
            kontrollen.append(dict(**basis, ausgabe=bool(text)))
            continue
        soll, ist = woerter(SAETZE[fall]), woerter(text)
        zeilen.append(dict(**basis, stimme=eintrag["stimme"], modus=eintrag["modus"],
                           woerter=len(soll), fehler=abstand(soll, ist), exakt=soll == ist,
                           leer=not ist, **schutzwoerter(fall, ist)))
    if len(zeilen) != 144 or len(kontrollen) != 6:
        raise ValueError("Unvollständige PCM-Übergabe")
    peak = Path("/sys/fs/cgroup/memory.peak")
    return dict(laden_ms=geladen, warm_ms=warm, torch=str(torch.__version__),
                transformers=transformers.__version__,
                rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
                container_mib=round(int(peak.read_text()) / 1048576) if peak.is_file() else None,
                messungen=zeilen, kontrollen=kontrollen)
