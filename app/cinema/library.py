"""Read-only NAS and authorised Plex libraries. Keep locators inside the gateway."""

import asyncio
import hashlib
import json
import os
import re
import stat
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

import aiohttp
from defusedxml.ElementTree import fromstring

MIME = {
    "mp4": "video/mp4",
    "m4v": "video/mp4",
    "mov": "video/quicktime",
    "mkv": "video/x-matroska",
    "webm": "video/webm",
    "avi": "video/x-msvideo",
    "ts": "video/mp2t",
    "m2ts": "video/mp2t",
    "mpg": "video/mpeg",
    "mpeg": "video/mpeg",
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "opus": "audio/ogg",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}
CATEGORIES = {"video": "movie", "audio": "track", "image": "photo"}
KINDS = {ext: CATEGORIES[mime.split("/")[0]] for ext, mime in MIME.items()}
LIMIT = 50000
FORMATS = "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,avi,mpegts,mpeg,mp3,flac,wav,aac,ogg"


class Problem(ValueError):
    """Only locally defined messages may be shown to the user."""


def clean(value, size=120):
    return " ".join("".join(c for c in str(value or "") if c.isprintable()).split())[:size]


def words(value):
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(
        re.findall(r"\w+", "".join(c for c in text if not unicodedata.combining(c)).replace("_", " "))
    )


def digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]


def granted(row, project, voice):
    return row["project"] == project and (
        not voice or voice in row.get("voices", []) or "*" in row.get("voices", [])
    )


def number(value, maximum=86400000):
    try:
        return min(maximum, max(0, int(float(value or 0))))
    except (ValueError, TypeError, OverflowError):
        return 0


def item(src, key, title, kind, ext, **extra):
    return {
        "id": digest(src["project"], src["id"], key),
        "source": src["id"],
        "library": src["name"],
        "title": clean(title, 200),
        "kind": kind,
        "ext": ext,
        "mime": MIME[ext],
        "duration": 0,
        "offset": 0,
        "added": 0,
        "year": "",
        "genres": "",
        "cast": "",
        "rating": 0,
        "description": "",
        "art": False,
        "_key": key,
    } | extra


