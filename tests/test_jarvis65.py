"""Local JARVIS 6.5 life cycle with deterministic simulated USB, MQTT and room observations."""

import asyncio
import math
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import test_jarvis55 as base
from device_grants import allow

from app import authority
from app.nodes import catalog as c, firmware, twin
from app.nodes.home import Home
from app.speakers import commands

P = base.P
DEV = "esp-000102030405"
S = dict(board="esp32dev", parts=["bme", "motion", "power", "lux", "led", "fan", "signal"], maximum=60)
ROOM = dict(
    name="Wohnzimmer",
    width=465,
    depth=388,
    camera=False,
    voice=True,
    objects=[dict(kind="furniture", name="Sofa", width=150, depth=70, x=30, y=50)],
)
RULE = dict(
    output="led", level=45, threshold=100, start=0, end=24, daily=4, budget=50, duration=30, adapt=False
)
TARGET = dict(device=DEV, output="led", level=30, duration=30)


def snapshot(version="a" * 32, n=1, ack=0, level=0, **changes):
    values = dict(temperature=22, pressure=1015, humidity=55, motion=1, power=2, current=0.2, lux=50)
    values.update(changes)
    return dict(
        n=n, version=version, guard=True, values=values, ack=ack, levels=dict(fan=0, led=level, signal=0)
    )


class Profiles(unittest.TestCase):
    def test_strict_hardware(self):
        for spec in (
            dict(S, board="esp32s3"),
            dict(S, parts=["relay"]),
            dict(S, parts=["led", "led"]),
            dict(S, board="nodemcuv2"),
            dict(S, addresses={"lux": 34}),
            dict(S, maximum=True),
            dict(S, pin=1),
        ):
            with self.assertRaises((ValueError, KeyError)):
                c.profile(spec)
        for host in ("127.0.0.1", "8.8.8.8", "169.254.1.1", "::1", "b1.local"):
            with self.assertRaises(ValueError):
                c.address(host)
        s = c.profile(S)
        self.assertIn("GPIO 25", c.wiring(s))
        for sample in (
            snapshot(lux=math.nan),
            snapshot(level=61),
            snapshot(current=4),
            dict(snapshot(), n=0),
            dict(snapshot(), guard="yes"),
            dict(snapshot(), values={}),
            snapshot(pressure=9999),
        ):
            with self.assertRaises(ValueError):
                c.sample(s, sample)
        self.assertEqual(len(c.faults(s, snapshot(current=2, temperature=50, lux=None))), 3)

    def test_generated_local_interlocks(self):
        registry = dict(
            host="192.168.65.2",
            password="c" * 64,
            fingerprint="f" * 40,
            ca="-----BEGIN CERTIFICATE-----\nYWJjZA==\n-----END CERTIFICATE-----\n",
        )
        wifi = dict(ssid="Offline", password="12345678")
        for board in c.BOARDS:
            config = firmware.render(
                DEV, dict(S, board=board, parts=S["parts"][:-1]), "c" * 32, registry, wifi
            )
            self.assertFalse({"api", "ota", "web_server", "captive_portal"} & config.keys())
            self.assertNotIn("ap", config["wifi"])
            self.assertTrue(config["mqtt"].get("ssl_fingerprints") or config["mqtt"].get("verify_ssl"))
            for check in (
                "15000U",
                "6000U",
                "read_contact",
                "read_current",
                "read_temperature",
                "nonce_b1",
                "timeout",
            ):
                self.assertIn(check, c.dump(config))
        with self.assertRaises(ValueError):
            firmware.render(DEV, S, "a" * 32, registry, dict(wifi, ssid="${secret}"))

    def test_geometry_and_diagnostics(self):
        for obj in (
            dict(ROOM, objects=[dict(ROOM["objects"][0], x=380)]),
            dict(ROOM, x=-1),
            dict(ROOM, voice=1),
        ):
            with self.assertRaises(ValueError):
                twin.room(obj)
        stats = twin.new_stats(twin.clock())
        for i in range(10):
            twin.sample(stats, c.profile(S), snapshot(temperature=31 + i), 4, 100 + i * 4)
        self.assertAlmostEqual(stats["wh"], 80 / 3600)
        self.assertIn("Trend", c.dump(stats["warn"]))
        twin.sample(stats, c.profile(S), snapshot(), 120, 500)
        self.assertAlmostEqual(stats["wh"], 80 / 3600)
        self.assertTrue(twin.window(1, 21, 6))
        self.assertFalse(twin.window(7, 21, 6))
        self.assertEqual(twin.preference([25, 30, 31]), 30)
        self.assertIsNone(twin.preference([10, 42, 60]))


