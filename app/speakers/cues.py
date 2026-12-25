"""One optional, locally synthesized acknowledgement per fresh wake, before recording."""
import base64
import secrets
import time
import wave

from aiohttp import ClientError

from .. import character
from ..cameras.speech import pcm


class Cues:
    def __init__(self, hub):
        self.hub = hub
        self.reset()

    def reset(self):
        self.pending = {}
        self.cache = {}
        self.last = ""
        self.working = False

    def available(self):
        h = self.hub
        return not (h.busy or h.enrollment or h.sound.muted() or h.front.remote
                    or h.front.desk and h.front.desk.policy.stopped)

    def offer(self, key):
        """Only after a wake hit. No text or arbitrary speech endpoint exposed to a satellite."""
        if not self.available() or self.working:
            return {}
        data = self.hub.front.character.data
        if not data["profiles"][data["active"]]["cues"]:
            return {}
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v[1] > now}
        ticket = secrets.token_urlsafe(16)
        self.pending[key] = (ticket, now + 2, self.hub.serial, self.hub.sound.epoch)
        return {"cue": ticket}

    async def render(self, phrase):
        from ..web import VOICE

        front = self.hub.front
        async with front.http.post(VOICE + "/tts", data=phrase.encode(), headers=front.voice_headers,
                                   allow_redirects=False, timeout=3) as response:
            if response.status != 200:
                raise ValueError()
            wav = await response.read()
        if len(wav) > 400000:
            raise ValueError()
        samples = pcm(wav, 4)
        return wav, len(samples) / 32000

    async def claim(self, key, ticket, current):
        """The client saw a pause. Claim at most one speaker across simultaneous hits."""
        entry = self.pending.get(key)
        if not entry or ticket != entry[0] or self.working:
            return {"skip": True}
        del self.pending[key]
        h = self.hub
        data = h.front.character.data

        def valid():
            return (data is h.front.character.data and entry[2:] == (h.serial, h.sound.epoch)
                    and self.available() and current())

        if time.monotonic() > entry[1] or not valid():
            return {"skip": True}
        phrase = character.choose_cue(data, self.last)
        if not phrase:
            return {}
        self.working = ticket
        try:
            if phrase not in self.cache:
                try:
                    rendered = await self.render(phrase)
                except (ClientError, OSError, ValueError, EOFError, wave.Error):
                    return {} if valid() else {"skip": True}
                if not valid():
                    return {"skip": True}
                self.cache[phrase] = rendered
            wav, duration = self.cache[phrase]
            self.pending.clear()
            self.last = phrase
            # This is deliberately not interruptible playback and never opens a dialogue window.
            h.sound.output(duration)
            return {"audio": base64.b64encode(wav).decode("ascii")}
        finally:
            if self.working == ticket:
                self.working = False
