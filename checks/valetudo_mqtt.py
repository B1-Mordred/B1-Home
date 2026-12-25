"""Isolated round trip through TLS Mosquitto with two simulated Valetudo clients."""

import asyncio
import json
import secrets
import socket
import tempfile
import time
import zlib
from pathlib import Path

import paho.mqtt.client as mqtt

from app.nodes import rpc
from app.valetudo import protocol as v
from app.valetudo.gateway import Gateway
from app.valetudo.presence import publish_sample


async def wait(test):
    async with asyncio.timeout(6):
        while not test():
            await asyncio.sleep(0.035)


async def main():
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
        rpc.SOCKETS["vacuum"] = str(root / "gateway.sock")
        lifecycle = asyncio.create_task(rpc.serve("vacuum", g.request, g.start))
        loop = asyncio.get_running_loop()

        async def connect(dev, role):
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, "sim-" + role + dev)
            clients.append(client)
            client.tls_set(ca_certs=str(root / "ca.crt"))
            client.username_pw_set(role + "-" + dev, accounts[dev][role])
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
                "BasicControlCapability,MapSegmentationCapability,FanSpeedControlCapability",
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
            robot.publish(root_topic + "$state", "lost", retain=True)
            await wait(lambda: not g.feeds["flur"].online)
            assert not g.feeds["flur"].view()["ready"]
            assert not g.feeds["flur"].view()["surveyRun"]
            print("Valetudo · TLS, ACL, Karte, Raum, Präsenz, Wiederholungsschutz und Notstopp OK")
        finally:
            for client in clients:
                client.disconnect()
                await asyncio.to_thread(client.loop_stop)
            lifecycle.cancel()
            await asyncio.gather(lifecycle, return_exceptions=True)
            rpc.SOCKETS["vacuum"] = previous


if __name__ == "__main__":
    asyncio.run(main())
