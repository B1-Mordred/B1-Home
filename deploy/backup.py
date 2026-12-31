"""Local encrypted snapshots. The master key must be backed up separately."""
from contextlib import closing
from pathlib import Path
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from app import authority, storage
from app.nodes.catalog import digest

root = Path("/local")
dest = root / "backups"
files = ("notes.sqlite", "memory.sqlite")
settings = Path("/envfile")


def raw(folder):
    for p in folder.iterdir():
        if p.is_file() and not p.is_symlink():
            yield p.name, p.read_bytes()


def snapshot():
    name = str(time.time_ns())
    backup = dest / (".partial-" + name)
    backup.mkdir(mode=0o700)
    for file in files:
        db = root / "state" / file
        if db.exists():
            storage.export(db, backup / file)
    with closing(storage.sealed(backup / "secrets.sqlite", storage.MASTER)) as db, db:
        db.execute("CREATE TABLE secrets(name TEXT PRIMARY KEY, body BLOB)")
        db.executemany("INSERT INTO secrets VALUES(?,?)", raw(root / "keys"))
        db.execute("INSERT INTO secrets VALUES('@env',?)", (settings.read_bytes(),))
    backup.rename(dest / name)
    print("Sicherung", name, flush=True)


def policies(db):
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    stopped = "emergency" in tables and db.execute("SELECT 1 FROM emergency").fetchone() is not None
    limits = {}
    if "authority" in tables:
        for project, level, raw_tools, epoch in db.execute("SELECT project,level,tools,epoch FROM authority"):
            tools = json.loads(raw_tools)
            if not isinstance(tools, dict) or type(epoch) is not int or epoch < 0:
                raise ValueError("Projektgrenzen prüfen")
            limits[project] = (authority.level(level), {k: authority.level(v) for k, v in tools.items()}, epoch)
    return stopped, limits


def current_lights(restored, previous, tables):
    """Keep live bindings and prevent discovery from reviving a forgotten light."""
    restored.execute("""CREATE TABLE IF NOT EXISTS wled_lights(
        project TEXT NOT NULL, device TEXT PRIMARY KEY, mac TEXT UNIQUE NOT NULL, body TEXT NOT NULL)""")
    restored.execute("CREATE TABLE IF NOT EXISTS wled_excluded(mac_hash TEXT PRIMARY KEY)")
    old = {r[0] for r in restored.execute("SELECT mac FROM wled_lights")}
    restored.execute("DELETE FROM wled_lights")
    if "wled_lights" in tables:
        restored.executemany("INSERT INTO wled_lights(project,device,mac,body) VALUES(?,?,?,?)",
                             previous.execute("SELECT project,device,mac,body FROM wled_lights"))
    if "wled_excluded" in tables:
        restored.execute("DELETE FROM wled_excluded")
        restored.executemany("INSERT INTO wled_excluded VALUES(?)",
                             previous.execute("SELECT mac_hash FROM wled_excluded"))
    # Older databases have no exclusion table. Explicit pairing can lift a block later.
    live = {r[0] for r in restored.execute("SELECT mac FROM wled_lights")}
    restored.executemany("INSERT OR IGNORE INTO wled_excluded VALUES(?)",
                         ((digest(mac),) for mac in old - live))


