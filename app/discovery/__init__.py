"""Local, project-scoped device directory. Discovering a device never authorizes control."""

import time


def active_projects(front):
    result = set()
    for sid, s in front.sessions.items():
        if (
            sid == "device"
            or not s.get("project")
            or s.get("expiry", float("inf")) <= time.monotonic()
        ):
            continue
        if "browser" in s and not front.session_valid(s):
            continue
        result.add(s["project"])
    hub = getattr(front, "speakers", None)
    if hub and getattr(hub, "project", None) and hub.valid():
        result.add(hub.project)
    return result
