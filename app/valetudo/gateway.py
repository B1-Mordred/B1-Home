"""Private TLS broker and fail-closed Valetudo transport. No outgoing LAN client."""

import asyncio
import contextlib
import os
import secrets
import signal
import sys
import tempfile
import time
import zlib
from pathlib import Path

from ..nodes import rpc
from ..nodes.catalog import address, fields, token
from . import protocol as v
from . import registry

ROOT = Path("/broker")
ACCOUNTS = registry.ACCOUNTS
PORT = 8884
WATCH = 12
PREFIX = "valetudo/"
SIGNAL = "b1/presence/"


def enroll(device):
    if not sys.stdout.isatty():
        raise SystemExit("Lokales Terminal erforderlich.")
    try:
        data = registry.append(device, secrets.token_hex(32))
    except Exception:
        raise SystemExit("Neue Kennung, höchstens acht Roboter und Kontoschlüssel prüfen.") from None
    print("Einmalige Anzeige. Getrennt im Passwortmanager sichern.")
    print("Valetudo · Kennung", device, "· Benutzer robot-" + device, "· Passwort", data["robot"])
    print(
        "Nur für den separaten Anwesenheitsmelder · Benutzer signal-" + device, "· Passwort", data["signal"]
    )


def access(accounts, admin):
    passwords = ["b1-vacuum:" + admin]
    rules = ["user b1-vacuum", "topic read valetudo/+/#", "topic read b1/presence/+"]
    for path in sorted(set(v.COMMANDS.values())):
        rules.append("topic write valetudo/+/" + path + "/set")
    for dev, row in accounts.items():
        name = "robot-" + v.ident(dev)
        sensor = "signal-" + dev
        root = PREFIX + dev + "/"
        passwords += [name + ":" + token(row["robot"], 64), sensor + ":" + token(row["signal"], 64)]
        # Never grant a robot write access to any .../set or to the presence stream.
        rules += ["user " + name, "topic write " + root + "+", "topic write " + root + "+/+"]
        for meta in ("$format", "$name", "$datatype", "$retained", "$settable", "$unit"):
            rules.append("topic write " + root + "+/+/" + meta)
        for path in sorted(set(v.COMMANDS.values())):
            rules.append("topic read " + root + path + "/set")
        rules += ["user " + sensor, "topic write " + SIGNAL + dev]
    return [("\n".join(items) + "\n").encode() for items in (passwords, rules)]


