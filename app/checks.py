"""Live acceptance and timing. Persist only counters, durations and pass/fail."""
import asyncio
import io
import json
import os
from pathlib import Path
import secrets
import sys
import time
import wave
from difflib import SequenceMatcher

import aiohttp
from .common import auth, events, key
from .web import HERMES, ROUTER, STATUS_CACHE_SECONDS, VOICE

UI = "http://web:8787/api/"


async def run(quick=False):
    results = {}
    async with aiohttp.ClientSession(headers=auth(key("probe")), timeout=aiohttp.ClientTimeout(total=380)) as http:
        async def audio(path, body):
            # No real microphone, playback or changes to a listener's wake state.
            async with http.post(VOICE + "/" + path, headers=auth(key("voice")), data=body,
                                 allow_redirects=False) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status} bei {path}")
                return await r.read()

        async def chat(probe, mode):
            start = time.monotonic()
            async with http.post(UI + "chat", json={"probe":probe}, allow_redirects=False) as res:
                if res.status != 200:
                    raise RuntimeError(f"HTTP {res.status}")
                first = None
                length = 0
                done = routed = False
                async for raw in events(res.content):
                    if raw == b"[DONE]":
                        done = True
                        break
                    data = json.loads(raw)
                    if "error" in data:
                        raise ValueError()
                    if data.get("route") == mode:
                        routed = True
                    if data.get("text"):
                        first = first or time.monotonic()
                        length += len(data["text"])
                if not done or not routed or not length:
                    raise ValueError()
                return {"ttft_s":round(first-start,3),"duration_s":round(time.monotonic()-start,3),
                        "characters":length}

        async def devices():
            async with http.get(UI + "status", allow_redirects=False, timeout=15) as res:
                if res.status != 200:
                    raise RuntimeError(f"HTTP {res.status} beim Dienststatus")
                state = await res.json()
            if state["remote"] is not False:
                raise RuntimeError("Live-Test nur lokal zulässig")
            ready = {k: state[k] for k in ("fast", "quality", "hermes", "voice")}
            if any(type(value) is not bool for value in ready.values()):
                raise ValueError("Ungültiger Dienststatus")
            return ready

        async def speech():
            phrase = "Heute ist ein guter Tag für eine kurze Pause."
            began = time.monotonic()
            wav = await audio("tts", phrase.encode())
            latency = time.monotonic()-began
            import audioop
            with wave.open(io.BytesIO(wav)) as src:
                raw,_ = audioop.ratecv(src.readframes(src.getnframes()),2,1,src.getframerate(),16000,None)
            room = secrets.token_hex(16).encode()
            await audio("room-reset", room)
            try:
                wake = json.loads(await audio("room-wake", room+bytes(2560*10)))
                if wake.get("awake") is not False:
                    raise ValueError("Wake")
                text = json.loads(await audio("stt", raw))["text"]
            finally:
                await audio("room-drop", room)
            from .speakers.model import MODEL
            if json.loads(await audio("speaker-ready", b""))["model"] != MODEL:
                raise ValueError("Sprechermodelle")
            match = SequenceMatcher(None, phrase.casefold(), text.casefold()).ratio()
            if match < .55:
                raise ValueError("STT")
            return {"tts_s":round(latency,3),"similarity":round(match,2),"silent_wake":False}

        async def tool():
            async with http.get(HERMES+"/v1/toolsets",headers=auth(key("hermes"))) as r:
                if r.status != 200:
                    raise RuntimeError("Hermes-Werkzeuge nicht lesbar")
                record = await r.json()
            rows = record.get("toolsets", record.get("data", [])) if isinstance(record,dict) else record
            if any(row.get("enabled") and {"terminal","execute_code","write_file","web_search"}
                   .intersection(row.get("tools", [])) for row in rows):
                raise ValueError("Unerwartete Werkzeuge aktiv")
            return True

        async def analysis():
            async def tool_count():
                async with http.get(ROUTER[:-3]+"/health",headers=auth(key("router-agent"))) as r:
                    policy = await r.json()
                    print("Hermes-Werkzeuge",policy.get("offered",[]),flush=True)
                    return policy["tool_returns"]
            before = await tool_count()
            times = await chat("analysis", "analysis")
            if await tool_count() <= before:
                raise RuntimeError("Kein B1-Status am Router")
            return times

        async def speed():
            start = time.monotonic()
            payload = {"model":os.getenv("B1_AGENT_MODEL","chat-quality"), "max_tokens":128,
                       "messages":[{"role":"user","content":"Erkläre in vier Sätzen das Prinzip von Docker."}]}
            async with http.post(ROUTER+"/chat/completions",json=payload,headers=auth(key("router-agent"))) as r:
                if r.status != 200:
                    raise RuntimeError("Strata")
                data = await r.json()
            tokens = int(data.get("usage",{}).get("completion_tokens",0))
            if tokens <= 0:
                raise ValueError("Keine Tokenzahlen")
            return {"tokens":tokens,"tokens_per_s_including_prefill":round(tokens/(time.monotonic()-start),2)}

        async def refusal():
            async with http.post(UI+"chat",json={"probe":"blocked"},allow_redirects=False) as r:
                if r.status != 403:
                    raise ValueError()
            return True

        async def test(label, fn):
            try:
                value = await fn()
                results[label] = value
                print(label, value,flush=True)
            except Exception as exc:
                results[label] = False
                print(label,"FEHLER",type(exc).__name__, str(exc) if type(exc) is RuntimeError else "",flush=True)

        status = await devices()
        if not all(status.values()):
            # A startup miss can outlive the container health check in the Web cache.
            # Refresh the entire snapshot once, before any action is sent.
            await asyncio.sleep(STATUS_CACHE_SECONDS + 0.1)
            status = await devices()
        print("Dienste", status)
        results.update(status)
        await test("chat",lambda:chat("fast", "fast"))
        await test("blocked",refusal)
        if not quick:
            await test("chat_warm",lambda:chat("warm", "fast"))
            if status["voice"]:
                await test("speech",speech)
            if status["hermes"]:
                await test("tool_policy",tool)
            if status["quality"]:
                await test("strata",speed)
            if status["hermes"] and status["quality"]:
                if os.getenv("B1_ANALYSIS_CONTEXT") == "32768":
                    print("32K · reine Textanalyse. Kein Hermes-Werkzeugtest in diesem Profil.", flush=True)
                    await test("analysis_text",lambda:chat("analysis_text","analysis"))
                else:
                    await test("analysis",analysis)
        directory = Path("/reports")
        (directory / f"check-{time.time_ns()}.json").write_text(json.dumps(results,indent=2))
        return 0 if all(results.values()) else 2


if __name__ == "__main__":
    sys.exit(asyncio.run(run("quick" in sys.argv)))
