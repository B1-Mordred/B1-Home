"""Fixed installations store a device digest and capabilities, never a user or a view."""
import secrets

from .. import authority, storage
from ..nodes import catalog as c
from ..speakers import inputs

PROFILES = {"full": "Vollterminal", "compact": "Kompakt", "display": "Nur Anzeige"}
CLIENTS = {"web", "windows", "linux", "android", "esp32"}
BUILD = 1
SETTINGS = ("displayName", "room", "profile", "minutes", "talk", "camera", "shared")


def migrate(db):
    """Keep the original station IDs, bindings and capabilities on existing installs."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(world_stations)")}
    with db:
        if "display_name" not in columns:
            db.execute("ALTER TABLE world_stations ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
        if "settings_revision" not in columns:
            db.execute("ALTER TABLE world_stations ADD COLUMN settings_revision INTEGER NOT NULL DEFAULT 0")


def release_source(w, p, name, *, revoking=False):
    """The input selector is name-based. A replacement needs a fresh choice."""
    hub = getattr(w.d.front, "speakers", None)
    source = "term/" + name
    if hasattr(hub, "terminal_revision"):
        hub.terminal_revision[p] = secrets.token_hex(16)
    if getattr(hub, "project", None) == p:
        hub.sources.discard(source)
        optimizer = getattr(hub, "optimizer", None)
        if optimizer and optimizer.room and optimizer.room.get("source") == source:
            optimizer.room = None
    db = getattr(getattr(hub, "vault", None), "db", None)
    if db is not None:
        try:
            saved = inputs.load(db, p)
            if source in saved:
                saved.remove(source)
                with db:
                    # A mixed input selection was never consent to a saved browser login.
                    if saved == ["browser"]:
                        inputs.forget_browser(db, p)
                    inputs.save(db, p, saved)
        except (ValueError, TypeError, *storage.ERRORS) as exc:
            # Always allow unpairing. New pairings must clear any stale selection first.
            if not revoking:
                raise authority.Denied("Gespeicherte Spracheingänge prüfen.") from exc


def can_configure(w, p, s):
    """Only for setup previews, code-confirmed registration and station settings."""
    return w.enabled and w.d.device_setup_eligible(p, s)


def registration(w, p, a, *, setup=False):
    profile = a.get("profile", "full")
    fixed = c.flag(a.get("fixed", False))
    if (not isinstance(profile, str) or profile not in PROFILES or profile != "full" and a["camera"]
            or profile == "display" and a["talk"]):
        raise ValueError()
    if fixed and not setup:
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


def configurations(w, p):
    """Read settings by registration, never by a user-visible name."""
    rows = w.db.execute("""SELECT digest,name,display_name,room,profile,minutes,talk,camera,shared,
        epoch,settings_revision FROM world_stations WHERE project=? ORDER BY name""", (p,))
    epoch = w.epoch(p)
    for digest, name, label, room, profile, minutes, talk, camera, shared, saved, version in rows:
        settings = dict(name=name, displayName=label, room=room, profile=profile, minutes=minutes,
                        talk=bool(talk), camera=bool(camera), shared=bool(shared))
        revision = w.d.rights.key("station-settings", p, digest, saved, version, settings)
        yield digest, dict(settings, revision=revision, fixed=True, stale=saved != epoch)


def personal_input(w, p, s, r):
    # A selected private speech endpoint is not a workspace, camera or media grant.
    from ..speakers.personal import private_station
    return (private_station(r) and w.level(p, "terminals") >= 2
            and w.d.policy.limit(p, "speakers") == 4 and can_configure(w, p, s))


def reasons(w, p, s, row):
    reason = device = voice = ""
    if row["stale"]:
        reason = device = voice = "Projektrechte geändert. Kopplung widerrufen und erneut koppeln."
    elif not row["fixed"]:
        reason = device = "Dafür ist ein Festgerät erforderlich."
    elif w.level(p, "terminals") < 4 and not can_configure(w, p, s):
        reason = "Arbeitsplatz, Gedächtnis und Terminals benötigen Stufe 4."
    if not device:
        if row["shared"]:
            device = "Gemeinsam genutzte Terminals dürfen keine Geräte bedienen."
        elif row["profile"] == "display":
            device = "Gerätebedienung erfordert ein Voll- oder Kompaktterminal."
        elif not w.d.manual_setup_eligible(p, s):
            device = "Zusätzliche Gerätefreigaben für Terminals benötigen Systemzugang oder die lokale Einrichtung auf Projektstufe 4."
    if not voice:
        if row["profile"] == "display":
            voice = "Das Anzeigeprofil unterstützt keine Sprache."
        elif not row["talk"]:
            voice = "Die Stimmabfrage ist für dieses Terminal ausgeschaltet."
        elif w.level(p, "terminals", "speakers") < 3 and not personal_input(w, p, s, row):
            voice = "Sprache und Terminals benötigen mindestens Stufe 3."
        elif not row["online"]:
            voice = "Für den Spracheingang zuerst das Terminal verbinden."
        elif row["audio"] == "blocked":
            voice = "Mikrofon am Terminal freigeben."
        else:
            hub = getattr(w.d.front, "speakers", None)
            if (getattr(hub, "project", None) != p or "term/" + row["name"] not in hub.sources
                    or not hub.valid() or hub.enrollment):
                voice = "Eingang unter Stimmen für diese Anmeldung aktivieren."
    row.update(editable=not reason, reason=reason, deviceReason=device, voiceReason=voice)


def panel(w, p, s):
    """Owner-only details. Legacy consumers and the LAN keep their lean views."""
    live = dict(w.displays.entries(p))
    result = dict(terminals=list(live.values()), registered=inventory(w, p), stations=[],
                  terminalLevel=w.level(p, "terminals"),
                  pairingRequests=list(w.displays.requests), gateway=w.displays.enabled)
    if "voice" in s or s is w.d.front.sessions.get("device"):
        return result
    for digest, settings in configurations(w, p):
        state = live.get(digest, {})
        row = dict(settings, key=w.d.rights.key("terminal", digest), project=p, remaining=0,
                   personalOnly=bool(state and w.displays.clients[digest].get("personal_only")),
                   online=bool(w.displays.enabled and state.get("online")))
        for field, default in (("active", False), ("feed", False), ("client", ""), ("build", 0), ("audio", "off")):
            row[field] = state.get(field, default) if row["online"] else default
        reasons(w, p, s, row)
        result["stations"].append(row)
    for digest, state in live.items():
        if not state["fixed"]:
            row = dict(state, key=w.d.rights.key("terminal", digest), project=p, stale=False, revision="",
                       minutes=w.displays.clients[digest]["minutes"], displayName="")
            reasons(w, p, s, row)
            result["stations"].append(row)
    return result


def selected(w, p, s, key, *, temporary=False):
    if "voice" in s or not callable(getattr(w.d.front, "session_valid", None)):
        raise ValueError()
    w.d.require_owner_session(p, s)
    c.token(key, 64)
    w.displays.prune()
    for digest, settings in configurations(w, p):
        if secrets.compare_digest(w.d.rights.key("terminal", digest), key):
            return digest, settings
    if temporary:
        for digest, client in w.displays.clients.items():
            if (client["p"] == p and not client.get("fixed")
                    and secrets.compare_digest(w.d.rights.key("terminal", digest), key)):
                return digest, client
    raise authority.Denied("Terminal nicht mehr verfügbar. Bitte erneut auswählen.")


def preview(w, p, s, a):
    c.fields(a, ("key", "revision", *SETTINGS))
    digest, old = selected(w, p, s, a["key"])
    if old["stale"] or old["revision"] != a["revision"]:
        raise authority.Denied("Kopplung oder Einstellungen geändert. Bitte Terminal neu auswählen.")
    setup = can_configure(w, p, s)
    if not setup and w.level(p, "terminals") < 4:
        raise authority.Denied("Festgeräte benötigen Stufe 4 für Arbeitsplatz, Gedächtnis und Terminals.")
    label = "" if a["displayName"] == "" else c.label(a["displayName"])
    room = c.label(a["room"])
    minutes = c.integer(a["minutes"], 2, 60)
    talk, camera, shared = (c.flag(a[field]) for field in ("talk", "camera", "shared"))
    profile = a["profile"]
    registration(w, p, dict(profile=profile, fixed=True, talk=talk, camera=camera), setup=setup)
    if not setup and talk and w.level(p, "speakers") < 3:
        raise authority.Denied("Stimmabfrage benötigt Sprachbefehle ab Stufe 3.")
    if not setup and camera and w.level(p, "vision", "cameras") < 3:
        raise authority.Denied("Bildvergleich benötigt Bildauswertung und Kameras ab Stufe 3.")
    if not setup and shared != old["shared"] and w.level(p, "partner") < 3:
        raise authority.Denied("Änderungen der gemeinsamen Nutzung benötigen Partner ab Stufe 3.")
    if all(a[k] == old[k] for k in SETTINGS):
        raise authority.Denied("Die Einstellungen sind bereits gespeichert.")
    detail = (
        f"Terminal-ID {old['name']} · {label or old['name']} · {room}\n"
        f"{PROFILES[profile]} · {minutes} Minuten je Übergabe · "
        + ("gemeinsam genutzt" if shared else "Einzelnutzung")
        + f"\nStimmabfrage {'an' if talk else 'aus'} · Bildvergleich {'an' if camera else 'aus'}\n"
        "Aktive Übergaben und Raumansichten enden. Das Festgerät verbindet sich neu. "
        "Persönliche Rechte und Gerätefreigaben bleiben getrennt gespeichert."
    )
    if setup:
        detail += "\nDiese Einrichtung ändert keine Werkzeugstufen. Die Nutzung wird separat geprüft."
    if old["shared"] and not shared or old["profile"] == "display" and profile != "display":
        detail += "\nBestehende Gerätefreigaben können wieder wirksam werden."
    return dict(detail=detail, digest=digest, name=old["name"], previous=old)


def apply(w, p, a, proof):
    # World.commit has just revalidated the complete proof and the local login code.
    changed = w.db.execute("""UPDATE world_stations SET display_name=?,room=?,profile=?,minutes=?,
        talk=?,camera=?,shared=?,settings_revision=settings_revision+1
        WHERE project=? AND digest=? AND name=? AND epoch=?""",
        (*[a[k] for k in SETTINGS], p, proof["digest"], proof["name"], w.epoch(p)))
    if changed.rowcount != 1:
        raise ValueError()
    if any(proof["previous"][k] != a[k] for k in ("room", "profile", "talk", "shared")):
        release_source(w, p, proof["name"])
    w.displays.drop(p, proof["name"])


def revoke(w, p, s, a):
    c.fields(a, ("key",))
    _, row = selected(w, p, s, a["key"], temporary=True)
    if not row["name"]:
        raise ValueError()
    return w.halt(p, "disconnect", row["name"])


def resume(displays, digest, now):
    w = displays.w
    row = w.db.execute("""SELECT project,name,room,profile,talk,camera,minutes,epoch,shared
        FROM world_stations WHERE digest=?""", (digest,)).fetchone()
    if not row:
        raise KeyError("Terminal")
    p, name, room, profile, talk, camera, minutes, epoch, shared = row
    if w.epoch(p) != epoch:
        return None
    owners = [s for sid, s in w.d.front.sessions.items() if sid != "device" and w.valid(p, s)]
    if len(owners) != 1:
        return None
    # Fresh identity, only the restrictive sharing flag survives a new session.
    r = dict(p=p, s=owners[0], name=name, room=room, profile=profile, talk=bool(talk),
             camera=bool(camera), minutes=minutes, epoch=epoch, fixed=True, shared=bool(shared),
             identity=secrets.token_hex(16), expires=float("inf"), last=now, next=0)
    if (w.level(p, "terminals") < 4 or talk and w.level(p, "speakers") < 3
            or camera and w.level(p, "vision", "cameras") < 3):
        if not personal_input(w, p, owners[0], r):
            return None
        r.update(personal_only=True, camera=False)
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
