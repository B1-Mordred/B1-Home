"""Private, same-host backups of settings, keys, notes and the local knowledge base."""
from pathlib import Path
import json
import os
import shutil
import sqlite3
import sys
import time

root = Path("/local")
dest = root / "backups"


def snapshot():
    name = str(time.time_ns())
    backup = dest / name
    backup.mkdir(mode=0o700)
    shutil.copytree(root / "keys",backup / "keys")
    if Path("/envfile").is_file():
        shutil.copyfile("/envfile",backup / "settings")
    for file in ("notes.sqlite","memory.sqlite"):
        db = root / "state" / file
        if db.exists():
            with sqlite3.connect(db) as src, sqlite3.connect(backup / file) as out:
                src.backup(out)
    print("Sicherung",name, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    snapshot()
    if len(sys.argv)>1:
        name = sys.argv[1]
        if not name.isdigit() or not (dest / name / "keys").is_dir():
            raise SystemExit("Unbekannte Sicherung")
        source = dest / name
        for p in (source / "keys").iterdir():
            if p.is_file() and not p.is_symlink():
                shutil.copyfile(p, root / "keys" / p.name)
        for file in ("notes.sqlite","memory.sqlite"):
            if (source / file).exists():
                destfile=root / "state" / file
                with sqlite3.connect(source / file) as src, sqlite3.connect(destfile) as out:
                    src.backup(out)
                destfile.chmod(0o600)
        if (source / "settings").exists():
            shutil.copyfile(source / "settings", "/envfile")
        print("Wiederhergestellt. Fernzugriff bleibt deaktiviert.")
