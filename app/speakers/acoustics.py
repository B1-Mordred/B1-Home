"""Short-window microphone selection and cancellation of the local playback reference."""

import asyncio
import secrets
import time
import numpy as np


def quality(raw):
    x = np.frombuffer(raw, "<i2").astype(np.float32)
    frames = x[: len(x) // 320 * 320].reshape(-1, 320)
    level = np.std(frames, axis=1)
    floor, signal = np.percentile(level, (10, 90))
    # Prefer separation from background noise over gain. Penalise clipped and very short inputs.
    snr = min(45, 20 * np.log10(1 + signal / max(40, floor)))
    gain = min(1.0, signal / 2000)
    active = min(1.0, np.count_nonzero(level > max(170, 2 * floor)) / 60)
    clipped = min(1.0, float(np.mean(np.abs(x) > 32300)) * 30)
    return float(snr + 8 * gain + 6 * active - 40 * clipped)


class Selection:
    """Let simultaneous sources compete once, before ASR or side effects."""

    def __init__(self, delay=0.32):
        self.delay = delay
        self.batch = {}

    def reset(self):
        for _, future in self.batch.values():
            if not future.done():
                future.set_result(False)
        self.batch = {}

    def choose(self, batch):
        if self.batch is not batch:
            return
        live = {k: v for k, v in batch.items() if not v[1].done()}
        if live:
            best = max(live, key=lambda k: live[k][0])
            for key, (_, future) in live.items():
                future.set_result(key == best)
        self.batch = {}

    async def enter(self, channel, raw):
        if channel in self.batch or len(self.batch) >= 9:
            return False
        loop = asyncio.get_running_loop()
        if not self.batch:
            loop.call_later(self.delay, self.choose, self.batch)
        future = loop.create_future()
        self.batch[channel] = quality(raw), future
        return await future


def subtract(mic, ref):
    """Align the far end, then fit a sparse echo filter to each near-end block."""
    n = len(mic)
    if len(ref) < n or not np.any(ref):
        return mic
    size = 1 << (len(ref) + n - 1).bit_length()
    fft = np.fft.rfft(ref, size)
    # Normalized correlation across candidate delays, including reflections.
    sums = np.cumsum(np.r_[0.0, ref.astype(np.float64) ** 2])
    energy = np.maximum(sums[n:] - sums[:-n], n * 15**2)
    remaining = mic.astype(np.float64)
    for _ in range(4):
        corr = np.fft.irfft(fft * np.fft.rfft(remaining[::-1], size), size)[n - 1 : len(ref)]
        strength = corr**2 / energy
        index = int(strength.argmax())
        if strength[index] < max(1.0, np.dot(remaining, remaining) * 0.07):
            break
        remaining -= ref[index : index + n] * (corr[index] / energy[index])
    return remaining


class Playback:
    """Opted-in residuals may prefix an identified conversational reply, never a command."""

    def __init__(self, channel, raw):
        self.channel = channel
        self.track = secrets.token_urlsafe(16)
        self.start = time.monotonic()
        self.ref = np.frombuffer(raw, "<i2").astype(np.float32)
        self.duration = len(self.ref) / 16000
        self.hits = 0
        self.lead = None
        self.cancelled = False

    def interrupt(self, raw):
        now = time.monotonic()
        if self.cancelled or now >= self.start + self.duration:
            return False
        buf = np.frombuffer(raw, "<i2").astype(np.float32)
        end = int((now - self.start) * 16000)
        for i in range(0, len(buf), 1280):
            mic = buf[i : i + 1280]
            if len(mic) != 1280:
                return False
            edge = end - len(buf) + i + 1280
            ref = self.ref[max(0, edge - 16000) : max(0, edge + 3200)]
            clean = subtract(mic, ref)
            residual = float(np.std(clean))
            # Three residual blocks. Retention requires a short-lived, verified dialogue.
            if residual > 520 and residual > 0.38 * np.std(mic):
                if self.lead is not None:
                    self.lead.append(np.clip(clean,-32767,32767).astype("<i2").tobytes())
                self.hits += 1
                if self.hits >= 3:
                    self.cancelled = True
                    return True
            else:
                self.hits = 0
                if self.lead is not None:self.lead.clear()
        return False


def speaking(raw):
    frames = np.frombuffer(raw, "<i2").reshape(-1, 320).astype(np.float32)
    return np.count_nonzero(np.std(frames, axis=1) > 420) >= 2
