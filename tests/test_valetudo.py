"""Valetudo through the real desk policy, confirmation and gateway without network or hardware."""

import asyncio
import json
import time
import unittest
import zlib
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import test_jarvis55 as base
import test_speakers as speakers
from device_grants import allow

from app.speakers import commands, profiles
from app.valetudo import control, voice
from app.valetudo import protocol as v
from app.valetudo.gateway import Gateway

P = base.P
DEV = "flur"
ROOM = {"action": "room", "arg": "Flur", "mode": "vacuum"}
WINDOW = {"days": [0, 3], "start": 540, "end": 1020, "minutes": 45}


def geo(name="unten"):
    return zlib.compress(
        json.dumps(
            {
                "metaData": {"version": 2, "mapId": name},
                "pixelSize": 5,
                "size": {"x": 500, "y": 500},
                "layers": [
                    {
                        "type": "segment",
                        "metaData": {"segmentId": "19"},
                        "compressedPixels": [n for y in range(2, 70) for n in (2, y, 70)],
                    }
                ],
                "entities": [
                    {"type": "robot_position", "points": [35, 30]},
                    {"type": "charger_location", "points": [100, 90]},
                ],
            }
        ).encode()
    )


class Sim:
    def __init__(self):
        self.sent = []
        self.g = Gateway("192.168.65.2", {DEV: {"link": "a" * 32}})
        self.g.client = SimpleNamespace(is_connected=lambda: True, publish=self.publish)
        self.g.connected(True)
        self.feed = self.g.feeds[DEV]
        self.ready()

    def ready(self):
        f = self.feed.ingest
        f("$state", b"ready")
        f("$nodes", ",".join(sorted({s.split("/")[0] for s in v.COMMANDS.values()})).encode())
        for k, options in v.PRESETS.items():
            f(v.COMMANDS[k] + "/$format", ",".join(options).encode(), True)
            f(v.COMMANDS[k], options[0].encode())
        f(v.SEGMENTS, b'{"19":"Eingang"}')
        f(v.MAP, geo())
        f(v.STATUS, b"docked")
        f(v.BATTERY, b"90")
        f(v.DOCK, b"idle")

    def publish(self, topic, value, qos, retain):
        if qos or retain:
            raise AssertionError("command must be volatile")
        self.sent.append((topic, value))
        return SimpleNamespace(rc=0)

    def signal(self, away=True, call=False):
        self.feed.signal = (time.monotonic(), {"ts": int(time.time()), "away": away, "call": call})

    async def call(self, service, op, **kwargs):
        if service != "vacuum":
            raise AssertionError(service)
        return await self.g.request(op, kwargs)


