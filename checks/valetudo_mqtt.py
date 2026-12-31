"""Isolated onboarding, recovery and control through TLS Mosquitto with simulated clients."""

import asyncio
import json
import secrets
import socket
import tempfile
import time
import zlib
from pathlib import Path
from unittest.mock import patch

import aiohttp
import paho.mqtt.client as mqtt

from app.nodes import rpc, vault
from app.valetudo import registry
from app.valetudo import protocol as v
from app.valetudo.gateway import Gateway
from app.valetudo.presence import publish_sample


async def wait(test):
    async with asyncio.timeout(6):
        while not test():
            await asyncio.sleep(0.035)


async def discovery_after_restart(lifecycle):
    # A previous Unix socket can outlive its listener. Broker readiness
    # precedes binding the new RPC socket. Require a working RPC as well.
    async with asyncio.timeout(6):
        while True:
            if lifecycle.done():
                await lifecycle
                raise AssertionError("Gateway stopped before accepting discovery")
            try:
                return await rpc.call("vacuum", "discover")
            except aiohttp.ClientConnectionError:
                await asyncio.sleep(0.035)


async def rejected(**data):
    try:
        await rpc.call("vacuum", **data)
    except ValueError:
        return
    raise AssertionError("Unexpected setup permission")


async def first_setup():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (patch.object(vault, "KEYS", root / "keys"), patch.object(registry, "ACCOUNTS", root / "accounts"),
              patch.dict(rpc.SOCKETS, {"vacuum": str(root / "gateway.sock"),
                                      registry.SERVICE: str(root / "registry.sock")})):
            registry.ACCOUNTS.mkdir(mode=0o700)
            vault.KEYS.mkdir(mode=0o700)
            registry.initialize()
            key = (vault.KEYS / "valetudo").read_bytes()
            empty = Gateway("192.168.65.2", registry.accounts(), root, port)
            registrar = asyncio.create_task(rpc.serve(registry.SERVICE, registry.request))
            listener = asyncio.create_task(rpc.serve("vacuum", empty.request, empty.start))
            try:
                await wait(lambda: empty.online or listener.done())
                assert await discovery_after_restart(listener) == {"devices": []}
                ca = (root / "ca.crt").read_bytes()
                fresh = dict(device="eins", scope=secrets.token_hex(32), source=secrets.token_hex(32),
                             robot=secrets.token_hex(32), until=time.monotonic() + 4)
                assert await rpc.call("vacuum", "register", **fresh) == {"added": True}
                assert list(registry.accounts()) == ["eins"]
                assert (root / "ca.crt").read_bytes() == ca
                assert not empty.leases and not empty.feeds["eins"].view()["ready"]
            finally:
                listener.cancel()
                registrar.cancel()
                await asyncio.gather(listener, registrar, return_exceptions=True)
            try:
                registry.initialize()
            except ValueError:
                pass
            else:
                raise AssertionError("Replaced an existing key")
            assert (vault.KEYS / "valetudo").read_bytes() == key
            # A new empty broker mount must never replace a web account's CA.
            lost = root / "missing"
            lost.mkdir()
            restored = Gateway("192.168.65.2", registry.accounts(), lost, port)
            try:
                await restored.broker(secrets.token_hex(32))
            except ValueError:
                pass
            else:
                raise AssertionError("Replaced the trust anchor")
            assert not list(lost.iterdir())


