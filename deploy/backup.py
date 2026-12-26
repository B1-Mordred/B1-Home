"""Local encrypted snapshots. The master key must be backed up separately."""
from contextlib import closing
from pathlib import Path
import os
import re
import sys
import time
from app import storage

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


def restore(name):
    if not re.fullmatch("[0-9]+",name):
        raise SystemExit("Unbekannte Sicherung")
    source = dest / name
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
    state = root / "state"
    # Keep local profiles but never combine an old policy with an unattended grant.
    voices = state / "speakers.sqlite"
    if voices.is_file():
        with closing(storage.sealed(voices, storage.MASTER)) as db, db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='station'").fetchone():
                db.execute("DELETE FROM station")
    for file in files:
        if (source / file).is_file():
            storage.export(source / file, state / (file + ".restore"))
    # A historical snapshot is not a fresh grant for unattended effects.
    recovered=state/"memory.sqlite.restore"
    if (source/"memory.sqlite").is_file():
        with closing(storage.sealed(recovered, storage.MASTER)) as db, db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in ("timers","monitors"):
                if name in tables:
                    db.execute(f"UPDATE {name} SET enabled=0")
            if "node_devices" in tables:
                db.execute("""UPDATE node_devices SET body=json_set(body,'$.state','Pausiert','$.rule',NULL,
                    '$.cap',min(json_extract(body,'$.cap'),2),'$.target','','$.note','Wiederherstellung · Freigabe prüfen')""")
            if "partner_skills" in tables:
                db.execute("UPDATE partner_skills SET status='Geprüft',epoch=-1 WHERE status='Aktiv'")
            # Retain item references and history, but never revive a revoked project grant.
            for table in ("partner_signals","partner_links","inventory_grants"):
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
            if "authority" in tables:
                db.execute("UPDATE authority SET level=min(level,2),epoch=epoch+1")
            if "program_rights" in tables:
                db.execute("DELETE FROM program_rights")
    for file in files:
        if (source / file).is_file():
            for ext in ("-wal","-shm","-journal"):
                (state / (file + ext)).unlink(missing_ok=True)
            os.replace(state / (file + ".restore"), state / file)
    for key,body in data.items():
        path = root / "keys" / key
        if path.is_symlink():
            raise ValueError()
        path.write_bytes(body)
    if env is not None:
        settings.write_bytes(env)
    print("Wiederhergestellt. Fernzugriff bleibt deaktiviert.")


if __name__ == "__main__":
    os.umask(0o077)
    snapshot()
    if len(sys.argv)>1:
        restore(sys.argv[1])
