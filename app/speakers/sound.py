"""Short-lived acoustic duplicate filter, including amplitude-scaled or padded repeats."""

from collections import deque
import time
import numpy as np


def signature(raw):
    x = np.frombuffer(raw, "<i2").astype(np.float32)
    frames = x[: len(x) // 320 * 320].reshape(-1, 320)
    if len(frames) < 40:
        raise ValueError()
    power = np.mean(frames**2, axis=1)
    strong = power > max(100**2, float(np.percentile(power, 95)) * 0.008)
    if strong.sum() < 25:
        raise ValueError()
    a = np.flatnonzero(strong)
    frames = frames[a[0] : a[-1] + 1]
    # A coarse, normalized frequency/time map. Discard it within two minutes.
    bands = np.abs(np.fft.rfft(frames * np.hanning(320), axis=1)[:, 1:]).reshape(-1, 16, 10).mean(2)
    bands = np.log1p(100 * bands / (bands.mean() + 1e-8))
    groups = np.array([part.mean(0) for part in np.array_split(bands, 24)])
    groups -= groups.mean(0)
    return (len(frames), (groups / max(np.linalg.norm(groups), 1e-5)).astype(np.float32).ravel())


class Sound:
    def __init__(self):
        self.until = 0
        self.epoch = 0
        self.recent = deque(maxlen=32)
        self.last = 0

    def output(self, duration):
        # Half-duplex guard spans the actual output plus the room's echo tail.
        self.until = max(self.until, time.monotonic() + duration + 0.65)
        self.epoch += 1

    def muted(self):
        return time.monotonic() < self.until

    def overlaps(self, raw):
        # A long recording can finish after the playback guard has already expired.
        return bool(self.until and time.monotonic() - len(raw) / 32000 < self.until)

    def claim(self, raw):
        now = time.monotonic()
        if self.overlaps(raw) or now < self.last + 1.5:
            return False
        length, key = signature(raw)
        self.expire()
        if any(
            abs(length - old) < max(6, length * 0.08) and key @ other > 0.92
            for _, old, other in self.recent
        ):
            return False
        self.recent.append((now, length, key))
        self.last = now
        return True

    def expire(self):
        while self.recent and time.monotonic() - self.recent[0][0] > 120:
            self.recent.popleft()
