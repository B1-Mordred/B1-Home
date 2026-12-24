"""One fixed public search through the real UI. No external page text in logs."""
import asyncio
import json
import aiohttp
from .common import auth, events, key


async def run():
    async with aiohttp.ClientSession(headers=auth(key("device")),trust_env=False,
                                     timeout=aiohttp.ClientTimeout(total=35)) as http:
        async with http.post("http://web:8787/api/chat",allow_redirects=False,
                             json={"prompt":"/web Polarlicht"}) as response:
            if response.status != 200:
                print("Websuche nicht verfügbar. HTTP",response.status)
                return 1
            count = 0
            routed = False
            async for row in events(response.content):
                if row == b"[DONE]":
                    if routed and count:
                        print("Websuche erfolgreich. Gelesene HTTPS-Quellen",count)
                        return 0
                    break
                msg=json.loads(row)
                routed |= msg.get("route")=="web"
                count+=sum(x["url"].startswith("https://") and bool(x["excerpt"])
                           for x in msg.get("sources", []))
    return 1


if __name__=="__main__":
    raise SystemExit(asyncio.run(run()))
