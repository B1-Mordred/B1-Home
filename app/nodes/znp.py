"""Private Zigbee2MQTT deployment. Separate from the ESP and telemetry broker."""
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
import time

from . import catalog as c, rpc
from .zigbee import decode, inventory

HOST = "172.30.65.2"
BASE = "zigbee2mqtt"
ROOT = Path("/setup")
ADMIN = Path("/operator")
BRIDGE = BASE + "/bridge/"


def devices(path):
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError()
    with path.open("rb") as f:
        rows = decode(f.read(131073), 131072)
    if not isinstance(rows, list) or len(rows) > 128:
        raise ValueError()
    seen = set()
    for row in rows:
        ident = row["id"]
        if (row["via"] != "zigbee" or not re.fullmatch("0x[0-9a-f]{16}", ident)
                or row["name"] != ident or ident in seen):
            raise ValueError()
        seen.add(ident)
    return rows


def acl(rows):
    # The coordinator publishes the inventory. Only the local, short-lived
    # operator client can request a join. Device control is a third identity.
    lines = ["user coordinator", f"topic readwrite {BASE}/#",
             "user operator", f"topic read {BRIDGE}devices", f"topic read {BRIDGE}state",
             f"topic write {BRIDGE}request/permit_join", f"topic read {BRIDGE}response/permit_join",
             "user jarvis", f"topic read {BRIDGE}devices", f"topic read {BRIDGE}state"]
    for row in rows:
        topic = BASE + "/" + row["name"]
        lines += [f"topic read {topic}", f"topic read {topic}/availability", f"topic write {topic}/get"]
        if row["profile"] in ("light", "plug", "relay", "fan", "appliance") or row.get("adjust") in (
            "position", "setpoint"
        ):
            lines.append(f"topic write {topic}/set")
    return ("\n".join(lines) + "\n").encode()


def refresh(root):
    rpc.save(root / "broker/acl", acl(devices(root / "client/devices.json")))


def setup(root, address):
    from .gate import certificates
    address = c.address(address)
    if any(root.iterdir()):
        raise ValueError("Bereits eingerichtet")
    for folder in ("broker", "client", "operator", "data"):
        (root / folder).mkdir(mode=0o700)
    broker = root / "broker"
    ca, _ = certificates(broker, HOST)
    keys = {user: secrets.token_hex(32) for user in ("coordinator", "jarvis", "operator")}
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "users"
        rpc.save(source, "".join(f"{u}:{k}\n" for u, k in keys.items()).encode())
        subprocess.run(["mosquitto_passwd", "-U", str(source)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        rpc.save(broker / "users", source.read_bytes())
    for directory, user in (("operator", "operator"), ("client", "jarvis")):
        rpc.save(root / directory / "ca.crt", ca.encode())
        rpc.save(root / directory / "account.json", dict(host=HOST, user=user, password=keys[user], base=BASE))
    rpc.save(root / "client/devices.json", [])
    refresh(root)
    rpc.save(broker / "broker.conf", b"""listener 8883 0.0.0.0
certfile /broker/server.crt
keyfile /broker/server.key
tls_version tlsv1.2
password_file /broker/users
acl_file /broker/acl
allow_anonymous false
use_username_as_clientid true
persistence false
max_packet_size 2097152
max_connections 10
log_dest none
""")
    # JSON is a YAML subset. Z2M owns only /app/data and may rewrite this file
    # to persist its generated network identity. Never regenerate it on restart.
    rpc.save(root / "data/ca.crt", ca.encode())
    rpc.save(root / "data/configuration.yaml", dict(
        version=5, serial=dict(port=f"tcp://{address}:{c.ZNP_PORT}", adapter="zstack", baudrate=115200, rtscts=False),
        mqtt=dict(base_topic=BASE, server=f"mqtts://{HOST}:8883", user="coordinator", password=keys["coordinator"],
                  ca="/app/data/ca.crt", reject_unauthorized=True),
        homeassistant=dict(enabled=False), frontend=dict(enabled=False), availability=dict(enabled=True),
        advanced=dict(network_key="GENERATE", pan_id="GENERATE", ext_pan_id="GENERATE",
                      log_level="warning", log_output=["console"]),
        ota=dict(disable_automatic_update_check=True),
    ))
    rpc.save(root / "configured", b"1\n")


def operate(action, seconds=None, directory=ADMIN):
    import paho.mqtt.client as mqtt
    if action not in ("list", "join") or (action == "join" and seconds not in ("0", "60", "120")):
        raise ValueError()
    cfg = json.loads((directory / "account.json").read_bytes())
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.username_pw_set("operator", cfg["password"])
    client.tls_set_context(ssl.create_default_context(cafile=str(directory / "ca.crt")))
    transaction = secrets.token_hex(12)
    messages = {}
    sent = False

    def receive(_, __, msg):
        if msg.topic == BRIDGE + "state":
            messages["online"] = decode(msg.payload, 1024)["state"] == "online"
        elif msg.topic == BRIDGE + "devices" and action == "list":
            messages["devices"] = inventory(msg.payload)
        elif msg.topic == BRIDGE + "response/permit_join" and sent and not msg.retain:
            reply = decode(msg.payload, 4096)
            if reply.get("transaction") == transaction:
                if reply["status"] != "ok" or reply["data"]["time"] != int(seconds):
                    raise ValueError()
                messages["accepted"] = True

    client.on_message = receive
    client.connect_timeout = 4
    client.connect(HOST, 8883, keepalive=30)
    try:
        until = time.monotonic() + 10
        while not client.is_connected():
            if time.monotonic() > until or client.loop(timeout=.2):
                raise ValueError()
        topic = "devices" if action == "list" else "response/permit_join"
        if client.subscribe([(BRIDGE + "state", 0), (BRIDGE + topic, 0)])[0]:
            raise ValueError()
        while time.monotonic() < until:
            if client.loop(timeout=.2) or messages.get("online") is False:
                raise ValueError()
            if not messages.get("online"):
                continue
            if action == "list":
                if "devices" in messages:
                    return messages["devices"]
            elif not sent:
                payload = c.dump(dict(time=int(seconds), transaction=transaction))
                if client.publish(BRIDGE + "request/permit_join", payload, qos=0, retain=False).rc:
                    raise ValueError()
                sent = True
            elif messages.get("accepted"):
                return
        raise TimeoutError()
    finally:
        client.disconnect()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        op = sys.argv[1]
        if op == "setup":
            setup(ROOT, sys.argv[2])
        elif op == "refresh":
            refresh(ROOT)
        elif op == "list":
            rows = operate(op)
            print(len(rows), "unterstützte Geräte")
            for ieee, (name, fields) in rows.items():
                print(ieee, name, ", ".join(sorted(fields.values())) or "Profil prüfen")
        elif op == "join":
            operate(op, sys.argv[2])
            print("Anlernfenster bestätigt ·", sys.argv[2], "Sekunden")
        else:
            raise ValueError()
    except Exception:
        raise SystemExit("Gateway nicht bestätigt. Einrichtung, Berechtigungen und Verbindung prüfen. "
                         "Ein Anlernfenster kann bereits offen sein.") from None
