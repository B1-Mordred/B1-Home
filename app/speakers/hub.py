"""Identity, permissions and revocation for all microphone transports."""

import asyncio
from contextvars import ContextVar
import json
import re
import secrets
import time
from collections import deque
from dataclasses import dataclass, replace
from contextlib import contextmanager, suppress

import aiohttp
from aiohttp import web

from .. import authority, character, device_admin, storage
from ..common import fail
from ..dialogue import NoFinalAnswer
from ..cameras import speech
from . import adaptive, benchmark, privacy, acoustics, capabilities, commands, diagnostics, dialog, inputs, preferences, profiles, rooms, routing
from .cues import Cues
from . import direct
from .model import FOLLOW_FRAMES, PUBLIC_FRAMES, ShortSpeech, unit
from .sound import Sound
from .quality import Quality
from .optimizer import Optimizer
from .transcript import REPEAT

ASR_DETAIL = ContextVar("asr_detail",default=False)
from .stations import STATION, Stations

UNAVAILABLE = (ValueError, TypeError, KeyError, IndexError, OSError, aiohttp.ClientError, *storage.ERRORS)
PUBLIC_QUESTIONS = {"status", "wie spät ist es", "wie viel uhr ist es", "uhrzeit"}
RETRY = "Zu wenig Sprache für die Stimmprüfung. Bitte alles mit „Meine Anfrage lautet …“ wiederholen."
LEAD_IN = re.compile(r"^meine anfrage lautet\b[\s,:.?!–-]+", re.I)


class VoiceInputBusy(Exception):
    """Enrollment cannot replace an unrelated session or unattended station."""


class SpeakerUnavailable(Exception):
    """The local worker could not confirm the requested model."""


@dataclass
class Access:
    hub: object
    sid: str
    project: str
    source: str
    serial: str
    stream: object = None
    cap: int = 1
    intent: object = None
    ident: str = ""
    rights: tuple = ()
    previous: str = ""
    channel: str = ""
    person: object = None
    overlap: bool = False
    nav: str = ""
    setting: dict | None = None
    shortcut: dict | None = None
    pending_setting: object = None
    character_changed: tuple | None = None
    recognizer: str = ""
    unsafe_transcript: bool = False
    sample: object = None
    short: bool = False
    evidence: tuple = ()
    report: object = None
    edit: str = ""
    route: str = "local"
    analysis_idle: bool = False
    mic: str | None = None
    cancelled: bool = False
    booking: object = None
    target: object = None
    stock_changed: bool = False
    reference: object = None
    display: object = None
    combined: bool = False
    private_reply: bool = False
    room_epoch: object = None
    direct_intent: object = None
    grant_version: int = 0

    def session_only(self):
        """Check later revocation without retaining voice evidence, intent or personal rights."""
        return Access(self.hub, self.sid, self.project, self.source, self.serial, self.stream)

    def check(self):
        h = self.hub
        if self.cancelled or self.serial != h.serial or self.project != h.project or h.state(self.sid) != "verified":
            raise ValueError()
        if (self.person or self.private_reply) and self.grant_version < h.direct_changes.get((self.project, self.ident), 0):
            raise ValueError()
        if self.mic is not None and h.inputs.get(self.channel, "") != self.mic:
            raise ValueError()
        if self.stream:
            self.stream.check("identify")
            if self.private_reply:
                self.stream.check("presence")
                if (capabilities.level(self, "cameras", "vision") < 3 or self.room_epoch is None
                        or self.stream.scene.presence_epoch is not self.room_epoch
                        or not self.stream.scene.single_person()):
                    raise ValueError()
            if self.stream.grant.scope.sid != self.sid or self.stream.grant.scope.project != self.project:
                raise ValueError()
        self.check_intent()

    def check_intent(self):
        level = self.intent.level if self.intent else 1
        desk = self.hub.front.desk
        desk.policy.require(self.project, "speakers", level, self.cap)
        if self.intent:
            personal = capabilities.enforce(self)
            if not personal and not capabilities.personal_device(self):
                desk.policy.require(self.project, self.intent.tool, level, self.cap)
            if self.intent.name == "timer" and not desk.automation:
                raise ValueError()


