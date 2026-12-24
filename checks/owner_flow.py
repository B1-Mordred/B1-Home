"""Disposable CI stack. Trigger the actual web worker and check reuse after a restart."""
import asyncio
import json
import sys
import aiohttp

from app.common import events, key
from app import skills


async def run(restart):
    base="http://127.0.0.1:8787"
    connector=aiohttp.UnixConnector(path="/socket/b1.sock")
    async with aiohttp.ClientSession(base_url=base,headers={"Origin":base},connector=connector,
            cookie_jar=aiohttp.CookieJar(unsafe=True),trust_env=False) as client:
        async def submit(endpoint,**data):
            async with client.post("/api/"+endpoint,json=data,allow_redirects=False) as res:
                res.raise_for_status()
                if endpoint=="chat":
                    records=[json.loads(s) async for s in events(res.content) if s!=b"[DONE]"]
                    return next(r["memory"] for r in records if "memory" in r)
                return await res.json()

        async def inspect():
            async with client.get("/api/knowledge") as res:
                res.raise_for_status()
                return await res.json()

        async def until(version):
            for _ in range(50):
                state=await inspect()
                if state["skills"] and state["skills"][0]["active"]==version and state["indexed"]>0:
                    return state["skills"][0]
                await asyncio.sleep(1)
            raise RuntimeError("Missing version or E5 index")

        await submit("login",code=key("login"))
        await submit("knowledge",action="settings",project="CI-Beispiel",private=False,voiceMemory=False)
        task={"prompt":"Prüfe den Einrichtungsstatus von Docker im Projekt Orion.","mode":"analysis"}
        if not restart:
            response=await submit("chat",**task)
            first=await until(1)
            plan=first["versions"][0]["plan"]
            correction=next(word for k,word in [
                ("table","Als Tabelle"),("example","Mit Beispiel"),("list","Nummerierte Liste"),
                ("brief","Kürzer"),("detail","Ausführlicher"),("units","Einheiten"),("fallback","Rollback")
            ] if skills.STEPS[k] not in plan)
            await submit("knowledge",action="feedback",job=response["job"],rating=-1,correction=correction)
            await until(2)
            print("Owner CI: automatic creation and correction in idle worker OK")
        else:
            assert (await inspect())["skills"][0]["active"]==2
            reply=await submit("chat",**task)
            assert reply["used"].endswith("v2")
            await submit("knowledge",action="feedback",job=reply["job"],rating=-1,correction="")
            assert (await inspect())["skills"][0]["active"]==1
            erase=await submit("knowledge",action="wipe")
            await submit("knowledge",action="confirm",token=erase["token"])
            assert not (await inspect())["items"] and not (await inspect())["skills"]
            print("Owner CI: restart, application, rollback and project erasure OK")
        await submit("logout")


if __name__=="__main__":
    asyncio.run(run(sys.argv[1]=="restart"))
