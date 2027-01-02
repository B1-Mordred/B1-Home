"""Networkless build and isolated USB workers. Only the latter sees one approved serial port."""

import asyncio
import contextlib
import io
import json
import os
import secrets
import signal
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from . import catalog as c, firmware, rpc, vault

WORK = Path("/tmp/forge")
KEY = Path("/signer/device.ed25519")
PUB = Path("/trust/device.pub")
ARCHIVE = Path("/releases")
GRANTS = Path("/registry")
PORT = "/dev/b1esp"
WIFI = Path("/wireless/wifi.json")
LIMIT = 4 * 1024**2


def make_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if not KEY.exists():
        if PUB.exists():
            raise ValueError("Signaturschlüssel fehlt")
        vault.put(KEY, "signer", Ed25519PrivateKey.generate().private_bytes_raw())
    key = Ed25519PrivateKey.from_private_bytes(vault.read(KEY, "signer"))
    raw = key.public_key().public_bytes_raw()
    if PUB.exists() and PUB.read_bytes() != raw:
        raise ValueError("Signaturschlüssel passt nicht")
    rpc.save(PUB, raw)
    return key


def signed(key, device, profile, version, binding, blob):
    if not 8192 <= len(blob) <= LIMIT:
        raise ValueError()
    body = dict(
        device=c.ident(device),
        version=c.token(version),
        spec=c.profile(profile),
        binding=c.token(binding),
        sha=c.digest(blob),
        size=len(blob),
        stamp=int(time.time()),
    )
    return dict(body, signature=key.sign(c.dump(body).encode()).hex())


def verify(public, manifest, blob):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    m = dict(manifest)
    signature = bytes.fromhex(m.pop("signature"))
    Ed25519PublicKey.from_public_bytes(public).verify(signature, c.dump(m).encode())
    if not 8192 <= len(blob) <= LIMIT or m["size"] != len(blob) or m["sha"] != c.digest(blob):
        raise ValueError()
    c.ident(m["device"])
    c.token(m["version"])
    c.token(m["binding"])
    if c.profile(m["spec"]) != m["spec"]:
        raise ValueError()
    return m


def identity(esp):
    chip = {"ESP32": "esp32dev", "ESP32-C3": c.XIAO, "ESP8266": "nodemcuv2"}[esp.CHIP_NAME]
    mac = bytes(esp.read_mac("BASE_MAC"))
    if len(mac) != 6 or mac in (bytes(6), b"\xff" * 6):
        raise ValueError()
    return dict(device=c.ident("esp-" + mac.hex()), board=chip)


def serial(op, a):
    m = blob = None

    if op not in ("flash", "probe"):
        raise ValueError()
    if op == "flash":
        version = c.token(a["version"])
        path = ARCHIVE / version
        blob = vault.read(path.with_suffix(".bin"), "archive")
        manifest = json.loads(path.with_suffix(".json").read_bytes())
        m = verify(PUB.read_bytes(), manifest, blob)
        if any(m[k] != a[k] for k in ("device", "binding", "sha", "version", "spec")):
            raise ValueError()
    return program(op, m, blob)


def program(op, m, blob):
    import esptool

    if op not in ("flash", "probe"):
        raise ValueError()
    # Do not reconnect between the identity check and the flash.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        esp = esptool.detect_chip(port=PORT, connect_attempts=3)
        try:
            detected = identity(esp)
            if op == "probe":
                return detected
            if detected != {"device": m["device"], "board": m["spec"]["board"]}:
                raise ValueError()
            esp = esp.run_stub()
            esptool.attach_flash(esp)
            if esptool.detect_flash_size(esp) not in ("4MB", "8MB", "16MB"):
                raise ValueError("Flashgröße")
            # No --force, no security settings, no erase-all, no arbitrary offsets.
            esptool.write_flash(esp, [(0, blob)])
            esptool.verify_flash(esp, [(0, blob)])
            return dict(detected, verified=m["sha"])
        finally:
            try:
                esp.hard_reset()
            finally:
                esp._port.close()


async def usb(op, a):
    return await asyncio.to_thread(serial, op, a)


