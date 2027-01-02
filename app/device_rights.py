"""Local, project-scoped grants. A setup session can configure but never actuate."""
from dataclasses import dataclass
import hmac
import os
import re
import secrets
import time

from . import authority
from .nodes import catalog as c

# Closed catalogue. Every driver must define an incarnation, a floor and its
# supported paths. Never authorize by a user-visible name or by a tool level.
KINDS = {
    "equipment": ("Gerätestatus", 3, {"browser"}),
    "tuya": ("Tuya", 3, {"browser", "voice", "auto"}),
    "shelly": ("Shelly", 3, {"browser", "voice", "auto"}),
    "wled": ("WLED", 2, {"browser", "terminal", "voice", "auto", "adapt"}),
    "vacuum": ("Sauger", 3, {"browser", "terminal", "voice", "auto"}),
    "ir": ("IR-Taste", 3, {"browser", "voice"}),
    "nodes": ("ESP-Ausgang", 3, {"browser", "terminal", "voice", "auto"}),
    "cinema": ("Mediengerät", 2, {"browser", "terminal", "voice"}),
    "screen": ("Abspielterminal", 2, {"browser", "voice"}),
    "ha": ("Home Assistant", 2, {"browser", "terminal", "voice"}),
}
MISSING = "Persönliche Gerätefreigabe fehlt. Unter Projekte → Geräte die Bedienung einzeln freigeben."
AUTOMATIC = "Automatik für dieses Gerät zuerst unter Projekte → Geräte ausdrücklich freigeben."


@dataclass(frozen=True)
class Permit:
    rights: object
    project: str
    epoch: int
    kind: str
    key: str
    channel: str
    subject: str
    serial: str
    validate_actor: object
    admin: object = None

    def check(self, row, minimum=0):
        service, p = self.rights, self.project
        state = service.d.policy.view(p)
        if state["epoch"] != self.epoch or self.key != service.binding(p, self.kind, row):
            raise ValueError()
        self.validate_actor()
        level = service.level(p, self.kind, row, admin=self.admin)
        if (level < max(minimum, KINDS[self.kind][1]) or
                self.admin is None and service.serial(p, self.key, self.channel, self.subject) != self.serial):
            raise authority.Denied("Gerätefreigabe abgelaufen, gesperrt oder Gerätegrenze zu niedrig.")
        return level


async def propose_output(hub, ctx, fields):
    """A verified direct utterance may prepare an ESP action, never approve one."""
    from .speakers import privacy
    if (ctx.previous or ctx.overlap or ctx.short or ctx.unsafe_transcript or ctx.booking
            or not ctx.ident or privacy.shared_room(ctx) or len(hub.pending) >= 6):
        raise ValueError()
    ctx.check()
    desk, p = hub.front.desk, ctx.project
    channel, name, level, seconds = fields
    (row,) = [r for r in desk.nodes.devices(p) if r["name"].casefold() == name]
    permit = desk.rights.command(ctx, "nodes", row, ctx.check)
    command = dict(device=row["device"], output={"led":"led", "lüfter":"fan", "signal":"signal"}[channel],
                   level=int(level), duration=int(seconds))
    draft = {"project": p, "private": False}
    result = await desk.nodes.request(p, draft, {"verb": "set", "value": command}, permit=permit)
    permit.check(row)
    hub.pending[result["token"]] = (ctx, draft, result["preview"], time.monotonic() + 60)
    return "Vorschlag am B1 unter Stimmen innerhalb einer Minute prüfen und mit Anmeldecode bestätigen."


