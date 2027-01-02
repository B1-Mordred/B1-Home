"""Real loopback Mosquitto with two simulated boards. No radio or hardware required."""

import asyncio
import json
from pathlib import Path
import tempfile
import unittest
import paho.mqtt.client as mqtt

from app.nodes import gate, vault, telemetry, zigbee, tasmota, catalog as c
from unittest.mock import patch


async def until(test):
    for _ in range(60):
        if test():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("Zeitüberschreitung")


class Broker(unittest.IsolatedAsyncioTestCase):
    async def test_universal_gateway(self):
        from app.nodes import znp
        import socket

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            await asyncio.to_thread(znp.setup, root, "192.168.65.4")
            cfg = json.loads((root / "data/configuration.yaml").read_bytes())
            self.assertEqual(cfg["serial"]["port"], "tcp://192.168.65.4:6638")
            self.assertEqual(cfg["serial"]["adapter"], "zstack")
            self.assertEqual(cfg["advanced"]["network_key"], "GENERATE")
            with self.assertRaises(ValueError):
                znp.setup(root, "192.168.65.5")
            broker = root / "broker"
            conf = broker / "broker.conf"
            conf.write_text(conf.read_text().replace("/broker/", str(broker) + "/").replace("0.0.0.0", "127.0.0.1"))
            proc = await asyncio.create_subprocess_exec("mosquitto", "-c", str(conf), stdout=-3, stderr=-3)
            clients = []
            try:
                def listening():
                    with socket.socket() as sock:
                        return sock.connect_ex(("127.0.0.1", 8883)) == 0
                await until(listening)
                requests = []

                def respond(client, _, msg):
                    data = json.loads(msg.payload)
                    requests.append(data["time"])
                    client.publish(znp.BRIDGE+"response/permit_join", c.dump(
                        dict(transaction=data["transaction"], status="ok", data=dict(time=data["time"]))))

                async def login(user, password):
                    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
                    clients.append(client)
                    client.username_pw_set(user, password)
                    client.tls_set(ca_certs=str(broker / "ca.crt"))
                    client.connect("127.0.0.1", 8883)
                    client.loop_start()
                    await until(client.is_connected)
                    return client

                coordinator = await login("coordinator", cfg["mqtt"]["password"])
                coordinator.on_message = respond
                coordinator.subscribe(znp.BRIDGE+"request/permit_join")
                coordinator.publish(znp.BRIDGE+"state", '{"state":"online"}', retain=True)
                coordinator.publish(znp.BRIDGE+"devices", "[]", retain=True)
                jarvis = await login("jarvis", json.loads((root / "client/account.json").read_text())["password"])
                jarvis.publish(znp.BRIDGE+"request/permit_join", '{"time":120,"transaction":"denied"}')
                await asyncio.sleep(.2)
                self.assertEqual(requests, [])
                with patch.object(znp, "HOST", "127.0.0.1"):
                    self.assertEqual(await asyncio.to_thread(znp.operate, "list", None, root / "operator"), {})
                    for seconds in ("60", "0"):
                        await asyncio.to_thread(znp.operate, "join", seconds, root / "operator")
                    self.assertEqual(requests, [60, 0])
            finally:
                for client in clients:
                    client.disconnect()
                    client.loop_stop()
                if proc.returncode is None:
                    proc.terminate()
                await proc.wait()

    async def test_valetudo(self):
        from checks.valetudo_mqtt import main
        await main()

    async def test_nodes(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            folder = root / "registry"
            folder.mkdir()
            original = patch.object(vault, "KEYS", root)
            original.start()
            self.addCleanup(original.stop)
            (root / "registry-key").mkdir()
            vault.KEYS = root / "registry-key"
            (vault.KEYS / "registry").write_bytes(b"X" * 32)
            password=telemetry.provision(folder,"add","fenster","Zuhause")
            g = gate.Gate("192.168.65.2", root, folder)
            spec = c.profile(dict(board="esp32dev", parts=["led", "lux"]))
            a, b = [dict(device="esp-" + k * 12, binding=k * 32, spec=spec) for k in ("a", "b")]
            b["spec"] = c.profile(dict(board=c.XIAO, parts=["ir"]))
            clients = []
            try:
                for args in (a, b):
                    await g.request("enroll", args)
                self.assertTrue(g.online)
                ca = root / "ca.crt"
                m1, m2 = [], []
                for args, hist in ((a, m1), (b, m2)):
                    dev = args["device"]
                    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, dev)
                    clients.append(client)
                    client.tls_set(ca_certs=str(ca))
                    client.username_pw_set(
                        dev, json.loads(vault.read(folder / dev, "registry"))["password"]
                    )
                    client.on_message = lambda m, u, msg, hist=hist: hist.append(json.loads(msg.payload))
                    client.connect("127.0.0.1", 8883)
                    client.loop_start()
                    await until(client.is_connected)
                    client.subscribe("b1/+/cmd")
                frame = dict(
                    n=111, version="3" * 32, ack=0, guard=True, levels={"led": 0}, values={"lux": 20}
                )
                topic = "b1/" + a["device"]
                clients[1].publish(topic + "/state", c.dump(frame))
                clients[1].publish(topic + "/cmd", '{"n":0}')
                await asyncio.sleep(0.25)
                self.assertEqual(g.rows, {})
                self.assertFalse(m1 or m2)
                clients[0].publish(topic + "/state", c.dump(frame))
                await until(lambda: g.rows)
                snapshot = await g.request("snapshot", {})
                self.assertEqual(snapshot["rows"][a["device"]]["sample"], frame)
                self.assertNotIn("password", c.dump(snapshot))
                cmd = dict(a, n=111, version="3" * 32, seq=56, levels={"led": 50})
                for invalid in (
                    dict(cmd, binding=b["binding"]),
                    dict(cmd, levels={"led": 95}),
                    dict(cmd, n=4),
                ):
                    with self.assertRaises(ValueError):
                        await g.request("set", invalid)
                await g.request("set", cmd)
                await until(lambda: m1)
                self.assertEqual(m1[0]["led"], 50)
                self.assertFalse(m2)
                clients[0].publish(topic + "/state", c.dump(frame))
                await asyncio.sleep(0.1)
                with self.assertRaises(ValueError):
                    await g.request("set", cmd)
                await g.request("stop", a)
                await until(lambda: len(m1) > 1)
                self.assertEqual(m1[1], dict(n=0, seq=0))
                ir = "b1/" + b["device"]
                learn = dict(device=b["device"], binding=b["binding"], version=frame["version"])
                data = dict(frame, n=222, levels={}, values={})
                clients[1].publish(ir + "/state", c.dump(data))
                await until(lambda: b["device"] in g.rows)
                token = await g.request("irLearn", learn)
                await until(lambda: m2)
                self.assertTrue(m2[0]["learn"])
                raw = [9000, -4500, 560, -560, 560, -1690, 560]
                response = dict(seq=m2[0]["seq"], n=222, raw=raw)
                clients[0].publish(ir + "/ir", c.dump(response))
                await asyncio.sleep(.2)
                self.assertTrue((await g.request("irResult", dict(learn, **token)))["wait"])
                clients[1].publish(ir + "/ir", c.dump(response))
                await until(lambda: "result" in g.infrared.pending[b["device"]])
                self.assertEqual(await g.request("irResult", dict(learn, **token)), dict(raw=raw))
                await asyncio.sleep(.65)
                clients[1].publish(ir + "/state", c.dump(dict(data, n=223)))
                await until(lambda: g.rows[b["device"]][1]["n"] == 223)
                token = await g.request("irSend", dict(learn, raw=raw, khz=38))
                await until(lambda: len(m2) == 2)
                self.assertEqual(m2[1]["raw"], raw)
                self.assertEqual(len(m1), 2)
                clients[1].publish(ir + "/ir", c.dump(dict(seq=m2[1]["seq"], n=223)))
                await until(lambda: "result" in g.infrared.pending[b["device"]])
                self.assertEqual(await g.request("irResult", dict(learn, **token)), dict(accepted=True))
                self.assertNotIn("raw", c.dump(await g.request("snapshot", {})))
                source=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,"mqtt-fenster")
                clients.append(source)
                source.tls_set(ca_certs=str(ca))
                source.username_pw_set("mqtt-fenster",password)
                source.connect("127.0.0.1",8883)
                source.loop_start()
                await until(source.is_connected)
                state="b1/sensors/fenster/lux/state"
                config="homeassistant/sensor/fenster/lux/config"
                header=c.dump(dict(device_class="illuminance",state_topic=state,unit_of_measurement="lx"))
                source.publish(config,header,retain=True)
                await until(lambda: g.telemetry.claims)
                clients[1].publish(state,"75")
                await asyncio.sleep(.2)
                self.assertFalse(g.telemetry.samples)
                source.publish(state,"53")
                await until(lambda:g.telemetry.samples)
                args={"project":c.digest("Zuhause")}
                projected=await g.request("telemetry",args)
                self.assertEqual(projected["fenster"]["fields"]["lux"]["value"],53)
                self.assertNotIn(password,str(projected))
                self.assertFalse(await g.request("telemetry",{"project":c.digest("Fremd")}))
                ieee = "0x0011223344556677"
                feed = zigbee.Feed("zigbee2mqtt",ieee,"fenster")
                inventory = [dict(ieee_address=ieee,type="EndDevice",supported=True,friendly_name="Tuer",
                                  definition={"exposes":[dict(property="contact",type="binary",access=1,
                                                              value_on=True,value_off=False)]})]
                def deliver(topic,data,retained=False):
                    for path, body in feed.accept(topic,json.dumps(data).encode(),retained):
                        source.publish(path,body,retain=False)
                deliver(feed.directory,inventory,True)
                await until(lambda:("fenster","opened") in g.telemetry.claims)
                deliver(feed.topic,{"contact":True},True)
                self.assertNotIn(("fenster","opened"),g.telemetry.samples)
                deliver(feed.topic,{"contact":False})
                await until(lambda:("fenster","opened") in g.telemetry.samples)
                values = (await g.request("telemetry", args))["fenster"]["fields"]
                self.assertTrue(values["opened"]["value"])
                deliver(feed.topic+"/availability",{"state":"offline"})
                await until(lambda:("fenster","opened") not in g.telemetry.samples)
                self.assertFalse(await g.request("telemetry",{"project":c.digest("Fremd")}))
                feed = tasmota.Feed("buero","fenster",["PMS5003.PM2.5"],"Switch1","ON")
                for path, body in feed.setup():
                    source.publish(path,body,retain=False)
                await until(lambda:("fenster","water") in g.telemetry.claims)
                deliver(feed.topic+"SENSOR",{"PMS5003":{"PM2.5":7},"Switch1":"ON"})
                await until(lambda:("fenster","water") in g.telemetry.samples)
                fresh = (await g.request("telemetry",args))["fenster"]["fields"]
                self.assertIs(fresh["water"]["value"],True)
                self.assertEqual(fresh["pm25"]["value"],7)
                for path,body in feed.accept(feed.topic+"LWT",b"Offline"):
                    source.publish(path,body,retain=False)
                await until(lambda:("fenster","water") not in g.telemetry.samples)
                telemetry.provision(folder,"remove","fenster","")
                self.assertFalse(await g.request("telemetry",args))
                await g.request("remove", a)
                self.assertFalse((folder / a["device"]).exists())
                self.assertNotIn(a["device"], (root / "users").read_text())
                self.assertFalse(g.rows)
                print("JARVIS 6.5 · MQTT TLS, getrennte Konten, Rückmeldung, Widerruf und Stopp OK")
            finally:
                for client in clients:
                    client.disconnect()
                    await asyncio.to_thread(client.loop_stop)
                await g.down()


if __name__ == "__main__":
    unittest.main()
