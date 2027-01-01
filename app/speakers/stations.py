"""Renewable audio grants. Optional observation leases are bounded and never persisted."""

import asyncio
import json
import os
import re
import time

import aiohttp

from .. import authority, device_admin
from ..cameras import hub as cameras, policy, situations
from . import inputs
from .profiles import MODEL

STATION = "voice-station"
FLAGS = ("listen", "wake", "identify", "talk", "answer")
RETRY = (ValueError, KeyError, TypeError, OSError, RuntimeError, aiohttp.ClientError)


class Stations:
    def __init__(self, speakers):
        self.h = speakers
        self.config = None
        self.tasks = set()
        self.status = {}
        self.last_device = 0
        self.observation_end = 0
        self.binding = os.getenv("B1_STATION_BIND", "")
        self.device = os.getenv("B1_AUDIO_BIND", "")

    def check_policy(self, cfg):
        h = self.h
        p = cfg["project"]
        level = 4 if cfg["resume"] else 3
        if not h.available or h.front.remote or not h.front.desk.automation or not h.vault.protected:
            raise ValueError()
        desk = h.front.desk
        if cfg["epoch"] != desk.policy.view(p)["epoch"] or cfg["model"] != MODEL:
            raise ValueError()
        desk.policy.require(p, "speakers", level)
        desk.policy.require(p, "rules", level)
        sources = cfg["sources"]
        if not isinstance(sources, dict) or not 1 <= len(sources) <= 5 or type(cfg["resume"]) is not bool:
            raise ValueError()
        if sum(k != "device" for k in sources) > 4:
            raise ValueError()
        for source, cap in sources.items():
            if authority.level(cap) < 3:
                raise ValueError()
            desk.policy.require(p, "speakers", cap)
            if source == "device":
                if not self.device or cfg["audio"] != self.device:
                    raise ValueError()
            elif source.startswith("cam/") and h.front.rooms.enabled:
                if cfg["resume"] and (
                    cfg["binding"] != self.binding or not re.fullmatch("[a-f0-9]{64}", self.binding)
                ):
                    raise ValueError()
                policy.permitted(desk, p, frozenset(FLAGS), cap)
                desk.policy.require(p, "cameras", level)
            else:
                raise ValueError()

    def valid(self):
        try:
            self.check_policy(self.config)
            return True
        except (ValueError, KeyError, TypeError):
            return False

    def stop(self, keep=False):
        self.config = None
        self.observation_end = 0
        self.status.clear()
        self.last_device = 0
        for task in self.tasks:
            task.cancel()
        if not keep:
            with self.h.vault.db:
                self.h.vault.db.execute("DELETE FROM station")

    def device_alive(self):
        if self.config and "device" in self.config["sources"]:
            self.status["device"] = "Verbunden"
            self.last_device = time.monotonic()

    def expire(self, now):
        if "device" in self.status and now - self.last_device > 8:
            self.status["device"] = "ALSA wartet"

    def load(self):
        row = self.h.vault.db.execute("SELECT grant_json FROM station WHERE slot=1").fetchone()
        if row:
            try:
                cfg = json.loads(row[0])
                if cfg["resume"] is not True or "observe" in cfg:
                    raise ValueError()
                self.check_policy(cfg)
                self.install(cfg, STATION)
            except (ValueError, TypeError, KeyError):
                self.stop()

    async def activate(self, sid, p, data):
        if data.get("consent") is not True:
            raise ValueError()
        h = self.h
        grant = dict(
            project=p,
            epoch=h.front.desk.policy.view(p)["epoch"],
            sources=data["sources"],
            resume=data.get("resume", False),
            binding=self.binding,
            audio=self.device,
            model=MODEL,
        )
        self.check_policy(grant)
        generation = h.input_generation(p)
        observe = data.get("observe", {})
        if not isinstance(observe, dict) or not observe.keys() <= grant["sources"].keys():
            raise ValueError()
        if observe:
            if data.get("observationConsent") is not True:
                raise ValueError()
            for source, opts in observe.items():
                if (
                    not source.startswith("cam/")
                    or grant["sources"][source] != 4
                    or not isinstance(opts, dict)
                    or not opts.keys() <= {"features", "quiet", "maximum", "linger", "target"}
                ):
                    raise ValueError()
                features = opts["features"]
                if (
                    not isinstance(features, list)
                    or not features
                    or not set(features) <= situations.FEATURES
                    or len(features) != len(set(features))
                ):
                    raise ValueError()
                for tool in ("speakers", "rules", "cameras", "vision"):
                    h.front.desk.policy.require(p, tool, 4)
            grant["observe"] = observe
        people = list(h.vault.profiles(p))
        if not any(v.level for v in people):
            raise ValueError()
        if any(s.startswith("cam/") for s in grant["sources"]):
            inventory = await cameras.request("inventory", p)
            for source, cap in grant["sources"].items():
                if source != "device":
                    self.grant(grant, source, cap, inventory, preflight=True)
        if (await h.worker("speaker-ready", b""))["model"] != MODEL:
            raise ValueError()
        if h.local(sid) != p or generation != h.input_generation(p):
            raise ValueError()
        device_admin.recheck(h.front, data)
        self.check_policy(grant)
        h.lock()
        h.front.rooms.revoke()
        if grant["resume"]:
            with h.vault.db:
                audio_only = {k: v for k, v in grant.items() if k != "observe"}
                h.vault.db.execute("INSERT INTO station VALUES(1,?)", (json.dumps(audio_only),))
        self.install(grant, sid)

    def install(self, cfg, sid):
        h = self.h
        self.config = cfg
        self.observation_end = time.monotonic() + 3600 if cfg.get("observe") else 0
        h.owner, h.project, h.epoch = sid, cfg["project"], cfg["epoch"]
        h.sources = set(cfg["sources"])
        if "browser" in inputs.load(h.vault.db, h.project):
            h.sources.add("browser")
        for source, cap in cfg["sources"].items():
            if source == "device":
                self.status[source] = "ALSA wartet"
                continue
            self.status[source] = "Startet"
            task = asyncio.create_task(self.run(cfg, source, cap))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    def scope(self):
        if not self.config:
            return None
        return policy.Scope(STATION, self.h.project, self.h.epoch, self.h.front.rooms.generation)

    def extras(self, cfg, source, preflight=False):
        if not preflight and self.observation_end <= time.monotonic():
            return {}
        return cfg.get("observe", {}).get(source, {})

    def channels(self, cfg, source, preflight=False):
        opts = self.extras(cfg, source, preflight)
        if not opts:
            return frozenset(FLAGS)
        for tool in ("speakers", "rules", "cameras", "vision"):
            self.h.front.desk.policy.require(cfg["project"], tool, 4)
        return frozenset(FLAGS + ("video", "detect")) | frozenset(opts["features"])

    def grant(self, cfg, source, cap, rows, preflight=False):
        matched = [d for d in rows if source == "cam/" + d["id"]]
        if len(matched) != 1:
            raise ValueError()
        scope = policy.Scope(STATION, cfg["project"], cfg["epoch"], self.h.front.rooms.generation)
        opts = self.extras(cfg, source, preflight)
        return policy.grant(
            self.h.front.desk,
            scope,
            matched[0],
            dict(**opts, id=matched[0]["id"], cap=cap, flags=sorted(self.channels(cfg, source, preflight))),
        )

    def check(self, grant):
        if (
            not self.config
            or not self.h.valid()
            or grant.scope.project != self.h.project
            or grant.scope.epoch != self.h.epoch
            or grant.scope.generation != self.h.front.rooms.generation
            or grant.end <= time.monotonic()
            or grant.scope.sid != STATION
            or grant.flags != self.channels(self.config, "cam/" + grant.device)
            or self.config["sources"].get("cam/" + grant.device) != grant.cap
        ):
            raise ValueError()

    async def run(self, cfg, source, cap):
        """Recheck the inventory and rights before each bounded connection, including renewals."""
        h = self.h
        rooms = h.front.rooms
        delay = 1
        while self.config is cfg and h.valid():
            stream = None
            since = time.monotonic()
            try:
                async with asyncio.timeout(12):
                    rows = await cameras.request("inventory", h.project)
                    grant = self.grant(cfg, source, cap, rows)
                    if self.config is not cfg:
                        return
                    self.check(grant)
                    if len(rooms.live) >= 4 or any(s.grant.device == grant.device for s in rooms.live):
                        raise ValueError()
                    if (await h.worker("speaker-ready", b""))["model"] != MODEL or self.config is not cfg:
                        raise ValueError()
                self.check(grant)
                if len(rooms.live) >= 4 or any(s.grant.device == grant.device for s in rooms.live):
                    raise ValueError()
                stream = cameras.Stream(rooms, grant, None)
                rooms.live[stream] = asyncio.current_task()
                self.status[source] = "Verbindet"
                await stream.run()
            except RETRY:
                pass
            finally:
                if stream:
                    rooms.live.pop(stream, None)
            if self.config is cfg:
                self.status[source] = "Erneuter Verbindungsversuch"
                if time.monotonic() - since > 30:
                    delay = 1
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
