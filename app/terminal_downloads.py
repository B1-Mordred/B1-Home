"""Public terminal installers. Only fixed source lists and site-specific build outputs."""
import asyncio
import functools
import hashlib
import io
import os
from pathlib import Path
import stat
import zipfile

from .nodes import catalog

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED = Path("/terminal-downloads")
PREFIX = "/terminal-apps/"
KITS = {
    "JARVIS-Windows.zip": ("desktop/windows.ps1",),
    "JARVIS-Debian.zip": ("desktop/debian.sh",),
    "JARVIS-Android-Quellcode.zip": (
        "provision.py", "android/AndroidManifest.xml", "android/Terminal.java",
        "android/build.sh", "android/ring.xml", "android/trust.xml",
    ),
    "JARVIS-ESP32-S3-Quellcode.zip": (
        "provision.py", "esp32/platformio.ini", "esp32/update.sh", "esp32/src/audio.h",
        "esp32/src/main.cpp", "esp32/src/panel.h", "esp32/src/transport.h",
    ),
}
NATIVE = {
    "JARVIS.apk": "JARVIS-Android-Quellcode.zip",
    "JARVIS-ESP32-S3.zip": "JARVIS-ESP32-S3-Quellcode.zip",
}
PATHS = {PREFIX + name for name in (*KITS, *NATIVE, "index.json")}
LIMIT = 8 * 1024 * 1024


def release_name(name, host, ca):
    # A site build becomes unavailable on IP, CA or relevant source changes.
    digest = hashlib.sha256((catalog.address(host) + "/" + ca).encode("ascii"))
    for entry in KITS[NATIVE[name]]:
        digest.update(hashlib.sha256((ROOT / "terminals" / entry).read_bytes()).digest())
    return digest.hexdigest() + "-" + name


@functools.lru_cache(maxsize=12)
def kit(name, host):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        def add(path, data):
            item = zipfile.ZipInfo(path)
            item.external_attr = (0o100755 if path.endswith(".sh") else 0o100644) << 16
            archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)

        for entry in KITS[name]:
            add("terminals/" + entry, (ROOT / "terminals" / entry).read_bytes())
        add("Anleitung.md", (ROOT / "docs/TERMINALS.md").read_bytes())
        if name == "JARVIS-Windows.zip":
            param = " -B1 " + host if host else ""
            add("Installieren.cmd", '@echo off\r\npowershell.exe -NoProfile -File '
                '"%~dp0terminals\\desktop\\windows.ps1"' + param + '\r\npause\r\n')
        if name == "JARVIS-Debian.zip":
            address = 'ip=' + host if host else 'printf "Private B1-IP eingeben > "\nread -r ip'
            add("installieren.sh", '#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\n' + address +
                '\nexec sh terminals/desktop/debian.sh "$ip"\n')
    return out.getvalue()


def native(path, name):
    # Never follow links, open devices or let FileResponse select a .gz sibling.
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= LIMIT:
        raise ValueError()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        if not os.path.samestat(info, os.fstat(f.fileno())):
            raise ValueError()
        data = f.read(LIMIT + 1)
    if len(data) != info.st_size or not data.startswith(b"PK\x03\x04"):
        raise ValueError()
    required = ({"AndroidManifest.xml", "classes.dex"} if name == "JARVIS.apk" else
                {"bootloader.bin", "partitions.bin", "firmware.bin", "firmware.sig", "update.pub"})
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if not required.issubset(archive.namelist()):
                raise ValueError()
    except zipfile.BadZipFile as exc:
        raise ValueError() from exc
    return data


def install(app, host="", ca="", directory=PUBLISHED):
    from aiohttp import web
    try:
        ip = catalog.address(host)
    except ValueError:
        ip = ""
    slots = asyncio.Semaphore(2)

    def packages(requested):
        data = {name: kit(name, ip) for name in KITS if requested in (name, "index.json")}
        if ip and ca:
            for name in NATIVE:
                if requested not in (name, "index.json"):
                    continue
                try:
                    data[name] = native(directory / release_name(name, ip, ca), name)
                except (OSError, ValueError):
                    pass
        return data

    async def serve(request):
        if request.path not in PATHS:
            raise web.HTTPNotFound()
        if slots.locked():
            raise web.HTTPTooManyRequests()
        name = request.path[len(PREFIX):]
        async with slots:
            files = await asyncio.to_thread(packages, name)
            if name == "index.json":
                return web.json_response({k: dict(size=len(v), sha256=hashlib.sha256(v).hexdigest())
                                          for k, v in files.items()})
            if name not in files:
                raise web.HTTPNotFound()
            mime = "application/vnd.android.package-archive" if name.endswith(".apk") else "application/zip"
            return web.Response(body=files[name], content_type=mime, headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cross-Origin-Resource-Policy": "same-origin",
            })

    for path in sorted(PATHS):
        app.router.add_get(path, serve, allow_head=False)
