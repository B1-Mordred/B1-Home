"""Small menu of server-built direct actions. No login code or desk API on the LAN."""
import secrets
import time

from ..nodes import catalog as c
from ..device_rights import KINDS

REMOTE = {"louder": "Lauter", "quieter": "Leiser", "mute": "Stumm", "wake": "Einschalten",
          "off": "Ausschalten", "hdmi": "HDMI", "plex": "Plex öffnen"}
OUTPUTS = {"led": "LED", "fan": "Lüfter", "signal": "Signal"}


def owner(d, digest):
    row = d.db.execute("""SELECT project,name FROM world_stations WHERE digest=?
                        AND profile IN ('full','compact') AND shared=0""", (digest,)).fetchone()
    if not row:
        raise ValueError()
    p, name = row
    if not d.world.displays.enabled or d.initiative.private(p) or (digest, name) not in d.rights.terminals(p):
        raise ValueError()
    owners = []
    for sid, s in d.front.sessions.items():
        if sid != "device" and s.get("project") == p and not s.get("private") and d.front.session_valid(s):
            owners.append(s)
    (session,) = owners
    d.require_owner_session(p, session)
    return p, name, session


def actions(kind, row):
    if kind == "wled":
        for level in sorted({min(x, row["maximum"]) for x in (20, 50, 100)}):
            yield f"Licht an · {level} %", {"op": "solid", "brightness": level}
        yield "Licht aus", "off"
    elif kind == "cinema":
        for cmd in row["actions"]:
            if cmd in REMOTE:
                yield REMOTE[cmd], cmd
    elif kind == "ha":
        for cmd, title in (("on", "Ein"), ("off", "Aus")):
            yield title + " · Bestätigung am B1", cmd
    elif kind == "vacuum":
        for key, title in (("start", "Start"), ("pause", "Pause"), ("home", "Zur Station")):
            yield title + " · Bestätigung am B1", {"action": key}
    elif kind == "nodes":
        for output in c.outputs(row["spec"]):
            level = 100 if output == "signal" else min(30, row["spec"]["maximum"])
            yield (f"{OUTPUTS[output]} · {level} % für 30 s · Bestätigung am B1",
                   {"output": output, "level": level, "duration": 30})


async def exchange(d, digest, data):
    c.fields(data, ("choice",))
    p, name, session = owner(d, digest)
    rights = d.rights
    actor = rights.key("terminal", digest)
    generation = session.get("dialogGeneration")
    def station():
        client = d.world.displays.clients.get(digest, {})
        if client.get("shared"):
            raise ValueError()
        return (client.get("identity"), client.get("sharing_revision", 0))
    identity = station()

    def verify():
        project, label, active = owner(d, digest)
        if (station() != identity or project != p or label != name or active is not session
                or active.get("dialogGeneration") != generation):
            raise ValueError()

    # Build menu again on every click, including the grant serial in the opaque choice.
    rows, warning = await rights.inventory(p, session)
    verify()
    menu = {}
    for kind, row in rows:
        if "terminal" not in KINDS[kind][2]:
            continue
        try:
            permit = rights.permit(p, kind, row, "terminal", actor, verify)
            if kind == "cinema":
                permit.check(row, 3)
        except ValueError:
            continue
        label = " · ".join(filter(None, (row.get("name"), row.get("room"), row.get("device") or row["id"])))
        for title, cmd in actions(kind, row):
            key = rights.key("choice", p, actor, identity, permit.key, permit.serial, label, cmd)
            menu[key] = (label + " · " + title, permit, row, cmd)
    if "choice" not in data:
        return {"options": [{"choice": k, "label": v[0]} for k, v in menu.items()], "warning": warning}
    _, permit, row, cmd = menu[data["choice"]]
    permit.check(row)
    actor_session = {"project": p, "private": False}
    if permit.kind == "wled":
        if cmd == "off":
            return await d.wled.stop(p, row["device"])
        return await d.wled.request(p, actor_session, {"verb": "command",
            "value": {"device": row["device"], "command": cmd}}, permit=permit)
    if permit.kind == "cinema":
        access = d.cinema.access(session)
        access.scope()
        await d.cinema._rpc(access, "device", target=row["id"], binding=row["binding"], command=cmd)
        permit.check(row, 3)
        return {"text": "Befehl gesendet."}
    if permit.kind not in {"vacuum", "nodes", "ha"}:
        raise ValueError()
    if pending(d, p, session):
        return {"text": "Am B1 wartet bereits eine Anfrage auf Bestätigung."}
    if permit.kind == "ha":
        result = await d.ops.request(p, actor_session, {"kind": "light", "entity": row["id"], "state": cmd},
                                     permit=permit)
    elif permit.kind == "vacuum":
        result = await d.vacuum.request(p, actor_session, {"verb": "command",
            "value": {"device": row["device"], "command": cmd}}, permit=permit)
    else:
        result = await d.nodes.request(p, actor_session, {"verb": "set",
            "value": {"device": row["device"], **cmd}}, permit=permit)
    permit.check(row)
    if pending(d, p, session):
        raise ValueError()
    # Store only in the currently signed-in owner's session. Never send a token to the terminal.
    session["stationRequest"] = (p, time.monotonic() + 60, actor_session, name, result, secrets.token_hex(16))
    return {"text": "Binnen einer Minute am B1 unter Arbeit → Geräte prüfen und bestätigen."}


def pending(d, p, session):
    item = session and session.get("stationRequest")
    if item:
        if item[0] == p and time.monotonic() < item[1] and not session.get("private"):
            return {"preview": item[3] + "\n" + item[4]["preview"], "id": item[5]}
        session.pop("stationRequest", None)
    return None


async def decide(d, p, s, data):
    d.require_owner_session(p, s)
    request = pending(d, p, s)
    if not request or data["id"] != request["id"]:
        raise ValueError()
    _, _, draft, _, result, _ = s.pop("stationRequest")
    if data["accept"] is False:
        return {"text": "Terminalanfrage abgelehnt."}
    if data["accept"] is not True:
        raise ValueError()
    return await d.confirm(p, draft, {"token": result["token"], "code": data["code"]})
