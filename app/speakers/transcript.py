"""Transient local confidence check. No audio or word times leave the worker."""

REPEAT = "Die Wörter waren nicht eindeutig. Bitte die ganze Frage langsam wiederholen."


async def recover(worker, raw, gain=1.):
    """Retry an empty, already authenticated clip once for explicit local reads only."""
    import numpy as np
    from . import commands
    from .model import follow_signal, ShortSpeech
    samples = np.frombuffer(raw, "<i2").astype(np.float32)/32768
    try:
        cleaned = follow_signal(samples)
    except ShortSpeech:
        return {"text":""}
    result = await worker("stt", (cleaned*gain*32767).astype("<i2").tobytes())
    text = result["text"].strip()
    if not text or result.get("uncertain"):
        return {"text":""}
    try:
        intent = commands.parse(text)
    except ValueError:
        return {"text":""}
    if (intent.name in {"info","calendar","tasks","capabilities"} or
            intent.name=="inventory" and intent.arg in {"lookup","plan","forecast","shopping"}):
        return result
    return {"text":""}


def decode(model, samples, *, diagnostics=None):
    segments, _ = model.transcribe(samples, language="de", beam_size=2, vad_filter=True,
                                   condition_on_previous_text=False, word_timestamps=True)
    lines = []
    uncertain = False
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        lines.append(text)
        words = [word for word in segment.words or () if any(ch.isalnum() for ch in word.word)]
        if diagnostics is not None:
            for word in words:
                if 0 <= word.probability <= 1:
                    diagnostics["confidence"] = min(diagnostics.get("confidence",1),float(word.probability))
        if not words or any(not .55 <= word.probability <= 1 for word in words):
            uncertain = True
    return {"text": " ".join(lines), "uncertain": uncertain}
