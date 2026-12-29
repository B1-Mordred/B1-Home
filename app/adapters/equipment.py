"""Local, browser-authorized access to a closed list of announced equipment."""
import asyncio
import time
from pathlib import Path

import aiohttp

from .. import authority
from ..nodes import catalog as c, rpc
from . import printers
from .protocol import strict_json

TARGETS = Path("/adapter-targets/equipment.json")
DRIVERS = {**dict.fromkeys(printers.IPP_PATHS, "printer"), "creality":"print3d", "moonraker":"print3d"}


def advertised(kind, info, model):
    if kind == "_ipp._tcp.local." and info.port == 631:
        rp = info.properties.get(b"rp", b"ipp/print")
        if isinstance(rp,bytes):
            return next((d for d,path in printers.IPP_PATHS.items()
                         if rp in (path.encode(),path[1:].encode())), None)
    if kind == "_moonraker._tcp.local." and info.port == 7125:
        return "moonraker"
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

    async def request(self, op, data):
        if op != "status":
            raise ValueError()
        c.fields(data, ("id","route"))
        key, route = data["id"], data["route"]
        row = target(self.path,key,route)
        now = time.monotonic()
        self.last = {k:t for k,t in self.last.items() if now-t<5}
        if key in self.last or len(self.last)>=16:
            raise ValueError()
        self.last[key] = now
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

    def rows(self,p):
        if not self.available(p):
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
            cap = min(self.d.discovery.level(p,kind), self.d.policy.limit(p,"adapters"))
            if cap>=3:
                _,name,room = labels[key]
                result.append(dict(device=key, project=p, name=name, room=room, cap=cap,
                                   driver=item["driver"], route=item["route"]))
        return result

    def get(self,p,device):
        row, = [r for r in self.rows(p) if r["device"]==device]
        return row

    async def request(self,p,s,a):
        c.fields(a["value"],("device",))
        dev = c.token(a["value"]["device"],64)
        row = self.get(p,dev)
        permit = self.d.rights.browser(p,s,"equipment",row)
        if a["verb"]!="status":
            raise ValueError()
        result = await rpc.call("equipment","status",id=dev,route=row["route"])
        permit.check(row)
        return {"text":result["text"]}
