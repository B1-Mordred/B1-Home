"""Project-local lights. Direct reversible actions, separate owner-only management."""

import asyncio
import json
import os
import secrets
import time

from .. import authority, knowledge
from ..discovery import lan
from ..nodes import catalog as c
from ..nodes import rpc
from . import protocol as v
from .onboarding import Onboarding, validate_label

SCHEMA = """
CREATE TABLE IF NOT EXISTS wled_lights(
    project TEXT NOT NULL, device TEXT PRIMARY KEY, mac TEXT UNIQUE NOT NULL, body TEXT NOT NULL
);
"""
MANAGE = {
    "pair": "Leuchte zuordnen",
    "limit": "Grenzen ändern",
    "forget": "Zuordnung löschen",
    "capture": "Aktuelles Lichtbild speichern",
    "delete": "Lichtbild löschen",
    "schedule": "Szene einmalig starten",
}


class Lights:
    def __init__(self, desk):
        self.d, self.db = desk, desk.db
        self.db.executescript(SCHEMA)
        self.enabled = (
            os.getenv("B1_WLED_ENABLED", "true") == "true"
            and os.getenv("B1_WLED_READY") == "true"
            and not desk.front.remote
        )
        self.call = rpc.call
        self.live = set()
        self.pending = {}
        self.jobs = {}
        self.expires = {}
        self.stops = set()
        self.discovery = Onboarding(self)

    def rows(self, p):
        return [
            json.loads(r[0])
            for r in self.db.execute(
                "SELECT body FROM wled_lights WHERE project=? ORDER BY device", (p,)
            )
        ]

    def get(self, p, device):
        (r,) = [row for row in self.rows(p) if row["device"] == v.ident(device)]
        return r

    def level(self, p, r=None, auto=False, *, session=None):
        if (
            not self.enabled
            or self.d.front.remote
            or self.d.initiative.private(p)
            or (auto and not self.d.automation)
        ):
            return 0
        if not auto and session and self.d.device_admin(p, session):
            return r["cap"] if r else 4
        tools = ("wled", "nodes", "home") + (("rules",) if auto else ())
        return min(self.d.policy.limit(p, t, r["cap"] if r else 4) for t in tools)

    def state(self, p, *, setup=None):
        level = self.level(p, session=setup)
        result = {
            "enabled": self.enabled,
            "level": level,
            "devices": [
                {
                    "device": r["device"],
                    "name": r["name"],
                    "pixels": r["board"]["pixels"],
                    "white": r["board"]["white"],
                    "rgb": r["board"]["rgb"],
                    "slots": min(r["board"]["slots"], v.MAX_SEGMENTS),
                    "cap": r["cap"],
                    "maximum": r["maximum"],
                    "scenes": sorted(r["scenes"]),
                    "level": self.level(p, r, session=setup),
                    "control": self.d.rights.allowed(p, setup, "wled", r),
                    "auto": self.level(p, r, True),
                    "timer": self.expires.get(r["device"]),
                }
                for r in self.rows(p)
            ]
            if self.enabled and not self.d.initiative.private(p)
            else [],
        }

        manage = bool(setup and self.enabled and self.d.device_setup(p, setup))
        if manage:
            result["setup"] = True
        if setup and self.enabled and not self.d.initiative.private(p):
            result["groups"] = self.d.house.manual_scenes(p, setup)
        result["discovery"] = (
            self.discovery.state(p, result["devices"], setup=manage) if self.enabled else {}
        )
        return result

    def check(self, p, s, n, r=None, auto=False, *, permit=None):
        if permit:
            permit.check(r, n)
        if (
            ("browser" in s and not self.d.front.session_valid(s))
            or (
                "expiry" in s
                and not any(sess is s for sess in self.d.front.sessions.values())
            )
            or s.get("project") != p
            or s.get("private")
            or s.get("expiry", float("inf")) <= time.monotonic()
            or (not permit or permit.channel == "auto") and self.level(p, r, auto, session=s) < n
            or (r and self.get(p, r["device"]) != r)
        ):
            raise ValueError()
        if s.get("voice"):
            s["voice"]()

    def revision(self, p):
        self.d.revision[p] = self.d.revision.get(p, 0) + 1

    def cancel(self, dev):
        task = self.jobs.pop(dev, None)
        self.expires.pop(dev, None)
        if task and task is not asyncio.current_task():
            task.cancel()

    def invalidate(self, r):
        dev = r["device"]
        self.cancel(dev)
        self.pending.pop(dev, None)
        self.revision(r["project"])

    async def off(self, r):
        dev = r["device"]
        try:
            view = await self.call("wled", "off", device=dev, mac=r["board"]["mac"])
            if view["on"] is not False:
                raise ValueError()
            self.live.discard(dev)
            return "Aus bestätigt."
        except knowledge.UNAVAILABLE:
            return "Aus nicht bestätigt. Bitte direkt am Gerät prüfen."

    async def guarded_off(self, row, stamp):
        view = await self.call(
            "wled",
            "group_off",
            device=row["device"],
            mac=row["board"]["mac"],
            signature=c.digest(row["board"]),
            stamp=stamp,
            until=time.monotonic() + 2.5,
        )
        if view["on"] is not False:
            return False
        self.live.discard(row["device"])
        self.revision(row["project"])
        return True

    async def stop(self, p, device):
        r = self.get(p, device)
        self.invalidate(r)
        if not self.enabled or self.d.front.remote:
            raise ValueError()
        if hasattr(self.d, "house"):
            try:
                self.d.house.manual(p, r)
            except knowledge.UNAVAILABLE:
                pass
        answer = await self.off(r)
        self.d.schedule.log(p, "WLED", r["name"] + " · " + answer)
        return {"text": answer}

    def abort(self, p, force=False):
        self.discovery.clear(p)
        for r in self.rows(p):
            self.invalidate(r)
            if self.enabled and (force or r["device"] in self.live):
                try:
                    task = asyncio.get_running_loop().create_task(self.off(r))
                except RuntimeError:
                    continue
                self.stops.add(task)
                task.add_done_callback(self.stops.discard)

    def erase(self, p):
        self.abort(p)
        for row in self.rows(p):
            self.discovery.forget(row["board"]["mac"])
        self.db.execute("DELETE FROM wled_lights WHERE project=?", (p,))

    async def shutdown(self):
        for dev in list(self.jobs):
            self.cancel(dev)
        self.enabled = False
        self.discovery.questions.clear()
        self.pending.clear()
        if self.stops:
            await asyncio.gather(*tuple(self.stops), return_exceptions=True)

    async def inspect(self, r, capture=False):
        result = await self.call(
            "wled",
            "inspect",
            device=r["device"],
            mac=r["board"]["mac"],
            **({"capture": r["maximum"]} if capture else {}),
        )
        if result["board"] != r["board"]:
            raise ValueError()
        return result

    async def issue(self, p, s, r, plan, scheduled=False, *, permit):
        need = 4 if scheduled else 2
        dev = r["device"]
        self.check(p, s, need, r, scheduled, permit=permit)
        if dev in self.pending:
            raise ValueError()
        marker = object()
        self.pending[dev] = marker

        def valid():
            self.check(p, s, need, r, scheduled, permit=permit)
            if self.pending.get(dev) is not marker:
                raise ValueError()

        sent = False
        try:
            current = await self.inspect(r)
            valid()
            if s.get("group") and current["view"]["stamp"] != s["expected"]:
                raise ValueError()
            if current["busy"]:
                return {
                    "text": "WLED ist belegt oder meldet einen Fehler. Live-Daten, Nachtlicht und Playlist prüfen."
                }
            if "zones" not in plan and not current["view"]["on"]:
                return {"text": "Die Leuchte ist aus. Bitte zuerst eine Farbe wählen."}
            self.cancel(dev)
            self.live.add(dev)
            sent = True
            view = await self.call(
                "wled",
                "apply",
                device=dev,
                mac=r["board"]["mac"],
                signature=c.digest(r["board"]),
                stamp=current["view"]["stamp"],
                plan=plan,
                maximum=r["maximum"],
                until=time.monotonic() + 2.5,
            )
            valid()
            if not view["on"] or view["bri"] != plan["brightness"] * 255 // 100:
                raise ValueError()
            self.revision(p)
            self.d.schedule.log(p, "WLED", r["name"] + " · Licht bestätigt")
            if s.get("group"):
                s["confirmed"] = True
                s["appliedStamp"] = view["stamp"]
            elif not scheduled and hasattr(self.d, "house"):
                try:
                    observation = (
                        plan if not s.get("voice") or s.get("learnLight") else None
                    )
                    self.d.house.manual(p, r, observation)
                except knowledge.UNAVAILABLE:
                    self.d.schedule.log(
                        p, "WLED", "Lernen für diese Änderung übersprungen"
                    )
            return {"text": f"{r['name']} · {plan['brightness']} Prozent bestätigt."}
        except knowledge.UNAVAILABLE:
            if sent:
                self.d.schedule.log(p, "WLED", "Lichtbefehl unbestätigt")
                return {"text": "Änderung nicht bestätigt. Zustand am Gerät prüfen."}
            raise
        finally:
            if self.pending.get(dev) is marker:
                self.pending.pop(dev)

    def timer(self, r, minutes, plan=None):
        p, dev = r["project"], r["device"]
        permit = self.d.rights.automatic(p, "wled", r)
        self.cancel(dev)
        until = time.monotonic() + minutes * 60
        epoch = self.d.policy.view(p)["epoch"]

        async def run():
            try:
                await asyncio.sleep(minutes * 60)
                if (
                    self.jobs.get(dev) is not asyncio.current_task()
                    or time.monotonic() - until > 10
                    or epoch != self.d.policy.view(p)["epoch"]
                ):
                    return
                s = {"project": p}
                permit.check(r)
                self.check(p, s, 4 if plan else 3, r, True)
                if plan:
                    result = await self.issue(p, s, r, plan, True, permit=permit)
                    self.d.schedule.log(p, "WLED", result["text"])
                else:
                    await self.stop(p, dev)
            except knowledge.UNAVAILABLE:
                self.d.schedule.log(p, "WLED", "Zeitauftrag nicht bestätigt")
            finally:
                if self.jobs.get(dev) is asyncio.current_task():
                    self.cancel(dev)

        self.jobs[dev] = asyncio.create_task(run())
        self.expires[dev] = {
            "when": int(time.time()) + minutes * 60,
            "mode": "Szene" if plan else "Aus",
        }
        self.revision(p)
        return {
            "text": ("Szene" if plan else "Aus") + f" in {minutes} Minuten vorgemerkt."
        }

    async def manage(self, p, s, op, data):
        manage = op in ("pair", "limit", "forget") and self.enabled and self.d.device_setup(p, s)
        if not manage:
            self.check(p, s, 2)
        dev = v.ident(data["device"])
        r = None if op == "pair" else self.get(p, dev)
        detail = MANAGE[op] + " · " + dev
        plan = None
        if op in ("pair", "limit"):
            c.fields(data, ("device", "name", "room", "cap", "maximum"))
            label, room = validate_label(
                self, p, dev, data["name"], data.get("room", (r or {}).get("room", ""))
            )
            cap = authority.level(data.get("cap", (r or {}).get("cap", 2)))
            maximum = c.integer(
                data.get("maximum", (r or {}).get("maximum", 60)), 1, 100
            )
            if cap > self.level(p) and not manage:
                # A name or room edit must not silently lower an existing device ceiling.
                if not (r and cap <= r["cap"] and self.d.device_setup_eligible(p, s)):
                    raise ValueError()
            if op == "pair":
                info = await self.call("wled", "inspect", device=dev)
                board = info["board"]
                if self.db.execute(
                    "SELECT 1 FROM wled_lights WHERE device=? OR mac=?",
                    (dev, board["mac"]),
                ).fetchone():
                    raise ValueError()
                r = {"project": p, "device": dev, "board": board, "scenes": {}}
            r.update(name=label, room=room, unnamed=False, cap=cap, maximum=maximum)
            b = r["board"]
            detail += f" · {label} · {room or 'ohne Raum'} · {b['mac']} · {b['pixels']} Pixel · Stufe {cap} · maximal {maximum} %"
        elif op == "capture":
            self.check(p, s, 2, r)
            c.fields(data, ("device", "name"))
            label = v.name(data["name"])
            if label not in r["scenes"] and len(r["scenes"]) >= 12:
                raise ValueError()
            live = await self.inspect(r, True)
            snapshot = v.scene(live["scene"], r["board"], r["maximum"])
            r["scenes"][label] = snapshot
            detail += (
                f" · {label} · WLED-Preset {live['view']['preset']} · "
                + v.describe(snapshot)
            )
        elif op == "delete":
            c.fields(data, ("device", "name"))
            detail += " · " + v.name(data["name"])
            del r["scenes"][data["name"]]
        elif op == "schedule":
            self.check(p, s, 4, r, True)
            c.fields(data, ("device", "name", "minutes"))
            plan = v.design(r, {"op": "scene", "name": data["name"]})
            minutes = c.integer(data["minutes"], 1, 180)
            detail += f" · {data['name']} in {minutes} Minuten · " + v.describe(plan)
        else:
            c.fields(data, ("device",))
        # A local scene edit leaves an active light alone, but invalidate()
        # also cancels pending operations and timers. Keep those protected.
        local_edit = op in ("capture", "delete") and self.d.device_admin(p, s)
        if (self.level(p) < 2 or op == "limit" and cap > self.level(p)) and (
            dev in self.live and not local_edit or dev in self.pending or dev in self.jobs
        ):
            raise authority.Denied("Diese Änderung würde das Licht anhalten. Zuerst den Auftrag beenden.")
        if manage:
            if not self.enabled or not self.d.device_setup(p, s):
                raise ValueError()
        else:
            self.check(p, s, 2)
        if op in ("pair", "limit"):
            detail += self.d.device_limit_note(cap, self.level(p))
        return r, plan, detail

    async def request(self, p, s, a, *, permit=None):
        op = a["verb"]
        data = json.loads(c.dump(a["value"]))
        if len(c.dump(data)) > 8192:
            raise ValueError()
        if op == "discover":
            c.fields(data, ())
            self.check(p, s, 1)
            await self.discovery.refresh()
            self.check(p, s, 1)
            return self.state(p, setup=s)
        if op in MANAGE:
            revision = self.d.revision.get(p, 0)
            r, plan, detail = await self.manage(p, s, op, data)
            if revision != self.d.revision.get(p, 0):
                raise ValueError()
            token = secrets.token_urlsafe(24)
            payload = {
                "op": op,
                "data": data,
                "proof": c.digest(r),
                "permit": self.d.rights.automatic(p, "wled", r) if op == "schedule" else None,
                "revision": revision,
            }
            s["deskPending"] = (
                p,
                token,
                time.monotonic() + 60,
                "wled",
                payload,
                revision,
            )
            return {"preview": p + " · " + detail, "token": token, "sensitive": True}
        dev = v.ident(data["device"])
        r = self.get(p, dev)
        if op == "cancel":
            c.fields(data, ("device",))
            self.check(p, s, 2, r)
            self.invalidate(r)
            return {"text": "Zeitauftrag verworfen."}
        if op in ("command", "timer"):
            permit = permit or self.d.rights.browser(p, s, "wled", r)
        self.check(p, s, 1, r, permit=permit)
        if op == "view":
            c.fields(data, ("device",))
            answer = await self.inspect(r)
            self.check(p, s, 1, r)
            view = answer["view"]
            label = (
                "an mit " + str(v.percent(view["bri"])) + " Prozent"
                if view["on"]
                else "aus"
            )
            return {
                "text": r["name"]
                + " ist "
                + label
                + (". WLED ist belegt." if answer["busy"] else ".")
            }
        if op == "timer":
            self.check(p, s, 3, r, True)
            c.fields(data, ("device", "minutes"))
            return self.timer(r, c.integer(data["minutes"], 1, 180))
        if op not in ("simulate", "command"):
            raise ValueError()
        c.fields(data, ("device", "command"))
        plan = v.design(r, data["command"])
        if op == "simulate":
            return {"text": "Vorschau ohne Schalten · " + v.describe(plan)}
        return await self.issue(p, s, r, plan, permit=permit)

    async def commit(self, p, s, saved, auth):
        authority.credentials(self.d.front, auth.get("code", ""))
        op = saved["op"]
        r, plan, _ = await self.manage(p, s, op, saved["data"])
        if saved["revision"] != self.d.revision.get(p, 0) or saved["proof"] != c.digest(
            r
        ):
            raise ValueError()
        if op == "schedule":
            saved["permit"].check(r)
            return self.timer(r, saved["data"]["minutes"], plan)
        dev = r["device"]
        self.invalidate(r)
        with self.db:
            if op == "forget":
                self.d.rights.forget(p, "wled", r)
                self.discovery.forget(r["board"]["mac"])
                self.d.house.drop(p, "twin", lan.key("wled", r["board"]["mac"]))
                self.db.execute(
                    "DELETE FROM wled_lights WHERE project=? AND device=?", (p, dev)
                )
            elif op == "pair":
                r["incarnation"] = secrets.token_hex(16)
                self.discovery.allow(r["board"]["mac"])
                self.db.execute(
                    "INSERT INTO wled_lights VALUES(?,?,?,?)",
                    (p, dev, r["board"]["mac"], c.dump(r)),
                )
            else:
                self.db.execute(
                    "UPDATE wled_lights SET body=? WHERE device=? AND project=?",
                    (c.dump(r), dev, p),
                )
        self.d.schedule.log(p, "WLED", MANAGE[op])
        text = MANAGE[op] + " · übernommen."
        if op in ("forget", "limit") and dev in self.live:
            text += " " + await self.off(r)
        return {"text": text}
