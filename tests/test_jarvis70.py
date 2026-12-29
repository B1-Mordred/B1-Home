"""Cross-module safety and data-flow checks for the local workspace."""

import base64
import time
import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import test_jarvis65 as base
from device_grants import allow

from app import authority, studio, worldlab
from app.nodes import catalog as c
from app.nodes import twin
from app.speakers import commands, profiles
from app.world import model, objects, regulation

P = base.P
ROOM = base.ROOM["name"]
LIGHT, SECOND, SENSOR, MOTION, SPARE = [f"esp-{n:012x}" for n in range(1, 6)]
GOAL = dict(goal="An meiner TeSeek Mini Montierung weiterarbeiten", minutes=30, mode="auto")
Q = dict(
    room=ROOM,
    output="led",
    sensor=SENSOR,
    motion=MOTION,
    outputs=[LIGHT, SECOND],
    low=450,
    high=550,
    maximum=60,
    step=10,
    seconds=120,
    changes=12,
    watts=25,
    wh=5,
    adaptive=False,
)
PAIR = dict(name="werkbank", room="Werkstatt", minutes=10, camera=False, talk=False)


class Companion(unittest.IsolatedAsyncioTestCase):
    grant = base.Devices.grant
    document = base.Devices.document
    confirm = base.Devices.confirm
    transport = base.Devices.transport
    drain = base.Devices.drain

    def setUp(self):
        base.Devices.setUp(self)
        self.w = self.d.world
        self.addAsyncCleanup(self.w.shutdown)

    async def req(self, op, **args):
        return await self.d.dispatch(P, self.s, dict(action="world", verb=op, value=args))

    async def save(self, op, **args):
        return await self.confirm(await self.req(op, **args))

    async def room(self):
        await self.confirm(await base.Devices.req(self, "room", **base.ROOM))

    async def setup_devices(self, extra=False, *, authorize_outputs=False):
        await self.room()
        devices = {LIGHT: ["led"], SECOND: ["led"], SENSOR: ["lux"], MOTION: ["motion"]}
        if extra:
            devices[SPARE] = ["lux"]
        for dev, parts in devices.items():
            spec = c.profile(dict(board="esp32dev", parts=parts, maximum=60))
            r = dict(
                device=dev,
                project=P,
                name=dev,
                binding="b" * 32,
                generation="d" * 32,
                room=ROOM,
                x=11,
                y=10,
                spec=spec,
                cap=4,
                state="Bereit",
                note="",
                active=self.version,
                target="",
                manual={},
                rule=None,
                stats=twin.new_stats(twin.clock()),
            )
            self.h.save(r)
            values = dict(lux=160) if parts == ["lux"] else dict(motion=1) if parts == ["motion"] else {}
            self.rows[dev] = dict(
                age=0,
                sample=dict(
                    version=self.version, n=1, guard=True, levels=c.zero(spec), values=values, ack=0
                ),
            )
        await self.h.tick()
        self.assertEqual(len(self.h.live), len(devices))
        if authorize_outputs:
            for dev in Q["outputs"]:
                allow(self.d, P, "nodes", self.h.get(P, dev), auto=True)

    async def feed(self, lux=165, motion=1):
        for dev, row in self.rows.items():
            f = row["sample"]
            f["n"] += 1
            if dev in (SENSOR, SPARE):
                f["values"]["lux"] = lux
            if dev == MOTION:
                f["values"]["motion"] = motion
            cmd = self.h.lease.get(dev)
            if cmd:
                f.update(ack=cmd["seq"], levels=cmd["levels"].copy())
        if P in self.w.control.runs:
            self.w.control.runs[P]["changed"] -= 8
        await self.h.tick()

    async def test_graph_scope_grammar_and_file_provenance(self):
        await self.room()
        await self.save(
            "remember", kind="location", subject="GPS-Empfänger", value="Fach 2", room=ROOM, days=1
        )
        graph = (await self.req("view"))["graph"]
        self.assertIn("Sofa", [r["subject"] for r in graph["edges"]])
        self.assertFalse(model.graph(self.d, "Anderes")["records"])
        parsed = model.intent("Wo habe ich den GPS-Empfänger hingelegt?")
        self.assertIn("Fach 2", self.w.query(P, parsed))
        self.assertEqual(commands.parse("Wo habe ich den GPS-Empfänger hingelegt?").name, "world")
        self.assertEqual(
            model.intent("Jarvis, ich möchte heute Abend an meiner Teleskopmontierung weiterarbeiten")[
                0
            ],
            "resume",
        )
        self.assertEqual(model.intent("Halte meinen Arbeitsplatz zwischen 450 und 550 Lux")[0], "resume")
        doc = graph["docs"][0]
        ref = dict(id=doc["id"], hash=doc["hash"])
        self.assertIn("80 mm", (await self.req("open", **ref))["rows"][0]["body"])
        self.d.files._commit(P, doc["name"], b"neu", doc["hash"])
        with self.assertRaises(ValueError):
            await self.req("open", **ref)
        self.db.execute("UPDATE world_items SET expires=1")
        self.assertNotIn("Fach 2", self.w.query(P, parsed))
        self.assertEqual(self.w.issues(P)["expired"], 1)
        await self.save("repair")
        self.assertEqual(self.w.issues(P)["expired"], 0)

    async def test_plan_proof_revocation_privacy_and_finish(self):
        data = await self.req("design", **GOAL)
        self.assertEqual(data["plan"]["context"]["mode"], "assembly")
        self.assertIsNone(self.w.scene(P))
        with self.assertRaises(ValueError):
            await self.req("session", goal="Unbestimmt")
        pre = await self.req("session", **GOAL)
        self.document("TeSeek.txt", "Motor")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.req("session", **GOAL)
        with self.assertRaises(ValueError):
            await self.confirm(pre, "wrong")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.save("session", **GOAL)
        self.assertEqual(self.w.scene(P)["docs"][0]["name"], "TeSeek.txt")
        await self.save("finish", kind="checkpoint", subject="RA", value="Klemmung prüfen")
        self.assertIsNone(self.w.scene(P))
        self.assertIn("Klemmung prüfen", str((await self.req("design", **GOAL))["plan"]["phases"]))
        self.grant(1)
        with self.assertRaises(ValueError):
            await self.req("session", **GOAL)
        self.assertIn("plan", await self.req("design", **GOAL))
        self.grant(0)
        self.assertEqual((await self.req("view"))["level"], 0)
        self.grant(4)
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.req("design", **GOAL)

    async def test_image_uncertainty_no_raw_or_automatic_location(self):
        await self.room()
        frame = dict(
            risk=False, masked=False, signature=base64.b64encode(bytes(range(256)) * 3).decode()
        )
        with patch("app.world.objects.vision.sanitize", AsyncMock(return_value=frame)):
            a = await self.req("image", image="local")
            self.assertTrue(a["unclear"])
            await self.save("remember", kind="reference", subject="Halter", value="Oben", scan=a["scan"])
            self.assertNotIn(frame["signature"], str(self.w.references(P)))
            a = await self.req("image", image="local")
            self.assertEqual(a["candidate"], "Halter")
            with self.assertRaises(ValueError):
                await self.req(
                    "remember", kind="location", subject="Adapter", room=ROOM, value="A1", scan=a["scan"]
                )
            self.assertFalse(any(x["kind"] == "location" for x in model.items(self.db, P)))
            await self.save(
                "remember", kind="reference", subject="Adapter", value="Seite", scan=a["scan"]
            )
            self.assertTrue((await self.req("image", image="local"))["unclear"])
            frame["risk"] = True
            with self.assertRaises(ValueError):
                await self.req("image", image="x")
        with self.assertRaises(ValueError):
            objects.describe(base64.b64encode(bytes(768)))

    async def test_lesson_replay_and_prior_version(self):
        with patch("app.world.shelf.application", studio.process):
            a = await self.req(
                "trial", name="Montage", description="Zeichnung, dann Material, dann Protokoll", cards=[]
            )
            self.assertEqual(a["cards"], ["drawing", "parts", "record"])
            self.assertEqual(len(a["cases"]), 3)
            await self.save("teach", trial=a["trial"])
            with self.assertRaises(KeyError):
                await self.req("teach", trial=a["trial"])
            a = await self.req("trial", name="Montage", description="", cards=["next", "parts"])
            await self.save("teach", trial=a["trial"])
            new, old = self.w.lessons(P)
            self.assertEqual(new["version"], 2)
            self.assertFalse(old["active"])
            await self.save("restore", id=old["id"])
            await self.save("session", **GOAL, lesson=old["id"])
            self.assertEqual(self.w.scene(P)["phases"][0]["key"], "drawing")
            await self.save("retire", id=old["id"])
            self.assertIsNone(self.w.scene(P))
        with self.assertRaises(ValueError):
            worldlab.replay(dict(cards=["brief"], expected=["next"]))
        with self.assertRaises(ValueError):
            worldlab.validate(["shell"])

    async def test_regulation_requires_every_output_even_after_start(self):
        await self.setup_devices()
        allow(self.d, P, "nodes", self.h.get(P, LIGHT), auto=True)
        allow(self.d, P, "nodes", self.h.get(P, SECOND), session=self.s)
        self.assertIn("Simulation", (await self.req("simulate", **Q))["text"])
        with self.assertRaises(authority.Denied):
            await self.req("control", **Q)
        self.assertFalse(self.w.control.runs or self.h.lease)

        allow(self.d, P, "nodes", self.h.get(P, SECOND), auto=True)
        await self.save("control", **Q)
        await self.feed()
        self.assertEqual(set(self.h.lease), {LIGHT, SECOND})
        self.d.rights.forget(P, "nodes", self.h.get(P, SECOND))
        before = len(self.calls)
        await self.feed(350)
        await self.drain()
        self.assertFalse(self.w.control.runs or self.h.lease)
        self.assertNotIn("set", [op for op, _ in self.calls[before:]])

    async def test_cross_device_ack_effect_and_stop(self):
        await self.setup_devices(authorize_outputs=True)
        self.assertIn("Simulation", (await self.req("simulate", **Q))["text"])
        self.assertFalse(self.h.lease)
        await self.save("control", **Q)
        self.assertFalse(self.h.lease)
        await self.feed()
        self.assertEqual(set(self.h.lease), {LIGHT, SECOND})
        self.assertEqual(self.h.lease[LIGHT]["levels"]["led"], 10)
        await self.feed(350)
        self.assertEqual(self.h.lease[LIGHT]["levels"]["led"], 20)
        await self.feed(480)
        self.assertNotIn("Ziel gemessen", self.w.control.view(P)["note"])
        await self.feed(520)
        self.assertIn("Ziel gemessen", self.w.control.view(P)["note"])
        self.assertFalse(self.h.get(P, LIGHT)["manual"])
        await self.feed(motion=0)
        self.assertFalse(self.h.lease)
        self.assertFalse(self.w.control.view(P)["active"])
        await self.drain()
        self.assertGreaterEqual(sum(op == "stop" for op, _ in self.calls), 2)

    async def test_fallback_is_opt_in_and_control_cannot_expand(self):
        self.grant(3)
        await self.setup_devices(extra=True, authorize_outputs=True)
        with self.assertRaises(ValueError):
            await self.req("control", **dict(Q, standby=SPARE))

    async def test_preapproved_adaptive_changeover(self):
        await self.setup_devices(extra=True, authorize_outputs=True)
        await self.save("control", **dict(Q, standby=SPARE, adaptive=True))
        await self.feed()
        self.rows.pop(SENSOR)
        await self.feed(600)
        self.assertEqual(self.w.control.view(P)["sensor"], SPARE)
        self.assertEqual(self.w.control.view(P)["level"], 5)
        self.h.stop(P, LIGHT)
        self.assertFalse(self.h.lease)
        self.assertFalse(self.w.control.view(P)["active"])
        self.assertTrue(regulation.adjust(dict(Q, output="fan"), 25, 430, 10) == 15)

    async def test_stale_and_conflicting_measurements(self):
        await self.setup_devices(extra=True, authorize_outputs=True)
        self.rows[SPARE]["sample"]["values"]["lux"] = 999
        self.rows[SPARE]["sample"]["n"] += 1
        await self.h.tick()
        with self.assertRaises(ValueError):
            await self.req("control", **dict(Q, standby=SPARE))
        for change in (
            dict(maximum=61),
            dict(outputs=[LIGHT, LIGHT]),
            dict(low=800),
            dict(watts=400, wh=1),
        ):
            with self.assertRaises(ValueError):
                await self.req("control", **dict(Q, **change))
        await self.save("control", **Q)
        await self.feed()
        self.rows[SENSOR]["age"] = c.FRESH + 1
        await self.feed()
        self.assertFalse(self.h.lease)
        self.assertNotIn(P, self.w.control.runs)

    async def test_terminal_pair_one_use_scoped_display_and_expiry(self):
        t = self.w.displays
        t.enabled = True
        await self.save("session", **GOAL)
        code = (await self.save("pair", **PAIR))["pair"]
        key = (await t.exchange("pair", "", dict(code=code)))["token"]
        with self.assertRaises(KeyError):
            await t.exchange("pair", "", dict(code=code))
        self.assertIsNone((await t.exchange("poll", key, {}))["view"])
        await self.save("transfer", name="werkbank", note="RA prüfen", objects=[])
        view = (await t.exchange("poll", key, {}))["view"]
        self.assertEqual(view["note"], "RA prüfen")
        self.assertNotIn("Soll.txt", str(view))
        with self.assertRaises(ValueError):
            await t.exchange("control", key, Q)
        t.clients[c.digest(key.encode())]["expires"] = 0
        with self.assertRaises(KeyError):
            await t.exchange("poll", key, {})
        self.assertFalse(t.focus)

    async def test_control_ended_on_budget_and_other_session_cannot_transfer(self):
        await self.setup_devices(authorize_outputs=True)
        await self.save("control", **dict(Q, changes=1))
        await self.feed()
        await self.feed(340)
        self.assertFalse(self.h.lease)
        self.assertIn("Änderungslimit", self.w.control.view(P)["note"])
        await self.save("session", **GOAL)
        self.w.displays.enabled = True
        self.s = dict(project=P, private=False)
        self.f.sessions["another"] = self.s
        code = (await self.save("pair", **PAIR))["pair"]
        await self.w.displays.exchange("pair", "", dict(code=code))
        with self.assertRaises(ValueError):
            await self.req("transfer", name="werkbank")

    async def test_approval_race_and_emergency(self):
        await self.setup_devices(authorize_outputs=True)
        pre = await self.req("control", **Q)
        self.w.halt(P, "off")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.save("control", **Q)
        await self.feed()
        self.d.initiative.emergency(P)
        self.assertFalse(self.w.control.runs)
        self.assertFalse(self.h.lease)
        self.assertFalse(self.w.level(P))

    async def test_typed_lux_only_prepares_a_bounded_range(self):
        for text, expected in (
            ("Halte meinen Arbeitsplatz zwischen 450 und 550 Lux", [450, 550]),
            ("Regle das Licht auf 490 Lux", [440, 540]),
        ):
            self.w.query(P, model.intent(text), self.s)
            p = (await self.req("design", **self.s["worldDraft"]))["plan"]
            self.assertEqual(p["light"], expected)
            self.assertEqual(p["context"]["mode"], "home")
            self.assertFalse(self.w.control.runs)
        for text in (
            "Halte das Licht zwischen 550 und 450 Lux",
            "Regle mein Passwort auf 123 Lux",
            "Halte das Licht zwischen 9000 und 9999 Lux",
            "Schlüssel DE123456789012345678",
        ):
            with self.assertRaises(ValueError):
                await self.req("design", goal=text)

    async def test_real_milestones_material_and_reapproval(self):
        from app.partner import twin as parts

        m = parts.node(
            self.d,
            P,
            dict(
                name="Halter", area="Mechanik", value="80", unit="mm", reason="Skizze", stock=1, need=2
            ),
        )
        parts.save(self.db, P, {"Halter": m}, "Baugruppe", int(time.time()))
        q = base.base.order(milestones=["Halter prüfen", "Maß prüfen"])
        job = await self.confirm(
            await self.d.dispatch(P, self.s, dict(action="mission", verb="create", value=q))
        )
        await self.save("session", **GOAL)
        p = self.w.scene(P)
        self.assertIn("fehlt", p["issues"][0])
        self.assertIn("Halter prüfen", p["next"][0])
        self.assertEqual(p["job"], job["id"])
        await self.confirm(
            await self.d.dispatch(
                P, self.s, dict(action="mission", verb="next", value=dict(id=p["job"]))
            )
        )
        self.assertIn("Maß prüfen", self.w.scene(P)["next"][0])
        self.assertNotIn("Halter prüfen", str(self.w.scene(P)["next"]))

    async def test_fixture_usb_package_must_be_verified_on_b1(self):
        await self.setup_devices()
        dev = self.h.get(P, LIGHT)
        manifest = dict(
            device=LIGHT, spec=dev["spec"], binding=dev["binding"], version=self.version, sha="f" * 64
        )
        self.db.execute(
            "INSERT INTO node_releases VALUES(?,?,?,?,0)", (P, LIGHT, self.version, c.dump(manifest))
        )
        receipt = "f" * 24

        async def usb(service, op, **args):
            if op != "portable":
                return await self.transport(service, op, **args)
            self.assertEqual(service, "build")
            self.assertEqual(args, manifest)
            return dict(
                file="c" * 24 + ".b1",
                code="a" * 64,
                expires=int(time.time()) + 600,
                receipt=c.digest(receipt.encode()),
            )

        self.h.call = usb
        opts = dict(device=LIGHT, version=self.version, checked=True)
        with self.assertRaises(ValueError):
            await self.req("portable", **dict(opts, checked=False))
        result = await self.save("portable", **opts)
        self.assertEqual(self.h.get(P, LIGHT)["state"], "Pausiert")
        self.assertNotIn(result["kit"], str(await self.req("view")))
        with self.assertRaises(ValueError):
            await self.req("installed", **opts, receipt="e" * 24)
        await self.save("installed", **opts, receipt=receipt)
        await self.feed()
        self.assertEqual(self.h.get(P, LIGHT)["state"], "Test")
        self.h.live[LIGHT]["stamp"] -= 3
        await self.feed()
        self.assertEqual(self.h.get(P, LIGHT)["state"], "Bereit")
        self.assertTrue(self.h.release(dev, self.version)["tested"])

    async def test_learning_from_words_is_a_draft_only(self):
        parsed = model.intent("Lerne den Ablauf Zeichnung dann Material dann Sichtprüfung")
        text = self.w.query(P, parsed, self.s)
        self.assertIn("Entwurf", text)
        self.assertIn("zeichnung", (await self.req("view"))["instruction"])
        self.assertFalse(self.w.lessons(P))
        self.assertFalse(self.h.lease)
        with self.assertRaises(ValueError):
            await self.req(
                "trial", name="A", description="Material dann Zeichnung", cards=["drawing", "parts"]
            )
        with (
            patch("app.world.shelf.application", AsyncMock(return_value={"passed": True})),
            self.assertRaises(ValueError),
        ):
            await self.req("trial", name="A", description="Material", cards=[])

    async def test_source_tool_limit_applies_to_terminal_and_speech(self):
        from app.partner import twin as parts

        self.grant(4, partner=2)
        m = parts.node(
            self.d,
            P,
            dict(
                name="Halter", area="Mechanik", value="80", unit="mm", reason="Skizze", stock=1, need=2
            ),
        )
        parts.save(self.db, P, {"Halter": m}, "Baugruppe", int(time.time()))
        self.w.displays.enabled = True
        await self.save("session", **GOAL)
        code = (await self.save("pair", **PAIR))["pair"]
        await self.w.displays.exchange("pair", "", dict(code=code))
        with self.assertRaises(ValueError):
            await self.req("transfer", name="werkbank")
        ctx = SimpleNamespace(
            check=lambda: None,
            stream=None,
            overlap=False,
            cap=4,
            previous="",
            rights=["world", "partner", "delegation"],
        )
        with self.assertRaises(ValueError):
            self.w.query(P, ("resume", "Montage"), self.s, ctx)
        self.assertNotIn("worldDraft", self.s)

    async def test_terminal_scope_handoff_dialog_and_revoke(self):
        t = self.w.displays
        t.enabled = True
        await self.save("session", **GOAL)
        keys = []
        for name in ("flur", "werkbank"):
            code = (await self.save("pair", **dict(PAIR, name=name)))["pair"]
            keys.append((await t.exchange("pair", "", dict(code=code)))["token"])
        self.s["history"] = [[dict(content="Frage"), dict(content="Antwort")]]
        pre = await self.req("transfer", name="flur", dialog=True)
        self.s["history"][-1][1]["content"] = "Anderer Stand"
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.save("transfer", name="flur", dialog=True)
        self.assertIn("Anderer Stand", (await t.exchange("poll", keys[0], {}))["view"]["dialog"])
        await self.save("transfer", name="werkbank")
        self.assertIsNone((await t.exchange("poll", keys[0], {}))["view"])
        self.assertEqual((await t.exchange("poll", keys[1], {}))["view"]["dialog"], [])
        self.grant(4, terminals=1)
        self.assertFalse(t.clients)
        with self.assertRaises(ValueError):
            await self.req("pair", **PAIR)

    async def test_voice_is_limited_to_the_selected_display_and_fixed_phrases(self):
        t = self.w.displays
        t.enabled = True
        with self.assertRaises(ValueError):
            profiles.details(
                dict(
                    role="admin",
                    name="Anna",
                    sources={"term/werkbank": 4},
                    rights=["tasks"],
                )
            )
        await self.save("session", **GOAL)
        code = (await self.save("pair", **dict(PAIR, talk=True)))["pair"]
        key = (await t.exchange("pair", "", dict(code=code)))["token"]
        await self.save("transfer", name="werkbank")
        r = t.clients[c.digest(key.encode())]
        res = AsyncMock()
        res.status = 200
        res.read.return_value = b"a" * 100
        http = Mock()
        http.post.return_value.__aenter__ = AsyncMock(return_value=res)
        http.post.return_value.__aexit__ = AsyncMock(return_value=False)
        self.f.http = http
        self.f.voice_headers = {}
        self.f.governor.voice = Mock()
        who = SimpleNamespace(level=3, ident="A", rights=[])
        hub = SimpleNamespace(
            serial=1,
            project=P,
            valid=lambda: True,
            enrollment=None,
            sources={"term/werkbank"},
            busy=False,
            limits=deque(),
            last_words={},
            front=self.f,
            sound=SimpleNamespace(epoch=0, claim=lambda raw: True, muted=lambda: False, output=Mock()),
            worker=AsyncMock(return_value={"text": "Arbeitsstand"}),
            vault=SimpleNamespace(
                identify=lambda p, proof: who, fresh=lambda name, b: True, profiles=lambda p: []
            ),
        )
        self.f.speakers = hub
        raw = base64.b64encode(b"a" * 36000).decode()
        with self.assertRaises(ValueError):
            await t.speak(r, raw)
        who.rights = ["world"]
        hub.worker.return_value = {"text": "Licht einschalten"}
        with self.assertRaises(KeyError):
            await t.speak(r, raw)
        http.post.assert_not_called()
        hub.worker.return_value = {"text": "Arbeitsstand"}
        self.assertIn("Montage", (await t.speak(r, raw))["text"])
        self.assertFalse(self.h.lease)
        with self.assertRaises(ValueError):
            await t.speak(r, raw)
        t.drop(P)
        with self.assertRaises(ValueError):
            await t.speak(r, raw)

    async def test_correct_does_not_keep_superseded_data(self):
        a = dict(kind="preference", subject="Material", value="Aluminium")
        await self.save("remember", **a)
        i = next(model.items(self.db, P))["id"]
        await self.save("correct", id=i, note=dict(a, value="Stahl"))
        g = await self.req("view")
        self.assertEqual(g["graph"]["records"][0]["value"], "Stahl")
        self.assertNotIn("Aluminium", str(g))
        self.d.wipe(P)
        for table in model.TABLES:
            self.assertFalse(
                self.db.execute("SELECT id FROM " + table + " WHERE project=?", (P,)).fetchall()
            )

    async def test_time_energy_and_loss_of_effect(self):
        await self.setup_devices(authorize_outputs=True)
        await self.save("control", **Q)
        await self.h.tick()
        self.assertFalse(self.h.lease)
        for _ in range(4):
            await self.feed(100)
        self.assertFalse(self.h.lease)
        self.assertIn("Wirkung", self.w.control.view(P)["note"])

    async def test_energy_reserve(self):
        await self.setup_devices(authorize_outputs=True)
        await self.save("control", **dict(Q, watts=200, wh=1))
        await self.feed()
        self.w.control.runs[P]["last"] -= 3
        await self.feed()
        self.assertFalse(self.h.lease)
        self.assertIn("Energie", self.w.control.view(P)["note"])