def current_devices(restored, previous=None):
    """Old pairings cannot authorize a device or cancel a pending revocation."""
    tables = set() if previous is None else {
        r[0] for r in previous.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    current_lights(restored, previous, tables)
    binding = ("project,device,body", "project TEXT,device TEXT PRIMARY KEY,body TEXT")
    layouts = {
        "node_devices": binding,
        "vacuums": binding,
        # Source consent and the decryption key belong to the current gateway.
        # An older copy must not restore a revoked key or re-enable a nightly job.
        "cinema_catalogs": (
            "project,source,binding,secret,night,attempted,started",
            "project TEXT,source TEXT,binding TEXT,secret TEXT,night INTEGER,"
            "attempted TEXT,started INTEGER,PRIMARY KEY(project,source)",
        ),
        "node_revoke": ("device,binding", "device TEXT PRIMARY KEY,binding TEXT"),
        "node_releases": ("project,device,version,body,tested",
                          "project TEXT,device TEXT,version TEXT PRIMARY KEY,body TEXT,tested INTEGER"),
    }
    for name, (cols, fields) in layouts.items():
        restored.execute(f"CREATE TABLE IF NOT EXISTS {name}({fields})")
        restored.execute(f"DELETE FROM {name}")
        if name in tables:
            args = ",".join("?" for _ in cols.split(","))
            restored.executemany(f"INSERT INTO {name}({cols}) VALUES({args})",
                                 previous.execute(f"SELECT {cols} FROM {name}"))
    restored.execute("""UPDATE node_devices SET body=json_set(body,'$.state','Pausiert','$.rule',NULL,
        '$.cap',min(coalesce(json_extract(body,'$.cap'),0),2),'$.target','','$.note','Wiederherstellung · Freigabe prüfen')""")
    restored.execute("""UPDATE vacuums SET body=json_set(body,'$.cap',min(coalesce(json_extract(body,'$.cap'),0),2))""")


def preserve_limits(restored, current):
    """Apply the stricter ceiling in each project. A restore cannot revoke an emergency stop."""
    was_stopped, live = False, {}
    if current.is_symlink():
        raise ValueError("Ungültiges Datenbankziel")
    if current.exists():
        if not current.is_file() or current.stat().st_nlink != 1 or not current.stat().st_size:
            raise ValueError("Aktuellen Datenstand prüfen")
        connect = sqlite3.connect(current) if storage.plain(current) else storage.sealed(current, storage.MASTER)
        with closing(connect) as previous:
            was_stopped, live = policies(previous)
            current_devices(restored, previous)
    else:
        current_devices(restored)
    stopped, old = policies(restored)
    # CREATE statements are issued separately to stay in the restore transaction.
    for definition in authority.TABLES.split(";"):
        if definition.strip():
            restored.execute(definition)
    if was_stopped or stopped:
        restored.execute("INSERT OR IGNORE INTO emergency(slot) VALUES(1)")
    default = (2, {}, 0)
    for project in old.keys() | live.keys():
        a, old_tools, first = old.get(project, default)
        b, current_tools, second = live.get(project, default)
        tools = {name: min(2, old_tools.get(name, 2), current_tools.get(name, 2))
                 for name in old_tools.keys() | current_tools.keys()}
        restored.execute("INSERT OR REPLACE INTO authority(project,level,tools,epoch) VALUES(?,?,?,?)",
                         (project, min(2, a, b), json.dumps(tools, sort_keys=True), max(first, second) + 1))


def credentials(name):
    if not re.fullmatch("[0-9]+",name):
        raise SystemExit("Unbekannte Sicherung")
    source = dest / name
    if source.is_symlink() or not source.is_dir() or any((source / file).is_symlink()
            for file in ("secrets.sqlite", "settings", "keys", *files)):
        raise ValueError("Ungültige Sicherung")
    if (source / "secrets.sqlite").is_file():
        with closing(storage.sealed(source / "secrets.sqlite", storage.MASTER)) as db:
            data = dict(db.execute("SELECT name, body FROM secrets"))
    else:
        data = dict(raw(source / "keys"))
        if (source / "settings").exists():
            data["@env"] = (source / "settings").read_bytes()
    env = data.pop("@env",None)
    if "login" not in data or any(not re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]*", k) for k in data):
        raise ValueError()
    return env, data


def recover_settings(name):
    """Explicit, private extraction only. No replacement of live credentials."""
    env, data = credentials(name)
    final = dest / ("recovery-" + name)
    if os.path.lexists(final):
        raise ValueError("Bergungsordner ist bereits vorhanden")
    with tempfile.TemporaryDirectory(dir=dest, prefix=".recover-") as work:
        stage = Path(work) / "data"
        keys = stage / "keys"
        stage.mkdir(mode=0o700)
        keys.mkdir(mode=0o700)
        for key, body in data.items():
            (keys / key).write_bytes(body)
            (keys / key).chmod(0o600)
        if env is not None:
            (stage / "settings").write_bytes(env)
            (stage / "settings").chmod(0o600)
        stage.rename(final)
    print("Inaktiver privater Bergungsordner", final.name)


def restore(name):
    credentials(name)  # Check the snapshot without activating old access data.
    source = dest / name
    state = root / "state"
    for file in files:
        if (source / file).is_file():
            storage.export(source / file, state / (file + ".restore"))
    # A historical snapshot is not a fresh grant for unattended effects.
    recovered=state/"memory.sqlite.restore"
    if (source/"memory.sqlite").is_file():
        with closing(storage.sealed(recovered, storage.MASTER)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in ("timers","monitors"):
                if name in tables:
                    db.execute(f"UPDATE {name} SET enabled=0")
            if "partner_skills" in tables:
                db.execute("UPDATE partner_skills SET status='Geprüft',epoch=-1 WHERE status='Aktiv'")
            for table in ("partner_signals", "partner_links", "inventory_grants", "inventory_plans", "inventory_public", "shared", "shelves", "docs"):
                if table in tables:
                    db.execute(f"DELETE FROM {table}")
            if "mandates" in tables:
                db.execute("UPDATE mandates SET state='Pausiert',rev=rev+1,last='Wiederherstellung' WHERE state NOT IN ('Abgebrochen','Erledigt','Übernommen','Abgelaufen')")
            if "mandate_runs" in tables:
                db.execute("UPDATE mandate_runs SET files='[]'")
            if "initiative" in tables:
                db.execute("UPDATE initiative SET active=0")
            for name in ("tickets","delegations","morning","work_hours","risk_marks","plan_refresh","initiative_voice","life_watch"):
                if name in tables:
                    db.execute(f"DELETE FROM {name}")
            if "activity" in tables:
                db.execute("UPDATE activity SET undo=''")
            preserve_limits(db, state / "memory.sqlite")
            if "program_rights" in tables:
                db.execute("DELETE FROM program_rights")
    # Keep local profiles but never combine an old policy with an unattended grant.
    voices = state / "speakers.sqlite"
    if voices.is_symlink():
        raise ValueError("Ungültiges Stimmtresorziel")
    if voices.is_file():
        with closing(storage.sealed(voices, storage.MASTER)) as db, db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='station'").fetchone():
                db.execute("DELETE FROM station")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_browser'").fetchone():
                db.execute("DELETE FROM voice_browser")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_optimization'").fetchone():
                # Even profiles that used the automatic default need a new decision after restore.
                db.execute("INSERT OR IGNORE INTO voice_optimization SELECT id,2 FROM profiles")
                db.execute("UPDATE voice_optimization SET level=2 WHERE level>2")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_evidence'").fetchone():
                db.execute("DELETE FROM voice_evidence")
    for file in files:
        if (source / file).is_file():
            for ext in ("-wal","-shm","-journal"):
                (state / (file + ext)).unlink(missing_ok=True)
            os.replace(state / (file + ".restore"), state / file)
    print("Daten wiederhergestellt. Aktuelle Einstellungen und Schlüssel blieben erhalten.")


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == "backup-recover":
        recover_settings(sys.argv[2])
    else:
        snapshot()
        if len(sys.argv) > 1:
            restore(sys.argv[1])
