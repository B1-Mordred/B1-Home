"""Authenticated, local-only model management client of the web service."""
import asyncio
import json
import os

import aiohttp

from .common import auth, key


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


async def run():
    from types import SimpleNamespace
    if os.getenv("B1_ENDPOINT_MODE","local")!="local":
        raise SystemExit("Keine lokale Modellverwaltung im externen Modus.")
    async with aiohttp.ClientSession(trust_env=False) as http:
        data=await query(SimpleNamespace(http=http,remote=False,router_headers=auth(key("router-ui"))))
        if not data:
            raise SystemExit("Modellverwaltung nicht bereit.")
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
