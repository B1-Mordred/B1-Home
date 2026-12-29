"""No hardware, broker, microphone, public service or credentials required."""

import asyncio
import json
import time
import unittest
from copy import deepcopy
from unittest.mock import patch

import test_jarvis55 as base
import test_speakers as speakers
from aiohttp import web
from device_grants import allow

from app.nodes import catalog
from app.speakers import commands, profiles, terminal
from app.wled import gateway, voice
from app.wled import protocol as v

P = base.P
IP = "192.168.65.40"
PAIR = {"device": "ecke", "name": "eckleuchte"}


class Controller:
    def __init__(self):
        self.info = {
            "mac": "aabbccddeeff",
            "leds": {"count": 28, "maxseg": 16, "lc": 3},
            "fxcount": 188,
            "live": False,
        }
        self.state = {
            "on": False,
            "bri": 64,
            "pl": -1,
            "ps": -1,
            "nl": {"on": False},
            "seg": [
                {
                    "id": 0,
                    "start": 0,
                    "stop": 28,
                    "fx": 0,
                    "col": [[255, 0, 0, 0]],
                    "on": True,
                }
            ],
        }
        self.gw = gateway.Gateway(
            gateway.devices("ecke=" + IP + ",regal=192.168.65.41")
        )
        self.writes = []
        self.broken = False

    async def call(self, service, op, **args):
        assert service == "wled"
        return await self.gw.request(op, args)

    async def exchange(self, ip, path, body=None):
        state = deepcopy(self.state)
        if path == "/json/si":
            info = deepcopy(self.info)
            if ip != IP:
                info["mac"] = "abcdefabcdef"
            return {"info": info, "state": state}
        assert path == "/json/state"
        if body is None:
            if self.broken:
                state["bri"] = 12
            return state
        self.writes.append(deepcopy(body))
        for key in ("on", "bri"):
            if key in body:
                self.state[key] = body[key]
        if "seg" in body:
            self.state["seg"] = [z for z in body["seg"] if z["stop"]]
        self.state["ps"] = -1
        return {"success": True}


