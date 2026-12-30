"""Owner-side terminal administration with synthetic projects, sessions and devices."""

import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_device_rights as controls
import test_terminal_platform as platform
from app.nodes import catalog
from app.speakers import inputs
from app.world import stations
from test_jarvis70 import GOAL, P, PAIR


class StationSettings(unittest.IsolatedAsyncioTestCase):
    setUp = controls.DeviceRights.setUp
    grant = controls.DeviceRights.grant
    document = controls.DeviceRights.document
    confirm = controls.DeviceRights.confirm
    setup_mode = controls.DeviceRights.setup_mode
    rights = controls.DeviceRights.rights
    selection = controls.DeviceRights.selection
    authorize_light = controls.DeviceRights.allow
    wled = controls.DeviceRights.wled
    pair_light = controls.DeviceRights.pair
    req = platform.Fixed.req
    save = platform.Fixed.save
    pair_terminal = platform.Fixed.pair
    poll = platform.Fixed.poll

    async def asyncSetUp(self):
        self.w = self.d.world
        self.w.enabled = True
        self.addAsyncCleanup(self.w.shutdown)
        await self.pair_terminal()

    async def one(self, verb="pulse"):
        row, = (await self.req(verb))["stations"]
        return row

    @staticmethod
    def changes(row, **values):
        data = {field: row[field] for field in ("key", "revision", *stations.SETTINGS)}
        data.update(values)
        return data

    async def test_transfer_from_a_replaced_card_fails_before_preview(self):
        old = await self.one()
        await self.req("stationRevoke", key=old["key"])
        await self.pair_terminal()
        await self.save("session", **GOAL)
        with self.assertRaises(ValueError):
            await self.req("transfer", name="werkbank", key=old["key"], note="Alter Eintrag")
        await self.save("transfer", name="werkbank", key=(await self.one())["key"], note="Neuer Eintrag")

    async def test_old_schema_keeps_existing_registration_private(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("""CREATE TABLE world_stations (digest TEXT, project TEXT, name TEXT, room TEXT,
            profile TEXT, talk INTEGER, camera INTEGER, minutes INTEGER, epoch INTEGER, shared INTEGER)""")
        before = ("a" * 64, P, "test", "Flur", "compact", 1, 0, 10, 4, 1)
        db.execute("INSERT INTO world_stations VALUES(?,?,?,?,?,?,?,?,?,?)", before)
        stations.migrate(db)
        stations.migrate(db)
        self.assertEqual(db.execute("SELECT * FROM world_stations").fetchone(), before + ("", 0))

    async def test_active_offline_and_disabled_gateway_share_one_registration(self):
        await self.poll(client="linux", build=4, audio="blocked")
        row = await self.one("view")
        digest = catalog.digest(self.key.encode())
        self.assertEqual(row["key"], self.d.rights.key("terminal", digest))
        self.assertEqual((row["name"], row["project"], row["room"]), ("werkbank", P, "Werkstatt"))
        self.assertTrue(row["online"] and row["editable"])
        self.assertEqual((row["audio"], row["build"], row["minutes"]), ("blocked", 4, 10))
        self.assertNotIn(self.key, str(row))
        self.assertNotIn(digest, str(row))
        self.assertNotIn(self.row["identity"], str(row))
        self.assertNotIn("key", self.t.state(P)[0])
        self.t.drop(P)
        self.t.enabled = False
        offline = await self.one()
        self.assertFalse(offline["online"] or offline["active"] or offline["feed"])
        self.assertEqual((offline["key"], offline["revision"]), (row["key"], row["revision"]))
        await self.req("stationRevoke", key=row["key"])
        self.assertFalse((await self.req("pulse"))["stations"])

    async def test_confirm_settings_invalidates_views_and_preserves_id(self):
        await self.save("session", **GOAL)
        await self.save("transfer", name="werkbank", note="Synthetische Übergabe")
        original = await self.one()
        self.assertTrue(original["active"])
        change = self.changes(original, displayName="Seitenwand", room="Flur", minutes=21,
                              profile="compact", talk=True, shared=True)
        pre = await self.req("station", **change)
        self.assertIn("werkbank", pre["preview"])
        self.assertIn("Seitenwand", pre["preview"])
        self.assertNotIn(catalog.digest(self.key.encode()), str(pre))
        with self.assertRaises(ValueError):
            await self.confirm(pre, "falsch")
        self.assertEqual((await self.one())["revision"], original["revision"])
        self.assertTrue(self.t.focus)
        await self.save("station", **change)
        self.assertFalse(self.t.focus or self.t.clients)
        row = await self.one()
        self.assertNotEqual(row["revision"], original["revision"])
        self.assertEqual(row["key"], original["key"])
        self.assertTrue(row["deviceReason"] and row["shared"])
        for field in stations.SETTINGS:
            self.assertEqual(row[field], change[field])
        with self.assertRaises(ValueError):
            await self.req("station", **change)
        poll = await self.poll()
        self.assertEqual(poll["station"], {"name": "werkbank", "room": "Flur"})
        self.assertIsNone(poll["view"])
        self.assertNotIn("Seitenwand", str(poll))
        self.assertNotIn(row["key"], str(poll))
        self.assertTrue((await self.one())["shared"])
        self.assertFalse(self.d.rights.terminals(P))

    async def test_preview_rechecks_settings_session_and_replacement(self):
        row = await self.one()
        args = self.changes(row, displayName="Werkbank Nord")
        pre = await self.req("station", **args)
        with self.db:
            self.db.execute("UPDATE world_stations SET shared=1 WHERE project=?", (P,))
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        row = await self.one()
        pre = await self.req("station", **self.changes(row, displayName="Nord"))
        with patch.dict(self.s, expiry=0), self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.req("station", **self.changes(row, displayName="Süd"))
        await self.req("stationRevoke", key=row["key"])
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.pair_terminal()
        self.assertNotEqual((await self.one())["key"], row["key"])
        for verb, data in (("station", args), ("stationRevoke", {"key": row["key"]}),
                           ("stationRevoke", {"key": ""})):
            with self.subTest(verb=verb), self.assertRaises(ValueError):
                await self.req(verb, **data)
        self.assertEqual((await self.one())["displayName"], "")

    async def test_profile_bounds_and_immutable_project_and_id(self):
        row = await self.one()
        for invalid in (dict(displayName="A"*45), dict(displayName="\n"), dict(room=""),
                        dict(name="neu"), dict(project="Neu"), dict(fixed=False), dict(minutes=61),
                        dict(minutes=True), dict(shared=1), dict(camera=True, profile="compact"),
                        dict(talk=True, profile="display"), dict(profile="admin"), dict(revision="")):
            with self.subTest(fields=invalid), self.assertRaises(ValueError):
                await self.req("station", **self.changes(row, **invalid))
        self.assertEqual((await self.one())["revision"], row["revision"])
        for state in (dict(private=True), dict(voice=True), dict(expiry=0)):
            with patch.dict(self.s, **state), self.assertRaises(ValueError):
                await self.req("stationRevoke", key=row["key"])
        self.grant(4, terminals=3)
        stale = await self.one()
        self.assertFalse(stale["editable"])
        self.assertTrue(stale["stale"] and stale["reason"] and stale["deviceReason"])
        with self.assertRaises(ValueError):
            await self.req("station", **self.changes(stale, room="Nebenraum"))
        await self.req("stationRevoke", key=stale["key"])
        self.assertFalse((await self.req("pulse"))["stations"])

    async def test_owner_saves_station_settings_without_activating_blocked_features(self):
        await self.req("stationRevoke", key=(await self.one())["key"])
        self.grant(4, speakers=2, cameras=2, partner=2)
        await self.pair_terminal()
        row = await self.one()
        limits = self.d.policy.view(P)
        await self.save("station", **self.changes(row, displayName="Tafel", talk=True, camera=True, shared=True))
        saved = await self.one()
        self.assertEqual(saved["displayName"], "Tafel")
        self.assertTrue(saved["talk"] and saved["camera"] and saved["shared"])
        self.assertFalse(saved["online"])
        self.assertTrue((await self.poll())["locked"])
        self.assertEqual(self.d.policy.view(P), limits)

    async def test_setup_only_one_time_pairing_and_station_update(self):
        await self.req("stationRevoke", key=(await self.one())["key"])
        self.grant(4, world=0, memory=0, terminals=0)
        code = (await self.save("pair", **dict(PAIR, fixed=True)))["pair"]
        result = await self.t.exchange("pair", "", dict(code=code))
        self.assertTrue(result["fixed"])
        row = await self.one()
        self.assertTrue(row["editable"])
        await self.save("station", **self.changes(row, displayName="Eingang"))
        self.assertEqual((await self.one())["displayName"], "Eingang")
        self.assertFalse(self.t.clients)
        with self.assertRaises(ValueError):
            await self.save("pair", **dict(PAIR, name="gast", fixed=False))
        with self.assertRaises(ValueError):
            await self.req("session", **GOAL)

    async def test_temporary_station_can_only_be_disconnected(self):
        fixed = await self.one()
        pair = await self.save("pair", **dict(PAIR, name="gast"))
        token = (await self.t.exchange("pair", "", {"code": pair["pair"]}))["token"]
        temp, = [r for r in (await self.req("pulse"))["stations"] if r["name"] == "gast"]
        self.assertFalse(temp["editable"] or temp["fixed"])
        self.assertTrue(temp["reason"] and temp["deviceReason"])
        with self.assertRaises(ValueError):
            await self.req("station", **self.changes(temp, room="Neu"))
        await self.req("stationRevoke", key=temp["key"])
        self.assertEqual((await self.one())["key"], fixed["key"])
        with self.assertRaises(KeyError):
            await self.t.exchange("poll", token, {})

    async def test_scoped_device_list_preserves_only_own_grants_and_compatible_devices(self):
        await self.pair_light()
        await self.authorize_light("browser")
        await self.authorize_light("terminal")
        first = await self.one()
        await self.pair_terminal(name="zweites")
        second, = [r for r in (await self.req("pulse"))["stations"] if r["name"] == "zweites"]
        original = await self.rights()
        saved, = [g for g in original["grants"] if g["channel"] == "terminal"]
        light, = [r for r in original["devices"] if r["kind"] == "wled"]
        await self.rights("grant", device=light["key"], actor=second["key"], permanent=True, code="owner")
        rows, _ = await self.d.rights.inventory(P, self.s)
        rows += [("screen", {"id": "term.zweites", "binding": "e"*64, "name": "Nur Wiedergabe"}),
                 ("equipment", {"name": "Nur Status"}), ("shelly", {"name": "Nur Browser"})]
        with patch.object(self.d.rights, "inventory", AsyncMock(return_value=(rows, ""))):
            result = await self.rights(station=first["key"])
        actor, = result["actors"]
        self.assertEqual((actor["channel"], actor["key"]), ("terminal", first["key"]))
        self.assertNotIn("screen", actor["kinds"])
        self.assertEqual([r["key"] for r in result["devices"]], [light["key"]])
        self.assertEqual(result["devices"][0]["channels"], ["terminal"])
        self.assertEqual(result["grants"], [saved])
        self.assertNotIn("zweites", str(result))
        self.assertEqual(len((await self.rights())["grants"]), 3)
        self.assertFalse(self.light.writes)

    async def test_invalid_filters_never_return_the_project_list(self):
        row = await self.one()
        with self.assertRaises(ValueError):
            await self.rights(station=row["key"])
        await self.setup_mode()
        browser = self.d.rights.key("browser", self.s["deviceBrowser"])
        await self.pair_terminal(profile="display", name="tafel")
        display, = [r for r in (await self.req("pulse"))["stations"] if r["profile"] == "display"]
        with patch.object(self.d.rights, "inventory", AsyncMock()) as inventory:
            for key in ("", None, [], {}, 0, "werkbank", "0"*64, browser, display["key"]):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    await self.rights(station=key)
            inventory.assert_not_awaited()
        await self.save("station", **self.changes(row, shared=True))
        with self.assertRaises(ValueError):
            await self.rights(station=row["key"])

    async def test_replacement_during_inventory_invalidates_device_list(self):
        await self.setup_mode()
        old = await self.one()

        async def change(p, _):
            self.w.halt(p, "disconnect", old["name"])
            stations.remember(self.w, "f"*64, dict(PAIR, p=p, epoch=self.w.epoch(p)))
            return [], ""

        with patch.object(self.d.rights, "inventory", side_effect=change), self.assertRaises(ValueError):
            await self.rights(station=old["key"])
        current = await self.one()
        self.assertNotEqual(current["key"], old["key"])
        self.assertEqual((await self.rights(station=current["key"]))["grants"], [])

    async def test_same_id_other_project_cannot_read_edit_or_revoke(self):
        other = "Nebenprojekt"
        self.d.set_policy(other, 4, self.d.policy.view(P)["tools"])
        session = dict(self.s, project=other)
        self.f.sessions["other"] = session
        stations.remember(self.w, "c"*64, dict(PAIR, p=other, room="Fremd", epoch=self.w.epoch(other)))
        own = await self.one()
        foreign, = (await self.w.request(other, session, {"verb": "pulse"}))["stations"]
        self.assertNotEqual(own["key"], foreign["key"])
        self.assertNotIn("Fremd", str(await self.req("view")))
        await self.setup_mode()
        with self.assertRaises(ValueError):
            await self.rights(station=foreign["key"])
        with self.assertRaises(ValueError):
            await self.req("station", **self.changes(foreign, room="Neu"))
        with self.assertRaises(ValueError):
            await self.req("stationRevoke", key=foreign["key"])
        self.assertEqual((await self.one())["key"], own["key"])
        self.assertEqual(len(stations.inventory(self.w, other)), 1)

    async def test_same_id_replacement_requires_explicit_voice_selection(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE voice_inputs(project TEXT PRIMARY KEY, names TEXT NOT NULL)")
        db.execute("CREATE TABLE voice_browser(slot INTEGER PRIMARY KEY, project TEXT, epoch INTEGER, model TEXT)")
        names = ["browser", "term/werkbank", "term/zweites"]
        inputs.save(db, P, names)
        inputs.save(db, "Nebenprojekt", names)
        person = SimpleNamespace(level=3, rights={"world"})
        hub = self.f.speakers = SimpleNamespace(
            project=P, sources=set(names), valid=lambda: True, enrollment=None,
            vault=SimpleNamespace(db=db, profiles=lambda p: [person]))
        old = await self.one()
        await self.req("stationRevoke", key=old["key"])
        self.assertEqual(hub.sources, {"browser", "term/zweites"})
        self.assertEqual(inputs.load(db, P), ["browser", "term/zweites"])
        self.assertEqual(inputs.load(db, "Nebenprojekt"), names)
        hub.sources.add("term/werkbank")
        inputs.save(db, P, names)
        await self.pair_terminal(talk=True)
        self.assertFalse(self.t.handsfree(self.row))
        self.assertNotIn("term/werkbank", inputs.load(db, P))
        hub.sources.add("term/werkbank")
        self.assertTrue(self.t.handsfree(self.row))


import test_speakers as voices


class TerminalInput(voices.Rig, unittest.IsolatedAsyncioTestCase):
    async def test_revocation_during_voice_activation_does_not_restore_old_choice(self):
        self.register()
        w = self.front.desk.world
        row = dict(p=self.p, name="raum", room="Labor", profile="full", talk=True, camera=False,
                   minutes=10, epoch=w.epoch(self.p))
        stations.remember(w, "a"*64, row)
        await self.arm("browser")
        self.assertEqual(inputs.load(self.h.vault.db, self.p), ["browser"])

        async def change(op, payload):
            if op == "speaker-ready":
                w.displays.revoke(self.p, "raum")
                stations.remember(w, "b"*64, row)
            return await self.worker(op, payload)

        self.h.worker.side_effect = change
        view = await (await self.control("list")).json()
        response = await self.control("arm", channels=["browser", "term/raum"],
                                      terminalRevision=view["terminalRevision"])
        self.assertEqual(self.h.worker.await_args.args[0], "speaker-ready")
        self.assertNotIn("term/raum", self.h.sources)
        self.assertEqual(inputs.load(self.h.vault.db, self.p), ["browser"])
        self.assertEqual(response.status, 403)

    async def test_old_browser_choice_cannot_assign_a_replacement_terminal(self):
        self.register()
        w = self.front.desk.world
        row = dict(p=self.p, name="raum", room="Labor", profile="full", talk=True, camera=False,
                   minutes=10, epoch=w.epoch(self.p))
        stations.remember(w, "a"*64, row)
        await self.arm("browser", "term/raum")
        old = await (await self.control("list")).json()
        w.displays.revoke(self.p, "raum")
        stations.remember(w, "b"*64, row)
        current = await (await self.control("list")).json()
        self.assertNotEqual(old["terminalRevision"], current["terminalRevision"])
        self.assertNotIn("term/raum", current["channels"])
        for extra in ({}, {"terminalRevision": old["terminalRevision"]}):
            self.assertEqual((await self.control("arm", channels=old["channels"], **extra)).status, 403)
            self.assertNotIn("term/raum", self.h.sources)
            self.assertEqual(inputs.load(self.h.vault.db, self.p), ["browser"])
        await self.arm("browser", "term/raum")
        self.assertIn("term/raum", self.h.sources)
