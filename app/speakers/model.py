"""Local CPU inference in the voice worker. No reference identities here."""

import numpy as np

MODEL = "wespeaker-resnet34-lm-ce2c5db3-guard-b516992c-v1"
DIM = 256


def unit(values):
    vector = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if vector.shape != (DIM,) or not np.isfinite(norm) or norm < 1e-6:
        raise ValueError()
    return vector / norm


def speech(raw):
    if not 32000 <= len(raw) <= 32000 * 30 or len(raw) % 2:
        raise ValueError()
    samples = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    frames = samples[: len(samples) // 320 * 320].reshape(-1, 320)
    level = np.sqrt(np.mean(frames**2, axis=1))
    # Reject silence, heavy clipping, constant noise and very short voices.
    peak = np.percentile(level, 95)
    active = np.flatnonzero(level > max(0.005, peak * 0.1))
    if (
        len(active) < 48
        or peak < 0.012
        or peak < np.percentile(level, 10) * 1.8
        or np.mean(np.abs(samples) > 0.995) > 0.03
    ):
        raise ValueError()
    start, end = max(0, active[0] - 3), active[-1] + 4
    return frames[start:end].reshape(-1), len(active)


class Extractor:
    def __init__(self, path):
        import onnxruntime as rt
        import sherpa_onnx as sh

        cfg = sh.SpeakerEmbeddingExtractorConfig(
            model=str(path / "wespeaker.onnx"), num_threads=2, provider="cpu"
        )
        self.network = sh.SpeakerEmbeddingExtractor(cfg)
        if self.network.dim != DIM:
            raise ValueError()
        options = rt.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.pad = rt.InferenceSession(
            str(path / "guard.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )

    def vector(self, audio):
        stream = self.network.create_stream()
        stream.accept_waveform(16000, np.ascontiguousarray(audio))
        stream.input_finished()
        if not self.network.is_ready(stream):
            raise ValueError()
        return unit(self.network.compute(stream))

    def classify(self, audio):
        # Tamarillo multilingual INT8, class 0 = synthetic. Apply the published temperature.
        window = ((audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)).astype(np.float32)
        fake, real = self.pad.run(["logits"], {"input_values": window[None, :]})[0][0]
        if not np.isfinite([fake, real]).all():
            raise ValueError()
        return bool((real - fake) / 0.9314 > np.log(4.0))  # synthetic score < 0.20

    def verify(self, raw):
        waveform, n = speech(raw)
        width = 64600
        starts = list(range(0, len(waveform) - width, width)) + [max(0, len(waveform) - width)]
        chunks = [waveform[i : i + width] for i in starts]
        if not all(self.classify(c) for c in chunks):
            raise ValueError()
        v = self.vector(waveform)
        # Check the command itself for speaker changes. The wake word is never an identity.
        parts = chunks
        if 48000 <= len(waveform) < 96000:
            middle = len(waveform) // 2
            parts = [waveform[: middle + 3200], waveform[middle - 3200 :]]
        segments = [self.vector(c) for c in parts] if len(parts) > 1 else []
        if any(float(x @ y) < 0.24 for i, x in enumerate(segments) for y in segments[:i]):
            raise ValueError()
        return dict(model=MODEL, frames=n, vector=v.tolist(), segments=[x.tolist() for x in segments])

    def check(self):
        # Smoke-test both exported graphs without reading an actual microphone.
        silent = np.zeros(48000, np.float32)
        self.classify(silent)
        self.vector(silent)
