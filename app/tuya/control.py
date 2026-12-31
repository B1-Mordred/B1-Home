"""Web side of the optional Tuya gateway. Only opaque IDs cross the directory."""

import asyncio
import secrets
import time
from pathlib import Path

from .. import authority
from ..nodes import catalog as c
from ..nodes import rpc
from ..shelly.control import FAIL, ChannelController
from .protocol import PROFILES, VIA, WIZARD


class Tuya(ChannelController):
    kind = "tuya"
    title = "Tuya"
    credential = "Local Key"

    def __init__(self, desk):
        super().__init__(desk)
        self.seen = {}
        self.stamp = None

    def rows(self, p):
        rows = super().rows(p)
        for row in rows:
            controls = row["board"].get("controls")
            if controls is not None:
                row["switchable"] = row["switchable"] and row["key"] in controls["switches"]
        return rows

    def dimmable(self, row):
        controls = row["board"].get("controls")
        return (row["switchable"] and super().dimmable(row)
                and (controls is None or controls["brightness"]))

    def current(self):
        return self.seen if self.stamp is not None and 0 <= time.monotonic() - self.stamp < 45 else {}

    def update_targets(self, seen):
        # The Web cache also feeds house rules. Dropping a route must invalidate
        # its measurements even if it comes back before the next monitor tick.
        units = {p: self.h.items(p, self.kind) for p in {k[0] for k in self.samples}} if seen else {}
        for cache, (_, incarnation, _) in list(self.samples.items()):
            project, ident, channel = cache
            target = seen.get(ident)
            unit = units.get(project, {}).get(ident)
            if unit and unit["incarnation"] == incarnation and target and target["ready"] and target["online"]:
                board = unit["board"]
                if (board.get("discovery") or board["fingerprint"]) == target["proof"]:
                    continue
            self.samples.pop(cache)
            self.edges.pop((project, c.digest([ident, channel])), None)
        self.seen, self.stamp = seen, time.monotonic()

    async def refresh(self):
        result = await rpc.call("tuya", "discover")
        rows = result["devices"]
        if not isinstance(rows, list) or len(rows) > 128:
            raise ValueError()
        seen = {}
        for row in rows:
            c.fields(row, ("id", "via", "profile", "ready", "auth", "online", "wizard", "proof"))
            ident = c.token(row["id"], 64)
            if ident in seen:
                raise ValueError()
            seen[ident] = dict(
                via=VIA[row["via"]],
                profile=PROFILES[row["profile"]],
                wizard=c.flag(row["wizard"]),
                proof=c.token(row["proof"], 64) if row["ready"] else None,
                online=c.flag(row["online"]),
                ready=c.flag(row["ready"]),
                auth=c.flag(row["auth"]),
            )
        self.update_targets(seen)

    async def discover(self):
        while self.d.discovery.enabled and self.d.adapters.enabled and not self.d.front.remote:
            try:
                if Path(rpc.SOCKETS[self.kind]).is_socket() and not self.d.policy.stopped:
                    await self.refresh()
                else:
                    self.update_targets({})
            except FAIL:
                # A busy gateway may miss a poll. Expired hints cannot vouch for a sample.
                if not self.current():
                    self.update_targets({})
            await asyncio.sleep(10)

    def directory(self, p, *, admin=None):
        """Show the confirmed profile only for a matching route in this project."""
        current = self.current()
        if not current:
            return {}
        units = self.h.items(p, self.kind)
        result = {}
        for ident, target in current.items():
            features = target["profile"]
            rule = "Zuordnung am Gateway prüfen"
            if target["ready"]:
                if ident not in units:
                    rule = "Kanäle einrichten"
                else:
                    board = units[ident]["board"]
                    if (board.get("discovery") or board["fingerprint"]) == target["proof"]:
                        rule = "Als Admin bedienen" if admin else "Kanäle einzeln freigeben"
                        features = PROFILES[board["profile"]]
            result[ident] = dict(via=target["via"], online=True if target["online"] else None,
                                 features=features, rule=rule)
        return result

    def state(self, p, s):
        result = super().state(p, s)
        if result:
            result["controlLevel"] = 4 if self.d.device_admin(p, s) else self.h.level(p)
        if result and result["setup"]:
            for ident, unit in self.h.items(p, self.kind).items():
                if ident in result["units"] and unit["board"].get("adjust"):
                    result["units"][ident]["adjust"] = unit["board"]["adjust"]
            labels = self.labels(p)
            result["targets"] = {key: v for key, v in self.current().items() if key in labels}
        return result

    def verify_identity(self, dev, auth, options):
        # The operator supplies the ID at confirmation. Never persist it in the desk.
        if options.get("expected", {}).get("wizard") and c.digest(["tuya", auth.get("identity")]) != dev:
            raise ValueError()

    def pair_options(self, value, dev, unit):
        if unit:
            return super().pair_options(value, dev, unit)
        c.fields(value, ("device", "store", "profile"))
        target = dict(self.current()[dev])
        target.pop("online")
        if not target["ready"] or (value.get("store") and not target["auth"]):
            raise ValueError()
        choice = value.get("profile")
        if (target["wizard"] and choice not in WIZARD) or (not target["wizard"] and choice is not None):
            raise ValueError()
        target["choice"] = choice
        profile = PROFILES[choice] if choice else target["profile"]
        return {"expected": target}, f"\n{target['via']} · {profile} · Zuordnung am Gerät prüfen."

    def check(self, p, r, permit):
        super().check(p, r, permit)
        if not permit.admin and self.h.level(p) < 3:
            raise ValueError()

    async def validate_rule(self, p, r, permit, value):
        previous = self.rule(p, r, value)
        revision = self.d.revision.get(p, 0)
        try:
            result = await rpc.call(self.kind, "verify", id=r["id"], board=r["board"])
            if result != {"valid": True}:
                raise ValueError()
        except FAIL:
            raise authority.Denied("Tuya-Gateway oder Zuordnung prüfen. Regel nicht gespeichert.") from None
        current = await super().validate_rule(p, r, permit, value)
        if previous != current or revision != self.d.revision.get(p, 0):
            raise ValueError()
        return current

    async def request(self, p, s, a, *, permit=None):
        if a["verb"] != "adjust":
            return await super().request(p, s, a, permit=permit)
        # Position and heating are restricted to a local, supervised owner action.
        if permit is not None:
            raise ValueError()
        data = c.fields(a["value"], ("device", "number"))
        row = self.get(p, data["device"])
        self.setup(p, s, row["id"])
        permit = self.d.rights.browser(p, s, self.kind, row)
        self.check(p, row, permit)
        cfg = row["board"]["adjust"]
        number = c.integer(data["number"], cfg["low"], cfg["high"])
        token = secrets.token_urlsafe(24)
        payload = (self.d.policy.view(p)["epoch"], ("adjust", row, number, (permit, s["deviceGrant"])))
        s["deskPending"] = (p, token, time.monotonic() + 60, self.kind, payload, self.d.revision.get(p, 0))
        note = "Fahrweg am Gerät prüfen." if cfg["field"] == "position" else "Heizbetrieb prüfen."
        return dict(
            token=token,
            sensitive=True,
            preview=f"{p} · Tuya · {row['name']} · {row['room']}\n{cfg['label']} auf {number} {cfg['unit']}. {note}",
        )

    async def commit(self, p, s, payload, auth):
        epoch, (verb, row, number, proof) = payload
        if verb != "adjust":
            return await super().commit(p, s, payload, auth)
        authority.credentials(self.d.front, auth.get("code", ""))
        permit, grant = proof
        ident = row["id"]

        def check():
            self.setup(p, s, ident)
            self.check(p, row, permit)
            if (
                s.get("deviceGrant") is not grant
                or epoch != self.d.policy.view(p)["epoch"]
                or permit.channel != "browser"
            ):
                raise ValueError()

        check()
        if ident in self.busy:
            raise ValueError()
        self.busy.add(ident)
        cache = (p, ident, row["key"])
        try:
            ticket = await rpc.call(
                self.kind,
                "prepare",
                id=ident,
                board=row["board"],
                key=row["key"],
                password=self.secret(p, row),
                number=number,
            )
            check()
            self.samples.pop(cache, None)
            result = await rpc.call(self.kind, "apply", ticket=ticket["ticket"])
            check()
            cfg = row["board"]["adjust"]
            value = result["values"][row["key"]]
            if result["board"] != row["board"] or value[cfg["field"]] != number:
                raise authority.Denied("Ziel noch nicht bestätigt. Am Gerät prüfen und Status erneut lesen.")
            self.samples[cache] = (time.monotonic(), row["incarnation"], value)
            text = f"{row['name']} · {cfg['label']} {number} {cfg['unit']}"
            with self.d.db:
                self.h.event(p, text)
            return {"text": text}
        finally:
            self.busy.discard(ident)