class Devices(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.h = self.d.nodes
        self.h.enabled = True
        self.h.call = self.transport
        self.rows = {}
        self.calls = []
        self.version = "a" * 32
        self.d.automation = True
        self.addAsyncCleanup(self.h.shutdown)

    async def transport(self, service, op, **kwargs):
        self.calls.append((op, kwargs))
        if op == "probe":
            return dict(device=DEV, board="esp32dev")
        if op == "build":
            return dict(
                kwargs,
                version=self.version,
                signature="b" * 128,
                size=1048576,
                sha=self.version * 2,
                stamp=int(time.time()),
            )
        if op == "flash":
            return dict(device=DEV, verified=kwargs["sha"])
        if op == "snapshot":
            return dict(online=True, rows=self.rows)
        return dict(ok=True)

    async def req(self, op, **args):
        return await self.d.dispatch(P, self.s, dict(action="nodes", verb=op, value=args))

    async def save(self, op, **args):
        return await self.confirm(await self.req(op, **args))

    async def drain(self):
        if self.h.tasks:
            await asyncio.gather(*self.h.tasks)

    def device(self):
        return self.h.get(P, DEV)

    async def install(self, ready=True, camera=False):
        await self.save("room", **dict(ROOM, camera=camera))
        await self.save("probe")
        await self.save(
            "register",
            device=DEV,
            spec=S,
            room="Wohnzimmer",
            x=5,
            y=6,
            cap=4,
            name="Lampe",
            checked=True,
        )
        await self.save("build", device=DEV)
        await self.drain()
        self.assertEqual(self.h.releases(self.device())[0]["version"], self.version)
        if ready:
            await self.save("flash", device=DEV, version=self.version, erase=True, recover=False)
            await self.drain()
            self.assertEqual(self.device()["state"], "Test")
            await self.feed(1)
            await self.h.tick()
            self.assertEqual(self.device()["state"], "Test")
            await self.feed(2)
            self.assertEqual(self.device()["state"], "Bereit")

    async def feed(self, n, age=0, **args):
        if DEV in self.h.live:
            self.h.live[DEV]["stamp"] -= 4
        self.rows[DEV] = dict(age=age, sample=snapshot(n=n, **args))
        await self.h.tick()

    async def test_boundaries(self):
        await self.save("room", **ROOM)
        with self.assertRaises(ValueError):
            await self.req("room", **dict(ROOM, name="Flur"))
        p = await self.req("probe")
        with self.assertRaises(ValueError):
            await self.confirm(p, "wrong")
        with self.assertRaises(ValueError):
            await self.confirm(p)
        self.assertFalse(self.calls)
        await self.save("probe")
        spec = dict(device=DEV, spec=S, room="Wohnzimmer", x=5, y=6, cap=4, name="Lampe", checked=True)
        for invalid in (
            dict(spec, checked=False),
            dict(spec, x=999),
            dict(spec, device="esp-111111111111"),
            dict(spec, code="arbitrary"),
        ):
            with self.assertRaises(ValueError):
                await self.req("register", **invalid)
        pre = await self.req("register", **spec)
        self.grant(3)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.h.devices())
        self.grant(1)
        self.assertIn("GPIO 25", (await self.req("draft", **S))["text"])
        with self.assertRaises(ValueError):
            await self.req("probe")
        self.grant(0)
        with self.assertRaises(ValueError):
            await self.req("draft", **S)
        self.assertFalse(self.h.state("Fremd")["rooms"])

    async def test_flash_proof_and_limits(self):
        await self.install(False)
        state, = self.h.state(P)["devices"]
        self.assertTrue(state["versions"][0]["compatible"])
        self.assertEqual(state["firmwareLevel"], 4)
        params = dict(device=DEV, version=self.version, erase=True, recover=False)
        for a in (dict(params, erase=False), dict(params, recover=True), dict(params, version="b" * 32)):
            with self.assertRaises(ValueError):
                await self.req("flash", **a)
        with self.assertRaises(ValueError):
            await self.req("rollback", device=DEV, version=self.version, erase=True)
        pre = await self.req("flash", **params)
        self.h.stop(P, DEV)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.grant(4, firmware=2)
        self.assertEqual(self.h.state(P)["devices"][0]["firmwareLevel"], 2)
        with self.assertRaises(ValueError):
            await self.req("flash", **params)
        self.assertNotIn("flash", [x[0] for x in self.calls])
        self.assertNotIn("binding", c.dump(self.h.state(P)))
        self.assertFalse(self.h.state("Other")["devices"])
        with self.assertRaises(ValueError):
            self.h.stop("Other", DEV)

    async def test_browser_output_needs_a_current_grant_and_cannot_arm_a_rule(self):
        await self.install()
        with self.assertRaises(authority.Denied):
            await self.req("set", **TARGET)
        allow(self.d, P, "nodes", self.device(), session=self.s)
        with self.assertRaises(authority.Denied):
            await self.req("rule", device=DEV, rule=RULE)

        preview = await self.req("set", **TARGET)
        self.d.rights.forget(P, "nodes", self.device())
        allow(self.d, P, "nodes", self.device(), session=self.s)
        with self.assertRaises(authority.Denied):
            await self.confirm(preview)
        await self.save("set", **TARGET)
        self.assertIn(DEV, self.h.lease)
        self.d.rights.forget(P, "nodes", self.device())
        await self.h.tick()
        await self.drain()
        self.assertFalse(self.h.lease)
        self.assertNotIn("set", [op for op, _ in self.calls])

    async def test_replacing_automatic_grant_does_not_restore_confirmed_rule(self):
        await self.install()
        allow(self.d, P, "nodes", self.device(), auto=True)
        with self.assertRaises(authority.Denied):
            await self.req("set", **TARGET)
        await self.save("rule", device=DEV, rule=RULE)
        self.assertIsNotNone(self.device()["rule"])
        self.d.rights.forget(P, "nodes", self.device())
        allow(self.d, P, "nodes", self.device(), auto=True)
        await self.h.tick()
        await self.drain()
        self.assertIsNone(self.device()["rule"])
        self.assertFalse(self.h.lease)
        self.assertNotIn("set", [op for op, _ in self.calls])

    async def test_output_acknowledged_and_timeout(self):
        await self.install()
        allow(self.d, P, "nodes", self.device(), session=self.s)
        for bad in (dict(TARGET, output="relay"), dict(TARGET, level=61), dict(TARGET, duration=3600)):
            with self.assertRaises(ValueError):
                await self.req("set", **bad)
        await self.save("set", **TARGET)
        await self.h.tick()
        op, args = self.calls[-1]
        self.assertEqual(op, "set")
        self.assertEqual(args["levels"], dict(led=30, fan=0, signal=0))
        self.assertFalse(self.h.lease[DEV]["confirmed"])
        self.assertFalse(self.device()["manual"])
        await self.feed(3, ack=args["seq"], level=30, power=4)
        self.assertTrue(self.h.lease[DEV]["confirmed"])
        self.assertEqual(self.device()["manual"], {"led": [30]})
        self.h.lease[DEV]["pending"] -= 12
        await self.h.tick()
        await self.drain()
        self.assertFalse(self.h.lease)
        self.assertEqual(self.calls[-1][0], "stop")
        self.assertEqual(self.device()["state"], "Pausiert")

    async def test_freshness_interlock_and_global_stop(self):
        await self.install()
        allow(self.d, P, "nodes", self.device(), session=self.s, auto=True)
        await self.feed(3, age=20)
        self.assertEqual(self.device()["state"], "Pausiert")
        await self.save("resume", device=DEV)
        await self.feed(4)
        await self.feed(5)
        await self.save("set", **TARGET)
        await self.feed(6, temperature=50)
        self.assertFalse(self.h.lease)
        self.assertIn("Temperatur", self.device()["note"])
        await self.save("resume", device=DEV)
        await self.feed(7)
        await self.feed(8)
        await self.save("rule", device=DEV, rule=RULE)
        await self.h.tick()
        self.h.since[DEV] -= 6
        await self.feed(9)
        self.assertIn(DEV, self.h.lease)
        self.d.initiative.emergency(P)
        await self.drain()
        self.assertFalse(self.h.lease)
        self.assertIsNone(self.device()["rule"])
        self.assertEqual(self.device()["state"], "Pausiert")
        with self.assertRaises(ValueError):
            await self.req("resume", device=DEV)

    async def test_recovery_once(self):
        await self.install()
        old = self.version
        self.version = "b" * 32
        await self.save("build", device=DEV)
        await self.drain()
        await self.save("flash", device=DEV, version=self.version, erase=True, recover=True)
        await self.drain()
        self.h.trials[DEV]["end"] = 0
        await self.h.tick()
        await self.drain()
        self.assertEqual(self.device()["target"], old)
        self.assertIsNone(self.h.trials[DEV]["restore"])
        self.h.trials[DEV]["end"] = 0
        await self.h.tick()
        await self.drain()
        self.assertEqual(
            [x["version"] for op, x in self.calls if op == "flash"], [old, self.version, old]
        )
        self.assertEqual(self.device()["state"], "Pausiert")

    async def test_adapted_range_and_budget(self):
        await self.install()
        allow(self.d, P, "nodes", self.device(), auto=True)
        r = self.device()
        r["manual"] = {"led": [25, 27, 26]}
        with self.db:
            self.h.save(r)
        await self.save("rule", device=DEV, rule=dict(RULE, adapt=True))
        await self.h.tick()
        self.h.since[DEV] -= 6
        await self.feed(3)
        self.assertEqual(self.h.lease[DEV]["levels"]["led"], 26)
        r = self.device()
        r["stats"]["wh"] = 50
        with self.db:
            self.h.save(r)
        await self.h.tick()
        self.assertFalse(self.h.lease)
        self.assertEqual(self.device()["stats"]["runs"], 1)
        self.grant(3)
        await self.save("resume", device=DEV)
        await self.feed(4)
        await self.feed(5)
        with self.assertRaises(ValueError):
            await self.req("rule", device=DEV, rule=dict(RULE, adapt=True))
        self.assertNotIn("binding", c.dump(self.h.state(P)))

    async def test_occupancy_and_voice(self):
        await self.install(camera=True)
        room = self.h.rooms(P)["Wohnzimmer"]
        self.assertIsNone(self.h.occupancy(P, room)["value"])
        stream = SimpleNamespace(
            check=Mock(),
            scene=SimpleNamespace(count=0, expire=Mock(), last=time.monotonic(), ambiguous=None),
            flags={"presence", "detect"},
            grant=SimpleNamespace(scope=SimpleNamespace(project=P), cap=4, room="Wohnzimmer"),
        )
        self.f.rooms = SimpleNamespace(live=[stream])
        self.f.desk = self.d
        self.assertEqual(self.h.occupancy(P, room)["reason"], "Widerspruch")
        stream.scene.count = 1
        from app.speakers.hub import Access
        hub = SimpleNamespace(front=self.f, project=P, serial="current", state=lambda _: "verified")
        ctx = Access(hub, "owner", P, "browser", hub.serial, cap=3, ident="speaker", sample=b"private")
        with self.assertRaises(ValueError):
            await commands.dispatch(hub, ctx, "Raumstatus Wohnzimmer")
        ctx.rights = ("nodes",)
        self.assertIn("1 von 1", await commands.dispatch(hub, ctx, "Raumstatus Wohnzimmer"))
        await commands.dispatch(hub, ctx, "Ich bin im Wohnzimmer")
        self.assertTrue(self.h.occupancy(P, room)["value"])
        self.assertIn("Sprachhinweis", self.h.occupancy(P, room)["sources"])
        lease = self.h.presence[P, "Wohnzimmer"][1]
        self.assertFalse(lease.ident or lease.person or lease.sample or lease.rights or lease.intent)
        hub.serial = "revoked"
        self.assertNotIn("Sprachhinweis", self.h.occupancy(P, room)["sources"])
        ctx.serial = hub.serial
        ctx.overlap = True
        with self.assertRaises(ValueError):
            await commands.dispatch(hub, ctx, "Gerätestopp Lampe")
        ctx.overlap = False
        await commands.dispatch(hub, ctx, "Gerätestopp Lampe")
        self.assertEqual(self.device()["state"], "Pausiert")
        self.assertNotIn("Sprachhinweis", c.dump(self.device()))

    async def test_learn_and_dry_run_never_arm(self):
        await self.install()
        allow(self.d, P, "nodes", self.device(), session=self.s)
        for i in range(3):
            await self.save("set", **dict(TARGET, level=28 + i))
            await self.h.tick()
            cmd = self.h.lease[DEV]
            await self.feed(4 + 3 * i, ack=cmd["seq"], level=28 + i, power=5, lux=130)
            cmd["until"] = 0
            await self.h.tick()
            await self.drain()
            await self.feed(5 + 3 * i)
        proposal = self.h.state(P)["devices"][0]["proposals"]["led"]
        self.assertEqual(proposal["level"], 29)
        self.assertEqual(proposal["threshold"], 51)
        before = len(self.calls)
        result = await self.req("simulate", device=DEV, rule=proposal)
        self.assertIn("Bedingungen erfüllt", result["text"])
        self.assertEqual(len(self.calls), before)
        self.assertFalse(self.h.lease)
        self.assertIsNone(self.device()["rule"])
        self.grant(0)
        await self.feed(15)
        state = self.h.state(P)["devices"][0]
        self.assertEqual(state["level"], 0)
        self.assertTrue(state["sample"])
        self.assertFalse(state["proposals"])
        with self.assertRaises(ValueError):
            await self.req("set", **TARGET)

    async def test_cancel_stale_build_and_no_blind_retry(self):
        await self.install(False)
        self.version = "d" * 32
        event = asyncio.Event()

        async def late(service, op, **kwargs):
            if op == "build":
                await event.wait()
            return await self.transport(service, op, **kwargs)

        self.h.call = late
        await self.save("build", device=DEV)
        await asyncio.sleep(0)
        self.h.stop(P, DEV)
        event.set()
        await self.drain()
        self.assertEqual(len(self.h.releases(self.device())), 1)
        self.assertEqual(self.device()["state"], "Pausiert")

    async def test_privacy_restart_deletion(self):
        await self.install()
        allow(self.d, P, "nodes", self.device(), auto=True)
        await self.save("rule", device=DEV, rule=RULE)
        self.s["private"] = True
        await self.h.tick()
        self.assertFalse(self.h.state(P)["devices"])
        self.assertFalse(self.device()["rule"])
        self.s["private"] = False
        await self.save("resume", device=DEV)
        await self.feed(3)
        await self.feed(4)
        self.assertEqual(Home(self.d).get(P, DEV)["state"], "Pausiert")
        with self.db:
            self.d.wipe(P)
        self.assertFalse(self.h.devices())
        self.assertTrue(self.db.execute("SELECT * FROM node_revoke").fetchone())
        await self.h.cleanup()
        self.assertFalse(self.db.execute("SELECT * FROM node_revoke").fetchone())
        self.assertIn("purge", [op for op, _ in self.calls])


if __name__ == "__main__":
    unittest.main()
