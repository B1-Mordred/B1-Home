"""JARVIS 13.0. Simulated, distinct controllers, no actual LAN or browser credentials."""

import json
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import test_adapters as http
import test_jarvis55 as base
import test_jarvis65 as esp
import test_speakers as speakers
import test_wled as light
from device_grants import allow

from app.adapters import manager
from app.automation import Center, catalog, logic
from app.nodes import catalog as c
from app.nodes import telemetry, twin
from app.wled import gateway, voice

P = base.P
CLOCK = datetime(2026, 12, 22, 21, 0, tzinfo=twin.ZONE)
SOURCE = {
    "wohnzimmer-fenster": {
        "identity": "a" * 64,
        "fields": {
            "lux": {"age": 2, "value": 65},
            "playing": {"age": 2, "value": False},
        },
    }
}


class Logic(unittest.TestCase):
    def test_room_name_boundaries_and_conflict(self):
        names = ["Bad", "Wohnzimmer", "Küche"]
        self.assertEqual(catalog.inferred("bad-lampe", names), "Bad")
        self.assertFalse(catalog.inferred("Badezimmer", names))
        self.assertFalse(catalog.inferred("Bad Küche", names))
        self.assertEqual(catalog.room_match("küche", "Bad", names), "Küche")

    def test_bus_validation(self):
        for bad in (True, "ON", None, 1e9, -1, float("nan")):
            with self.assertRaises((ValueError, TypeError)):
                telemetry.reading("lux", bad)
        with self.assertRaises(ValueError):
            telemetry.config(
                "a",
                "lux",
                {
                    "state_topic": "b1/sensors/a/lux/state",
                    "device_class": "illuminance",
                    "unit_of_measurement": "lx",
                    "command_topic": "a",
                },
            )
        for raw in ("../../a", "a/+", "a#", "\n", "esp-1/x"):
            with self.assertRaises(ValueError):
                telemetry.alias(raw)
        for data in (
            {"a": {}},
            {
                "thing": {
                    "identity": "0" * 64,
                    "fields": {"lux": {"age": 100, "value": 36}},
                }
            },
        ):
            with self.assertRaises(ValueError):
                catalog.parse_bus(data)

    def test_signal_announcement_current_values_only(self):
        bus = telemetry.Receivers(None)
        bus.accounts["living"] = {}
        name = ("living", "motion")
        path = "b1/sensors/living/motion/state"
        topic = path.split("/")
        announce = ["homeassistant", "binary_sensor", "living", "motion", "config"]
        bus.receive(topic, b"ON", False)
        self.assertFalse(bus.samples)
        bus.receive(
            announce,
            c.dump({"device_class": "motion", "state_topic": path}).encode(),
            True,
        )
        bus.receive(topic, b"ON", True)
        self.assertFalse(bus.samples)
        bus.receive(topic, b"ON", False)
        self.assertIs(bus.samples[name][1], True)
        with self.assertRaises(ValueError):
            bus.receive(topic, b"1", False)
        self.assertFalse(bus.samples)
        bus.receive(announce, b"", True)
        self.assertFalse(bus.claims)

    def test_time_and_stability(self):
        self.assertTrue(logic.inside(1320, 300, 120))
        self.assertFalse(logic.inside(1320, 300, 300))
        self.assertFalse(logic.inside(1320, 300, 780))
        with self.assertRaises(ValueError):
            logic.minute("24:01")
        history = [
            {"date": i, "minute": m, "proof": "A", "brightness": 20}
            for i, m in enumerate([1436, 2, 4])
        ]
        self.assertEqual(logic.pattern(history)["at"], "00:02")
        history[-1]["brightness"] = 40
        self.assertIsNone(logic.pattern(history))


