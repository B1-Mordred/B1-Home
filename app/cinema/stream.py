"""Streaming with single ranges and bounded memory. Never forward cookies or redirects."""

import asyncio
import contextlib
import re

import aiohttp
from aiohttp import web

HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def select_range(raw, size):
    if not raw:
        return 200, 0, size
    m = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", raw.strip())
    if not m or not any(m.groups()):
        raise ValueError()
    start = int(m[1]) if m[1] else max(size - int(m[2]), 0)
    end = min(size, int(m[2]) + 1) if m[1] and m[2] else size
    if start >= end:
        raise ValueError()
    return 206, start, end


def checked(req, valid):
    if not valid() or not req.transport or req.transport.is_closing():
        raise ConnectionResetError()


async def proxy(req, http, url, valid, headers=None, mime=None, art=False):
    hdr = dict(headers or {})
    if not art and "Range" in req.headers:
        if not re.fullmatch(r"bytes=(?:\d{1,18}-\d{0,18}|-\d{1,18})", req.headers["Range"]):
            raise web.HTTPRequestRangeNotSatisfiable()
        hdr["Range"] = req.headers["Range"]
    async with http.request(
        req.method,
        url,
        headers=hdr,
        allow_redirects=False,
        auto_decompress=False,
        timeout=aiohttp.ClientTimeout(total=None, sock_read=40, connect=7),
    ) as source:
        if source.status in (401, 403):
            raise web.HTTPForbidden()
        if source.status == 416:
            return web.Response(
                status=416, headers={"Content-Range": source.headers.get("Content-Range", "bytes */0")}
            )
        if source.status not in (200, 206) or "Content-Encoding" in source.headers:
            raise web.HTTPBadGateway()
        kind = mime or source.content_type
        if art and kind not in {"image/jpeg", "image/png", "image/webp"}:
            raise web.HTTPBadGateway()
        if not kind.startswith(("video/", "audio/", "image/")):
            raise web.HTTPBadGateway()
        opts = {
            k: source.headers[k]
            for k in ("Content-Range", "Content-Length", "Accept-Ranges")
            if k in source.headers
        }
        out = web.StreamResponse(status=source.status, headers=HEADERS | opts | {"Content-Type": kind})
        checked(req, valid)
        await out.prepare(req)
        async for part in source.content.iter_chunked(131072):
            checked(req, valid)
            await out.write(part)
        return out


async def file_response(req, file, mime, valid):
    with file:
        size = file.seek(0, 2)
        try:
            status, start, end = select_range(req.headers.get("Range"), size)
        except ValueError:
            return web.Response(status=416, headers={"Content-Range": f"bytes */{size}"})
        hdr = HEADERS | {
            "Content-Type": mime,
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start),
        }
        if status == 206:
            hdr["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
        out = web.StreamResponse(status=status, headers=hdr)
        checked(req, valid)
        await out.prepare(req)
        if req.method == "HEAD":
            return out
        file.seek(start)
        while start < end:
            checked(req, valid)
            buf = await asyncio.to_thread(file.read, min(262144, end - start))
            if not buf:
                raise ConnectionResetError()
            checked(req, valid)
            await out.write(buf)
            start += len(buf)
        return out


def ffargs(url, session):
    from .library import FORMATS

    args = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-threads",
        "2",
        "-protocol_whitelist",
        "http,tcp",
        "-format_whitelist",
        FORMATS,
        "-rw_timeout",
        "15000000",
    ]
    if session.base:
        args += ["-ss", str(session.base / 1000)]
    args += ["-i", url, "-map_metadata", "-1", "-sn", "-dn"]
    if session.mime.startswith("video"):
        args += ["-map", "0:V:0"]
        if session.mode == "copy":
            args += ["-c:v", "copy"]
        else:
            args += [
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-vf",
                "scale=w='min(iw,1920)':h='min(ih,1080)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                "-preset",
                "veryfast",
                "-threads",
                "3",
                "-crf",
                "22",
                "-g",
                "48",
            ]
    args += ["-map", f"0:a:{session.audio}?"]
    if session.mime.startswith("audio"):
        return args + ["-c:a", "libmp3lame", "-b:a", "192k", "-f", "mp3", "pipe:1"]
    return args + [
        "-c:a",
        "aac",
        "-ac",
        "2",
        "-b:a",
        "192k",
        "-movflags",
        "frag_keyframe+empty_moov+default_base_moof",
        "-frag_duration",
        "2000000",
        "-f",
        "mp4",
        "pipe:1",
    ]


async def convert(req, url, session, valid, slots):
    if slots.locked():
        raise web.HTTPTooManyRequests()
    out = web.StreamResponse(headers=HEADERS | {"Content-Type": session.mime, "Accept-Ranges": "none"})
    if req.method == "HEAD":
        return out
    async with slots:
        proc = await asyncio.create_subprocess_exec(
            *ffargs(url, session),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=131072,
        )
        try:
            while True:
                checked(req, valid)
                chunk = await asyncio.wait_for(proc.stdout.read(131072), 35)
                if not chunk:
                    break
                if not out.prepared:
                    await out.prepare(req)
                await out.write(chunk)
            if await proc.wait() or not out.prepared:
                if out.prepared:
                    raise ConnectionResetError()
                raise web.HTTPUnsupportedMediaType()
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                await proc.communicate()
        return out
