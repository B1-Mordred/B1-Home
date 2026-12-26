"""One verified speaker, one tool policy on every admitted input."""
import base64
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_speakers as base
import test_voice_dialog as voice
from app import storage
from app.speakers import capabilities, commands, inputs, profiles


class Personal(base.Rig, unittest.IsolatedAsyncioTestCase):
    talk = voice.ShortWindow.talk
    token = voice.ShortWindow.token

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.number = 0
        self.h.selection.delay = .001
        self.bypass_signal()

    def add(self, i, *rights):
        fields = profiles.details(dict(name=f"Person{i}", role="admin", level=4, rights=list(rights)))
        return self.h.vault.enroll(self.p, fields, base.references(i))

    async def test_same_person_changes_device_then_another_speaks(self):
        self.add(0, "research", "context", "tasks")
        self.add(1, "calendar")
        self.assertEqual((await self.control("arm",channels=["browser", "device"])).status,200)
        with patch("app.webreports.report", AsyncMock(return_value=voice.hits())) as fetch:
            for i, opts in enumerate((dict(mic=""), dict(slot="2", mic="b"*64), dict(device=True))):
                self.assertIn("240 EUR", await self.talk(f"Suche nach Teleskop {i}", **opts))
            self.assertIn("Aufgaben", await self.talk("Welche Aufgaben sind offen?", device=True))
            self.proof = base.measure(1)
            with self.assertRaises(ValueError):
                await self.talk("Suche nach Polarlichtern", slot="2", mic="b"*64)
            with self.assertRaises(ValueError):
                await self.talk("Offene Aufgaben")
            self.assertIn("Stimmprofil",await self.talk("Hast du Internetzugang?",device=True))
            self.assertEqual(fetch.await_count, 3)

    async def test_action_and_revoke(self):
        ident = self.add(0, "research")
        await self.arm()
        with self.assertRaises(ValueError):
            await self.talk("Timer zwei Minuten")
        self.assertFalse(self.h.timers)
        serial = self.h.serial
        request = dict(id=ident, name="Person0", role="admin", level=4, rights=["timer"])
        self.assertEqual((await self.control("update", **request, code="wrong")).status,403)
        self.assertEqual((await self.control("update", **request)).status,200)
        self.assertEqual((await self.speak(2,serial=serial)).status,403)
        await self.arm()
        with patch("app.webreports.report", AsyncMock()) as fetch:
            with self.assertRaises(ValueError):
                await self.talk("Suche nach Mondphasen")
            fetch.assert_not_called()
        self.assertIn("Minuten", await self.talk("Timer drei Minuten"))

    async def test_source_status_agrees_with_tool_gates_without_running_them(self):
        self.add(0, "timer", "card", "light", "research")
        self.add(1, "files")
        await self.arm()
        with patch("app.webreports.report", AsyncMock()) as fetch:
            first = await self.talk("Welche Tools kannst du nutzen?")
            self.assertIn("Timer", first)
            self.assertIn("Aufgabenentwürfe", first)
            self.assertIn("Lichtvorschläge", first)
            self.assertIn("öffentliche Quellen", first)
            self.assertNotIn("Projektwissen", first)
            self.proof = base.measure(1)
            second = await self.talk("Welche Quellen hast du?", device=True)
            self.assertIn("Projektwissen", second)
            self.assertIn("Stimmprofil", second)
            self.assertNotIn("Aufgabenentwürfe", second)
            self.assertFalse(self.h.pending or self.h.timers or self.up.requests)
            fetch.assert_not_called()

    async def test_no_hardware_grant_or_claim_can_upgrade_a_speaker(self):
        self.add(0, "context")
        await self.arm("browser")
        view = await (await self.control("list")).json()
        self.assertNotIn("micGrants", view)
        self.assertNotIn("sources", view["profiles"][0])
        self.assertEqual(view["channels"], ["browser"])
        self.assertEqual(view["permissions"], profiles.RIGHTS)
        self.assertEqual(view["requires"], profiles.REQUIRES)
        for channels in ([], ["browser", "browser"], ["cam/.."], ["term/"], {"browser": 4}):
            self.assertEqual((await self.control("arm", channels=channels)).status,403)
        self.assertEqual((await self.control("arm", channels=["device"], code="bad")).status,403)
        self.assertEqual(self.h.sources, {"browser"})
        with patch("app.webreports.report", AsyncMock()) as fetch:
            self.text = "Suche im Internet nach Polarlichtern"
            headers = {**self.origin, "X-B1-Voice": self.h.serial, "X-B1-Input": "a"*64,
                       "X-B1-Role":"admin", "X-B1-Rights":"research,autoWeb", "X-B1-Level":"4"}
            res = await self.client.post("/api/voice-command", headers=headers, data=base.block())
            self.assertIn("Stimmprofil", (await res.json())["answer"])
            fetch.assert_not_called()

    async def test_camera_is_an_audio_input_and_a_separately_protected_video_source(self):
        self.add(0, "research", "autoWeb")
        await self.arm("browser","cam/diele")
        scope = SimpleNamespace(sid=self.sid, project=self.p)
        stream = SimpleNamespace(grant=SimpleNamespace(device="diele", scope=scope, cap=3),
                                 check=lambda flag: self.assertEqual(flag, "identify"),
                                 labels=lambda: self.fail("Video requires the scene permission"))
        with patch("app.webreports.report", AsyncMock(return_value=voice.hits())) as fetch:
            self.text = "Suche nach Teleskop"
            self.assertIn("240 EUR", await self.h.hear(self.sid,base.block(10),self.h.serial,stream))
            self.text = "Was kostet ein Teleskop aktuell?"
            await self.h.hear(self.sid,base.block(11),self.h.serial,stream)
            self.assertEqual(fetch.await_count,2)
            self.text = "Was siehst du?"
            self.assertIn("keine sichere",await self.h.hear(self.sid,base.block(12),self.h.serial,stream))
            stream.grant.device = "andere"
            with self.assertRaises(ValueError):
                await self.h.hear(self.sid,base.block(13),self.h.serial,stream)

    async def test_room_read_is_personal_and_never_opens_the_action_dispatcher(self):
        self.add(0, "tasks", "timer", "research")
        self.add(1, "calendar")
        await self.arm("browser","term/labor")
        display = self.front.desk.world.displays
        r = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")
        self.startpatch(patch.object(display,"access",return_value=(view,None)))

        async def speak(text):
            self.number += 1
            self.text = text
            return await display.speak(r, base64.b64encode(base.block(self.number)).decode(), output=False)

        with patch.object(display, "access", return_value=(None, {"room": "Labor"})):
            with self.assertRaises(ValueError):
                await speak("Welche Aufgaben sind offen?")
        self.assertIn("Aufgaben", (await speak("Was steht auf meiner Aufgabenliste?"))["text"])
        with self.assertRaises(KeyError):
            await speak("Timer fünf Minuten")
        self.assertFalse(self.h.timers)
        with patch("app.webreports.report", AsyncMock(return_value=voice.hits())) as fetch:
            self.assertIn("240 EUR", (await speak("Suche im Web nach Teleskop"))["text"])
            self.proof = base.measure(1)
            with self.assertRaises(ValueError):
                await speak("Meine Aufgaben")
            with self.assertRaises(ValueError):
                await speak("Suche nach Saturn")
            fetch.assert_awaited_once()

    async def test_revocation_invalidates_pending_approval_and_follow_up(self):
        ident = self.add(0, "card", "context")
        await self.arm()
        await self.talk("Erkläre die Komponenten des Orion")
        follow = self.token()
        self.assertTrue(follow)
        await self.talk("Neue Aufgabe Zeichnung abgeben",device=True)
        token = next(iter(self.h.pending))
        self.assertEqual((await self.control("update", id=ident, role="admin", name="Person0",
                                             level=4, rights=[])).status, 200)
        self.assertFalse(self.h.pending or self.h.dialog.windows or self.h.dialog.history)
        await self.arm()
        self.assertEqual((await self.control("approve", token=token)).status,403)
        self.assertFalse(await self.talk("Wie groß ist es?", follow=follow))


