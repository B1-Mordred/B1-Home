"""Build a native terminal for this B1 and make only its public package downloadable."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.terminal_downloads import KITS, NATIVE, native, release_name


def esp_package(folder, build, key):
    image = build / "firmware.bin"
    sig = folder / "firmware.sig"
    public = folder / "update.pub"
    update = ROOT / "terminals/esp32/update.sh"
    subprocess.run(["sh", update, "sign", key, image, sig], check=True)
    subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", public], check=True)
    subprocess.run(["sh", update, "verify", public, image, sig], check=True)
    path = folder / "JARVIS-ESP32-S3.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for item in (build / "bootloader.bin", build / "partitions.bin", image, sig, public, update):
            z.write(item, item.name)
        z.write(ROOT / "docs/TERMINALS.md", "Anleitung.md")
        z.writestr("INSTALLIEREN.txt", """ESP32-S3 N8R8 mit ST7789. Pinbelegung in Anleitung.md prüfen.
Öffentlichen Schlüssel mit dem separat von B1 erhaltenen Schlüssel vergleichen.
USB-Port prüfen, bisherige Firmware sichern und nur auf einem leeren Board
mit passendem Flashlayout die Erstinstallation ausführen.

sh update.sh verify update.pub firmware.bin firmware.sig
python3 -m esptool --chip esp32s3 --port /dev/ttyUSB0 write_flash 0x0 bootloader.bin 0x8000 partitions.bin 0x10000 firmware.bin

Die Signatur gilt für firmware.bin. Vor der ersten Installation auch die
SHA-256-Prüfsumme des gesamten ZIPs mit dem Wert direkt auf B1 vergleichen.
Für spätere Updates nur die signierte Anwendung mit update.sh flash einspielen.
""")
    return path


def build(platform, key):
    local = ROOT / ".local"
    ca = local / "terminal-tls/ca.crt"
    if (ca.parent / "discovery/ca.crt").is_file():
        ca = ca.parent / "discovery/ca.crt"
    host = (local / "terminal-link/address").read_text().strip()
    name = "JARVIS.apk" if platform == "android" else "JARVIS-ESP32-S3.zip"
    digest = hashlib.sha256(ca.read_bytes()).hexdigest()
    station = "jarvis-" + digest[:16] + ".local"
    if (local / "terminal-link/name").read_text() != station:
        raise ValueError("Aktiven Terminaldienst und öffentliche CA prüfen")
    filename = release_name(name, host, digest)
    target = local / "terminal-downloads"
    if local.is_symlink() or target.is_symlink() or key.resolve().is_relative_to(target.resolve()):
        raise ValueError("Getrennte, lokale Schlüsselablage erforderlich")
    target.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        if platform == "android":
            artifact = folder / name
            subprocess.run(["sh", ROOT / "terminals/android/build.sh", host, ca, key, artifact], check=True)
        else:
            for entry in KITS[NATIVE[name]]:
                out = folder / entry
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / "terminals" / entry, out)
            project = folder / "esp32"
            subprocess.run([sys.executable, folder / "provision.py", host, ca, project / "src", "esp32"], check=True)
            subprocess.run(["pio", "run"], cwd=project, check=True)
            artifact = esp_package(folder, project / ".pio/build/station", key)
        data = native(artifact, name)
        if release_name(name, host, hashlib.sha256(ca.read_bytes()).hexdigest()) != filename:
            raise ValueError("Quellen oder CA während des Baus geändert")
        with tempfile.NamedTemporaryFile(dir=target, delete=False) as pending:
            pending.write(data)
        os.replace(pending.name, target / filename)
        print(f"{name} · SHA-256 {hashlib.sha256(data).hexdigest()}")
        print(f"Im LAN vor der Anmeldung verfügbar unter https://{station}:8843/terminal-apps/{name}")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("android", "esp32"))
    parser.add_argument("key", type=Path, help="Android-Keystore (.p12) oder privater ESP-Signaturschlüssel")
    args = parser.parse_args()
    build(args.platform, args.key.resolve(strict=True))