class House(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        light.Lights.setUp(self)
        self.second = light.Controller()
        self.second.info["mac"] = "abcdefabcdef"
        self.house = self.d.house
        self.house.clock = lambda: CLOCK
        self.d.nodes.enabled = True
        self.d.nodes.call = AsyncMock(return_value=SOURCE)
        self.d.nodes.store_room(
            P, twin.room({"name": "Wohnzimmer", "width": 410, "depth": 385})
        )

        async def route(ip, path, body=None):
            sim = self.sim if ip == light.IP else self.second
            return await sim.exchange(ip, path, body)

        self.enterContext(patch.object(gateway, "exchange", route))
        self.first = {"device": "ecke", "name": "eckleuchte wohnzimmer"}
        self.other = {"device": "regal", "name": "lichtleiste", "room": "wohnzimmer"}

    async def req(self, verb, **value):
        return await self.d.dispatch(
            P, self.s, {"action": "house", "verb": verb, "value": value}
        )

    async def setup(self, n=4, two=True, *, browser=False, auto=False):
        self.grant(n)
        for item in [self.first, self.other] if two else [self.first]:
            pre = await self.l.request(
                P, self.s, {"verb": "pair", "value": dict(item, cap=n)}
            )
            await self.confirm(pre)
            if browser or auto:
                allow(
                    self.d, P, "wled", self.l.get(P, item["device"]),
                    session=self.s if browser else None, auto=auto,
                )
        await self.house.refresh(P)
        self.rows = self.house.state(P)["devices"]
        self.ids = [d["id"] for d in self.rows if d["kind"] == "wled"]
        self.sensor = next(d["id"] for d in self.rows if d["kind"] == "mqtt")
        self.assertTrue(all(d["room"] == "Wohnzimmer" for d in self.rows))
        self.members = [
            {"id": k, "command": {"op": "solid", "brightness": 20}} for k in self.ids
        ]
        self.trigger = {
            "device": self.sensor,
            "kind": "sensor",
            "field": "lux",
            "op": "below",
            "value": 45,
            "start": "19:00",
            "end": "03:00",
        }
        await self.confirm(await self.req("scene", name="kino", members=self.members))

    async def activate(self, trigger=None):
        await self.confirm(
            await self.req("rule", scene="kino", trigger=trigger or self.trigger)
        )
        return next(iter(self.house.items(P, "rule")))

    async def test_stage_two_group_effects_and_no_automation(self):
        await self.setup(2, browser=True)
        self.assertFalse(self.sim.writes or self.second.writes)
        self.assertIn(
            "erfüllt",
            (
                await self.req(
                    "simulate", scene="kino", trigger=self.trigger, example=20
                )
            )["text"],
        )
        self.assertFalse(next(d for d in self.rows if d["kind"] == "mqtt")["values"])
        with self.assertRaises(ValueError):
            await self.activate()
        self.assertTrue((await self.req("play", name="kino"))["complete"])
        self.assertTrue(self.sim.state["on"] and self.second.state["on"])
        self.assertNotIn("aabbccddeeff", json.dumps(self.house.state(P)))
        self.assertFalse(self.house.state("Other")["scenes"])
        for item in self.members:
            item["command"] = {"op": "off"}
        await self.confirm(await self.req("scene", name="nacht", members=self.members))
        self.assertTrue((await self.req("play", name="nacht"))["complete"])
        self.assertFalse(self.sim.state["on"] or self.second.state["on"])

    async def test_simulation_uses_only_explicit_examples_or_authorized_current_readings(self):
        await self.setup()
        args = dict(scene="kino", trigger=dict(self.trigger, value=40))
        current = await self.req("simulate", **args)
        self.assertIn("Aktueller Stand · Bedingung nicht erfüllt", current["text"])
        for value in (0, 39.5, 40, 41):
            result = await self.req("simulate", **args, example=value)
            self.assertIn("Beispielwert " + str(value).replace(".", ",") + " lx", result["text"])
            self.assertEqual("Bedingung erfüllt" in result["text"], value < 40)
        for invalid in (None, True, "39,5", "falsch", -1):
            with self.assertRaises(ValueError):
                await self.req("simulate", **args, example=invalid)
        self.assertFalse(self.sim.writes or self.second.writes or self.house.items(P, "rule"))

    async def test_group_direct_control_independent_of_automation_levels(self):
        await self.setup(browser=True)
        self.grant(4, wled=0, home=0, nodes=0, house=0)
        self.assertEqual(self.house.state(P), {"level": 0})
        self.assertEqual(self.house.manual_scenes(P, self.s), ["kino"])
        self.assertTrue((await self.req("play", name="kino"))["complete"])
        self.d.rights.forget(P, "wled", self.l.get(P, self.first["device"]))
        self.assertFalse(self.house.manual_scenes(P, self.s))
        self.assertFalse((await self.req("play", name="kino"))["complete"])
        self.assertEqual((len(self.sim.writes), len(self.second.writes)), (1, 1))

    async def test_group_requires_matching_channel_for_every_light(self):
        await self.setup()
        first, second = (self.l.get(P, item["device"]) for item in (self.first, self.other))
        allow(self.d, P, "wled", first, session=self.s)
        allow(self.d, P, "wled", second, auto=True)
        self.assertFalse((await self.req("play", name="kino"))["complete"])
        self.assertFalse(self.sim.writes or self.second.writes)
        allow(self.d, P, "wled", second, session=self.s)
        self.assertTrue((await self.req("play", name="kino"))["complete"])
        self.assertTrue(self.sim.writes and self.second.writes)

    async def test_group_rechecks_grant_after_inspection_before_first_write(self):
        await self.setup(browser=True)
        inspect = self.l.inspect

        async def replace_grant(row):
            snapshot = await inspect(row)
            if row["device"] == self.other["device"]:
                self.d.rights.forget(P, "wled", row)
                allow(self.d, P, "wled", row, session=self.s)
            return snapshot

        with patch.object(self.l, "inspect", replace_grant):
            self.assertFalse((await self.req("play", name="kino"))["complete"])
        self.assertFalse(self.sim.writes or self.second.writes)
        self.assertTrue((await self.req("play", name="kino"))["complete"])

    async def test_clock_cannot_use_browser_permission_after_auto_revocation(self):
        await self.setup(auto=True)
        rid = await self.activate({"kind": "clock", "at": "21:00"})
        row = self.l.get(P, self.other["device"])
        self.d.rights.forget(P, "wled", row)
        allow(self.d, P, "wled", row, session=self.s)
        await self.house.tick(P)
        self.assertFalse(self.sim.writes or self.second.writes)
        self.assertFalse(self.house.state(P)["rules"][0]["enabled"])
        allow(self.d, P, "wled", row, auto=True)
        await self.house.tick(P)
        self.assertFalse(self.sim.writes or self.second.writes)
        await self.confirm(await self.req("resume", id=rid))
        await self.house.tick(P)
        self.assertTrue(self.sim.writes and self.second.writes)

    async def test_automatic_health_and_schedule_bound_to_pairing(self):
        await self.setup(two=False, auto=True)
        rid = await self.activate({"kind": "clock", "at": "21:00"})
        row = self.l.get(P, self.first["device"])
        self.d.rights.forget(P, "wled", row)
        with patch.object(self.l, "inspect", wraps=self.l.inspect) as inspect:
            await self.house.health_check(P)
            inspect.assert_not_awaited()
            allow(self.d, P, "wled", row, auto=True)
            await self.house.health_check(P)
            inspect.assert_not_awaited()
            await self.confirm(await self.req("resume", id=rid))
            await self.house.health_check(P)
            inspect.assert_awaited_once()
        await self.confirm(await self.l.request(P, self.s, {"verb": "forget", "value": {"device": row["device"]}}))
        await self.confirm(await self.l.request(P, self.s, {"verb": "pair", "value": dict(self.first, cap=4)}))
        new = self.l.get(P, row["device"])
        self.assertNotEqual(row["incarnation"], new["incarnation"])
        allow(self.d, P, "wled", new, auto=True)
        await self.house.tick(P)
        self.assertFalse(self.sim.writes)
        self.assertEqual(self.house.status[P, rid], "Gerät oder Freigabe geändert")

    async def test_no_write_on_busy_or_changed_controller(self):
        await self.setup(browser=True)
        self.second.state["pl"] = 3
        self.assertFalse((await self.req("play", name="kino"))["complete"])
        self.assertFalse(self.sim.writes or self.second.writes)
        self.second.state["pl"] = -1
        self.second.info["leds"]["count"] = 6
        await self.req("play", name="kino")
        self.assertFalse(self.sim.writes or self.second.writes)
        result = await self.req("diagnose")
        self.assertIn("1 Geräte", result["text"])
        self.assertFalse(self.sim.writes or self.second.writes)

    async def test_proof_and_scope(self):
        await self.setup(auto=True)
        with self.assertRaises(ValueError):
            await self.req(
                "scene", name="evil", members=[self.members[0], self.members[0]]
            )
        with self.assertRaises(ValueError):
            await self.req(
                "scene",
                name="evil",
                members=[
                    {"id": self.ids[0], "command": {"op": "solid", "brightness": 91}}
                ],
            )
        pre = await self.req("rule", scene="kino", trigger=self.trigger)
        with self.assertRaises(ValueError):
            await self.confirm(pre, "incorrect")
        pre = await self.req("rule", scene="kino", trigger=self.trigger)
        self.grant(3)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.house.items(P, "rule"))

    async def test_sensor_edge_hysteresis_staleness_and_background(self):
        await self.setup(auto=True)
        rid = await self.activate()
        self.f.sessions.clear()
        await self.house.tick(P)

        def reading(lux):
            self.house.mqtt[P][1]["wohnzimmer-fenster"][2]["lux"] = (
                time.monotonic(),
                lux,
            )

        reading(30)
        await self.house.tick(P)
        self.house.edges[P, rid]["pending"] -= 5
        await self.house.tick(P)
        self.assertTrue(self.sim.state["on"] and self.second.state["on"])
        reading(46)
        await self.house.tick(P)
        self.assertTrue(self.house.edges[P, rid]["active"])
        reading(55)
        await self.house.tick(P)
        self.assertFalse(self.house.edges[P, rid]["active"])
        self.house.mqtt[P] = (0, self.house.mqtt[P][1])
        await self.house.tick(P)
        self.assertNotIn((P, rid), self.house.edges)
        self.assertEqual(len(self.sim.writes), 1)

    async def test_media_reconnect_not_play_event(self):
        await self.setup(auto=True)
        t = dict(self.trigger, field="playing", op="eq", value=True)
        rid = await self.activate(t)
        values = self.house.mqtt[P][1]["wohnzimmer-fenster"][2]
        values["playing"] = (time.monotonic(), True)
        await self.house.tick(P)
        self.assertFalse(self.sim.writes)
        values["playing"] = (time.monotonic(), False)
        await self.house.tick(P)
        values["playing"] = (time.monotonic(), True)
        await self.house.tick(P)
        self.house.edges[P, rid]["pending"] -= 5
        await self.house.tick(P)
        self.assertTrue(self.sim.writes)

    async def test_clock_restart_dedup_and_notstopp(self):
        await self.setup(auto=True)
        rid = await self.activate({"kind": "clock", "at": "21:00"})
        self.f.sessions.clear()
        await self.house.tick(P)
        again = Center(self.d)
        again.clock = lambda: CLOCK
        await again.tick(P)
        self.assertEqual(len(self.sim.writes), 1)
        self.d.initiative.emergency(P)
        self.assertFalse(self.house.items(P, "rule")[rid]["enabled"])
        self.assertEqual(self.house.state(P), {"level": 0})

    async def test_user_off_has_priority_over_clock(self):
        await self.setup(auto=True)
        await self.activate({"kind": "clock", "at": "21:00"})
        await self.l.stop(P, "ecke")
        await self.house.tick(P)
        self.assertFalse(self.second.writes or self.sim.state["on"])
        self.assertIn("Vorrang", self.house.state(P)["events"][0]["message"])

    async def test_conflict_blocks_both(self):
        await self.setup(auto=True)
        t = {"kind": "clock", "at": "21:00"}
        await self.activate(t)
        await self.confirm(
            await self.req("scene", name="sonne", members=self.members[:1])
        )
        await self.confirm(await self.req("rule", scene="sonne", trigger=t))
        await self.house.tick(P)
        self.assertFalse(self.sim.writes or self.second.writes)
        self.assertIn("Gleichzeitige", self.house.state(P)["events"][0]["message"])

    async def test_aborted_during_preflight(self):
        await self.setup(auto=True)
        await self.activate({"kind": "clock", "at": "21:00"})
        inspect = self.l.inspect

        async def pause(row):
            await self.req("pauseAll")
            return await inspect(row)

        self.l.inspect = pause
        await self.house.tick(P)
        self.assertFalse(self.sim.writes or self.second.writes)

    async def test_partial_never_retries(self):
        await self.setup(auto=True)
        rid = await self.activate({"kind": "clock", "at": "21:00"})
        self.second.broken = True
        await self.house.tick(P)
        await self.house.tick(P)
        self.assertEqual(len(self.sim.writes), 1)
        self.assertFalse(self.house.items(P, "rule")[rid]["enabled"])
        self.assertIn("1 von 2", str(self.house.state(P)["events"]))

    async def test_mid_scene_policy_change_cannot_send_next(self):
        await self.setup(browser=True)
        issue = self.l.issue

        async def revoke(*args, **kwargs):
            result = await issue(*args, **kwargs)
            self.grant(4, house=0)
            return result

        self.l.issue = revoke
        self.assertFalse((await self.req("play", name="kino"))["complete"])
        self.assertTrue(self.sim.writes)
        self.assertFalse(self.second.writes)

    async def test_learn_only_confirmed_observations_and_optout(self):
        await self.setup(4, two=False, browser=True, auto=True)
        row = self.l.rows(P)[0]
        for n in range(3):
            self.house.clock = lambda n=n: CLOCK + timedelta(days=n, minutes=n)
            if self.sim.state["on"]:
                permit = self.d.rights.browser(P, self.s, "wled", row)
                await self.l.issue(P, self.s, row, {"brightness": 20}, permit=permit)
            else:
                await self.l.request(
                    P,
                    self.s,
                    {
                        "verb": "command",
                        "value": {
                            "device": "ecke",
                            "command": {"op": "solid", "brightness": 20},
                        },
                    },
                )
        self.assertFalse(self.house.items(P, "rule"))
        self.assertTrue(self.house.state(P)["proposals"])
        allow(self.d, P, "wled", row, adaptive=True)
        key = self.ids[0]
        self.house.adapt(P, key, self.house.sources(P)[1])
        rules = self.house.items(P, "rule")
        self.assertEqual(len(rules), 1)
        self.assertEqual(next(iter(rules.values()))["trigger"]["at"], "21:01")
        self.assertEqual(len(self.sim.writes), 3)
        self.assertTrue(self.house.state(P)["proposals"])
        await self.confirm(await self.req("learning", enabled=False))
        self.assertFalse(self.house.items(P, "history"))
        self.assertFalse(self.house.state(P)["rules"][0]["enabled"])
        self.d.wipe(P)
        self.assertFalse(self.house.items(P, "rule"))

    async def test_auto_health_reports_fault_and_recovery_only(self):
        await self.setup(auto=True)
        await self.house.health_check(P)
        self.assertFalse(self.house.checks)
        await self.activate()
        self.sim.info["live"] = True
        await self.house.health_check(P)
        self.assertFalse(self.house.checks[P, self.ids[0]][1])
        self.assertIn("gestört", self.house.state(P)["events"][0]["message"])
        self.sim.info["live"] = False
        self.house.next_check.clear()
        await self.house.health_check(P)
        self.assertTrue(self.house.checks[P, self.ids[0]][1])
        self.assertFalse(self.sim.writes or self.second.writes)

    async def test_room_binding_revalidated_and_no_arbitrary_actions(self):
        await self.setup(browser=True)
        with self.assertRaises(ValueError):
            await self.req(
                "scene",
                name="tor",
                members=[{"id": self.ids[0], "command": {"op": "unlock"}}],
            )
        self.d.nodes.store_room(
            P, twin.room({"name": "Flur", "width": 230, "depth": 190})
        )
        await self.confirm(await self.req("link", id=self.ids[0], room="Flur"))
        self.assertFalse(self.house.state(P)["scenes"][0]["ready"])
        self.assertFalse((await self.req("play", name="kino"))["complete"])
        self.assertFalse(self.sim.writes)
        self.s["private"] = True
        self.assertEqual(self.house.state(P), {"level": 0})
        with self.assertRaises(ValueError):
            await self.req("play", name="kino")

    async def test_level_three_proposal_not_armed(self):
        await self.setup(3, False, auto=True)
        for n in range(3):
            self.house.clock = lambda n=n: CLOCK + timedelta(days=n)
            self.house.manual(P, self.l.rows(P)[0], {"brightness": 23})
        self.assertFalse(self.house.items(P, "rule"))
        await self.confirm(await self.req("adopt", id=self.ids[0]))
        self.assertTrue(self.house.items(P, "rule"))
        self.grant(3, memory=0)
        self.assertFalse(self.house.state(P)["proposals"])


