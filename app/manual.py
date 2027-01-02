"""Manual project work in one authenticated browser request.

The stored Policy, SQL permissions, personal commands and background workers
never acquire a higher level. Only UI functions which opt into manual_limit
may use this selection. A confirmation must originate from the same grant.
"""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar

from . import device_admin


_selection = ContextVar("manual_project", default=None)


def selection(policy, project):
    """None for ordinary work, False for a revoked manual request, True for a live one."""
    selected = _selection.get()
    if not selected:
        return None
    task, desk, owner, session, grant = selected
    try:
        if asyncio.current_task() is not task or desk.policy is not policy or project != owner:
            return None
    except RuntimeError:  # no event loop in a worker thread
        return None
    return device_admin.current(desk, owner, session) is grant


def active(policy, project):
    return selection(policy, project) is True


def session(desk, project):
    """Pass the original, still verified operator to device-specific checks."""
    return _selection.get()[3] if active(desk.policy, project) else None


@contextmanager
def controls(desk, project, session, *, direct=True):
    grant = device_admin.current(desk, project, session) if direct else None
    selected = (asyncio.current_task(), desk, project, session, grant) if grant else None
    token = _selection.set(selected)
    try:
        yield grant
    finally:
        _selection.reset(token)


# Explicit user actions only. In particular starting a job, installing an
# automatic rule, setting up monitoring or authorizing voice never qualifies.
ACTIONS = frozenset("""
    inspect older find report download screen note unlink import write patch undo scan
    share unshare clearPast tool saveResult enable rescan disable github publish
    clearAlerts seen pauseTimer removeTimer unwatch pauseProgram deleteProgram
    design test run activate revert deletePlan modelPolicy modelRetest
""".split())
MODULES = {
    "inventory": """
        view history readPicture document scan photo picture removePicture catalog
        archive batch count create edit grant import in link move out reserve restore shop unlink
    """,
    "world": """
        view pulse pair station stationRevoke session correct design find finish forget image
        installed open portable remember repair restore retire simulate teach trial
    """,
    "life": "view compare feedback forget goal profile progress reschedule",
    "assistance": "view delete editStep finish inspect link moveStep projection shared skill step trial",
    "partner": """
        accept activate analyze apply build cad copyCad details diagnose diff dimensions
        discover erase forget inspect learn modelCatalog node notes offer previewModel
        remember remove restore retest retire simulation summary unlink vote
    """,
    "house": "position scene deleteScene deleteRule diagnose simulate twin play link",
    "nodes": """
        build commission disarm draft dropRoom flash forget limit move probe register resume
        rollback room set simulate status irLearn irDelete irSend
    """,
    "survey": "apply capture clear export pause report undo",
    "mission": "abort approve begin detail dry end erase fact forget forgetLesson impact learn quiet remove report show take undo",
    "initiative": "erase feedback goal remove test voiceStyle why",
    "location": "read refresh save edit delete route",
}
VERBS = {name: frozenset(values.split()) for name, values in MODULES.items()}


# New operation types must explicitly opt in. In particular the model/agent,
# timer, repeating-work, delegated execution and monitoring routes are absent.
OPERATIONS = frozenset("""
    card detail purge export host revert acceptCode office cad git move findFiles
    result history getFile loadSource part diagnose pr multiPR fill page fetch deliver
    light summary ics eml options events risks letters letter commitments slots reserve
    dismissLead importMail eraseLetter clearArchive archive resetCursor davScan
    davApply davBatch homeStatus eyePage eyeFrame eyeSee eyeFind eyeOpen eyeSample
    eyePad eyeSave eyeForget eyeRate eyeUndo flow interactive virtual designPart
    dayPlan meeting extract
""".split())


def direct(session, grant, data):
    if not grant or data.get("auto") or data.get("project", session["project"]) != session["project"]:
        return False
    action = data.get("action")
    if action == "confirm":
        # The client's confirmation contains no trusted description of the operation.
        approved = session.get("adminPreview")
        return bool(approved and approved[0] is session.get("deskPending") and approved[1] is grant
                    and len(approved) == 3 and approved[2])
    if action == "operate":
        kind = data.get("kind")
        if data.get("ai"):
            return False
        if kind == "suggest":
            return data.get("model") is False
        return kind in OPERATIONS
    if action == "house" and data.get("verb") == "learning":
        return data.get("value") == {"enabled": False}
    if action == "partner" and data.get("verb") == "analyze":
        value = data.get("value", {})
        return isinstance(value, dict) and not value.get("model")
    return action in ACTIONS or data.get("verb") in VERBS.get(action, ())
