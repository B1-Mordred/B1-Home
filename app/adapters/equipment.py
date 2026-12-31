"""Local, browser-authorized access to a closed list of announced equipment."""
import asyncio
import secrets
import time
from pathlib import Path

import aiohttp

from .. import authority
from ..nodes import catalog as c, rpc
from . import printers, receiver
from .protocol import strict_json

TARGETS = Path("/adapter-targets/equipment.json")
DRIVERS = {**dict.fromkeys(printers.IPP_PATHS, "printer"), "creality":"print3d", "moonraker":"print3d",
           "avr":"media", "avr-audio":"audio"}
RECEIVERS = {"avr","avr-audio"}


def advertised(kind, info, model):
    if kind == "_ipp._tcp.local." and info.port == 631:
        rp = info.properties.get(b"rp", b"ipp/print")
        if isinstance(rp,bytes):
            return next((d for d,path in printers.IPP_PATHS.items()
                         if rp in (path.encode(),path[1:].encode())), None)
    if kind == "_moonraker._tcp.local." and info.port == 7125:
        return "moonraker"
    if kind == "_raop._tcp.local.":
        model_hint = info.properties.get(b"am",b"")
        if isinstance(model_hint, bytes) and receiver.eligible(info.name+" "+model_hint[:128].decode("ascii","ignore")):
            return "avr-audio"
    if model and model.startswith("Creality K"):
        return "creality"


def project(items, found, active):
    bound = {}
    if active:
        for item in items:
            key = item["id"]
            candidates = found.get(key, [])
            if len({r["ip"] for r in candidates}) != 1:
                continue
            row = min(candidates, key=lambda x:list(DRIVERS).index(x["driver"]))
            if DRIVERS[row["driver"]] == item["kind"]:
                item.update(driver=row["driver"], route=c.digest([key,row]))
                bound[key] = row
    found.clear()
    found.update(bound)


def target(path, key, route):
    if not path.is_file() or path.is_symlink():
        raise ValueError()
    with path.open("rb") as f:
        raw = f.read(32769)
    if len(raw)>32768:
        raise ValueError()
    data = strict_json(raw)
    if type(data["at"]) not in (int,float) or not 0 <= time.monotonic()-data["at"] <= 48:
        raise ValueError()
    rows = data["targets"]
    if not isinstance(rows,dict) or len(rows)>64:
        raise ValueError()
    row = c.fields(rows[c.token(key,64)],("ip","driver"))
    if (row["driver"] not in DRIVERS or c.address(row["ip"])!=row["ip"]
            or c.token(route,64)!=c.digest([key,row])):
        raise ValueError()
    return row


async def reject_redirect(*args):
    raise ValueError()


def session():
    trace = aiohttp.TraceConfig()
    # ws_connect, unlike a normal GET, follows redirects by default.
    trace.on_request_redirect.append(reject_redirect)
    return aiohttp.ClientSession(trace_configs=[trace], trust_env=False, auto_decompress=False,
                                 headers={"Accept-Encoding":"identity"}, cookie_jar=aiohttp.DummyCookieJar(),
                                 timeout=aiohttp.ClientTimeout(total=3.5,connect=1))


class Gateway:
    def __init__(self, path=TARGETS):
        self.path = path
        self.last = {}
        self.receiver = receiver.Receiver()

    async def request(self, op, data):
        extra = {"status":(), "prepare":("action",), "apply":("ticket",)}
        if op not in extra:
            raise ValueError()
        c.fields(data, ("id","route")+extra[op])
        key, route = data["id"], data["route"]
        def current():
            return target(self.path,key,route)
        row = current()
        avr = row["driver"] in RECEIVERS
        if not avr and op!="status":
            raise ValueError()
        if op=="apply":
            return await self.receiver.apply(data["ticket"],current,route)
        if op=="prepare" and data["action"] not in receiver.ACTIONS:
            raise ValueError()
        now = time.monotonic()
        self.last = {k:t for k,t in self.last.items() if now-t<5}
        if now-self.last.get(key,-10)<(1 if avr else 5) or len(self.last)>=16:
            raise ValueError()
        self.last[key] = now
        if avr:
            result = await self.receiver.read(row,route,data.get("action"))
            if current()!=row:
                raise ValueError()
            return result
        async with asyncio.timeout(4), session() as http:
            text = await printers.read(http,row["ip"],row["driver"])
        if target(self.path,key,route)!=row:
            raise ValueError()
        return {"text":text}


class Equipment:
    def __init__(self, desk):
        self.d = desk

    def available(self,p):
        return self.d.adapters.enabled and self.d.discovery.level(p)>=3

    def rows(self, p, *, admin=None):
        if admin:
            if not (self.d.discovery.enabled and self.d.adapters.enabled):
                return []
        elif not self.available(p):
            return []
        from ..discovery.directory import read_snapshot
        try:
            status, items = read_snapshot(self.d.discovery.path)
        except (OSError,ValueError,TypeError,KeyError,RecursionError,OverflowError):
            return []
        if status!="ready":
            return []
        labels = {dev:(kind,name,room) for dev,kind,name,room in self.d.db.execute(
            "SELECT device,kind,name,room FROM discovery_labels WHERE project=?",(p,))}
        result = []
        for item in items:
            key, kind = item["id"],item["kind"]
            if "driver" not in item or key not in labels or labels[key][0]!=kind:
                continue
            tool = "cinema" if item["driver"] in RECEIVERS else "adapters"
            cap = 4 if admin else min(self.d.discovery.level(p,kind), self.d.policy.limit(p,tool))
            if cap>=3:
                _,name,room = labels[key]
                result.append(dict(device=key, project=p, name=name, room=room, cap=cap,
                                   driver=item["driver"], route=item["route"]))
        return result

    def get(self, p, device, *, admin=None):
        row, = [r for r in self.rows(p, admin=admin) if r["device"]==device]
        return row

    async def request(self,p,s,a):
        c.fields(a["value"],("device","command") if a["verb"]=="receiver" else ("device",))
        dev = c.token(a["value"]["device"],64)
        row = self.get(p, dev, admin=self.d.device_admin(p, s))
        permit = self.d.rights.browser(p,s,"equipment",row)
        if a["verb"]=="receiver" and row["driver"] in RECEIVERS:
            permit.check(row,4)
            action = a["value"]["command"]
            detail = receiver.ACTIONS[action]
            token = secrets.token_urlsafe(24)
            s["deskPending"] = (p,token,time.monotonic()+60,"equipment",(row,permit,action),
                                self.d.revision.get(p,0))
            return dict(token=token,sensitive=True,
                        preview=f"{p} · {row['room']} · {row['name']} · Hauptzone\n{detail}. "
                                "Lautsprecher und Eingangsquelle vor dem Bestätigen prüfen.")
        if a["verb"]!="status":
            raise ValueError()
        result = await rpc.call("equipment","status",id=dev,route=row["route"])
        permit.check(row)
        return {"text":result["text"]}

    async def commit(self,p,s,payload,auth):
        authority.credentials(self.d.front,auth.get("code",""))
        row,permit,action = payload
        if permit.project!=p or permit.channel!="browser" or row["driver"] not in RECEIVERS:
            raise ValueError()
        args = {"id":row["device"], "route":row["route"]}
        permit.check(row,4)
        ticket = await rpc.call("equipment","prepare",action=action,**args)
        permit.check(row,4)
        result = await rpc.call("equipment","apply",ticket=ticket["ticket"],**args)
        permit.check(row,4)
        return {"text":result["text"]}
