"""Local personal identification for explicit typed commands, separate from owner login."""
import asyncio
from collections import deque
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets
import time


IDLE = 15 * 60


def appears_to_be_pin(value):
    return isinstance(value, str) and re.fullmatch(
        r"(?:(?:mein(?:e|er)? )?(?:persönlich(?:e|er) )?(?:code|pin)(?: ist)?[ :]+)?[0-9]{4}[ -]?[0-9]{4}",
        value.strip(), re.I) is not None


def digits(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}[ -]?[0-9]{4}", value):
        raise ValueError()
    return value.replace(" ", "").replace("-", "")


def profile(h, p, ident):
    from .personal import eligible
    person = next((v for v in h.vault.profiles(p) if v.ident == ident), None)
    if not eligible(h, p, person):
        raise ValueError()
    return person


@dataclass
class Access:
    subject: str
    binding: tuple
    revision: str
    channel: str
    until: float
    busy: bool = False


class Codes:
    def __init__(self, hub):
        self.h = hub
        self.failures = deque()
        self.deriving = asyncio.Lock()

    @property
    def db(self):
        return self.h.vault.db

    def rows(self, p):
        return self.db.execute("""SELECT c.id,c.salt,c.verifier,c.revision FROM personal_codes c
            JOIN profiles v ON v.id=c.id WHERE v.project=?""", (p,)).fetchall()

    def offer(self, p, person):
        if not person or person.role != "admin" or person.level != 4 or person.review:
            return None
        row = self.db.execute("SELECT revision FROM personal_codes WHERE id=?", (person.ident,)).fetchone()
        state = (self.h.serial, p, self.h.front.desk.policy.view(p)["epoch"], person.ident,
                 person.name, person.rights, self.h.direct_changes.get((p, person.ident), 0),
                 row[0] if row else "")
        return dict(active=bool(row), revision=hashlib.sha256(json.dumps(state).encode()).hexdigest())

    async def derive(self, p, value):
        # One random salt per project in the encrypted vault. A single slow
        # comparison covers every enrolled profile, without naming any of them.
        rows = self.rows(p)
        salt = rows[0][1] if rows else secrets.token_bytes(32)
        if any(row[1] != salt for row in rows):
            raise ValueError()
        result = await asyncio.to_thread(hashlib.scrypt, digits(value).encode("ascii"),
                                         salt=salt, n=32768, r=8, p=3, dklen=32, maxmem=67108864)
        if self.rows(p) != rows:
            raise ValueError()
        matches = [ident for ident, _, verifier, _ in rows if hmac.compare_digest(result, verifier)]
        return salt, result, matches

    async def change(self, sid, p, data):
        ident, pin = data["id"], data["pin"]
        h = self.h
        session = h.front.sessions[sid]

        def current():
            h.front.desk.require_owner_session(p, session)
            person = next((v for v in h.vault.profiles(p) if v.ident == ident), None)
            offer = self.offer(p, person)
            if (h.front.sessions.get(sid) is not session or data.get("confirm") is not True
                    or not offer or offer["revision"] != data.get("revision")):
                raise ValueError()

        current()
        if pin == "":
            with self.db:
                self.db.execute("DELETE FROM personal_codes WHERE id=?", (ident,))
            return
        profile(h, p, ident)
        normalized = digits(pin)
        if (self.deriving.locked() or normalized == str(h.front.login_key)
                or len(set(normalized)) == 1 or normalized in {"12345678", "87654321"}):
            raise ValueError()
        async with self.deriving:
            salt, verifier, matches = await self.derive(p, pin)
            current()
            profile(h, p, ident)
            if any(k != ident for k in matches):
                raise ValueError()
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO personal_codes VALUES(?,?,?,?)",
                                (ident, salt, verifier, secrets.token_hex(16)))

    def binding(self, p, owner, station=None):
        h = self.h
        h.front.desk.require_owner_session(p, owner)
        if (not h.available or h.enrollment or not h.vault.protected or h.front.desk.initiative.private(p)
                or h.front.desk.policy.limit(p, "speakers") != 4):
            raise ValueError()
        if station is not None:
            from .personal import private_station
            w = h.front.desk.world
            if (not private_station(station) or not w.displays.enabled or station["s"] is not owner
                    or station["p"] != p or station["epoch"] != w.epoch(p)
                    or time.monotonic() - station["last"] > 12 or not h.valid() or h.project != p
                    or "term/" + station["name"] not in h.sources):
                raise ValueError()
            w.displays.access(station)
            endpoint = (station["name"], station["identity"], station.get("sharing_revision", 0))
        else:
            endpoint = owner.get("deviceBrowser")
            if not endpoint:
                raise ValueError()
        return (p, h.front.desk.policy.view(p)["epoch"], owner["agent_id"], endpoint, h.serial)

    def verify(self, p, holder, owner, grant):
        if (not grant or holder.get("personalAccess") is not grant or time.monotonic() >= grant.until
                or self.binding(p, owner, None if holder is owner else holder) != grant.binding):
            raise ValueError()
        return self.current_profile(p, grant)

    def current_profile(self, p, grant):
        person = profile(self.h, p, grant.subject)
        if grant.revision != self.offer(p, person)["revision"]:
            raise ValueError()
        return person

    def close(self, holder):
        holder.pop("personalAttempt", None)
        old = holder.pop("personalAccess", None)
        if old:
            self.h.dialog.disconnect(old.channel)

    def status(self, p, holder, owner):
        try:
            self.binding(p, owner, None if holder is owner else holder)
        except ValueError:
            self.close(holder)
            return dict(available=False, unlocked=False)
        grant = holder.get("personalAccess")
        if grant:
            try:
                person = self.verify(p, holder, owner, grant)
            except ValueError:
                self.close(holder)
            else:
                return dict(available=True, unlocked=True, name=person.name,
                            revision=hashlib.sha256(grant.channel.encode()).hexdigest(),
                            remaining=max(0, int(grant.until - time.monotonic())))
        return dict(available=bool(self.rows(p)), unlocked=False)

    def matches(self, p, holder, owner, revision):
        state = self.status(p, holder, owner)
        return bool(state["unlocked"] and revision == state["revision"])

    async def request(self, p, holder, owner, data):
        if data == {"action": "lock"}:
            self.close(holder)
            return dict(unlocked=False)
        if data == {"action": "status"}:
            return self.status(p, holder, owner)
        if not isinstance(data, dict) or set(data) != {"action", "pin"} or data["action"] != "unlock":
            raise ValueError()
        self.close(holder)
        station = None if holder is owner else holder
        binding = self.binding(p, owner, station)
        now = time.monotonic()
        while self.failures and now - self.failures[0] >= 300:
            self.failures.popleft()
        if len(self.failures) >= 5 or self.deriving.locked():
            raise ValueError()
        self.failures.append(now)
        attempt = holder["personalAttempt"] = secrets.token_hex(16)
        async with self.deriving:
            _, _, matches = await self.derive(p, data["pin"])
            ident, = matches
            person = profile(self.h, p, ident)
            if (holder.get("personalAttempt") != attempt or self.binding(p, owner, station) != binding):
                raise ValueError()
            self.failures.pop()
            holder.pop("personalAttempt")
            holder["personalAccess"] = Access(ident, binding, self.offer(p, person)["revision"],
                                              "typed/" + secrets.token_hex(16), time.monotonic()+IDLE)
        return self.status(p, holder, owner)

    async def command(self, p, holder, owner, text, *, sid=""):
        from . import personal

        grant = holder.get("personalAccess")
        person = self.verify(p, holder, owner, grant)
        if grant.busy or not isinstance(text, str) or not 1 <= len(text) <= 500 or not text.isprintable():
            raise ValueError()
        if appears_to_be_pin(text):
            raise ValueError()
        grant.busy = True
        grant.until = time.monotonic() + IDLE
        try:
            source = "browser" if holder is owner else "term/" + holder["name"]
            ctx = personal.turn(self.h, p, person, source, grant.channel,
                                lambda: self.verify(p, holder, owner, grant),
                                self.h.direct_version, sid=sid, written=True)
            if holder is not owner:
                ctx.station = holder
                ctx.workspace = self.h.front.desk.world.displays.access(holder)[0] is not None
            def reminder():
                # An already requested timer may only post its fixed notice.
                # It never refreshes or restores the personal command session.
                if self.binding(p, owner, None if holder is owner else holder) != grant.binding:
                    raise ValueError()
                self.current_profile(p, grant)

            ctx.reminder = reminder
            ctx.booking = self.h.dialog.bookings.pop(self.h.dialog.key(ctx), None)
            reply = await personal.respond(ctx, text)
            ctx.check()
            if reply is None:
                return None
            result = {"text": reply, "personal": True}
            if ctx.screen:
                result["screen"] = ctx.screen
            if ctx.setting:
                result["setting"] = ctx.setting
            if ctx.nav:
                result["view"] = ctx.nav
            if ctx.character_changed:
                result["characterChanged"] = ctx.character_changed
            return result
        finally:
            grant.busy = False
