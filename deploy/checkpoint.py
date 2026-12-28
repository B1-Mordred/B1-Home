"""Offline update checkpoints. Only export into an isolated recovery area."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time

from app import storage


CHUNK = 512 * 1024
RESERVE = 1024**3
MAX_ITEMS = 200_000
DATABASES = {"state/notes.sqlite": "notes", "state/memory.sqlite": "items", "state/speakers.sqlite": "profiles"}
OPTIONS = {"cameras.json", "camera-targets.json", "connections.json"}
REQUIRED = {"settings", "keys", "keys/login", "workspace", "state", "state/notes.sqlite", "state/speakers.sqlite"}
ID = re.compile(r"u[0-9]{19}")
REV = re.compile(r"[0-9a-f]{40}")
SCHEMA = """
CREATE TABLE checkpoint(version INTEGER, id TEXT, base TEXT, target TEXT, items INTEGER, bytes INTEGER);
CREATE TABLE item(name TEXT PRIMARY KEY, directory INTEGER, size INTEGER, digest BLOB);
CREATE TABLE part(name TEXT, n INTEGER, data BLOB, PRIMARY KEY(name,n));
"""


def require(ok, message="Updatesicherung unvollständig oder ungültig"):
    if not ok:
        raise ValueError(message)


def allowed(name, directory):
    if (not isinstance(name, str) or not name or len(name.encode()) > 4096
            or any(ord(c) < 32 or c == "\\" for c in name)
            or any(c in ("", ".", "..") for c in name.split("/"))):
        return False
    if name in {"state", "keys", "workspace"}:
        return bool(directory)
    if name.startswith("workspace/"):
        return True
    return not directory and (name in DATABASES or name in OPTIONS or name == "settings"
                              or re.fullmatch(r"keys/[A-Za-z0-9][A-Za-z0-9._-]*", name) is not None)


@dataclass(frozen=True)
class Entry:
    directory: bool
    size: int
    signature: tuple


def entry(meta):
    directory = stat.S_ISDIR(meta.st_mode)
    require(directory or (stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1),
            "Nur Verzeichnisse und einfach verlinkte Dateien zulässig")
    return Entry(directory, 0 if directory else meta.st_size,
                 (meta.st_dev, meta.st_ino, meta.st_mtime_ns, meta.st_ctime_ns, meta.st_mode))


def inventory(source, *, settings_only=False):
    """The container sees only selected roots. Never walk other state or credentials."""
    items = {}
    for folder, dirs, filenames, fd in os.fwalk(source, follow_symlinks=False,
                                                 onerror=fail_read):
        parent = Path(folder).relative_to(source)
        if settings_only and parent == Path("."):
            dirs[:] = [name for name in dirs if name not in ("workspace", "state")]
        if parent == Path("state"):
            # Never include browser credentials. A hot journal is not a cold checkpoint.
            require(not any(str(parent / n).startswith(db + "-") for n in dirs + filenames
                            for db in DATABASES), "Datenbank noch belegt oder nicht geschlossen")
            require(not dirs, "Unerwarteter Zustandsordner")
            filenames = [n for n in filenames if n != "browsers.sqlite"
                         and not n.startswith("browsers.sqlite-")]
        for leaf in dirs + filenames:
            name = str(parent / leaf)
            item = entry(os.stat(leaf, dir_fd=fd, follow_symlinks=False))
            require(allowed(name, item.directory) and len(items) < MAX_ITEMS,
                    "Unbekannter Pfad oder zu viele Dateien")
            items[name] = item
    required = {"keys", "keys/login", "settings"} if settings_only else REQUIRED
    require(required <= items.keys() and items["keys/login"].size and items["settings"].size,
            "Einrichtung unvollständig")
    return items


def fail_read(_error):
    raise ValueError("Quelle nicht vollständig lesbar")


@contextmanager
def read_file(source, name, item):
    fd = os.open(source, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        *parents, leaf = name.split("/")
        for parent in parents:
            sub = os.open(parent, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = sub
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(leaf, flags, dir_fd=fd), "rb") as stream:
            require(entry(os.fstat(stream.fileno())) == item, "Datei gewechselt")
            yield stream
            require(entry(os.fstat(stream.fileno())) == item, "Datei geändert")
    finally:
        os.close(fd)


def space(folder, needed):
    require(shutil.disk_usage(folder).free >= needed + RESERVE, "Zu wenig freier Speicher")


def private(path, directory=False):
    st = path.lstat()
    kind = stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1
    require(kind and st.st_uid == os.getuid() and not st.st_mode & 0o077,
            "Datei oder Zugriffsrechte der Sicherung nicht sicher")
    return st


def no_submounts(store, source, table=Path("/proc/self/mountinfo")):
    # Docker can propagate nested bind mounts, including mounts on the same filesystem.
    # Host roots are admitted only at their explicit container destinations.
    with table.open() as stream:
        for record in stream:
            path = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), record.split()[4]))
            require(store not in path.parents, "Untergeordneter Datenträger im Sicherungsziel")
            if source is not None and source in path.parents:
                require(path.parent == source and path.name in OPTIONS | {"settings", "state", "keys", "workspace"},
                        "Untergeordneter Datenträger in der Quelle")


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def integrity(db):
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            and not db.execute("PRAGMA cipher_integrity_check").fetchall(),
            "SQLCipher-Prüfung fehlgeschlagen")


def write_archive(file, master, source, items, ident, base, target):
    require(REV.fullmatch(base) and REV.fullmatch(target))
    with file.open("xb"):
        file.chmod(0o600)
    with closing(storage.sealed(file, master)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.executescript(SCHEMA)
        total = 0
        with db:
            for name, item in sorted(items.items()):
                digest = hashlib.sha256()
                size = 0
                if not item.directory:
                    with read_file(source, name, item) as stream:
                        for index, part in enumerate(iter(lambda: stream.read(CHUNK), b"")):
                            size += len(part)
                            require(size <= item.size)
                            digest.update(part)
                            db.execute("INSERT INTO part VALUES (?,?,?)", (name, index, part))
                require(size == item.size)
                db.execute("INSERT INTO item VALUES (?,?,?,?)", (name, int(item.directory), size, digest.digest()))
                total += size
            db.execute("INSERT INTO checkpoint VALUES (1,?,?,?,?,?)", (ident, base, target, len(items), total))


def unpack_item(db, name, size, digest, output):
    result = hashlib.sha256()
    written = 0
    count = 0
    for index, part in db.execute("SELECT n,data FROM part WHERE name=? ORDER BY n", (name,)):
        require(index == count and isinstance(part, bytes) and 0 < len(part) <= CHUNK)
        written += len(part)
        require(written <= size)
        result.update(part)
        if output is not None:
            output.write(part)
        count += 1
    require(size == written and result.digest() == digest)
    return count


@contextmanager
def archive(file, master, ident):
    private(file)
    require(file.stat().st_size > 0 and not storage.plain(file))
    require(ID.fullmatch(ident))
    require(not any(os.path.lexists(str(file) + suffix) for suffix in ("-wal", "-shm", "-journal")),
            "Archiv mit Begleitdatei")
    with closing(storage.sealed(file.absolute().as_uri() + "?mode=ro", master, uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        yield db


def is_setting(name):
    return name in OPTIONS | {"settings", "keys"} or name.startswith("keys/")


def compare_settings(file, master, ident, source):
    """Compare only configuration after restart, never mutable live databases."""
    before = inventory(source, settings_only=True)
    with archive(file, master, ident) as db:
        [(version, stored, base, target)] = db.execute("SELECT version,id,base,target FROM checkpoint")
        require(version == 1 and stored == ident and REV.fullmatch(base) and REV.fullmatch(target))
        saved = {name: digest for name, digest in db.execute("SELECT name,digest FROM item") if is_setting(name)}
        require(saved.keys() == before.keys(), "Konfigurationsumfang geändert")
        for name, item in before.items():
            if not item.directory:
                with read_file(source, name, item) as stream:
                    require(hashlib.file_digest(stream, "sha256").digest() == saved[name],
                            "Konfigurationsinhalt geändert")
        require(inventory(source, settings_only=True) == before, "Konfiguration im Wechsel")
    return base, target


def verify(file, master, ident, *, recovery=None, source=None):
    """Read every chunk. For a dry run write only the still-encrypted databases."""
    previous = inventory(source) if source is not None else None
    with archive(file, master, ident) as db:
        integrity(db)
        [(version, stored, base, target, expected, length)] = db.execute("SELECT * FROM checkpoint")
        require(version == 1 and stored == ident and REV.fullmatch(base) and REV.fullmatch(target)
                and 0 < expected <= MAX_ITEMS and length >= 0)
        scratch = db.execute("SELECT COALESCE(max(size),0) FROM item WHERE name LIKE 'state/%'").fetchone()[0]
        space(file.parent, length + 4096 * expected if recovery is not None else scratch)
        seen = set()
        dirs = {""}
        total = parts = 0
        with tempfile.TemporaryDirectory(dir=file.parent, prefix=".verify-") as temp:
            for name, directory, size, digest in db.execute("SELECT * FROM item ORDER BY name"):
                require(directory in (0, 1) and allowed(name, directory) and name not in seen
                        and len(seen) < expected and name.rpartition("/")[0] in dirs
                        and size >= 0 and (not directory or size == 0))
                seen.add(name)
                total += size
                require(total <= length)
                if name in {"settings", "keys/login"}:
                    require(size > 0)
                if previous is not None:
                    require(name in previous and previous[name].directory == directory
                            and previous[name].size == size, "Bestand weicht ab")
                    if not directory:
                        with read_file(source, name, previous[name]) as stream:
                            require(hashlib.file_digest(stream, "sha256").digest() == digest,
                                    "Dateiinhalt weicht ab")
                path = recovery / name if recovery is not None else None
                if directory:
                    dirs.add(name)
                    if path is not None:
                        path.mkdir(mode=0o700)
                if name in DATABASES and path is None:
                    path = Path(temp) / "database"
                if not directory and path is not None:
                    with path.open("xb") as out:
                        os.fchmod(out.fileno(), 0o600)
                        parts += unpack_item(db, name, size, digest, out)
                    if name in DATABASES:
                        require(size > 0 and not storage.plain(path), "Verschlüsselte Datenbank erforderlich")
                        with closing(storage.sealed(path, master)) as restored:
                            integrity(restored)
                            require(restored.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                                                     (DATABASES[name],)).fetchone(), "Datenbankschema prüfen")
                        if recovery is None:
                            path.unlink()
                else:
                    parts += unpack_item(db, name, size, digest, None)
        require(len(seen) == expected and REQUIRED <= seen and total == length
                and parts == db.execute("SELECT count(*) FROM part").fetchone()[0])
        if previous is not None:
            require(seen == previous.keys() and inventory(source) == previous,
                    "Bestand während des Vergleichs geändert")
    return base, target, total, "mit-Gedächtnis" if "state/memory.sqlite" in seen else "ohne-Gedächtnis"


def snapshot(store, master, source, base, target):
    ident = "u" + str(time.time_ns())
    final = store / (ident + ".sqlite")
    require(not os.path.lexists(final))
    before = inventory(source)
    raw = sum(v.size for v in before.values())
    scratch = max((v.size for n, v in before.items() if n in DATABASES), default=0)
    space(store, raw * 2 + scratch + 8192 * len(before))
    with tempfile.TemporaryDirectory(dir=store, prefix=".partial-") as tmp:
        file = Path(tmp) / "archive"
        write_archive(file, master, source, before, ident, base, target)
        verify(file, master, ident, source=source)
        require(inventory(source) == before, "Quellstand während der Sicherung geändert")
        sync(file)
        require(not os.path.lexists(final))
        file.rename(final)
        sync(store)
    return ident


def listing(store):
    size = allocated = count = unfinished = 0
    for p in sorted(store.iterdir()):
        if p.name.startswith((".partial-", ".verify-", ".recover-")):
            private(p, directory=True)
            unfinished += 1
            continue
        if p.suffix != ".sqlite" or not ID.fullmatch(p.stem):
            continue
        info = private(p)
        print(p.stem, info.st_size, "Byte")
        size += info.st_size
        allocated += info.st_blocks * 512
        count += 1
    free = shutil.disk_usage(store).free
    print("Verschlüsselte Updatesicherungen:", count, "·", size, "Byte Dateigröße ·",
          allocated, "Byte belegt ·", free, "Byte frei")
    print("Temporäre Arbeitsverzeichnisse der Updatesicherung:", unfinished)
    require(free >= RESERVE, "Speicherreserve unterschritten")


def execute(action, args, store=Path("/store"), master=storage.MASTER, source=Path("/input")):
    private(store, directory=True)
    lock = os.open(store, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        no_submounts(store, source if action in {"update-backup", "update-compare", "update-config"} else None)
        if action == "update-list" and not args:
            return listing(store)
        private(master)
        if action == "update-backup" and len(args) == 2:
            ident = snapshot(store, master, source, *args)
            print("Geprüfte Updatesicherung", ident)
            return
        require(len(args) == 1 and ID.fullmatch(args[0]))
        ident = args[0]
        file = store / (ident + ".sqlite")
        if action == "update-config":
            print("Konfiguration", ident, *compare_settings(file, master, ident, source))
            return
        if action == "update-recover":
            final = store / ("recovery-" + ident)
            require(not os.path.lexists(final), "Bergungsordner ist bereits vorhanden")
            with tempfile.TemporaryDirectory(dir=store, prefix=".recover-") as tmp:
                stage = Path(tmp) / "data"
                stage.mkdir(mode=0o700)
                result = verify(file, master, ident, recovery=stage)
                require(not os.path.lexists(final))
                stage.rename(final)
                sync(store)
            print("Inaktiver privater Bergungsordner", final.name)
        else:
            require(action in {"update-check", "update-compare"})
            result = verify(file, master, ident, source=source if action == "update-compare" else None)
        print("Geprüft", ident, *result)
    finally:
        os.close(lock)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        execute(sys.argv[1], sys.argv[2:])
    except Exception:
        sys.exit("Updatesicherung gesperrt. Quellstand, Rechte, freien Platz und Integrität prüfen.")