class Protocol(unittest.TestCase):
    def test_expired_motion_is_not_a_disconnect_or_a_new_state(self):
        f = v.Feed()
        f.ingest("$state", b"ready")
        f.ingest(v.STATUS, b"docked")
        f.values["state"] = (time.monotonic() - v.FRESH - 2, "docked", 1)
        f.ingest(v.STATUS, b"cleaning", retained=True)
        f.ingest(v.BATTERY, b"89")
        stale = f.view()
        self.assertGreater(stale["staleSeconds"], v.FRESH)
        self.assertIsNone(stale["state"])
        self.assertIsNone(stale["age"])
        self.assertFalse(stale["ready"])
        self.assertTrue(v.block_reason("start", stale))
        f.ingest(v.STATUS, b"docked")
        self.assertTrue(f.view()["ready"])
        self.assertIsNone(f.view()["staleSeconds"])
        f.ingest("$state", b"lost")
        self.assertIsNone(f.view()["staleSeconds"])
        f.ingest("$state", b"ready")
        self.assertFalse(f.view()["ready"])

    def test_only_live_telemetry_and_trusted_signal(self):
        f = v.Feed()
        f.ingest("$state", b"ready", True)
        f.ingest(v.STATUS, b"docked", True)
        self.assertFalse(f.view()["ready"])
        f.ingest(v.STATUS, b"docked")
        self.assertTrue(f.view()["ready"])
        raw = v.dump({"ts": int(time.time()), "away": True, "call": False}).encode()
        f.ingest("presence", raw, True)
        self.assertIsNone(f.view()["away"])
        f.ingest("presence", raw)
        self.assertTrue(f.view()["away"])
        with self.assertRaises(ValueError):
            f.ingest("presence", raw)
        with patch("app.valetudo.protocol.time.monotonic", return_value=time.monotonic() + 80):
            self.assertFalse(f.view()["ready"])
            self.assertIsNone(f.view()["away"])

    def test_malformed_map_never_reuses_old_frame(self):
        sim = Sim()
        for blob in (b"{}", geo() + b"garbage", zlib.compress(b" " * 5000000), geo()[:-5]):
            sim.g.receive("valetudo/flur/" + v.MAP, blob, False)
            self.assertFalse(sim.feed.view()["frame"])
        for bad in ("a/b", "x#", None, "Flur", "+", "../evil", "x" * 32):
            with self.assertRaises(ValueError):
                v.ident(bad)

    def test_no_arbitrary_actions_or_payloads(self):
        sim = Sim()
        for key, arg in (
            ("room", "1"),
            ("zone", [0, 0, 50, 550]),
            ("start", True),
            ("set", "START"),
            ("fan", "hi"),
            ("water", {}),
            ("empty", "PERFORM"),
        ):
            with self.assertRaises(ValueError):
                v.wire(key, arg, sim.feed.view())
        sim.feed.ingest("$nodes", b"BasicControlCapability")
        with self.assertRaises(ValueError):
            v.wire("fan", "high", sim.feed.view())
        sim.feed.ingest(v.BATTERY, b"17")
        with self.assertRaises(ValueError):
            v.wire("start", None, sim.feed.view())

    def test_device_blockers_cover_station_power_and_call(self):
        sim = Sim()
        sim.feed.ingest(v.DOCK, b"drying")
        v.wire("start", None, sim.feed.view())
        with self.assertRaisesRegex(v.ActionBlocked, "Station ist beschäftigt"):
            v.wire("empty", None, sim.feed.view())
        sim.feed.ingest(v.DOCK, b"error")
        with self.assertRaisesRegex(v.ActionBlocked, "Störung"):
            v.wire("home", None, sim.feed.view())
        sim.feed.ingest(v.STATUS, b"returning")
        v.wire("pause", None, sim.feed.view())
        v.wire("stop", None, sim.feed.view())
        sim.feed.ingest(v.DOCK, b"idle")
        sim.feed.ingest(v.STATUS, b"docked")
        sim.feed.ingest(v.BATTERY, b"19")
        with self.assertRaisesRegex(v.ActionBlocked, "20 %"):
            v.wire("start", None, sim.feed.view())
        sim.feed.ingest(v.BATTERY, b"20")
        v.wire("start", None, sim.feed.view())
        sim.signal(call=True)
        with self.assertRaisesRegex(v.ActionBlocked, "Telefonat"):
            v.wire("start", None, sim.feed.view())