class Rights:
    def __init__(self, desk):
        self.d = desk

    @property
    def db(self):
        return self.d.front.browsers.db

    def key(self, *parts):
        return hmac.digest(self.d.front.login_key.encode(), c.dump(parts).encode(), "sha256").hex()

    def scope(self, p):
        return self.key("project", p)

    def binding(self, p, kind, r):
        if kind == "equipment":
            return ("equipment." + self.key("equipment", p, r["device"]) + "."
                    + self.key("route", p, r["route"], r["driver"], r["name"], r["room"]))
        if kind in ("tuya", "shelly"):
            binding = [r["device"], r["board"], r["key"], r["channels"], r["name"], r["room"]]
        elif kind == "wled":
            binding = [r["device"], r["board"]]
        elif kind == "vacuum":
            binding = [r["device"], r["link"]]
        elif kind == "ir":
            binding = [r[k] for k in ("device", "hub", "binding", "room", "remote", "button", "khz", "raw")]
        elif kind == "nodes":
            binding = [r["device"], r["binding"], r["spec"]]
        elif kind in ("cinema", "screen", "ha"):
            if not re.fullmatch("[a-f0-9]{64}", r.get("binding", "")):
                raise ValueError()
            binding = [r["id"], r["binding"]]
        else:
            raise ValueError()
        return kind + "." + self.key("device", p, kind, binding, r.get("incarnation", ""))

    def level(self, p, kind, r, *, admin=None):
        d = self.d
        if d.front.remote or d.policy.stopped or d.initiative.private(p):
            return 0
        ceiling = 4 if admin else d.policy.view(p)["level"]
        if kind == "ha":
            return ceiling if os.getenv("B1_CONNECT_ENABLED") == "true" else 0
        if kind in ("cinema", "screen"):
            return ceiling if d.cinema.enabled else 0
        if r["project"] != p or kind not in KINDS:
            return 0
        driver = getattr(d, kind)
        if kind == "equipment" and admin:
            current = driver.get(p, r["device"], admin=admin)
        else:
            if kind in ("shelly", "tuya") and admin:
                if not driver.local(p):
                    return 0
            elif not (driver.enabled if kind == "wled" else driver.available(p)):
                return 0
            current = driver.get(p, r["device"])
        if self.binding(p, kind, current) != self.binding(p, kind, r):
            return 0
        limit = driver.h.level(p) if kind == "tuya" and not admin else ceiling
        return min(current["cap"], r["cap"], limit)

    def media(self, p, s):
        if self.d.device_admin(p, s):
            return self.d.cinema.enabled
        if not s.get("deviceBrowser") or self.d.policy.view(p)["level"] < 2:
            return False
        return bool(self.db.execute("""SELECT 1 FROM device_permissions WHERE scope=? AND
            (binding LIKE 'cinema.%' OR binding LIKE 'screen.%') AND channel='browser' AND subject=?
            AND (expires=0 OR expires>?) LIMIT 1""",
            (self.scope(p), self.key("browser", s["deviceBrowser"]), int(time.time()))).fetchone())

    def serial(self, p, key, channel, subject):
        if not getattr(self.d.front, "browsers", None):
            return None
        row = self.db.execute("""SELECT id FROM device_permissions WHERE scope=? AND binding=?
            AND channel=? AND subject=? AND (expires=0 OR expires>?)""",
            (self.scope(p), key, channel, subject, int(time.time()))).fetchone()
        return row[0] if row else None

    def erase(self, p):
        if getattr(self.d.front, "browsers", None):
            with self.db:
                self.db.execute("DELETE FROM device_permissions WHERE scope=?", (self.scope(p),))
                self.db.execute("DELETE FROM shelly_credentials WHERE scope=?", (self.scope(p),))

    def forget_equipment(self, p, dev):
        if getattr(self.d.front, "browsers", None):
            with self.db:
                self.db.execute("DELETE FROM device_permissions WHERE scope=? AND binding LIKE ?",
                                (self.scope(p), "equipment." + self.key("equipment",p,dev) + ".%"))

    def forget_browser(self, browser):
        with self.db:
            self.db.execute("DELETE FROM device_permissions WHERE channel='browser' AND subject=?",
                            (self.key("browser", browser),))

    def forget(self, p, kind, r):
        if getattr(self.d.front, "browsers", None):
            with self.db:
                self.db.execute("DELETE FROM device_permissions WHERE scope=? AND binding=?",
                                (self.scope(p), self.binding(p, kind, r)))

    def terminals(self, p):
        return [tuple(row) for row in self.d.db.execute("""SELECT digest,name FROM world_stations
            WHERE project=? AND profile IN ('full','compact') AND shared=0 AND epoch=?""",
            (p, self.d.policy.view(p)["epoch"]))]

    def station_actor(self, p, key):
        c.token(key, 64)
        for digest, name in self.terminals(p):
            if hmac.compare_digest(key, self.key("terminal", digest)):
                kinds = {kind for kind, (_, _, channels) in KINDS.items() if "terminal" in channels}
                return "terminal", key, "Terminal · " + name, kinds
        raise authority.Denied("Terminal nicht mehr verfügbar. Bitte erneut auswählen.")

    def profiles(self, p):
        hub = getattr(self.d.front, "speakers", None)
        if hub and hub.available:
            for person in hub.vault.profiles(p):
                if not person.review:
                    yield person

    def actors(self, p, s):
        if s.get("deviceBrowser"):
            yield "browser", self.key("browser", s["deviceBrowser"]), "Dieser Browser", set(KINDS)
        for digest, name in self.terminals(p):
            yield "terminal", self.key("terminal", digest), "Terminal · " + name, set(KINDS)
        for person in self.profiles(p):
            kinds = {k for k in KINDS if self.personal(person, k)}
            if kinds:
                yield "voice", self.key("voice", person.ident), "Stimme · " + person.name, kinds
        yield "auto", self.key("auto", p), "Automatik · eingerichtete Regeln und Zeitaufträge", set(KINDS)
        yield "adapt", self.key("adapt", p), "Licht · Dimmregeln automatisch lernen und anpassen", {"wled"}

    @staticmethod
    def personal(person, kind):
        if kind == "ha":
            return "light" in person.rights and person.level >= 4
        right = {"screen": "cinema", "ir": "nodes"}.get(kind, kind)
        return right in person.rights and person.level >= max(KINDS[kind][1], 3 if right == "cinema" else 2)

    @staticmethod
    def channels(kind, r):
        channels = KINDS[kind][2]
        if kind == "ha" and not r["id"].startswith("light."):
            return channels - {"voice"}
        return channels

    def permit(self, p, kind, r, channel, subject, validate):
        if channel not in self.channels(kind, r):
            raise ValueError()
        key = self.binding(p, kind, r)
        serial = self.serial(p, key, channel, subject)
        if not serial:
            raise authority.Denied(AUTOMATIC if channel == "auto" else MISSING)
        result = Permit(self, p, self.d.policy.view(p)["epoch"], kind, key, channel, subject, serial, validate)
        result.check(r)
        return result

    def browser(self, p, s, kind, r):
        browser = s.get("deviceBrowser")

        def verify():
            if not browser or s.get("deviceBrowser") != browser or "voice" in s:
                raise authority.Denied(MISSING)
            self.d.require_owner_session(p, s)

        admin = self.d.device_admin(p, s)
        if admin is not None:
            if "browser" not in self.channels(kind, r):
                raise ValueError()

            def current():
                verify()
                admin.verify(self.d, p, s)

            permit = Permit(self, p, admin.setup[1], kind, self.binding(p, kind, r), "browser",
                            self.key("browser", browser), admin.serial, current, admin)
            permit.check(r)
            return permit
        return self.permit(p, kind, r, "browser", self.key("browser", browser), verify)

    def allowed(self, p, s, kind, r):
        if s and s.get("deviceBrowser"):
            try:
                self.browser(p, s, kind, r)
                return True
            except ValueError:
                pass
        return False

    def command(self, ctx, kind, row, check):
        """A code authenticates the profile. It does not enroll a new controller."""
        p = ctx.project
        if not getattr(ctx, "written", False):
            return self.voice(p, ctx.ident, kind, row, check)
        from .speakers.personal import PersonalCommand
        if not isinstance(ctx, PersonalCommand):
            raise ValueError()
        ctx.check()
        if ctx.source == "browser":
            device = self.browser(p, self.d.front.sessions[ctx.sid], kind, row)
        else:
            clients = self.d.world.displays.clients
            (digest,) = [k for k, station in clients.items() if station is ctx.station]
            subject = self.key("terminal", digest)

            def terminal():
                ctx.check()
                if clients.get(digest) is not ctx.station:
                    raise ValueError()
                self.station_actor(p, subject)

            device = self.permit(p, kind, row, "terminal", subject, terminal)

        def verify():
            ctx.check()
            check()
            device.check(row)

        return self.voice(p, ctx.ident, kind, row, verify)

    def voice(self, p, ident, kind, r, check):
        def verify():
            check()
            if not ident or not any(person.ident == ident and self.personal(person, kind)
                                    for person in self.profiles(p)):
                raise ValueError()

        return self.permit(p, kind, r, "voice", self.key("voice", ident), verify)

    def automatic(self, p, kind, r, *, adaptive=False):
        def verify():
            if not self.d.automation:
                raise ValueError()

        channel = "adapt" if adaptive else "auto"
        return self.permit(p, kind, r, channel, self.key(channel, p), verify)

    async def inventory(self, p, s):
        d = self.d
        rows = [("wled", r) for r in d.wled.rows(p)]
        rows += [("equipment", r) for r in d.equipment.rows(p, admin=d.device_admin(p, s))]
        rows += [("tuya", r) for r in d.tuya.rows(p)]
        rows += [("shelly", r) for r in d.shelly.rows(p)]
        rows += [("vacuum", r) for r in d.vacuum.rows(p)]
        rows += [("ir", r) for r in d.ir.rows(p)]
        rows += [("nodes", r) for r in d.nodes.devices(p) if c.zero(r["spec"])]
        # A controller is not necessarily a playback target. Use the same
        # live capability checks as the media service, including ESP clients.
        if d.cinema.enabled:
            stations = set(self.terminals(p))
            rows += [("screen", row) for row in d.cinema.screens(p)
                     if (row["binding"], row["name"]) in stations]
        warning = ""
        if d.cinema.enabled and d.cinema.http:
            from .cinema.library import Problem
            from aiohttp import ClientError
            try:
                a = d.cinema.access(s)
                data = await d.cinema._rpc(a, "state")
                a.scope()
                rows.extend(("cinema", t) for t in data["targets"] if t.get("binding"))
            except (ClientError, TimeoutError, Problem, ValueError, KeyError):
                warning = "Mediengeräte derzeit nicht verfügbar."
        if os.getenv("B1_CONNECT_ENABLED") == "true":
            from . import connections
            from aiohttp import ClientError
            try:
                rows.extend(("ha", r) for r in await connections.call(p, "controls"))
            except (ClientError, TimeoutError, OSError, ValueError):
                warning = (warning + " Home Assistant derzeit nicht verfügbar.").strip()
        return rows, warning

    def can_withdraw(self, p, s):
        if not s or not s.get("deviceBrowser") or self.d.initiative.private(p):
            return False
        try:
            self.d.require_owner_session(p, s)
        except (ValueError, KeyError):
            return False
        return bool(self.db.execute("SELECT 1 FROM device_permissions WHERE scope=? LIMIT 1",
                                    (self.scope(p),)).fetchone())

    def overview(self, p, kind, r):
        """Read-only limits for the permissions editor. Execution rechecks each command."""
        try:
            direct = self.level(p, kind, r)
            auto = 0
            if direct and self.d.automation:
                if kind in ("wled", "vacuum"):
                    auto = getattr(self.d, kind).level(p, r, True)
                elif kind == "nodes":
                    auto = self.d.nodes.level(p, r, "rules")
                elif kind in ("shelly", "tuya"):
                    auto = getattr(self.d, kind).h.auto(p)
        except (ValueError, KeyError):
            direct = auto = 0
        return dict(level=direct, minimum=KINDS[kind][1], automatic=min(direct, auto),
                    autoMinimum=4 if kind == "vacuum" else 3)

    async def request(self, p, s, a):
        verb = a["verb"]
        if "station" in a and verb != "list":
            raise ValueError()
        scope = self.scope(p)
        grant = s.get("deviceGrant")
        # Both administrators may manage individual manual grants.
        # The automation channels retain their project ceiling.
        if not self.d.device_rights_setup(p, s):
            if verb not in ("withdraw", "revoke") or not self.can_withdraw(p, s):
                raise authority.Denied("Einrichtung zuerst für dieses Projekt freigeben.")
            authority.credentials(self.d.front, a.get("code", ""))
            if verb == "withdraw":
                channels = {"browser":"Browser", "terminal":"Terminal", "voice":"Stimme", "auto":"Automatik",
                            "adapt":"Dimmregeln"}
                grants = []
                for ident, key, channel, subject in self.db.execute(
                        "SELECT id,binding,channel,subject FROM device_permissions WHERE scope=?", (scope,)):
                    kind = key.split(".")[0]
                    grants.append(dict(id=ident, label=f"{KINDS[kind][0]} · {key[-8:]} · "
                                       f"{channels[channel]} · {subject[:8]}"))
                return {"grants": grants}
        if verb == "revoke":
            with self.db:
                if not self.db.execute("DELETE FROM device_permissions WHERE id=? AND scope=?",
                                       (a["id"], scope)).rowcount:
                    raise ValueError()
            return {"text": "Gerätefreigabe widerrufen."}
        if verb not in ("list", "grant"):
            raise ValueError()
        # A supplied selector must never fall back to the full project inventory.
        station = self.station_actor(p, a["station"]) if "station" in a else None
        rows, warning = await self.inventory(p, s)
        if s.get("deviceGrant") is not grant or not self.d.device_rights_setup(p, s):
            raise ValueError()
        if station is not None and self.station_actor(p, a["station"]) != station:
            raise authority.Denied("Terminal geändert. Bitte erneut auswählen.")
        devices = {}
        for kind, r in rows:
            channels = self.channels(kind, r)
            if station is not None:
                if "terminal" not in channels or kind not in station[3]:
                    continue
                channels = {"terminal"}
            key = self.binding(p, kind, r)
            dev = r.get("device") or r["id"]
            title = r["room"] + " · " + dev[:8] if kind in ("shelly", "tuya", "equipment", "ir") else dev
            title_kind = "AV-Receiver · Bedienung" if kind=="equipment" and r["driver"] in ("avr","avr-audio") else KINDS[kind][0]
            devices[key] = dict(key=key, kind=kind, device=dev, channels=sorted(channels),
                                label=title_kind + " · " + r.get("name", dev) + " (" + title + ")")
            if verb == "list":
                devices[key].update(self.overview(p, kind, r))
        allowed = (station,) if station is not None else self.actors(p, s)
        actors = {subject: dict(key=subject, channel=channel, label=label, kinds=sorted(kinds))
                  for channel, subject, label, kinds in allowed}
        if verb == "grant":
            authority.credentials(self.d.front, a.get("code", ""))
            if a["actor"] not in actors or a["device"] not in devices:
                raise ValueError()
            actor, device = actors[a["actor"]], devices[a["device"]]
            if actor["channel"] in {"auto", "adapt"} and not self.d.owner_setup_eligible(p, s):
                raise authority.Denied("Automatikfreigaben benötigen Projektstufe 4.")
            if (type(a["permanent"]) is not bool or device["kind"] not in actor["kinds"]
                    or actor["channel"] not in device["channels"]):
                raise ValueError()
            expires = 0 if a["permanent"] else int(time.time()) + 3600
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO device_permissions VALUES(?,?,?,?,?,?)",
                                (secrets.token_hex(16), scope, device["key"], actor["channel"], actor["key"], expires))
            return {"text": "Gerätefreigabe bis Widerruf gespeichert." if not expires
                    else "Gerätefreigabe für eine Stunde gespeichert."}
        if station is None:
            # The list also needs existing assignments whose last usable voice right
            # was removed. These entries never become candidates in the grant path.
            assigned = {row[0] for row in self.db.execute(
                "SELECT subject FROM device_permissions WHERE scope=? AND channel='voice'", (scope,))}
            for person in self.profiles(p):
                key = self.key("voice", person.ident)
                if key in assigned and key not in actors:
                    actors[key] = dict(key=key, channel="voice", label="Stimme · " + person.name, kinds=[])
                if key in actors and actors[key]["channel"] == "voice":
                    actors[key]["profile"] = person.ident
        # A duplicate label must not make two distinct selections look identical.
        for items in (devices, actors):
            labels = {}
            for entry in items.values():
                labels[entry["label"]] = labels.get(entry["label"], 0) + 1
            for key, entry in items.items():
                if labels[entry["label"]] > 1:
                    entry["label"] += " · " + key[-8:]
        grants = []
        query = "SELECT id,binding,channel,subject,expires FROM device_permissions WHERE scope=?"
        params = (scope,)
        if station is not None:
            query += " AND channel='terminal' AND subject=?"
            params += (station[1],)
        for ident, key, channel, subject, expires in self.db.execute(query, params):
            label = actors.get(subject, {}).get("label")
            if not label:
                label = "Anderer Browser" if channel == "browser" else "Nicht mehr verfügbar"
                label += " · " + subject[:8]
            current_actor = actors.get(subject, {}).get("channel") == channel
            grants.append(dict(id=ident, channel=channel, actor=label, expires=expires, ref=key[-8:],
                               deviceKey=key if key in devices else None,
                               actorKey=subject if current_actor else None,
                               device=devices.get(key, {}).get("label", "Gerät nicht verfügbar")))
        return dict(devices=list(devices.values()), actors=list(actors.values()), grants=grants,
                    serverTime=int(time.time()), automation=bool(self.d.automation), warning=warning)
