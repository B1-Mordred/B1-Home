"""Private, replace-only Plex snapshots. The key stays outside the catalog."""

import asyncio
import contextlib
import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path

from .library import Catalog, PlexDenied, PlexInterrupted, Problem, digest, granted, item


# No raw Plex JSON, accounts, artwork, watch positions, API URLs or user input.
FIELDS = (
    "title", "kind", "ext", "year", "cast", "genres", "description", "rating",
    "duration", "added", "video", "height", "audio", "_key", "_part",
)
DENIED = ("Plex verweigert den Zugriff. Konto prüfen. Unter „Meine Verbindungen“ den lokalen "
          "Katalog dieser Quelle ausschalten und danach erneut freigeben.")
UNAVAILABLE = "Der verschlüsselte Katalog ist nicht verfügbar. Speicher und Mediendienst prüfen."


@contextlib.contextmanager
def database(path, key):
    # The browser check image can run without this optional gateway package.
    # A missing cipher must never create a plaintext catalog.
    from sqlcipher3 import dbapi2 as cipher

    with contextlib.closing(cipher.connect(str(path))) as db:
        db.execute(f"""PRAGMA key = "x'{key}'" """)
        if not db.execute("PRAGMA cipher_version").fetchone():
            raise Problem(UNAVAILABLE)
        db.execute("PRAGMA temp_store=MEMORY")
        yield db


