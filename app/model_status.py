"""Authenticated, local-only model management client of the web service."""
import asyncio
import json
import os
from pathlib import Path
import time

import aiohttp

from .common import auth, key
from . import model_profile


MODELS = {"fast":model_profile.cpu_label(), "gpu":"Qwen4", "vision":"Qwen3-VL", "embeddings":"E5",
          "whisper":"Whisper", "wake":"openWakeWord", "piper":"Piper",
          "voices":"Piper Emotional", "nano":"Cohere Nano", "2b":"Cohere 2B",
          "cohere":"Cohere-Dienst", "pool":"Zusatzmodelle"}


def supply(path):
    """Only fixed identifiers and a timestamp may cross the progress boundary."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2048:
            return {}
        raw = json.loads(path.read_bytes())
        check, rows = raw["checked"], raw["models"]
        if (type(check) is not int or not 0 < check <= time.time()+60
                or raw["access"] not in ("allowed", "local", "offline")
                or not isinstance(rows, dict) or not rows.keys() <= MODELS.keys()
                or any(v not in ("missing","invalid","failed","ready","unavailable") for v in rows.values())):
            return {}
        return {"checked":check, "access":raw["access"],
                "models":{MODELS[k]:v for k,v in rows.items()}}
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        return {}


async def query(front, step=False, *, short_due=False):
    from .web import ROUTER
    if front.remote:
        return {}
    headers=front.router_headers
    if step and short_due:
        headers={**headers,"X-B1-Short-Check":"due"}
    async with front.http.request("POST" if step else "GET",
            ROUTER.removesuffix("/v1")+"/internal/models", headers=headers,
            allow_redirects=False,timeout=55 if step else 2) as res:
        if res.status != 200:
            return {}
        return await res.json()


async def admit_agent(front):
    """Recheck the automatic route without sending any conversation data."""
    from .web import ROUTER
    if front.remote:
        return False
    start=time.monotonic()
    try:
        async with front.http.post(ROUTER.removesuffix("/v1")+"/internal/agent-admission",
                                   headers=front.router_headers,allow_redirects=False,timeout=2) as res:
            return res.status==204 and time.monotonic()-start<2
    except (aiohttp.ClientError,TimeoutError,OSError):
        return False


async def run():
    from types import SimpleNamespace
    if os.getenv("B1_ENDPOINT_MODE","local")!="local":
        raise SystemExit("Keine lokale Modellverwaltung im externen Modus.")
    async with aiohttp.ClientSession(trust_env=False) as http:
        data=await query(SimpleNamespace(http=http,remote=False,router_headers=auth(key("router-ui"))))
        if not data:
            raise SystemExit("Modellverwaltung nicht bereit.")
        data["supply"]=supply(Path("/progress/models.json"))
        print(json.dumps(data,ensure_ascii=False,indent=2))


async def restart(front):
    from .web import ROUTER
    if front.remote:
        raise ValueError()
    async with front.http.post(ROUTER.removesuffix("/v1")+"/internal/retest",
            headers=front.router_headers,allow_redirects=False,timeout=3) as res:
        if res.status!=200 or (await res.json()).get("queued") is not True:
            raise ValueError()


async def speech(front):
    from .web import VOICE
    try:
        async with front.http.get(VOICE+"/health",headers=front.voice_headers,
                                  allow_redirects=False,timeout=1) as res:
            if res.status==200:
                return (await res.json()).get("asr",{})
    except (aiohttp.ClientError,OSError,TimeoutError,ValueError,TypeError,AttributeError):
        pass
    return {}


if __name__=="__main__":
    asyncio.run(run())