class Policy(unittest.TestCase):
    def test_command_permissions_fail_closed(self):
        for name, right in dict(timer="timer", card="card", light="light", ptz="ptz", files="files",
                                calendar="calendar", tasks="tasks", scene="scene", why="initiative",
                                mission="delegation", nav="partner", world="world", vacuum="vacuum",
                                nodes="nodes", web="research", handoff="handoff", preference="preferences").items():
            with self.subTest(intent=name):
                intent = commands.Intent(name, profiles.RIGHTS[right], "speakers")
                ctx = SimpleNamespace(ident="verified", intent=intent, cap=4, rights=())
                with self.assertRaises(ValueError):
                    capabilities.authorize(ctx)
                ctx.rights = (right,)
                capabilities.authorize(ctx)
                ctx.cap = profiles.RIGHTS[right]-1
                with self.assertRaises(ValueError):
                    capabilities.authorize(ctx)
                ctx.ident, ctx.cap = "", 4
                with self.assertRaises(ValueError):
                    capabilities.authorize(ctx)
        with self.assertRaises(ValueError):
            capabilities.authorize(SimpleNamespace(ident="x", intent=commands.Intent("new",1,"speakers")))

    def test_grants_are_explicit_and_never_assignable_by_input(self):
        opts = dict(name="Test", role="admin", level=4)
        self.assertFalse(profiles.details(opts)[2]["rights"])
        for patch_data in (dict(rights={"browser":["research"]}),dict(sources={"browser":4}),
                           dict(channels=["browser"]),dict(role="guest"),dict(rights=["autoWeb"]),
                           dict(rights=["pair"]),dict(rights=["files","files"]),dict(level=True),
                           dict(rights=["offline0","research"]),dict(rights=["shell"])):
            with self.subTest(data=patch_data), self.assertRaises(ValueError):
                profiles.details(dict(opts,**patch_data))


