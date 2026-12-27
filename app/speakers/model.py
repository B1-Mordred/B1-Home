"""Local CPU inference in the voice worker. No reference identities here."""

import numpy as np

MODEL = "wespeaker-resnet34-lm-ce2c5db3-guard-b516992c-v1"
DIM = 256
COMMAND_FRAMES = 48
PUBLIC_FRAMES = 25
PUBLIC_MODEL = MODEL + "-public-only"
FOLLOW_FRAMES = 12
FOLLOW_MODEL = MODEL + "-follow-only"


class ShortSpeech(ValueError):
    """An incomplete sample, distinct from a failed identity or spoof check."""


def unit(values):
    vector = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if vector.shape != (DIM,) or not np.isfinite(norm) or norm < 1e-6:
        raise ValueError()
    return vector / norm


def speech(raw, *, public_only=False, follow=False):
    if not raw or len(raw) > 32000 * 30 or len(raw) % 2:
        raise ValueError()
    minimum = FOLLOW_FRAMES if follow else PUBLIC_FRAMES if public_only else COMMAND_FRAMES
    if len(raw) < (minimum * 640 if public_only or follow else 32000):
        raise ShortSpeech()
    samples = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    frames = samples[: len(samples) // 320 * 320].reshape(-1, 320)
    level = np.sqrt(np.mean(frames**2, axis=1))
    # Reject silence, heavy clipping, constant noise and very short voices.
    peak = np.percentile(level, 95)
    active = np.flatnonzero(level > max(0.005, peak * 0.1))
    if (
        peak < 0.012
        or peak < np.percentile(level, 10) * 1.8
        or np.mean(np.abs(samples) > 0.995) > 0.03
    ):
        raise ValueError()
    if len(active) < minimum:
        raise ShortSpeech()
    start, end = max(0, active[0] - 3), active[-1] + 4
    return frames[start:end].reshape(-1), len(active)


def attenuate(waveform):
    """Estimate stationary noise from quieter frames. Never pad the biometric sample."""
    if len(waveform) < 1600:
        return waveform
    frames = np.lib.stride_tricks.sliding_window_view(waveform, 320)[::160]
    power = np.mean(frames**2, axis=1)
    quiet = power <= np.percentile(power, 20)
    # Continuous voice provides no defensible background reference.
    if np.median(power[quiet]) > .35 * np.percentile(power, 90):
        return waveform
    window = np.sqrt(np.hanning(321)[:-1])
    spec = np.fft.rfft(frames * window, axis=1)
    magnitude = np.abs(spec)
    floor = np.median(magnitude[quiet], axis=0)
    weights = np.clip(1 - .65 * floor / np.maximum(magnitude, 1.e-7), .48, 1.)
    reduced = np.fft.irfft(spec * weights, axis=1) * window
    # Half-overlap sum. Leave the unmatched edges unchanged.
    out = waveform.copy()
    out[160:160*len(frames)] = (reduced[:-1,160:] + reduced[1:,:160]).ravel()
    return out


def follow_signal(waveform):
    """Condition the short embedding only after raw VAD and anti-spoof checks.

    Suppress DC and sub-voice rumble without extending, cutting or repeating a clip.
    Keep higher frequencies and limit the gain for low-output USB microphones.
    """
    centered = waveform - float(np.mean(waveform))
    spectrum = np.fft.rfft(attenuate(centered))
    hz = np.fft.rfftfreq(len(centered), 1 / 16000)
    spectrum *= np.clip((hz-35)/50, 0.1, 1)
    # A narrow, dominant mains line can swamp the few voiced frames in a short
    # USB clip. Suppress only the excess above its neighbours, never add frames.
    if len(centered)>=FOLLOW_FRAMES*320:
        for frequency in (50,60,100,120):
            line=np.abs(hz-frequency)<=max(2,8000/len(centered))
            near=(np.abs(hz-frequency)>5)&(np.abs(hz-frequency)<18)
            floor=float(np.median(np.abs(spectrum[near])))
            peak=float(np.max(np.abs(spectrum[line]),initial=0))
            if peak>max(8*floor,.001*len(centered)):
                spectrum[line]*=max(.12,4*floor/peak)
    audio = np.fft.irfft(spectrum, n=len(centered))
    rms = float(np.sqrt(np.mean(audio**2)))
    if not np.isfinite(rms) or rms < .005:
        raise ShortSpeech()
    gain = min(3., max(1., .07/rms), .98/max(.001,float(np.max(np.abs(audio)))))
    return (gain * audio).astype(np.float32)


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

    def public_sample(self, raw, *, follow=False):
        # Separate tags prevent enrollment, unrestricted dialogue and actions.
        if len(raw) > 32000 * 4:
            raise ValueError()
        waveform, n = speech(raw, public_only=True, follow=follow)
        if n >= COMMAND_FRAMES:
            raise ShortSpeech()
        if not self.classify(waveform):
            raise ValueError()
        return dict(model=FOLLOW_MODEL if follow else PUBLIC_MODEL, frames=n,
                    vector=self.vector(follow_signal(waveform) if follow else waveform).tolist())

    def check(self):
        # Smoke-test both exported graphs without reading an actual microphone.
        silent = np.zeros(48000, np.float32)
        self.classify(silent)
        self.vector(silent)
