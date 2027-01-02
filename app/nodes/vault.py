"""Separate local wrapping keys for wireless settings, the registry, signing and USB payloads."""

import getpass
import json
import os
import sys
from pathlib import Path
from . import rpc

KEYS = Path("/device-keys")


def cipher(kind):
    # Protocol checks in the web image never open the device key store.
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM((KEYS / kind).read_bytes())


def put(path, kind, raw):
    nonce = os.urandom(12)
    rpc.save(path, nonce + cipher(kind).encrypt(nonce, raw, (kind + "/" + path.name).encode()))


def read(path, kind):
    raw = path.read_bytes()
    return cipher(kind).decrypt(raw[:12], raw[12:], (kind + "/" + path.name).encode())


if __name__ == "__main__":
    os.umask(0o077)
    kinds = ("registry", "archive", "signer", "wifi")
    if any((KEYS / k).exists() for k in kinds) and not all((KEYS / k).exists() for k in kinds):
        raise SystemExit("Schlüsselsatz unvollständig. Aus separater Sicherung wiederherstellen.")
    for k in kinds:
        if not (KEYS / k).exists():
            rpc.save(KEYS / k, os.urandom(32))
        cipher(k)
    if sys.argv[1:] == ["lan"]:
        print("Geräteschlüssel bereit. Das LAN-Profil benötigt keine WLAN-Daten.")
        raise SystemExit(0)
    if not os.isatty(0):
        raise SystemExit("Interaktives Terminal erforderlich.")
    ssid = getpass.getpass("WLAN-Name (verdeckt) · ")
    pw = getpass.getpass("WLAN-Passwort · ")
    if pw != getpass.getpass("WLAN-Passwort wiederholen · "):
        raise SystemExit("Passwörter weichen ab.")
    if (
        not 1 <= len(ssid.encode()) <= 32
        or not 8 <= len(pw.encode()) <= 63
        or any(ord(a) < 32 for a in ssid + pw)
        or "$" + "{" in ssid + pw
    ):
        raise SystemExit("WLAN-Eingaben prüfen.")
    put(Path("/wireless/wifi.json"), "wifi", json.dumps(dict(ssid=ssid, password=pw)).encode())
    print("WLAN-Profil lokal verschlüsselt. Geänderte Zugangsdaten erfordern neue Firmware.")