class Protocol(unittest.TestCase):
    def setUp(self):
        self.sim = Controller()
        self.board = v.identity(self.sim.info)
        self.row = {"board": self.board, "maximum": 60}

    def test_only_unique_private_addresses_and_closed_operations(self):
        for raw in (
            "",
            "bad=id",
            "ecke=8.8.8.8",
            "e=127.0.0.1",
            "e=169.254.169.254",
            "a=wled.local",
            "e=10.0.0.1:8080",
            "a=10.0.0.1,a=10.0.0.2",
            "a=10.0.0.1,b=10.0.0.1",
            "e=192.168.1.1/cfg",
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                gateway.devices(raw)
        for cmd in (
            {"op": "preset", "ps": 3},
            {"op": "solid", "brightness": 61},
            {"op": "solid", "color": [1, 2, -1]},
            {"op": "chase", "speed": True},
            {"op": "dim", "brightness": 0},
            {"op": "solid", "stop": 29},
            {"op": "solid", "start": 5, "stop": 5},
            {"op": "solid", "reboot": True},
            {"op": "split", "cut": 0, "second": "rot"},
        ):
            with self.subTest(cmd=cmd), self.assertRaises(ValueError):
                v.design(self.row, cmd)

    def test_caps_and_normalized_zones_checked_on_both_sides(self):
        plan = v.design(
            self.row,
            {
                "op": "chase",
                "color": [5, 6, 7, 8],
                "start": 2,
                "stop": 5,
                "reverse": True,
            },
        )
        self.assertEqual(
            [(z["start"], z["stop"], z["fx"]) for z in plan["zones"]],
            [(0, 2, 0), (2, 5, 28), (5, 28, 0)],
        )
        self.assertTrue(plan["zones"][1]["rev"])
        view = v.status(self.sim.state)
        for board in (
            dict(self.board, slots=2),
            dict(self.board, white=False),
            dict(self.board, effects=28),
        ):
            with self.assertRaises(ValueError):
                v.wire(board, view, plan, 60)
        for bad in (
            {"fx": 1},
            {"start": 1},
            {"stop": 29},
            {"win": "&RB=1"},
            {"col": [[1, 2, 3]]},
        ):
            broken = deepcopy(plan)
            broken["zones"][1].update(bad)
            with self.assertRaises(ValueError):
                v.wire(self.board, view, broken, 60)
        rgb = dict(self.row, board=dict(self.board, white=False))
        self.assertEqual(
            v.design(rgb, {"op": "solid"})["zones"][0]["col"][0], [255, 255, 255, 0]
        )
        with self.assertRaises(ValueError):
            v.design(rgb, {"op": "solid", "color": "warmweiß"})

    def test_halo_phrase_only_targets_named_light(self):
        for phrase in ("HALO auf 30 Prozent","Dimme den Halo auf dreißig Prozent."):
            parsed = commands.parse(phrase)
            self.assertEqual((parsed.name,parsed.arg), ("wled","halo"))
            self.assertEqual(json.loads(parsed.value),dict(op="dim",brightness=30,room=""))
        for phrase in ("HALO nicht auf 30 Prozent","Halo auf 130 Prozent","Halo auf 30 Prozent und aus"):
            self.assertIsNone(voice.parse(phrase))

    def test_strict_voice_no_inferred_actions_or_secret_filter_bypass(self):
        for text in (
            "sage schalte die Eckleuchte aus",
            "nicht das Lauflicht starten",
            "starte das Lauflicht und öffne die Tür",
            "stelle die Eckleuchte nicht auf 30 %",
            "wie schalte ich die Eckleuchte an?",
            "licht im büro an",
        ):
            self.assertIsNone(voice.parse(text))
        with self.assertRaises(ValueError):
            commands.parse("stelle wled token auf 30 prozent warmweiß")
        self.assertEqual(commands.parse("Licht im Büro an").name, "light")

    def test_default_right_and_explicit_opt_out(self):
        for level, review, explicit, allowed in [
            (2, False, False, True),
            (1, False, False, False),
            (4, True, False, False),
            (4, False, True, False),
        ]:
            p = {"level": level, "rights": [], "review": review, "wledSet": explicit}
            self.assertEqual(
                "wled" in profiles.stored_policy("Test", "admin", p)[2]["rights"],
                allowed,
            )


class Transport(unittest.IsolatedAsyncioTestCase):
    async def test_real_http_json_only_no_redirects_no_retry(self):
        paths = []

        async def receive(request):
            paths.append(request.path)
            if len(paths) == 1:
                return web.json_response({"ok": 1})
            if len(paths) == 2:
                raise web.HTTPFound("/secret")
            if len(paths) == 3:
                return web.json_response({"long": "x" * gateway.LIMIT})
            return web.Response(text="{}")

        app = web.Application()
        app.router.add_route("*", "/{path:.*}", receive)
        runner = web.AppRunner(app)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        with patch.object(
            catalog, "address", return_value=f"127.0.0.1:{runner.addresses[0][1]}"
        ):
            self.assertEqual(await gateway.exchange(IP, "/json/si"), {"ok": 1})
            for _ in range(3):
                with self.assertRaises(ValueError):
                    await gateway.exchange(IP, "/json/state", {"on": False})
            with self.assertRaises(ValueError):
                await gateway.exchange(IP, "/json/cfg")
        self.assertEqual(paths, ["/json/si"] + ["/json/state"] * 3)


class Lights(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.l = self.d.wled
        self.l.enabled = True
        self.d.automation = True
        self.sim = Controller()
        self.l.call = self.sim.call
        self.addAsyncCleanup(self.l.shutdown)
        self.enterContext(patch.object(gateway, "exchange", self.sim.exchange))

    async def req(self, verb, **params):
        return await self.d.dispatch(
            P,
            self.s,
            {"action": "wled", "verb": verb, "value": {"device": "ecke", **params}},
        )

    async def pair(self, *, auto=False, **params):
        values = {**PAIR, **params}
        result = await self.confirm(await self.req("pair", **values))
        allow(self.d, P, "wled", self.l.get(P, values["device"]), session=self.s, auto=auto)
        return result

    async def test_default_direct_commands_unconfirmed_pair_rejected(self):
        self.grant(2)
        pre = await self.req("pair", **PAIR)
        self.assertIn(self.sim.info["mac"], pre["preview"])
        with self.assertRaises(ValueError):
            await self.confirm(pre, "bad")
        self.assertFalse(self.l.rows(P))
        await self.pair()
        self.assertEqual(self.l.state(P)["devices"][0]["level"], 2)
        cmd = {"op": "split", "color": "warmweiß", "second": "blau", "brightness": 30}
        self.assertIn("Vorschau", (await self.req("simulate", command=cmd))["text"])
        self.assertFalse(self.sim.writes)
        out = await self.req("command", command=cmd)
        self.assertIn("30 Prozent bestätigt", out["text"])
        post = self.sim.writes[0]
        self.assertEqual(post["bri"], 76)
        self.assertTrue(post["udpn"]["nn"])
        self.assertEqual(post["seg"][0]["col"][0], [0, 0, 0, 255])
        self.assertEqual(post["seg"][1]["start"], 14)
        await self.req("command", command={"op": "solid", "color": "rot"})
        self.assertEqual(self.sim.writes[-1]["seg"][-1], {"id": 1, "stop": 0})
        await self.req("command", command={"op": "dim", "brightness": 40})
        self.assertNotIn("seg", self.sim.writes[-1])
        self.assertIn("40 Prozent", (await self.req("view"))["text"])
        with self.assertRaises(ValueError):
            await self.req("timer", minutes=2)
        with self.assertRaises(ValueError):
            await self.l.stop("elsewhere", "ecke")
        self.assertIn("Aus bestätigt", (await self.l.stop(P, "ecke"))["text"])
        self.assertIn(
            "ist aus",
            (await self.req("command", command={"op": "dim", "brightness": 15}))[
                "text"
            ],
        )

    async def test_independent_sections_and_exact_brightness_ceiling(self):
        await self.pair(maximum=35)
        sections = [
            v.zone(0, 8, "warmweiß"),
            v.zone(8, 21, "blau", 28, True),
            v.zone(21, 28, "aus"),
        ]
        command = {"op": "zones", "brightness": 35, "zones": sections}
        await self.req("command", command=command)
        self.assertEqual(self.sim.state["bri"], 89)
        sections[0]["col"][0] = "grün"
        await self.req("command", command=command)
        first, last = self.sim.writes
        self.assertNotEqual(first["seg"][0]["col"], last["seg"][0]["col"])
        self.assertEqual(first["seg"][1:], last["seg"][1:])
        self.assertEqual(last["seg"][1]["fx"], 28)
        self.assertTrue(last["seg"][1]["rev"])
        with self.assertRaises(ValueError):
            await self.req("command", command=dict(command, brightness=36))

    async def test_active_by_default_when_gateway_ready_and_respects_opt_out(self):
        from app.wled.control import Lights

        with patch.dict("os.environ", {"B1_WLED_READY": "true"}, clear=True):
            self.assertTrue(Lights(self.d).enabled)
            self.f.remote = True
            self.assertFalse(Lights(self.d).enabled)
            self.f.remote = False
        with patch.dict(
            "os.environ", {"B1_WLED_READY": "true", "B1_WLED_ENABLED": "false"}
        ):
            self.assertFalse(Lights(self.d).enabled)

    async def test_no_write_on_swap_busy_stale_or_policy_change(self):
        pre = await self.req("pair", **PAIR)
        self.sim.info["mac"] = "eeeeeeeeeeee"
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.pair()
        cmd = {"op": "solid"}
        self.sim.info["live"] = True
        self.assertIn("Playlist", (await self.req("command", command=cmd))["text"])
        self.sim.info["live"] = False
        self.sim.info["leds"]["count"] = 16
        with self.assertRaises(ValueError):
            await self.req("command", command=cmd)
        self.sim.info["leds"]["count"] = 28
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.req("command", command=cmd)
        self.s["private"] = False
        self.grant(1)  # Project ceiling also applies to an explicitly authorized browser.
        await self.req("simulate", command=cmd)
        with self.assertRaises(ValueError):
            await self.req("command", command=cmd)
        self.assertFalse(self.sim.writes)

    async def test_stale_snapshot_and_replay_at_gateway(self):
        await self.pair()
        r = self.l.get(P, "ecke")
        view = await self.l.inspect(r)
        args = {
            "device": "ecke",
            "mac": r["board"]["mac"],
            "signature": catalog.digest(r["board"]),
            "plan": v.design(r, {"op": "solid"}),
            "maximum": 60,
            "stamp": view["view"]["stamp"],
        }
        for patch_arg in (
            {"until": 1},
            {"stamp": "x"},
            {"mac": "ab" * 6},
            {"maximum": 10},
        ):
            with self.assertRaises(ValueError):
                await self.sim.gw.request(
                    "apply", {**args, "until": time.monotonic() + 2, **patch_arg}
                )
        self.assertFalse(self.sim.writes)
        self.sim.broken = True
        out = await self.req("command", command={"op": "solid"})
        self.assertIn("nicht bestätigt", out["text"])
        self.assertEqual(len(self.sim.writes), 1)

    async def test_off_invalidates_queued_apply(self):
        await self.pair()
        started, release = asyncio.Event(), asyncio.Event()
        reads = 0

        async def delayed(*args):
            nonlocal reads
            reads += 1
            if reads == 2:
                started.set()
                await release.wait()
            return await self.sim.exchange(*args)

        with patch.object(gateway, "exchange", delayed):
            task = asyncio.create_task(self.req("command", command={"op": "solid"}))
            await asyncio.wait_for(started.wait(), 1)
            stop = asyncio.create_task(self.l.stop(P, "ecke"))
            await asyncio.sleep(0)
            release.set()
            await asyncio.gather(task, stop)
        self.assertEqual([x["on"] for x in self.sim.writes], [False])

    async def test_snapshot_not_a_preset_macro_and_schedule_revoked(self):
        await self.pair(cap=4, auto=True)
        await self.req(
            "command", command={"op": "chase", "color": "blau", "reverse": True}
        )
        self.sim.state.update(ps=7, win="&RB=1")
        await self.confirm(await self.req("capture", name="kino"))
        self.sim.state["seg"][0]["fx"] = 3
        with self.assertRaises(ValueError):
            await self.req("capture", name="blitz")
        await self.req("command", command={"op": "scene", "name": "kino"})
        self.assertEqual(self.sim.writes[-1]["seg"][0]["fx"], 28)
        self.assertFalse({"ps", "win"} & set(self.sim.writes[-1]))
        preview = await self.req("schedule", name="kino", minutes=2)
        self.assertFalse(self.l.jobs)
        await self.confirm(preview)
        self.assertEqual(self.l.expires["ecke"]["mode"], "Szene")
        self.grant(4, rules=2)
        self.assertFalse(self.l.jobs)
        await asyncio.sleep(0)
        self.assertFalse(self.sim.state["on"])

    async def test_once_only_scene_with_revalidation(self):
        await self.pair(cap=4, auto=True)
        await self.req("command", command={"op": "solid", "color": "rot"})
        await self.confirm(await self.req("capture", name="abend"))
        await self.l.stop(P, "ecke")
        preview = await self.req("schedule", name="abend", minutes=2)
        with patch("app.wled.control.asyncio.sleep", return_value=None):
            await self.confirm(preview)
            await self.l.jobs["ecke"]
        self.assertTrue(self.sim.state["on"])
        self.assertFalse(self.l.jobs)
        self.assertEqual(len(self.sim.writes), 3)
        await self.req("timer", minutes=2)
        self.l.abort(P)
        await asyncio.sleep(0)
        self.assertFalse(self.sim.state["on"] or self.l.jobs)

    async def test_timer_executes_or_cancels_and_emergency_latches(self):
        await self.pair(cap=3, auto=True)
        await self.req("command", command={"op": "solid"})
        await self.req("timer", minutes=2)
        with self.assertRaises(ValueError):
            await self.req("timer", minutes=181)
        await self.req("cancel")
        self.assertFalse(self.l.jobs)
        with patch("app.wled.control.asyncio.sleep", return_value=None):
            await self.req("timer", minutes=1)
            await self.l.jobs["ecke"]
        self.assertFalse(self.sim.state["on"])
        await self.req("command", command={"op": "solid"})
        await self.req("timer", minutes=2)
        self.d.initiative.emergency(P)
        await asyncio.sleep(0)
        self.assertFalse(self.sim.state["on"] or self.l.jobs)
        with self.assertRaises(ValueError):
            await self.req("command", command={"op": "solid"})
        await self.l.stop(P, "ecke")


class Speech(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.001
        self.bypass_signal()
        self.sim = Controller()
        self.l = self.front.desk.wled
        self.l.enabled = True
        self.l.call = self.sim.call
        self.startpatch(patch.object(gateway, "exchange", self.sim.exchange))
        await self.pair(PAIR)

    async def pair(self, data):
        r = await self.post(
            "desk", project=self.p, action="wled", verb="pair", value=data
        )
        self.assertEqual(r.status, 200, await r.text())
        out = await self.post(
            "desk",
            project=self.p,
            action="confirm",
            token=(await r.json())["token"],
            code=self.code,
        )
        self.assertEqual(out.status, 200, await out.text())

    async def test_verified_browser_and_usb_without_pin_ambiguity_and_off(self):
        self.cap(2)
        ident = self.register(role="guest", rights=["wled"])
        allow(self.front.desk, self.p, "wled", self.l.get(self.p, "ecke"), voice=ident)
        await self.arm()
        self.text = "Stelle die Eckleuchte auf 30 Prozent Warmweiß."
        self.assertIn("bestätigt", (await (await self.speak()).json())["answer"])
        self.assertEqual(self.sim.writes[-1]["seg"][0]["col"][0], [0, 0, 0, 255])
        self.text = "Starte ein blaues Lauflicht von oben nach unten"
        self.assertIn(
            "bestätigt", (await (await self.speak(2, device=True)).json())["answer"]
        )
        self.assertTrue(self.sim.writes[-1]["seg"][0]["rev"])
        self.text = "Beleuchte nur die obere Hälfte"
        await self.speak(3)
        self.assertEqual(self.sim.writes[-1]["seg"][1]["start"], 14)
        await self.pair({"device": "regal", "name": "regal"})
        allow(self.front.desk, self.p, "wled", self.l.get(self.p, "regal"), voice=ident)
        self.text = "WLED aus"
        self.assertIn("eindeutige", (await (await self.speak(4)).json())["answer"])
        self.assertEqual(len(self.sim.writes), 3)
        self.text = "Schalte die Eckleuchte aus."
        self.assertIn("Aus bestätigt", (await (await self.speak(5)).json())["answer"])
        self.assertFalse(self.sim.state["on"] or self.up.requests)

    async def test_uncertain_transcript_and_revocation_while_connecting(self):
        ident = self.register(rights=["wled"])
        allow(self.front.desk, self.p, "wled", self.l.get(self.p, "ecke"), voice=ident)
        await self.arm()
        self.text = "Schalte die Eckleuchte an"

        async def uncertain(op, body):
            if op == "stt":
                return {"text": self.text, "uncertain": True}
            return await self.worker(op, body)

        self.h.worker.side_effect = uncertain
        await self.speak()
        self.assertFalse(self.sim.writes)
        self.h.worker.side_effect = self.worker

        async def revoke(*args, **kwargs):
            result = await self.sim.call(*args, **kwargs)
            self.h.lock()
            return result

        self.l.call = revoke
        self.text = "Stelle die Eckleuchte auf Blau"
        await self.speak(2)
        self.assertFalse(self.sim.writes)

    async def test_revoked_speaker_and_personal_opt_out_survive_edits(self):
        ident = self.register(rights=[])
        vault = self.h.vault
        legacy = {"level": 4, "rights": [], "faceDevices": []}
        with vault.db:
            vault.db.execute(
                "UPDATE voice_rights SET rights=? WHERE id=?",
                (json.dumps(legacy), ident),
            )
        self.assertIn("wled", next(vault.profiles(self.p)).rights)
        self.assertTrue(
            vault.change(
                self.p, ident, profiles.details(dict(speakers.fields(), rights=[]))
            )
        )
        self.assertNotIn("wled", next(vault.profiles(self.p)).rights)
        await self.arm()
        self.text = "Schalte die Eckleuchte an"
        await self.speak()
        self.assertFalse(self.sim.writes)

    async def test_verified_private_room_only(self):
        self.front.desk.world.enabled = True
        ident = self.register(role="family", rights=["wled"])
        person = next(self.h.vault.profiles(self.p))
        allow(self.front.desk, self.p, "wled", self.l.get(self.p, "ecke"), voice=ident)
        room = {"p": self.p, "name": "flur", "identity": "a"}
        from app.world.terminal import voice_access

        self.assertFalse(voice_access(person, False))
        displays = self.front.desk.world.displays
        self.assertTrue(displays.light_access(room, person))
        self.assertFalse(displays.light_access(dict(room, shared=True), person))
        args = (person, "Schalte die Eckleuchte an", lambda: None, self.h.sound.epoch)
        for shared in (True, False):
            call = terminal.answer(
                self.front.desk.world,
                self.h,
                dict(room, shared=shared),
                *args,
                workspace=False,
            )
            if shared:
                with self.assertRaises(ValueError):
                    await call
            else:
                reply, _, _ = await call
                self.assertIn("bestätigt", reply)
        self.assertEqual(len(self.sim.writes), 1)