def compile_image(config, generate=False, *, synthetic=False):
    import yaml

    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(mode=0o700)
    try:
        env = os.environ.copy()
        if "esp8266" in config and env.get("B1_ESP_OFFLINE") == "1":
            from . import offline
            env["PLATFORMIO_CACHE_DIR"] = offline.prepare(WORK)
        path = WORK / "device.yaml"
        if config["esphome"].get("includes") == ["znp_bridge.h"]:
            shutil.copyfile(Path(__file__).with_name("znp_bridge.h"), WORK / "znp_bridge.h")
        rpc.save(path, yaml.safe_dump(config, sort_keys=False, allow_unicode=True).encode())
        sink = WORK / "prepare.log"
        with sink.open("wb") if synthetic else open(os.devnull, "wb") as stream:
            proc = subprocess.Popen(
                ["esphome", "compile", *(["--only-generate"] if generate else []), str(path)],
                cwd=WORK,
                env=env,
                stdout=stream,
                stderr=stream,
                start_new_session=True,
            )
        try:
            if proc.wait(timeout=1650) != 0:
                if synthetic:
                    print(sink.read_bytes()[-6000:].decode(errors="replace"), file=sys.stderr)
                raise ValueError("ESPHome")
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
        if generate:
            return b""
        file = "firmware.factory.bin" if "esp32" in config else "firmware.bin"
        files = list((WORK / "build").rglob(file))
        if len(files) != 1:
            raise ValueError("Firmware fehlt oder mehrdeutig")
        return files[0].read_bytes()
    finally:
        shutil.rmtree(WORK, ignore_errors=True)


def credential(device, binding):
    row = json.loads(vault.read(GRANTS / c.ident(device), "registry"))
    if row["binding"] != c.token(binding):
        raise ValueError()
    return row


def build(a):
    device = c.ident(a["device"])
    s = c.profile(a["spec"])
    binding = c.token(a["binding"])
    v = secrets.token_hex(16)
    row = credential(device, binding)
    if row["spec"] != s:
        raise ValueError()
    if len(list(ARCHIVE.glob("*.json"))) >= 256:
        raise ValueError()
    wifi = None if s.get("gateway") == "w5500" else json.loads(vault.read(WIFI, "wifi"))
    config = firmware.render(device, s, v, row, wifi)
    key = make_key()
    raw = compile_image(config)
    if row != credential(device, binding):
        raise ValueError()
    manifest = signed(key, device, s, v, binding, raw)
    verify(PUB.read_bytes(), manifest, raw)
    vault.put(ARCHIVE / (v + ".bin"), "archive", raw)
    rpc.save(ARCHIVE / (v + ".json"), manifest)
    return manifest


async def builder(op, a):
    if op == "portable":
        from .portable import issue
        return await asyncio.to_thread(issue, a)
    if op == "build":
        return await asyncio.to_thread(build, a)
    if op == "purge":
        for path in ARCHIVE.glob("*.json"):
            r = json.loads(path.read_bytes())
            if r["device"] == c.ident(a["device"]) and r["binding"] == c.token(a["binding"]):
                path.with_suffix(".bin").unlink(missing_ok=True)
                path.unlink()
        return dict(ok=True)
    raise ValueError()


def prepare(generate=False):
    """Populate caches with every driver, exclusively using disposable test credentials."""
    from .gate import certificates

    with tempfile.TemporaryDirectory() as root:
        ca, fp = certificates(Path(root), "192.168.65.2")
        standard = [part for part in c.PARTS if part != "ir"]
        variants = [(b, standard.copy(), {}) for b in c.BOARDS]
        variants += [("esp32dev", ["ir"], {}), (c.XIAO, ["ir"], {})]
        variants += [("esp32dev", ["ir"], dict(gateway=kind)) for kind in c.GATEWAYS]
        for board, parts, extra in variants:
            if board == "nodemcuv2":
                parts.remove("signal")
            config = firmware.render(
                "esp-123456abcdef",
                dict(board=board, parts=parts, **extra),
                "a" * 32,
                dict(ca=ca, fingerprint=fp, host="192.168.65.2", password="a" * 64),
                dict(ssid="Synthetisch", password="test_only"),
            )
            raw = compile_image(config, generate, synthetic=True)
            if not generate and not 8192 <= len(raw) <= LIMIT:
                raise ValueError()
            print(
                "JARVIS 6.5 · "
                + board + (" · Gateway " + extra["gateway"] if extra else "")
                + (
                    " · ESPHome-Konfiguration"
                    if generate
                    else " · Firmware kompiliert · " + str(len(raw)) + " Byte"
                ),
                flush=True,
            )


if __name__ == "__main__":
    os.umask(0o077)
    mode = sys.argv[1]
    if mode in ("prepare", "validate"):
        prepare(mode == "validate")
    elif mode in ("build", "usb"):
        asyncio.run(rpc.serve(mode, builder if mode == "build" else usb))
    else:
        raise SystemExit(2)
