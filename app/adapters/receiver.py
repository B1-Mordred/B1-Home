"""Denon/Marantz main zone. Fixed queries, single bounded command, no power control."""
import asyncio
import re
import secrets
import time
from contextlib import asynccontextmanager

from ..nodes import catalog as c

SOURCES = {"tv": "TV", "bluray": "BD", "game": "GAME", "dvd": "DVD", "sat": "SAT/CBL", "cd": "CD"}
ACTIONS = {"quieter": "Einen Schritt leiser", "louder": "Einen Schritt lauter",
           "mute": "Stummschalten", "unmute": "Stummschaltung aufheben",
           **{k:"Eingang "+v for k,v in SOURCES.items()}}
KNOWN = set(SOURCES.values()) | {"TUNER","NET","BT","PHONO","AUX1","AUX2","MPLAY","HEOS","USB/IPOD","HDRADIO"}
QUERIES = {"ZM":r"ON|OFF", "SI":r"[A-Z0-9 /+-]{1,18}", "MU":r"ON|OFF", "MV":r"[0-9]{2}5?"}


def eligible(text):
    return bool(re.search(r"\b(?:denon[\W_]+(?:avr|avc)|marantz[\W_]+(?:sr|nr|av|cinema))[- _]?[a-z]?[0-9]{2,5}[a-z0-9]*\b",
                          text[:512],re.I|re.ASCII))


def volume(raw):
    if not re.fullmatch(QUERIES["MV"],raw):
        raise ValueError()
    steps = 2*int(raw[:2]) + (len(raw)==3)
    return c.integer(steps,0,196)


def display(values):
    if values["ZM"]=="OFF":
        return "Hauptzone aus"
    steps = volume(values["MV"])
    db = f"{(steps-160)/2:g} dB".replace(".",",") if steps else "Minimum"
    source = values["SI"] if values["SI"] in KNOWN else "Anderer Eingang"
    return " · ".join([source, db, "Stumm" if values["MU"]=="ON" else "Ton an"])


def command(values, action):
    if action not in ACTIONS or values["ZM"]!="ON":
        raise ValueError()
    steps = volume(values["MV"])
    if action=="mute":
        return "MUON"
    if action=="quieter":
        if not steps:
            raise ValueError()
        return "MVDOWN"
    # No level increase, playback source switch or unmute above -20 dB.
    if steps>120 or action=="louder" and steps>=119:
        raise ValueError()
    if action=="unmute":
        return "MUOFF"
    if action=="louder":
        return "MVUP"
    return "SI"+SOURCES[action]


def confirmed(before, after, action):
    if after["ZM"]!="ON":
        return False
    if action in ("louder","quieter"):
        delta = volume(after["MV"])-volume(before["MV"])
        return delta in ((1,2) if action=="louder" else (-1,-2))
    if action in SOURCES:
        return after["SI"]==SOURCES[action]
    return after["MU"]==("ON" if action=="mute" else "OFF")


async def status(reader, writer):
    values = {}
    for key, pattern in QUERIES.items():
        writer.write((key+"?\r").encode("ascii"))
        await writer.drain()
        for _ in range(16):
            raw = (await reader.readuntil(b"\r")).lstrip(b"\n")
            if len(raw)>100:
                raise ValueError()
            line = raw[:-1].decode("ascii")
            if line.startswith(key) and re.fullmatch(pattern, line[2:]):
                values[key] = line[2:]
                break
        else:
            raise ValueError()
        if values["ZM"]=="OFF":
            break
        await asyncio.sleep(.06)
    return values


@asynccontextmanager
async def connect(ip):
    async with asyncio.timeout(3.8):
        reader, writer = await asyncio.open_connection(c.address(ip), 23, limit=128)
        try:
            yield reader, writer
        finally:
            writer.close()


class Receiver:
    def __init__(self):
        self.pending = {}

    async def read(self, row, route, action=None):
        async with connect(row["ip"]) as pair:
            values = await status(*pair)
        if action is None:
            return dict(text=display(values))
        command(values,action)
        ticket = secrets.token_hex(24)
        now = time.monotonic()
        self.pending = {k:v for k,v in self.pending.items() if v[0]>now}
        if len(self.pending)>=8:
            raise ValueError()
        self.pending[ticket] = (now+2,row,values,action,route)
        asyncio.get_running_loop().call_later(2,self.pending.pop,ticket,None)
        return dict(ticket=ticket)

    async def apply(self, ticket, check, route):
        expires, row, prior, action, original = self.pending.pop(c.token(ticket,48))
        if route!=original or check()!=row or time.monotonic()>=expires:
            raise ValueError()
        async with connect(row["ip"]) as (reader, writer):
            before = await status(reader,writer)
            if before!=prior or check()!=row or time.monotonic()>=expires:
                raise ValueError()
            payload = command(before,action)
            writer.write((payload+"\r").encode("ascii"))
            await writer.drain()
            await asyncio.sleep(.15)
            after = await status(reader,writer)
            if not confirmed(before,after,action) or check()!=row:
                raise ValueError()
            return dict(text=display(after))
