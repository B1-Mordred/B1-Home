"""Fixed installations store a device digest and capabilities, never a user or a view."""
import secrets

from ..nodes import catalog as c

PROFILES = {"full": "Vollterminal", "compact": "Kompakt", "display": "Nur Anzeige"}
CLIENTS = {"web", "windows", "linux", "android", "esp32"}
BUILD = 1


def registration(w, p, a):
    profile = a.get("profile", "full")
    fixed = c.flag(a.get("fixed", False))
    if (not isinstance(profile, str) or profile not in PROFILES or profile != "full" and a["camera"]
            or profile == "display" and a["talk"]):
        raise ValueError()
    if fixed:
        w.require(p, 4, "terminals")
    return (" · " + PROFILES[profile] +
            (" · Festgerät bis Widerruf. Automatisch bei aktiver B1-Sitzung im gleichen Projekt verbinden. "
             "Minuten begrenzen private Übergaben. Raumdaten gesondert freigeben." if fixed else ""))


def remember(w, digest, r):
    with w.db:
        w.db.execute("""INSERT INTO world_stations
            (digest,project,name,room,profile,talk,camera,minutes,epoch)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (digest, r["p"], r["name"], r["room"], r.get("profile", "full"),
             r["talk"], r["camera"], r["minutes"], r["epoch"]))


def inventory(w, p):
    return [dict(name=name, room=room, profile=profile, stale=epoch != w.epoch(p))
            for name, room, profile, epoch in w.db.execute(
                "SELECT name,room,profile,epoch FROM world_stations WHERE project=? ORDER BY name", (p,))]


def resume(displays, digest, now):
    w = displays.w
    row = w.db.execute("""SELECT project,name,room,profile,talk,camera,minutes,epoch,shared
        FROM world_stations WHERE digest=?""", (digest,)).fetchone()
    if not row:
        raise KeyError("Terminal")
    p, name, room, profile, talk, camera, minutes, epoch, shared = row
    if w.epoch(p) != epoch or w.level(p, "terminals") < 4:
        return None
    owners = [s for sid, s in w.d.front.sessions.items() if sid != "device" and w.valid(p, s)]
    if (len(owners) != 1 or talk and w.level(p, "speakers") < 3
            or camera and w.level(p, "vision", "cameras") < 3):
        return None
    # Fresh identity, only the restrictive sharing flag survives a new session.
    r = dict(p=p, s=owners[0], name=name, room=room, profile=profile, talk=bool(talk),
             camera=bool(camera), minutes=minutes, epoch=epoch, fixed=True, shared=bool(shared),
             identity=secrets.token_hex(16), expires=float("inf"), last=now, next=0)
    displays.clients[digest] = r
    return r


def pulse(r, data):
    c.fields(data, ("client", "build", "audio", "restart"))
    client = data.get("client", "web")
    audio = data.get("audio", "off")
    if not isinstance(client, str) or client not in CLIENTS or audio not in ("off", "ready", "blocked", "busy"):
        raise ValueError()
    restart = c.flag(data.get("restart", False))
    r.update(client=client, build=c.integer(data.get("build", 0), 0, 99999), audio=audio)
    return restart
