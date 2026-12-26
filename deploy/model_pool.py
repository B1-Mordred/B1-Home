"""Host-side approval of local single-file GGUFs. No download or execution."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile

NAME = r"[a-z][a-z0-9-]{0,30}"
FILE = re.compile(rf"(fast|analysis|both)-({NAME})-([a-f0-9]{{64}})\.gguf")
MAX = 8


def digest(path, target=None):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError()
    h = hashlib.sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError()
        f.seek(0)
        while chunk := f.read(4 << 20):
            h.update(chunk)
            if target:
                target.write(chunk)
    return h.hexdigest()


def inventory(folder, verify=False):
    catalog = {}
    for path in sorted(folder.iterdir()):
        match = FILE.fullmatch(path.name)
        if not match or not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError()
        scope, name, sha = match.groups()
        if (len(catalog) >= MAX or name in catalog or name in ("fast","analysis","both")
                or path.stat().st_nlink != 1 or path.stat().st_mode & 0o222
                or verify and digest(path) != sha):
            raise ValueError()
        catalog[name] = dict(scope=scope, sha=sha, size=path.stat().st_size)
    return catalog


def pool_key(meta):
    # A private credential for these two containers only. Never change the set
    # of backed-up user settings or service keys during a verified upgrade.
    path = meta / "pool.key"
    if not os.path.lexists(path):
        with tempfile.NamedTemporaryFile(dir=meta) as f:
            f.write(secrets.token_hex(24).encode("ascii"))
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(), 0o400)
            os.link(f.name, path)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o400
            or info.st_size != 48 or not re.fullmatch(b"[0-9a-f]{48}", path.read_bytes())):
        raise ValueError()


def run(root, command, *args):
    os.umask(0o077)
    pool = root/"model-pool"
    meta = root/"model-meta"
    archive = root/"model-archive"
    for folder in (root, pool, meta, archive):
        if folder.is_symlink():
            raise ValueError()
        folder.mkdir(exist_ok=True, mode=0o700)
    entries = inventory(pool, command=="check")
    if command == "add":
        name, scope, source, sha = args
        if (name in entries or name in ("fast","analysis","both") or len(entries)>=MAX
                or not re.fullmatch(NAME,name) or scope not in ("fast","analysis","both")
                or not re.fullmatch("[a-f0-9]{64}",sha)):
            raise ValueError()
        dest = pool/f"{scope}-{name}-{sha}.gguf"
        with tempfile.NamedTemporaryFile(dir=archive) as f:
            if digest(Path(source), f) != sha:
                raise ValueError()
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(),0o400)
            os.link(f.name, dest)
    elif command == "remove":
        name, = args
        if name not in entries:
            raise ValueError()
        row = entries[name]
        path = pool/f"{row['scope']}-{name}-{row['sha']}.gguf"
        os.link(path,archive/path.name)
        path.unlink()
    elif command == "check" and not args:
        if entries:
            pool_key(meta)
        payload = json.dumps(entries,sort_keys=True).encode()
        with tempfile.NamedTemporaryFile(dir=meta,delete=False) as f:
            f.write(payload)
        os.replace(f.name, meta/"approved.json")
        print(hashlib.sha256(payload).hexdigest())
        return
    else:
        raise ValueError()
    print("Lokaler Bestand geändert. Zur Übernahme ./b1 offline oder das bisherige lokale Startprofil aufrufen.")


if __name__ == "__main__":
    try:
        run(Path(".local"), *sys.argv[1:])
    except (OSError,ValueError,TypeError):
        sys.exit("Modellverwaltung abgebrochen. Kennung, Rolle, Einzeldatei, Prüfsumme und freien Speicher prüfen.")
