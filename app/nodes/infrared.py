"""Project-local IR remotes. Only the authenticated gateway supplies pulse data."""
import asyncio
import json
import re
import secrets
import time

from .. import authority
from . import catalog as c
from .ir_wire import carrier, waveform


def normalize(value):
    text = re.sub(r"[- ]+", " ", value.casefold()).strip()
    for i, word in enumerate("null eins zwei drei vier fünf sechs sieben acht neun".split()):
        text = re.sub(rf"\b{word}\b", str(i), text)
    return re.sub(r"\bhdmi ?([0-9])\b", r"hdmi \1", text)


def label(value):
    c.checked_text(c.label(value), 36)
    if (not re.fullmatch(r"[a-zA-Z0-9ÄÖÜäöüß]+(?:[ -][a-zA-Z0-9ÄÖÜäöüß]+)*", value)
            or re.search(r"\b(?:nicht|kein\w*|und|oder|am|im|auf|beim|abbrechen|stopp bitte)\b", value.casefold())):
        raise authority.Denied("Kurzen, eindeutigen Namen ohne Satzzeichen wählen.")
    return value


def parse(text):
    text = text.casefold().strip().removesuffix(".").removesuffix("!")
    m = re.fullmatch(
        r"(?:bitte )?drück(?:e)? (?:die taste |taste )?(.{1,36}?) "
        r"(?:am |beim |auf der fernbedienung )(.{1,36}?)(?: im (.{1,44}))?", text)
    if not m:
        return None
    button, remote, room = m.groups()
    try:
        label(button)
        label(remote)
        if room:
            c.label(room)
            if re.search(r"\b(?:nicht|kein\w*|und|oder)\b", room):
                return None
    except ValueError:
        return None
    return c.dump([normalize(x) for x in (remote, button, room or "")])


