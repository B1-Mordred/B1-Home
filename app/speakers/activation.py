"""Short, local VAD segments for custom wake phrases. Never a source of command audio."""
from difflib import SequenceMatcher
import time

import numpy as np

from ..character import normalized

BLOCK = 2560  # 80 ms, mono PCM16


def transcribe_phrase(model, audio, seconds=4):
    """Use only the short phrase window, not Whisper's usual 30 seconds."""
    from faster_whisper.tokenizer import Tokenizer

    tokenizer = Tokenizer(model.hf_tokenizer, multilingual=True, task="transcribe", language="de")
    prompt = model.get_prompt(tokenizer, [], without_timestamps=True)
    # Keep at least four seconds of context and never crop a longer candidate.
    samples = max(seconds * 16000, ((len(audio) + 319) // 320) * 320)
    features = model.feature_extractor(audio, padding=max(160, samples - len(audio)))
    result = model.model.generate(
        model.encode(features), [prompt], beam_size=3, max_length=52, return_scores=True,
        return_no_speech_prob=True, suppress_blank=True,
    )[0]
    tokens = result.sequences_ids[0]
    average = result.scores[0] * len(tokens) / (len(tokens) + 1)
    return tokenizer.decode(tokens), result.no_speech_prob, average


class Trigger:
    def __init__(self, phrase):
        self.target = normalized(phrase)
        self.last = self.cooldown = 0
        self.reset()

    def reset(self):
        self.frames = []
        self.discard = False
        self.voiced = self.quiet = 0

    def detect(self, model, audio):
        now = time.monotonic()
        if now - self.last > 2:
            self.reset()
        self.last = now
        for offset in range(0, len(audio), BLOCK):
            chunk = audio[offset:offset+BLOCK]
            samples = np.frombuffer(chunk, "<i2").astype(np.float32)
            voiced = np.std(samples) > 280
            if self.discard:
                self.quiet = 0 if voiced else self.quiet + 1
                if self.quiet >= 3:
                    self.reset()
                continue
            if not voiced and not self.voiced:
                self.frames = [chunk]
                continue
            self.frames.append(chunk)
            self.quiet = 0 if voiced else self.quiet + 1
            self.voiced += int(voiced)
            if len(self.frames) > 65:
                self.reset()
                self.discard = True
                continue
            if self.quiet < 3:
                continue
            frames, count = self.frames, self.voiced
            self.reset()
            if count < 2 or now < self.cooldown:
                continue
            # An exact utterance, not a substring or a fuzzy match. No phrase bias
            # in the recognizer. All recognition data stays in this worker.
            self.cooldown = now + .6
            wave = np.frombuffer(bytes(BLOCK * 2) + b"".join(frames), "<i2").astype(np.float32) / 32768
            text, no_speech, score = transcribe_phrase(model, wave)
            first = normalized(text)
            if (first != self.target and no_speech < .60
                    and len(first.split()) == len(self.target.split())
                    and SequenceMatcher(None, first, self.target).ratio() >= .65):
                # Similarity may only request one more unbiased decode. It is
                # never sufficient to activate, even for one changed letter.
                text, no_speech, score = transcribe_phrase(model, wave, seconds=8)
            if no_speech < .60 and score > -1 and normalized(text) == self.target:
                return {"awake": True, "tail": (len(audio) - offset) // BLOCK - 1}
        return {"awake": False, "tail": 0}
