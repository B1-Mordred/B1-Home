"""Owner-selected displays with volatile content and optional device registration. No admin session, prompts, arbitrary TTS or commands on the wire."""

import asyncio
import base64
import collections
import os
import re
import secrets
import time
from pathlib import Path

from aiohttp import web

from .. import authority
from ..delegation.spec import clean
from ..nodes import catalog as c
from ..speakers.dialog import READ
from ..speakers.profiles import normal
from ..speakers.transcript import REPEAT
from . import objects, stations

SOCKET = "/stations70/view.sock"


def voice_access(person, workspace):
    allowed = {"world", "research", "handoff", "location", "cinema"}
    if workspace:
        allowed.update(READ | {"inventory","nodes"})
    return person.level >= 3 and not allowed.isdisjoint(person.rights)


class Displays:
    def __init__(self, w):
        self.w = w
        self.enabled = os.getenv("B1_TERMINALS_ENABLED") == "true" and w.enabled
        self.requests = {}
        self.waiting = {}
        self.clients = {}
        self.focus = {}
        self.limit = collections.deque()
        self.runner = None

    def connection_allowed(self, r, pending):
        p, s = r["p"], r["s"]
        if pending and r.get("pairing_admin"):
            # A terminal exchanges its one-use proof outside the browser request.
            # Only finish this registration while its original grant is still valid.
            try:
                r["pairing_admin"].verify(self.w.d, p, s)
            except (ValueError, KeyError, TypeError):
                return False
            return self.w.enabled and r.get("fixed") is True
        if pending and r.get("fixed") and stations.can_configure(self.w, p, s):
            return True
        if not self.w.valid(p, s):
            return False
        if r.get("personal_only"):
            return stations.personal_input(self.w, p, s, r)
        return self.w.level(p, "terminals") >= (4 if r.get("fixed") else 3)

    def prune(self):
        now = time.monotonic()
        self.requests = {k: v for k, v in self.requests.items() if v[1] > now}
        if self.runner and not Path(SOCKET).is_socket():
            self.requests.clear()
            self.enabled = False
            self.waiting.clear()
            self.clients.clear()
            self.focus.clear()
        for store in (self.waiting, self.clients):
            for r in list(store.values()):
                if (
                    now >= r["expires"]
                    or r["epoch"] != self.w.epoch(r["p"])
                    or not self.connection_allowed(r, store is self.waiting)
                ):
                    self.drop(r["p"], r["name"])

        for p, item in list(self.focus.items()):
            if now >= item.get("until", float("inf")):
                self.focus.pop(p, None)
                for r in self.clients.values():
                    if r["identity"] == item["identity"]:
                        self.release_wake(r)
                        r.pop("projection", None)

    def revoke(self, p, name=None):
        names = {row["name"] for row in stations.inventory(self.w, p)}
        names.update(r["name"] for r in self.clients.values() if r["p"] == p)
        for station in names:
            if name is None or name == station:
                stations.release_source(self.w, p, station, revoking=True)
        self.w.db.execute("DELETE FROM world_stations WHERE project=? AND (? IS NULL OR name=?)",
                          (p, name, name))
        self.drop(p, name)

    def drop(self, p, name=None, *, preserve_rooms=False):
        for store in self.waiting, self.clients:
            for k, r in list(store.items()):
                if r["p"] == p and (not name or name == r["name"]):
                    if preserve_rooms and "feed" in r:
                        continue
                    store.pop(k)
                    self.release_wake(r)
        active = self.focus.get(p)
        if active and (not name or active["name"] == name):
            self.focus.pop(p, None)

    def state(self, p):
        return [row for _, row in self.entries(p)]

    def entries(self, p):
        """Only the local station manager needs the internal registration index."""
        self.prune()
        return [
            (digest, dict(
                name=v["name"],
                room=v["room"],
                shared=bool(v.get("shared")),
                talk=v["talk"],
                camera=v["camera"],
                remaining=0 if v.get("fixed") else round(v["expires"] - time.monotonic()),
                fixed=v.get("fixed", False), profile=v.get("profile", "full"),
                client=v.get("client", ""), build=v.get("build", 0), audio=v.get("audio", "off"),
                feed="feed" in v,
                active=self.focus.get(p, {}).get("name") == v["name"],
                online=time.monotonic() - v["last"] <= 12,
            ))
            for digest, v in self.clients.items()
            if v["p"] == p
        ]

    def validate(self, p, s, op, a):
        setup = op == "pair" and a.get("fixed") is True and stations.can_configure(self.w, p, s)
        if not setup:
            self.w.require(p, 3, "terminals")
        self.prune()
        if not self.enabled:
            raise ValueError()
        name = a["name"]
        if not re.fullmatch("[a-z][a-z0-9_-]{0,22}", name):
            raise ValueError()
        if op == "pair":
            c.fields(a, ("name", "room", "minutes", "talk", "camera", "request", "profile", "fixed"))
            info = stations.registration(self.w, p, a, setup=setup)
            if setup:
                info += "\nKopplung allein schaltet keine Nutzung frei. Die Werkzeugstufen bleiben unverändert."
            label = a.get("request", "")
            if "request" in a and label not in self.requests:
                raise ValueError()
            room = c.label(a["room"])
            minutes = c.integer(a["minutes"], 2, 60)
            if c.flag(a["talk"]) and not setup:
                self.w.require(p, 3, "speakers")
            if c.flag(a["camera"]) and not setup:
                self.w.require(p, 3, "vision", "cameras")
            registered = self.w.db.execute("SELECT COUNT(*) FROM world_stations").fetchone()[0]
            if (
                any(row["name"] == name for row in stations.inventory(self.w, p))
                or any(
                    r["name"] == name and r["p"] == p
                    for r in [*self.clients.values(), *self.waiting.values()]
                )
                or registered + sum(not r.get("fixed") for r in self.clients.values()) + len(self.waiting) >= 16
            ):
                raise ValueError()
            return dict(
                detail=(f"Anfrage {label} · Anzeige am Zielgerät abgleichen.\n" if label else "") + f"Terminal {name} · {room} · {minutes} min · Stimmabfrage {a['talk']} · Objektvergleich {a['camera']}{info}\nArbeitsansicht separat übergeben. Persönliche Befehle am privaten Festgerät benötigen eine eigene Prüfung."
            )
        c.fields(a, ("name", "note", "objects", "dialog", "key"))
        ((digest, r),) = [(k, v) for k, v in self.clients.items() if v["name"] == name and v["p"] == p]
        if r.get("personal_only"):
            raise ValueError()
        if "key" in a and a["key"] != self.w.d.rights.key("terminal", digest):
            raise ValueError()
        if time.monotonic() - r["last"] > 12 or r["s"] is not s:
            raise ValueError()
        scene = self.w.scene(p)
        if not scene or self.w.active[p]["session"] is not s:
            raise ValueError()
        # A change of output channel must also respect the source tool ceilings.
        tools = {tool for group in scene["step_tools"][:3] for tool in group}
        self.w.require(p, 3, "plan", *tools)
        note = clean(a.get("note", ""), 360, True)
        dialog = []
        if c.flag(a.get("dialog", False)):
            if not s.get("history"):
                raise ValueError()
            for item in s["history"][-1]:
                content = clean(" ".join(item["content"].split()), 800)
                dialog.append(content)
            if len(dialog) != 2:
                raise ValueError()
        targets = a.get("objects", [])
        if (
            not isinstance(targets, list)
            or len(targets) > 8
            or targets
            and (not r["camera"] or not set(targets) <= {x["subject"] for x in self.w.references(p)})
        ):
            raise ValueError()
        view = dict(
            objects=targets,
            dialog=dialog,
            title=scene["goal"],
            activity=scene["context"]["title"],
            steps=scene["next"][:3],
            panels=[x["title"] for x in scene["phases"]],
            note=note,
            room=r["room"],
            name=name,
        )
        return dict(
            detail="Exklusive Übergabe. Alte Anzeige wird gesperrt.\n" + c.dump(view),
            view=view,
            identity=r["identity"],
        )

    def commit(self, p, s, op, a, proof):
        if op == "pair":
            self.prune()
            code = secrets.token_urlsafe(16)
            if "request" in a:
                digest, deadline = self.requests.pop(a["request"])
            else:
                digest, deadline = c.digest(code.encode()), time.monotonic() + 120
            self.waiting[digest] = dict(
                a,
                p=p,
                s=s,
                expires=deadline,
                epoch=self.w.epoch(p),
                identity=secrets.token_hex(16),
            )
            if a.get("fixed") and (admin := self.w.d.device_admin(p, s)):
                self.waiting[digest]["pairing_admin"] = admin
            if "request" in a:
                return dict(text="Anfrage bestätigt. Die Ansicht separat freigeben.")
            return dict(text="Einmalcode · 120 Sekunden gültig", pair=code)
        # A fresh handoff always requires its own separate model grant.
        for client in self.clients.values():
            if client["p"] == p:
                client.pop("projection", None)
                client.pop("projected", None)
        station = next(r for r in self.clients.values() if r["identity"] == proof["identity"])
        self.focus[p] = dict(
            stamp=secrets.token_hex(12),
            until=time.monotonic() + station["minutes"] * 60,
            name=a["name"], view=proof["view"], identity=proof["identity"], scene=self.w.active[p]["id"]
        )
        return dict(text="Arbeitsstand an " + a["name"] + " übergeben.")

    def authorize(self, r):
        self.prune()
        p = r["p"]
        if not any(row is r for row in self.clients.values()):
            raise ValueError()
        focus = self.focus.get(p, {})
        if (
            focus.get("identity") != r["identity"]
            or self.w.active.get(p, {}).get("id") != focus.get("scene")
            or not self.w.scene(p)
        ):
            raise ValueError()
        if self.focus.get(p) is not focus:
            raise ValueError()
        return focus["view"]

    def feed(self, r):
        from ..life import rooms
        self.prune()
        if not any(row is r for row in self.clients.values()):
            raise ValueError()
        return rooms.view(self.w.d.life, r)

    def access(self, r):
        feed = self.feed(r)
        try:
            view = self.authorize(r)
        except ValueError:
            if not feed and not (r.get("fixed") and r["talk"]):
                raise
            view = None
        return view, feed

    def operating_mode(self, r, view):
        learning=getattr(self.w.d,"dialog_learning",None)
        if (learning and r.get("talk") and not r.get("shared") and self.speech_input(r)
                and learning.system_active(r["p"])):
            if view and self.w.d.console_signals(r["p"]).get("alarm"):
                return "alarm"
            return "learning"
        # A room feed or shared screen alone has no project status permission.
        if not view or r.get("shared"):
            return "normal"
        d, p = self.w.d, r["p"]
        signals = d.console_signals(p)
        if signals.get("alarm"):
            return "alarm"
        if r["s"].get("dialogConsent"):
            learning = d.dialog_learning.state(p, r["s"])
            if learning["active"] and learning["allowed"] and learning["joined"]:
                return "learning"
        return "quiet" if signals.get("quiet") else "normal"

    def release_wake(self, r):
        sessions = getattr(getattr(self.w.d.front, "speakers", None), "dialog", None)
        if sessions:
            sessions.disconnect("term/" + r["name"] + "/" + r["identity"])
        key = r.pop("wake_key", None)
        r.pop("wake_epoch", None)
        if key:
            self.w.d.front.speakers.forget(key)

    def light_access(self, r, person):
        # The default light permission must never grant general terminal access.
        lights = self.w.d.wled
        if (person.level < 3 or "wled" not in person.rights or r.get("shared")
                or not lights.enabled or person.review):
            return False
        p = r["p"]
        rights = self.w.d.rights
        return any(rights.level(p, "wled", row) >= 2 and rights.serial(
            p, rights.binding(p, "wled", row), "voice", rights.key("voice", person.ident)
        ) for row in lights.rows(p))

    def personal_voice(self, r, person):
        from ..speakers import personal

        return (personal.private_station(r)
                and (self.w.level(r["p"], "terminals") == 4 or r.get("personal_only")
                     and stations.personal_input(self.w, r["p"], r["s"], r))
                and personal.eligible(self.w.d.front.speakers, r["p"], person))

    def speech_allowed(self, r, person, workspace):
        if r.get("personal_only"):
            return self.personal_voice(r, person)
        return (voice_access(person, workspace) or self.personal_voice(r, person)
                or self.light_access(r, person))

    def speech_input(self, r):
        if r.get("personal_only"):
            return stations.personal_input(self.w, r["p"], r["s"], r)
        return self.w.level(r["p"], "speakers", "terminals") >= 3

    def handsfree(self, r):
        hub = getattr(self.w.d.front, "speakers", None)
        p = r["p"]
        source = "term/" + r["name"]
        workspace = self.focus.get(p, {}).get("identity") == r["identity"]
        return bool(r["talk"] and hub and hub.project == p and hub.valid() and not hub.enrollment
                    and source in hub.sources and self.speech_input(r)
                    and any(self.speech_allowed(r, person, workspace) for person in hub.vault.profiles(p)))

    async def wake(self, r, clip, *, output=False):
        now = time.monotonic()
        if not isinstance(clip, str) or len(clip) > 34136 or now - r["last"] > 12:
            raise ValueError()
        if r.get("waking") or now < r.get("wake_next", 0):
            return {"awake": False}
        raw = base64.b64decode(clip, validate=True)
        if not 5120 <= len(raw) <= 25600 or len(raw) % 2560:
            raise ValueError()
        r["wake_next"] = now + .07
        if not self.handsfree(r):
            raise ValueError()
        hub = self.w.d.front.speakers
        serial, epoch = hub.serial, hub.sound.epoch
        view, _ = self.access(r)
        grant = r.get("feed")

        selection = getattr(hub, "selection", None)
        channel = "term/" + r["name"] + "/" + r.get("identity", "")

        def available():
            return selection.available(channel, hub.busy) if selection else not hub.busy

        def current():
            return (hub.serial == serial and hub.sound.epoch == epoch and not hub.sound.muted()
                    and available() and self.handsfree(r) and time.monotonic() - r["last"] <= 12
                    and self.access(r)[0] is view and r.get("feed") is grant)

        if not available() or hub.sound.muted():
            return {"awake": False}
        r["waking"] = True
        try:
            if "wake_key" not in r:
                r["wake_key"] = secrets.token_hex(16).encode()
            key = r["wake_key"]
            if (r.get("wake_epoch") != (serial, epoch) or now - r.get("wake_last", 0) > 2
                    or r.get("wake_view") != id(view) or r.get("wake_grant") != id(grant)):
                await hub.worker("room-reset", key)
                if not current():
                    return {"awake": False}
                r.update(wake_epoch=(serial, epoch), wake_view=id(view), wake_grant=id(grant))
            r["wake_last"] = now
            result = await hub.worker("room-wake", key + raw)
            tail = result.get("tail", 0)
            if type(tail) is not int or not 0 <= tail < len(raw) // 2560:
                raise ValueError()
            awake = bool(result["awake"] and current())
            cue = hub.cues.offer(key) if awake and output and r.get("wake_key") == key else {}
            return dict(awake=awake, tail=tail, **cue)
        finally:
            r.pop("waking", None)

    async def speak(self, r, clip, *, output=True):
        from ..life import rooms
        from ..web import VOICE
        from ..speakers import personal, terminal
        from ..speakers.hub import ASR_DETAIL

        p = r["p"]
        if not self.speech_input(r):
            raise ValueError()
        source = "term/" + r["name"]
        hub = self.w.d.front.speakers
        serial = hub.serial
        version = getattr(hub, "direct_version", 0)
        view, feed = self.access(r)
        grant = r.get("feed")
        identity = r["identity"]
        shared=r.get("shared",False)
        sharing_revision = r.get("sharing_revision", 0)

        def check(*, delivered=False):
            if (
                not self.speech_input(r) or self.access(r)[0] is not view
                or r["identity"] != identity or r["p"] != p or not r["talk"]
                or "term/" + r["name"] != source
                or r.get("shared",False)!=shared
                or r.get("sharing_revision", 0) != sharing_revision
                or r.get("feed") is not grant
                or time.monotonic() - r["last"] > 12
                or hub.serial != serial
                or hub.project != p
                or not hub.valid()
                or hub.enrollment
                or source not in hub.sources
                or not delivered and hub.sound.muted()
            ):
                raise ValueError()

        check()
        selection = getattr(hub,"selection",None)
        optimizer=getattr(hub,"optimizer",None)
        practice=optimizer.room if optimizer else None
        channel = source + "/" + r.get("identity","")
        if not r["talk"] or not isinstance(clip, str) or len(clip) > 430000:
            raise ValueError()
        raw = base64.b64decode(clip, validate=True)
        if not 32000 <= len(raw) <= 320000 or len(raw) % 2:
            raise ValueError()
        before = hub.sound.epoch
        if selection:
            if not selection.available(channel,hub.busy) or not await selection.enter(channel,raw):
                if serial == hub.serial:
                    hub.quality.record(p,channel,"other")
                raise ValueError()
            check()
            if (not selection.available(channel,hub.busy) or before != hub.sound.epoch or
                    not r["talk"] or channel != source + "/" + r.get("identity","")):
                raise ValueError()
        elif hub.busy:
            raise ValueError()
        now = time.monotonic()
        while hub.limits and now - hub.limits[0] > 60:
            hub.limits.popleft()
        if len(hub.limits) >= 24:
            raise ValueError()
        if not hub.sound.claim(raw):
            if selection:
                hub.quality.record(p, channel, "replay")
            raise ValueError()
        hub.limits.append(now)
        if selection:
            selection.active[channel] = now
        acquired = False
        ctx = None
        outcome, route = "identity", "room"
        learning=getattr(self.w.d,"dialog_learning",None)
        reply=""
        def capture_allowed():
            check(delivered=True)
            if shared or not r.get("talk") or (captured and version < hub.direct_changes.get((p,person.ident),0)):
                raise ValueError()
        captured=False
        trace=learning.begin_input(p,"terminal",capture_allowed) if learning and not shared else None
        hub.busy = True
        try:
            self.w.d.front.governor.voice()
            proof = await hub.worker("speaker", raw)
            if selection:
                async with asyncio.timeout(6):
                    await selection.turn.acquire()
                    acquired = True
            check()
            if before != hub.sound.epoch or not r["talk"]:
                raise ValueError()
            match={}
            person = hub.vault.identify(p, proof, **({"observation":match} if trace and trace.detail else {}))
            if (
                not person
                or not self.speech_allowed(r, person, view is not None)
                or not hub.vault.fresh(person.ident, raw)
            ):
                raise ValueError()
            def authorized():
                # Once delivered, an outstanding draft still needs all its rights
                # but our own playback is no longer competing with input audio.
                delivered = outcome == "answered"
                check(delivered=delivered)
                if (not delivered and before != hub.sound.epoch or not self.personal_voice(r, person)
                        or version < hub.direct_changes.get((p, person.ident), 0)):
                    raise ValueError()

            personal_input = self.personal_voice(r, person)
            if trace:
                if "context" not in person.rights or person.level<2 or person.review:
                    trace=None
                else:
                    trace.phase["identity"]=trace.elapsed()
            if practice and practice["source"]==source:
                if r.get("personal_only"):
                    raise ValueError()
                if shared:
                    raise ValueError()
                await optimizer.room_sample(practice,channel,person,raw,check)
                outcome="pause"
                return dict(text="Sprachprobe abgeschlossen.")
            if hasattr(hub,"personal_levels"):
                hub.personal_levels.observe((channel,person.ident,""),raw)
            dialogue = getattr(hub, "dialog", None)
            booking = dialogue.bookings.pop((p, person.ident, source + "/" + r["identity"]), None) if dialogue else None
            target = dialogue.targets.pop((p, person.ident, channel), None) if dialogue else None
            outcome = "transcript"
            token=ASR_DETAIL.set(bool(trace and trace.detail))
            try:
                transcript = (await optimizer.hear((p,person.ident,channel,""),person,raw,check,eligible=not shared)
                              if optimizer else await hub.worker("stt",raw))
            finally:
                ASR_DETAIL.reset(token)
            if transcript.get("conflict"):
                check()
                if before!=hub.sound.epoch or not voice_access(person,view is not None):
                    raise ValueError()
                return dict(text=REPEAT)
            recovered = not transcript["text"].strip() and not transcript.get("uncertain") and not booking and not target
            if recovered:
                from ..speakers.transcript import recover
                check()
                if before != hub.sound.epoch:
                    raise ValueError()
                gain=hub.personal_levels.gain((channel,person.ident,"")) if hasattr(hub,"personal_levels") else 1.
                transcript = await recover(hub.worker, raw,gain)
            text = transcript["text"].strip()
            if not text:
                raise ValueError()
            if not personal_input and not voice_access(person, view is not None):
                from ..wled import voice
                naming=(p,person.ident,source+"/"+r["identity"]) in self.w.d.wled.discovery.questions
                if not voice.parse(text) and not (naming and voice.label(text)):
                    raise ValueError()
            phrase = normal(text)
            outcome = "denied"
            check()
            if before != hub.sound.epoch or hash(phrase) in hub.last_words:
                raise ValueError()
            if trace and not phrase.startswith("antworte privat "):
                trace.phase["stt"]=trace.elapsed()-trace.phase["identity"]
                trace.question(text)
                captured=True
            else:
                trace=None
            allowed = {} if view is None else {
                "arbeitsstand": view["activity"] + " · " + view["title"],
                "nächster arbeitsschritt": (view["steps"] or ["Kein offener Schritt übergeben."])[0],
                "was wolltest du mir sagen": view["note"] or "Kein Hinweis übergeben.",
            }
            if feed and phrase in ("raumstatus", "messwerte", "wie ist das raumklima"):
                allowed[phrase] = rooms.spoken(self.feed(r))
            rights = person.rights
            report = None
            headers = hub.front.voice_headers if output else None
            from ..assistance import rooms as projections
            if transcript.get("uncertain") or transcript.get("conflict"):
                reply = REPEAT
            elif phrase in projections.SHOW:
                drawing=projections.drawing(self.w,r,person)
                check()
                hub.last_words[hash(phrase)]=time.monotonic()
                outcome="answered"
                label="Bauteilmaße" if drawing["compact"] else "3D-Ansicht"
                reply=f"Freigegebene {label} · Maße in Millimetern."
                return dict(text=reply,drawing=drawing)
            elif phrase in allowed and (not shared or phrase in ("raumstatus","messwerte","wie ist das raumklima")):
                if "world" not in rights:
                    raise ValueError()
                reply = allowed[phrase][:340]
            else:
                reply = None
                if personal_input and not target and not recovered:
                    ctx = personal.turn(hub, p, person, source, channel, authorized, version)
                    if trace:
                        ctx.dialog_trace=trace
                    ctx.booking = booking
                    ctx.workspace = view is not None
                    ctx.station = r
                    reply = await personal.respond(ctx, text)
                if reply is None:
                    if r.get("personal_only"):
                        raise ValueError()
                    self.w.require(p, 3, "speakers", "terminals")
                    if not (voice_access(person, view is not None) or self.light_access(r, person)):
                        raise ValueError()
                    reply, report, ctx = await terminal.answer(
                        self.w, hub, r, person, text, check, before, workspace=view is not None, booking=booking, target=target,
                        **({"trace":trace} if trace else {})
                    )
                else:
                    ctx.check()
                    reply = reply[:380]
                route = ctx.route
                if output and ctx.intent and ctx.intent.name == "dialog":
                    headers = hub.speech_headers(ctx.channel, reply)
            check()
            if before != hub.sound.epoch:
                raise ValueError()
            if not transcript.get("uncertain"):
                hub.last_words[hash(phrase)] = time.monotonic()
            metadata = {"screen": ctx.screen} if ctx and getattr(ctx, "screen", None) else {}
            if route in {"fast", "deep", "fallback"}:
                metadata["voiceRoute"] = route
                if route == "fast" and getattr(ctx, "analysis_idle", False):
                    metadata["analysisIdle"] = True
            if not output:
                terminal.delivered(ctx, text, reply)
                if isinstance(ctx, personal.PersonalCommand):
                    ctx.delivered = True
                outcome = "answered"
                return dict(text=reply, sources=report["sources"] if report else [], **metadata)
            outcome = "failed"
            if "expression" in rights and hasattr(hub.front,"character"):
                from .. import character
                from ..speakers.acoustics import levels
                headers=character.room_headers(hub.front.character.data,headers,levels(raw)[1])
            async with hub.front.http.post(
                VOICE + "/tts",
                headers=headers,
                data=reply.encode(),
                timeout=30,
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise ValueError()
                data = await response.read()
            check()
            if before != hub.sound.epoch or not 44 < len(data) < 2000000:
                raise ValueError()
            if isinstance(ctx, personal.PersonalCommand):
                ctx.check()
            terminal.delivered(ctx, text, reply)
            hub.sound.output(len(data) / 44100 + 1)
            if isinstance(ctx, personal.PersonalCommand):
                ctx.delivered = True
            if report and hasattr(hub, "dialog"):
                key = hub.dialog.key(ctx)
                item = hub.dialog.room_reports.get(key)
                if item and item[3] is report:
                    hub.dialog.room_reports[key] = (hub.sound.until + 12, *item[1:])
            outcome = "answered"
            return dict(text=reply, audio=base64.b64encode(data).decode(), **metadata,
                        sources=report["sources"] if report else [])
        finally:
            if trace and captured:
                trace.observe("hearing",ctx,transcript,raw,match,person.level)
                if ctx:
                    trace.voice(ctx,outcome,False,reply if outcome=="answered" else "")
                else:
                    trace.terminal(outcome,reply if outcome=="answered" and reply else "")
            if hasattr(hub, "quality"):
                hub.quality.add(p, now, outcome, route, route == "follow")
                if ctx:
                    hub.quality.tool(p,ctx.intent,outcome)
            if acquired:
                selection.turn.release()
            if selection:
                selection.active.pop(channel,None)
                if serial == hub.serial:
                    hub.quality.record(p,channel,outcome)
            hub.busy = bool(selection and selection.active)

    def register_local(self, data, now):
        """One verified device registration. Never open a web session or copy grants."""
        c.fields(data, ("project", "name", "room", "code"))
        if set(data) != {"project", "name", "room", "code"} or not all(
                isinstance(value, str) and 0 < len(value) <= 256 for value in data.values()):
            raise ValueError()
        front = self.w.d.front
        # Repeated terminal attempts must not extend an existing web login lockout.
        if len(front.fails) >= 8 and front.fails[-8] >= now - 60:
            raise ValueError()
        authority.credentials(front, data["code"])
        p = data["project"]
        owners = [s for sid, s in front.sessions.items() if sid != "device" and (
            self.w.valid(p, s) or stations.can_configure(self.w, p, s))]
        if len(owners) != 1:
            raise ValueError()
        s = owners[0]
        settings = dict(name=data["name"], room=data["room"], minutes=10,
                        profile="full", fixed=True, talk=False, camera=False)
        self.validate(p, s, "pair", settings)
        return dict(settings, p=p, s=s, epoch=self.w.epoch(p), identity=secrets.token_hex(16))

    async def exchange(self, op, bearer, data):
        if not self.enabled:
            raise ValueError()
        self.prune()
        now = time.monotonic()
        if op == "request":
            c.fields(data, ())
            if len(self.requests) >= 8:
                raise ValueError()
            token = secrets.token_urlsafe(32)
            label = secrets.token_hex(5).upper()
            self.requests[label] = (c.digest(token.encode()), now + 120)
            return dict(label=label, token=token)
        if op == "claim":
            c.fields(data, ())
            digest = c.digest(bearer.encode())
            if any(row[0] == digest for row in self.requests.values()):
                return dict(waiting=True)
            if "request" not in self.waiting[digest]:
                raise ValueError()
        if op in ("pair", "login"):
            while self.limit and now - self.limit[0] > 60:
                self.limit.popleft()
            if len(self.limit) >= 10:
                raise ValueError()
            self.limit.append(now)
        if op == "pair":
            c.fields(data, ("code",))
            digest = c.digest(data["code"].encode())
            if "request" in self.waiting[digest]:
                raise ValueError()
        if op in ("pair", "claim", "login"):
            if op == "login":
                if bearer:
                    raise ValueError()
                r = self.register_local(data, now)
            else:
                r = self.waiting.pop(digest)
                r.pop("pairing_admin", None)
            token = secrets.token_urlsafe(32)
            digest = c.digest(token.encode())
            # A reused terminal ID can never inherit a live microphone selection.
            stations.release_source(self.w, r["p"], r["name"])
            if r.get("fixed"):
                # The initial session and a resumed station must use the same registered profile.
                r.setdefault("profile", "full")
                stations.remember(self.w, digest, r)
            # Keep the registration even when its use is not currently allowed.
            if r.get("fixed"):
                stations.resume(self, digest, now)
            else:
                self.clients[digest] = r
            r.update(expires=float("inf") if r.get("fixed") else now + r["minutes"] * 60,
                     last=now, next=0)
            return dict(token=token, name=r["name"], fixed=r.get("fixed", False))
        digest = c.digest(bearer.encode())
        if op == "devices":
            from . import device_panel
            return await device_panel.exchange(self.w.d, digest, data)
        if op == "close":
            c.fields(data, ())
            with self.w.db:
                if digest in self.clients:
                    r = self.clients[digest]
                    self.revoke(r["p"], r["name"])
                else:
                    station = self.w.db.execute(
                        "SELECT project,name FROM world_stations WHERE digest=?", (digest,)
                    ).fetchone()
                    if station:
                        self.revoke(*station)
            return dict(closed=True)
        if op == "poll" and digest not in self.clients:
            if not stations.resume(self, digest, now):
                return dict(view=None, locked=True, fixed=True)
        r = self.clients[digest]
        p = r["p"]
        if r.get("personal_only") and op not in ("personal", "poll", "voice", "cue", "wake"):
            raise ValueError()
        if op == "personal":
            codes = self.w.d.front.speakers.codes
            if isinstance(data, dict) and set(data) == {"action", "text", "revision"} and data["action"] == "command":
                if not codes.matches(p, r, r["s"], data["revision"]):
                    raise ValueError()
                def check_command():
                    if r.get("shared") or not codes.matches(p,r,r["s"],data["revision"]):
                        raise ValueError()
                learning=getattr(self.w.d,"dialog_learning",None)
                trace=learning.begin_input(p,"terminal",check_command,voice=False) if learning else None
                result = await codes.command(p, r, r["s"], data["text"])
                state = codes.status(p, r, r["s"])
                if not state["unlocked"]:
                    raise ValueError()
                reply = result or {"text": "Kein eindeutiger persönlicher Befehl. Bitte einzeln formulieren."}
                if trace:
                    trace.question(data["text"])
                    trace.terminal("answered" if result else "unclear",reply["text"])
                return {"text": reply["text"], "remaining": state["remaining"],
                        **({"screen": reply["screen"]} if reply.get("screen") else {})}
            result = await codes.request(p, r, r["s"], data)
            return {"unlocked": result["unlocked"], "remaining": result.get("remaining", 0),
                    "revision": result.get("revision", "")}
        if op == "media":
            player=self.w.d.cinema.station(r)
            if not player:raise ValueError()
            result=self.w.d.cinema.event(player,data)
            if player.state=="stopped":await self.w.d.cinema.finish(player)
            return result
        if op == "poll":
            restart = stations.pulse(r, data)
            if now - r["last"] > 12 or (restart and r.get("fixed")):
                r.pop("notice", None)
                self.release_wake(r)
                r.pop("feed", None)
                r.pop("projection", None)
                r.pop("projected", None)
                if self.focus.get(p, {}).get("name") == r["name"]:
                    self.focus.pop(p, None)
                r["identity"] = secrets.token_hex(16)
            r["last"] = now
            status = dict(fixed=r.get("fixed", False), profile=r.get("profile", "full"), build=stations.BUILD)
            learning=getattr(self.w.d,"dialog_learning",None)
            if learning and r.get("talk") and not r.get("shared") and learning.system_active(p):
                status["systemLearning"]=True
            if r.get("fixed"):
                codes = getattr(getattr(self.w.d.front, "speakers", None), "codes", None)
                if codes and r.get("talk") and not r.get("shared"):
                    personal = codes.status(p, r, r["s"])
                    status.update(personal=personal["available"], unlocked=personal["unlocked"],
                                  remaining=personal.get("remaining", 0), personalRevision=personal.get("revision", ""))
                status["station"] = dict(name=r["name"], room=r["room"])
                if hasattr(self.w.d,"cinema"):
                    try:
                        if player:=self.w.d.cinema.station(r):status["media"]=player.view()
                    except ValueError:pass
            try:
                view, feed = self.access(r)
            except ValueError:
                self.release_wake(r)
                r.pop("projected", None)
                return dict(view=None, **status)
            enabled = self.handsfree(r)
            if not enabled:
                self.release_wake(r)
            from ..assistance.rooms import notice, visible
            if view and r.get("shared"):
                view=dict(view,objects=[],dialog=[],title="Gemeinsame Nutzung",activity="Raum",steps=[],panels=[],note="")
            return dict(view=view, feed=feed, talk=r["talk"], handsfree=enabled, **notice(self.w,r),
                        operatingMode=self.operating_mode(r, view), projection=visible(self.w, r, view),
                        **status,
                        grant=c.digest([r["identity"], r.get("sharing_revision", 0),
                                        self.focus[p].get("stamp") if view else None,
                                        feed["serial"] if feed else None])[:24],
                        wakePhrase=self.w.d.front.character.data["wake"] if enabled and hasattr(self.w.d.front, "character") else "",
                        camera=r["camera"] and view is not None and not r.get("shared"))
        if op == "wake":
            c.fields(data, ("clip", "speak"))
            return await self.wake(r, data["clip"], output=c.flag(data.get("speak", False)))
        if op == "cue":
            c.fields(data, ("cue",))
            hub = self.w.d.front.speakers
            key = r["wake_key"]

            def valid():
                return (r.get("wake_key") == key and self.handsfree(r)
                        and time.monotonic() - r["last"] <= 12
                        and id(self.access(r)[0]) == r.get("wake_view")
                        and id(r.get("feed")) == r.get("wake_grant"))

            return await hub.cues.claim(key, data["cue"], valid)
        if op == "roomStop":
            c.fields(data, ())
            if not self.feed(r):
                raise ValueError()
            with self.w.db:
                task = self.w.d.life.house.get(p)
                if task and task["config"]["room"] == r["room"]:
                    self.w.d.life.disarm(p)
                self.revoke(p, r["name"])
                self.w.d.revision[p] = self.w.d.revision.get(p, 0) + 1
            return dict(closed=True)
        if now < r["next"] or now - r["last"] > 12:
            raise ValueError()
        r["next"] = now + 4
        if op == "voice":
            c.fields(data, ("clip", "speak"))
            return await self.speak(r, data["clip"], output=c.flag(data.get("speak", True)))
        if op == "picture" and r["camera"] and not r.get("shared"):
            view = self.authorize(r)
            sharing_revision = r.get("sharing_revision", 0)
            c.fields(data, ("image",))
            self.w.require(p, 3, "vision", "cameras", "terminals")
            # Only compare to object names explicitly selected for this handoff.
            refs = [x for x in self.w.references(p) if x["subject"] in view.get("objects", [])]
            if not refs:
                raise ValueError()
            if self.w.requests.locked():
                raise ValueError()
            async with self.w.requests:
                _, result = await objects.inspect(data["image"], refs)
            self.w.require(p, 3, "vision", "cameras", "terminals")
            if (self.authorize(r) is not view or not r["camera"] or r.get("shared")
                    or r.get("sharing_revision", 0) != sharing_revision):
                raise ValueError()
            return dict(
                text=("Ähnlich · " + result["candidate"]) if result["candidate"] else "Zuordnung unklar."
            )
        raise ValueError()

    async def handle(self, req):
        try:
            if req.content_type != "application/json":
                raise ValueError()
            result = await self.exchange(
                req.match_info["op"], req.headers.get("X-View", ""), await req.json()
            )
            return web.json_response(result)
        except Exception:
            return web.json_response({}, status=403)

    async def start(self):
        if not self.enabled:
            return
        app = web.Application(client_max_size=3000000)
        async def watch(req):
            try:
                self.prune()
                r=self.clients[c.digest(req.headers["X-View"].encode())]
                player=self.w.d.cinema.station(r)
                if player:return await self.w.d.cinema.stream(req,player)
            except (KeyError,ValueError):pass
            raise web.HTTPForbidden()
        app.router.add_get("/watch/{id}",watch)
        app.router.add_post("/{op}", self.handle)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        path = Path(SOCKET)
        path.unlink(missing_ok=True)
        await web.UnixSite(self.runner, SOCKET).start()
        path.chmod(0o600)

    async def close(self):
        self.requests.clear()
        for row in self.clients.values():
            self.release_wake(row)
        self.waiting.clear()
        self.clients.clear()
        self.focus.clear()
        if self.runner:
            await self.runner.cleanup()