class Infrared:
    def __init__(self, home):
        self.h, self.d, self.db = home, home.d, home.db

    def available(self, p):
        return self.h.available(p)

    def decode(self, hub, body):
        row = json.loads(body)
        if row["binding"] != hub["binding"] or hub["spec"]["parts"] != ["ir"]:
            raise ValueError()
        return dict(row, project=hub["project"], hub=hub["device"], cap=hub["cap"], room=hub["room"],
                    name=row["remote"] + " · " + row["button"])

    def rows(self, p, hub=None):
        rows = []
        for r in [hub] if hub else self.h.devices(p):
            if r["spec"]["parts"] == ["ir"]:
                rows.extend(self.decode(r, body) for body, in self.db.execute(
                    "SELECT body FROM node_ir WHERE project=? AND device=? ORDER BY rowid", (p, r["device"])))
        return rows

    def get(self, p, device):
        pair = self.db.execute("SELECT device,body FROM node_ir WHERE project=? AND id=?",
                               (p, c.token(device))).fetchone()
        if not pair:
            raise ValueError()
        return self.decode(self.h.get(p, pair[0]), pair[1])

    def state(self, p, s, hub):
        if hub["spec"]["parts"] != ["ir"]:
            return None
        ref = c.digest(["esp", hub["device"].removeprefix("esp-")])
        return dict(ref=ref, manage=self.available(p) and self.d.device_setup(p, s), keys=[
            dict(id=row["device"], remote=row["remote"], button=row["button"], khz=row["khz"],
                 control=self.d.rights.allowed(p, s, "ir", row)) for row in self.rows(p, hub)])

    def validate(self, p, hub, *, live=True):
        if (not self.available(p) or not self.h.same(hub) or hub["spec"]["parts"] != ["ir"]
                or self.h.get(p, hub["device"])["binding"] != hub["binding"]):
            raise ValueError()
        if live:
            self.h.ready(hub)

    async def exchange(self, hub, op, check, **params):
        address = dict(device=hub["device"], binding=hub["binding"])
        check()
        ticket = await self.h.call("bus", op, version=hub["active"], **address, **params)
        try:
            async with asyncio.timeout(13 if op == "irLearn" else 2.8):
                while True:
                    check()
                    result = await self.h.call("bus", "irResult", key=ticket["key"], **address)
                    if not result.get("wait"):
                        check()
                        return result
                    await asyncio.sleep(.12)
        except TimeoutError:
            raise authority.Denied("Kein gültiges IR-Signal empfangen." if op == "irLearn" else
                                   "Keine Hub-Bestätigung. Gerätezustand vor erneutem Senden prüfen.") from None

    async def send(self, p, row, permit):
        hub = self.h.get(p, row["hub"])

        def check():
            self.validate(p, hub)
            permit.check(row, 3)
            if permit.channel == "voice":
                self.h.require(p, 3, hub)

        result = await self.exchange(hub, "irSend", check, raw=waveform(row["raw"]), khz=carrier(row["khz"]))
        if result.get("accepted") is not True:
            raise ValueError()
        self.h.log(p, hub["name"] + " · IR-Sendebefehl angenommen")
        return "IR-Hub hat die Taste " + row["button"] + " für " + row["remote"] + " angenommen."

    async def voice(self, ctx, text, value):
        if (not value or parse(text) != value or not ctx.ident or ctx.short or ctx.overlap
                or ctx.unsafe_transcript or ctx.booking or getattr(ctx, "written", False)):
            raise ValueError()
        remote, button, room = json.loads(value)
        matches = [r for r in self.rows(ctx.project)
                   if normalize(r["remote"]) == remote and normalize(r["button"]) == button
                   and (not room or normalize(r["room"]) == room)]
        if len(matches) != 1:
            return ("Keine eindeutige IR-Taste. Bitte Raum und Fernbedienung prüfen." if matches
                    else "Diese IR-Taste ist hier nicht angelernt.")
        row = matches[0]
        permit = self.d.rights.command(ctx, "ir", row, ctx.check)
        return await self.send(ctx.project, row, permit)

    def manage(self, p, s, hub, grant, learn):
        self.d.require_owner_session(p, s)
        if ("voice" in s or not self.d.device_setup(p, s) or grant is not s.get("deviceGrant")
                or learn and hub["cap"] < 3):
            raise authority.Denied("Geräteeinrichtung und Hub-Stufe prüfen.")
        self.validate(p, hub, live=learn)

    async def request(self, p, s, op, args):
        if op == "irSend":
            c.fields(args, ("device", "id"))
            row = self.get(p, args["id"])
            if row["hub"] != args["device"]:
                raise ValueError()
            permit = self.d.rights.browser(p, s, "ir", row)
            return dict(text=await self.send(p, row, permit))
        if op not in ("irLearn", "irDelete"):
            raise ValueError()
        learn = op == "irLearn"
        hub = self.h.get(p, args["device"])
        grant = s.get("deviceGrant")
        revision = self.d.revision.get(p, 0)

        def check():
            if self.d.revision.get(p, 0) != revision:
                raise ValueError()
            self.manage(p, s, hub, grant, learn)

        check()
        if learn:
            c.fields(args, ("device", "remote", "button", "khz"))
            remote, button, khz = label(args["remote"]), label(args["button"]), carrier(args["khz"])
            rows = self.rows(p, hub)
            old = next((r["device"] for r in rows if normalize(r["remote"]) == normalize(remote)
                        and normalize(r["button"]) == normalize(button)), None)
            if not old and len(rows) >= 128:
                raise authority.Denied("128 Tasten belegt. Zuerst eine Taste entfernen.")
            result = await self.exchange(hub, "irLearn", check)
            row = dict(device=secrets.token_hex(16), binding=hub["binding"], remote=remote, button=button,
                       khz=khz, raw=waveform(result["raw"]))
            preview = f"{remote} · {button} · {khz} kHz · {len(row['raw'])} Signalabschnitte"
            preview += "\nTaste und bisherige Freigaben ersetzen" if old else "\nNeue Taste speichern"
        else:
            c.fields(args, ("device", "id"))
            old = args["id"]
            row = self.get(p, old)
            if row["hub"] != hub["device"]:
                raise ValueError()
            preview = row["name"] + "\nTaste und Freigaben löschen"
        token = secrets.token_urlsafe(24)
        payload = dict(op=op, hub=hub, grant=grant, old=old, row=row)
        s["deskPending"] = (p, token, time.monotonic() + 90, "nodes", payload, revision)
        return dict(token=token, preview=f"{p} · {hub['name']} · {hub['room']}\n{preview}", sensitive=True)

    def commit(self, p, s, payload, data):
        hub, old, row = payload["hub"], payload["old"], payload["row"]
        learn = payload["op"] == "irLearn"
        self.manage(p, s, hub, payload["grant"], learn)
        authority.credentials(self.d.front, data.get("code", ""))
        text = "IR-Taste gespeichert. Freigaben unter Geräte einrichten." if learn else "IR-Taste gelöscht."
        with self.db:
            if old:
                previous = self.get(p, old)
                if previous["hub"] != hub["device"]:
                    raise ValueError()
                self.d.rights.forget(p, "ir", previous)
                self.db.execute("DELETE FROM node_ir WHERE project=? AND id=?", (p, old))
            if learn:
                self.db.execute("INSERT INTO node_ir VALUES(?,?,?,?)", (p, hub["device"], row["device"], c.dump(row)))
            self.h.log(p, hub["name"] + " · " + text)
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return dict(text=text, irKey=row["device"] if learn else None)
