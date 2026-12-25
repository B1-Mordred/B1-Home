"""Classic room phrases and the separate, opt-in speaker verification path."""

import asyncio
import io
import secrets
import time
import wave
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
import numpy as np

from .relay import PCM


def reply(text, labels):
    phrase = " ".join(text.casefold().strip().rstrip("?.!").split())
    if phrase in ("wie spät ist es", "wie viel uhr ist es", "uhrzeit"):
        now = datetime.now(ZoneInfo("Europe/Berlin"))
        return f"Es ist {now.hour} Uhr {now.minute:02d}."
    if phrase in ("status", "bist du da", "hallo jarvis"):
        return "Ich bin lokal auf B1 erreichbar."
    if phrase in ("was siehst du", "was kannst du sehen", "wer ist da"):
        return (
            "Ich erkenne " + ", ".join(sorted(set(labels))[:4]) + "."
            if labels
            else "Ich habe keine sichere Erkennung."
        )
    return ""


def pcm(data):
    with wave.open(io.BytesIO(data), "rb") as f:
        rate, frames = f.getframerate(), f.getnframes()
        if (
            f.getnchannels() != 1
            or f.getsampwidth() != 2
            or not 8000 <= rate <= 48000
            or not 0 < frames <= rate * 20
        ):
            raise ValueError()
        samples = np.frombuffer(f.readframes(frames), dtype="<i2")
        if len(samples) != frames:
            raise ValueError()
        points = np.arange(0, frames, rate / 16000)
        return np.interp(points, np.arange(frames), samples).astype("<i2").tobytes()


class RoomVoice:
    def __init__(self, stream):
        self.stream = stream
        self.key = secrets.token_hex(16).encode()
        self.pending = asyncio.Queue(12)
        self.paused = 0
        self.reset = True
        self.recording = None
        self.silence = 0
        self.heard = False
        self.identities = getattr(stream.hub.front, "speakers", None)
        self.serial = self.mark = None
        self.processing = False

    def mute(self, duration=1.5):
        self.paused = time.monotonic() + duration
        self.reset = True
        self.recording = None
        while not self.pending.empty():
            self.pending.get_nowait()

    def feed(self, raw):
        if self.processing:
            return
        if self.identities and self.identities.sound.muted():
            self.mute(0.1)
            return
        if self.pending.full():
            self.mute(0.3)
        if time.monotonic() >= self.paused:
            self.pending.put_nowait(raw)

    async def run(self):
        try:
            while True:
                block = await self.pending.get()
                if self.reset:
                    await self.stream.voice("room-reset", self.key)
                    self.reset = False
                if self.recording is None:
                    result = await self.stream.voice("room-wake", self.key + block)
                    if not result.get("awake") or self.reset or time.monotonic() < self.paused:
                        continue
                    if self.identities:
                        self.serial = self.identities.serial
                        self.mark = self.identities.sound.epoch
                    if "identify" not in self.stream.flags:
                        if time.monotonic() < self.stream.hub.next_wake:
                            continue
                        self.stream.hub.next_wake = time.monotonic() + 4
                    self.recording, self.silence, self.heard = [], 0, False
                    await self.stream.notice("Hey Jarvis erkannt. Kurze Frage stellen.")
                    continue
                self.recording.append(block)
                volume = np.abs(np.frombuffer(block, dtype="<i2").astype(np.int32)).mean()
                if volume > 250:
                    self.heard, self.silence = True, 0
                else:
                    self.silence += 1
                if len(self.recording) >= 100 or (self.heard and self.silence >= 12) or self.silence >= 45:
                    samples = b"".join(self.recording)
                    self.recording = None
                    if self.heard:
                        if self.identities and self.mark != self.identities.sound.epoch:
                            self.mute()
                            continue
                        if "identify" in self.stream.flags:
                            from ..speakers.hub import UNAVAILABLE

                            self.processing = True
                            try:
                                text = await self.identities.hear(
                                    self.stream.grant.scope.sid, samples, self.serial, self.stream
                                )
                            except UNAVAILABLE:
                                text = ""
                            finally:
                                self.processing = False
                        else:
                            result = await self.stream.voice("stt", samples)
                            text = reply(result["text"], self.stream.labels())
                        if self.reset:
                            continue
                        await self.stream.notice(text or "Keine freigegebene Frage erkannt.")
                        if text and "answer" in self.stream.flags:
                            await self.stream.say(text[:160])
                    self.mute()
        finally:
            self.mute()
            try:
                async with asyncio.timeout(1):
                    await self.stream.voice("room-drop", self.key, cleanup=True)
            except (ValueError, OSError, aiohttp.ClientError, RuntimeError):
                pass  # The worker also evicts abandoned room keys.


async def playback(stream, wav):
    samples = pcm(wav)
    for i in range(0, len(samples), PCM):
        stream.check()
        stream.mute()
        await stream.backend.send_bytes(samples[i : i + PCM].ljust(PCM, b"\0"))
        await asyncio.sleep(0.08)
