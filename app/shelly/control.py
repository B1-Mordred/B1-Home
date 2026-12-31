"""Shared, project-bound channel controls for Shelly and Tuya gateways."""
import asyncio
import re
import secrets
import time

from .. import authority, knowledge, storage
from ..nodes import catalog as c, rpc
from . import energy
from .protocol import display, NAMES

FAIL = (*knowledge.UNAVAILABLE, *storage.ERRORS, IndexError, OverflowError, RuntimeError)
SETUP = ("pair", "unlock", "remove", "forgetPassword")
STALE = 75


class ChannelController:
    kind = "shelly"
    title = "Shelly"
    credential = "Passwort"

    @property
    def rule_kind(self):
        return self.kind + "Rule"

    @property
    def history_kind(self):
        return self.kind + "Energy"

    def verify_identity(self, dev, auth, options):
        # The default gateway verifies the board during its authenticated inspection.
        pass

    def pair_options(self, value, dev, unit):
        c.fields(value, ("device", "store"))
        return {}, ""

    def __init__(self, desk):
        self.d, self.h = desk, desk.house
        self.credentials = {}
        self.samples = {}
        self.busy = set()
        self.edges = {}

    def local(self, p):
        return bool(self.d.discovery.enabled and self.d.adapters.enabled and self.h.enabled
                    and not self.d.front.remote and not self.d.plan.closing
                    and not self.d.initiative.private(p) and not self.d.policy.stopped)

    def available(self, p):
        return self.local(p) and self.h.manual_level(p) >= 1

    def labels(self, p):
        return {key: (name, room) for key, name, room in self.d.db.execute(
            "SELECT device,name,room FROM discovery_labels WHERE project=? AND kind=?", (p, self.kind))}

    def rows(self, p):
        labels = self.labels(p)
        result = []
        for ident, unit in self.h.items(p, self.kind).items():
            if ident not in labels:
                continue
            name, room = labels[ident]
            for key, switchable in unit["channels"].items():
                dev = c.digest([ident, key])
                title = name
                if len(unit["channels"]) > 1:
                    title += " Kanal " + str(int(key.split(":")[1])+1)
                    if len({k.split(":")[0] for k in unit["channels"]}) > 1:
                        title += " " + NAMES[key.split(":")[0]]
                result.append(dict(id=ident, key=key, project=p, device=dev, name=title,
                                   room=room, cap=3, switchable=switchable, **unit))
        return result

    def dimmable(self, row):
        return row["key"].startswith("light:")

    def get(self, p, dev):
        (r,) = [r for r in self.rows(p) if r["device"] == dev]
        return r

    def abort(self, p):
        for store in (self.credentials, self.samples, self.edges):
            for key in list(store):
                if key[0] == p:
                    del store[key]
        self.pause(p)

    def pause(self, p):
        self.d.db.execute("DELETE FROM house_data WHERE project=? AND kind=?", (p, self.rule_kind))

    def vault_key(self, p, ident, unit):
        rights = self.d.rights
        return rights.scope(p), rights.key(self.kind + "-auth", p, ident, unit["board"], unit["incarnation"])

    def has_secret(self, p, ident, unit):
        return bool(getattr(self.d.front, "browsers", None) and self.d.rights.db.execute(
            "SELECT 1 FROM shelly_credentials WHERE scope=? AND binding=?",
            self.vault_key(p, ident, unit)).fetchone())

    def secret(self, p, r):
        if not r["board"]["auth"]:
            return ""
        ident = r["id"]
        if (p, ident) in self.credentials:
            return self.credentials[p, ident]
        (password,) = self.d.rights.db.execute(
            "SELECT password FROM shelly_credentials WHERE scope=? AND binding=?",
            self.vault_key(p, ident, r)).fetchone()
        return password

    def forget_secret(self, p, ident, unit):
        if getattr(self.d.front, "browsers", None):
            with self.d.rights.db as db:
                db.execute("DELETE FROM shelly_credentials WHERE scope=? AND binding=?",
                           self.vault_key(p, ident, unit))
        self.credentials.pop((p, ident), None)

    def remove(self, p, ident):
        unit = self.h.items(p, self.kind).get(ident)
        if unit:
            self.forget_secret(p, ident, unit)
        for r in self.rows(p):
            if r["id"] == ident:
                self.d.rights.forget(p, self.kind, r)
                self.h.drop(p, self.rule_kind, r["device"])
                self.h.drop(p, "hold", r["device"])
                self.h.drop(p, self.history_kind, r["device"])
                self.h.holds.pop((p, r["device"]), None)
                self.edges.pop((p, r["device"]), None)
        self.h.drop(p, self.kind, ident)
        for key in list(self.samples):
            if key[:2] == (p, ident):
                del self.samples[key]

    def unlocked(self, p, unit):
        return (not unit["board"]["auth"] or (p, unit["id"]) in self.credentials
                or self.has_secret(p, unit["id"], unit))

    def sample(self, p, r, *, admin=None):
        data = self.samples.get((p, r["id"], r["key"]))
        if ((self.local(p) if admin else self.available(p)) and data and data[1] == r["incarnation"]
                and 0 <= time.monotonic() - data[0] <= STALE):
            return data[2]

    def summaries(self, p):
        if self.h.level(p) < 3:
            return {}
        result = {}
        for r in self.rows(p):
            if v := self.sample(p, r):
                result.setdefault(r["id"], []).append(display(v))
        return {k: " / ".join(lines) for k, lines in result.items()}

    def state(self, p, s):
        admin = self.d.device_admin(p, s)
        if not (self.local(p) if admin else self.available(p)) or not s or s.get("private") or s.get("project") != p:
            return {}
        setup = self.d.device_setup(p, s)
        if not setup and self.h.level(p) < 1:
            return {}
        rules = self.h.items(p, self.rule_kind)
        units = {}
        histories = self.h.items(p, self.history_kind)
        for r in self.rows(p):
            dev = r["device"]
            allowed = self.d.rights.allowed(p, s, self.kind, r)
            entry = units.setdefault(r["id"], dict(model=r["board"]["model"], gen=r["board"]["gen"],
                locked=not self.unlocked(p, r), auth=r["board"]["auth"],
                stored=setup and self.has_secret(p, r["id"], r), channels=[]))
            value = self.sample(p, r, admin=admin) if allowed or self.h.level(p) >= 3 else None
            rule = rules.get(dev)
            entry["channels"].append(dict(device=dev, name=r["name"], switchable=r["switchable"],
                allowed=allowed, reading=display(value) if value else "", on=value.get("on") if value else None,
                age=int(time.monotonic()-self.samples[p, r["id"], r["key"]][0]) if value else None,
                energy=energy.state(histories.get(dev, {}), self.h.clock()) if allowed else None,
                price=dict(rate=histories[dev].get("tariff")) if setup and dev in histories else None,
                dim=self.dimmable(r), brightness=value.get("brightness") if value else None,
                rule=rule["label"] if rule else "", auto=self.h.auto(p) >= 3))
        groups = self.h.manual_scenes(p, s) if any(ch["dim"] and ch["allowed"]
            for unit in units.values() for ch in unit["channels"]) else []
        return dict(units=units, setup=setup, groups=groups)

    def setup(self, p, s, ident):
        if not self.local(p) or not self.d.device_setup(p, s):
            raise authority.Denied("Lokale Geräteeinrichtung auf Stufe 4 freigeben.")
        return self.labels(p)[ident]

    def check(self, p, r, permit):
        if permit.kind != self.kind or permit.project != p or self.get(p, r["device"]) != r:
            raise ValueError()
        permit.check(r)
        if not self.unlocked(p, r):
            raise authority.Denied(f"{self.title} · {self.credential} unter Geräte erneut freigeben.")

    async def validate_rule(self, p, r, permit, value):
        self.check(p, r, permit)
        return self.rule(p, r, value)

    def rule(self, p, r, value):
        if self.h.auto(p) < 3:
            raise authority.Denied("Hausautomation, Smart Home, Geräte und Regeln ab Stufe 3 erforderlich.")
        permit = self.d.rights.automatic(p, self.kind, r)
        dev = r["device"]
        mode = value["mode"]
        if mode == "monitor":
            label = "Messwerte alle 30 Sekunden lesen"
            params = {}
        elif r["switchable"] and mode == "daily":
            at = value["at"]
            if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at):
                raise ValueError()
            params = dict(at=at, on=c.flag(value["on"]))
            label = "Täglich um " + at + " Uhr " + ("einschalten" if params["on"] else "ausschalten")
        elif r["switchable"] and mode == "standby":
            threshold = c.integer(value["watts"], 1, 2000)
            if "watts" not in (self.sample(p, r) or {}):
                raise authority.Denied("Zuerst aktuelle Wirkleistung lesen.")
            params = dict(watts=threshold, on=False)
            label = f"Nach fünf Minuten unter {threshold} W ausschalten"
        else:
            raise ValueError()
        return dict(mode=mode, device=dev, label=label, serial=permit.serial,
                    epoch=permit.epoch, **params)

    def group(self, p, s, name):
        if not name or name not in self.h.manual_scenes(p, s):
            raise ValueError()
        scene = self.h.items(p, "scene")[name]
        rights = self.d.rights
        stamps = [rights.browser(p, s, "wled", self.d.wled.get(p, step["device"])).serial
                  for step in scene["steps"]]
        return scene, stamps

    async def request(self, p, s, a, *, permit=None):
        verb, value = a["verb"], a["value"]
        dev = c.token(value["device"], 64)
        if verb in SETUP:
            store = c.flag(value.get("store", False))
            name, room = self.setup(p, s, dev)
            unit = self.h.items(p, self.kind).get(dev)
            options, extra = self.pair_options(value, dev, unit)
            if (verb == "pair") == bool(unit):
                raise ValueError()
            if verb in ("unlock", "forgetPassword") and not unit["board"]["auth"]:
                raise ValueError()
            detail = {"pair": "Gerätekennung und Kanäle lokal prüfen und zuordnen. Kein Schaltbefehl.",
                      "unlock": "Passwort freigeben und Identität prüfen.",
                      "forgetPassword": "Passwort auf B1 löschen und zugehörige Regeln beenden.",
                      "remove": "Bindung, Bedienrechte und Regeln löschen. Schaltzustand bleibt unverändert."}[verb]
            if verb in ("pair", "unlock") and options.get("expected", {}).get("auth", True):
                detail += (" Passwort verschlüsselt auf B1 speichern." if store else
                           " Passwort nur für diese Laufzeit verwenden. Eine frühere Speicherung wird gelöscht.")
            detail = detail.replace("Passwort", self.credential) + extra
            draft = (verb, dev, (name, room, unit), (store, options, s["deviceGrant"]))
        elif verb == "tariff" and permit is None:
            c.fields(value, ("device", "rate"))
            r = self.get(p, dev)
            name, room = r["name"], r["room"]
            self.setup(p, s, r["id"])
            history = self.h.items(p, self.history_kind).get(dev)
            if history is None:
                raise ValueError()
            rate = None if value["rate"] is None else c.integer(value["rate"], 0, 10000)
            detail = ("Kostenanzeige ausschalten." if rate is None else
                      f"Alle erfassten Verbräuche mit {rate/10:g} ct/kWh schätzen".replace(".", ",") + ".")
            draft = (verb, dev, (r, history.get("tariff"), rate), s["deviceGrant"])
        else:
            r = self.get(p, dev)
            name, room = r["name"], r["room"]
            if verb == "pause":
                self.d.require_owner_session(p, s)
                with self.d.db:
                    self.h.drop(p, self.rule_kind, dev)
                    self.h.changed(p)
                return {"text": f"{self.title}-Regel beendet."}
            permit = permit or self.d.rights.browser(p, s, self.kind, r)
            self.check(p, r, permit)
            if verb == "rule":
                if permit.channel != "browser":
                    raise ValueError()
                c.fields(value, ("device", "mode", "at", "on", "watts"))
                params = await self.validate_rule(p, r, permit, value)
                detail = params["label"] + ". Bisherige Regel ersetzen, bis zum Widerruf aktiv. Nur geeignete Verbraucher anschließen."
            elif verb == "read":
                c.fields(value, ("device",))
                return {"text": await self.command(p, r, permit)}
            elif verb == "dim" and self.dimmable(r):
                c.fields(value, ("device", "brightness", "scene"))
                brightness = c.integer(value["brightness"], 1, 100)
                group = None
                detail = f"Einschalten und auf {brightness} % dimmen."
                if value.get("scene"):
                    if permit.channel != "browser":
                        raise ValueError()
                    group = self.group(p, s, value["scene"])
                    from ..automation import description
                    detail += "\nDanach WLED-Szene ausführen · Teilerfolg möglich\n" + description(group[0])
                params = (brightness, group)
            elif verb == "set" and r["switchable"]:
                c.fields(value, ("device", "on"))
                params = c.flag(value["on"])
                detail = ("Einschalten" if params else "Ausschalten") + ". Angeschlossenen Verbraucher prüfen."
            else:
                raise ValueError()
            draft = (verb, dev, (r, params), permit)
        token = secrets.token_urlsafe(24)
        s["deskPending"] = (p, token, time.monotonic()+60, self.kind,
                            (self.d.policy.view(p)["epoch"], draft), self.d.revision.get(p, 0))
        return dict(token=token, sensitive=True,
                    preview=f"{p} · {self.title} · {name} · {room} · {dev[:8]}\n{detail}")

    async def commit(self, p, s, payload, auth):
        epoch, (verb, dev, prior, authorization) = payload
        authority.credentials(self.d.front, auth.get("code", ""))
        if self.d.policy.view(p)["epoch"] != epoch or s.get("project") != p or s.get("private"):
            raise ValueError()
        if verb in SETUP:
            store, options, grant = authorization
            def verify():
                if (s.get("deviceGrant") is not grant or epoch != self.d.policy.view(p)["epoch"] or
                        (*self.setup(p, s, dev), self.h.items(p, self.kind).get(dev)) != prior):
                    raise ValueError()
            verify()
            if dev in self.busy:
                raise authority.Denied(f"{self.title} ist gerade belegt.")
            if verb == "forgetPassword":
                self.forget_secret(p, dev, prior[2])
                for key in list(self.samples):
                    if key[:2] == (p, dev):
                        del self.samples[key]
                with self.d.db:
                    for r in self.rows(p):
                        if r["id"] == dev:
                            self.h.drop(p, self.rule_kind, r["device"])
                    self.h.changed(p)
                return {"text": f"{self.title} · {self.credential} entfernt."}
            if verb == "remove":
                with self.d.db:
                    self.remove(p, dev)
                    self.h.changed(p)
                return {"text": f"{self.title} getrennt. Das Gerät bleibt im Verzeichnis."}
            password = auth.get("password", "")
            if not isinstance(password, str) or len(password) > 128:
                raise ValueError()
            previous = prior[2]
            if store and not password:
                raise authority.Denied(f"{self.credential} eingeben oder Speichern abwählen.")
            self.busy.add(dev)
            try:
                self.verify_identity(dev, auth, options)
                result = await rpc.call(self.kind, "inspect", id=dev,
                                        board=previous["board"] if previous else None, password=password, **options)
                verify()
            finally:
                self.busy.discard(dev)
            shape = {k: "on" in v for k, v in result["values"].items()}
            if previous and (shape != previous["channels"] or result["board"] != previous["board"]):
                raise ValueError()
            unit = previous or dict(board=result["board"], channels=shape, incarnation=secrets.token_hex(16))
            with self.d.db:
                self.h.put(p, self.kind, dev, unit)
                self.h.changed(p)
            if store:
                # Replace a previous credential in one transaction, only after
                # authenticated inspection of the same device and channels.
                with self.d.rights.db as db:
                    db.execute("INSERT OR REPLACE INTO shelly_credentials VALUES(?,?,?)",
                               (*self.vault_key(p, dev, unit), password))
                self.credentials.pop((p, dev), None)
            else:
                self.forget_secret(p, dev, unit)
                if password:
                    self.credentials[p, dev] = password
            note = "Als Admin direkt bedienbar." if self.d.device_admin(p, s) else "Bedienung einzeln freigeben."
            return {"text": f"{self.title} {unit['board']['gen']} · {len(shape)} Kanäle. {note}"}
        if verb == "tariff":
            r, old, rate = prior
            self.setup(p, s, r["id"])
            history = self.h.items(p, self.history_kind).get(dev)
            if (history is None or s["deviceGrant"] is not authorization or self.get(p, dev) != r
                    or history.get("tariff") != old):
                raise ValueError()
            history["tariff"] = rate
            with self.d.db:
                self.h.put(p, self.history_kind, dev, history)
            return {"text": "Kostenanzeige aktualisiert."}
        r, params = prior
        permit = authorization
        self.check(p, r, permit)
        if verb == "rule":
            if await self.validate_rule(p, r, permit, params) != params:
                raise ValueError()
            with self.d.db:
                self.h.put(p, self.rule_kind, dev, dict(params, ref=secrets.token_hex(12)))
                self.h.changed(p)
                self.h.event(p, r["name"] + " · " + params["label"])
            return {"text": f"{self.title}-Regel aktiviert."}
        if verb == "dim":
            brightness, group = params
            def check_group():
                if group and self.group(p, s, group[0]["name"]) != group:
                    raise ValueError()
            text = await self.command(p, r, permit, True, brightness=brightness, together=check_group)
            if group:
                try:
                    check_group()
                    result = await self.h.play(p, s, group[0]["name"])
                    text += " · " + result["text"]
                except FAIL:
                    text += " · WLED-Szene nicht bestätigt."
            return {"text": text}
        return {"text": await self.command(p, r, permit, params)}

    async def command(self, p, r, permit, on=None, guard=None, below=None, *, brightness=None, together=None):
        ident, dev = r["id"], r["device"]
        def verify():
            self.check(p, r, permit)
            if guard:
                guard()
            if together:
                together()
        verify()
        if ident in self.busy:
            raise authority.Denied(f"{self.title} ist gerade belegt.")
        self.busy.add(ident)
        try:
            args = dict(id=ident, board=r["board"], password=self.secret(p, r))
            if on is None:
                result = await rpc.call(self.kind, "inspect", **args)
            else:
                if not r["switchable"]:
                    raise ValueError()
                if brightness is not None:
                    if not self.dimmable(r) or not on:
                        raise ValueError()
                    args["brightness"] = c.integer(brightness, 1, 100)
                ticket = await rpc.call(self.kind, "prepare", key=r["key"], on=c.flag(on), **args)
                verify()
                if {k: "on" in v for k,v in ticket["values"].items()} != r["channels"]:
                    raise ValueError()
                latest = ticket["values"][r["key"]]
                if brightness is not None and "brightness" not in latest:
                    raise ValueError()
                if below is not None and (not latest["on"] or latest["fault"] or
                                          "watts" not in latest or latest["watts"] >= below):
                    raise ValueError()
                if not guard:
                    self.h.hold(p, dev)
                result = await rpc.call(self.kind, "apply", ticket=ticket["ticket"])
            verify()
            if result["board"] != r["board"] or {k: "on" in v for k,v in result["values"].items()} != r["channels"]:
                raise ValueError()
            value = result["values"][r["key"]]
            if on is not None and value["on"] is not on:
                raise ValueError()
            # Do not publish sibling readings under a single-output grant.
            self.samples[p, ident, r["key"]] = (time.monotonic(), r["incarnation"], value)
            if brightness is not None and value.get("brightness") != brightness:
                raise authority.Denied("Dimmwert nicht bestätigt. Bitte Status lesen und Szene prüfen.")
            if "wh" in value and not value["fault"]:
                history = self.h.items(p, self.history_kind).get(dev, {})
                energy.record(history, value, self.h.clock())
                with self.d.db:
                    self.h.put(p, self.history_kind, dev, history)
            if on is not None:
                with self.d.db:
                    self.h.event(p, r["name"] + " · " + (f"{brightness} %" if brightness else ("Ein" if on else "Aus")))
            return r["name"] + " · " + display(value)
        except FAIL:
            self.samples.pop((p, ident, r["key"]), None)
            raise
        finally:
            self.busy.discard(ident)

    async def loop(self):
        # A slow or unreachable plug must never delay the lighting rule engine.
        while self.h.enabled and self.d.discovery.enabled and self.d.adapters.enabled and self.d.automation:
            try:
                projects = self.d.db.execute(
                    "SELECT DISTINCT project FROM house_data WHERE kind=?", (self.rule_kind,)).fetchall()
                for (p,) in projects:
                    if self.h.auto(p) >= 3:
                        await self.tick(p)
            except FAIL:
                pass
            await asyncio.sleep(5)

    async def tick(self, p):
        for dev, rule in self.h.items(p, self.rule_kind).items():
            try:
                self.check_rule(p, dev, rule)
                r = self.get(p, dev)
                if not self.unlocked(p, r) or r["id"] in self.busy:
                    continue
                await self.run_rule(p, r, rule)
            except FAIL:
                self.edges[p, dev] = (time.monotonic(), None, rule["ref"])
                try:
                    self.check_rule(p, dev, rule)
                except FAIL:
                    if self.h.items(p, self.rule_kind).get(dev) == rule:
                        with self.d.db:
                            self.h.drop(p, self.rule_kind, dev)
                            self.h.event(p, f"{self.title}-Regel beendet · Freigabe prüfen")

    def check_rule(self, p, dev, rule):
        r = self.get(p, dev)
        permit = self.d.rights.automatic(p, self.kind, r)
        if (self.h.auto(p) < 3 or permit.serial != rule["serial"] or permit.epoch != rule["epoch"]
                or self.h.items(p, self.rule_kind).get(dev) != rule):
            raise ValueError()
        return permit

    async def run_rule(self, p, r, rule):
        dev = r["device"]
        permit = self.check_rule(p, dev, rule)
        clock = self.h.clock()
        day = clock.date().isoformat()
        def valid():
            self.check_rule(p, dev, rule)
        if rule["mode"] == "daily":
            if clock.strftime("%H:%M") != rule["at"] or rule.get("last") == day:
                return
        else:
            now = time.monotonic()
            last, since, ref = self.edges.get((p, dev), (-100, None, ""))
            if ref == rule["ref"] and now-last < 30:
                return
            if ref != rule["ref"] or now-last > STALE:
                since = None
            await self.command(p, r, permit, guard=valid)
            value = self.sample(p, r)
            if (rule["mode"] != "standby" or not value.get("on") or value["fault"]
                    or "watts" not in value or value["watts"] >= rule["watts"] or self.h.held(p, dev)):
                since = None
            elif since is None:
                since = now
            self.edges[p, dev] = (now, since, rule["ref"])
            if since is None or now-since < 300 or rule.get("last") == day:
                return
        # Reserve once before sending. Never replay a switch after timeout or restart.
        rule["last"] = day
        with self.d.db:
            self.h.put(p, self.rule_kind, dev, rule)
        def guard():
            valid()
            if self.h.held(p, dev) or (rule["mode"] == "daily" and
                    self.h.clock().strftime("%H:%M") != rule["at"]):
                raise ValueError()
        try:
            await self.command(p, r, permit, rule["on"], guard=guard, below=rule.get("watts"))
        except FAIL:
            with self.d.db:
                self.h.event(p, r["name"] + " · Automatik ausgelassen oder unbestätigt")


class Shelly(ChannelController):
    """Shelly Gen2–4 channel adapter."""