class Gateway:
    def __init__(self, host, accounts, root=ROOT, port=PORT):
        if len(accounts) > 8:
            raise ValueError()
        self.host = address(host)
        self.root = root
        self.port = port
        self.links = {v.ident(dev): token(row["link"]) for dev, row in accounts.items()}
        self.accounts = accounts
        self.feeds = {dev: v.Feed() for dev in accounts}
        self.leases = {}
        self.online = False
        self.proc = None
        self.client = None
        self.admin = None
        self.pending_activation = False

    async def write_access(self, accounts):
        plain, rules = access(accounts, self.admin)
        with tempfile.TemporaryDirectory() as td:
            pw = Path(td) / "users"
            rpc.save(pw, plain)
            child = await asyncio.create_subprocess_exec(
                "mosquitto_passwd", "-U", str(pw), stdout=-3, stderr=-3
            )
            if await child.wait():
                raise ValueError()
            rpc.save(self.root / "acl", rules)
            rpc.save(self.root / "users", pw.read_bytes())

    async def broker(self, admin):
        from ..nodes.gate import certificates

        root = self.root
        # A browser-issued account required a working TLS listener. Do not
        # replace a lost trust anchor after a partial restore or bad mount.
        if (any("scope" in row for row in self.accounts.values())
                or any((root / name).exists() for name in ("acl", "users", "broker.conf"))):
            if any(not (root / name).is_file() or (root / name).is_symlink()
                   for name in ("ca.crt", "server.crt", "server.key")):
                raise ValueError("TLS-Identität aus der Valetudo-Sicherung wiederherstellen")
        certificates(root, self.host)
        self.admin = admin
        await self.write_access(self.accounts)
        rpc.save(
            root / "broker.conf",
            f"""listener {self.port} 0.0.0.0
cafile {root}/ca.crt
certfile {root}/server.crt
keyfile {root}/server.key
tls_version tlsv1.2
password_file {root}/users
acl_file {root}/acl
allow_anonymous false
use_username_as_clientid true
persistence false
queue_qos0_messages false
max_packet_size 1048576
max_inflight_messages 8
max_queued_messages 30
max_connections 20
memory_limit 67108864
log_dest none
""".encode(),
        )
        self.proc = await asyncio.create_subprocess_exec(
            "mosquitto", "-c", str(root / "broker.conf"), stdout=-3, stderr=-3
        )

    def connected(self, ok):
        self.online = ok
        self.leases.clear()
        for feed in self.feeds.values():
            feed.reset()

    def receive(self, topic, payload, retained):
        if not self.online:
            return
        if topic.startswith(SIGNAL):
            dev, path = topic[len(SIGNAL) :], "presence"
        elif topic.startswith(PREFIX):
            dev, _, path = topic[len(PREFIX) :].partition("/")
        else:
            return
        feed = self.feeds.get(dev)
        if not feed or path.endswith("/set") or path == "presence" and not topic.startswith(SIGNAL):
            return
        try:
            feed.ingest(path, payload, retained)
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            ArithmeticError,
            RecursionError,
            zlib.error,
        ):
            if path == "presence":
                feed.signal = None
            elif path == v.MAP:
                feed.values.pop("map", None)
                feed.reset_survey()
            elif path == v.SEGMENTS:
                feed.values.pop("segments", None)
            elif path == v.STATUS:
                feed.values.pop("state", None)
                feed.reset_survey()
            elif path == v.BATTERY:
                feed.values.pop("battery", None)
            elif path == v.DOCK:
                feed.put("dock", "error")
            elif path == "$nodes" or path.endswith("/$format"):
                feed.nodes.clear()
                feed.formats.clear()
                feed.clear_volume()
                feed.volume_writable = False

    async def start(self, _):
        import paho.mqtt.client as mqtt

        admin = secrets.token_hex(32)
        loop = asyncio.get_running_loop()
        watchdog = None
        try:
            await self.broker(admin)
            client = self.client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2, "b1-vacuum", clean_session=True, protocol=mqtt.MQTTv311
            )
            client.username_pw_set("b1-vacuum", admin)
            client.tls_set(ca_certs=str(self.root / "ca.crt"))

            def connected(m, _, flags, result, properties):
                if not result.is_failure:
                    m.subscribe([("valetudo/+/#", 0), (SIGNAL + "+", 0)])

            client.on_connect = connected
            client.on_subscribe = lambda m, u, mid, codes, props: loop.call_soon_threadsafe(
                self.connected, len(codes) == 2 and not any(code.is_failure for code in codes)
            )
            client.on_disconnect = lambda *_: loop.call_soon_threadsafe(self.connected, False)
            client.on_message = lambda m, u, msg: loop.call_soon_threadsafe(
                self.receive, msg.topic, msg.payload, msg.retain
            )
            client.reconnect_delay_set(1, 3)
            client.connect_async("127.0.0.1", self.port, keepalive=10)
            client.loop_start()
            for _ in range(120):
                if self.online or self.proc.returncode is not None:
                    break
                await asyncio.sleep(0.05)
            if not self.online:
                raise RuntimeError("Broker nicht bereit")
            watchdog = asyncio.create_task(self.watch())
            yield
        finally:
            if watchdog:
                watchdog.cancel()
                await asyncio.gather(watchdog, return_exceptions=True)
            for dev in list(self.leases):
                with contextlib.suppress(Exception):
                    self.stop(dev)
            if self.client:
                await asyncio.sleep(0.15)
                self.client.disconnect()
                await asyncio.to_thread(self.client.loop_stop)
            self.connected(False)
            if self.proc:
                with contextlib.suppress(ProcessLookupError):
                    self.proc.terminate()
                await self.proc.wait()
            self.admin = None

    def send(self, dev, path, value):
        if not self.online or not self.client.is_connected():
            raise ValueError()
        if self.client.publish(PREFIX + dev + "/" + path, value, qos=0, retain=False).rc:
            raise ValueError()

    def stop(self, dev):
        feed = self.feeds[dev]
        feed.ticket = secrets.token_hex(16)
        feed.volume_ticket = secrets.token_hex(16)
        self.leases.pop(dev, None)
        if not feed.online:
            raise ValueError()
        self.send(dev, v.BASIC + "/set", "STOP")

    async def watch(self):
        while True:
            await asyncio.sleep(1)
            if self.proc is not None and self.proc.returncode is not None:
                # The RPC server handles SIGTERM, drains leases and exits. A
                # container restart policy can then bring up a clean broker.
                self.connected(False)
                signal.raise_signal(signal.SIGTERM)
                return
            for dev, (run, until, auto) in list(self.leases.items()):
                view = self.feeds[dev].view()
                if (
                    time.monotonic() >= until
                    or not view["ready"]
                    or auto
                    and (view["away"] is not True or view["call"] is not False)
                ):
                    with contextlib.suppress(ValueError):
                        self.stop(dev)

    def published(self):
        # A registry write can survive a lost RPC reply or failed ACL reload.
        # Until activation catches up, reserve the sources of those accounts
        # too. An unreadable store must not release a source for another peer.
        if not self.pending_activation:
            return self.accounts
        stored = registry.accounts()
        if any(stored.get(k) != old for k, old in self.accounts.items()):
            raise ValueError()
        return stored

    async def activate(self, dev, scope, source):
        # Also allows a deliberate connection check to finish a registration
        # whose reply was lost. Never rotate existing credentials or feeds.
        if self.leases or not self.online or not self.admin or self.proc.returncode is not None:
            raise ValueError()
        stored = registry.accounts()
        row = stored[dev]
        if (row.get("scope") != scope or row.get("source") != source
                or any(stored.get(k) != old for k, old in self.accounts.items())):
            raise ValueError()
        updated = {**self.accounts, dev: row}
        await self.write_access(updated)
        self.proc.send_signal(signal.SIGHUP)
        self.accounts = updated
        self.pending_activation = len(stored) != len(updated)
        self.feeds[dev] = v.Feed()
        self.links[dev] = row["link"]

    async def request(self, op, a):
        if op == "reservations" and not a:
            return {"reservations": {row["source"]: row["scope"] for row in self.published().values()
                                     if "source" in row}}
        if op == "discover":
            if a or not self.online:
                raise ValueError()
            devices = []
            for dev, feed in self.feeds.items():
                status = feed.view()
                item = dict(device=dev, online=status["ready"], actions=status["actions"])
                if "scope" in self.accounts[dev]:
                    item["scope"] = self.accounts[dev]["scope"]
                    item["source"] = self.accounts[dev]["source"]
                devices.append(item)
            for dev, row in self.published().items():
                if dev not in self.feeds and "scope" in row:
                    devices.append(dict(device=dev, online=False, actions=[],
                                        scope=row["scope"], source=row["source"]))
            return {"devices": devices}
        if op == "setup":
            from cryptography import x509
            from cryptography.hazmat.primitives.serialization import Encoding

            if a or not self.online:
                raise ValueError()
            ca = x509.load_pem_x509_certificate((self.root / "ca.crt").read_bytes())
            return dict(host=self.host, port=self.port, ca=ca.public_bytes(Encoding.PEM).decode("ascii"))
        dev = v.ident(a["device"])
        if op == "register":
            fields(a, ("device", "robot", "scope", "source", "until"))
            scope, source = token(a["scope"], 64), token(a["source"], 64)
            if (not self.online or self.leases or dev in self.accounts
                    or not 0 < a["until"] - time.monotonic() <= 5):
                raise ValueError()
            self.pending_activation = True
            if await rpc.call(registry.SERVICE, "register", **a) != {"added": True}:
                raise ValueError()
            await self.activate(dev, scope, source)
            return {"added": True}
        if op == "checkPair" and dev not in self.accounts:
            await self.activate(dev, token(a["scope"], 64), token(a["source"], 64))
        link = self.links[dev]
        if op in ("pair", "checkPair"):
            if not self.online:
                raise ValueError()
            account = self.accounts[dev]
            if "scope" in account and (
                a.get("scope") != account["scope"] or a.get("source") != account["source"]
                or not self.feeds[dev].view()["ready"]
            ):
                raise ValueError()
            if a.get("source") is not None:
                token(a["source"], 64)
                if any(k != dev and row.get("source") == a["source"] for k, row in self.published().items()):
                    raise ValueError()
                view = self.feeds[dev].view()
                return {"link": link, "fresh": view["ready"], "connection": view["connection"]}
            return {"link": link}
        if not secrets.compare_digest(link, a["link"]):
            raise ValueError()
        feed = self.feeds[dev]
        if op == "stop":
            self.stop(dev)
            return {}
        if not self.online:
            raise ValueError()
        if op == "view":
            return feed.view(a.get("map") is True)
        if op in ("renew", "release"):
            run, _, auto = self.leases[dev]
            if token(a["run"]) != run:
                raise ValueError()
            if op == "release":
                del self.leases[dev]
            else:
                self.leases[dev] = (run, time.monotonic() + WATCH, auto)
            return {}
        if op == "volume":
            fields(a, ("device", "link", "until", "basis", "value"))
            snap = feed.view()
            if not 0 < a["until"] - time.monotonic() <= 4 or a["basis"] != snap["volumeBasis"]:
                raise ValueError()
            path, value = v.wire("volume", a["value"], snap)
            feed.volume_ticket = secrets.token_hex(16)
            self.send(dev, path, value)
            return {"seq": snap["seq"]["volume"]}
        if op != "send" or not 0 < a["until"] - time.monotonic() <= 4:
            raise ValueError()
        snap = feed.view()
        if a["basis"] != snap["basis"]:
            raise ValueError()
        action = a["action"]
        if action == "volume":
            raise ValueError()
        path, value = v.wire(action, a["arg"], snap)
        if a["auto"] and (
            snap["away"] is not True
            or snap["call"] is not False
            or snap["state"] != "docked"
            or (snap["battery"] or 0) < 50
            or snap["dock"] not in (None, "idle")
            or action not in ("mode", "room", "zone")
        ):
            raise ValueError()
        if action in v.STARTS:
            if dev in self.leases:
                raise ValueError()
            run = token(a["run"])
        feed.ticket = secrets.token_hex(16)
        self.send(dev, path, value)
        if action in v.STARTS:
            self.leases[dev] = (run, time.monotonic() + WATCH, a["auto"])
        if action in ("stop", "pause", "home"):
            self.leases.pop(dev, None)
        return {"seq": snap["seq"]}


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == "add":
        enroll(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "remove" and sys.stdout.isatty():
        with registry.exclusive():
            (ACCOUNTS / v.ident(sys.argv[2])).unlink()
        print("Zugänge für Roboter und Melder entfernt.")
    else:
        gate = Gateway(os.environ["B1_IOT_ADDRESS"], registry.accounts())
        asyncio.run(rpc.serve("vacuum", gate.request, gate.start))