class Migration(unittest.TestCase):
    def test_legacy_conflicts_preserve_identity_not_extra_permissions(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            master = None
            if storage.cipher is not None:
                master = path/"key"
                master.write_text("a"*64)
            db = storage.connect(path/"speakers.sqlite", master=master)
            db.executescript("""
                CREATE TABLE profiles(id TEXT PRIMARY KEY,project TEXT NOT NULL,name TEXT NOT NULL,
                    role TEXT NOT NULL,sources TEXT NOT NULL,model TEXT NOT NULL,reference BLOB NOT NULL,
                    UNIQUE(project,name));
                CREATE TABLE browser_mics(project TEXT,browser TEXT,slot TEXT,stamp TEXT,expires INTEGER);
                INSERT INTO browser_mics VALUES('P','browser','0','private',2000000000);
            """ + profiles.SCHEMA)
            with db:
                db.execute("INSERT INTO station VALUES(1,'old')")
                db.execute("INSERT INTO protection VALUES(1,?)",(bytes(32),))
                db.execute("INSERT INTO face_reference VALUES('A','original',?)",(b"sample",))
                for i,(ident,project,levels,rights) in enumerate((
                        ("A","P",{"browser":4,"cam/diele":3},
                         {"browser":["research","autoWeb","files","offline1"],"cam/diele":["research","pair"]}),
                        ("B","P",{"browser":4},{"browser":["calendar"]}),
                        ("C","Q",{"device":4},{"device":["research","autoWeb"]}),
                        ("D","P",{"browser":0},{}))):
                    raw = b"".join(v.astype("<f4").tobytes() for v in base.references(i))
                    db.execute("INSERT INTO profiles VALUES(?,?,?,?,?,?,?)",
                               (ident,project,ident,"admin",json.dumps(levels),profiles.MODEL,raw))
                    db.execute("INSERT INTO voice_rights VALUES(?,?)",(ident,json.dumps(rights)))
            db.close()
            for attempt in range(2):
                v = profiles.Vault(path,master)
                try:
                    a = v.identify("P",base.measure())
                    self.assertTrue(v.protected)
                    self.assertEqual(a.level,3)
                    self.assertEqual(a.face_devices, ("cam/diele",))
                    self.assertEqual(set(a.rights), {"research","timer","card"})
                    self.assertTrue(a.review)
                    self.assertTrue(v.db.execute("SELECT 1 FROM face_reference WHERE id='A'").fetchone())
                    self.assertNotIn("research",v.identify("P",base.measure(1)).rights)
                    self.assertIn("autoWeb",v.identify("Q",base.measure(2)).rights)
                    self.assertEqual(v.identify("P",base.measure(3)).level,0)
                    self.assertEqual(inputs.load(v.db,"P"),["browser"])
                    self.assertEqual(inputs.load(v.db,"Q"),["device"])
                    self.assertFalse(v.db.execute("SELECT 1 FROM sqlite_master WHERE name='browser_mics'").fetchone())
                    self.assertNotIn("sources",[c[1] for c in v.db.execute("PRAGMA table_info(profiles)")])
                    self.assertEqual(bool(v.db.execute("SELECT 1 FROM station").fetchone()), bool(attempt))
                    self.assertEqual(v.fresh(a.ident,base.block()),not attempt)
                    if not attempt:
                        with v.db:
                            v.db.execute("INSERT INTO station VALUES(1,'new')")
                finally:
                    v.db.close()
