"""Transient local confidence check. No audio, word times or scores leave the worker."""

REPEAT = "Die Wörter waren nicht eindeutig. Bitte die ganze Frage langsam wiederholen."


def decode(model, samples):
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
        if not words or any(not .55 <= word.probability <= 1 for word in words):
            uncertain = True
    return {"text": " ".join(lines), "uncertain": uncertain}
