"""Short-window microphone selection and cancellation of the local playback reference."""

import asyncio
from collections import deque
from statistics import median
import secrets
import time
import numpy as np


def levels(raw):
    x = np.frombuffer(raw, "<i2").astype(np.float32)
    frames = x[: len(x) // 320 * 320].reshape(-1, 320)
    level = np.std(frames, axis=1)
    floor, signal = np.percentile(level, (10, 90))
    # Prefer separation from background noise over gain. Penalise clipped and very short inputs.
    snr = min(45, 20 * np.log10(1 + signal / max(40, floor)))
    gain = min(1.0, signal / 2000)
    active = min(1.0, np.count_nonzero(level > max(170, 2 * floor)) / 60)
    clipped = min(1.0, float(np.mean(np.abs(x) > 32300)) * 30)
    return (float(snr + 8 * gain + 6 * active - 40 * clipped), float(floor),
            float(snr), float(clipped))


def quality(raw):
    return levels(raw)[0]


class Calibration:
    """Volatile noise observations. No signal samples, speaker identity or device IDs on output."""
    def __init__(self):
        self.rows = {}

    def observe(self, channel, raw):
        now = time.monotonic()
        self.expire(now)
        if channel not in self.rows and len(self.rows) >= 32:
            self.rows.pop(next(iter(self.rows)))
        score, floor, snr, clip = levels(raw)
        rows = self.rows.setdefault(channel, deque(maxlen=12))
        rows.append((now, floor, snr, clip))
        if len(rows) >= 3:
            score -= min(4, median(x[1] for x in rows) / 300)
            score -= 5 * median(x[3] for x in rows)
        return score

    def expire(self, now):
        for channel, rows in list(self.rows.items()):
            while rows and now - rows[0][0] > 900:
                rows.popleft()
            if not rows:
                del self.rows[channel]

    def gain(self,key):
        """Limit recovery amplification in noisy conditions. Never change identity audio."""
        rows=self.rows.get(key,())
        if len(rows)<3:
            return 1.
        return .65 if median(r[2] for r in rows)<10 or median(r[3] for r in rows)>.15 else 1.

    def thresholds(self,channel):
        """Calibrate only onset and interruption, never the identity or spoof gates."""
        self.expire(time.monotonic())
        rows=self.rows.get(channel,())
        if len(rows)<3:
            return 420,520
        floor=median(r[1] for r in rows)
        separation=median(r[2] for r in rows)
        # Quiet sources need less onset energy to start recording the next syllable.
        onset=320 if floor<90 and separation>=12 else 420
        return min(900,max(onset,round(floor*2.2))),min(1400,max(520,round(floor*2.8)))

    def report(self):
        self.expire(time.monotonic())
        summaries = []
        for key, rows in list(self.rows.items()):
            channel=key
            onset,cut=self.thresholds(key)
            if not rows:
                continue
            if isinstance(channel,tuple):
                channel=channel[0]
            kind = {"browser":"Browser", "device":"USB", "term":"Raumterminal"}.get(channel.split("/")[0],"Kamera")
            floor, snr, clip = (median(x[i] for x in rows) for i in range(1,4))
            advice = ("Kalibrierung läuft" if len(rows) < 3 else "Pegel reduzieren" if clip > .15
                      else "Abstand verringern oder Störgeräusche reduzieren" if snr < 10 else "Pegel geeignet")
            summaries.append(dict(kind=kind, samples=len(rows), floor=round(floor), snr=round(snr), onset=onset, cut=cut, advice=advice))
        return summaries


class Selection:
    """Let simultaneous sources compete once, before ASR or side effects."""

    def __init__(self, delay=0.32):
        self.delay = delay
        self.calibration = Calibration()
        self.active = {}
        self.turn = asyncio.Lock()
        self.batch = {}

    def available(self, channel, busy):
        # Retain the global echo separation while an earlier turn is in flight,
        # even if a transport supplies a different PCM representation.
        return (not busy or (bool(self.active) and time.monotonic() - max(self.active.values()) >= 1.5)) and (
            len(self.active) < 3 and channel not in self.active)

    def reset(self):
        self.calibration.rows.clear()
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

    async def enter(self, channel, raw, *, priority=False, exclusive=False):
        if channel in self.batch or len(self.batch) >= 9:
            return False
        loop = asyncio.get_running_loop()
        if not self.batch:
            loop.call_later(0 if exclusive else self.delay, self.choose, self.batch)
        future = loop.create_future()
        score = self.calibration.observe(channel, raw)
        # Prefer an ongoing conversation only when signal quality is comparable.
        self.batch[channel] = score + (4 if priority and score >= 10 else 0), future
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
        self.threshold = 520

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
            # Reject a single steady tone (fans, feedback, playback beeps).
            audible=residual>self.threshold and residual>.38*np.std(mic)
            if audible:
                spectrum=np.abs(np.fft.rfft((clean-clean.mean())*np.hanning(len(clean))))**2
                peak=int(spectrum.argmax())
                audible=spectrum[max(0,peak-1):peak+2].sum()<.92*spectrum.sum()
            if audible:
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


def speaking(raw, threshold=420):
    frames = np.frombuffer(raw, "<i2").reshape(-1, 320).astype(np.float32)
    return np.count_nonzero(np.std(frames, axis=1) > threshold) >= 2
