"""Public terminal installers. Only fixed source lists and site-specific build outputs."""
import asyncio
import functools
import hashlib
import io
import os
from pathlib import Path
import ssl
import stat
import re
import zipfile

from .nodes import catalog

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED = Path("/terminal-downloads")
PUBLIC_CA = Path("/terminal-public/ca.crt")
DESKTOP = {"JARVIS-Windows.zip", "JARVIS-Debian.zip"}
PREFIX = "/terminal-apps/"
KITS = {
    "JARVIS-Windows.zip": ("desktop/windows.ps1", "desktop/search.html"),
    "JARVIS-Debian.zip": ("desktop/debian.sh", "desktop/search.html"),
    "JARVIS-Android-Quellcode.zip": (
        "provision.py", "android/AndroidManifest.xml", "android/Terminal.java",
        "android/build.sh", "android/ring.xml", "android/trust.xml",
    ),
    "JARVIS-ESP32-S3-Quellcode.zip": (
        "provision.py", "esp32/platformio.ini", "esp32/update.sh", "esp32/src/audio.h",
        "esp32/src/main.cpp", "esp32/src/panel.h", "esp32/src/transport.h",
    ),
}
APK = "JARVIS.apk"
APK_ZIP = "JARVIS-Android.zip"
NATIVE = {
    APK: "JARVIS-Android-Quellcode.zip",
    "JARVIS-ESP32-S3.zip": "JARVIS-ESP32-S3-Quellcode.zip",
}
PATHS = {PREFIX + name for name in (*KITS, *NATIVE, APK_ZIP, "index.json")}
LIMIT = 8 * 1024 * 1024


def release_name(name, host, ca):
    # DNS identity and embedded trust anchor survive a DHCP change.
    catalog.address(host)
    digest = hashlib.sha256(("dns-v1/" + ca).encode("ascii"))
    for entry in KITS[NATIVE[name]]:
        digest.update(hashlib.sha256((ROOT / "terminals" / entry).read_bytes()).digest())
    return digest.hexdigest() + "-" + name


def read_ca(path):
    """Read exactly one public PEM. Refuse links, chains and trailing material."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 16384:
        raise ValueError("Terminal-CA")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        if not os.path.samestat(info, os.fstat(file.fileno())):
            raise ValueError("Terminal-CA")
        pem = file.read(16385)
    if len(pem) != info.st_size or not re.fullmatch(
            rb"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]+\n-----END CERTIFICATE-----\n", pem):
        raise ValueError("Terminal-CA")
    text = pem.decode("ascii")
    trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    trust.load_verify_locations(cadata=text)
    roots = trust.get_ca_certs(binary_form=True)
    if len(roots) != 1 or ssl.DER_cert_to_PEM_cert(roots[0]) != text:
        raise ValueError("Terminal-CA")
    return pem


@functools.lru_cache(maxsize=12)
def kit(name, host, station="", pem=b""):
    if host:
        catalog.address(host)
    if station and not re.fullmatch(r"jarvis-[a-f0-9]{16}\.local", station):
        raise ValueError("Terminalname")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        def add(path, data):
            item = zipfile.ZipInfo(path)
            item.external_attr = (0o100755 if path.endswith(".sh") else 0o100644) << 16
            archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)

        for entry in KITS[name]:
            add("terminals/" + entry, (ROOT / "terminals" / entry).read_bytes())
        add("Anleitung.md", (ROOT / "docs/TERMINALS.md").read_bytes())
        digest = ""
        if name in DESKTOP and pem:
            digest = hashlib.sha256(pem).hexdigest()
            if station != "jarvis-" + digest[:16] + ".local":
                raise ValueError("Falsche Terminal-CA")
            add("terminals/desktop/ca.crt", pem)
            add("terminals/desktop/room.py", (ROOT / "terminals/desktop/room.py").read_bytes())
        if name == "JARVIS-Windows.zip":
            param = " -B1 " + host if host else ""
            if station:
                param += " -Station " + station
            if digest:
                param += " -CaHash " + digest
            add("Installieren.cmd", '@echo off\r\npowershell.exe -NoProfile -File '
                '"%~dp0terminals\\desktop\\windows.ps1"' + param + '\r\npause\r\n')
        if name == "JARVIS-Debian.zip":
            add("installieren.sh", '#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\n'
                f'exec sh terminals/desktop/debian.sh "{host}" "{station}" "{digest}"\n')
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
    required = ({"AndroidManifest.xml", "classes.dex"} if name == APK else
                {"bootloader.bin", "partitions.bin", "firmware.bin", "firmware.sig", "update.pub"})
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if not required.issubset(archive.namelist()):
                raise ValueError()
    except zipfile.BadZipFile as exc:
        raise ValueError() from exc
    return data


def android_zip(apk):
    """Wrap the published bytes once, with a fixed name and timestamp for the catalog."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(zipfile.ZipInfo(APK), apk)
    return out.getvalue()


def install(app, host="", ca="", directory=PUBLISHED, *, ca_path=PUBLIC_CA):
    from aiohttp import web
    try:
        ip = catalog.address(host)
    except ValueError:
        ip = ""
    station = ("jarvis-" + ca[:16] + ".local"
               if ip and re.fullmatch("[0-9a-f]{64}", ca) else "")
    pem = b""
    if station:
        try:
            candidate = read_ca(ca_path)
            if hashlib.sha256(candidate).hexdigest() == ca:
                pem = candidate
        except (OSError, ValueError):
            pass
    slots = asyncio.Semaphore(2)

    def packages(requested):
        # A configured site must never silently downgrade to a generic browser kit.
        data = {name: kit(name, ip, station, pem if name in DESKTOP else b"")
                for name in KITS if requested in (name, "index.json")
                and (name not in DESKTOP or not station or pem)}
        if ip and ca:
            source = APK if requested == APK_ZIP else requested
            for name in NATIVE:
                if source not in (name, "index.json"):
                    continue
                try:
                    data[name] = native(directory / release_name(name, ip, ca), name)
                except (OSError, ValueError):
                    continue
            if APK in data and requested in (APK_ZIP, "index.json"):
                data[APK_ZIP] = android_zip(data[APK])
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
                                          for k, v in files.items()}, headers={
                                              "X-B1-Terminal": station, "X-B1-Terminal-CA": ca if pem else "",
                                              "Cache-Control":"no-store"})
            if name not in files:
                raise web.HTTPNotFound()
            mime = "application/vnd.android.package-archive" if name.endswith(".apk") else "application/zip"
            return web.Response(body=files[name], content_type=mime, headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
                "Cross-Origin-Resource-Policy": "same-origin",
            })

    for path in sorted(PATHS):
        app.router.add_get(path, serve, allow_head=False)