class Presence(unittest.IsolatedAsyncioTestCase):
    grant = esp.Devices.grant
    document = esp.Devices.document
    confirm = esp.Devices.confirm
    setUp = esp.Devices.setUp
    transport = esp.Devices.transport
    req = esp.Devices.req
    save = esp.Devices.save
    drain = esp.Devices.drain
    device = esp.Devices.device
    install = esp.Devices.install
    feed = esp.Devices.feed

    async def test_fresh_motion_only_no_guessing_from_silence(self):
        await self.install()

        def presence():
            return next(
                d for d in self.d.house.state(P)["devices"] if d["kind"] == "presence"
            )

        self.assertIs(presence()["values"]["presence"], True)
        await self.feed(3, motion=0)
        self.assertIs(presence()["values"]["presence"], False)
        self.h.live[esp.DEV]["stamp"] -= 60
        self.assertFalse(presence()["values"])
        self.assertFalse(presence()["online"])


class Background(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm
    setUp = http.Library.setUp
    network = http.Library.network
    register = http.Library.register
    call = http.Library.call
    req = http.Library.req
    save = http.Library.save
    trial = http.Library.trial

    async def enable(self):
        await self.register()
        await self.save()
        row = self.a.state(P)["devices"][0]
        await self.confirm(
            await self.req(
                "trial",
                device=http.DEV,
                digest=row["current"],
                monitor=True,
                permanent=True,
            )
        )
        self.f.sessions.clear()

    def restart(self):
        self.reader.last.clear()
        self.a = self.d.adapters = manager.Workshop(self.d)
        self.a.call = self.call

    async def test_durable_only_after_separate_consent(self):
        await self.enable()
        self.restart()
        await self.a.refresh()
        self.a.restore()
        await self.a.poll()
        self.assertEqual(self.get.await_count, 2)
        self.assertTrue(self.a.state(P)["devices"][0]["permanent"])
        self.assertIn("Temperatur", self.a.spoken(P))
        await self.req("stop", device=http.DEV)
        self.assertFalse(self.a.background_rows())

    async def test_address_change_or_revocation_discards_restart(self):
        await self.enable()
        self.restart()
        self.network({http.DEV: http.target(ip="192.168.65.88")})
        await self.a.refresh()
        self.a.restore()
        await self.a.poll()
        self.assertFalse(self.a.background_rows())
        self.assertEqual(self.get.await_count, 1)

    async def test_epoch_revocation(self):
        await self.enable()
        self.grant(3)
        self.assertFalse(self.a.background_rows())


class Speech(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.001
        self.bypass_signal()
        self.sim = light.Controller()
        self.l = self.front.desk.wled
        self.l.enabled = True
        self.l.call = self.sim.call
        self.startpatch(patch.object(gateway, "exchange", self.sim.exchange))
        await self.pair(light.PAIR)

    pair = light.Speech.pair

    async def test_personal_group_scene_command(self):
        ident = self.register(rights=["wled"])
        allow(self.front.desk, self.p, "wled", self.l.get(self.p, light.PAIR["device"]), voice=ident)
        await self.arm()
        house = self.front.desk.house
        target = next(r for r in house.state(self.p)["devices"] if r["kind"] == "wled")
        pre = await self.post(
            "desk",
            project=self.p,
            action="house",
            verb="scene",
            value={
                "name": "kino",
                "members": [
                    {"id": target["id"], "command": {"op": "solid", "brightness": 15}}
                ],
            },
        )
        self.assertEqual(pre.status, 200)
        result = await self.post(
            "desk",
            project=self.p,
            action="confirm",
            token=(await pre.json())["token"],
            code=self.code,
        )
        self.assertEqual(result.status, 200)
        self.text = "Aktiviere die Gruppenszene Kino."
        self.assertIn("bestätigt", (await (await self.speak()).json())["answer"])
        self.assertEqual(len(self.sim.writes), 1)
        self.assertFalse(self.up.requests)
        self.assertIsNone(voice.parse("Aktiviere nicht die Gruppenszene Kino."))
