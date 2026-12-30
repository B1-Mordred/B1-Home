"""Classic room phrases and the separate, opt-in speaker verification path."""

import asyncio
import base64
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


def pcm(data, limit=20):
    with wave.open(io.BytesIO(data), "rb") as f:
        rate, frames = f.getframerate(), f.getnframes()
        if (
            f.getnchannels() != 1
            or f.getsampwidth() != 2
            or not 8000 <= rate <= 48000
            or not 0 < frames <= rate * limit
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
        # A local Whisper wake decision can take longer than the fixed detector.
        self.pending = asyncio.Queue(150)
        self.paused = 0
        self.reset = True
        self.recording = None
        self.silence = 0
        self.heard = False
        self.identities = getattr(stream.hub.front, "speakers", None)
        self.serial = self.mark = None
        self.processing = False
        self.follow = ""
        self.cue = None
        self.channel = "cam/" + stream.grant.device if "identify" in stream.flags else ""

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
            if self.channel:
                self.identities.interrupt(self.channel, raw)
            self.mute(0.1)
            return
        prefs = getattr(self.stream.hub.front, "character", None)
        limit = 150 if prefs and prefs.data["wake"] != "Hey Jarvis" else 12
        if self.pending.qsize() >= limit:
            self.mute(0.3)
        if time.monotonic() >= self.paused:
            self.pending.put_nowait(raw)

    async def acknowledge(self):
        stream = self.stream
        hub = self.identities

        def current():
            stream.check("answer")
            stream.check("talk")
            return (not self.reset and time.monotonic() >= stream.ptt and
                    (not stream.tts or stream.tts.done()) and self.serial == hub.serial)

        self.processing = True
        try:
            signal = await hub.cues.claim(self.key, self.cue, current)
            if signal.get("skip"):
                self.mute(.2)
            elif signal.get("audio"):
                # Reserve this backchannel and discard capture until the echo guard ends.
                wav = base64.b64decode(signal["audio"], validate=True)
                self.mark = hub.sound.epoch
                stream.tts = asyncio.create_task(playback(stream, wav, cue=True))
                await stream.tts
                await asyncio.sleep(.7)
                if current() and self.mark == hub.sound.epoch:
                    self.recording, self.silence = [], 0
                    await stream.notice("Ich höre zu.")
                else:
                    self.mute(.2)
        finally:
            self.processing = False
            self.cue = None

    async def run(self):
        try:
            while True:
                block = await self.pending.get()
                if self.reset:
                    await self.stream.voice("room-reset", self.key)
                    self.reset = False
                if self.recording is None:
                    from ..speakers.acoustics import speaking

                    token = self.identities.dialog.token(self.channel) if self.channel else ""
                    self.follow = token if token and speaking(block) else ""
                    result = (
                        {"awake": True}
                        if self.follow
                        else await self.stream.voice("room-wake", self.key + block)
                    )
                    if not result.get("awake") or self.reset or time.monotonic() < self.paused:
                        continue
                    if self.identities:
                        self.serial = self.identities.serial
                        self.mark = self.identities.sound.epoch
                    if "identify" not in self.stream.flags:
                        if time.monotonic() < self.stream.hub.next_wake:
                            continue
                        self.stream.hub.next_wake = time.monotonic() + 4
                    self.recording, self.silence, self.heard = (
                        ([block] if self.follow else []),
                        0,
                        bool(self.follow),
                    )
                    self.cue = None
                    if (not self.follow and self.identities and {"answer", "talk"} <= self.stream.flags
                            and not token):
                        self.cue = self.identities.cues.offer(self.key).get("cue")
                    notice = "Aktivierungswort erkannt." if self.cue else "Aktivierungswort erkannt. Kurze Frage stellen."
                    await self.stream.notice("Rückfrage gehört." if self.follow else notice)
                    continue
                self.recording.append(block)
                volume = np.abs(np.frombuffer(block, dtype="<i2").astype(np.int32)).mean()
                if volume > 250:
                    self.heard, self.silence = True, 0
                else:
                    self.silence += 1
                if self.cue and not self.heard and self.silence >= 4 and self.pending.empty():
                    await self.acknowledge()
                    continue
                if len(self.recording) >= 100 or (self.heard and self.silence >= 12) or self.silence >= 45:
                    samples = b"".join(self.recording)
                    self.recording = None
                    if self.heard:
                        if self.identities and self.mark != self.identities.sound.epoch:
                            self.mute()
                            continue
                        camera_reply = {}
                        if "identify" in self.stream.flags:
                            from ..speakers.hub import UNAVAILABLE

                            self.processing = True
                            try:
                                text = await self.identities.hear(
                                    self.stream.grant.scope.sid,
                                    samples,
                                    self.serial,
                                    self.stream,
                                    follow=self.follow,
                                    camera_reply=camera_reply,
                                )
                            except UNAVAILABLE:
                                text = ""
                            finally:
                                self.processing = False
                        else:
                            result = await self.stream.voice("stt", samples)
                            text = reply(result["text"], self.stream.labels())
                        if self.reset:
                            camera_reply.clear()
                            continue
                        await self.stream.notice(text or "Keine freigegebene Frage erkannt.")
                        if text and "answer" in self.stream.flags:
                            if self.channel:
                                try:
                                    await self.stream.say(text[:380], reply=True, **camera_reply)
                                except ValueError:
                                    # Revocation or a changed room between notice and playback.
                                    await self.stream.notice("Keine freigegebene Sprachausgabe.")
                            else:
                                await self.stream.say(text[:160])
                        camera_reply.clear()
                    self.mute(0.25 if self.channel else 1.5)
        finally:
            self.mute()
            try:
                async with asyncio.timeout(1):
                    await self.stream.voice("room-drop", self.key, cleanup=True)
            except (ValueError, OSError, aiohttp.ClientError, RuntimeError):
                pass  # The worker also evicts abandoned room keys.


async def playback(stream, wav, *, reply=False, cue=False, guard=None):
    samples = pcm(wav, 45 if reply else 20)
    if reply:
        if guard:
            guard()
        stream.check("identify")
        track = stream.hub.front.speakers.playback("cam/" + stream.grant.device, samples)
    for i in range(0, len(samples), PCM):
        stream.check()
        if reply:
            if guard:
                guard()
            if track.cancelled:
                return False
        elif cue:
            stream.check("answer")
            stream.check("talk")
        else:
            stream.mute()
        await stream.backend.send_bytes(samples[i : i + PCM].ljust(PCM, b"\0"))
        await asyncio.sleep(0.08)
    return not reply or not track.cancelled