def public(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


def open_file(root, parts):
    """Reopen component by component, even if a directory changed since scanning."""
    if not parts or any(not s or s in {".", ".."} or "/" in s or "\x00" in s for s in parts):
        raise ValueError()
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root, flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(parts):
            new = os.open(part, flags | (os.O_DIRECTORY if i < len(parts) - 1 else 0), dir_fd=fd)
            os.close(fd)
            fd = new
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError()
        return os.fdopen(os.dup(fd), "rb")
    finally:
        os.close(fd)


class NAS:
    def __init__(self, src, base):
        self.src = src
        self.root = base / src["id"]

    def metadata(self, row, parts):
        # Local Kodi-style NFO only. Ignore all external identifiers and image URLs.
        try:
            with open_file(self.root, parts) as f:
                data = f.read(262145)
            if len(data) > 262144:
                return
            node = fromstring(data, forbid_dtd=True)
            if node.tag not in {"movie", "episodedetails", "musicvideo"}:
                return
            tags = {
                "title": clean(node.findtext("title"), 200),
                "year": clean(node.findtext("year"), 4),
                "description": clean(node.findtext("plot"), 700),
                "genres": clean(", ".join(e.text or "" for e in node.findall("genre")[:25]), 450),
                "cast": clean(", ".join(e.text or "" for e in node.findall("actor/name")[:30]), 450),
            }
            rating = node.findtext("rating") or node.findtext("ratings/rating/value") or ""
            if re.fullmatch(r"[0-9]{1,2}(?:[.]\d{1,3})?", rating):
                tags["rating"] = min(10, float(rating))
            if node.tag == "episodedetails":
                tags["kind"] = "episode"
                tags["title"] = clean(
                    " ".join(
                        [
                            node.findtext("showtitle") or "",
                            f"S{number(node.findtext('season')):02}E{number(node.findtext('episode')):02}",
                            tags["title"],
                        ]
                    ),
                    200,
                )
            row.update({k: v for k, v in tags.items() if v})
        except (OSError, ValueError, ParseError, LookupError):
            return

    async def scan(self):
        return await asyncio.to_thread(self.walk)

    def walk(self):
        if self.root.is_symlink() or not self.root.is_dir():
            raise Problem("Freigabe nicht eingehängt.")
        rows = []

        def failed(exc):
            raise exc

        for parent, dirs, names, fd in os.fwalk(self.root, onerror=failed, follow_symlinks=False):
            parts = Path(parent).relative_to(self.root).parts
            dirs[:] = sorted(
                d for d in dirs if not d.startswith(".") and d != "@eaDir" and len(parts) < 24
            )
            names = {n for n in names if not n.startswith(".") and "\\" not in n}
            covers = {v for v in names if v.casefold() in {"folder.jpg", "cover.jpg", "poster.jpg"}}
            fallback = next(iter(sorted(covers)), None)
            covers.update(
                Path(n).stem + ".jpg"
                for n in names
                if KINDS.get(Path(n).suffix.lower()[1:]) in {"track", "movie"}
            )
            for name in sorted(names):
                ext = Path(name).suffix[1:].lower()
                if ext not in KINDS or name in covers:
                    continue
                try:
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
                    continue
                title = Path(name).stem.replace("_", " ")
                kind = KINDS[ext]
                if kind == "movie" and re.search(r"(?i)\bS\d{1,3}E\d{1,4}\b", title.replace(".", " ")):
                    kind = "episode"
                match = re.search(r"\b(?:19|20)\d{2}\b", title)
                cover = fallback
                if Path(name).stem + ".jpg" in names:
                    cover = Path(name).stem + ".jpg"
                if kind == "photo":
                    cover = name
                rows.append(
                    item(
                        self.src,
                        (*parts, name),
                        title,
                        kind,
                        ext,
                        year=match[0] if match else "",
                        added=int(info.st_mtime),
                        description=clean(" / ".join(parts)),
                        art=bool(cover),
                        _cover=(*parts, cover) if cover else None,
                        _signature=(info.st_size, info.st_mtime_ns),
                    )
                )
                if kind in {"movie", "episode"}:
                    for sidecar in (Path(name).stem + ".nfo", "movie.nfo"):
                        if sidecar in names:
                            self.metadata(rows[-1], (*parts, sidecar))
                            break
                if len(rows) >= LIMIT:
                    return rows
        return rows

    def open(self, row, art=False):
        f = open_file(self.root, row["_cover" if art else "_key"])
        st = os.fstat(f.fileno())
        if (not art or row["kind"] == "photo") and (st.st_size, st.st_mtime_ns) != row["_signature"]:
            f.close()
            raise Problem("Datei geändert. Bitte neu einlesen.")
        return f

    async def details(self, row):
        with await asyncio.to_thread(self.open, row) as f:
            if row["kind"] == "photo":
                return {"audio": []}
            proc = await asyncio.create_subprocess_exec(
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                FORMATS,
                "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height:stream_tags=language",
                "-of",
                "json",
                "/proc/self/fd/" + str(f.fileno()),
                pass_fds=(f.fileno(),),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                raw, _ = await asyncio.wait_for(proc.communicate(), 10)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
        if proc.returncode:
            return {"audio": []}
        data = json.loads(raw)
        audio = [
            clean(s.get("tags", {}).get("language", "und")) + " · " + clean(s.get("codec_name"))
            for s in data["streams"]
            if s["codec_type"] == "audio"
        ]
        video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
        return {
            "audio": audio,
            "video": clean(video.get("codec_name")),
            "height": number(video.get("height")),
            "duration": number(float(data.get("format", {}).get("duration") or 0) * 1000),
        }


async def bounded(res, limit):
    buf = bytearray()
    async for chunk in res.content.iter_chunked(65536):
        buf.extend(chunk)
        if len(buf) > limit:
            raise Problem("Antwort zu groß.")
    return bytes(buf)


class PlexDenied(Problem):
    """Server-side revocation must also invalidate any previous snapshot."""


class PlexInterrupted(Problem):
    """The current page did not arrive. A manual retry can resume here."""


@dataclass
class Catalog:
    rows: dict = field(default_factory=dict)
    expires: float = 0
    # Private to the source under Library.locks, never supplied by a client.
    sections: deque | None = None
    offset: int = 0
    total: int = 0
    accepted: int = 0
    limited: bool = False
    deferred: bool = False
    stamp: int = 0
    scope: tuple | None = None
    single_page: bool = False
    check_access: object = None

    @property
    def pending(self):
        return self.deferred or bool(self.sections)


class Plex:
    SLICE_SECONDS = 5
    SLICE_PAGES = 32

    def __init__(self, src, base, http):
        self.src, self.http = src, http
        self.url = src["url"].rstrip("/")
        parts = urlsplit(self.url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.path
            or parts.query
            or parts.fragment
        ):
            raise ValueError("Plex benötigt eine feste HTTPS-Adresse.")
        token = (base / (src["id"] + ".token")).read_text().strip()
        if not re.fullmatch(r"[a-zA-Z0-9._~=-]{8,4096}", token):
            raise ValueError("Plex-Token prüfen")
        self.headers = {
            "X-Plex-Token": token,
            "X-Plex-Product": "B1 Home",
            "X-Plex-Version": "14.5",
            "X-Plex-Client-Identifier": src.get("client") or digest("jarvis", src["id"], token),
            "X-Plex-Platform": "Linux",
        }

        self.binding = digest(src["project"], src["id"], self.url, src.get("sections"),
                              self.headers["X-Plex-Client-Identifier"], token)
        self.on_denied = None

    def denied(self):
        if self.on_denied:
            self.on_denied()
        raise PlexDenied("Plex verweigert den Zugriff. Freigabe und Konto prüfen.")

    async def api(self, path, params=None, method="GET"):
        async with self.http.request(
            method,
            self.url + path,
            params=params,
            headers=self.headers | {"Accept": "application/json"},
            allow_redirects=False,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as res:
            if res.status in {401, 403}:
                self.denied()
            if not 200 <= res.status < 300:
                raise Problem("Plex-Anfrage abgelehnt.")
            if method == "POST":
                return {}
            return json.loads(await bounded(res, 12 * 1024**2))["MediaContainer"]

    def convert(self, v):
        key = str(v["ratingKey"])
        media = v["Media"][0]
        part = media["Part"][0]
        kind = v["type"]
        ext = str(media.get("container") or part.get("container", "")).lower()
        if ext == "mpegts":
            ext = "ts"
        if ext == "m4a" or (ext == "mp4" and kind == "track"):
            ext = "m4a"
        if (
            not key.isdecimal()
            or kind not in {"movie", "episode", "track", "photo"}
            or ext not in MIME
            or KINDS[ext] != ("movie" if kind == "episode" else kind)
            or len(media["Part"]) != 1
            or not re.fullmatch(r"/library/parts/\d+/\d+/[A-Za-z0-9_.-]+", part["key"])
        ):
            raise ValueError()
        title = v["title"]
        if kind == "episode":
            title = f"{v.get('grandparentTitle', '')} S{number(v.get('parentIndex')):02}E{number(v.get('index')):02} · {title}"
        if kind == "track":
            title = v.get("grandparentTitle", "") + " · " + title

        def tags(k):
            return clean(", ".join(x["tag"] for x in v.get(k, [])[:30]), 450)

        thumb = v.get("thumb") or v.get("parentThumb") or v.get("grandparentThumb") or ""
        if not re.fullmatch(r"/library/metadata/\d+/thumb(?:/\d+)?", thumb):
            thumb = ""
        return item(
            self.src,
            key,
            title,
            kind,
            ext,
            year=clean(v.get("year"), 4),
            cast=tags("Role"),
            genres=tags("Genre"),
            description=clean(v.get("summary"), 700),
            rating=number(float(v.get("audienceRating") or v.get("rating") or 0) * 10, 100) / 10,
            duration=number(v.get("duration")),
            offset=number(v.get("viewOffset")),
            added=number(v.get("addedAt"), 2**35),
            video=clean(media.get("videoCodec")),
            height=number(media.get("height")),
            art=bool(thumb),
            _cover=thumb,
            _part=part["key"],
            audio=[
                clean(s.get("languageCode") or s.get("language") or "und")
                + " · "
                + clean(s.get("codec"))
                for s in part.get("Stream", [])
                if s.get("streamType") == 2
            ],
        )

    async def scan(self, catalog=None):
        # A standalone scan still returns the complete list. The gateway keeps
        # its cursor in the same short-lived cache as the visible entries.
        standalone = catalog is None
        if standalone:
            catalog = Catalog()
        try:
            await self._scan(catalog, standalone)
            return list(catalog.rows.values()) if standalone else catalog.rows
        except Problem:
            raise
        except TimeoutError:
            if catalog.sections is not None:
                raise PlexInterrupted("Plex hat eine Katalogseite nicht innerhalb von 15 Sekunden geliefert.") from None
            raise Problem(
                "Plex-Anfrage nach 15 Sekunden abgebrochen. Bei einem Server in einem "
                "anderen Netz die HTTPS-Verbindung „Remote“ prüfen."
            ) from None
        except aiohttp.ClientConnectorDNSError:
            raise Problem("B1 kann den Plex-Servernamen nicht auflösen.") from None
        except aiohttp.ClientConnectorCertificateError:
            raise Problem("B1 kann das Zertifikat des Plex-Servers nicht bestätigen.") from None
        except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError):
            raise PlexInterrupted("HTTPS-Verbindung zum Plex-Server unterbrochen.") from None
        except (ValueError, LookupError, TypeError, AttributeError):
            raise Problem("Unerwartetes Antwortformat des Plex-Servers.") from None

    async def _scan(self, catalog, standalone):
        deadline = time.monotonic() + self.SLICE_SECONDS
        if catalog.sections is None:
            libs = await self.api("/library/sections")
            sections = deque()
            for lib in libs.get("Directory", []):
                key = str(lib["key"])
                kind = {"movie": 1, "show": 4, "artist": 10, "photo": 13}.get(lib["type"])
                if key.isdecimal() and kind and (not self.src.get("sections") or key in self.src["sections"]):
                    sections.append((key, kind))
            if catalog.scope is not None:
                if not isinstance(libs.get("Directory"), list) and str(libs.get("size")) != "0":
                    raise ValueError()
                current = tuple(sorted(k for k, _ in sections))
                if not set(catalog.scope).issubset(current):
                    self.denied()
                catalog.scope = current
            catalog.sections = sections
            if catalog.single_page:
                return

        pages = 0
        while catalog.sections:
            key, kind = catalog.sections[0]
            start = catalog.offset
            if catalog.check_access and not catalog.check_access():
                raise PlexDenied("Katalogfreigabe geändert.")
            page = await self.api(
                "/library/sections/" + key + "/all",
                {"type": kind, "X-Plex-Container-Start": start, "X-Plex-Container-Size": 150},
            )
            items = page.get("Metadata", [])
            if not isinstance(items, list):
                raise ValueError()
            end = start + len(items)
            if "offset" in page and str(page["offset"]) != str(start):
                raise PlexInterrupted("Plex lieferte eine andere Katalogseite. Bitte neu einlesen.")
            total = number(page.get("totalSize", catalog.total or end))
            if catalog.scope is not None:
                if ("Metadata" not in page and str(page.get("size")) != "0"
                        and str(page.get("totalSize")) != "0"):
                    raise ValueError()
                if "totalSize" not in page and len(items) >= 150:
                    raise PlexInterrupted("Plex meldet keine Gesamtzahl. Bitte neu einlesen.")
                if ("totalSize" in page and str(total) != str(page["totalSize"])
                        or "size" in page and str(page["size"]) != str(len(items))
                        or start and catalog.total != total or total < end):
                    raise PlexInterrupted("Plex meldet unterschiedliche Titelzahlen. Bitte neu einlesen.")
            if not items and end < total:
                raise PlexInterrupted("Plex meldet weitere Titel, hat aber eine leere Seite geliefert.")
            for index, v in enumerate(items):
                if catalog.scope is not None and (not isinstance(v, dict)
                        or not str(v.get("ratingKey", "")).isdecimal()
                        or not v.get("type") or not clean(v.get("title"))):
                    raise ValueError()
                try:
                    row = self.convert(v)
                except (KeyError, IndexError, ValueError, TypeError):
                    # Valid Plex records can still be in an unsupported media format.
                    continue
                if catalog.scope is not None and row["id"] in catalog.rows:
                    raise Problem("Plex lieferte eine doppelte Titelkennung. Bitte neu einlesen.")
                catalog.rows[row["id"]] = row
                catalog.accepted += 1
                if catalog.accepted >= LIMIT:
                    catalog.limited = (catalog.scope is None or end < total or len(catalog.sections) > 1
                                       or index + 1 < len(items))
                    catalog.sections.clear()
                    return
            # Advance by the number returned, including unsupported entries.
            if end >= total or end >= LIMIT:
                catalog.limited |= end < total
                catalog.sections.popleft()
                catalog.offset = catalog.total = 0
            else:
                catalog.offset, catalog.total = end, total
            pages += 1
            if not standalone and (catalog.single_page or pages >= self.SLICE_PAGES or time.monotonic() >= deadline):
                return

    async def details(self, row):
        v = self.convert((await self.api("/library/metadata/" + row["_key"]))["Metadata"][0])
        if v["id"] != row["id"] or v["_part"] != row["_part"]:
            raise Problem("Bibliothek neu einlesen.")
        return {k: v[k] for k in ("audio", "video", "height", "duration", "offset", "cast", "genres")}

    async def permit(self, row, sid):
        if row["kind"] not in {"movie", "episode"}:
            return
        result = await self.api(
            "/video/:/transcode/universal/decision",
            dict(
                path="/library/metadata/" + row["_key"],
                mediaIndex=0,
                partIndex=0,
                directPlay=1,
                directStream=1,
                protocol="http",
                location="wan",
                session=sid,
                # Ask Plex to evaluate our profile. A client-side MDE request can
                # return only mdeDecisionCode instead of the server decisions below.
                hasMDE=0,
                **{
                    "X-Plex-Client-Profile-Name": "Generic",
                    "X-Plex-Client-Profile-Extra": (
                        "add-direct-play-profile(type=videoProfile&container=mp4,mov,mkv,webm,avi,mpegts,mpeg"
                        "&videoCodec=*&audioCodec=*&subtitleCodec=*)"
                    ),
                },
            ),
        )
        # Only show the two bounded status codes. Free text can include private paths.
        def decision(key):
            value = result.get(key) if isinstance(result, dict) else None
            if type(value) in (str, int) and re.fullmatch(r"[1-9][0-9]{3}", str(value)):
                return int(value)
            return None

        general = decision("generalDecisionCode")
        direct = decision("directPlayDecisionCode")
        if general is None or ("directPlayDecisionCode" in result and direct is None):
            raise Problem("Plex lieferte keine eindeutige Wiedergabeentscheidung. Bitte erneut versuchen.")
        if general == 1000 and direct in (None, 1000):
            return
        codes = f"Gesamt {general}" + (f", Original {direct}" if direct is not None else "")
        if general == 1001 and decision("transcodeDecisionCode") in (1000, 1001):
            reason = "Plex erlaubt die Serverumwandlung. B1 benötigt das Original auch für „Kompatibel“."
        elif general == 1000:
            reason = "Plex erlaubt die Wiedergabe, aber kein Original für B1. Andere Fassung prüfen."
        else:
            reason = "Plex gibt das Original für B1 nicht frei. Anderes Video derselben Quelle und Remote-Freigabe prüfen."
        raise Problem(f"{reason} ({codes})")

    async def report(self, row, sid, state, position):
        if row["kind"] == "photo":
            return
        await self.api(
            "/:/timeline",
            {
                "ratingKey": row["_key"],
                "key": "/library/metadata/" + row["_key"],
                "state": state,
                "time": position,
                "duration": row["duration"],
                "X-Plex-Session-Identifier": sid,
            },
            "POST",
        )


class Library:
    def __init__(self, providers):
        self.providers = providers
        self.cache = {}
        self.snapshots = {}
        self.locks = {key: asyncio.Lock() for key in providers}

    def drop(self, sid, *, denied=False):
        self.cache.pop(sid, None)
        snapshot = self.snapshots.get(sid) if denied else self.snapshots.pop(sid, None)
        if snapshot:
            snapshot.discard()

    def sync(self, project, permissions, base, *, source=None):
        from .catalog import DENIED, Snapshot

        blocked = {}
        for sid, provider in self.providers.items():
            if source and source != sid:
                continue
            if not isinstance(provider, Plex) or provider.src["project"] != project:
                continue
            grant = permissions.get(sid)
            key = grant[1] if grant and grant[0] == provider.binding else None
            previous = self.snapshots.get(sid)
            if (grant and not key or previous and (
                    previous.key != key or previous.provider is not provider)):
                # Reading an outdated permission list can neither erase nor recreate consent.
                blocked[sid] = "Katalogfreigabe geändert. Bitte erneut freigeben."
                continue
            if key and not previous:
                snapshot = Snapshot(base, provider, key)
                if not snapshot.enabled.is_file() or snapshot.enabled.is_symlink():
                    blocked[sid] = DENIED
                    continue
                self.cache.pop(sid, None)
                self.snapshots[sid] = snapshot

            def denied(name=sid, origin=provider):
                if self.providers.get(name) is origin:
                    self.drop(name, denied=True)

            provider.on_denied = denied
        return blocked

    def expire(self):
        now = time.monotonic()
        for sid, snapshot in self.snapshots.items():
            if snapshot.working and now >= snapshot.working.expires and not self.locks[sid].locked():
                snapshot.cancel()
        for sid, catalog in list(self.cache.items()):
            if now >= catalog.expires and not self.locks[sid].locked():
                self.cache.pop(sid, None)

    async def read(self, sid, project, voice, *, renew=False, extend=False, deadline=None,
                   night=None, commit=False):
        provider = self.providers[sid]
        previous = self.cache.get(sid)
        snapshot = self.snapshots.get(sid)
        if snapshot and previous and previous.stamp and not (renew or extend or night):
            if granted(provider.src, project, voice) and snapshot.check():
                return previous.rows
        async with self.locks[sid]:
            if self.providers.get(sid) is not provider or not granted(provider.src, project, voice):
                raise Problem("Quellenfreigabe geändert. Bitte erneut suchen.")
            if self.snapshots.get(sid) is not snapshot or night and not snapshot:
                raise Problem("Katalogfreigabe geändert.")
            if snapshot:
                return await snapshot.read(self, project, voice, renew, extend, deadline, night, commit)
            current = self.cache.get(sid)
            # A different request can encounter a refusal while we wait for this lock.
            if extend and (current is None or current is not previous or current.expires <= time.monotonic()):
                raise Problem("Zwischenstand fehlt. Bitte neu einlesen.")
            if renew or current is None or time.monotonic() >= current.expires:
                self.cache.pop(sid, None)
                current = Catalog()
            elif not (current.pending and (extend or (voice and deadline is not None))):
                return current.rows
            if isinstance(provider, Plex) and deadline is not None and time.monotonic() >= deadline:
                # Defer an untouched source if another source already used this block.
                if current.sections is None:
                    current.deferred = True
                    current.expires = time.monotonic() + 300
                    self.cache[sid] = current
                return current.rows
            current.deferred = False
            try:
                async with asyncio.timeout(90):
                    if isinstance(provider, Plex):
                        await provider.scan(current)
                    else:
                        current.rows = {v["id"]: v for v in await provider.scan()}
            except (PlexInterrupted, TimeoutError, asyncio.CancelledError):
                if current.pending and current.rows:
                    # Repeated failed retries may not keep stale rows alive.
                    if not current.expires:
                        current.expires = time.monotonic() + 300
                    self.cache[sid] = current
                else:
                    self.cache.pop(sid, None)
                raise
            except BaseException:
                # A refusal, invalid reply or revocation invalidates the partial catalog.
                self.cache.pop(sid, None)
                raise
            current.expires = time.monotonic() + 300
            self.cache[sid] = current
            return current.rows

    def allowed(self, p, voice):
        return [s for s, a in self.providers.items() if granted(a.src, p, voice)]

    async def get(self, p, voice, sid, key):
        if sid not in self.allowed(p, voice):
            raise ValueError()
        provider = self.providers[sid]
        row = (await self.read(sid, p, voice))[key]
        return provider, row

    async def browse(self, p, voice, data):
        tokens = words(clean(data.get("query"), 150)).split()
        spoken = words(clean(data["spoken"], 500)) if voice and "spoken" in data else None
        errors = []
        found = []
        pending = limited = interrupted = False
        indexed = 0
        extend = data.get("extend") is True
        deadline = time.monotonic() + Plex.SLICE_SECONDS
        observed = {}
        local = []
        selected = {
            sid: provider for sid, provider in self.providers.items()
            if granted(provider.src, p, voice)
            and (not data.get("provider") or data["provider"] == provider.src["type"])
            and (not data.get("source") or data["source"] == sid)
        }

        def recheck():
            # A different source can be changed while this lookup is awaiting I/O.
            for sid, provider in selected.items():
                if self.providers.get(sid) is not provider or not granted(provider.src, p, voice):
                    raise Problem("Quellenfreigabe geändert. Bitte erneut suchen.")
                if sid in observed and self.cache.get(sid) is not observed[sid]:
                    raise Problem("Mediathek wurde geändert. Bitte erneut suchen.")

        for sid, provider in selected.items():
            recheck()
            if sid in data.get("catalogBlocked", {}):
                errors.append(provider.src["name"] + " · " + data["catalogBlocked"][sid])
                continue
            try:
                rows = await self.read(
                    sid, p, voice, renew=data.get("refresh") is True, extend=extend, deadline=deadline
                )
            except (
                aiohttp.ClientError,
                OSError,
                LookupError,
                TypeError,
                ValueError,
                AttributeError,
            ) as exc:
                if isinstance(exc, Problem):
                    message = str(exc)
                elif isinstance(provider, Plex) and isinstance(exc, TimeoutError):
                    message = "Der aktuelle Plex-Abruf hat das Zeitlimit von 90 Sekunden erreicht."
                else:
                    message = "Quelle nicht erreichbar."
                errors.append(provider.src["name"] + " · " + message)
                cached = self.cache.get(sid)
                if not cached or not granted(provider.src, p, voice) or self.providers.get(sid) is not provider:
                    continue
                snapshot = self.snapshots.get(sid)
                if isinstance(exc, PlexDenied):
                    continue
                if snapshot and cached.stamp:
                    if not snapshot.fallback_allowed():
                        continue
                elif not isinstance(exc, (PlexInterrupted, TimeoutError)):
                    continue
                interrupted = True
                rows = cached.rows
            catalog = observed[sid] = self.cache[sid]
            snapshot = self.snapshots.get(sid)
            if snapshot and catalog.stamp:
                local.append(dict(name=provider.src["name"], stamp=catalog.stamp,
                                  stale=(snapshot.warning.exists()
                                         or data.get("catalogAttempts", {}).get(sid, 0) > catalog.stamp),
                                  resumable=bool(snapshot.working and not snapshot.night)))
                pending |= bool(snapshot.working and not snapshot.night and (extend or data.get("refresh") is True))
            pending |= catalog.pending
            limited |= catalog.limited
            indexed += len(rows)
            for row in rows.values():
                if data.get("kind") and row["kind"] != data["kind"]:
                    continue
                if number(data.get("rating"), 10) > row["rating"]:
                    continue
                if spoken is not None:
                    # Free speech must name a complete title, never just a cast/description match.
                    title = words(row["title"])
                    if len(title) < 3 or f" {title} " not in f" {spoken} ":
                        continue
                if tokens:
                    match = words(
                        " ".join(row[k] for k in ("title", "year", "genres", "cast", "description"))
                    )
                    if not all(t in match for t in tokens):
                        continue
                found.append(row)
        recheck()
        order = data.get("order")
        # A spoken title lookup needs every exact match before pagination.
        # The browser explicitly chooses a sort order, even during a search.
        exact = words(data["query"]) if tokens and not order else ""
        found.sort(
            key=lambda v: (
                bool(exact) and words(v["title"]) != exact,
                -v["rating"] if order == "rating" else -v["added"] if order != "title" else 0,
                v["title"].casefold(),
            )
        )
        if order == "resume":
            progress = data.get("progress", [])
            found = [
                v
                for v in found
                if v["id"] in progress or v["offset"] and v["id"] not in data.get("watched", [])
            ]
            found.sort(key=lambda v: progress.index(v["id"]) if v["id"] in progress else len(progress))
        elif order == "suggest":
            found = [v for v in found if v["id"] not in data.get("watched", [])]
            found.sort(key=lambda v: -v["rating"])
        start = number(data.get("start"), 1000000)
        return {
            "items": [public(r) | ({"art": False} if r["source"] in self.snapshots else {})
                      for r in found[start : start + 36]],
            "total": len(found),
            "errors": errors,
            "pending": pending,
            "indexed": indexed,
            "limited": limited,
            "interrupted": interrupted,
            "catalogs": local,
        }
