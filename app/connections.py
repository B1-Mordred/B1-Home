"""Opt-in outbound adapter. Only a fixed mail account and named lights or switches."""
import asyncio
import hashlib
import imaplib
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from . import personal
from .common import errors

SOCKET="/connect/service.sock"
HOST=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9.-]{1,200}")


def profile(raw):
    config=json.loads(raw)
    if set(config)-{"project","mail","home"} or not ("home" in config or "mail" in config):
        raise ValueError()
    personal.clean(config["project"],48)
    if "mail" in config:
        m=config["mail"]
        if set(m)!={"account","imap","smtp","password","recipients"}:
            raise ValueError()
        personal.address(m["account"])
        personal.clean(m["password"],500)
        if not isinstance(m["recipients"],list) or len(m["recipients"])>50:
            raise ValueError()
        for recipient in m["recipients"]:
            personal.address(recipient)
        if not all(HOST.fullmatch(m[k]) for k in ("imap","smtp")):
            raise ValueError()
    if "home" in config:
        h=config["home"]
        u=urlsplit(h["url"])
        if (set(h)!={"url","token","entities"} or u.scheme!="https" or not HOST.fullmatch(u.hostname or "") or
                u.username is not None or u.password is not None or u.path or u.fragment or u.query or
                u.port not in (443,8123,None) or not isinstance(h["entities"],list) or
                not 1<=len(h["entities"])<=30 or
                not all(re.fullmatch(r"(?:light|switch)\.[a-z0-9_]{1,64}",s) for s in h["entities"])):
            raise ValueError()
        personal.clean(h["token"],4096)
    return config


def receive(m):
    with imaplib.IMAP4_SSL(m["imap"],993,ssl_context=ssl.create_default_context(),timeout=12) as client:
        client.login(m["account"],m["password"])
        status,count=client.select("INBOX",readonly=True)
        if status!="OK":
            raise ValueError()
        messages=[]
        for n in range(int(count[0]),max(0,int(count[0])-5),-1):
            status,reply=client.fetch(str(n),"(BODY.PEEK[]<0.1048577>)")
            if status!="OK":
                continue
            for part in reply:
                if isinstance(part,tuple):
                    try:
                        messages.append(personal.mail(part[1]))
                    except (ValueError,TypeError,LookupError,RecursionError):
                        pass
        return messages


def deliver(m,draft):
    if draft["contact"] not in m["recipients"]:
        raise ValueError()
    raw=personal.eml(draft,m["account"])
    with smtplib.SMTP_SSL(m["smtp"],465,timeout=12,context=ssl.create_default_context()) as client:
        client.login(m["account"],m["password"])
        client.sendmail(m["account"],[draft["contact"]],raw)


async def light(h,entity,state):
    if entity not in h["entities"] or state not in ("on","off","read"):
        raise ValueError()
    url=h["url"]+"/api/"
    async with aiohttp.ClientSession(trust_env=False,cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=10),headers={"Authorization":"Bearer "+h["token"]}) as client:
        async def read():
            async with client.get(url+"states/"+entity,allow_redirects=False) as res:
                if res.status!=200 or (res.content_length or 0)>100000:
                    raise ValueError()
                data=await res.json()
                if data["entity_id"]!=entity or data["state"] not in ("on","off"):
                    raise ValueError()
                return data["state"]
        before=await read()
        if state!="read" and state!=before:
            path="services/"+entity.split(".")[0]+"/turn_"+state
            async with client.post(url+path,json={"entity_id":entity},allow_redirects=False) as res:
                if res.status!=200:
                    raise ValueError()
            await asyncio.sleep(.5)
            if await read()!=state:
                raise ValueError()
        return dict(text=entity+" · "+(before if state=="read" else state),before=before)


def service(cfg):
    lock=asyncio.Lock()
    async def perform(req):
        data=await req.json()
        if data.get("project")!=cfg["project"]:
            raise web.HTTPForbidden()
        action=data["action"]
        async with lock:
            if action=="options":
                m=cfg.get("mail",{})
                return web.json_response({"account":m.get("account",""),"recipients":m.get("recipients",[]),
                                          "entities":cfg.get("home",{}).get("entities",[])})
            if action=="fetch":
                return web.json_response({"items":await asyncio.to_thread(receive,cfg["mail"])})
            if action=="deliver":
                await asyncio.to_thread(deliver,cfg["mail"],data["draft"])
                return web.json_response({"text":"SMTP hat die Nachricht angenommen."})
            if action=="light":
                return web.json_response(await light(cfg["home"],data["entity"],data["state"]))
            raise ValueError()
    app=web.Application(client_max_size=128000,middlewares=[errors])
    app.router.add_post("/operate",perform)
    return app


async def call(p,action,**args):
    if os.getenv("B1_CONNECT_ENABLED")!="true":
        raise ValueError()
    async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=SOCKET),trust_env=False,
           timeout=aiohttp.ClientTimeout(total=65)) as client:
        async with client.post("http://local/operate",json=dict(args,project=p,action=action),
                               allow_redirects=False) as res:
            if res.status!=200:
                raise ValueError()
            return await res.json()


if __name__=="__main__":
    os.umask(0o077)
    raw=Path("/run/b1/connect.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=os.environ["B1_CONNECT_HASH"]:
        raise SystemExit("Profil geändert. Erneut freigeben.")
    web.run_app(service(profile(raw)),path=SOCKET,access_log=None)
