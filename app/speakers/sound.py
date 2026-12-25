"""Short-lived acoustic duplicate filter, including amplitude-scaled or padded repeats."""

from collections import deque
import time
import numpy as np
from .acoustics import Playback
from .model import FOLLOW_FRAMES, PUBLIC_FRAMES, ShortSpeech


def signature(raw, follow=False):
    x = np.frombuffer(raw, "<i2").astype(np.float32)
    frames = x[: len(x) // 320 * 320].reshape(-1, 320)
    minimum = FOLLOW_FRAMES if follow else PUBLIC_FRAMES
    if len(frames) < minimum:
        raise ShortSpeech()
    power = np.mean(frames**2, axis=1)
    strong = power > max(100**2, float(np.percentile(power, 95)) * 0.008)
    if strong.sum() < minimum:
        raise ShortSpeech()
    a = np.flatnonzero(strong)
    frames = frames[a[0] : a[-1] + 1]
    # A coarse, normalized frequency/time map. Discard it within two minutes.
    bands = np.abs(np.fft.rfft(frames * np.hanning(320), axis=1)[:, 1:]).reshape(-1, 16, 10).mean(2)
    bands = np.log1p(100 * bands / (bands.mean() + 1e-8))
    # Keep a fixed shape for the duplicate filter. Never pad the biometric input.
    groups = (bands[np.linspace(0, len(bands)-1, 24).astype(int)] if len(bands) < 24
              else np.array([part.mean(0) for part in np.array_split(bands, 24)]))
    groups -= groups.mean(0)
    return (len(frames), (groups / max(np.linalg.norm(groups), 1e-5)).astype(np.float32).ravel())


class Sound:
    def __init__(self):
        self.until = 0
        self.epoch = 0
        self.recent = deque(maxlen=32)
        self.last = 0
        self.playing = None

    def begin(self, channel, samples):
        track = Playback(channel, samples)
        track.previous_until = self.until
        self.output(track.duration)
        self.playing = track
        return track

    def interrupt(self, channel, raw):
        active = self.playing
        if active and active.channel == channel and active.interrupt(raw):
            self.playing = None
            self.epoch += 1
            self.until = max(active.previous_until, time.monotonic() + 0.65)
            return active.track
        return ""

    def stop(self):
        if self.playing:
            self.playing.cancelled = True
            self.playing = None

    def output(self, duration):
        self.stop()
        # Half-duplex guard spans the actual output plus the room's echo tail.
        self.until = max(self.until, time.monotonic() + duration + 0.65)
        self.epoch += 1

    def muted(self):
        return time.monotonic() < self.until

    def overlaps(self, raw):
        # A long recording can finish after the playback guard has already expired.
        return bool(self.until and time.monotonic() - len(raw) / 32000 < self.until)

    def claim(self, raw, *, follow=False):
        now = time.monotonic()
        if self.overlaps(raw) or now < self.last + 1.5:
            return False
        length, key = signature(raw, follow)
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
        if not self.muted():
            self.playing = None
        while self.recent and time.monotonic() - self.recent[0][0] > 120:
            self.recent.popleft()
