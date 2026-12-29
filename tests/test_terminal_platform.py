"""Fixed installations use the same local authorization path as expiring displays."""
import base64
import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.nodes import catalog
from app.world import stations
from app.world.terminal import Displays
from test_jarvis70 import GOAL, P, PAIR
import test_jarvis70 as base


class Fixed(unittest.IsolatedAsyncioTestCase):
    setUp = base.Companion.setUp
    grant = base.Companion.grant
    document = base.Companion.document
    req = base.Companion.req
    save = base.Companion.save
    confirm = base.Companion.confirm
    transport = base.Companion.transport

    async def pair(self, **kw):
        self.t = self.w.displays
        self.t.enabled = True
        options = dict(PAIR, fixed=True)
        options.update(kw)
        code = (await self.save("pair", **options))["pair"]
        response = await self.t.exchange("pair", "", dict(code=code))
        self.assertTrue(response["fixed"])
        self.key = response["token"]
        self.row = self.t.clients[catalog.digest(self.key.encode())]

    async def poll(self, **kw):
        return await self.t.exchange("poll", self.key, kw)

    async def test_device_survives_restart_but_content_does_not(self):
        await self.save("session", **GOAL)
        await self.pair()
        await self.save("transfer", name="werkbank", note="Nur bis zum Neustart")
        self.assertIn("Neustart", (await self.poll())["view"]["note"])
        self.assertNotIn(self.key, str(stations.inventory(self.w, P)))
        self.assertEqual(self.db.execute("SELECT digest FROM world_stations").fetchone()[0],
                         catalog.digest(self.key.encode()))
        old = self.row["identity"]
        await self.t.close()
        self.t = self.w.displays = Displays(self.w)
        self.t.enabled = True
        self.f.sessions.clear()
        locked = await self.poll()
        self.assertEqual(locked, dict(locked=True, view=None, fixed=True))
        self.f.sessions["new"] = self.s
        self.f.sessions["second"] = dict(self.s)
        self.assertTrue((await self.poll())["locked"])
        self.f.sessions.pop("second")
        poll = await self.poll(client="linux", build=1, audio="off", restart=True)
        self.assertIsNone(poll["view"])
        self.assertEqual(poll["station"]["room"], PAIR["room"])
        self.assertNotEqual(next(iter(self.t.clients.values()))["identity"], old)
        self.assertNotIn("Neustart", str(poll))
        self.assertFalse(self.t.focus)
        self.assertEqual(self.t.state(P)[0]["client"], "linux")
        self.w.halt(P, "disconnect", "werkbank")
        with self.assertRaises(KeyError):
            await self.poll()

    async def test_restart_counts_only_browser_sessions_as_owners(self):
        await self.pair()
        digest = catalog.digest(self.key.encode())
        for count in (0, 1, 2):
            with self.subTest(browsers=count):
                await self.t.close()
                self.t = self.w.displays = Displays(self.w)
                self.t.enabled = True
                # The internal device and the browsers can share the same project.
                self.f.sessions.clear()
                self.f.sessions["device"] = dict(self.s)
                browsers = [dict(self.s) for _ in range(count)]
                for index, session in enumerate(browsers):
                    self.f.sessions[f"browser-{index}"] = session

                state = await self.poll(restart=True)
                self.assertIsNone(state["view"])
                if count == 1:
                    self.assertFalse(state.get("locked"))
                    self.assertIs(self.t.clients[digest]["s"], browsers[0])
                else:
                    self.assertTrue(state["locked"])
                    self.assertNotIn(digest, self.t.clients)

    async def test_profile_bounds_and_device_ceiling(self):
        self.w.displays.enabled = True
        for changes in (dict(profile="compact", camera=True), dict(profile="display", talk=True),
                        dict(profile="owner"), dict(fixed=1)):
            with self.assertRaises(ValueError):
                await self.req("pair", **dict(PAIR, **changes))
        self.grant(3)
        with self.assertRaises(ValueError):
            await self.req("pair", **PAIR, fixed=True)
        self.assertIn("token", await self.req("pair", **PAIR))

    async def test_disconnect_while_offline_epoch_wipe_and_duplicate(self):
        await self.pair()
        self.t.drop(P)
        with self.assertRaises(ValueError):
            await self.req("pair", **PAIR)
        self.grant(4, terminals=3)
        self.assertTrue((await self.poll())["locked"])
        self.grant(4)
        self.assertTrue((await self.poll())["locked"])
        self.w.halt(P, "disconnect", "werkbank")
        self.assertFalse(stations.inventory(self.w, P))
        await self.pair()
        self.d.wipe(P)
        self.assertFalse(stations.inventory(self.w, P))
        with self.assertRaises(KeyError):
            await self.poll()

    async def test_project_stop_expiry_and_reboot_clear_all_grants(self):
        await self.save("session", **GOAL)
        await self.pair(talk=True)
        for mode in ("expire", "reboot", "gap"):
            await self.save("transfer", name="werkbank", note="Raumwechsel")
            previous = await self.poll()
            self.assertTrue(previous["view"])
            if mode == "expire":
                self.t.focus[P]["until"] = 0
            elif mode == "gap":
                self.row["last"] -= 13
            state = await self.poll(restart=mode=="reboot")
            self.assertIsNone(state["view"])
            self.assertNotEqual(previous["grant"], state["grant"])
        self.w.halt(P, "stop")
        with self.assertRaises(KeyError):
            await self.poll()

    async def test_shared_restriction_survives_process_restart(self):
        await self.save("session", **GOAL)
        await self.pair(talk=True)
        await self.save("transfer", name="werkbank")
        await self.confirm(self.d.assistance.request(P, self.s, dict(
            verb="shared", value=dict(name="werkbank", value=True))))
        await self.t.close()
        await self.poll()
        self.assertTrue(self.t.state(P)[0]["shared"])

    async def test_metadata_cannot_request_privileges_or_new_operations(self):
        await self.pair(profile="display")
        for payload in ({"client":"root"}, {"build":True}, {"audio":"admin"}, {"restart":1},
                        {"talk":True}, {"role":"owner"}, {"project":"Zwei"}, {"room":"Bad"}):
            with self.assertRaises(ValueError):
                await self.poll(**payload)
        state = await self.poll(client="esp32", build=1, audio="ready")
        self.assertFalse(state.get("talk"))
        self.assertFalse(self.row["talk"])
        with self.assertRaises(ValueError):
            await self.t.exchange("settings", self.key, {})

    async def test_full_voice_pipeline_scoped_actions_and_no_global_writes(self):
        await self.pair(talk=True)
        self.f.desk = self.d
        self.f.governor.voice = Mock()
        who = SimpleNamespace(level=3, ident="A", rights=["world"])
        hub = self.f.speakers = SimpleNamespace(
            serial=1, project=P, valid=lambda: True, enrollment=None, sources={"term/werkbank"},
            busy=False, limits=deque(), last_words={}, front=self.f,
            sound=SimpleNamespace(epoch=0, claim=lambda raw: True, muted=lambda: False),
            worker=AsyncMock(), vault=SimpleNamespace(
                identify=lambda p, proof: who, fresh=lambda name, b: True, profiles=lambda p: [who]))
        raw = base64.b64encode(b"a"*36000).decode()

        async def speak(text):
            hub.worker.return_value = {"text":text}
            return await self.t.speak(self.row, raw, output=False)

        self.assertNotIn("screen", await speak("Schalte den Nachtmodus ein"))
        who.rights.append("partner")
        self.assertEqual((await speak("Schalte den Nachtmodus aus"))["screen"], "bright")
        self.assertEqual((await speak("Zeig mir die Einstellungen"))["screen"], "options")
        self.assertIn("JARVIS", (await speak("Wer bist du"))["text"])
        self.assertNotIn("screen", await speak("Zeige die Raumwerte"))
        who.level = 4
        who.rights.append("settings")
        result = await speak("Stelle die Lautstärke auf 75 Prozent")
        self.assertNotIn("screen", result)
        self.assertIn("B1-Browser", result["text"])
        hub.sources.clear()
        with self.assertRaises(ValueError):
            await speak("Lies Antworten vor")
