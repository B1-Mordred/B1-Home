"""One device per encrypted USB package. No listening socket or host USB enumeration."""

import getpass
import json
import secrets
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import agent, rpc, vault
from . import catalog as c

ROOT = Path("/transfer")
PREFIX = b"B1-USB-1"
LIFETIME = 600


def issue(a):
    version = c.token(a["version"])
    blob = vault.read(agent.ARCHIVE / (version + ".bin"), "archive")
    manifest = json.loads((agent.ARCHIVE / (version + ".json")).read_bytes())
    public = agent.PUB.read_bytes()
    m = agent.verify(public, manifest, blob)
    if any(m[k] != a[k] for k in ("device", "binding", "sha", "version", "spec")):
        raise ValueError()
    if agent.credential(m["device"], m["binding"])["spec"] != m["spec"]:
        raise ValueError()
    now = int(time.time())
    for path in ROOT.glob("*.b1"):
        if path.stat().st_mtime < now - LIFETIME:
            path.unlink(missing_ok=True)
    if len(list(ROOT.glob("*.b1"))) >= 12:
        raise ValueError()
    receipt = secrets.token_hex(12)
    header = c.dump(dict(manifest=manifest, created=now, receipt=receipt)).encode()
    payload = (
        public + agent.make_key().sign(PREFIX + header) + len(header).to_bytes(4, "big") + header + blob
    )
    key = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    file = secrets.token_hex(12) + ".b1"
    rpc.save(ROOT / file, nonce + AESGCM(key).encrypt(nonce, payload, PREFIX))
    return dict(
        file=file,
        code=key.hex() + c.digest(public)[:32],
        receipt=c.digest(receipt.encode()),
        expires=now + LIFETIME,
    )


def unpack(raw, code):
    if len(code) != 64 or len(raw) > agent.LIMIT + 8192:
        raise ValueError()
    payload = AESGCM(bytes.fromhex(code[:32])).decrypt(raw[:12], raw[12:], PREFIX)
    public = payload[:32]
    if not secrets.compare_digest(c.digest(public)[:32], code[32:]):
        raise ValueError()
    n = int.from_bytes(payload[96:100], "big")
    if n > 4096:
        raise ValueError()
    header = payload[100 : 100 + n]
    Ed25519PublicKey.from_public_bytes(public).verify(payload[32:96], PREFIX + header)
    obj = json.loads(header)
    if not 0 <= time.time() - obj["created"] < LIFETIME:
        raise ValueError()
    blob = payload[100 + n :]
    m = agent.verify(public, obj["manifest"], blob)
    return m, blob, obj["receipt"]


def main():
    with open("/kit", "rb") as f:
        raw = f.read(agent.LIMIT + 8193)
    code = getpass.getpass("Paketcode von B1 (verdeckt) · ").strip()
    m, _, _ = unpack(raw, code)
    print(m["device"], m["spec"]["board"], m["version"], "SHA-256", m["sha"])
    if (
        input("Lasten getrennt, Firmware überschreiben und prüfen? Geräte-ID eingeben · ").strip()
        != m["device"]
    ):
        raise ValueError()
    m, blob, receipt = unpack(raw, code)
    if agent.program("flash", m, blob)["verified"] != m["sha"]:
        raise ValueError()
    print("Rückleseprüfung bestanden. Prüfcode für B1 ·", receipt)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("USB abgebrochen. Paket, Uhrzeit, Berechtigung und Board prüfen.") from None