async def main():
    await first_setup()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        accounts = {
            d: {
                "link": secrets.token_hex(16),
                "robot": secrets.token_hex(32),
                "signal": secrets.token_hex(32),
            }
            for d in ("flur", "oben")
        }
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        g = Gateway("192.168.65.2", accounts, root, port)
        clients = []
        received = []
        previous = rpc.SOCKETS["vacuum"]
        old_accounts, old_keys = registry.ACCOUNTS, vault.KEYS
        old_service = rpc.SOCKETS[registry.SERVICE]
        registry.ACCOUNTS, vault.KEYS = root / "accounts", root / "keys"
        registry.ACCOUNTS.mkdir(mode=0o700)
        vault.KEYS.mkdir(mode=0o700)
        registry.initialize()
        for dev, data in accounts.items():
            vault.put(registry.ACCOUNTS / dev, "valetudo", v.dump(data).encode())
        original = {p: p.read_bytes() for p in registry.ACCOUNTS.iterdir()}
        rpc.SOCKETS[registry.SERVICE] = str(root / "registry.sock")
        rpc.SOCKETS["vacuum"] = str(root / "gateway.sock")
        registrar = asyncio.create_task(rpc.serve(registry.SERVICE, registry.request))
        lifecycle = asyncio.create_task(rpc.serve("vacuum", g.request, g.start))
        loop = asyncio.get_running_loop()

        async def connect(dev, role):
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, "sim-" + role + dev)
            clients.append(client)
            client.tls_set(ca_certs=str(root / "ca.crt"))
            client.username_pw_set(role + "-" + dev, g.accounts[dev][role])
            client.on_message = lambda m, u, msg: loop.call_soon_threadsafe(
                received.append, (dev, msg.topic, msg.payload, msg.retain)
            )
            client.connect("127.0.0.1", port, keepalive=10)
            client.loop_start()
            await wait(client.is_connected)
            return client

        try:
            await wait(lambda: g.online or lifecycle.done())
            if lifecycle.done():
                await lifecycle
            robot = await connect("flur", "robot")
            other = await connect("oben", "robot")
            await registry.check()
            ca = (root / "ca.crt").read_text()
            assert await rpc.call("vacuum", "setup") == dict(host=g.host, port=port, ca=ca)
            identity = dict(device="unten", scope=secrets.token_hex(32), source=secrets.token_hex(32))
            fresh = dict(**identity, robot=secrets.token_hex(32), until=time.monotonic() + 4)
            # The encrypted account is already durable when the first ACL
            # publication fails. Even then its source cannot be repurposed.
            with patch.object(g, "write_access", side_effect=OSError()):
                await rejected(op="register", **fresh)
            assert "unten" in registry.accounts() and "unten" not in g.accounts
            assert await rpc.call("vacuum", "reservations") == {
                "reservations": {identity["source"]: identity["scope"]}}
            staged = (await rpc.call("vacuum", "discover"))["devices"]
            assert any(row["device"] == "unten" and not row["online"] for row in staged)
            await rejected(op="pair", **(identity | {"device": "flur"}))
            await rejected(op="checkPair", **(identity | {"device": "oben"}))
            await rejected(op="checkPair", **identity)  # recovers ACL, no recent status yet
            assert not g.pending_activation
            assert (root / "ca.crt").read_text() == ca
            assert all(p.read_bytes() == value for p, value in original.items())
            assert registry.accounts() == g.accounts
            assert g.accounts["unten"]["robot"] == fresh["robot"]
            await rejected(op="pair", **identity)
            await rejected(op="pair", device="unten")
            await rejected(op="pair", **(identity | {"scope": secrets.token_hex(32)}))
            await rejected(op="pair", **(identity | {"source": secrets.token_hex(32)}))
            await rejected(op="register", **fresh)
            await rejected(op="register", **(fresh | {"device": "zweites"}))
            await rejected(op="register", **(fresh | {"device": "spaet", "source": secrets.token_hex(32),
                                                     "until": time.monotonic() - 1}))
            assert len(registry.accounts()) == 3
            assert fresh["robot"] not in json.dumps(await rpc.call("vacuum", "discover"))
            # SIGHUP must keep both established sessions while admitting the new one.
            new = await connect("unten", "robot")
            new.publish("valetudo/unten/$state", "ready")
            new.publish("valetudo/unten/" + v.STATUS, "docked")
            await wait(lambda: g.feeds["unten"].view()["ready"])
            assert (await rpc.call("vacuum", "checkPair", **identity))["fresh"]
            await rejected(op="pair", device="unten", scope=identity["scope"])
            await rejected(op="pair", **(identity | {"device": "flur"}))
            await rejected(op="checkPair", **(identity | {"device": "flur"}))
            assert await rpc.call("vacuum", "reservations") == {
                "reservations": {identity["source"]: identity["scope"]}}
            await rejected(op="pair", **(identity | {"scope": secrets.token_hex(32)}))
            await rejected(op="pair", **(identity | {"source": secrets.token_hex(32)}))
            assert robot.is_connected() and other.is_connected()
            assert len(g.leases) == 0 and not received

            root_topic = "valetudo/flur/"
            robot.subscribe(root_topic + "+/+/set")
            other.subscribe("valetudo/+/#")
            other.publish(root_topic + v.BATTERY, "1")
            other.publish(root_topic + v.BASIC + "/set", "START")
            robot.publish(root_topic + v.BASIC + "/set", "START")
            robot.publish(
                "b1/presence/flur", json.dumps({"away": True, "call": False, "ts": int(time.time())})
            )
            robot.publish(
                root_topic + "presence", json.dumps({"away": True, "call": False, "ts": int(time.time())})
            )
            robot.publish(root_topic + "$state", "ready", retain=True)
            robot.publish(
                root_topic + "$nodes",
                "BasicControlCapability,MapSegmentationCapability,FanSpeedControlCapability,SpeakerVolumeControlCapability",
                retain=True,
            )
            robot.publish(root_topic + "FanSpeedControlCapability/preset/$format", "low,high", retain=True)
            robot.publish(root_topic + v.STATUS, "docked", retain=True)
            await wait(lambda: g.feeds["flur"].view()["ready"])
            assert g.feeds["flur"].view()["battery"] is None
            assert g.feeds["flur"].view()["away"] is None
            assert not received
            robot.publish(root_topic + v.BATTERY, "90", retain=True)
            robot.publish(root_topic + v.SEGMENTS, b'{"19":"Flur"}', retain=True)
            geo = {
                "metaData": {"version": 2},
                "pixelSize": 5,
                "size": {"x": 500, "y": 500},
                "layers": [
                    {"type": "segment", "metaData": {"segmentId": "19"}, "compressedPixels": [2, 2, 70]}
                ],
                "entities": [{"type": "robot_position", "points": [35, 10]}],
            }
            robot.publish(root_topic + v.MAP, zlib.compress(json.dumps(geo).encode()), retain=True)
            await asyncio.to_thread(
                publish_sample,
                "flur",
                accounts["flur"]["signal"],
                {"away": True, "call": False, "ts": int(time.time())},
                root / "ca.crt",
                port,
            )
            await wait(lambda: g.feeds["flur"].view()["away"] and g.feeds["flur"].view()["current"] == "19")
            auth = {"device": "flur", "link": accounts["flur"]["link"]}
            assert await rpc.call("vacuum", "pair", device="flur") == {"link": auth["link"]}
            view = await rpc.call("vacuum", "view", map=True, **auth)
            assert view["map"]["current"] == "19"
            assert view["battery"] == 90 and view["choices"]["fan"] == ["low", "high"]
            send = dict(
                auth,
                action="room",
                arg="19",
                basis=view["basis"],
                auto=True,
                until=time.monotonic() + 3,
                run=secrets.token_hex(16),
            )
            await rpc.call("vacuum", "send", **send)
            await rejected(op="register", device="pause", scope=fresh["scope"], source=secrets.token_hex(32),
                           robot=secrets.token_hex(32), until=time.monotonic()+3)
            assert len(registry.accounts()) == 3
            try:
                await rpc.call("vacuum", "send", **send)
            except ValueError:
                pass
            else:
                raise AssertionError("Command replay")
            await wait(lambda: len(received) > 0)
            assert received == [
                (
                    "flur",
                    root_topic + "MapSegmentationCapability/clean/set",
                    b'{"iterations":1,"segment_ids":["19"]}',
                    False,
                )
            ], received
            robot.publish(root_topic + v.STATUS, "cleaning")
            await wait(lambda: g.feeds["flur"].view()["state"] == "cleaning")
            # Losing the web worker must result in one STOP, never a delayed start.
            g.leases["flur"] = (send["run"], time.monotonic() - 1, True)
            await wait(lambda: len(received) > 1)
            assert received[1:] == [("flur", root_topic + v.BASIC + "/set", b"STOP", False)]
            # Only a fresh segment seen while cleaning, followed by docking and a new map, qualifies.
            measurement = zlib.compress(json.dumps(geo).encode())
            robot.publish(root_topic + v.MAP, measurement)
            robot.publish(root_topic + v.STATUS, "docked")
            await wait(lambda: g.feeds["flur"].view()["state"] == "docked")
            assert not (await rpc.call("vacuum", "view", **auth))["surveyRun"]
            robot.publish(root_topic + v.MAP, measurement)
            await wait(lambda: g.feeds["flur"].view()["surveyRun"])
            measured = await rpc.call("vacuum", "view", **auth)
            assert measured["surveyRooms"] == ["19"]
            # Exercise the real TLS broker ACL with a numeric, non-retained speaker command.
            speaker = root_topic + "SpeakerVolumeControlCapability/value"
            robot.publish(speaker + "/$settable", "true", retain=True)
            robot.publish(speaker, "60", retain=True)
            await wait(lambda: g.feeds["flur"].view()["volume"] == 60)
            snapshot = await rpc.call("vacuum", "view", **auth)
            cmd = dict(auth, basis=snapshot["volumeBasis"], value=0, until=time.monotonic() + 3)
            await rejected(op="volume", **(cmd | {"value": True}))
            await rpc.call("vacuum", "volume", **cmd)
            await rejected(op="volume", **cmd)
            await wait(lambda: len(received) > 2)
            assert received[2:] == [("flur", speaker + "/set", b"0", False)]
            assert not g.leases
            robot.publish(speaker, "0", retain=True)
            await wait(lambda: g.feeds["flur"].view()["volume"] == 0)
            robot.publish(root_topic + "$state", "lost", retain=True)
            await wait(lambda: not g.feeds["flur"].online)
            assert not g.feeds["flur"].view()["ready"]
            assert not g.feeds["flur"].view()["surveyRun"]
            # A dead broker must end the service, so an enabled restart policy
            # can recover without a second, permanently unhealthy endpoint.
            g.proc.terminate()
            await asyncio.wait_for(asyncio.shield(lifecycle), 6)
            assert not g.online and not g.leases
            restored = Gateway("192.168.65.2", registry.accounts(), root, port)
            lifecycle = asyncio.create_task(rpc.serve("vacuum", restored.request, restored.start))
            await wait(lambda: restored.online or lifecycle.done())
            report = await discovery_after_restart(lifecycle)
            assert (root / "ca.crt").read_text() == ca
            assert {row["device"] for row in report["devices"]} == {"flur", "oben", "unten"}
            assert restored.links["unten"] == g.links["unten"]
            assert all(p.read_bytes() == value for p, value in original.items())
            print("Valetudo · TLS, ACL, Karte, Raum, Präsenz, Lautstärke, Wiederholungsschutz und Notstopp OK")
        finally:
            for client in clients:
                client.disconnect()
                await asyncio.to_thread(client.loop_stop)
            lifecycle.cancel()
            registrar.cancel()
            await asyncio.gather(lifecycle, registrar, return_exceptions=True)
            rpc.SOCKETS["vacuum"] = previous
            rpc.SOCKETS[registry.SERVICE] = old_service
            registry.ACCOUNTS, vault.KEYS = old_accounts, old_keys


if __name__ == "__main__":
    asyncio.run(main())
