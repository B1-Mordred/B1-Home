"""Private state per checkout, short transactions and one heavy job per Linux user."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile


def private(meta, directory=False):
    valid = stat.S_ISDIR(meta.st_mode) if directory else stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1
    if not valid or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
        raise ValueError("Unsichere Datei oder Rechte der Entwicklungsablage")


def state_dir(root):
    """State is local to a standalone clone and outside both tracked and build files."""
    git_dir = root / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        raise ValueError("Eigenen Git-Klon für die Entwicklungsablage verwenden")
    return git_dir / "b1-dev"


@contextmanager
def locked(root, *, write=False):
    """Share the send guard with local access changes, even with no readable board."""
    folder = state_dir(root)
    if write:
        folder.mkdir(mode=0o700, exist_ok=True)
    elif not folder.exists():
        yield None
        return
    lock = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        private(os.fstat(lock), directory=True)
        fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        yield lock
    finally:
        os.close(lock)


@contextmanager
def transaction(root, *, write=False):
    folder = state_dir(root)
    name = "board.json"
    initial = dict(version=1, checkout=str(root), jobs={}, images={})
    with locked(root, write=write) as lock:
        if lock is None:
            yield initial
            return
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=lock)
        except FileNotFoundError:
            board = initial
        else:
            with os.fdopen(fd, "rb") as f:
                private(os.fstat(f.fileno()))
                board = json.load(f)
            if (not isinstance(board, dict) or board.get("version") != 1 or board.get("checkout") != str(root)
                    or not isinstance(board.get("jobs"), dict) or not isinstance(board.get("images"), dict)):
                raise ValueError("Anderer Checkout oder unbekannte Version der Ablage")
        yield board
        if write:
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                try:
                    tmp.write(json.dumps(board, ensure_ascii=False, indent=2).encode())
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    os.replace(tmp.name, name, dst_dir_fd=lock)
                    os.fsync(lock)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)


@contextmanager
def exclusive():
    """Never wait behind another checkout's test run or local inference."""
    path = f"/tmp/b1-dev-{os.getuid()}.lock"
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK, 0o600)
    try:
        private(os.fstat(fd))
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Ein Test, Build oder eine lokale Prüfung läuft bereits") from None
        yield
    finally:
        os.close(fd)
