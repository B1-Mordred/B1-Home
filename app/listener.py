"""Optional explicit ALSA satellite. No microphone is used by the default stack."""
import asyncio
import json
import os

import aiohttp
import numpy as np
from .common import auth, events, key
from .dialogue import spoken

URL = "http://web:8787/api/"
PIPE = asyncio.subprocess.PIPE


async def classic(http, pcm):
    async with http.post(URL+"audio/stt", data=pcm) as r:
        text = (await r.json()).get("text", "")
    if not text:
        return
    async with http.post(URL+"chat", json={"prompt":text}) as r:
        if r.status != 200:
            return
        chunks = []
        async for message in events(r.content):
            if message == b"[DONE]":
                break
            chunks.append(json.loads(message).get("text",""))
    return spoken("".join(chunks))


async def answer(http,pcm,serial=None):
    if serial:
        async with http.post(URL+"voice-command", data=pcm, headers={"X-B1-Voice":serial}) as res:
            if res.status!=200:
                return
            result=(await res.json())["answer"]
    else:
        result=await classic(http,pcm)
    if result:
        async with http.post(URL+"audio/tts", json={"text":result}) as r:
            if r.status != 200:
                return
            player = await asyncio.create_subprocess_exec("aplay","-q","-D",os.environ["B1_AUDIO_OUTPUT"],stdin=PIPE)
            await player.communicate(await r.read())


async def main():
    async with aiohttp.ClientSession(headers=auth(key("device"))) as http:
        while True:
            async with http.post(URL+"audio/acquire") as r:
                if r.status == 403:
                    print("Sprachzugriff gesperrt. Bei Bedarf lokal freigeben und Listener erneut starten.")
                    return
                if r.status == 409:
                    print("Anderes Mikrofon aktiv. Listener beendet.")
                    return
                r.raise_for_status()
                serial=(await r.json()).get("serial")
            proc = await asyncio.create_subprocess_exec("arecord", "-q","-D",os.environ["B1_AUDIO_INPUT"],
                "-t","raw","-f","S16_LE","-r","16000","-c","1",stdout=PIPE)
            buf = bytearray()
            try:
                while True:
                    data = await proc.stdout.readexactly(2560)
                    async with http.post(URL+"audio/wake",data=data) as r:
                        if r.status==403:
                            return
                        r.raise_for_status()
                        if (await r.json())["awake"]:
                            break
                silent = 0
                voiced = False
                for n in range(375):
                    frame = await proc.stdout.readexactly(2560)
                    buf.extend(frame)
                    if np.abs(np.frombuffer(frame, "<i2").astype("float32")).mean() > 320:
                        silent, voiced = 0, True
                    else:
                        silent += 1
                    if silent > (12 if voiced else 70):
                        break
            finally:
                if proc.returncode is None:
                    proc.terminate()
                await proc.communicate()
            if voiced:
                await answer(http, buf, serial)


if __name__ == "__main__":
    asyncio.run(main())
