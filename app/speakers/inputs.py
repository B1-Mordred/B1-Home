"""Owner-approved Web permissions. Device IDs are origin-scoped browser hints, not credentials."""
import re
import time

STAMP = re.compile("[0-9a-f]{64}")
TABLE = """CREATE TABLE IF NOT EXISTS browser_mics(
    project TEXT, browser TEXT, slot TEXT, stamp TEXT, expires INTEGER,
    PRIMARY KEY(project,browser,slot))"""


def load(hub, sid, project):
    session = hub.front.sessions[sid]
    if "browser" not in session:
        return session.get("micGrants", {}).get(project, {})
    return dict(hub.vault.db.execute("""SELECT slot,stamp FROM browser_mics
        WHERE project=? AND browser=? AND expires>?""", (project, session["browser"], time.time())))


def save(hub, sid, project, mapping):
    if (not isinstance(mapping, dict) or set(mapping) - {"0", "1", "2", "3"}
            or any(not isinstance(s, str) or not STAMP.fullmatch(s) for s in mapping.values())
            or len(set(mapping.values())) != len(mapping)):
        raise ValueError()
    session = hub.front.sessions[sid]
    if "browser" not in session:
        session.setdefault("micGrants", {})[project] = dict(mapping)
    else:
        db = hub.vault.db
        with db:
            db.execute("DELETE FROM browser_mics WHERE (project=? AND browser=?) OR expires<=?",
                       (project, session["browser"], time.time()))
            db.executemany("INSERT INTO browser_mics VALUES(?,?,?,?,?)",
                           [(project, session["browser"], k, v, int(time.time())+30*86400)
                            for k, v in mapping.items()])
    if hub.owner == sid and hub.project == project:
        hub.dialog.reset()
        hub.inputs.clear()
        hub.delivery.clear()
        hub.sound.epoch += 1
