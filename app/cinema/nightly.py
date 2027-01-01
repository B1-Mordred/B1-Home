"""Per-source opt-in and nightly refresh. Only the web service schedules gateway calls."""

import asyncio
import contextlib
import secrets
import time
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import aiohttp

from .library import Problem, digest

SCHEMA = """CREATE TABLE IF NOT EXISTS cinema_catalogs(
 project TEXT, source TEXT, binding TEXT, secret TEXT, night INTEGER, attempted TEXT, started INTEGER,
 PRIMARY KEY(project,source));"""


def now():
    return datetime.now(ZoneInfo("Europe/Berlin"))


class Catalogs:
    def __init__(self, service):
        self.service = service
        self.d = service.d
        self.d.db.executescript(SCHEMA)
        self.worker = None
        self.cleanup = set()
        self.changing = asyncio.Lock()

    def permits(self, project):
        # Only for the private Unix socket, never part of a browser response.
        return {sid: (binding, key) for sid, binding, key in self.d.db.execute(
            "SELECT source,binding,secret FROM cinema_catalogs WHERE project=?", (project,))}

    def attempts(self, project):
        return dict(self.d.db.execute("SELECT source,started FROM cinema_catalogs WHERE project=?", (project,)))

    def settings(self, project):
        return {sid: (binding, night, digest(key)) for sid, binding, night, key in self.d.db.execute(
            "SELECT source,binding,night,secret FROM cinema_catalogs WHERE project=?", (project,))}

    def describe(self, project, entries, owner):
        configured = self.settings(project)
        seen = {}
        for row in entries:
            binding = row.pop("catalogBinding", "")
            if not binding or not owner:
                continue
            sid = row["id"]
            seen[sid] = (binding, configured.get(sid))
            saved, night, _ = configured.get(sid, ("", 0, ""))
            row["catalog"] = dict(enabled=saved == binding, night=bool(night and saved == binding),
                                  paused=not self.allowed(project))
        return seen

    def forget(self, project, sid, *, wiping=False):
        grant = self.permits(project).get(sid)
        if not grant:
            return
        with contextlib.nullcontext() if wiping else self.d.db:
            self.d.db.execute("DELETE FROM cinema_catalogs WHERE project=? AND source=?", (project, sid))
        if self.service.http:
            job = asyncio.create_task(self._remove(project, sid, *grant))
            self.cleanup.add(job)
            job.add_done_callback(self.cleanup.discard)
            return job

    async def _remove(self, project, sid, binding, secret):
        # Even if the gateway is down, the deleted key is no longer available.
        with contextlib.suppress(aiohttp.ClientError, OSError, ValueError):
            a = SimpleNamespace(project=project, voice="")
            await self.service._rpc(a, "catalogForget", source=sid, binding=binding, secret=secret)
            return True
        return False

    async def configure(self, a, args, recheck):
        async with self.changing:
            recheck()
            return await self._configure(a, args, recheck)

    async def _configure(self, a, args, recheck):
        if (set(args) != {"id", "enabled", "night"} or not isinstance(args["id"], str)
                or type(args["enabled"]) is not bool or type(args["night"]) is not bool
                or args["night"] and not args["enabled"] or not a.setup()
                or not self.d.manual_setup_eligible(a.project, a.session)):
            raise ValueError()
        p, sid = a.project, args["id"]
        shown = a.session.get("mediaCatalogs", {}).get(sid)
        if not shown:
            raise ValueError()
        expected, settings = shown
        current = await self.service._rpc(a, "setup", action="overview", scope="", args={})
        recheck()
        if (settings != self.settings(p).get(sid)
                or shown != a.session.get("mediaCatalogs", {}).get(sid)):
            raise Problem("Katalogfreigabe geändert. Bitte die Übersicht erneut öffnen.")
        if not current["online"] or not any(r["group"] == "sources" and r["type"] == "plex"
                and r["id"] == sid and r.get("catalogBinding") == expected for r in current["entries"]):
            raise Problem("Plex-Quelle geändert. Bitte die Übersicht erneut öffnen.")
        permit = self.permits(p).get(sid)
        cleanup = None
        if permit and (not args["enabled"] or permit[0] != expected):
            cleanup = self.forget(p, sid)
            permit = None
        if args["enabled"]:
            if not permit:
                secret = secrets.token_hex(32)
                await self.service._rpc(a, "catalogEnable", source=sid, binding=expected, secret=secret)
                try:
                    recheck()
                    if self.permits(p).get(sid):
                        raise Problem("Katalogfreigabe geändert. Bitte die Übersicht erneut öffnen.")
                except BaseException:
                    await self._remove(p, sid, expected, secret)
                    raise
            with self.d.db:
                if permit:
                    self.d.db.execute("UPDATE cinema_catalogs SET night=? WHERE project=? AND source=?",
                                      (int(args["night"]), p, sid))
                else:
                    self.d.db.execute("INSERT INTO cinema_catalogs VALUES(?,?,?,?,?,?,?)",
                                      (p, sid, expected, secret, int(args["night"]), "", 0))
        a.session["mediaCatalogs"].pop(sid, None)
        removed = await asyncio.shield(cleanup) if cleanup else True
        return {"paused": args["night"] and not self.allowed(p), "removed": removed}

    def allowed(self, project):
        d = self.d
        return (self.service.enabled and d.automation and not d.front.remote
                and not d.policy.stopped and not d.initiative.private(project)
                and d.policy.limit(project, "cinema") >= 3)

    async def tick(self):
        clock = now()
        if not 3 <= clock.hour < 5:
            return
        day = clock.date().isoformat()
        due = self.d.db.execute(
            "SELECT project,source,secret FROM cinema_catalogs WHERE night=1 AND attempted<?",
            (day,)).fetchall()
        for p, sid, key in due:
            if not self.allowed(p):
                continue
            epoch = self.d.policy.view(p)["epoch"]
            run = secrets.token_hex(16)
            a = SimpleNamespace(project=p, voice="")
            first, commit = True, False
            while self.allowed(p) and self.d.policy.view(p)["epoch"] == epoch:
                clock = now()
                if clock.date().isoformat() != day or not 3 <= clock.hour < 5:
                    return
                if first:
                    # Claim the night before the first request, including across restarts.
                    with self.d.db:
                        result = self.d.db.execute(
                            "UPDATE cinema_catalogs SET attempted=?,started=? WHERE project=? AND source=? "
                            "AND secret=? AND night=1 AND attempted<?", (day, int(time.time()), p, sid, key, day))
                    if result.rowcount != 1:
                        break
                elif not self.d.db.execute(
                    "SELECT 1 FROM cinema_catalogs WHERE project=? AND source=? AND secret=? AND night=1",
                    (p, sid, key)).fetchone():
                    break
                try:
                    res = await self.service._rpc(a, "catalogNight", source=sid, run=run,
                                                  first=first, commit=commit)
                except (aiohttp.ClientError, OSError, ValueError):
                    break
                if commit:
                    break
                first, commit = False, not res["pending"]
                await asyncio.sleep(0.1)

    async def loop(self):
        while True:
            await asyncio.sleep(60)
            await self.tick()

    async def shutdown(self):
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
            self.worker = None
        await asyncio.gather(*self.cleanup, return_exceptions=True)