class Fixture(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.sim = Sim()
        self.vac = self.d.vacuum
        self.vac.enabled = True
        self.vac.call = self.sim.call
        self.d.automation = True
        self.addAsyncCleanup(self.vac.shutdown)
        clock = patch("app.valetudo.control.now_local", return_value=datetime(2026, 1, 5, 12, 30))
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def row(self):
        return self.vac.get(P, DEV)

    async def tick(self):
        await self.vac.tick(self.row())

    async def req(self, verb, **params):
        return await self.d.dispatch(
            P, self.s, {"action": "vacuum", "verb": verb, "value": dict(device=DEV, **params)}
        )

    async def save(self, verb, **params):
        return await self.confirm(await self.req(verb, **params))

    async def setup_room(self):
        await self.save("pair", cap=4)
        await self.confirm(
            await self.d.dispatch(
                P,
                self.s,
                {"action": "nodes", "verb": "room", "value": {"name": "Flur", "width": 300, "depth": 200}},
            )
        )
        await self.save("link", name="Flur", id="19")

    async def arm(self):
        await self.setup_room()
        allow(self.d, P, "vacuum", self.row(), session=self.s, auto=True)
        await self.save("rule", command=ROOM, schedule=WINDOW)


class Desk(Fixture):
    async def test_project_private_limits_and_no_secrets(self):
        await self.setup_room()
        self.assertNotIn("a" * 32, json.dumps(await self.vac.inspect(P, self.s, DEV)))
        with self.assertRaises(ValueError):
            await self.vac.inspect("Other", {"project": "Other"}, DEV)
        self.s["private"] = True
        self.assertFalse(self.vac.state(P)["devices"])
        with self.assertRaises(ValueError):
            await self.req("command", command=ROOM)
        self.s["private"] = False
        self.grant(4, home=1)
        self.assertIn("Simulation", (await self.req("simulate", command=ROOM))["text"])
        with self.assertRaises(ValueError):
            await self.req("command", command=ROOM)
        self.grant(4, vacuum=0)
        with self.assertRaises(ValueError):
            await self.req("simulate", command=ROOM)
        self.assertFalse(self.sim.sent)

    async def test_owner_single_use_proof_and_changed_map(self):
        await self.setup_room()
        allow(self.d, P, "vacuum", self.row(), session=self.s)
        pre = await self.req("command", command=ROOM)
        with self.assertRaises(ValueError):
            await self.confirm(pre, "incorrect")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.req("command", command=ROOM)
        self.sim.feed.ingest(v.MAP, geo("oben"))
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.sim.feed.ingest(v.MAP, geo())
        self.sim.feed.ingest(v.SEGMENTS, b'{"19":"Bad"}')
        with self.assertRaises(ValueError):
            await self.req("command", command=ROOM)
        self.assertFalse(self.sim.sent)

    async def test_display_matches_preview_for_each_basic_action(self):
        await self.save("pair", cap=3)
        allow(self.d, P, "vacuum", self.row(), session=self.s)
        for state, allowed in (
            ("docked", {"start", "empty", "home", "locate"}),
            ("cleaning", {"pause", "home", "locate"}),
            ("paused", {"start", "home", "locate"}),
            ("idle", {"start", "home", "locate"}),
            ("error", set()),
            ("stale", set()),
        ):
            if state == "stale":
                self.sim.feed.values["state"] = (time.monotonic() - v.FRESH - 1, "docked", 1)
            else:
                self.sim.feed.ingest(v.STATUS, state.encode())
            view = await self.vac.inspect(P, self.s, DEV)
            blockers = view["blockers"]
            self.assertNotIn("stop", blockers)
            for action in ("start", "empty", "pause", "home", "locate"):
                with self.subTest(state=state, action=action):
                    if action in allowed:
                        self.assertEqual(blockers[action], "")
                        pre = await self.req("command", command={"action": action})
                        self.assertIn("preview", pre)
                    else:
                        self.assertTrue(blockers[action])
                        with self.assertRaises(v.ActionBlocked) as exc:
                            await self.req("command", command={"action": action})
                        self.assertEqual(str(exc.exception), blockers[action])
        self.assertFalse(self.sim.sent)

    async def test_changed_state_invalidates_preview_even_if_start_stays_available(self):
        await self.save("pair", cap=3)
        allow(self.d, P, "vacuum", self.row(), session=self.s)
        for state, message in ((b"cleaning", "kein neuer Start"), (b"paused", "Vorschau geändert")):
            self.sim.feed.ingest(v.STATUS, b"docked")
            pre = await self.req("command", command={"action": "start"})
            self.sim.feed.ingest(v.STATUS, state)
            with self.assertRaisesRegex(v.ActionBlocked, message):
                await self.confirm(pre)
            self.sim.feed.ingest(v.STATUS, b"docked")
            with self.assertRaises(ValueError):
                await self.confirm(pre)
        self.assertFalse(self.sim.sent)

    async def test_zone_and_dock_actions(self):
        await self.save("pair", cap=3)
        allow(self.d, P, "vacuum", self.row(), session=self.s)
        await self.save("area", name="Tisch", box=[20, 30, 200, 210])
        pre = await self.req("command", command={"action": "zone", "arg": "Tisch"})
        await self.confirm(pre)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        zone = json.loads(self.sim.sent[0][1])["zones"][0]
        self.assertEqual(zone["points"]["pD"], {"x": 20, "y": 210})
        await self.vac.halt(P, DEV)
        self.assertEqual(self.sim.sent[-1][1], "STOP")
        await self.save("command", command={"action": "empty"})
        self.sim.feed.ingest(v.DOCK, b"emptying")
        await self.tick()
        self.assertFalse(self.vac.jobs)
        self.assertEqual(self.sim.sent[-1][1], "PERFORM")
        with self.assertRaises(ValueError):
            await self.req("command", command={"action": "empty"})

    async def test_two_stage_and_phone_pause_without_resume(self):
        await self.setup_room()
        allow(self.d, P, "vacuum", self.row(), session=self.s)
        self.sim.feed.ingest(v.COMMANDS["mode"], b"mop")
        await self.save("command", command=ROOM)
        self.assertEqual(self.sim.sent[0][1], "vacuum")
        await self.tick()
        self.assertEqual(len(self.sim.sent), 1)
        self.sim.feed.ingest(v.COMMANDS["mode"], b"vacuum")
        await self.tick()
        self.assertEqual(json.loads(self.sim.sent[-1][1])["segment_ids"], ["19"])
        self.sim.feed.ingest(v.STATUS, b"cleaning")
        await self.tick()
        self.assertTrue(self.vac.jobs[DEV]["started"])
        self.sim.signal(call=True)
        await self.tick()
        self.assertEqual(self.sim.sent[-1][1], "PAUSE")
        self.sim.feed.ingest(v.STATUS, b"paused")
        await self.tick()
        self.sim.signal(call=False)
        await self.tick()
        self.assertFalse(self.vac.jobs or self.sim.g.leases)
        self.assertEqual(len(self.sim.sent), 3)

    async def test_only_absent_continuous_during_grant_one_per_day(self):
        await self.arm()
        await self.tick()
        self.assertNotIn(DEV, self.vac.away)
        self.sim.signal()
        await self.tick()
        self.vac.away[DEV] -= 125
        with patch.object(self.d.nodes, "occupancy", return_value={"sources": {"PIR": True}}):
            await self.tick()
        self.assertFalse(self.vac.away)
        await self.tick()
        self.vac.away[DEV] -= 125
        self.sim.feed.ingest(v.BATTERY, b"49")
        await self.tick()
        self.assertFalse(self.sim.sent)
        self.sim.feed.ingest(v.BATTERY, b"90")
        await self.tick()
        self.assertEqual(self.row()["last"], "2026-01-05")
        self.sim.feed.ingest(v.STATUS, b"cleaning")
        await self.tick()
        self.sim.feed.ingest(v.STATUS, b"docked")
        await self.tick()
        await self.tick()
        self.assertEqual(len(self.sim.sent), 1)
        self.assertFalse(self.vac.jobs)
        self.assertFalse(control.Vacuums(self.d).arms)

    async def test_signal_loss_and_emergency(self):
        await self.arm()
        self.sim.signal()
        self.vac.away[DEV] = time.monotonic() - 125
        await self.tick()
        self.assertTrue(self.sim.g.leases)
        self.sim.feed.signal = None
        await self.tick()
        self.assertFalse(self.vac.arms or self.sim.g.leases)
        self.assertEqual(self.sim.sent[-1][1], "STOP")
        pre = await self.req("command", command=ROOM)
        self.d.initiative.emergency(P)
        await asyncio.gather(*self.vac.tasks)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.vac.state(P)["enabled"])

    async def test_end_of_window_or_rights(self):
        await self.arm()
        self.sim.signal()
        self.vac.away[DEV] = time.monotonic() - 125
        self.clock.return_value = datetime(2026, 1, 5, 17)
        await self.tick()
        self.assertFalse(self.sim.sent)
        self.grant(4, rules=3)
        self.assertFalse(self.vac.arms)
        with self.assertRaises(ValueError):
            await self.req("rule", command=ROOM, schedule=WINDOW)
        await self.save("command", command=ROOM)
        self.grant(2)
        await asyncio.gather(*self.vac.tasks)
        self.assertEqual(self.sim.sent[-1][1], "STOP")

    async def test_voice_draft_still_needs_owner(self):
        await self.setup_room()
        vault = profiles.Vault(self.root)
        self.addCleanup(vault.db.close)
        person = profiles.details(dict(speakers.fields("family"), rights=["vacuum"]))
        ident = vault.enroll(P, person, speakers.references())
        self.f.desk = self.d
        hub = self.f.speakers = SimpleNamespace(front=self.f, pending={}, available=True, vault=vault)
        allow(self.d, P, "vacuum", self.row(), voice=ident)
        ctx = SimpleNamespace(
            project=P,
            source="browser",
            rights={"vacuum"},
            cap=3,
            ident=ident,
            previous="",
            overlap=False,
            check=lambda: None,
        )
        intent = commands.parse("Sauge bitte den Flur")
        await voice.handle(hub, ctx, intent)
        self.assertFalse(self.sim.sent)
        token, (_, session, _, _) = hub.pending.popitem()
        await self.d.dispatch(P, session, {"action": "confirm", "token": token, "code": "owner"})
        self.assertEqual(len(self.sim.sent), 1)
        ctx.overlap = True
        with self.assertRaises(ValueError):
            await voice.handle(hub, ctx, intent)
        ctx.overlap = False
        await voice.handle(hub, ctx, commands.parse("Stoppe den Saugroboter"))
        self.assertEqual(self.sim.sent[-1][1], "STOP")
        path = v.COMMANDS["volume"]
        self.sim.feed.ingest(path + "/$settable", b"true", True)
        self.sim.feed.ingest(path, b"48")
        await voice.handle(hub, ctx, commands.parse("Schalte den Saugroboter stumm"))
        token, (_, session, preview, _) = hub.pending.popitem()
        self.assertIn("48 % → 0 %", preview)
        self.assertEqual(self.sim.sent[-1][1], "STOP")
        self.d.rights.forget(P, "vacuum", self.row())
        with self.assertRaises(ValueError):
            await self.d.dispatch(P, session, {"action": "confirm", "token": token, "code": "owner"})
        self.assertEqual(self.sim.sent[-1][1], "STOP")

    async def test_robot_without_mode_needs_explicit_hardware_authorization(self):
        await self.setup_room()
        allow(self.d, P, "vacuum", self.row(), session=self.s, auto=True)
        self.sim.feed.nodes.remove("OperationModeControlCapability")
        self.sim.feed.values.pop("mode")
        cmd = {"action": "room", "arg": "Flur"}
        with self.assertRaises(ValueError):
            await self.req("rule", command=cmd, schedule=WINDOW)
        await self.save("rule", command=cmd, schedule=WINDOW, physical=True)
        self.sim.signal()
        await self.tick()
        self.assertIn(DEV, self.vac.arms)
        self.sim.feed.ingest(v.COMMANDS["water"], b"high")
        await self.tick()
        self.assertFalse(self.sim.sent or self.vac.arms)

    async def test_reconnect_never_restores_authority(self):
        await self.arm()
        self.sim.signal()
        await self.tick()
        self.vac.away[DEV] -= 125
        self.sim.g.connected(False)
        self.sim.g.connected(True)
        self.sim.ready()
        self.sim.signal()
        await self.tick()
        self.assertFalse(self.vac.arms or self.sim.sent)

    async def test_event_between_polls_cancels_stable_absence(self):
        await self.arm()
        feed = self.sim.feed
        start = int(time.time()) - 3

        def put(stamp, away):
            feed.ingest("presence", v.dump({"ts": stamp, "away": away, "call": False}).encode())

        put(start, True)
        await self.tick()
        self.vac.away[DEV] -= 125
        put(start + 1, False)
        put(start + 2, True)
        await self.tick()
        self.assertFalse(self.sim.sent)
        self.assertLess(time.monotonic() - self.vac.away[DEV], 2)

    async def test_maintenance_units_battery_and_dedup(self):
        await self.save("pair", cap=2)
        f = self.sim.feed
        f.ingest("ConsumableMonitoringCapability/filter-main/$unit", b"%", True)
        f.ingest("ConsumableMonitoringCapability/filter-main", b"8")
        f.ingest(v.BATTERY, b"8")
        f.ingest(v.STATUS, b"error")
        self.assertEqual(f.view()["percent"], ["part:filter-main"])
        await self.tick()
        await self.tick()
        self.assertEqual(self.d.count(P), 1)
        body = self.db.execute("SELECT body FROM alerts WHERE project=?", (P,)).fetchone()[0]
        self.assertTrue(all(word in body for word in ("Wartung", "Akku", "Störung")))

    async def test_expired_ack_and_policy_during_confirmation(self):
        await self.setup_room()
        allow(self.d, P, "vacuum", self.row(), session=self.s)
        await self.save("command", command=ROOM)
        self.vac.jobs[DEV]["sent"] -= 46
        await self.tick()
        self.assertEqual(self.sim.sent[-1][1], "STOP")
        pre = await self.req("command", command=ROOM)

        async def revoke(service, op, **args):
            self.grant(1)
            return await self.sim.call(service, op, **args)

        self.vac.call = revoke
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertEqual(len(self.sim.sent), 2)

    async def test_lost_reply_to_send_stops_without_retry(self):
        await self.setup_room()
        allow(self.d, P, "vacuum", self.row(), session=self.s)

        async def lost(service, op, **args):
            result = await self.sim.call(service, op, **args)
            if op == "send":
                raise TimeoutError()
            return result

        self.vac.call = lost
        with self.assertRaises(TimeoutError):
            await self.save("command", command=ROOM)
        await asyncio.gather(*self.vac.tasks)
        await self.tick()
        self.assertEqual(len(self.sim.sent), 2)
        self.assertEqual(self.sim.sent[-1][1], "STOP")
        self.assertFalse(self.vac.jobs or self.sim.g.leases)

    async def test_privacy_and_wipe_hide_live_state(self):
        await self.arm()
        self.s["private"] = True
        await self.tick()
        self.assertFalse(self.vac.arms)
        self.assertFalse(self.vac.state(P)["devices"])
        self.vac.erase(P)
        self.assertFalse(self.vac.rows(P))
        self.assertIsNone(self.db.execute("SELECT 1 FROM vacuum_events WHERE project=?", (P,)).fetchone())

    async def test_caps_and_guarded_bind(self):
        self.grant(2)
        with self.assertRaises(ValueError):
            await self.req("pair", cap=3)
        await self.save("pair", cap=1)
        with self.assertRaises(ValueError):
            await self.req("area", name="Tisch", box=[20, 30, 200, 210])
        with self.assertRaises(ValueError):
            await self.req("pair", cap=2)
        await self.save("limit", cap=0)
        self.assertEqual((await self.vac.inspect(P, self.s, DEV))["level"], 0)
        self.assertFalse(self.sim.sent)
