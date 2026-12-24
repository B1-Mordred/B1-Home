"""Encrypted production state. Only disposable test/check directories use stock SQLite."""
from contextlib import closing
from pathlib import Path
import os
import re
import secrets
import sqlite3

try:
    from sqlcipher3 import dbapi2 as cipher
except ImportError:
    cipher = None

ERRORS = (sqlite3.Error,) + ((cipher.Error,) if cipher else ())
MASTER = Path("/run/b1/master")


def literal(master):
    key = master.read_text("ascii").strip()
    if not re.fullmatch("[0-9a-f]{64}", key) or cipher is None:
        raise RuntimeError("SQLCipher oder Tresorschlüssel fehlt")
    return f"\"x'{key}'\""


def plain(path):
    if path.exists():
        with path.open("rb") as f:
            return f.read(16) == b"SQLite format 3\0"
    return False


def sealed(path, master, **options):
    key = literal(master)
    db = cipher.connect(str(path), **options)
    try:
        db.execute("PRAGMA key = " + key)
        if not db.execute("PRAGMA cipher_version").fetchone():
            raise RuntimeError("SQLCipher fehlt")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return db
    except Exception:
        db.close()
        raise


def export(source, dest, master=None):
    """Snapshot via a separate SQLCipher connection. Never export plaintext."""
    master = master or MASTER
    key = literal(master)
    temp = dest.with_name(".sealed-" + secrets.token_hex(12))
    if not source.is_file() or source.is_symlink() or dest.is_symlink():
        raise ValueError()
    try:
        src = cipher.connect(str(source), isolation_level=None, timeout=15) if plain(source) else sealed(
            source, master, isolation_level=None, timeout=15)
        with closing(src):
            src.execute("PRAGMA temp_store=MEMORY")
            if source == dest:
                if src.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                    raise RuntimeError("Datenbank belegt")
            src.execute("ATTACH DATABASE ? AS sealed KEY " + key, (str(temp),))
            src.execute("BEGIN")
            src.execute("SELECT sqlcipher_export('sealed')").fetchone()
            counts = {}
            for (name,) in src.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                table = '"' + name.replace('"','""') + '"'
                counts[table] = src.execute(f"SELECT count(*) FROM main.{table}").fetchone()[0]
            src.execute("COMMIT")
        with closing(sealed(temp, master)) as verify:
            # Virtual FTS tables become visible after reopening the exported schema.
            for table, count in counts.items():
                if verify.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != count:
                    raise RuntimeError("Datenbankkopie unvollständig")
            if verify.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or plain(temp):
                raise RuntimeError("Integritätsprüfung fehlgeschlagen")
        temp.chmod(0o600)
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def connect(path, *, rows=False, master=None, **options):
    if path.parent == Path("/state") or master is not None:
        master = master or MASTER
        if plain(path):
            export(path, path, master)
        db = sealed(path, master, **options)
        path.chmod(0o600)
        if rows:
            db.row_factory = cipher.Row
    else:
        db = sqlite3.connect(path, **options)
        if rows:
            db.row_factory = sqlite3.Row
    return db
