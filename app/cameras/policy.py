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


def permitted(desk, p, selected, cap):
    level = authority.level(cap)
    for flag in selected:
        desk.policy.require(p, "cameras", config.FLAGS[flag], level)
    if "detect" in selected:
        if not vision.enabled():
            raise ValueError()
        desk.policy.require(p, "vision", 2, level)
    for flag in selected.intersection(("wake", "identify", "answer", "follow", "notify", "announce")):
        if not desk.automation:
            raise ValueError()
        desk.policy.require(p, "rules", config.FLAGS[flag], level)


def grant(desk, scope, device, args):
    if args["id"] != device["id"]:
        raise ValueError()
    flags = frozenset(config.flags(args["flags"], device["allow"]))
    cap, target = args["cap"], args.get("target", "Person")
    if target not in detect.LABELS:
        raise ValueError()
    permitted(desk, scope.project, flags, cap)
    return Grant(scope, device["id"], flags, cap, target, time.monotonic() + 900)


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
