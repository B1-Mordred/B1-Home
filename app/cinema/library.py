"""Read-only NAS and authorised Plex libraries. Keep locators inside the gateway."""

import asyncio
import hashlib
import json
import os
import re
import stat
import time
import unicodedata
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


class Plex:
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
                raise Problem("Plex verweigert den Zugriff. Freigabe und Konto prüfen.")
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

    async def scan(self):
        result = []
        libs = await self.api("/library/sections")
        for lib in libs.get("Directory", []):
            key = str(lib["key"])
            kind = {"movie": 1, "show": 4, "artist": 10, "photo": 13}.get(lib["type"])
            if (
                not key.isdecimal()
                or not kind
                or self.src.get("sections")
                and key not in self.src["sections"]
            ):
                continue
            start = 0
            while start < LIMIT:
                page = await self.api(
                    "/library/sections/" + key + "/all",
                    {"type": kind, "X-Plex-Container-Start": start, "X-Plex-Container-Size": 150},
                )
                items = page.get("Metadata", [])
                for v in items:
                    try:
                        result.append(self.convert(v))
                    except (KeyError, IndexError, ValueError, TypeError):
                        continue
                    if len(result) >= LIMIT:
                        return result
                start += len(items)
                if not items or start >= number(page.get("totalSize", start)):
                    break
        return result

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
                hasMDE=1,
                **{
                    "X-Plex-Client-Profile-Name": "Generic",
                    "X-Plex-Client-Profile-Extra": (
                        "add-direct-play-profile(type=videoProfile&container=mp4,mov,mkv,webm,avi,mpegts,mpeg"
                        "&videoCodec=*&audioCodec=*&subtitleCodec=*)"
                    ),
                },
            ),
        )
        if (
            number(result.get("generalDecisionCode")) != 1000
            or number(result.get("directPlayDecisionCode", 1000)) != 1000
        ):
            raise Problem(
                "Plex hat die Originalwiedergabe nicht erlaubt. Freigabe, Pass und Bandbreite prüfen."
            )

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
        self.locks = {key: asyncio.Lock() for key in providers}

    async def read(self, sid, renew=False):
        async with self.locks[sid]:
            if renew or time.monotonic() >= self.cache.get(sid, (0,))[0]:
                self.cache.pop(sid, None)
                async with asyncio.timeout(90):
                    data = await self.providers[sid].scan()
                self.cache[sid] = (time.monotonic() + 300, {v["id"]: v for v in data})
        return self.cache[sid][1]

    def allowed(self, p, voice):
        return [s for s, a in self.providers.items() if granted(a.src, p, voice)]

    async def get(self, p, voice, sid, key):
        if sid not in self.allowed(p, voice):
            raise ValueError()
        provider = self.providers[sid]
        row = (await self.read(sid))[key]
        return provider, row

    async def browse(self, p, voice, data):
        tokens = words(clean(data.get("query"), 150)).split()
        spoken = words(clean(data["spoken"], 500)) if voice and "spoken" in data else None
        errors = []
        found = []
        for sid in self.allowed(p, voice):
            if data.get("provider") and data["provider"] != self.providers[sid].src["type"]:
                continue
            if data.get("source") and data["source"] != sid:
                continue
            try:
                rows = await self.read(sid, data.get("refresh") is True)
            except (
                aiohttp.ClientError,
                OSError,
                LookupError,
                TypeError,
                ValueError,
                AttributeError,
            ) as exc:
                errors.append(
                    self.providers[sid].src["name"]
                    + " · "
                    + (str(exc) if isinstance(exc, Problem) else "Quelle nicht erreichbar.")
                )
                continue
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
        order = data.get("order")
        found.sort(
            key=lambda v: (
                words(v["title"]) != words(data.get("query", "")) if tokens else False,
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
            "items": [public(r) for r in found[start : start + 36]],
            "total": len(found),
            "errors": errors,
        }
