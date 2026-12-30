"""Short-lived observation metadata. No images, biometric matching or generated actions here."""

from collections import deque
from datetime import datetime
import math
import secrets
import time

from .. import personal
from . import detect

FEATURES = frozenset(("presence", "locate", "link", "events", "face", "chime"))
ROOM_ALERT = "Raumhinweis"
STALE = 5
RECENT = 900
LINK = 45
COOLDOWN = 120
OBJECTS = detect.LABELS[1:]


def quiet(interval, hour):
    start, end = interval
    if start > end:
        return hour >= start or hour < end
    return start <= hour < end


def validate(items):
    if not isinstance(items, list) or len(items) > 20:
        raise ValueError()
    for item in items:
        if (
            item["label"] not in detect.LABELS
            or type(item["hits"]) is not int
            or item["hits"] < 1
            or not 0 <= item["score"] <= 1
            or len(item["box"]) != 4
            or not all(0 <= v <= 1 for v in item["box"])
            or item["box"][0] >= item["box"][2]
            or item["box"][1] >= item["box"][3]
        ):
            raise ValueError()


def position(box):
    x, y, a, b = box
    return (
        ("links", "mittig", "rechts")[min(2, int(1.5 * (x + a)))]
        + " "
        + ("oben", "in der Mitte", "unten")[min(2, int(1.5 * (y + b)))]
    )


