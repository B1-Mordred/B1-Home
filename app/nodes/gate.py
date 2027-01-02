"""One private TLS listener. Only a scoped, non-retained subset reaches the desk."""

import asyncio
import collections
import contextlib
import ipaddress
import hashlib
import json
import os
import secrets
import time
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from . import catalog as c, rpc, vault


def certificates(root, host, *, terminal=False):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

    c.address(host)
    ca_file, key_file, crt_file = [root / f for f in ("ca.crt", "server.key", "server.crt")]
    pem = serialization.Encoding.PEM
    if not any(p.exists() for p in (ca_file, key_file, crt_file)):
        ca, server = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
        now = datetime.now(timezone.utc)

        def name(x):
            return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, x)])

        issuer = name("B1 local node CA")

        def cert(subject, key, is_ca):
            b = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(issuer)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=3650))
                .add_extension(
                    x509.BasicConstraints(ca=is_ca, path_length=0 if is_ca else None), critical=True
                )
                .add_extension(
                    x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
                )
                .add_extension(
                    x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False
                )
            )
            if is_ca:
                # Strict TLS clients require the CA's path length to be backed by keyCertSign.
                b = b.add_extension(
                    x509.KeyUsage(
                        digital_signature=False, content_commitment=False,
                        key_encipherment=False, data_encipherment=False,
                        key_agreement=False, key_cert_sign=True, crl_sign=False,
                        encipher_only=None, decipher_only=None,
                    ),
                    critical=True,
                )
            if not is_ca:
                b = b.add_extension(
                    x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
                )
                b = b.add_extension(
                    x509.SubjectAlternativeName(
                        [
                            x509.DNSName(host),
                            *([x509.DNSName(terminal_name)] if terminal else []),
                            x509.IPAddress(ipaddress.ip_address(host)),
                            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                        ]
                    ),
                    critical=False,
                )
            return b.sign(ca, hashes.SHA256()).public_bytes(pem)

        ca_bytes = cert(issuer, ca, True)
        terminal_name = "jarvis-" + hashlib.sha256(ca_bytes).hexdigest()[:16] + ".local"
        rpc.save(ca_file, ca_bytes)
        rpc.save(
            key_file,
            server.private_bytes(
                pem, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()
            ),
        )
        rpc.save(crt_file, cert(name(host), server, False))
        # The CA private key is deliberately not retained.
    leaf = x509.load_pem_x509_certificate(crt_file.read_bytes())
    if terminal:
        # A terminal has a stable DNS identity. Broker IP checks remain strict.
        name = "jarvis-" + hashlib.sha256(ca_file.read_bytes()).hexdigest()[:16] + ".local"
        if name not in leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName):
            raise ValueError("Terminalname stimmt nicht mit Zertifikat überein")
    elif leaf.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value != host:
        raise ValueError("Broker-Adresse geändert")
    return ca_file.read_text(), leaf.fingerprint(
        hashes.SHA1()
    ).hex()  # ESP8266 TLS certificate pin format


