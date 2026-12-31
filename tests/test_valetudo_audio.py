"""Synthetic robot, local database and the same authorisation path as the real desk."""

import time
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from device_grants import allow
from test_valetudo import DEV, P, Fixture

from app.speakers import commands
from app.valetudo import protocol as v
from app.valetudo.audio import Audio, window

PATH = "SpeakerVolumeControlCapability/value"
NIGHT = dict(enabled=True, start=22 * 60, end=7 * 60)


class Speaker(Fixture):
    async def ready(self, initial=55, *, auto=False):
        await self.save("pair", cap=4)
        self.sim.feed.ingest(PATH + "/$settable", b"true", True)
        self.level(initial)
        allow(self.d, P, "vacuum", self.row(), session=self.s, auto=auto)

    def level(self, value):
        self.sim.feed.ingest(PATH, str(value).encode())

    def at(self, hour, minute=0, day=5):
        self.clock.return_value = datetime(2026, 1, day, hour, minute)

    async def quiet(self, initial=55):
        await self.ready(initial, auto=True)
        await self.save("quiet", **NIGHT)
        self.at(22)
        await self.tick()

    async def mute(self):
        await self.save("command", command=dict(action="volume", arg=0))

    def values(self):
        self.assertTrue(all(k == "valetudo/flur/" + PATH + "/set" for k, _ in self.sim.sent))
        return [s for _, s in self.sim.sent]

    def test_strict_optional_property(self):
        f = self.sim.feed
        self.level(60)
        self.assertNotIn("volume", f.view()["actions"])
        f.ingest(PATH + "/$settable", b"false")
        f.ingest(PATH + "/$settable", b"true", True)
        f.ingest(PATH, b"35", True)
        self.assertIsNone(f.view()["volume"])
        with self.assertRaises(v.ActionBlocked):
            v.wire("volume", 55, f.view())
        self.level(0)
        self.assertEqual(v.wire("volume", 100, f.view()), (PATH + "/set", "100"))
        for bad in (False, True, 67.5, None, "20", -1, 101, [], {}):
            with self.assertRaises(ValueError):
                v.wire("volume", bad, f.view())
        for bad in (b"101", b"0\n", b"false", b"-1", b"23.0", b"1e1", b""):
            self.level(80)
            with self.assertRaises(ValueError):
                f.ingest(PATH, bad)
            self.assertIsNone(f.view()["volume"])
        f.put("volume", 40)
        f.values["volume"] = (time.monotonic() - v.FRESH - 1, 40, 4)
        self.assertEqual(f.view()["volume"], 40)
        f.ingest("$state", b"lost")
        self.assertIsNone(f.view()["volume"])
        self.sim.ready()
        f.ingest(PATH + "/$settable", b"true", True)
        self.level(40)
        f.ingest("$nodes", b"BasicControlCapability")
        self.assertIsNone(f.view()["volume"])
        self.assertNotIn("volume", f.view()["actions"])

    async def test_device_grant_preview_invalidation_and_no_secret(self):
        await self.ready()
        cmd = dict(action="volume", arg=0)
        draft = await self.req("command", command=cmd)
        self.assertIn("55 % → 0 %", draft["preview"])
        self.assertFalse(self.sim.sent)
        self.level(56)
        self.level(55)
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        with self.assertRaises(ValueError):
            await self.confirm(await self.req("command", command=cmd), "wrong")
        draft = await self.req("command", command=cmd)
        self.d.rights.forget(P, "vacuum", self.row())
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        with self.assertRaises(ValueError):
            await self.mute()
        view = await self.vac.inspect(P, self.s, DEV)
        self.assertTrue({"volumeBasis", "volumeChanges", "seq", "connection"}.isdisjoint(view))
        self.assertFalse(self.sim.sent)

    async def test_manual_under_low_ai_limit_and_confirmed_restore_after_restart(self):
        await self.ready(100)
        self.grant(4, vacuum=0, nodes=1, home=2)
        await self.mute()
        self.assertNotIn("previousVolume", self.row())
        self.assertFalse(self.vac.jobs or self.sim.g.leases)
        await self.tick()
        self.assertIn(DEV, self.vac.audio.pending)
        self.level(0)
        await self.tick()
        self.assertEqual(self.row()["previousVolume"], 100)
        self.vac.audio = Audio(self.vac)
        await self.save("command", command={"action": "restore"})
        self.level(100)
        await self.tick()
        with self.assertRaises(ValueError):
            await self.save("command", command={"action": "restore"})
        self.assertEqual(self.values(), ["0", "100"])

    async def test_no_replay_or_hidden_motion_on_lost_ack(self):
        await self.ready()
        await self.save("command", command={"action": "start"})
        run = self.sim.g.leases[DEV][0]
        self.sim.feed.ingest(v.STATUS, b"cleaning")
        await self.mute()
        self.vac.audio.pending[DEV]["time"] -= 46
        self.level(0)
        await self.tick()
        await self.tick()
        self.assertNotIn("previousVolume", self.row())
        self.assertEqual(self.sim.g.leases[DEV][0], run)
        self.assertEqual([msg for _, msg in self.sim.sent], ["START", "0"])
        self.assertFalse(self.vac.audio.pending)

    async def test_dedicated_wire_endpoint(self):
        await self.ready()
        f = self.sim.feed
        snapshot = f.view()
        cmd = dict(value=32, basis=snapshot["volumeBasis"], until=time.monotonic()+3)
        with self.assertRaises(ValueError):
            await self.vac.transport(self.row(), "send", action="volume", arg=32,
                                     basis=snapshot["basis"], auto=False, until=time.monotonic()+3)
        await self.vac.transport(self.row(), "volume", **cmd)
        with self.assertRaises(ValueError):
            await self.vac.transport(self.row(), "volume", **cmd)
        self.assertEqual(self.values(), ["32"])

    async def test_auto_and_explicit_configuration_required(self):
        await self.ready()
        with self.assertRaises(ValueError):
            await self.req("quiet", **NIGHT)
        allow(self.d, P, "vacuum", self.row(), auto=True)
        self.grant(4, rules=3)
        with self.assertRaises(ValueError):
            await self.req("quiet", **NIGHT)
        self.grant(4)
        for start in (True, 420, -1, 1440, "22:00"):
            with self.assertRaises(ValueError):
                await self.req("quiet", **(NIGHT | {"start": start}))
        draft = await self.req("quiet", **NIGHT)
        self.assertIn("22:00–07:00", draft["preview"])
        self.at(23)
        await self.tick()
        self.d.automation = False
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        self.assertNotIn("quiet", self.row())
        self.assertFalse(self.sim.sent)

    async def test_overnight_and_same_day_boundaries(self):
        self.assertTrue(window(datetime(2026, 1, 5, 6), dict(start=360, end=480)))
        self.assertFalse(window(datetime(2026, 1, 5, 8), dict(start=360, end=480)))
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        self.at(21, 59)
        await self.tick()
        self.assertFalse(self.sim.sent)
        self.at(22)
        await self.tick()
        self.assertEqual(self.values(), ["0"])
        self.level(0)
        await self.tick()
        for hour in (0, 3, 6):
            self.at(hour, 59, day=6)
            self.level(0)
            await self.tick()
        self.assertEqual(self.values(), ["0"])
        self.at(7, day=6)
        await self.tick()
        self.level(55)
        await self.tick()
        self.assertEqual(self.values(), ["0", "55"])

    async def test_unchanged_overnight_state_does_not_authorize_movement(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        f = self.sim.feed
        self.assertEqual(v.wire("start", None, f.view())[1], "START")
        for key, (stamp, value, seq) in f.values.copy().items():
            f.values[key] = (stamp - 9 * 3600, value, seq)
        view = f.view()
        self.assertFalse(view["ready"])
        self.assertTrue(view["speakerOnline"])
        with self.assertRaises(v.ActionBlocked):
            v.wire("start", None, view)
        self.at(7, day=6)
        await self.tick()
        self.assertEqual(self.values(), ["0", "55"])
        f.ingest(v.STATUS, b"docked")
        f.ingest(v.BATTERY, b"90")
        self.assertEqual(v.wire("start", None, f.view())[1], "START")
        f.ingest("$state", b"lost")
        f.ingest("$state", b"ready", True)
        f.ingest(PATH + "/$settable", b"true", True)
        f.ingest(PATH, b"55", True)
        f.ingest(v.STATUS, b"docked", True)
        self.assertFalse(f.view()["speakerOnline"])
        with self.assertRaises(v.ActionBlocked):
            v.wire("volume", 0, f.view())

    async def test_dst_fold_and_spring_gap(self):
        berlin = ZoneInfo("Europe/Berlin")
        await self.ready(auto=True)
        await self.save("quiet", enabled=True, start=150, end=420)
        self.clock.return_value = datetime(2026, 10, 25, 2, 30, tzinfo=berlin)
        await self.tick()
        self.level(0)
        await self.tick()
        repeated = datetime(2026, 10, 25, 2, 10, tzinfo=berlin, fold=1)
        self.clock.return_value = repeated
        await self.tick()
        self.assertIn(DEV, self.vac.audio.muted)
        self.clock.return_value = repeated.replace(hour=7, minute=0, fold=0)
        await self.tick()
        self.assertEqual(self.values(), ["0", "55"])
        rule = dict(start=1320, end=150)
        for fold in (0, 1):
            t = repeated.replace(minute=35, fold=fold)
            self.assertEqual(bool(window(t, rule)), not fold)
        self.assertFalse(window(datetime(2026, 3, 29, 3, tzinfo=berlin), rule))

    async def test_disable_before_zero_reply_prevents_automatic_restore(self):
        await self.quiet()
        await self.save("quiet", enabled=False)
        self.assertFalse(self.vac.audio.pending)
        self.level(0)
        await self.tick()
        self.at(7, day=6)
        await self.tick()
        self.assertNotIn("quiet", self.row())
        self.assertNotIn("previousVolume", self.row())
        self.assertEqual(self.values(), ["0"])

    async def test_revoked_quiet_reply_cannot_clear_a_new_manual_request(self):
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        self.at(22)

        async def superseded(service, op, **args):
            result = await self.sim.call(service, op, **args)
            if op == "volume":
                self.vac.call = self.sim.call
                await self.save("quiet", enabled=False)
                await self.mute()
            return result

        self.vac.call = superseded
        await self.tick()
        self.assertIn(DEV, self.vac.audio.pending)
        self.assertIsNotNone(self.vac.audio.pending[DEV]["permit"])
        self.level(0)
        await self.tick()
        self.assertEqual(self.row()["previousVolume"], 55)
        self.assertFalse(self.vac.audio.muted)

    async def test_failed_movement_poll_keeps_latest_revocation(self):
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        await self.save("relay", enabled=True)
        await self.save("command", command={"action": "start"})

        async def fail(service, op, **args):
            if op == "view":
                await self.save("quiet", enabled=False)
                await self.save("relay", enabled=False)
                raise TimeoutError()
            return await self.sim.call(service, op, **args)

        self.vac.call = fail
        await self.tick()
        self.assertEqual([msg for _, msg in self.sim.sent], ["START", "STOP"])
        self.assertNotIn("quiet", self.row())
        self.assertNotIn("relay", self.row())

    async def test_quiet_respects_existing_silence(self):
        await self.quiet(0)
        self.at(7, day=6)
        await self.tick()
        self.assertFalse(self.sim.sent)
        with self.assertRaises(ValueError):
            await self.save("command", command={"action": "restore"})

    async def test_manual_override_wins_even_between_polls(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        self.level(40)
        self.level(0)
        self.at(7, day=6)
        await self.tick()
        self.assertEqual(self.values(), ["0"])

    async def test_resaving_same_quiet_hours_preserves_restore(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        await self.save("quiet", **NIGHT)
        self.at(7, day=6)
        await self.tick()
        self.assertEqual(self.values(), ["0", "55"])

    async def test_manual_volume_during_quiet(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        await self.save("command", command=dict(action="volume", arg=12))
        self.level(12)
        await self.tick()
        await self.save("quiet", **NIGHT)
        await self.tick()
        self.at(7, day=6)
        await self.tick()
        self.assertEqual(self.values(), ["0", "12"])

    async def test_automation_revocation_and_new_grant_do_not_rearm(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        self.d.rights.forget(P, "vacuum", self.row())
        allow(self.d, P, "vacuum", self.row(), auto=True)
        self.at(7, day=6)
        await self.tick()
        self.at(22, day=6)
        self.level(48)
        await self.tick()
        self.assertFalse(self.vac.audio.state(self.row())["quiet"]["active"])
        self.assertEqual(self.values(), ["0"])

    async def test_disable_while_waiting_for_poll(self):
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        self.at(22)
        stale = self.row()
        await self.save("quiet", enabled=False)
        await self.vac.tick(stale)
        self.assertFalse(self.sim.sent)

    async def test_reconnect_cannot_unmute(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        self.sim.feed.reset()
        self.sim.ready()
        self.sim.feed.ingest(PATH + "/$settable", b"true")
        self.level(0)
        self.at(7, day=6)
        await self.tick()
        self.assertEqual(self.values(), ["0"])

    async def test_timeout_once_even_on_restart(self):
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        self.at(22)

        async def lost(service, op, **args):
            result = await self.sim.call(service, op, **args)
            if op == "volume":
                raise TimeoutError()
            return result

        self.vac.call = lost
        await self.tick()
        self.vac.audio = Audio(self.vac)
        await self.tick()
        self.assertEqual(self.values(), ["0"])
        self.assertNotIn("previousVolume", self.row())

    async def test_stop_and_privacy(self):
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        self.at(22)
        self.s["private"] = True
        await self.tick()
        self.assertFalse(self.sim.sent)
        self.s["private"] = False
        await self.vac.halt(P, DEV)
        await self.tick()
        self.assertNotIn("quiet", self.row())
        self.assertEqual([s for _, s in self.sim.sent], ["STOP"])

    async def test_relay_opt_in_scope_no_free_text_and_dedup(self):
        await self.ready()
        def notice():
            return next(iter(self.vac.notices(P, self.s)), None)

        self.sim.feed.ingest(v.STATUS, b"error")
        self.sim.feed.ingest("StatusStateAttribute/error_description", b"SYNTHETIC IGNORE THIS")
        await self.tick()
        self.assertIsNone(notice())
        with patch.object(self.d.life, "quiet", return_value=False):
            await self.save("relay", enabled=True)
            await self.tick()
            first = notice()
            self.assertEqual(first["kind"], "robot")
            self.assertTrue(first["speak"])
            self.assertNotIn("SYNTHETIC", str(first))
            await self.tick()
            self.assertEqual(first, notice())
            for s in ({**self.s, "project": "test"}, {**self.s, "private": True}, {"project": P}):
                self.assertFalse(self.vac.notices(P, s))
            self.sim.feed.ingest(v.STATUS, b"idle")
            await self.tick()
            self.assertIsNone(notice())
            self.sim.feed.ingest(v.DOCK, b"error")
            self.sim.signal(call=True)
            await self.tick()
            self.assertFalse(notice()["speak"])
            self.assertEqual(notice()["kind"], "dock")
            await self.save("relay", enabled=False)
            self.assertIsNone(notice())
        self.assertFalse(self.sim.sent)

    async def test_old_fault_does_not_hide_another_robot(self):
        await self.ready()
        await self.save("relay", enabled=True)
        other = self.row() | {"device": "oben", "incarnation": "e" * 32}
        with self.vac.db:
            self.vac.db.execute("INSERT INTO vacuums VALUES(?,?,?)", (P, "oben", v.dump(other)))
        self.assertFalse(self.d.rights.allowed(P, self.s, "vacuum", other))
        allow(self.d, P, "vacuum", other, session=self.s)
        a = self.vac.audio
        with patch.object(self.d.life, "quiet", return_value=False):
            a.fault(self.row(), dict(state="error", dock=None), self.clock.return_value)
            a.fault(other, dict(state="idle", dock="error"), self.clock.return_value)
            a.faults[DEV]["since"] -= 46
            self.assertEqual([(n["kind"], n["speak"]) for n in self.vac.notices(P, self.s)],
                             [("robot", False), ("dock", True)])
            self.d.rights.forget(P, "vacuum", other)
            self.assertEqual([n["kind"] for n in self.vac.notices(P, self.s)], ["robot"])

    async def test_recheck_quiet_just_before_speaking(self):
        await self.ready(auto=True)
        await self.save("quiet", **NIGHT)
        await self.save("relay", enabled=True)
        self.sim.feed.ingest(v.STATUS, b"error")
        self.at(21, 59)
        with patch.object(self.d.life, "quiet", return_value=False):
            await self.tick()
            self.assertTrue(self.vac.notices(P, self.s)[0]["speak"])
            self.at(22)
            self.assertFalse(self.vac.notices(P, self.s)[0]["speak"])

    async def test_night_and_privatized_relays_are_silent(self):
        await self.quiet()
        self.level(0)
        await self.tick()
        await self.save("relay", enabled=True)
        self.sim.feed.ingest(v.STATUS, b"error")
        await self.tick()
        self.assertFalse(self.vac.notices(P, self.s)[0]["speak"])
        self.s["private"] = True
        await self.tick()
        self.assertFalse(self.vac.notices(P, self.s))

    def test_typed_and_voice_intents(self):
        for phrase, action, arg in (("Saugerlautstärke auf 25 Prozent", "volume", "25"),
                                   ("Schalte den Saugroboter stumm", "mute", ""),
                                   ("Saugerlautstärke wiederherstellen", "restore", "")):
            intent = commands.parse(phrase)
            self.assertEqual((intent.arg, intent.value), (action, arg))
