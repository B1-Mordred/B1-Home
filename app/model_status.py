"""Authenticated, local-only model management client of the web service."""
import asyncio
import json
import os

import aiohttp

from .common import auth, key


async def query(front, step=False):
    from .web import ROUTER
    if front.remote:
        return {}
    async with front.http.request("POST" if step else "GET",
            ROUTER.removesuffix("/v1")+"/internal/models", headers=front.router_headers,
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


if __name__=="__main__":
    asyncio.run(run())
