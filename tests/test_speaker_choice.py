"""Browser-only verification. Isolated SQLCipher stores, test sessions, artificial vectors."""

import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import aiohttp
import test_speakers as base
from app import storage
from app.speakers import inputs, profiles
from app.speakers.hub import Speakers
from deploy import backup


class BrowserChoice(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def remember(self):
        response = await self.control("remember", channels=["browser"], consent=True)
        self.assertEqual(response.status, 200)

    async def status(self):
        return await (await self.client.get("/api/status")).json()

    async def test_unselected_sources_and_old_input_preferences_never_activate(self):
        self.register()
        await self.arm("browser", "device")
        await self.post("logout")
        await self.login()
        self.assertEqual((await self.status())["voiceMode"], "locked")
        for data in (dict(code="wrong"), dict(consent=1), dict(consent=False),
                     dict(channels=[]), dict(channels=["device"]), dict(channels=["browser", "device"]),
                     dict(channels=["cam/diele"]), dict(channels=["term/labor"])):
            reply = await self.control("remember", **dict(dict(consent=True, channels=["browser"]), **data))
            self.assertEqual(reply.status, 403)
        self.assertEqual((await self.control("remember", consent=True)).status, 403)
        self.assertIsNone(inputs.browser_choice(self.h.vault.db, self.p))
        await self.remember()
        self.assertFalse(self.h.owner or self.h.sources or self.h.wakes)
        self.assertEqual((await self.speak()).status, 403)
        self.assertEqual((await self.post("audio/acquire")).status, 200)
        self.assertEqual(self.h.sources, {"browser"})
        self.assertEqual(self.h.state("device"), "locked")
        self.assertEqual((await self.speak(device=True)).status, 403)
        await self.arm("device")
        self.assertFalse((await self.status())["voiceBrowser"])
        self.assertFalse((await self.status())["voiceRemembered"])
        self.assertNotEqual((await self.post("audio/acquire")).status, 200)
        await self.post("logout")
        await self.login()
        self.assertEqual((await self.status())["voiceMode"], "locked")

    async def test_browser_and_station_grants_cannot_resume_each_other(self):
        self.register()
        self.h.stations.device = "synthetic-pair"
        self.h.stations.binding = "a" * 64
        await self.remember()
        self.assertIsNone(self.h.stations.config)
        station = await self.control("stations", sources={"device": 3}, consent=True, resume=True)
        self.assertEqual(station.status, 200)
        self.assertIsNone(inputs.browser_choice(self.h.vault.db, self.p))
        denied = await self.control("remember", channels=["browser"], consent=True)
        self.assertEqual(denied.status, 403)
        self.assertEqual(self.h.state("device"), "verified")
        await self.control("stop")
        await self.remember()
        self.h.lock(shutdown=True)
        self.h.stations.load()
        self.assertFalse(self.h.stations.config or self.h.sources or self.h.wakes)
        self.assertEqual(self.h.state("device"), "locked")
        self.assertTrue((await self.status())["voiceRemembered"])

    async def test_authenticated_restart_logout_browser_resume_and_revocation(self):
        self.cap(3)
        ident = self.register(rights=["research", "context"])
        await self.remember()
        for _ in range(2):
            view = await self.status()
            self.assertEqual(view["voiceMode"], "verified")
            self.assertTrue(view["voiceRemembered"] and view["voiceBrowser"])
        self.assertIsNone(self.h.owner)
        self.assertFalse(self.h.wakes)
        self.assertEqual(self.started, ["speaker-ready"])
        await self.post("audio/acquire")
        old = self.h.serial
        self.h.lock(shutdown=True)
        restored = Speakers(self.front, Path(self.temp.name))
        self.addCleanup(restored.vault.db.close)
        self.assertIsNone(restored.owner)
        self.assertFalse(restored.wakes or restored.sources or restored.stations.config)
        self.assertEqual(restored.browser_mode(self.sid)[:2], ("verified", True))
        person = next(restored.vault.profiles(self.p))
        self.assertEqual((person.ident, person.level, person.rights), (ident, 4, ("context", "research")))
        row = restored.vault.db.execute("SELECT * FROM voice_browser").fetchone()
        self.assertEqual(tuple(row), (1, self.p, self.front.desk.policy.view(self.p)["epoch"], profiles.MODEL))
        self.assertEqual((await self.post("logout")).status, 200)
        self.assertEqual((await self.post("audio/acquire")).status, 401)
        await self.login()
        self.assertEqual((await self.post("audio/acquire")).status, 200)
        self.assertNotEqual(self.h.serial, old)
        self.assertEqual((await self.speak(serial=old)).status, 403)
        await self.post("logout")
        label = (await (await self.post("browser", action="request")).json())["label"]
        self.front.browsers.approve(label)
        for _ in range(2):
            self.assertTrue((await (await self.post("browser", action="resume")).json())["ok"])
            self.assertTrue((await self.status())["voiceRemembered"])
            self.assertEqual((await self.post("audio/acquire")).status, 200)
            session = self.front.sessions[self.h.owner]
            session["expiry"] = 0
        self.h.expire()
        self.assertIsNone(self.h.owner)
        await self.post("browser", action="resume")
        self.assertEqual((await self.post("audio/acquire")).status, 200)
        self.front.browsers.forget()
        self.assertFalse(self.h.valid())
        self.assertEqual((await self.post("audio/acquire")).status, 401)
        self.assertFalse((await (await self.post("browser", action="resume")).json())["ok"])

    async def test_two_browsers_never_take_over_on_poll_or_share_dialogue(self):
        self.register(rights=["context"])
        self.bypass_signal()
        self.h.selection.delay = .001
        await self.remember()
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as other:
            async def post(path, **body):
                return await other.post(self.site.make_url("/api/" + path), headers=self.origin, json=body)

            self.assertEqual((await post("login", code=self.code)).status, 200)
            first = (await (await self.post("audio/acquire")).json())["serial"]
            state = await (await post("speakers", project=self.p, action="list")).json()
            self.assertEqual(state["mode"], "locked")
            self.assertIn("anderen Anmeldung", state["reason"])
            self.assertEqual((await post("audio/acquire")).status, 403)
            self.assertEqual((self.h.owner, self.h.serial), (self.sid, first))
            self.assertEqual((await (await self.speak()).json())["answer"], "OK")
            self.assertTrue(self.h.dialog.token("browser/0"))
            self.assertEqual((await self.post("audio/release")).status, 200)
            state = await (await post("speakers", project=self.p, action="list")).json()
            self.assertEqual(state["mode"], "verified")
            self.assertEqual((self.h.owner, self.h.serial), (self.sid, first))
            self.assertFalse(state["pending"])
            lease = await (await post("audio/acquire")).json()
            self.assertFalse(lease["replyToken"] or self.h.dialog.history)
            self.assertNotEqual(first, lease["serial"])
            self.assertEqual((await self.speak(2, serial=first)).status, 403)
            self.assertEqual((await self.post("logout")).status, 200)
            self.assertEqual(self.h.serial, lease["serial"])
            self.assertEqual(len(self.up.requests), 1)

    async def test_second_tab_cannot_replace_or_release_the_active_microphone(self):
        self.register()
        await self.remember()
        async def send(path, marker):
            return await self.client.post("/api/audio/" + path, headers={**self.origin, "X-B1-Input":marker * 64})
        self.assertEqual((await send("acquire", "a")).status, 200)
        first = self.h.wakes.copy()
        self.assertEqual((await send("acquire", "b")).status, 409)
        self.assertNotEqual((await send("release", "b")).status, 200)
        self.assertEqual(self.h.wakes, first)
        self.assertEqual((await send("release", "a")).status, 200)
        self.assertEqual((await send("acquire", "b")).status, 200)

    async def test_stop_during_readiness_or_room_setup_cannot_restore_access(self):
        self.register()
        for step in ("speaker-ready", "room-reset"):
            await self.remember()
            started, resume = asyncio.Event(), asyncio.Event()

            async def gated(op, body):
                if op == step:
                    started.set()
                    await resume.wait()
                return await self.worker(op, body)

            self.h.worker.side_effect = gated
            attempt = asyncio.create_task(self.post("audio/acquire"))
            try:
                await asyncio.wait_for(started.wait(), 3)
                self.assertEqual((await self.post("audio/acquire")).status, 409)
                self.assertEqual((await self.control("stop")).status, 200)
            finally:
                resume.set()
                self.h.worker.side_effect = self.worker
            self.assertEqual((await attempt).status, 403)
            self.assertFalse(self.h.wakes or self.h.owner)
            self.assertFalse((await self.status())["voiceRemembered"])

    async def test_privacy_project_change_disabled_policy_and_hard_stop(self):
        self.register()
        await self.remember()
        for project, private in ((self.p, True), ("Anderes", False)):
            reply = await self.post("knowledge", action="settings", project=project, private=private, voiceMemory=False)
            self.assertEqual(reply.status, 200)
            self.assertEqual((await self.status())["voiceMode"], "locked")
            self.assertEqual((await self.post("audio/acquire")).status, 403)
        await self.post("knowledge", action="settings", project=self.p, private=False, voiceMemory=False)
        self.assertTrue((await self.status())["voiceRemembered"])
        self.cap(0)
        await self.login()
        self.assertEqual((await self.post("audio/acquire")).status, 403)
        self.cap(4)
        self.assertEqual((await self.post("audio/acquire")).status, 403)
        await self.remember()
        await self.control("stop")
        await self.login()
        self.assertEqual((await self.status())["voiceMode"], "locked")
        await self.remember()
        self.assertEqual((await self.post("desk", action="emergency")).status, 200)
        self.assertEqual((await self.post("audio/acquire")).status, 403)
        self.assertIsNone(inputs.browser_choice(self.h.vault.db, self.p))

    async def test_missing_channel_model_change_or_failed_initialization_fails_closed(self):
        self.register()
        await self.remember()
        with self.h.vault.db as db:
            db.execute("DELETE FROM voice_inputs")
        self.assertEqual((await self.post("audio/acquire")).status, 403)
        await self.remember()
        with self.h.vault.db as db:
            db.execute("UPDATE voice_browser SET model='different'")
        self.assertEqual((await self.post("audio/acquire")).status, 403)
        await self.remember()
        for replies in ([{"model":"wrong"}], [{"model":profiles.MODEL}, ValueError()]):
            self.h.worker.side_effect = replies
            self.assertEqual((await self.post("audio/acquire")).status, 403)
            self.assertFalse(self.h.owner or self.h.wakes)

    async def test_same_or_reordered_rights_keep_associations_and_real_revocation_is_scoped(self):
        rights = ["research", "context"]
        faces = ["cam/kueche", "cam/diele"]
        ident = self.register(rights=rights, faceDevices=faces)
        other = self.h.vault.enroll(self.p, profiles.details(dict(base.fields(), name="B")), base.references(1))
        db = self.front.desk.db
        controls = {(self.p, other), ("Anderes", ident)}
        all_rows = controls | {(self.p, ident)}
        def insert(row):
            db.execute("INSERT INTO initiative_voice VALUES(?,?,'{}')", row)
            db.execute("INSERT INTO partner_notes(project,person,expires) VALUES(?,?,4102444800)", row)
        def check(expected):
            for table in ("initiative_voice", "partner_notes"):
                self.assertEqual({tuple(r) for r in db.execute(f"SELECT project,person FROM {table}")}, expected)
        with db:
            for row in all_rows:
                insert(row)
        await self.remember()
        await self.control("list")
        check(all_rows)
        for name, order in (("Test", 1), ("Test", -1), ("Neuer Name", -1)):
            data = dict(base.fields(), id=ident, name=name, rights=rights[::order], faceDevices=faces[::order])
            self.assertEqual((await self.control("update", **data)).status, 200)
            check(all_rows)
            self.assertTrue((await self.status())["voiceRemembered"])
        for change in (dict(rights=["context"]), dict(level=3), dict(role="family"), dict(faceDevices=[])):
            data.update(change)
            self.assertEqual((await self.control("update", **data)).status, 200)
            check(controls)
            self.assertFalse((await self.status())["voiceRemembered"])
            with db:
                insert((self.p, ident))
            await self.remember()
        self.assertEqual((await self.control("remove", id=ident)).status, 200)
        check(controls)
        self.assertFalse((await self.status())["voiceRemembered"])


@unittest.skipUnless(storage.cipher, "SQLCipher im Docker-Image")
class RestoreChoice(unittest.TestCase):
    def test_restore_clears_the_choice_but_preserves_profiles(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("keys", "state", "backups"):
                (root / name).mkdir()
            (root / "keys/login").write_bytes(b"synthetic-login")
            env, key = root / "env", root / "master"
            env.write_bytes(b"TEST=1")
            key.write_text("ac" * 32)
            with patch.multiple(backup, root=root, dest=root/"backups", settings=env), patch.object(storage, "MASTER", key):
                backup.snapshot()
                vault = profiles.Vault(root/"state", key)
                try:
                    person = vault.enroll("P", profiles.details(base.fields()), base.references())
                    with vault.db:
                        inputs.save(vault.db, "P", ["browser"])
                        vault.db.execute("INSERT INTO voice_browser VALUES(1,'P',1,?)", (profiles.MODEL,))
                        vault.db.execute("INSERT INTO voice_evidence VALUES(?,?,'browser',1,1,'[]')",
                                         (person,bytes(32)))
                finally:
                    vault.db.close()
                backup.restore(next((root/"backups").iterdir()).name)
                vault = profiles.Vault(root/"state", key)
                try:
                    self.assertIsNone(inputs.browser_choice(vault.db, "P"))
                    self.assertEqual(next(vault.profiles("P")).ident, person)
                    self.assertFalse(vault.db.execute("SELECT id FROM voice_evidence").fetchall())
                    self.assertEqual(vault.db.execute("SELECT level FROM voice_optimization WHERE id=?",
                                                      (person,)).fetchone()[0],2)
                finally:
                    vault.db.close()