class Gate:
    def __init__(self, host, root=Path("/broker"), registry=Path("/registry")):
        self.root = root
        self.registry = registry
        self.host = c.address(host)
        self.ca, self.fp = certificates(root, host)
        self.devices = {}
        for path in registry.glob("esp-*"):
            row = json.loads(vault.read(path, "registry"))
            if (row["ca"], row["fingerprint"], row["host"]) != (self.ca, self.fp, self.host):
                raise ValueError()
            c.token(row["binding"])
            c.token(row["password"], 64)
            self.devices[c.ident(path.name)] = row
        self.proc = self.client = None
        self.online = False
        self.rows = {}
        from .ir_wire import Exchanges
        self.infrared = Exchanges()
        self.seen = collections.defaultdict(lambda: collections.deque(maxlen=64))
        self.generation = 0
        # The minimal terminal image shares only certificates(), never the broker.
        from .telemetry import Receivers
        self.telemetry = Receivers(registry)

    def receive(self, generation, topic, raw, retained):
        if generation != self.generation or not self.online or len(raw) > 2048:
            return
        bits = topic.split("/")
        if len(bits)==5:
            with contextlib.suppress(ValueError,TypeError,KeyError,OverflowError,RecursionError):
                self.telemetry.receive(bits,raw,retained)
            return
        if retained or len(bits) != 3 or bits[0] != "b1" or bits[1] not in self.devices:
            return
        _, device, kind = bits
        if kind == "status":
            if raw != b"online":
                self.rows.pop(device, None)
                self.infrared.reset(device)
            return
        if kind == "ir":
            if self.devices[device]["spec"]["parts"] == ["ir"]:
                with contextlib.suppress(ValueError, TypeError, KeyError, OverflowError, RecursionError):
                    self.infrared.receive(device, json.loads(raw))
            return
        if kind != "state":
            return
        try:
            frame = c.sample(self.devices[device]["spec"], json.loads(raw))
            if frame["n"] in self.seen[device]:
                return
            self.seen[device].append(frame["n"])
            self.rows[device] = (time.monotonic(), frame, False)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self.rows.pop(device, None)

    def connected(self, generation, value):
        if generation == self.generation:
            self.online = value
            self.infrared.reset()
            self.telemetry.clear()
            self.rows.clear()

    async def down(self):
        self.online = False
        self.generation += 1
        self.infrared.reset()
        self.rows.clear()
        if self.client:
            self.client.disconnect()
            await asyncio.to_thread(self.client.loop_stop)
            self.client = None
        if self.proc:
            with contextlib.suppress(ProcessLookupError):
                self.proc.terminate()
            await self.proc.wait()
            self.proc = None

    async def restart(self):
        import paho.mqtt.client as mqtt

        await self.down()
        root = self.root
        admin = secrets.token_hex(32)
        passwd = root / "users"
        data = ["b1-gate:" + admin]
        acl = ["user b1-gate", "topic read b1/+/state", "topic read b1/+/status", "topic write b1/+/cmd"]
        topics=["b1/+/ir","homeassistant/sensor/+/+/config","homeassistant/binary_sensor/+/+/config","b1/sensors/+/+/state"]
        acl.extend("topic read "+topic for topic in topics)
        self.telemetry.setup(data,acl)
        for dev, r in self.devices.items():
            data.append(dev + ":" + r["password"])
            acl.extend(
                [
                    "user " + dev,
                    "topic write b1/" + dev + "/status",
                    "topic write b1/" + dev + "/state",
                    "topic read b1/" + dev + "/cmd",
                ]
            )
            if r["spec"]["parts"] == ["ir"]:
                acl.append("topic write b1/" + dev + "/ir")
        rpc.save(root / "acl", ("\n".join(acl) + "\n").encode())
        with tempfile.TemporaryDirectory() as work:
            scratch = Path(work) / "users"
            rpc.save(scratch, ("\n".join(data) + "\n").encode())
            child = await asyncio.create_subprocess_exec(
                "mosquitto_passwd", "-U", str(scratch), stdout=-3, stderr=-3
            )
            if await child.wait():
                raise ValueError()
            rpc.save(passwd, scratch.read_bytes())
        rpc.save(
            root / "broker.conf",
            f"""listener 8883 0.0.0.0
cafile {root}/ca.crt
certfile {root}/server.crt
keyfile {root}/server.key
tls_version tlsv1.2
password_file {passwd}
acl_file {root}/acl
allow_anonymous false
use_username_as_clientid true
persistence false
max_packet_size 4096
max_inflight_messages 8
max_queued_messages 10
max_connections 66
log_dest none
""".encode(),
        )
        self.proc = await asyncio.create_subprocess_exec(
            "mosquitto", "-c", str(root / "broker.conf"), stdout=-3, stderr=-3
        )
        loop = asyncio.get_running_loop()
        gen = self.generation
        client = self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, "b1-gate", clean_session=True, protocol=mqtt.MQTTv311
        )
        client.username_pw_set("b1-gate", admin)
        client.tls_set(ca_certs=str(root / "ca.crt"))

        def connect(m, _, flags, result, properties):
            if not result.is_failure:
                m.subscribe([("b1/+/state", 0), ("b1/+/status", 0)]+[(topic,0) for topic in topics])
                loop.call_soon_threadsafe(self.connected, gen, True)

        client.on_connect = connect
        client.on_disconnect = lambda *_: loop.call_soon_threadsafe(self.connected, gen, False)
        client.on_message = lambda m, u, msg: loop.call_soon_threadsafe(
            self.receive, gen, msg.topic, msg.payload, msg.retain
        )
        client.reconnect_delay_set(1, 3)
        client.connect_async("127.0.0.1", 8883, keepalive=10)
        client.loop_start()
        for _ in range(75):
            if self.online:
                return
            if self.proc.returncode is not None:
                break
            await asyncio.sleep(0.05)
        await self.down()
        raise ValueError("Broker nicht bereit")

    async def start(self, _):
        await self.restart()
        try:
            yield
        finally:
            await self.down()

    def send(self, dev, command):
        if (
            not self.online
            or self.client.publish("b1/" + dev + "/cmd", c.dump(command), qos=0, retain=False).rc
        ):
            raise ValueError("MQTT nicht bereit")

    async def request(self, op, a):
        now = time.monotonic()
        if op == "telemetry":
            c.fields(a, ("project",))
            return self.telemetry.snapshot(a["project"]) if self.online else {}
        if op == "snapshot":
            return dict(
                online=self.online,
                rows={
                    k: dict(age=now - t, sample=r)
                    for k, (t, r, _) in self.rows.items()
                    if now - t <= c.FRESH
                },
            )
        dev = c.ident(a["device"])
        binding = c.token(a["binding"])
        row = self.devices.get(dev)
        if row and row["binding"] != binding:
            raise ValueError()
        if op == "enroll":
            spec = c.profile(a["spec"])
            if row and row["spec"] != spec:
                raise ValueError()
            if not row:
                if len(self.devices) >= 64:
                    raise ValueError()
                row = dict(
                    host=self.host,
                    ca=self.ca,
                    fingerprint=self.fp,
                    password=secrets.token_hex(32),
                    binding=binding,
                    spec=spec,
                )
                vault.put(self.registry / dev, "registry", c.dump(row).encode())
                self.devices[dev] = row
                await self.restart()
            elif not self.online:
                await self.restart()
        elif op == "remove":
            if row:
                with contextlib.suppress(ValueError):
                    self.send(dev, dict(n=0, seq=0))
                (self.registry / dev).unlink()
                self.devices.pop(dev)
                await self.restart()
        elif not row:
            raise ValueError()
        elif op in ("irLearn", "irSend", "irResult"):
            return self.infrared.request(self, dev, op, a)
        elif op == "stop":
            self.infrared.reset(dev)
            self.rows.pop(dev, None)
            self.send(dev, dict(n=0, seq=0))
        elif op == "znp":
            # Never grant from a discovery hint or an IR command. This capability
            # authorizes only the fixed B1 peer, for at most ten seconds.
            c.fields(a, ("device", "binding", "version", "n"))
            stamp, sample, _ = self.rows[dev]
            if ("gateway" not in row["spec"] or not 0 <= now - stamp < 2 or not sample["guard"]
                    or sample["version"] != a["version"] or sample["n"] != c.integer(a["n"], 1, 0xffffffff)):
                raise ValueError()
            self.send(dev, dict(znp=sample["n"], version=sample["version"]))
        elif op == "set" and row["spec"]["parts"] != ["ir"]:
            stamp, sample, used = self.rows[dev]
            spec = row["spec"]
            if (
                used
                or now - stamp > 6
                or c.faults(spec, sample)
                or sample["n"] != a["n"]
                or sample["version"] != a["version"]
            ):
                raise ValueError()
            seq = c.integer(a["seq"], 1, 4294967295)
            self.send(
                dev,
                dict(n=sample["n"], seq=seq, version=sample["version"], **c.levels(spec, a["levels"])),
            )
            self.rows[dev] = (stamp, sample, True)
        else:
            raise ValueError()
        return dict(ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    gate = Gate(os.environ["B1_IOT_ADDRESS"])
    asyncio.run(rpc.serve("bus", gate.request, gate.start))
