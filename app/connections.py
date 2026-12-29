"""Opt-in outbound adapter. Fixed mail account, approved CalDAV collection and individual devices."""
import asyncio
import hashlib
import imaplib
import json
import os
from pathlib import Path
import re
import secrets
import time
import smtplib
import ssl
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from . import personal, caldav, mailbox12
from .common import errors

SOCKET="/connect/service.sock"
HOST=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9.-]{1,200}")


def profile(raw):
    config=json.loads(raw)
    if set(config)-{"project","mail","home","calendar"} or not ({"home","mail","calendar"}&set(config)):
        raise ValueError()
    personal.clean(config["project"],48)
    if "calendar" in config:
        caldav.validate(config["calendar"])
    if "mail" in config:
        m=config["mail"]
        folders=m.get("folders",["INBOX"])
        if (set(m)-{"folders"}!={"account","imap","smtp","password","recipients"} or
                not isinstance(folders,list) or not 1<=len(folders)<=30 or len(set(folders))!=len(folders) or
                not all(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_. /&-]{0,99}",name) for name in folders)):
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
                not all(re.fullmatch(r"(?:light|switch|input_boolean|fan|sensor|binary_sensor)\.[a-z0-9_]{1,64}",s) for s in h["entities"])):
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


def validate_control(entity,state,level=None):
    domain=entity.partition(".")[0]
    if state=="read" and level is None:
        return
    if domain in ("light","switch","input_boolean","fan") and state in ("on","off") and level is None:
        return
    if state=="level" and domain in ("light","fan"):
        personal.integer(level,1,100)
        return
    raise ValueError("Aktion für dieses Gerät gesperrt")


def reading(entity,data):
    if data["entity_id"]!=entity:
        raise ValueError()
    state=personal.clean(data["state"],100)
    domain=entity.partition(".")[0]
    attrs=data.get("attributes",{})
    value=None
    unit=""
    if domain=="sensor":
        unit=personal.clean(attrs.get("unit_of_measurement") or "",24,True)
    elif state not in ("on","off","unknown","unavailable"):
        raise ValueError()
    elif state=="on":
        if domain=="light" and attrs.get("brightness") is not None:
            value=round(personal.integer(attrs["brightness"],0,255)*100/255)
        if domain=="fan" and attrs.get("percentage") is not None:
            value=personal.integer(attrs["percentage"],0,100)
    label=state+(" "+unit if unit else "")+(f" · {value} %" if value is not None else "")
    return dict(text=entity+" · "+label,state=state,level=value)


def controls(h):
    """Address of the configured logical endpoint, never the Home Assistant access token."""
    return [dict(id=entity, binding=hashlib.sha256((h["url"]+"\0"+entity).encode()).hexdigest())
            for entity in h.get("entities",[]) if entity.partition(".")[0] in ("light","fan","switch","input_boolean")]


async def light(h,entity,state,level=None,*,before=None):
    if entity not in h["entities"]:
        raise ValueError()
    validate_control(entity,state,level)
    url=h["url"]+"/api/"
    domain=entity.partition(".")[0]
    async with aiohttp.ClientSession(trust_env=False,cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=10),headers={"Authorization":"Bearer "+h["token"]}) as client:
        async def read():
            async with client.get(url+"states/"+entity,allow_redirects=False) as res:
                if res.status!=200:
                    raise ValueError()
                return reading(entity,json.loads(await caldav.limited(res,100000)))
        if before is None:
            before=await read()
        if state=="read" or state==before["state"]:
            return before
        if before["state"] not in ("on","off"):
            raise ValueError()
        payload=dict(entity_id=entity)
        if state=="level":
            if domain=="light":
                operation="turn_on"
                payload["brightness_pct"]=level
            else:
                operation="set_percentage"
                payload["percentage"]=level
        else:
            operation="turn_"+state
        async with client.post(url+"services/"+domain+"/"+operation,json=payload,allow_redirects=False) as res:
            if res.status!=200:
                raise ValueError()
        # A delayed sensor response must never cause a duplicate write.
        for delay in (.4,.8,1.2):
            await asyncio.sleep(delay)
            current=await read()
            if state=="level":
                if current["state"]=="on" and current["level"] is not None and abs(current["level"]-level)<=1:
                    return current
            elif current["state"]==state:
                return current
        raise ValueError("Gerätezustand manuell prüfen")


async def snapshot(h):
    gate=asyncio.Semaphore(6)
    async def one(entity):
        async with gate:
            try:
                return (await light(h,entity,"read"))["text"]
            except (ValueError,TypeError,KeyError,aiohttp.ClientError,OSError):
                return entity+" · keine Antwort"
    return {"text":"\n".join(await asyncio.gather(*(one(e) for e in h["entities"])))}


def service(cfg):
    lock=asyncio.Lock()
    pending={}
    async def perform(req):
        data=await req.json()
        if data.get("project")!=cfg["project"]:
            raise web.HTTPForbidden()
        action=data["action"]
        if action=="controls":
            return web.json_response(controls(cfg.get("home",{})))
        if action=="light" and data.get("state")!="read" and lock.locked():
            raise ValueError()
        async with lock:
            if action=="options":
                m=cfg.get("mail",{})
                c=cfg.get("calendar")
                return web.json_response({"account":m.get("account",""),"recipients":m.get("recipients",[]),
                                          "folders":{f:mailbox12.origin(m,f) for f in m.get("folders",["INBOX"])} if m else {},
                                          "calendar":dict(url=c["url"],key=caldav.account(c)) if c else None,
                                          "entities":cfg.get("home",{}).get("entities",[])})
            if action in ("davScan","davPut","davGet","davDelete"):
                return web.json_response(await caldav.request(cfg["calendar"],action,data))
            if action=="archive":
                return web.json_response(await asyncio.to_thread(mailbox12.page,cfg["mail"],data["folder"],
                    data["validity"],data["position"],data["limit"]))
            if action=="homeStatus":
                return web.json_response(await snapshot(cfg["home"]))
            if action=="fetch":
                return web.json_response({"items":await asyncio.to_thread(receive,cfg["mail"])})
            if action=="deliver":
                await asyncio.to_thread(deliver,cfg["mail"],data["draft"])
                return web.json_response({"text":"SMTP hat die Nachricht angenommen."})
            if action in ("light","prepareLight"):
                h=cfg["home"]
                entity,state,level=data["entity"],data["state"],data.get("level")
                if state=="read" and action=="light":
                    return web.json_response(await light(h,entity,state,level))
                validate_control(entity,state,level)
                if dict(id=entity,binding=data["binding"]) not in controls(h):
                    raise ValueError()
                # A status read may take seconds. Require the web process to recheck the original grant.
                for k,entry in list(pending.items()):
                    if entry[0]<=time.monotonic():
                        pending.pop(k)
                identity=(entity,state,level,data["binding"])
                if action=="prepareLight":
                    if len(pending)>=16:
                        raise ValueError()
                    before=await light(h,entity,"read")
                    ticket=secrets.token_urlsafe(24)
                    pending[ticket]=(time.monotonic()+4,identity,before)
                    return web.json_response({"ticket":ticket})
                until,target,before=pending.pop(data["ticket"])
                if until<=time.monotonic() or target!=identity:
                    raise ValueError()
                return web.json_response(await light(h,entity,state,level,before=before))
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