class Snapshot:
    def __init__(self, base, provider, key):
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError()
        self.provider = provider
        self.key = key
        self.path = base / ("plex-" + digest(provider.binding, key) + ".db")
        self.warning = self.path.with_suffix(".incomplete")
        self.enabled = self.path.with_suffix(".enabled")
        self.blocked = False
        self.working = None
        self.night = None
        self.ready = None

    def cancel(self):
        if self.ready:
            self.ready[0].unlink(missing_ok=True)
        self.ready = self.working = self.night = None

    @staticmethod
    def delete(base, binding, key):
        path = base / ("plex-" + digest(binding, key) + ".db")
        path.with_suffix(".enabled").unlink(missing_ok=True)
        path.unlink(missing_ok=True)
        path.with_suffix(".incomplete").unlink(missing_ok=True)

    def check(self):
        if self.blocked or not self.enabled.is_file() or self.enabled.is_symlink():
            raise PlexDenied(DENIED)
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
            raise Problem(UNAVAILABLE)
        if not info.st_size:
            raise PlexDenied(DENIED)
        return True

    def discard(self):
        self.blocked = True
        # Removal also works on a full disk. Never depend on creating a tombstone.
        self.enabled.unlink(missing_ok=True)
        self.cancel()
        self.path.unlink(missing_ok=True)
        self.warning.unlink(missing_ok=True)

    def fallback_allowed(self):
        try:
            return self.check() and self.warning.exists()
        except (Problem, OSError):
            return False

    def mark(self):
        if not self.blocked:
            with contextlib.suppress(FileExistsError):
                self.warning.open("xb").close()

    def restore(self):
        if not self.check():
            return None
        src = self.provider.src
        with database(self.path, self.key) as db:
            binding, stamp, count, scope = db.execute("SELECT binding,stamp,n,scope FROM meta").fetchone()
            if binding != self.provider.binding or count < 0:
                raise Problem(UNAVAILABLE)
            complete = Catalog(stamp=stamp, scope=tuple(json.loads(scope)))
            for raw, in db.execute("SELECT entry FROM titles"):
                fields = dict(zip(FIELDS, json.loads(raw), strict=True))
                row = item(src, fields.pop("_key"), **fields)
                complete.rows[row["id"]] = row
            if len(complete.rows) != count:
                raise Problem(UNAVAILABLE)
            return complete

    def _write(self, path, catalog):
        stamp = int(time.time())
        with database(path, self.key) as db:
            db.execute("CREATE TABLE meta(binding TEXT,stamp INTEGER,n INTEGER,scope TEXT)")
            db.execute("CREATE TABLE titles(entry TEXT)")
            db.execute("INSERT INTO meta VALUES(?,?,?,?)",
                       (self.provider.binding, stamp, len(catalog.rows), json.dumps(catalog.scope)))
            db.executemany("INSERT INTO titles VALUES(?)", (
                (json.dumps([r[k] for k in FIELDS], ensure_ascii=False),)
                for r in catalog.rows.values()
            ))
            db.commit()
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise Problem(UNAVAILABLE)

        return stamp

    async def prepare(self, catalog, valid):
        if catalog.pending or catalog.limited or catalog.sections is None:
            raise Problem("Plex-Katalog unvollständig.")
        with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=".plex-", delete=False) as f:
            path = Path(f.name)
        try:
            task = asyncio.create_task(asyncio.to_thread(self._write, path, catalog))
            try:
                stamp = await asyncio.shield(task)
            except asyncio.CancelledError:
                # The worker may finish its temporary file, never publish it.
                with contextlib.suppress(Exception):
                    await task
                raise
            if self.blocked or not valid():
                raise Problem("Katalogfreigabe geändert.")
            self.ready = path, stamp
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    async def read(self, library, project, voice, renew, extend, deadline, night, commit):
        """Called under the source lock. Readers see a finished snapshot during refresh."""
        sid = self.provider.src["id"]

        def valid():
            return (not self.blocked and self.enabled.is_file() and not self.enabled.is_symlink()
                    and library.snapshots.get(sid) is self
                    and library.providers.get(sid) is self.provider
                    and granted(self.provider.src, project, voice))

        if commit:
            # Synchronous final step after the scheduler has rechecked all permissions.
            if (not night or self.night != night or not self.ready or not valid()
                    or time.monotonic() >= self.working.expires):
                raise Problem("Katalogfreigabe geändert.")
            return self.publish(library, sid)

        current = library.cache.get(sid)
        try:
            if self.check() and not (current and current.stamp):
                current = await asyncio.to_thread(self.restore)
                if not valid() or current is None:
                    raise Problem("Katalogfreigabe geändert.")
                current.expires = time.monotonic() + 300
                library.cache[sid] = current
        except Problem:
            raise
        except Exception:
            raise Problem(UNAVAILABLE) from None

        previous = current if current and current.stamp else None
        if self.working and time.monotonic() >= self.working.expires:
            self.cancel()
        if not (renew or extend or night) and previous:
            return previous.rows
        if self.working and self.night != night:
            if previous and extend and not night:
                return previous.rows
            raise Problem("Für diese Quelle läuft bereits ein anderer Abgleich.")
        if renew or not self.working:
            if extend:
                if previous and not night:
                    return previous.rows
                raise Problem("Zwischenstand fehlt. Bitte neu einlesen.")
            self.cancel()
            self.working = Catalog(scope=previous.scope if previous else (), single_page=bool(night))
            self.night = night
            if previous:
                self.mark()
        elif not (extend or night or voice and deadline is not None):
            library.cache[sid] = self.working
            return self.working.rows
        stage = self.working
        stage.expires = time.monotonic() + 300

        def visible():
            library.cache[sid] = previous or stage
            return library.cache[sid].rows

        try:
            if deadline is not None and time.monotonic() >= deadline:
                stage.deferred = True
                return visible()
            stage.deferred = False
            stage.check_access = valid
            try:
                async with asyncio.timeout(90):
                    await self.provider.scan(stage)
            finally:
                stage.check_access = None
            if not valid():
                raise Problem("Katalogfreigabe geändert.")
            if stage.limited:
                raise Problem("Plex-Obergrenze erreicht. Kein vollständiger Katalog.")
            if not stage.pending:
                await self.prepare(stage, valid)
            if night:
                return {}
            if stage.pending:
                return visible()
            return self.publish(library, sid)
        except PlexDenied:
            if valid():
                library.drop(sid, denied=True)
            raise
        except (PlexInterrupted, TimeoutError):
            if not valid():
                self.cancel()
                if library.snapshots.get(sid) is self:
                    library.cache.pop(sid, None)
                raise PlexDenied(DENIED) from None
            if not night and stage.pending and (previous or stage.rows):
                visible()
            else:
                self.cancel()
            raise
        except (Exception, asyncio.CancelledError) as exc:
            self.cancel()
            if not previous and library.cache.get(sid) is stage:
                library.cache.pop(sid, None)
            if isinstance(exc, (Problem, asyncio.CancelledError)):
                raise
            raise Problem(UNAVAILABLE) from None

    def publish(self, library, sid):
        stage = self.working
        path, stamp = self.ready
        os.replace(path, self.path)
        stage.stamp = stamp
        stage.expires = time.monotonic() + 300
        library.cache[sid] = stage
        self.ready = self.working = self.night = None
        self.warning.unlink(missing_ok=True)
        return stage.rows
