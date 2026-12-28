"""Separate opt-in for the private worker, bound to this clone and its verified Hub profile."""
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat

from . import benchmark, board, hub, store


WORKER = "lan-qwen-worker"


def model(client, guard):
    allowed, _ = hub.catalog(client.config, client.listing(guard), p40=True)
    chosen = allowed.get(hub.NANO)
    if chosen is None or chosen.runtime != WORKER:
        raise ValueError("Keine eindeutige private Nano-Route über den bestätigten P40-Worker")
    return chosen


def profile(root):
    config = hub.routes(root)
    if config.p40_worker != WORKER or not config.p40_ref:
        raise ValueError("Privates P40-Profil mit fester Version erforderlich")
    ca = hub.read_private(root, "hub-ca.crt", 16384)
    return config, hashlib.sha256(ca.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Access:
    config: hub.Routes
    ca: str
    key: str = field(repr=False)
    generation: str

    def client(self, root):
        if profile(root) != (self.config, self.ca):
            raise ValueError("Geänderte P40-Zuordnung")
        return hub.Client(root, config=self.config, access=self.key, expected_ca=self.ca)


def filename(root):
    if (Path.home() / ".b1-home-entwicklung").resolve().is_relative_to(root):
        raise ValueError("P40-Ablage außerhalb des Klons erforderlich")
    directory = store.state_dir(root)
    meta = directory.stat(follow_symlinks=False)
    store.private(meta, directory=True)
    location = f"{root}\0{meta.st_dev}\0{meta.st_ino}".encode()
    return "p40-" + hashlib.sha256(location).hexdigest() + ".json"


@contextmanager
def folder(*, create=False):
    path = Path.home() / ".b1-home-entwicklung"
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        store.private(os.fstat(fd), directory=True)
        if stat.S_IMODE(os.fstat(fd).st_mode) != 0o700:
            raise ValueError("Private P40-Ablage mit Modus 0700 erforderlich")
        yield fd
    finally:
        os.close(fd)


def read(root):
    try:
        with folder() as fd:
            flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
            with os.fdopen(os.open(filename(root), flags, dir_fd=fd), "rb") as f:
                meta = os.fstat(f.fileno())
                store.private(meta)
                if stat.S_IMODE(meta.st_mode) != 0o600 or meta.st_size > 4096:
                    raise ValueError("Unsichere P40-Ablage")
                raw = f.read(4097)
    except FileNotFoundError:
        return None
    try:
        data = benchmark.strict_json(raw.decode("ascii"))
        config, ca = profile(root)
        if (not isinstance(data, dict) or set(data) != {"profile", "ca", "key", "generation"}
                or data["profile"] != vars(config) or data["ca"] != ca
                or not isinstance(data["generation"], str) or len(data["generation"]) != 32):
            raise ValueError
        return Access(config, ca, hub.validate_key(data["key"]), data["generation"])
    except (ValueError, RecursionError, TypeError):
        raise ValueError("P40-Freigabe oder Profil ungültig. Erneut prüfen.") from None


def status(root):
    """Local only. Never return credentials or claim that a worker is available."""
    try:
        enabled = read(root) is not None
    except (OSError, ValueError):
        return dict(enabled=False, state="invalid")
    return dict(enabled=enabled, state="enabled" if enabled else "off")


def enable(repo, *, confirmed, allow_load, save_access):
    if confirmed is not True or allow_load is not True or save_access is not True:
        raise ValueError("Private Route, Hub-Zuteilung und geschützte Speicherung bestätigen")
    board.limit(2)
    config, ca = profile(repo.root)
    name = filename(repo.root)
    if read(repo.root) is not None:
        raise ValueError("P40 bereits aktiviert. Für einen Wechsel zuerst deaktivieren.")
    # A catalogue lookup takes no GPU lease. Do not block a test while waiting at the terminal.
    access = Access(config, ca, hub.credential(), secrets.token_hex(16))
    chosen = model(access.client(repo.root), nullcontext())
    payload = json.dumps(dict(profile=vars(config), ca=ca, key=access.key,
                              generation=access.generation)).encode()
    with store.locked(repo.root, write=True), folder(create=True) as fd:
        board.limit(2)
        if filename(repo.root) != name or profile(repo.root) != (config, ca):
            raise ValueError("Hub-Profil geändert")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "wb") as f:
            try:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
                os.fsync(fd)
            except BaseException:
                os.unlink(name, dir_fd=fd)
                raise
    return dict(enabled=True, host=chosen.host, model=chosen.alias, runtime=chosen.runtime)


def disable(repo):
    # This is local revocation, available even at level zero and without a working Hub.
    with store.locked(repo.root, write=True):
        try:
            with folder() as fd:
                name = filename(repo.root)
                meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
                store.private(meta)
                os.unlink(name, dir_fd=fd)
                os.fsync(fd)
        except FileNotFoundError:
            pass
    return dict(enabled=False)