class Observation:
    """One camera lease. A broken feed must never be treated as an empty room."""

    def __init__(self, stream):
        self.stream = stream
        self.key = secrets.token_urlsafe(16)
        self.grant = stream.grant
        self.flags = stream.flags
        self.events = deque(maxlen=32)
        self.sightings = {}
        self.latencies = deque(maxlen=40)
        self.frames = deque(maxlen=40)
        self.last = None
        self.suppress_until = 0
        self.reset()

    def reset(self):
        # A volatile continuity marker, never a face or a person identifier.
        self.presence_epoch = object()
        self.ambiguous = None
        self.count = None
        self.candidate = None
        self.samples = 0
        self.since = self.occupied = None
        self.active = set()
        self.watched = False
        self.missing = None
        self.last_exit = None

    def clear(self):
        self.reset()
        self.events.clear()
        self.sightings.clear()
        self.frames.clear()
        self.latencies.clear()
        self.last = None

    def expire(self, now):
        if self.last is not None and now - self.last > STALE:
            self.reset()
            self.last = None
            self.frames.clear()
            self.latencies.clear()
        while self.events and now - self.events[0][0] > RECENT:
            self.events.popleft()
        if self.sightings:
            self.sightings = {k: v for k, v in self.sightings.items() if now - v[0] <= RECENT}

    def event(self, now, kind, text):
        self.events.append((now, kind, text))

    def update(self, items, now, hour, peers=(), ms=None):
        self.expire(now)
        validate(items)
        if self.last is None or now - self.last >= 2:
            self.presence_epoch = object()
        self.last = now
        self.frames.append(now)
        if ms is not None and isinstance(ms, (int, float)) and math.isfinite(ms) and 0 <= ms < 60000:
            self.latencies.append(ms)
        confirmed = [o for o in items if o["score"] >= 0.65 and o["hits"] >= 3]
        if "locate" in self.flags:
            labels = set()
            for item in sorted(confirmed, key=lambda o: -o["score"]):
                name = item["label"]
                if name in OBJECTS and name not in labels:
                    labels.add(name)
                    self.sightings[name] = (
                        now,
                        position(item["box"]),
                        round(item["score"] * 100),
                        sum(o["label"] == name for o in confirmed),
                    )
        if "presence" not in self.flags:
            return []
        count = sum(o["label"] == "Person" for o in confirmed)
        if count != 1 or sum(o["label"] == "Person" for o in items) != 1:
            self.presence_epoch = object()
        if count == 0 and any(o["label"] == "Person" for o in items):
            # Low-confidence detections provide no evidence for a departure.
            self.candidate = None
            self.samples = 0
            self.ambiguous = getattr(self, "ambiguous", None) or now
            if now - self.ambiguous > STALE:
                self.reset()
            return []
        self.ambiguous = None
        if self.candidate != count:
            self.candidate = count
            self.samples = 0
            self.since = now
        self.samples += 1
        if self.samples < (2 if count else 3) or now - self.since < (0.3 if count else 2):
            return []
        if self.count != count:
            old = self.count
            self.count = count
            if count and not old:
                self.occupied = now
                self.event(now, "entry", "Anwesenheit erkannt")
                if old == 0 and "link" in self.flags and count == 1:
                    exits = [
                        v
                        for v in peers
                        if v is not self
                        and "link" in v.flags
                        and v.grant.room != self.grant.room
                        and v.last_exit is not None
                        and v.count == 0
                        and v.last is not None
                        and now - v.last <= STALE
                        and 0 <= now - v.last_exit <= LINK
                    ]
                    if len(exits) == 1:
                        previous = exits[0]
                        # Resolve the source only when both leases are still visible to the reader.
                        self.event(now, "link", previous.key)
                        previous.last_exit = None
            elif not count and old:
                self.occupied = None
                self.last_exit = now if old == 1 else None
                self.event(now, "exit", "Keine Person mehr erkannt")
            elif count:
                self.event(now, "count", "Anzahl der erkannten Personen geändert")
        if "events" not in self.flags:
            return []
        conditions = {}
        if count and quiet(self.grant.quiet, hour):
            conditions["night"] = "Anwesenheit während der Ruhezeit"
        if count > self.grant.maximum:
            conditions["crowd"] = "Mehr Personen als eingestellt"
        if count and self.occupied is not None and now - self.occupied >= self.grant.linger * 60:
            conditions["linger"] = "Anwesenheit länger als eingestellt"
        target = self.grant.target
        if "locate" in self.flags and target in OBJECTS:
            if any(o["label"] == target for o in confirmed):
                self.watched = True
                self.missing = None
            elif self.watched and not any(o["label"] == target for o in items):
                if self.missing is None:
                    self.missing = now
                if now - self.missing >= 15:
                    conditions["missing"] = target + " seit 15 Sekunden nicht mehr im Bild"
        changed = [v for k, v in conditions.items() if k not in self.active]
        self.active = set(conditions)
        for text in changed:
            self.event(now, "unusual", text)
        if changed and now >= self.suppress_until:
            self.suppress_until = now + COOLDOWN
            return changed
        return []

    def events_for(self, visible):
        origins = {
            v.key: v.grant.room
            for v in visible
            if "link" in v.flags and v.grant.scope == self.grant.scope
        }
        for stamp, kind, value in reversed(self.events):
            if kind == "link":
                if value not in origins:
                    continue
                value = "Möglicher Wechsel aus " + origins[value]
            yield stamp, kind, value

    def view(self, now, visible=()):
        self.expire(now)
        g = self.grant
        span = self.frames[-1] - self.frames[0] if self.frames else 0
        return dict(
            room=g.room,
            device=g.device,
            count=self.count,
            online=self.last is not None,
            presence="presence" in self.flags,
            face="face" in self.flags,
            station=self.stream.socket is None,
            fps=round((len(self.frames) - 1) / span, 2) if span >= 1 else None,
            inferenceMs=round(sorted(self.latencies)[math.ceil(0.95 * len(self.latencies)) - 1])
            if self.latencies
            else None,
            sightings=[
                dict(label=k, seconds=int(now - t), position=pos, score=score, number=n)
                for k, (t, pos, score, n) in sorted(self.sightings.items(), key=lambda x: -x[1][0])
            ],
            events=[dict(seconds=int(now - t), kind=k, text=s) for t, k, s in self.events_for(visible)],
        )

    def single_person(self):
        people = [v for v in self.stream.seen if v["label"] == "Person"]
        return (
            self.count == 1
            and time.monotonic() - self.stream.updated < 2
            and len(people) == 1
            and people[0]["score"] >= 0.65
            and people[0]["hits"] >= 3
        )

    async def accept(self, items, ms=None):
        now = time.monotonic()
        hour = datetime.now(personal.ZONE).hour
        s = self.stream
        peers = observations(s.hub, self.grant.scope, now)
        changed = self.update(items, now, hour, peers, ms)
        if not changed:
            return
        s.check("events")
        # No room names, identities, or paths in the persistent project inbox.
        s.hub.desk.schedule.notify(
            self.grant.scope.project, ROOM_ALERT, "Ungewöhnliche Beobachtung. Unter Räume prüfen."
        )
        if (
            "chime" in self.flags
            and self.count
            and not quiet(self.grant.quiet, hour)
            and not s.hub.front.speakers.sound.muted()
            and not s.hub.front.speakers.busy
            and not (s.ear and (s.ear.recording or s.ear.processing))
        ):
            s.check("chime")
            await s.say("Ein neuer Raumhinweis liegt auf B1 vor.")


def observations(hub, scope, now):
    rows = []
    for s in tuple(hub.live):
        if s.grant.scope != scope or not FEATURES.intersection(s.flags):
            continue
        try:
            s.check("detect")
        except ValueError:
            continue
        s.scene.expire(now)
        rows.append(s.scene)
    return rows


def visible(hub, scope):
    now = time.monotonic()
    rows = observations(hub, scope, now)
    voices = hub.front.speakers
    if (
        voices.owner == scope.sid
        and voices.project == scope.project
        and voices.state(scope.sid) == "verified"
    ):
        station = voices.stations.scope()
        if station and station != scope:
            rows += observations(hub, station, now)
    return rows
