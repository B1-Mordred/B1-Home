"""Optional stdin bridge for a trusted local sensor. Never invent or replay readings."""

import json
import sys

from paho.mqtt import publish

from . import protocol as v
from .gateway import ACCOUNTS, PORT, ROOT, SIGNAL


def publish_sample(dev, password, record, ca, port=PORT):
    publish.single(
        SIGNAL + v.ident(dev),
        v.dump(record),
        qos=0,
        retain=False,
        hostname="127.0.0.1",
        port=port,
        keepalive=10,
        auth={"username": "signal-" + dev, "password": password},
        tls={"ca_certs": str(ca)},
    )


def main():
    from ..nodes import vault

    dev = v.ident(sys.argv[1])
    password = json.loads(vault.read(ACCOUNTS / dev, "valetudo"))["signal"]
    previous = 0
    while raw := sys.stdin.buffer.readline(513):
        if len(raw) > 512:
            raise ValueError()
        record = v.sample(raw, previous)
        publish_sample(dev, password, record, ROOT / "ca.crt")
        previous = record["ts"]


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - keep credentials and sensor input out of stderr
        raise SystemExit(
            "Melder angehalten. Kennung, aktuellen Messwert, Uhrzeit und Broker prüfen."
        ) from None
