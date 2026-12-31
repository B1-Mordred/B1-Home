"""Valetudo speaker control. No motion leases and no queued device commands."""

import secrets
import time
from datetime import timedelta

from .. import authority
from ..nodes import catalog as c
from . import protocol as v

ACK_SECONDS = 45


def reached(clock, minutes, *, end=False):
    """During the autumn fold, start at the first occurrence and end at the last."""
    if clock.tzinfo is not None:
        first = clock.replace(hour=minutes // 60, minute=minutes % 60, second=0, microsecond=0, fold=0)
        last = first.replace(fold=1)
        if last.utcoffset() < first.utcoffset():
            return clock.timestamp() >= (last if end else first).timestamp()
    # A missing spring boundary takes effect with the first valid minute after it.
    return clock.hour * 60 + clock.minute >= minutes


def window(clock, rule):
    """Return local wall-time boundaries. The night belongs to its starting date."""
    start, end = rule["start"], rule["end"]
    started = reached(clock, start)
    ended = reached(clock, end, end=True)
    inside = started and not ended if start < end else started or not ended
    if not inside:
        return None
    day = clock.date() - timedelta(days=not started)
    return day.isoformat(), (day + timedelta(days=start > end)).isoformat()


def hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


class Audio:
    def __init__(self, vac):
        self.vac = vac
        self.pending = {}
        self.muted = {}
        self.faults = {}

    def reset(self, dev):
        self.pending.pop(dev, None)
        self.muted.pop(dev, None)
        self.faults.pop(dev, None)

    def grant(self, r):
        p = r["project"]
        if self.vac.level(p, r, True) != 4:
            raise authority.Denied("Für die Nachtruhe Automatik, Geräte, Smart Home, Sauger und Regeln auf Stufe 4 prüfen.")
        permit = self.vac.d.rights.automatic(p, "vacuum", r)
        return c.digest([permit.serial, permit.epoch])

    def allowed(self, r):
        try:
            return self.grant(r)
        except ValueError:
            return None

    def state(self, r):
        dev = r["device"]
        quiet = r.get("quiet")
        grant = self.allowed(r)
        return dict(previous=r.get("previousVolume"), pending=dev in self.pending,
                    relay=r.get("relay", False), canSchedule=bool(grant),
                    quiet=quiet and dict(start=quiet["start"], end=quiet["end"],
                                         active=quiet["grant"] == grant, muted=dev in self.muted))

    def settings(self, r, op, data, view):
        enable = c.flag(data["enabled"])
        if op == "relay":
            c.fields(data, ("device", "enabled"))
            return enable, ("Störungen an berechtigten Browsern anzeigen und bei aktivem Vorlesen "
                            "außerhalb der Ruhezeit einmal ansagen." if enable else
                            "Zusätzliche Störungsmeldungen beenden. Projekthinweise bleiben erhalten.")
        if not enable:
            c.fields(data, ("device", "enabled"))
            return None, "Nachtruhe beenden. Die Lautstärke bleibt unverändert."
        c.fields(data, ("device", "enabled", "start", "end"))
        start, end = (c.integer(data[k], 0, 1439) for k in ("start", "end"))
        if start == end:
            raise v.ActionBlocked("Beginn und Ende müssen verschieden sein.")
        if reason := v.block_reason("volume", view):
            raise v.ActionBlocked(reason)
        rule = dict(start=start, end=end, grant=self.grant(r))
        return rule, (f"Täglich {hhmm(start)}–{hhmm(end)} Uhr (Berlin) automatisch stummschalten. "
                      "Nur nach eigener bestätigter Stummschaltung wiederherstellen. "
                      "Gilt bis Widerruf oder Ablauf der Gerätefreigabe.")

    def configure(self, r, op, setting):
        dev = r["device"]
        if op == "quiet":
            if setting and all(r.get("quiet", {}).get(k) == v for k, v in setting.items()):
                return  # Keep both the current night and any manual override.
            pending = self.pending.get(dev)
            if pending and setting:
                raise v.ActionBlocked("Lautstärkemeldung abwarten.")
            if pending and not pending["permit"]:
                self.pending.pop(dev)
            self.muted.pop(dev, None)
        else:
            self.faults.pop(dev, None)
        if setting:
            r[op] = setting
        else:
            r.pop(op, None)
        self.vac.write(r)
        self.vac.revision(r["project"])

    def resolve(self, r, view, command):
        if r["device"] in self.pending:
            raise v.ActionBlocked("Lautstärkemeldung abwarten.")
        if command["action"] == "restore":
            c.fields(command, ("action",))
            if view.get("volume") != 0 or not r.get("previousVolume"):
                raise v.ActionBlocked("Keine vorherige Lautstärke für diesen stummen Sauger gespeichert.")
            value = r["previousVolume"]
        else:
            c.fields(command, ("action", "arg"))
            value = command["arg"]
        v.wire("volume", value, view)
        if value == view["volume"]:
            raise v.ActionBlocked("Diese Lautstärke ist bereits eingestellt.")
        return value

    async def send(self, r, view, value, clock, *, permit=None, night=None):
        p, dev = r["project"], r["device"]
        if (dev in self.pending or dev in self.vac.stopping or not self.vac.current(r)
                or not self.vac.available(p)):
            raise ValueError()
        v.wire("volume", value, view)
        quiet = r.get("quiet")
        if permit:
            permit.check(r, 3)
        elif not quiet or self.grant(r) != quiet["grant"]:
            raise ValueError()
        self.muted.pop(dev, None)
        if quiet and (slot := window(clock, quiet)):
            # One attempt per night, including after a timeout, restart or manual override.
            quiet["last"] = slot[0]
            with self.vac.db:
                self.vac.write(r)
        now = time.monotonic()
        attempt = self.pending[dev] = dict(before=view["volume"], target=value, time=now,
                                            changes=view["volumeChanges"], connection=view["connection"],
                                            permit=permit, night=night, generation=r["generation"])
        try:
            ack = await self.vac.transport(r, "volume", value=value, basis=view["volumeBasis"], until=now + 3)
            if self.pending.get(dev) is not attempt or not self.vac.current(r):
                raise ValueError()
            if permit:
                permit.check(r, 3)
            elif self.grant(r) != quiet["grant"]:
                raise ValueError()
            attempt["seq"] = ack["seq"]
        except BaseException:
            if self.pending.get(dev) is attempt:
                self.pending.pop(dev)
                with self.vac.db:
                    self.vac.event(r, "Lautstärke unbestätigt · keine Wiederholung")
            raise
        return f"Lautstärke {value} % gesendet · Rückmeldung ausstehend"

    def observe(self, r, view):
        dev = r["device"]
        attempt = self.pending.get(dev)
        if not attempt or "seq" not in attempt:
            return
        note = "Lautstärke unbestätigt · keine Wiederholung"
        valid = (time.monotonic() - attempt["time"] < ACK_SECONDS
                 and attempt["generation"] == r["generation"] and attempt["connection"] == view["connection"]
                 and view.get("volume") is not None)
        if valid:
            if permit := attempt["permit"]:
                permit.check(r, 3)
            elif not r.get("quiet") or self.grant(r) != r["quiet"]["grant"]:
                raise ValueError()
            if view["volumeChanges"] == attempt["changes"]:
                return
            if (view["volumeChanges"] == attempt["changes"] + 1 and view["seq"]["volume"] > attempt["seq"]
                    and view["volume"] == attempt["target"]):
                note = f"Lautstärke {view['volume']} % bestätigt"
                if not view["volume"]:
                    r["previousVolume"] = attempt["before"]
                    if attempt["night"]:
                        self.muted[dev] = (attempt["night"], view["connection"], view["volumeChanges"])
                with self.vac.db:
                    self.vac.write(r)
        self.pending.pop(dev)
        with self.vac.db:
            self.vac.event(r, note)

    async def tick(self, r, view, clock):
        dev = r["device"]
        self.observe(r, view)
        rule = r.get("quiet")
        if dev in self.pending or not rule:
            return
        if rule["grant"] != self.allowed(r) or v.block_reason("volume", view):
            self.muted.pop(dev, None)
            return
        slot = window(clock, rule)
        owner = self.muted.get(dev)
        if owner:
            night, connection, changes = owner
            if view["volume"] != 0 or connection != view["connection"] or changes != view["volumeChanges"]:
                self.muted.pop(dev)
            elif slot == night:
                return
            else:
                self.muted.pop(dev)
                # A jump over the end of a window must not unmute on a later day.
                if (not slot and clock.date().isoformat() == night[1]
                        and reached(clock, rule["end"], end=True)):
                    await self.send(r, view, r["previousVolume"], clock)
                return
        if slot and rule.get("last") != slot[0]:
            if view["volume"] == 0:
                rule["last"] = slot[0]
                with self.vac.db:
                    self.vac.write(r)
            else:
                await self.send(r, view, 0, clock, night=slot)

    def fault(self, r, view, clock):
        """Only fixed categories may reach the console. Never pass MQTT text to TTS."""
        dev = r["device"]
        kind = "robot" if view["state"] == "error" else "dock" if view["dock"] == "error" else None
        if not kind or not r.get("relay") or not self.vac.level(r["project"], r):
            self.faults.pop(dev, None)
            return
        now = time.monotonic()
        item = self.faults.get(dev)
        quiet = r.get("quiet")
        if not item or item["kind"] != kind:
            item = self.faults[dev] = dict(kind=kind, id=secrets.token_hex(16), since=now, speak=True)
        if view.get("call") or quiet and window(clock, quiet) or self.vac.d.life.quiet(r["project"]):
            item["speak"] = False
        item["at"] = now

    def notices(self, p, session, clock):
        if not self.faults or not session or session.get("private") or session.get("project") != p:
            return
        now = time.monotonic()
        for r in self.vac.rows(p):
            item = self.faults.get(r["device"])
            if (item and r.get("relay") and now - item["at"] < 8 and self.vac.level(p, r)
                    and self.vac.d.rights.allowed(p, session, "vacuum", r)):
                yield dict(id=item["id"], kind=item["kind"],
                            speak=(item["speak"] and now - item["since"] < 45 and self.vac.d.automation
                                   and self.vac.d.policy.limit(p, "speakers") >= 3
                                   and not (r.get("quiet") and window(clock, r["quiet"]))
                                   and not self.vac.d.life.quiet(p)))
