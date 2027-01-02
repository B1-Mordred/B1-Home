"""Project-local enrolment. mDNS metadata never supplies a name, permission or command."""

import asyncio
import secrets
from pathlib import Path

from .. import knowledge, storage
from ..discovery import active_projects, lan
from ..nodes import catalog as c
from . import protocol as v

MANUAL_ONLY = Path("/wled/manual-only")

SCHEMA = """
CREATE TABLE IF NOT EXISTS wled_excluded(mac_hash TEXT PRIMARY KEY);
"""
NUMBERS = (
    "eins",
    "zwei",
    "drei",
    "vier",
    "fünf",
    "sechs",
    "sieben",
    "acht",
    "neun",
    "zehn",
    "elf",
    "zwölf",
)


def address_label(number):
    return "leuchte " + (NUMBERS[number - 1] if number <= len(NUMBERS) else str(number))


def validate_label(lights, p, dev, name, room):
    name = v.name(name)
    room = v.name(room) if room else ""
    if any(
        row["device"] != dev and row["name"].casefold() == name.casefold()
        for row in lights.rows(p)
    ):
        raise ValueError()
    return name, room


class Onboarding:
    def __init__(self, lights):
        self.lights = lights
        self.db = lights.db
        self.db.executescript(SCHEMA)
        self.seen = {}
        self.status = "waiting"
        self.questions = {}
        self.announced = set()
        self.updating = asyncio.Lock()

    def active(self):
        return active_projects(self.lights.d.front)

    def forget(self, mac):
        self.db.execute(
            "INSERT OR IGNORE INTO wled_excluded VALUES(?)", (c.digest(mac),)
        )

    def allow(self, mac):
        self.db.execute("DELETE FROM wled_excluded WHERE mac_hash=?", (c.digest(mac),))

    def clear(self, p):
        for key in list(self.questions):
            if key[0] == p:
                del self.questions[key]

    def unbound(self):
        used = {row[0] for row in self.db.execute("SELECT mac FROM wled_lights")}
        excluded = {
            row[0] for row in self.db.execute("SELECT mac_hash FROM wled_excluded")
        }
        return [
            (entry, c.digest(mac) in excluded)
            for mac, entry in self.seen.items()
            if mac not in used
        ]

    def automatic(self):
        if not self.lights.d.automation:
            return False
        try:
            MANUAL_ONLY.lstat()
        except FileNotFoundError:
            return True
        except OSError:
            return False
        return False

    def enroll(self, p):
        if not self.automatic() or self.lights.level(p) < 2:
            return
        names = {r["name"].casefold() for r in self.lights.rows(p)}
        count = self.db.execute("SELECT COUNT(*) FROM wled_lights").fetchone()[0]
        for entry, blocked in self.unbound():
            if count >= 32:
                break
            if blocked:
                continue
            label = next(
                address_label(i) for i in range(1, 34) if address_label(i) not in names
            )
            r = {
                "project": p,
                "device": entry["device"],
                "board": entry["board"],
                "incarnation": secrets.token_hex(16),
                "scenes": {},
                "name": label,
                "room": "",
                "unnamed": True,
                "cap": 2,
                "maximum": 60,
            }
            with self.db:
                inserted = self.db.execute(
                    "INSERT OR IGNORE INTO wled_lights VALUES(?,?,?,?)",
                    (p, r["device"], r["board"]["mac"], c.dump(r)),
                ).rowcount
            if inserted:
                names.add(label)
                self.announced.discard(r["device"])
                count += 1
                self.lights.revision(p)
                self.lights.d.schedule.log(p, "WLED", label + " · automatisch erkannt")

    async def refresh(self):
        async with self.updating:
            if not self.lights.enabled or self.lights.d.front.remote:
                return
            try:
                report = await self.lights.call("wled", "discover")
                seen = {e["board"]["mac"]: e for e in report["found"]}
                if len(seen) > 32 or any(
                    e["device"] != "mdns-" + mac for mac, e in seen.items()
                ):
                    raise ValueError()
                self.status = report["status"]
            except knowledge.UNAVAILABLE:
                self.seen = {}
                self.status = "unavailable"
                return
            if not self.lights.enabled:
                return
            self.seen = seen
            projects = self.active()
            if seen and len(projects) == 1:
                self.enroll(next(iter(projects)))

    async def loop(self):
        while self.lights.enabled:
            try:
                await self.refresh()
            except storage.ERRORS:
                self.status = "unavailable"
            await asyncio.sleep(4)

    def state(self, p, devices, *, setup=False):
        level = self.lights.level(p)
        if not level and not setup:
            return {"status": "locked", "candidates": []}
        available = {r["device"]: r for r in devices}
        for row in self.lights.rows(p):
            if row["device"] not in available:
                continue
            item = available[row["device"]]
            entry = self.seen.get(row["board"]["mac"])
            item.update(
                catalogId=lan.key("wled", row["board"]["mac"]),
                room=row.get("room", ""),
                unnamed=row.get("unnamed", False),
                advertised=bool(entry),
                effectCount=row["board"]["effects"],
            )
            if entry:
                item.update(
                    available=entry["available"], changed=entry["board"] != row["board"]
                )
        choices = []
        if level >= 2 or setup:
            for entry, blocked in self.unbound():
                b = entry["board"]
                choices.append(
                    {
                        "device": entry["device"],
                        "catalogId": None if blocked else lan.key("wled", b["mac"]),
                        "pixels": b["pixels"],
                        "white": b["white"],
                        "blocked": blocked,
                    }
                )
        return {"status": self.status, "automatic": self.automatic(), "candidates": choices}

    def unnamed(self, p):
        return [
            r
            for r in self.lights.rows(p)
            if r.get("unnamed")
            and self.lights.level(p, r) >= 2
            and self.seen.get(r["board"]["mac"], {}).get("board") == r["board"]
        ]

    def assign(self, p, row, name, room):
        dev = row["device"]
        if row not in self.unnamed(p):
            raise ValueError()
        name, room = validate_label(self.lights, p, dev, name, room)
        row.update(name=name, room=room, unnamed=False)
        self.lights.invalidate(row)
        with self.db:
            self.db.execute(
                "UPDATE wled_lights SET body=? WHERE project=? AND device=?",
                (c.dump(row), p, dev),
            )
        self.lights.d.schedule.log(p, "WLED", "Name und Raum per Sprache zugeordnet")
