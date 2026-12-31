"""Owner grants are short-lived and scoped. A higher autonomy level never enables a sensor."""

import time
from dataclasses import dataclass

from .. import authority, vision
from . import config, detect


@dataclass(frozen=True)
class Scope:
    sid: str
    project: str
    epoch: int
    generation: int


@dataclass(frozen=True)
class Grant:
    scope: Scope
    device: str
    flags: frozenset
    cap: int
    target: str
    end: float
    room: str = ""
    quiet: tuple = (22, 7)
    maximum: int = 2
    linger: int = 10
    admin: object = None


MANUAL = frozenset({"video", "listen", "talk", "ptz"})


def permitted(desk, p, selected, cap, *, admin=None):
    level = authority.level(cap)
    for flag in selected:
        if admin and selected <= MANUAL:
            if level < config.FLAGS[flag]:
                raise ValueError()
        else:
            desk.policy.require(p, "cameras", config.FLAGS[flag], level)
    if "detect" in selected:
        if not vision.enabled():
            raise ValueError()
        desk.policy.require(p, "vision", 2, level)
    if "face" in selected:
        desk.policy.require(p, "speakers", 3, level)
    for flag in selected.intersection(("presence", "locate", "link", "events", "face", "chime")):
        desk.policy.require(p, "vision", config.FLAGS[flag], level)
    for flag in selected.intersection(
        ("wake", "identify", "answer", "follow", "notify", "announce", "link", "events", "chime")
    ):
        if not desk.automation:
            raise ValueError()
        desk.policy.require(p, "rules", config.FLAGS[flag], level)


def grant(desk, scope, device, args, *, admin=None):
    if args["id"] != device["id"]:
        raise ValueError()
    flags = frozenset(config.flags(args["flags"], device["allow"]))
    cap, target = args["cap"], args.get("target", "Person")
    if target not in detect.LABELS:
        raise ValueError()
    if not flags <= MANUAL:
        admin = None
    permitted(desk, scope.project, flags, cap, admin=admin)
    interval = args.get("quiet", [22, 7])
    maximum = args.get("maximum", 2)
    linger = args.get("linger", 10)
    if (
        not isinstance(interval, list)
        or len(interval) != 2
        or any(type(h) != int or not 0 <= h <= 23 for h in interval)
        or type(maximum) != int
        or not 1 <= maximum <= 10
        or type(linger) != int
        or not 1 <= linger <= 60
    ):
        raise ValueError()
    return Grant(
        scope,
        device["id"],
        flags,
        cap,
        target,
        time.monotonic() + 900,
        device.get("room", device["id"]),
        tuple(interval),
        maximum,
        linger,
        admin,
    )


class Follow:
    """Lock one stable target. Losing it or reaching the travel budget disarms movement."""

    def __init__(self, target):
        self.target, self.lock = target, None
        self.remaining, self.next = 12, 0
        self.armed = True

    def step(self, items, now):
        if not self.armed:
            return None
        matches = [o for o in items if o["label"] == self.target and o["hits"] >= 2 and o["score"] >= 0.65]
        if self.lock is None:
            if len(matches) != 1:
                return None
            self.lock = matches[0]["id"]
        if len(matches) != 1 or matches[0]["id"] != self.lock or not self.remaining:
            self.armed = False
            return "stop"
        if now < self.next:
            return None
        left, top, right, bottom = matches[0]["box"]
        x, y = (left + right) / 2 - 0.5, (top + bottom) / 2 - 0.5
        if max(abs(x), abs(y)) < 0.17:
            return None
        self.remaining -= 1
        self.next = now + 1.5
        if abs(x) > abs(y):
            return "right" if x > 0 else "left"
        return "down" if y > 0 else "up"
