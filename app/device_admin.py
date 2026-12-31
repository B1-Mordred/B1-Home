"""Manual controls in the tab that supplied the B1 code or a personal PIN.

Cookie resumption, terminals, chat and automatic tasks have no tab proof.
The B1 code authorizes the current local session without a speaker profile.
Personal PINs remain short-lived and depend on a verified level-four profile.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hmac
import secrets
import time

from . import storage

ROUTES = {"/api/status", "/api/desk", "/api/cinema", "/api/rooms"}
ACTIONS = {"shelly", "tuya", "equipment", "wled", "nodes", "vacuum", "house",
           "discovery", "adapter"}


def settings_preview(pending):
    if not pending:
        return False
    action, payload = pending[3:5]
    return (action in {"modelPolicy", "location"} or action == "operate" and "hoursOwner" in payload
            or action == "initiative" and payload.get("op") == "voiceStyle")


def device_preview(pending):
    if not pending:
        return False
    action, payload = pending[3:5]
    if action == "world":
        return payload.get("op") in {"pair", "station"}
    if action == "operate":
        return payload.get("kind") in {"light", "homeStatus"}
    return action in ACTIONS


_request = ContextVar("device_admin", default=None)


@dataclass(frozen=True, kw_only=True)
class Grant:
    binding: tuple
    setup: tuple
    proof: str = field(default_factory=lambda: secrets.token_hex(32), repr=False)
    serial: str = field(default_factory=lambda: secrets.token_hex(16))

    def verify(self, desk, project, session):
        if (session.get("deviceAdmin") is not self or session.get("deviceGrant") is not self.setup
                or self.setup[0] != project
                or time.monotonic() >= self.setup[2]):
            raise ValueError()


@dataclass(frozen=True, kw_only=True)
class Admin(Grant):
    subject: str
    revision: str

    def verify(self, desk, project, session):
        super().verify(desk, project, session)
        codes = desk.front.speakers.codes
        if (codes.binding(project, session, devices=True) != self.binding
                or codes.device_revision(project, self.subject) != self.revision):
            raise ValueError()


def system_binding(desk, project, session):
    desk.require_owner_session(project, session)
    if ("voice" in session or not session.get("deviceBrowser")
            or desk.policy.stopped or desk.initiative.private(project)):
        raise ValueError()
    # agent_id belongs to the conversation and rotates at memory boundaries.
    # The session itself must still be the original entry in front.sessions.
    return project, desk.policy.view(project)["epoch"], id(session), session["deviceBrowser"]


class SystemAdmin(Grant):
    def verify(self, desk, project, session):
        super().verify(desk, project, session)
        if self.binding != system_binding(desk, project, session):
            raise ValueError()


def matches(grant, proof):
    return bool(grant and proof and proof.isascii() and hmac.compare_digest(grant.proof, proof))


def end(session, *, proof=None):
    if proof is not None and not matches(session.get("deviceAdmin"), proof):
        return
    grant = session.pop("deviceAdmin", None)
    if grant is not None:
        if session.get("deviceGrant") is grant.setup:
            session.pop("deviceGrant", None)
        if session.get("mediaGrant") and session["mediaGrant"][-1] is grant:
            for name in ("mediaGrant", "mediaProfiles", "mediaCatalogs"):
                session.pop(name, None)
        preview = session.pop("adminPreview", None)
        if preview and session.get("deskPending") is preview[0]:
            session.pop("deskPending", None)


def install(desk, session, grant):
    end(session)
    desk.discard_device_preview(session)
    session.update(deviceAdmin=grant, deviceGrant=grant.setup)
    return dict(proof=grant.proof, seconds=max(0, int(grant.setup[2]-time.monotonic())),
                project=grant.setup[0], system=isinstance(grant, SystemAdmin))


def begin(codes, project, session, ident, binding, until):
    grant = Admin(subject=ident, binding=binding, revision=codes.device_revision(project, ident),
                  setup=(project, binding[1], until))
    return install(codes.h.front.desk, session, grant)


def begin_system(desk, session):
    """Direct code login, fresh confirmation, or a switch by that same tab."""
    project = session["project"]
    binding = system_binding(desk, project, session)
    session.pop("personalAttempt", None)
    return install(desk, session, SystemAdmin(binding=binding, setup=(*binding[:2], session["expiry"])))


def new_dialog(desk, session, previous):
    """Same tab, session cookie and project. Never extend the original login."""
    project = session["project"]
    binding = system_binding(desk, project, session)
    if binding[:2] != previous.binding[:2] or binding[3] != previous.binding[3]:
        raise ValueError()
    install(desk, session, SystemAdmin(binding=binding, proof=previous.proof, setup=previous.setup))


def system(desk, project, session):
    return isinstance(current(desk, project, session), SystemAdmin)


@contextmanager
def select(session, proof):
    """An old tab must never use a newer identity from the same browser."""
    grant = session.get("deviceAdmin")
    selected = matches(grant, proof)
    # A spawned task inherits a ContextVar. Close selection for it too once the
    # handler returns. Only an explicit, revalidated operation permit may last.
    scope = [grant if selected else None]
    token = _request.set(scope)
    try:
        yield
    finally:
        scope[0] = None
        _request.reset(token)


def current(desk, project, session):
    scope = _request.get()
    grant = scope and scope[0]
    if not grant or not session or session.get("deviceAdmin") is not grant:
        return None
    try:
        grant.verify(desk, project, session)
    except (ValueError, KeyError, TypeError, *storage.ERRORS):
        return None
    return grant


def status(desk, project, session):
    if (not session or not session.get("deviceBrowser") or desk.front.remote
            or session.get("private") or desk.initiative.private(project) or desk.policy.stopped):
        return None
    grant = current(desk, project, session)
    codes = getattr(getattr(desk.front, "speakers", None), "codes", None)
    try:
        configured = bool(isinstance(grant, Admin) or not grant and codes and codes.configured(project))
    except storage.ERRORS:
        configured = False
    return dict(active=bool(grant), system=isinstance(grant, SystemAdmin), project=project, configured=configured,
                seconds=max(0, int(grant.setup[2]-time.monotonic())) if grant else 0)