class Speakers:
    def __init__(self, front, base):
        self.front = front
        from .codes import Codes
        self.vault = profiles.Vault(base)
        self.codes = Codes(self)
        self.inputs = {}
        self.inflight = {}
        self.inbox=privacy.Inbox(self)
        self.play_times = {}
        self.cue_times = {}
        self.personal_levels = acoustics.Calibration()
        self.owner = self.project = self.epoch = None
        self.persistent = False
        self.acquiring = asyncio.Lock()
        self.serial = secrets.token_urlsafe(24)
        self.enrollment = None
        self.sound = Sound()
        self.cues = Cues(self)
        self.prefix = None
        self.dialog = dialog.Dialogue()
        self.quality = Quality()
        self.optimizer = Optimizer(self)
        self.practice = diagnostics.practice()
        self.practice_due = time.monotonic()+3600
        self.delivery = {}
        self.selection = acoustics.Selection()
        self.pending = {}
        self.jobs = set()
        self.timers = set()
        self.wakes = {}
        self.drops = set()
        self.sources = set()
        self.terminal_revision = {}
        self.input_revision = {}
        self.direct_version = 0
        self.direct_changes = {}
        self.limits = deque(maxlen=32)
        self.busy = False
        self.last_words = {}
        self.available = bool(front.desk and not front.remote)
        self.stations = Stations(self)

    async def lifetime(self, _):
        async def reap():
            while True:
                await asyncio.sleep(2)
                self.expire()

        self.stations.load()
        task = asyncio.create_task(reap())
        yield
        self.lock(shutdown=True)
        task.cancel()
        await asyncio.gather(
            task, *self.timers, *self.jobs, *self.drops, *self.stations.tasks, return_exceptions=True
        )
        self.vault.db.close()

    def expire(self):
        now = time.monotonic()
        for sid, session in list(self.front.sessions.items()):
            if "browser" in session and not self.front.session_valid(session):
                session["expiry"] = 0
                self.front.rooms.revoke(sid=sid)
                self.detach(sid)
                self.front.sessions.pop(sid, None)
        if self.stations.config and self.owner != STATION:
            s = self.front.sessions.get(self.owner)
            if not s or s["expiry"] <= now:
                self.detach(self.owner)
        if self.owner and not self.valid():
            self.lock(sid=self.owner)
        if self.enrollment and self.enrollment["expires"] <= now:
            self.enrollment = None
        self.pending = {k: v for k, v in self.pending.items() if v[3] > now}
        self.wakes = {k: v for k, v in self.wakes.items() if v[1] > now}
        self.last_words = {k: v for k, v in self.last_words.items() if now - v < 6}
        if self.prefix and self.prefix[0]<=now:self.prefix=None
        self.play_times = {k:v for k,v in self.play_times.items() if now - v[0] < 90}
        self.delivery = {k:v for k,v in self.delivery.items() if v[0] > now}
        if now>=self.practice_due and not self.busy and self.front.governor.idle():
            self.practice = diagnostics.practice()
            self.practice_due = now+3600
        self.selection.calibration.expire(now)
        self.personal_levels.expire(now)
        self.inbox.expire(now)
        self.optimizer.expire()
        self.cue_times={k:v for k,v in self.cue_times.items() if now-v[0]<10}
        self.quality.last = {k:v for k,v in self.quality.last.items() if v[0]>now}
        self.sound.expire()
        self.dialog.expire()
        self.stations.expire(now)

    def detach(self, sid):
        """Passive cookie expiry never extends a browser lease to a background grant."""
        if self.stations.config and self.owner == sid:
            self.owner = STATION
            self.inbox.rows.clear()
            self.pending.clear()
            self.dialog.reset()
            for pair in list(self.wakes):
                if pair[0] == sid:
                    self.forget(self.wakes.pop(pair)[0])
        else:
            self.lock(sid=sid)

    def valid(self):
        if self.stations.config:
            return self.stations.valid()
        s = self.front.sessions.get(self.owner)
        return bool(
            self.available
            and self.vault.protected
            and s
            and not self.front.remote
            and s["project"] == self.project
            and not s["private"]
            and self.front.session_valid(s)
            and self.front.desk.policy.view(self.project)["epoch"] == self.epoch
            and self.front.desk.policy.limit(self.project, "speakers") >= 1
            and (not self.persistent or inputs.browser_choice(self.vault.db, self.project)
                 == (self.epoch, profiles.MODEL, True))
        )

    def input_generation(self, project):
        # A profile can change while the shared input has no owner yet.
        # Binding only to serial misses those changes. Avoid resetting
        # active inputs in other projects just to retire pending requests.
        return self.serial, self.input_revision.setdefault(project, object())

    def lock(self, sid=None, project=None, shutdown=False, keep_browser=False):
        def match(user, p):
            return (sid is None or sid == user) and (project is None or project == p)

        if sid is None and project is not None:
            self.input_revision.pop(project, None)
        # A policy change or a hard stop revokes the choice even between logins.
        if sid is None and not shutdown and not keep_browser:
            if project is not None:
                self.optimizer.clear(project)
            with self.vault.db:
                inputs.forget_browser(self.vault.db, project)
        if self.enrollment and match(self.enrollment["sid"], self.enrollment["p"]):
            self.enrollment = None
        if not match(self.owner, self.project):
            return
        self.optimizer.room=None
        self.stations.stop(keep=shutdown)
        self.delivery.clear()
        self.inputs.clear()
        if self.project and getattr(self.front,"desk",None):
            self.front.desk.assistance.scores.pop(self.project,None)
        self.inbox.rows.clear()
        self.play_times.clear()
        self.personal_levels.rows.clear()
        self.cue_times.clear()
        self.front.rooms.pairing.forget()
        self.dialog.reset()
        self.selection.reset()
        self.quality.last.clear()
        self.sound.stop()
        self.cues.reset()
        self.prefix=None
        self.owner = self.project = self.epoch = None
        self.persistent = False
        self.serial = secrets.token_urlsafe(24)
        self.pending.clear()
        self.sources.clear()
        for key, _, _ in self.wakes.values():
            self.forget(key)
        self.wakes.clear()
        self.sound.epoch += 1
        for task in self.jobs | self.timers:
            if task is not asyncio.current_task():
                task.cancel()

    def forget(self, key):
        async def drop():
            with suppress(*UNAVAILABLE, RuntimeError):
                async with asyncio.timeout(2):
                    await self.worker("room-drop", key)

        job = asyncio.create_task(drop())
        self.drops.add(job)
        job.add_done_callback(self.drops.discard)

    def state(self, sid):
        if not self.vault.protected:
            return "classic"
        if not self.valid():
            return "locked"
        if sid == "device":
            return "verified" if "device" in self.sources else "locked"
        if sid == STATION:
            return "verified" if self.stations.config else "locked"
        session = self.front.sessions.get(sid)
        return (
            "verified"
            if (
                sid == self.owner
                and session
                and not session["private"]
                and session["project"] == self.project
                and session["expiry"] > time.monotonic()
            )
            else "locked"
        )

    def browser_mode(self, sid):
        """Report eligibility without issuing a lease or taking over another session."""
        mode = self.state(sid)
        if mode == "classic":
            return mode, False, ""
        try:
            p = self.local(sid)
            choice = inputs.browser_choice(self.vault.db, p)
            policy = self.front.desk.policy
            if policy.limit(p, "speakers") < 1:
                return "locked", bool(choice), "Notstopp, Projekt- und Sprachstufe prüfen."
            if not choice:
                reason = "Für dieses Projekt fehlt eine aktive Freigabe." if mode == "locked" else ""
                return mode, False, reason
            if choice != (policy.view(p)["epoch"], profiles.MODEL, True):
                return "locked", True, "Eingang, Rechte oder Modell haben sich geändert. Erneut bestätigen."
            if self.stations.config or self.enrollment or (self.owner and not self.persistent):
                return "locked", True, "Eine andere Sprachfreigabe oder Aufnahme ist aktiv."
            if self.owner and sid != self.owner and (
                self.wakes or self.inflight or self.selection.batch or self.busy or self.jobs
                or self.timers or self.pending or self.sound.muted()
            ):
                return "locked", True, "Mikrofon oder Sprachauftrag in einer anderen Anmeldung aktiv."
            if not any(v.level for v in self.vault.profiles(p)):
                return "locked", True, "Kein freigegebenes Stimmprofil."
            return "verified", True, ""
        except UNAVAILABLE:
            return "locked", False, "Lokale Anmeldung und Stimmprofile prüfen."

    async def acquire_browser(self, req, sid):
        """Only an explicit microphone request can bind the remembered browser choice."""
        try:
            self.expire()
            mode, remembered, reason = self.browser_mode(sid)
            if mode != "verified":
                return fail(403, reason)
            if not remembered:
                return await self.wake(req, sid, "acquire")
            slot = req.headers.get("X-B1-Slot", "0")
            stamp = req.headers.get("X-B1-Input", "")
            if slot not in ("0", "1", "2", "3") or (stamp and not inputs.STAMP.fullmatch(stamp)):
                raise ValueError()
            if self.acquiring.locked():
                return fail(409, "Ein Mikrofon wird gerade eingerichtet.")
            if (sid, slot) in self.wakes and self.inputs.get("browser/" + slot, "") != stamp:
                return fail(409, "Dieser Eingang ist in einem anderen Tab aktiv.")
            async with self.acquiring:
                if self.owner != sid:
                    p = self.local(sid)
                    generation = self.input_generation(p)
                    ready = await self.worker("speaker-ready", b"")
                    if (ready["model"] != profiles.MODEL or self.input_generation(p) != generation
                            or self.local(sid) != p
                            or self.browser_mode(sid)[:2] != ("verified", True)):
                        raise ValueError()
                    # Invalidate the previous serial, dialogue, tickets and ephemeral input markers.
                    self.lock(keep_browser=True)
                    self.owner, self.project = sid, p
                    self.epoch = self.front.desk.policy.view(p)["epoch"]
                    self.sources = {"browser"}
                    self.persistent = True
                    serial = self.serial
                    try:
                        return await self.wake(req, sid, "acquire")
                    except (Exception, asyncio.CancelledError):
                        if self.serial == serial:
                            self.lock(sid=sid)
                        raise
                return await self.wake(req, sid, "acquire")
        except UNAVAILABLE:
            return fail(403, "Stimmprüfung gesperrt. Anmeldung, Modell und Browserfreigabe prüfen.")

    async def worker(self, op, body):
        from ..web import VOICE

        headers=dict(self.front.voice_headers)
        comparison="trial" if op=="stt-trial" else adaptive.REQUEST.get()
        if op=="stt" or comparison:
            headers["X-B1-Verified-Channel"]="1"
        if comparison:
            headers[adaptive.HEADER]=comparison
        if ASR_DETAIL.get() and op in ("stt","stt-whisper","stt-nano","stt-2b"):
            headers["X-B1-ASR-Detail"]="turn"
        async with self.front.http.post(
            VOICE + "/" + op, data=body,headers=headers,
            timeout=30, allow_redirects=False
        ) as r:
            if op in ("speaker", "speaker-public", "speaker-follow") and r.status == 422:
                raise ShortSpeech()
            if r.status != 200:
                raise ValueError()
            data=await r.json()
            if op=="stt-trial" and "revision" not in data:
                raise ValueError()
            return data

    def prepare_delivery(self, ctx, text, answer):
        self.delivery.pop(ctx.channel, None)
        if ("expression" not in ctx.rights or ctx.intent.name != "dialog" or
                self.front.desk.policy.limit(ctx.project, "speakers", ctx.cap) < 2):
            return
        settings = self.front.character.data
        habits = preferences.replies(ctx)
        data = character.delivery(settings, text, answer, habits=habits)
        self.delivery[ctx.channel] = (time.monotonic()+20, hash(answer), settings, json.dumps(data))

    def speech_headers(self, channel, answer):
        hint = self.delivery.pop(channel, None)
        if (hint and hint[0] > time.monotonic() and hint[1] == hash(answer)
                and hint[2] is self.front.character.data):
            return {**self.front.voice_headers, character.HEADER: hint[3]}
        return self.front.voice_headers

    def local(self, sid):
        s = self.front.sessions[sid]
        if (
            not self.available
            or self.front.remote
            or sid == "device"
            or s["private"]
            or not self.front.session_valid(s)
        ):
            raise ValueError()
        return s["project"]

    async def control(self, req, sid):
        try:
            self.expire()
            data = await req.json()
            action = data["action"]
            if action == "stop":
                self.vault.protect()
                self.optimizer.records.clear()
                self.optimizer.version+=1
                self.lock()
                self.front.rooms.revoke()
                return web.json_response({"locked": True})
            p = self.local(sid)
            if data.get("project") != p:
                raise ValueError()
            if action in ("list", "speechLevel", "speechReset", "speechRoom", "inbox", "collect",
                          "direct", "personalCode", "stations", "join", "legacy", "remove", "update",
                          "arm", "remember", "benchmark", "speechCompare", "begin", "save"):
                session = self.front.sessions[sid]
                with device_admin.select(session, req.headers.get("X-B1-Devices", "")):
                    await device_admin.confirm_pin(self.front.desk, p, session, data)
                    if self.local(sid) != p or self.front.sessions[sid] is not session:
                        raise ValueError()
                    return web.json_response(await self.manage(sid, p, action, data))
            return web.json_response(await self.manage(sid, p, action, data))
        except VoiceInputBusy:
            return fail(409, "Spracheingang belegt. Zuerst die laufende Sprachsitzung oder den Dauerbetrieb ausdrücklich beenden.")
        except SpeakerUnavailable:
            return fail(503, "Lokaler Sprecherdienst oder Modell für die Stimmprüfung noch nicht bereit. Später erneut prüfen.")
        except UNAVAILABLE:
            return fail(403, "Projekt, Anmeldecode, Freigaben und Stimmprofil prüfen.")

    def pending_access(self, ctx, sid, p):
        if ctx.project != p:
            return False
        if getattr(ctx, "written", False):
            if ctx.source == "browser":
                return ctx.sid == sid
            return ctx.station["s"] is self.front.sessions.get(sid)
        if ctx.source.startswith("term/") and not getattr(ctx, "delivered", False):
            return False
        return self.state(sid) == "verified" and self.owner == sid and self.valid()

    async def manage(self, sid, p, action, data):
        if action == "list":
            generation = self.input_generation(p)
            version = self.direct_version
            rows = [
                dict(id=v.ident, name=v.name, role=v.role, level=v.level, rights=v.rights,
                     faceDevices=v.face_devices, review=v.review, access=capabilities.audit(self, p, v),
                     tuning=dict(self.optimizer.report(p,v),
                                 revision=self.optimizer.setup_revision(p,v,self.front.sessions[sid])),
                     direct=direct.options(self, p, v), pin=self.codes.offer(p, v))
                for v in self.vault.profiles(p)
            ]
            previews = []
            for token, (ctx, _, text, _) in list(self.pending.items()):
                if self.pending_access(ctx, sid, p):
                    try:
                        ctx.check()
                        previews.append(dict(token=token, text=text, source=ctx.source))
                    except ValueError:
                        self.pending.pop(token, None)
            terminal_revision = self.terminal_revision.setdefault(p, secrets.token_hex(16))
            sources = {"browser": "Browser und USB", "device": "B1 · ALSA"}
            if getattr(self.front.desk,"world",None):
                for station in self.front.desk.world.displays.state(p):
                    if station["talk"]:sources["term/"+station["name"]]="Terminal · "+station["name"]
            stations = ["device"] if self.stations.device else []
            allowed = {}
            if self.front.rooms.enabled:
                from ..cameras.hub import request

                with suppress(*UNAVAILABLE):
                    async with asyncio.timeout(3):
                        for d in await request("inventory", p):
                            if "identify" in d["allow"]:
                                sources["cam/" + d["id"]] = d["room"] + " · " + d["id"]
                                from .stations import FLAGS

                                if set(FLAGS) <= set(d["allow"]):
                                    stations.append("cam/" + d["id"])
                                    allowed["cam/" + d["id"]] = d["allow"]
            if (self.local(sid) != p or self.input_generation(p) != generation or self.direct_version != version
                    or self.terminal_revision.get(p) != terminal_revision):
                raise ValueError()
            mode, remembered, reason = self.browser_mode(sid)
            return dict(
                profiles=rows,
                speechRoom=self.optimizer.room_status(sid,p),
                speechInputs=sorted(self.sources-{"browser"}) if sid==self.owner and p==self.project else [],
                channels=inputs.load(self.vault.db, p),
                terminalRevision=terminal_revision,
                permissions=profiles.RIGHTS,
                requires=profiles.REQUIRES,
                quality=dict(self.quality.report(p), selfTest=diagnostics.check(), practice=self.practice,
                             personal=self.personal_levels.report() if p==self.project else [],
                             calibration=self.selection.calibration.report() if p==self.project else []),
                mode=mode,
                remembered=remembered,
                reason=reason,
                pending=previews,
                sources=sources,
                stations=stations,
                stationAllowed=allowed,
                observationSeconds=max(0, int(self.stations.observation_end - time.monotonic()))
                if self.project == p
                else 0,
                observing=list(self.stations.config.get("observe", {}))
                if self.stations.config
                and self.project == p
                and self.stations.observation_end > time.monotonic()
                else [],
                active=dict(self.stations.status) if self.stations.config and self.project == p else {},
                stationCaps=self.stations.config["sources"]
                if self.stations.config and self.project == p
                else {},
                resume=bool(self.stations.config and self.project == p and self.stations.config["resume"]),
                background=bool(self.stations.config),
                cap=self.front.desk.policy.limit(p, "speakers"),
            )
        if action in ("speechProgress","speechEnd"):
            progress=self.optimizer.room_status(sid,p)
            if action=="speechEnd" and progress:
                self.optimizer.room=None
                return {}
            return progress
        if action == "cancelTurn":
            return {"cancelled":self.cancel(sid, data["turn"])}
        if action == "cueStarted":
            start,owner,serial=self.cue_times.pop(data["ticket"])
            if owner!=sid or serial!=self.serial or self.state(sid)!="verified" or self.project!=p:
                raise ValueError()
            self.quality.timing(p,"cue",start)
            return {}
        if action == "playing":
            started, owner, project, serial = self.play_times.pop(data["ticket"])
            if owner != sid or p != project or self.serial != serial or self.state(sid) != "verified":
                raise ValueError()
            self.quality.timing(p,"playback",started)
            return {}
        if action == "cancel":
            if self.enrollment and self.enrollment["sid"] == sid:
                self.enrollment = None
            return {}
        if action in ("approve", "deny"):
            ctx, draft, _, deadline = self.pending[data["token"]]
            if not self.pending_access(ctx, sid, p):
                raise ValueError()
            self.pending.pop(data["token"])
            if deadline <= time.monotonic():
                raise ValueError()
            ctx.check()
            if action == "approve":
                self.jobs.add(asyncio.current_task())
                try:
                    # Always checks the existing secret and one-time desk token, never a spoken PIN.
                    await self.front.desk.confirm(p, draft, dict(token=data["token"], code=data["code"]))
                finally:
                    self.jobs.discard(asyncio.current_task())
            return {}
        authority.credentials(self.front, data["code"])
        if action in ("speechLevel","speechReset"):
            if (action=="speechLevel" and data["level"]!=0
                    and (self.busy or self.enrollment or self.optimizer.room)):
                raise ValueError()
            return self.optimizer.manage(p,action,data,session=self.front.sessions[sid])
        if action=="speechRoom":
            return self.optimizer.start_room(sid,p,data)
        if action in ("inbox","collect"):
            return self.inbox.manage(sid,p,data["id"],action)
        if action in ("direct", "personalCode"):
            if action == "personalCode":
                await self.codes.change(sid, p, data)
            elif not direct.change(self, sid, p, data):
                return {}
            # Retire only this speaker's open turns and approvals. A global
            # microphone lock would also withdraw independent station consent.
            ident = data["id"]
            self.direct_version += 1
            self.direct_changes[p, ident] = self.direct_version
            self.dialog.forget(p, ident)
            for token, (turn, *_) in list(self.pending.items()):
                if (turn.project, turn.ident) == (p, ident):
                    self.pending.pop(token)
        elif action == "stations":
            await self.stations.activate(sid, p, data)
        elif action == "join":
            if not self.stations.config or p != self.project or not self.valid():
                raise ValueError()
            if self.owner != STATION and self.owner != sid:
                self.detach(self.owner)
            self.owner = sid
        elif action == "legacy":
            self.vault.disable()
            self.lock()
        elif action == "remove":
            self.vault.change(p, data["id"])
            self.optimizer.clear(p,data["id"])
            self.front.desk.board.standing.erase(p,data["id"])
            self.front.desk.initiative.drop_voice(p,data["id"])
            self.lock(project=p, keep_browser=True)
        elif action == "update":
            if self.vault.change(p, data["id"], profiles.details(data)):
                self.optimizer.clear(p,data["id"])
                self.front.desk.board.standing.stop(p,data["id"])
                self.front.desk.initiative.drop_voice(p,data["id"])
            self.lock(project=p, keep_browser=True)
        elif action in ("arm", "remember"):
            self.front.desk.policy.require(p, "speakers", 1)
            generation = self.input_generation(p)
            epoch = self.front.desk.policy.view(p)["epoch"]
            sources = inputs.validate(data["channels"]) if "channels" in data else inputs.load(self.vault.db, p)
            # A device can be revoked and a new one given the same name while
            # speaker-ready is pending. Do not write back a superseded selection.
            terminal_revision = self.terminal_revision.get(p)
            uses_terminals = any(source.startswith("term/") for source in sources)
            if uses_terminals and (not terminal_revision or data.get("terminalRevision") != terminal_revision):
                raise ValueError()
            if action == "remember" and (
                data.get("consent") is not True or data.get("channels") != ["browser"] or self.stations.config
            ):
                raise ValueError()
            if not sources or not any(v.level for v in self.vault.profiles(p)):
                raise ValueError()
            try:
                ready = (await self.worker("speaker-ready", b""))["model"] == profiles.MODEL
            except UNAVAILABLE:
                ready = False
            if (
                p != self.local(sid)
                or self.input_generation(p) != generation
                or (uses_terminals and self.terminal_revision.get(p) != terminal_revision)
                or epoch != self.front.desk.policy.view(p)["epoch"]
            ):
                raise ValueError()
            device_admin.recheck(self.front, data)
            self.front.desk.policy.require(p, "speakers", 1)
            if not ready:
                raise SpeakerUnavailable()
            self.lock()
            with self.vault.db:
                inputs.save(self.vault.db, p, sources)
                if action == "remember":
                    self.vault.db.execute("INSERT INTO voice_browser VALUES(1,?,?,?)", (p, epoch, profiles.MODEL))
            if action == "arm":
                self.owner, self.project = sid, p
                self.sources = set(sources)
                self.epoch = epoch
        elif action in ("benchmark","speechCompare"):
            self.front.desk.policy.require(p,"speakers",2)
            if (data.get("consent") is not True or self.stations.config or self.busy or
                    not any(v.ident==data["id"] and v.level>=2 and "context" in v.rights for v in self.vault.profiles(p))):
                raise ValueError()
            compare=action=="speechCompare"
            if compare:
                person=next(v for v in self.vault.profiles(p) if v.ident==data["id"])
                if not self.optimizer.levels(p,person)[1]:
                    raise ValueError()
            self.require_free_input(sid, p)
            self.lock(project=p, keep_browser=True)
            self.enrollment=dict(sid=sid,p=p,test=data["id"],expires=time.monotonic()+(600 if compare else 360),
                                 compare=compare,version=self.optimizer.version,measurements=[],
                                 epoch=self.front.desk.policy.view(p)["epoch"],rows=[],busy=False)
            return benchmark.prompt(self.enrollment)
        elif action == "begin":
            if data["consent"] is not True:
                raise ValueError()
            operator = device_admin.current(self.front.desk, p, self.front.sessions[sid])
            if not operator:
                self.front.desk.policy.require(p, "speakers", 1)
            details = profiles.details(data)
            self.require_free_input(sid, p)
            self.lock(project=p, keep_browser=True)
            self.enrollment = dict(
                sid=sid,
                p=p,
                details=details,
                operator=operator,
                expires=time.monotonic() + 240,
                epoch=self.front.desk.policy.view(p)["epoch"],
                rows=[],
                busy=False,
            )
            return self.prompt(self.enrollment)
        elif action == "save":
            e = self.current(sid, p, data["token"])
            if e.get("operator") and device_admin.current(self.front.desk, p, self.front.sessions[sid]) is not e["operator"]:
                raise ValueError()
            if "test" in e or len(e["rows"]) != 3 or e["busy"]:
                raise ValueError()
            self.require_free_input(sid, p)
            self.vault.enroll(p, e["details"], e["rows"])
            self.lock(project=p, keep_browser=True)
        else:
            raise ValueError()
        self.front.desk.schedule.log(
            p,
            "Stimmprofile",
            {
                "legacy": "Klassisch",
                "remove": "Entfernt",
                "update": "Profil gespeichert",
                "direct": "Persönliche Sprachfreigabe geändert",
                "personalCode": "Persönliche Textfreigabe geändert",
                "arm": "Aktiviert",
                "remember": "Stimmprüfung für Browser gespeichert",
                "save": "Gespeichert",
                "stations": "Dauerbetrieb aktiviert",
                "join": "Dauerbetrieb verbunden",
            }[action],
        )
        return {}

    def require_free_input(self, sid, project):
        if (self.stations.config or self.project not in (None, project)
                or self.enrollment and self.enrollment["expires"] > time.monotonic()
                and (self.enrollment["p"] != project or self.enrollment["sid"] != sid)):
            raise VoiceInputBusy()

    def current(self, sid, p, token):
        e = self.enrollment
        if (
            not e
            or e["sid"] != sid
            or e["p"] != p
            or e["token"] != token
            or e["expires"] <= time.monotonic()
            or e["epoch"] != self.front.desk.policy.view(p)["epoch"]
        ):
            raise ValueError()
        if e.get("operator"):
            e["operator"].verify(self.front.desk, p, self.front.sessions[sid])
        return e

    @staticmethod
    def prompt(e):
        e.update(phrase=profiles.phrase() if len(e["rows"]) < 3 else "", token=secrets.token_urlsafe(24))
        return dict(phrase=e["phrase"], token=e["token"], count=len(e["rows"]))

    async def sample(self, req, sid):
        e = None
        try:
            p = self.local(sid)
            token = req.headers.get("X-B1-Challenge", "")
            current = self.current(sid, p, token)
            if current["busy"] or not current["phrase"] or self.sound.muted():
                raise ValueError()
            e = current
            e["busy"] = True
            raw = await req.read()
            if "test" in e:
                if not FOLLOW_FRAMES*640<=len(raw)<=384000 or len(raw)%2 or self.sound.overlaps(raw):
                    raise ValueError()
                result=await benchmark.sample(self,e,raw,req.headers.get("X-B1-Input",""))
                if self.enrollment is not e or e["expires"]<=time.monotonic() or self.local(sid)!=p or e["epoch"]!=self.front.desk.policy.view(p)["epoch"]:
                    raise ValueError()
                if not result["phrase"]:
                    self.enrollment=None
                return web.json_response(result)
            if not 64000 <= len(raw) <= 384000 or len(raw) % 2 or self.sound.overlaps(raw):
                raise ValueError()
            vector, _ = profiles.measurement(await self.worker("speaker", raw), True)
            transcript=await self.worker("stt",raw)
            if transcript.get("uncertain"):
                raise ValueError()
            words=transcript["text"]
            if self.current(sid, self.local(sid), token) is not e or profiles.normal(
                words
            ) != profiles.normal(e["phrase"]):
                raise ValueError()
            if any(not 0.42 <= float(v @ vector) < 0.99999 for v in e["rows"]):
                raise ValueError()
            e["rows"].append(vector)
            return web.json_response(self.prompt(e))
        except UNAVAILABLE:
            return fail(
                422, "Probe abgelehnt. Alle fünf Wörter deutlich sprechen, Abstand und Geräusche prüfen."
            )
        finally:
            if e:
                e["busy"] = False

    def timer(self, ctx, minutes):
        # A local timer can outlive a camera view, but never an owner's speaker grant.
        ctx = replace(ctx, stream=None)
        if getattr(ctx, "written", False):
            ctx.guard = ctx.reminder
        if len(self.timers) >= 8:
            raise ValueError()

        async def fire():
            await asyncio.sleep(minutes * 60)
            with suppress(ValueError):
                ctx.check()
                self.front.desk.schedule.notify(ctx.project, "Sprachtimer", "Die Zeit ist abgelaufen.")

        t = asyncio.create_task(fire())
        self.timers.add(t)
        t.add_done_callback(self.timers.discard)

    def channel(self, sid, stream=None, slot="0"):
        source = "cam/" + stream.grant.device if stream else "device" if sid == "device" else "browser"
        if source not in self.sources or slot not in (
            ("0", "1", "2", "3") if source == "browser" else ("0",)
        ):
            raise ValueError()
        ctx = Access(self, sid, self.project, source, self.serial, stream)
        ctx.grant_version = self.direct_version
        ctx.channel = source + "/" + slot if source == "browser" else source
        if stream and "presence" in getattr(stream, "flags", ()):
            ctx.room_epoch = getattr(getattr(stream, "scene", None), "presence_epoch", None)
        ctx.check()
        return ctx

    def bind_input(self, ctx, mic):
        """A changed input ends continuity before we offer a follow-up token.

        This ephemeral marker never identifies a person or confers permissions.
        """
        if mic and not inputs.STAMP.fullmatch(mic):
            raise ValueError()
        if self.inputs.get(ctx.channel, "") != mic:
            self.dialog.disconnect(ctx.channel)
            self.selection.calibration.rows.pop(ctx.channel, None)
            for key in list(self.personal_levels.rows):
                if key[0]==ctx.channel:
                    del self.personal_levels.rows[key]
            self.quality.last.pop((ctx.project, ctx.channel), None)
            self.inputs[ctx.channel] = mic
        ctx.mic = mic

    async def public_reply(self, ctx, raw, epoch):
        """Short clips can only get a fixed, public reply. No context or dispatch."""
        def check():
            ctx.check()
            if ctx.source != "browser" or self.sound.epoch != epoch or self.sound.muted():
                raise ValueError()

        check()
        if len(raw) > 4 * 32000:
            raise ShortSpeech()
        proof = await self.worker("speaker-public", raw)
        check()
        if not self.vault.claim_public_browser(ctx.project, proof, raw):
            raise ShortSpeech()
        result = await self.worker("stt", raw)
        check()
        question = profiles.normal(result["text"])
        if question not in PUBLIC_QUESTIONS:
            raise ShortSpeech()
        key = hash(question)
        if key in self.last_words:
            return ""
        self.last_words[key] = time.monotonic()
        return speech.reply(question, [])

    def cancel(self, sid, turn):
        job = self.inflight.get((sid, turn))
        if not job:
            return False
        ctx, task = job
        if ctx and ctx.intent and ctx.intent.name not in {"dialog", "web"}:
            return False
        if ctx:
            ctx.cancelled = True
        task.cancel()
        return True

    async def barge(self, sid, req):
        """One verified stop phrase, bound to the same in-progress read, never a new command."""
        turn = req.headers["X-B1-Turn"]
        job = self.inflight.get((sid, turn))
        if not job or not job[0]:
            return False
        ctx = job[0]
        if (not ctx.intent or ctx.intent.name not in {"dialog","web"} or not ctx.ident
                or ctx.source != "browser" or ctx.short or ctx.overlap or "duplex" not in ctx.rights
                or ctx.channel != "browser/" + req.headers["X-B1-Slot"]
                or req.headers["X-B1-Voice"] != ctx.serial or req.headers.get("X-B1-Input","") != ctx.mic):
            return False
        ctx.check()
        self.front.desk.partner.ensure(ctx.project, 3)
        if ctx.cap < 3 or self.front.desk.policy.limit(ctx.project, "speakers",ctx.cap) < 3:
            return False
        epoch = self.sound.epoch
        raw = await req.read()
        if (self.sound.muted() or len(self.limits) >= 24 or not 32000 <= len(raw) <= 144000
                or len(raw) % 2 or not self.sound.claim(raw)):
            return False
        self.limits.append(time.monotonic())
        person = self.vault.identify(ctx.project, await self.worker("speaker", raw))
        ctx.check()
        if not person or ctx.ident != person.ident or not self.vault.fresh(ctx.ident, raw):
            return False
        phrase = profiles.normal((await self.worker("stt",raw))["text"])
        ctx.check()
        if (self.inflight.get((sid, turn)) is not job or self.sound.epoch != epoch or self.sound.muted()
                or hash(phrase) in self.last_words or phrase not in dialog.STOP |
                {"stoppe die suche", "stopp die suche", "bitte abbrechen", "brich die suche ab",
                 "abbrechen", "recherche abbrechen", "bitte die suche abbrechen"}):
            return False
        self.last_words[hash(phrase)] = time.monotonic()
        return self.cancel(sid,turn)

    async def hear(self, sid, raw, serial, stream=None, *, slot="0", follow="", ui=None, mic="", turn="", camera_reply=None):
        if not turn:
            return await self.process(sid, raw, serial, stream, slot, follow, ui, mic, "", camera_reply)
        if (sid == "device" or stream or not re.fullmatch("[a-f0-9]{32}",turn)
                or len(self.inflight) >= 8 or (sid,turn) in self.inflight):
            raise ValueError()
        task = asyncio.current_task()
        self.inflight[sid,turn] = (None,task)
        try:
            return await self.process(sid,raw,serial,stream,slot,follow,ui,mic,turn)
        except (asyncio.CancelledError, ValueError):
            context = self.inflight[sid,turn][0]
            if context and context.cancelled:
                return ""
            raise
        finally:
            self.inflight.pop((sid,turn),None)

    async def process(self, sid, raw, serial, stream, slot, follow, ui, mic, turn, camera_reply=None):
        """One clip, one trusted source, one decision. Ignore caller-supplied text, roles and scores."""
        self.expire()
        ctx = self.channel(sid, stream, slot)
        brief = ui is not None and ui.pop("_brief", False)
        learning=getattr(self.front.desk,"dialog_learning",None)
        trace=learning.begin(sid,voice=True) if learning and ctx.source=="browser" else None
        person=None
        def personal_input():
            if not stream:
                return True
            single=getattr(getattr(stream,"scene",None),"single_person",None)
            return bool(person and "scene" in person.rights and ctx.source not in person.face_devices
                and "presence" in getattr(stream,"flags",()) and single and single())
        if learning and ctx.source!="browser":
            def input_current():
                ctx.check()
                if ctx.source not in self.sources or ctx.private_reply:
                    raise ValueError()
                if stream:
                    if "presence" not in getattr(stream,"flags",()):
                        raise ValueError()
                    stream.check("presence")
                    if (ctx.room_epoch is None or stream.scene.presence_epoch is not ctx.room_epoch
                            or not stream.scene.single_person()
                            or ctx.person and (not personal_input() or privacy.shared_room(ctx))):
                        raise ValueError()
            trace=learning.begin_input(ctx.project,"camera" if stream else "station",input_current)
        verified=False
        match={}
        response=""
        acoustic=ui.pop("_acoustic","") if ui is not None else ""

        def declined(message, cause=""):
            if self.serial == serial:
                self.quality.record(ctx.project, ctx.channel, cause)
            # Only the signed-in browser may show these fixed notices. Never
            # put rejected speech, a profile name or a score in a response.
            if ctx.source == "browser" and ui is not None:
                ui["retry"] = message
            return ""

        if turn:
            self.inflight[sid,turn] = (ctx,asyncio.current_task())
        now = time.monotonic()
        if serial != ctx.serial or len(raw) % 2 or not 0 < len(raw) <= 960000:
            raise ValueError()
        if len(raw) < 32000 and ctx.source != "browser" and not follow:
            raise ValueError()
        if self.sound.muted():
            return declined("Die Wiedergabe läuft noch oder klingt nach. Bitte kurz warten.", "echo")
        if not self.selection.available(ctx.channel, self.busy) or self.enrollment:
            return declined("Die Sprachverarbeitung ist noch belegt. Bitte kurz warten.", "busy")
        if ctx.source == "browser":
            self.bind_input(ctx, mic)
        if follow and self.dialog.token(ctx.channel) != follow:
            self.quality.add(ctx.project, now, "lost", follow=True)
            return declined("Das Rückfragefenster ist abgelaufen. Bitte die ganze Frage neu stellen.", "lost")
        if len(raw) < (FOLLOW_FRAMES if follow else PUBLIC_FRAMES) * 640:
            self.quality.record(ctx.project, ctx.channel, "short")
            self.quality.add(ctx.project, now, "short", follow=follow)
            raise ShortSpeech()
        practice=self.optimizer.room
        if practice and practice["source"]==ctx.source and (follow or len(raw)<32000):
            return ""
        before = self.sound.epoch
        # No arbitration delay for an exclusive, single-channel transport.
        exclusive=self.sources=={ctx.source} and ctx.source!="browser"
        if not await self.selection.enter(ctx.channel,raw,priority=bool(follow),exclusive=exclusive):
            return declined("Ein anderer Mikrofoneingang hat Vorrang.", "other")
        ctx.check()
        if not self.selection.available(ctx.channel, self.busy) or self.enrollment or self.sound.epoch != before:
            return ""
        now = time.monotonic()
        while self.limits and now - self.limits[0] > 60:
            self.limits.popleft()
        if len(self.limits) >= 24:
            return declined("Zu viele Sprachanfragen. Bitte einen Moment warten.")
        try:
            claimed = self.sound.claim(raw, follow=bool(follow))
        except ShortSpeech:
            self.quality.record(ctx.project,ctx.channel,"short")
            raise
        if not claimed:
            if self.sound.overlaps(raw):
                return declined("Die Aufnahme überschneidet sich mit der Wiedergabe. Bitte erneut fragen.", "echo")
            self.quality.record(ctx.project,ctx.channel,"replay")
            return ""
        self.limits.append(now)
        sound_epoch = self.sound.epoch
        task = asyncio.current_task()
        self.jobs.add(task)
        self.selection.active[ctx.channel] = now
        self.busy = True
        acquired = False
        started=time.monotonic()
        outcome = "identity"
        voice_ok=False
        prefix = None
        if self.prefix and self.prefix[1] == ctx.channel:
            prefix,self.prefix=self.prefix,None
        try:
            self.front.governor.voice()
            try:
                if len(raw) < 32000:
                    raise ShortSpeech()
                proof = await self.worker("speaker", raw)
            except ShortSpeech:
                if prefix:
                    raise
                if follow:
                    entry = self.dialog.windows.get(ctx.channel)
                    if not entry or not entry.evidence or len(entry.evidence) >= 3 or len(raw) > 128000:
                        raise
                    ctx.check()
                    ctx.short = True
                    proof = await self.worker("speaker-follow", raw)
                else:
                    if ctx.source != "browser":
                        raise
                    answer = await self.public_reply(ctx, raw, sound_epoch)
                    voice_ok = bool(answer)
                    outcome = "answered" if answer else "short"
                    return answer
            # Different channels can extract raw proofs concurrently. Only one
            # authenticated turn may consume state, call tools or prepare playback.
            async with asyncio.timeout(6):
                await self.selection.turn.acquire()
                acquired = True
            ctx.check()
            if self.enrollment or sound_epoch != self.sound.epoch or self.sound.muted():
                outcome = "cancelled"
                return ""
            if follow and self.dialog.token(ctx.channel) != follow:
                outcome = "lost"
                return ""
            if ctx.short:
                person = self.vault.follow_match(ctx.project, proof, entry.speaker)
            else:
                person = self.vault.identify(ctx.project, proof,
                    **({"observation":match} if trace and trace.detail else {}))
            if person:
                ctx.sample = unit(proof["vector"])
            if person and not person.level:
                return ""
            if practice and practice["source"]==ctx.source:
                if follow or not personal_input() or not person or ctx.short or not self.vault.fresh(person.ident,raw):
                    return ""
                def check_sample():
                    ctx.check()
                    if not personal_input():
                        raise ValueError()
                await self.optimizer.room_sample(practice,ctx.channel,person,raw,check_sample)
                outcome="pause"
                return ""
            if person:
                ctx.person = person
                ctx.ident = person.ident
                ctx.cap = person.level
                ctx.rights = person.rights
                # A fresh identity consumes only that speaker's pending turn on that input.
                ctx.pending_setting = self.dialog.settings.pop(self.dialog.key(ctx), None)
                ctx.booking = self.dialog.bookings.pop(self.dialog.key(ctx), None)
                ctx.target = self.dialog.targets.pop(self.dialog.key(ctx), None)
            if follow:
                previous=self.dialog.windows.get(ctx.channel)
                if person and previous and previous.speaker!=person.ident:
                    outcome="switch"
                self.dialog.resume(ctx, follow)
            else:
                self.dialog.windows.pop(ctx.channel, None)
            clip=raw
            if (person and follow and prefix and prefix[0]>time.monotonic() and
                    prefix[1:5]==(ctx.channel,ctx.ident,follow,sound_epoch) and
                    "duplex" in ctx.rights and ctx.previous=="dialog"):
                self.front.desk.partner.ensure(ctx.project,3)
                ctx.overlap=True
                clip=(prefix[5]+raw)[:960000]
                combined=self.vault.identify(ctx.project,await self.worker("speaker",clip))
                ctx.check()
                if not combined or combined.ident!=ctx.ident:return ""
            self.quality.timing(ctx.project, "identity",started)
            if trace:
                trace.phase["identity"]=trace.elapsed()
            decoding = time.monotonic()
            outcome = "transcript" if person else "identity"
            calibration=(ctx.channel,ctx.ident,mic)
            if person and not ctx.short and not ctx.overlap:
                self.personal_levels.observe(calibration,raw)
            if person and not self.vault.fresh(person.ident,raw):
                outcome="replay"
                return ""
            tuning_key=(ctx.project,ctx.ident,ctx.channel,mic)
            def still_valid():
                ctx.check()
                if sound_epoch!=self.sound.epoch or self.sound.muted() or not personal_input():
                    raise ValueError()
            detailed=bool(trace and trace.detail and person and not ctx.short and not ctx.overlap
                          and "context" in ctx.rights and not privacy.shared_room(ctx))
            token=ASR_DETAIL.set(detailed)
            try:
                result=await self.optimizer.hear(tuning_key,person,clip,still_valid,
                    eligible=not ctx.overlap and personal_input(),full=not ctx.short,browser=acoustic,
                    ctx=ctx,trace=trace if detailed else None)
            finally:
                ASR_DETAIL.reset(token)
            recovered = False
            if (person and not ctx.short and not ctx.overlap and not ctx.booking and not ctx.target and not follow
                    and not result["text"].strip() and not result.get("uncertain") and not result.get("conflict")):
                from .transcript import recover
                ctx.check()
                if sound_epoch != self.sound.epoch or self.sound.muted():
                    return ""
                result = await recover(self.worker, clip, self.personal_levels.gain(calibration))
                recovered = True
            if ctx.short and not result["text"].strip() and not result.get("uncertain") and not result.get("conflict"):
                ctx.check()
                if sound_epoch != self.sound.epoch or self.sound.muted():
                    return ""
                result = await self.worker("stt-follow", clip)
            self.quality.timing(ctx.project, "stt",decoding)
            if trace:
                trace.phase["stt"]=round((time.monotonic()-decoding)*1000)
            ctx.check()
            if sound_epoch != self.sound.epoch or self.sound.muted():
                return ""
            if result.get("conflict"):
                if detailed:
                    trace.rejection("conflict")
                    from . import plausibility
                    try:
                        plausibility.offer(ctx,trace,result)
                    except UNAVAILABLE:
                        pass
                return REPEAT if person else ""
            text = result["text"].strip()
            if person and not ctx.short and ctx.source == "browser" and not ctx.overlap:
                # Only strip the optional spoken lead-in after a full fresh match.
                # Deduplication, grammar and permissions still see the exact request.
                text = LEAD_IN.sub("", text, count=1).strip()
            if not text:
                if detailed:
                    trace.rejection("empty")
                if ctx.short and person:
                    raise commands.UnclearFollowUp()
                return declined("Keine verständliche Sprache erkannt. Bitte die Frage wiederholen.")
            # Independent of the microphone, timestamp, gain, punctuation or selected profile.
            key = hash(profiles.normal(text))
            if key in self.last_words:
                outcome = "replay"
                return ""
            self.last_words[key] = time.monotonic()
            if not person:
                public = profiles.normal(text)
                if public in PUBLIC_QUESTIONS:
                    outcome = "answered"
                    return speech.reply(public, [])
                return ""
            outcome = "denied"
            effective = self.front.desk.policy.limit(ctx.project, "speakers", ctx.cap)
            if effective < 1:
                return ""
            voice_ok=True
            # Naming prompts and other active conversations can precede command parsing.
            if commands.CREDENTIAL.search(text):
                raise ValueError()
            if (trace and ctx.project==trace.p and not ctx.short and not ctx.overlap and personal_input()
                    and "context" in ctx.rights and effective>=2 and not privacy.shared_room(ctx)
                    and not profiles.normal(text).startswith("antworte privat ")):
                verified=True
                trace.question(text)
                self.dialog.scope_trace(ctx, trace)
                if trace.coaching:
                    ctx.dialog_trace = trace
                    trace.observe("hearing",ctx,result,raw,match)
                    trace.data["recognition"] = dict(uncertain=bool(result.get("uncertain")), recovered=recovered)
            ctx.unsafe_transcript = recovered or bool(result.get("uncertain"))
            ctx.recognizer = result.get("engine", "")
            uncertain=commands.parse(text,ctx.previous) if result.get("uncertain") and not ctx.short and not routing.plan(text) else None
            if result.get("uncertain") and (profiles.normal(text).startswith("bestätige ziel") or
                    ctx.previous in {"wled","directory"} or
                    (ctx.project,ctx.ident,ctx.channel) in self.front.desk.discovery.questions or
                    uncertain and uncertain.name=="nodes" and uncertain.arg=="directory" or
                    (ctx.project,ctx.ident,ctx.channel) in self.front.desk.wled.discovery.questions or
                    not uncertain or uncertain.name in (
                    "web", "dialog", "askWeb", "inventory", "booking", "partner", "wled", "cinema") or
                    uncertain.name=="mission" and uncertain.arg in {"standing","watchInbox","watchStatus","watchQuiet"}):
                # The pending booking was consumed at turn start. Never reuse
                # an uncertain confirmation. Stop commands stay available.
                ctx.check()
                self.last_words.pop(key, None)
                outcome = "transcript"
                return REPEAT
            if not recovered and not ctx.overlap and not ctx.short and await self.front.rooms.pairing.verify(ctx, text):
                trace=None
                outcome = "answered"
                return "Probe bestätigt. Bitte am B1 weiter."
            if sound_epoch != self.sound.epoch or self.sound.muted():
                return ""
            response = await commands.dispatch(self, ctx, text)
            if ctx.intent.name=="mission" and ctx.intent.arg=="panic":
                outcome = "pause"
                return ""
            ctx.check()
            if sound_epoch != self.sound.epoch or self.sound.muted():
                outcome = "cancelled"
                return ""
            if ui is not None and ctx.stock_changed:ui["stockChanged"]=True
            if ui is not None and ctx.nav:ui["view"]=ctx.nav
            if ui is not None and ctx.source == "browser":
                if ctx.setting:
                    ui["setting"] = ctx.setting
                if getattr(ctx, "shortcut", None):
                    ui["shortcut"] = ctx.shortcut
                if ctx.character_changed:
                    ui["characterChanged"] = ctx.character_changed
            if ui is not None and ctx.intent.name == "pause":
                ui["paused"] = True
            if ui is not None and ctx.route in {"fast", "deep", "fallback", "auto", "web", "follow"}:
                ui["voiceRoute"] = ctx.route
                if ctx.route == "fast" and ctx.analysis_idle:
                    ui["analysisIdle"] = True
            if ui is not None and ctx.report and (ctx.intent.name=="web" or
                    ctx.intent.name=="inventory" and ctx.intent.arg in {"price","sendPrice"}):
                ui["sources"] = ctx.report["sources"]
            if (not ctx.short and not ctx.edit and not ctx.display and ctx.intent.name in ("info", "dialog")
                    and "ruhe beim arbeiten" not in preferences.replies(ctx)
                    and self.front.character.data["profiles"][self.front.character.data["active"]]["initiative"]!="quiet"):
                with suppress(ValueError):
                    extra = rooms.hint(ctx)
                    if not extra:
                        extra = self.front.desk.initiative.hint(ctx)
                    if not extra and len(response)<285:
                        extra=self.front.desk.board.standing.hint(ctx)
                    if not extra and len(response)<285:
                        from ..places.assistant import hint
                        extra=hint(ctx)
                    if extra:
                        response = response[:320].rstrip() + extra
            # Use only the final filtered reply. An abandoned model answer must
            # never be displayed after a change of route or a failed tool.
            display = response
            if (ctx.display and ctx.display[0]==response and (ctx.combined or ctx.intent.name in ("dialog","inventory"))):
                display = ctx.display[1]
            if (brief and ctx.intent.name=="dialog" and not ctx.edit and not ctx.short and
                    not character.SERIOUS.search(text+" "+display) and
                    not re.search(r"(?i)\b(?:aber|jedoch|außer|ausser|vorsicht|unsicher|risiko|achtung|warnung|wichtig|nicht|kein\w*)\b",display)):
                sentence = re.search(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])",response)
                if sentence and sentence.start()>=25:
                    response=response[:sentence.start()]
            if ui is not None and ctx.source=="browser" and display!=response:
                ui["fullAnswer"] = display
            if (not ctx.combined and ctx.intent.name != "inventory" and routing.readonly(ctx.intent)
                    and (ctx.intent.name, ctx.intent.arg) != ("capabilities", "self") and response):
                routing.remember(ctx, ("read",ctx.intent))
            if ctx.intent.name=="info" and len(display)<150 and self.front.desk.wled.enabled:
                from ..wled.voice import question
                if prompt:=question(ctx,self.front.desk.wled,automatic=True):
                    display=display+" "+prompt
                    response=display
            if (ctx.intent.name=="info" and len(display)<150 and
                    not getattr(ctx,"wled_question",False) and self.front.desk.discovery.enabled):
                from ..discovery.voice import question
                if prompt:=question(ctx,self.front.desk.discovery,automatic=True):
                    display=display+" "+prompt
                    response=display
            station = (ctx.stream and getattr(ctx.stream, "socket", False) is None
                       and camera_reply is not None and ctx.intent.name == "dialog")
            if station and self.dialog.allowed(ctx):
                # A station has no browser socket on which to deliver the answer as text.
                self.dialog.reserve(ctx)
                camera_reply["receipt"] = self.station_receipt(
                    ctx, text, response[:380], time.monotonic()-started, sound_epoch)
            else:
                self.dialog.finish(ctx, text, response if ctx.stream else display)
                if ctx.intent.name=="dialog":
                    self.optimizer.feedback(ctx,getattr(ctx,"feedback_kind",""),time.monotonic()-started)
            if ctx.stream and ctx.private_reply and camera_reply is not None:
                # The short-lived guard retains neither identity samples nor dialogue or tool data.
                camera_reply["guard"] = replace(ctx.session_only(), cap=ctx.cap, private_reply=True,
                                                room_epoch=ctx.room_epoch, ident=ctx.ident,
                                                grant_version=ctx.grant_version).check
            self.prepare_delivery(ctx, text, response)
            if ctx.intent.name not in ("dialog", "info", "clear", "web", "handoff", "pause", "capabilities", "preference"):
                self.front.desk.schedule.log(
                    ctx.project,
                    "Sprachbefehl",
                    {
                        "timer": "Timer gestartet",
                        "ptz": "PTZ übergeben",
                        "light": "Licht zur Prüfung",
                        "card": "Aufgabe zur Prüfung",
                        "tasks": "Aufgaben gelesen",
                        "files": "Projektquelle gelesen",
                        "calendar": "Kalender gelesen",
                        "scene": "Raumauskunft",
                        "why": "Entscheidung erklärt",
                        "mission": "Kontrollzentrum",
                        "nav":"Ansicht gewechselt",
                        "settings":"B1-Einstellungen geprüft",
                        "nodes":"Raum und Geräte",
                        "vacuum":"Saugroboter",
                        "cinema":"Mediathek",
                        "wled":"WLED-Licht",
                        "shelly":"Shelly", "tuya":"Tuya",
                        "world":"Arbeitsplatz abgerufen",
                        "partner":"Projektwissen geprüft",
                        "inventory":"Inventaranfrage",
                        "location":"Standortauskunft",
                        "booking":"Buchungsdialog",
                    }[ctx.intent.name],
                )
            outcome = "answered" if response else "pause"
            return response
        except (commands.WithheldAnswer, dialog.MissingReference):
            # Neither the rejected turn nor its prompt should become a coaching example.
            outcome = "denied"
            raise
        except NoFinalAnswer:
            outcome = "empty"
            raise
        except commands.UnclearFollowUp:
            outcome = "transcript"
            raise
        except ShortSpeech:
            outcome = "short"
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except TimeoutError:
            outcome = "timeout"
            raise
        except (aiohttp.ClientError, OSError, KeyError, TypeError, IndexError):
            outcome = "failed"
            raise
        finally:
            final = "cancelled" if ctx.cancelled else outcome
            if self.serial == serial and (ctx.mic is None or self.inputs.get(ctx.channel,"")==ctx.mic):
                self.quality.record(ctx.project,ctx.channel,final)
            self.quality.add(ctx.project, started, final, ctx.route, follow)
            self.quality.tool(ctx.project,ctx.intent,final)
            if trace and verified and self.serial==serial and not ctx.private_reply:
                if final != "answered":
                    trace.data.pop("previous", None)
                    trace.data.pop("preceding", None)
                trace.voice(ctx,final,follow,response)
                if final == "answered":
                    self.dialog.mark_trace(ctx, trace)
                self.optimizer.outcome(ctx,trace,final)
                if ui is not None and trace.detail and trace.detail.id in trace.session.get("dialogAudio",{}):
                    ui["diagnosticTurn"]=trace.detail.id
            elif trace and trace.detail and self.serial==serial and not verified:
                if final=="identity":
                    trace.rejection(match.get("reason","level"))
                elif final in ("short","replay"):
                    trace.rejection(final)
            if (self.serial==serial and getattr(ctx,"read_options",()) and final=="answered"):
                self.front.desk.assistance.feedback(ctx,True)
            if final=="answered" and ctx.intent and ctx.intent.name=="info":
                self.quality.timing(ctx.project,"status",started)
            if follow and self.dialog.token(ctx.channel) == follow:
                self.dialog.windows.pop(ctx.channel, None)
            if acquired:
                self.selection.turn.release()
            self.selection.active.pop(ctx.channel, None)
            self.busy = bool(self.selection.active)
            self.jobs.discard(task)
            desk=self.front.desk
            if desk:desk.partner.measure(ctx.project,"Sprache und Stimmprüfung",started,voice_ok)

    @contextmanager
    def station_receipt(self, ctx, text, answer, elapsed, epoch):
        """Keep duplex interruption available while a station sends its first and only output."""
        ctx.check()
        if self.sound.epoch != epoch or self.sound.muted() or not self.dialog.allowed(ctx):
            raise ValueError()
        if self.dialog.token(ctx.channel) or ctx.channel in self.selection.active:
            raise ValueError()
        self.dialog.validate_delivery(ctx)
        self.dialog.open_window(ctx, "dialog")
        window = self.dialog.windows[ctx.channel]

        def check():
            ctx.check()
            if (self.dialog.windows.get(ctx.channel) is not window or window.until <= time.monotonic()
                    or not self.dialog.allowed(ctx)):
                raise ValueError()
            self.dialog.validate_delivery(ctx)

        def delivered():
            check()
            self.dialog.finish(ctx, text, answer)
            self.optimizer.feedback(ctx, getattr(ctx, "feedback_kind", ""), elapsed)

        try:
            yield check, delivered
        finally:
            if self.dialog.windows.get(ctx.channel) is window:
                self.dialog.windows.pop(ctx.channel)

    async def command(self, req, sid):
        try:
            if (
                sid == "device"
                and (self.stations.config or self.stations.device)
                and req.headers.get("X-B1-Audio") != self.stations.device
            ):
                raise ValueError()
            if req.headers.get("X-B1-Interrupt") == "1":
                return web.json_response({"cancelled": await self.barge(sid, req)})
            begin = time.monotonic()
            ui={"_brief":sid!="device" and req.headers.get("X-B1-Brief")=="1"}
            if sid!="device":
                ui["_acoustic"]=req.headers.get("X-B1-Acoustic","")
            answer = await self.hear(
                sid,
                await req.read(),
                req.headers.get("X-B1-Voice", ""),
                slot=req.headers.get("X-B1-Slot", "0"),
                follow=req.headers.get("X-B1-Follow", ""), ui=ui,
                mic=req.headers.get("X-B1-Input", ""), turn=req.headers.get("X-B1-Turn", ""),
            )
            if answer and sid != "device" and req.headers.get("X-B1-Turn") and len(self.play_times) < 64:
                ticket = secrets.token_urlsafe(20)
                self.play_times[ticket] = (begin, sid, self.project, self.serial)
                ui["playTicket"] = ticket
            if not answer and sid != "device" and not ui:
                ui["retry"] = "Die Anfrage wurde nicht bestätigt oder schon gehört. Bitte die Freigabe prüfen oder neu formulieren."
            return web.json_response({"answer": answer,**ui})
        except commands.WithheldAnswer:
            return web.json_response({"answer": "", "retry": "Die Antwort konnte nicht sicher ausgegeben werden."})
        except dialog.MissingReference:
            return web.json_response({"answer": "", "retry": dialog.MissingReference.hint})
        except NoFinalAnswer:
            return web.json_response({"answer": "", "retry": "Keine vollständige Antwort erhalten. Bitte erneut fragen."})
        except commands.UnclearFollowUp:
            if sid == "device":
                return fail(403, "Rückfrage unklar.")
            return web.json_response({"answer":"", "retry":"Die kurze Rückfrage war nicht eindeutig. Bitte stelle die vollständige Frage erneut."})
        except ShortSpeech:
            if sid == "device":
                return fail(403, "Stimmprüfung nicht möglich.")
            return web.json_response({"answer": "", "retry": RETRY})
        except commands.SourceUnavailable as exc:
            return web.json_response({"answer": str(exc), "voiceRoute": "blocked"})
        except UNAVAILABLE:
            return fail(403, "Sprachbefehl nicht freigegeben oder Stimme nicht sicher erkannt.")

    async def wake(self, req, sid, op):
        """One wake state per source. Only trusted HTTP credentials can select the ALSA channel."""
        slot = req.headers.get("X-B1-Slot", "0")
        ctx = self.channel(sid, slot=slot)
        if (
            sid == "device"
            and (self.stations.config or self.stations.device)
            and req.headers.get("X-B1-Audio") != self.stations.device
        ):
            raise ValueError()
        pair = (sid, slot)
        now = time.monotonic()
        current = self.wakes.get(pair)
        if op == "acquire":
            if ctx.source == "browser" and "X-B1-Input" in req.headers:
                self.bind_input(ctx, req.headers["X-B1-Input"])
            key = secrets.token_hex(16).encode()
            if current:
                await self.worker("room-drop", current[0])
            ctx.check()
            serial = ctx.serial
            await self.worker("room-reset", key)
            try:
                ctx.check()
            except UNAVAILABLE:
                self.forget(key)
                raise
            self.wakes[pair] = (key, now + 90, self.sound.epoch)
            if sid == "device":
                self.stations.device_alive()
            interruptible = (sid != "device" and self.front.desk.partner.enabled and any(
                "duplex" in person.rights for person in self.vault.profiles(ctx.project)))
            return web.json_response({"ok": True, "verified": True, "serial": serial, "interruptible":interruptible,
                                      "replyToken": self.dialog.token(ctx.channel)})
        if op == "release":
            if self.persistent and self.inputs.get(ctx.channel, "") != req.headers.get("X-B1-Input", ""):
                raise ValueError()
            if current:
                self.wakes.pop(pair, None)
                await self.worker("room-drop", current[0])
            return web.json_response({"ok": True})
        if not current:
            raise ValueError()
        if req.headers.get("X-B1-Voice", self.serial) != self.serial:
            raise ValueError()
        if op == "cue":
            ticket = (await req.json())["cue"]

            def valid():
                return (self.state(sid) == "verified" and self.wakes.get(pair) == current
                        and current[1] > time.monotonic() and not self.dialog.token(ctx.channel))

            return web.json_response(await self.cues.claim(current[0], ticket, valid))
        raw = await req.read()
        if not 2560 <= len(raw) <= 25600 or len(raw) % 2560:
            raise ValueError()
        key, _, epoch = current
        generation = self.serial
        if sid == "device":
            self.stations.device_alive()
        if self.sound.muted():
            return web.json_response({"awake": False, "cut": self.interrupt(ctx.channel, raw)})
        follow = self.dialog.token(ctx.channel)
        if follow and acoustics.speaking(raw,self.selection.calibration.thresholds(ctx.channel)[0]):
            return web.json_response({"awake": True, "follow": follow})
        if epoch != self.sound.epoch:
            await self.worker("room-reset", key)
        if generation != self.serial or self.wakes.get(pair) != current:
            raise ValueError()
        mark = self.sound.epoch
        self.wakes[pair] = (key, now + 90, mark)
        result = await self.worker("room-wake", key + raw)
        tail = result.get("tail", 0)
        if type(tail) is not int or not 0 <= tail < len(raw) // 2560:
            raise ValueError()
        awake = bool(result["awake"] and mark == self.sound.epoch and self.state(sid) == "verified"
                     and self.wakes.get(pair, (None,))[0] == key)
        reply_token = self.dialog.token(ctx.channel)
        cue = self.cues.offer(key) if awake and not reply_token else {}
        if cue and sid!="device" and len(self.cue_times)<64:
            self.cue_times[cue["cue"]]=(time.monotonic(),sid,self.serial)
        return web.json_response(dict(awake=awake, listeningForReply=bool(follow and reply_token),
                                      replyToken=reply_token, tail=tail, **cue))

    def interrupt(self, channel, raw):
        track=self.sound.playing
        token = self.sound.interrupt(channel, raw)
        if token:
            self.dialog.playback(channel, 0.65)
            entry=self.dialog.windows.get(channel)
            if track and track.lead and entry and entry.duplex and self.dialog.token(channel):
                self.prefix=(time.monotonic()+12,channel,entry.speaker,entry.token,self.sound.epoch,b"".join(track.lead))
                track.lead.clear()
        return token

    def playback(self, channel, samples):
        self.prefix=None
        track = self.sound.begin(channel, samples)
        track.threshold=self.selection.calibration.thresholds(channel)[1]
        entry=self.dialog.windows.get(channel)
        if entry and entry.duplex and self.dialog.token(channel):
            track.lead=deque(maxlen=3)
        self.dialog.playback(channel, track.duration + 0.65)
        return track
