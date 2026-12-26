"""Optional explicit ALSA satellite. No microphone is used by the default stack."""

import asyncio
import base64
import json
import os

import aiohttp
import numpy as np
from .common import auth, events, key
from .dialogue import spoken
from .shutdown import until_signal

URL = "http://web:8787/api/"
PIPE = asyncio.subprocess.PIPE


async def classic(http, pcm):
    async with http.post(URL + "audio/stt", data=pcm) as r:
        result = await r.json()
        if result.get("retry"):
            return result["retry"]
        text = result.get("text", "")
    if not text:
        return
    async with http.post(URL + "chat", json={"prompt": text}) as r:
        if r.status != 200:
            return
        chunks = []
        async for message in events(r.content):
            if message == b"[DONE]":
                return spoken("".join(chunks))
            packet = json.loads(message)
            if "error" in packet:
                return
            chunks.append(packet.get("text", ""))


async def recorder():
    return await asyncio.create_subprocess_exec(
        "arecord",
        "-q",
        "-D",
        os.environ["B1_AUDIO_INPUT"],
        "-t",
        "raw",
        "-f",
        "S16_LE",
        "-r",
        "16000",
        "-c",
        "1",
        stdout=PIPE,
    )


async def close_process(proc, playing=None):
    if proc.returncode is None:
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
    try:
        async with asyncio.timeout(2):
            if playing is None:
                await proc.communicate()
            else:
                # Cancellation of communicate() does not terminate aplay.
                await asyncio.gather(playing, return_exceptions=True)
                await proc.wait()
    except (TimeoutError, asyncio.CancelledError) as exc:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise


async def output(http, wav, serial, track):
    """Use a separate capture stream during playback, for interruption only."""
    player = await asyncio.create_subprocess_exec(
        "aplay", "-q", "-D", os.environ["B1_AUDIO_OUTPUT"], stdin=PIPE
    )
    playing = asyncio.create_task(player.communicate(wav))
    proc = None
    try:
        if serial and track:
            proc = await recorder()
            while not playing.done():
                try:
                    raw = await asyncio.wait_for(proc.stdout.readexactly(2560), 0.8)
                except (asyncio.IncompleteReadError, TimeoutError):
                    # Some ALSA devices do not support simultaneous capture and playback.
                    async with http.post(
                        URL + "audio/lease", headers={"X-B1-Voice": serial}, timeout=2
                    ) as r:
                        if r.status != 200:
                            return
                    await asyncio.sleep(0.2)
                    continue
                async with http.post(
                    URL + "audio/wake", data=raw, headers={"X-B1-Voice": serial}, timeout=2
                ) as r:
                    if r.status != 200 or (await r.json()).get("cut") == track:
                        return
        await playing
    finally:
        try:
            await close_process(player, playing)
        finally:
            if proc:
                await close_process(proc)


async def answer(http, pcm, serial=None, follow=""):
    headers = {}
    if serial:
        headers = {"X-B1-Voice": serial}
        async with http.post(
            URL + "voice-command", data=pcm, headers={**headers, "X-B1-Follow": follow}
        ) as res:
            if res.status != 200:
                return
            result = (await res.json())["answer"]
    else:
        result = await classic(http, pcm)
    if result:
        async with http.post(URL + "audio/tts", json={"text": result}, headers=headers) as r:
            if r.status != 200:
                return
            await output(http, await r.read(), serial, r.headers.get("X-B1-Playback"))


async def listen(http):
    async with http.post(URL + "audio/acquire") as r:
        if r.status in (403, 409):
            return False
        r.raise_for_status()
        serial = (await r.json()).get("serial")
    proc = await recorder()
    buf = bytearray()
    headers = {"X-B1-Voice": serial} if serial else {}
    try:
        while True:
            data = await asyncio.wait_for(proc.stdout.readexactly(2560), 3)
            async with http.post(URL + "audio/wake", data=data, headers=headers, timeout=20) as r:
                if r.status == 403:
                    return False
                r.raise_for_status()
                result = await r.json()
                if result["awake"]:
                    break
        follow = result.get("follow", "")
        if follow:
            buf.extend(data)
        silent = 0
        voiced = bool(follow)
        cue = result.get("cue") if not follow else None
        for n in range(375 - int(bool(follow))):
            if serial and n % 8 == 0:
                async with http.post(URL + "audio/lease", headers=headers, timeout=2) as r:
                    if r.status != 200:
                        return False
            frame = await asyncio.wait_for(proc.stdout.readexactly(2560), 3)
            buf.extend(frame)
            if np.abs(np.frombuffer(frame, "<i2").astype("float32")).mean() > 320:
                silent, voiced = 0, True
            else:
                silent += 1
            if cue and not voiced and silent == 4:
                # Close arecord, including its pipe buffer, before the loudspeaker starts.
                await close_process(proc)
                proc = None
                async with http.post(URL + "audio/cue", json={"cue": cue}, headers=headers, timeout=5) as r:
                    if r.status != 200:
                        return False
                    signal = await r.json()
                if signal.get("skip"):
                    return True
                if signal.get("audio"):
                    await output(http, base64.b64decode(signal["audio"], validate=True), None, None)
                    await asyncio.sleep(.7)
                proc = await recorder()
                buf.clear()
                silent, cue = 0, None
            if silent > (12 if voiced else 70):
                break
    finally:
        if proc:
            await close_process(proc)
    if voiced:
        await answer(http, buf, serial, follow)
    return True


async def main():
    station = os.getenv("B1_STATION_LISTENER") == "1"
    headers = {
        **auth(key("device")),
        "X-B1-Audio": os.getenv("B1_AUDIO_BIND", ""),
        "X-B1-Station": "1" if station else "0",
    }
    async with aiohttp.ClientSession(headers=headers, trust_env=False) as http:
        while True:
            try:
                if await listen(http):
                    continue
            except (aiohttp.ClientError, OSError, asyncio.IncompleteReadError, ValueError):
                if not station:
                    raise
            if not station:
                print("Mikrofon belegt oder gesperrt. Freigabe prüfen und Listener neu starten.")
                return
            # For a persistent listener the device stays closed until a local station grant exists.
            await asyncio.sleep(4)


if __name__ == "__main__":
    asyncio.run(until_signal(main()))
