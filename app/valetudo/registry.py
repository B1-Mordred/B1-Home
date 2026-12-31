"""Networkless, append-only setup endpoint. No broker or web volume is mounted here."""

import asyncio
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

from ..nodes import catalog as c, rpc
from . import protocol as v

ACCOUNTS = Path("/accounts")
SERVICE = "vacuum-setup"
# This socket is shared only by the two Valetudo services. In particular it
# must never be selectable through the web container's /vacuum mount.
rpc.SOCKETS[SERVICE] = "/vacuum-setup/registry.sock"


@contextmanager
def exclusive():
    fd = os.open(ACCOUNTS, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def accounts():
    from ..nodes import vault

    entries = {}
    for path in ACCOUNTS.iterdir():
        if path.name.startswith(".create-") and path.is_dir() and not path.is_symlink():
            continue  # Unpublished staging directory after an interrupted write.
        if path.is_symlink() or not path.is_file() or len(entries) >= 8:
            raise ValueError()
        dev = v.ident(path.name)
        row = json.loads(vault.read(path, "valetudo"))
        for field, size in (("link", 32), ("robot", 64), ("signal", 64)):
            c.token(row[field], size)
        if "scope" in row or "source" in row:
            c.token(row["scope"], 64)
            c.token(row["source"], 64)
        entries[dev] = row
    return entries


def initialize():
    """Only invoked by the offline provisioner for a verified empty installation."""
    from ..nodes import vault

    if any(ACCOUNTS.iterdir()) or any(vault.KEYS.iterdir()):
        raise ValueError()
    key = vault.KEYS / "valetudo"
    with key.open("xb") as out:
        out.write(os.urandom(32))
        out.flush()
        os.fsync(out.fileno())


def append(device, robot, *, setup=None):
    from ..nodes import vault

    path = ACCOUNTS / v.ident(device)
    with exclusive() as fd:
        if setup is None and not (vault.KEYS / "valetudo").exists():
            initialize()
        current = accounts()
        if len(current) >= 8 or device in current:
            raise ValueError()
        row = dict(link=secrets.token_hex(16), robot=c.token(robot, 64), signal=secrets.token_hex(32))
        if setup is not None:
            row.update(scope=c.token(setup["scope"], 64), source=c.token(setup["source"], 64))
            if any(other.get("source") == row["source"] for other in current.values()):
                raise ValueError()
        with tempfile.TemporaryDirectory(dir=ACCOUNTS, prefix=".create-") as directory:
            # The basename is part of the authenticated data. Publish the entire
            # encrypted record atomically, never replacing an existing entry.
            staged = Path(directory) / path.name
            vault.put(staged, "valetudo", v.dump(row).encode())
            if json.loads(vault.read(staged, "valetudo")) != row:
                raise ValueError()
            if setup is not None and not 0 < setup["until"] - time.monotonic() <= 5:
                raise ValueError()
            os.link(staged, path, follow_symlinks=False)
            os.fsync(fd)
    return row


async def request(op, data):
    if op == "ready" and not data:
        return {"ready": True}
    if op != "register":
        raise ValueError()
    c.fields(data, ("device", "robot", "scope", "source", "until"))
    append(data["device"], data["robot"], setup=data)
    return {"added": True}


async def check():
    if await rpc.call(SERVICE, "ready") != {"ready": True}:
        raise ValueError()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["check"]:
            asyncio.run(check())
        elif sys.argv[1:] == ["initialize"]:
            with exclusive():
                initialize()
        elif not sys.argv[1:]:
            from ..nodes import vault

            vault.cipher("valetudo")
            accounts()
            asyncio.run(rpc.serve(SERVICE, request))
        else:
            raise ValueError()
    except Exception:
        raise SystemExit("Valetudo-Einrichtung nicht bereit. Kontoablage und Schlüssel prüfen.") from None
