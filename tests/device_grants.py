"""Explicit synthetic device permissions for tests of already-authorized operations."""

import secrets
import time
from types import SimpleNamespace
import weakref

from app.browser_access import Browsers
from app.device_rights import KINDS


def allow(d, p, kind, row, *, session=None, voice=None, auto=False, adaptive=False, terminal=None):
    """Grant only the supplied browser session, profile ID, station digest or automation."""
    front, rights = d.front, d.rights
    if isinstance(front, SimpleNamespace):
        # The isolated desk fixture owns a temporary workspace but has no web front.
        if not getattr(front, "browsers", None):
            front.browsers = Browsers(d.files.root, front.login_key)
            weakref.finalize(d, front.browsers.db.close)
        if session is not None:
            if not hasattr(front, "session_valid"):
                front.session_valid = lambda s: s.get("expiry", float("inf")) > time.monotonic()
            session.setdefault("deviceBrowser", secrets.token_hex(32))

    actors = {}
    if session is not None:
        d.require_owner_session(p, session)
        actors["browser"] = session["deviceBrowser"]
    if voice is not None:
        actors["voice"] = voice
    if terminal is not None:
        actors["terminal"] = terminal
    if auto:
        actors["auto"] = p
    if adaptive:
        actors["adapt"] = p
    if (not actors or row.get("project", p) != p or not actors.keys() <= KINDS[kind][2]
            or not all(isinstance(value, str) and value for value in actors.values())):
        raise ValueError("Invalid synthetic device grant")

    scope, binding = rights.scope(p), rights.binding(p, kind, row)
    with rights.db:
        rights.db.executemany(
            """INSERT OR REPLACE INTO device_permissions
               (id, scope, binding, channel, subject, expires) VALUES(?,?,?,?,?,0)""",
            [(secrets.token_hex(16), scope, binding, channel, rights.key(channel, value))
             for channel, value in actors.items()],
        )
