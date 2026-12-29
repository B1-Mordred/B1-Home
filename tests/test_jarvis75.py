"""JARVIS 7.5 owner boundaries, time, provenance and concurrent LAN stations."""

import base64
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_jarvis70 as base
from device_grants import allow
from test_jarvis70 import GOAL, LIGHT, MOTION, PAIR, ROOM, SENSOR, SPARE, P, Q

from app.life import Life
from app.life import journal as j
from app.nodes import catalog as c

PLAN = dict(title="Montierung", days=7, weekly=30, minutes=45, steps=["Ring messen", "Achse montieren"])
PROFILE = dict(style="neutral", rate=3, learn=True, days=60)
FOLLOW = dict(minutes=60, capture=True, optimize=True)
NOTE = dict(title="Montierung", detail="Ring prüfen", days=20)


class Personal(unittest.IsolatedAsyncioTestCase):
    grant = base.Companion.grant
    document = base.Companion.document
    confirm = base.Companion.confirm
    transport = base.Companion.transport
    drain = base.Companion.drain
    req = base.Companion.req
    save = base.Companion.save
    room = base.Companion.room
    setup_devices = base.Companion.setup_devices
    feed = base.Companion.feed

    def setUp(self):
        base.Companion.setUp(self)
        self.l = self.d.life
        self.t = self.w.displays
        self.t.enabled = True
        self.l.quiet = lambda p: False
        self.maxDiff = 600

    async def pre(self, verb, **args):
        return await self.d.dispatch(P, self.s, dict(action="life", verb=verb, value=args))

    async def approve(self, verb, **args):
        return await self.confirm(await self.pre(verb, **args))

    async def test_confirmation_stale_privacy_limits(self):
        pre = await self.pre("goal", **PLAN)
        with self.assertRaises(ValueError):
            await self.confirm(pre, "bad")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.pre("goal", **PLAN)
        self.s["deskPending"][4]["args"]["days"] = 100
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        pre = await self.pre("episode", **NOTE)
        self.grant(1)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertEqual((await self.pre("view"))["goals"], [])
        with self.assertRaises(ValueError):
            await self.pre("profile", **PROFILE)
        self.grant(2)
        await self.approve("goal", **PLAN)
        with self.assertRaises(ValueError):
            await self.pre("follow", **FOLLOW)
        self.grant(0)
        self.assertEqual((await self.pre("view")), dict(level=0))
        self.grant(4, journey=0)
        self.assertEqual((await self.pre("view")), dict(level=0))
        self.grant(4)
        self.s["private"] = True
        self.assertEqual((await self.pre("view")), dict(level=0))

    async def test_history_versions_one_project_and_deletion(self):
        ref = (await self.approve("goal", **PLAN))["ref"]
        e = (await self.approve("episode", **NOTE, goal=ref))["ref"]
        state = await self.pre("view")
        g = state["goals"][0]
        self.assertEqual(g["trail"], [e])
        self.assertTrue(g["late"])
        self.assertEqual(g["required"], 90)
        self.assertFalse(j.records(self.db, "Fremd", "episode"))
        with self.assertRaises(ValueError):
            await self.pre("correct", ref="x", rev=1, kind="episode", title="X", detail="Y")
        await self.approve("correct", ref=e, rev=1, kind="episode", title="Test", detail="Geprüft")
        await self.approve("restore", ref=e, rev=2, kind="episode", version=1)
        self.assertEqual(j.get(self.db, P, "episode", e)["body"]["detail"], NOTE["detail"])
        await self.approve("progress", ref=ref, rev=1, kind="goal", detail="Prüfprotokoll fertig")
        with self.assertRaises(ValueError):
            await self.pre("progress", ref=ref, rev=1, kind="goal", detail="Versuch")
        await self.approve("reschedule", ref=ref, rev=2, kind="goal", days=80, weekly=90)
        g = (await self.pre("view"))["goals"][0]
        self.assertEqual(g["next"], PLAN["steps"][1])
        self.assertFalse(g["late"])
        await self.approve("forget", ref=e, rev=3, kind="episode")
        self.assertFalse(self.db.execute("SELECT id FROM life_records WHERE ref=?", (e,)).fetchall())
        self.d.wipe(P)
        for t in j.TABLES:
            self.assertFalse(self.db.execute(f"SELECT 1 FROM {t}").fetchall())

    async def test_learning_feedback_expiry_no_profile_to_guests(self):
        await self.room()
        await self.approve("profile", **PROFILE)
        for _ in range(2):
            await self.approve("feedback", vote="short")
        self.assertIn("knapp", self.l.style(P, self.s))
        self.assertEqual(self.l.style(P, self.s.copy()), "")
        for _ in range(5):
            await self.approve("feedback", vote="more")
        self.assertEqual((await self.pre("view"))["effective"]["rate"], 3)
        now = int(time.time())
        for _ in range(3):
            await self.approve("episode", **NOTE, room=ROOM)
        self.assertFalse((await self.pre("view"))["patterns"])
        for i in [1, 2]:
            j.put(self.db, P, "episode", dict(NOTE, room=ROOM, when=now - i * j.DAY, goal=""), now + 60)
        self.assertEqual((await self.pre("view"))["patterns"][0]["days"], 3)
        await self.approve("profile", **dict(PROFILE, learn=False))
        self.assertFalse((await self.pre("view"))["patterns"])
        with self.assertRaises(ValueError):
            await self.pre("feedback", vote="short")
        j.prune(self.db, now + 366 * j.DAY)
        self.assertFalse(j.records(self.db, P, "episode"))

    async def test_follow_opt_in_capture_optimization_limits_restart(self):
        await self.save("session", **GOAL)
        self.assertFalse(j.records(self.db, P, "episode"))
        await self.approve("goal", **PLAN)
        await self.approve("profile", **PROFILE)
        await self.approve("follow", **FOLLOW)
        self.assertFalse(self.h.lease)
        self.l.quiet = lambda p: True
        self.l.tick()
        self.assertFalse(j.records(self.db, P, "goal")[0]["body"].get("allocation"))
        self.l.quiet = lambda p: False
        self.l.tick()
        b = j.records(self.db, P, "goal")[0]["body"]
        self.assertEqual(b["allocation"]["minutes"], 30)
        self.assertFalse(b["done"])
        self.l.follow[P]["next"] = 0
        self.l.tick()
        self.assertEqual(len([v for v in j.history(self.db, P) if v["code"] == "Hinweis"]), 1)
        await self.save("session", **dict(GOAL, goal="Montierung"))
        self.assertEqual(len(j.records(self.db, P, "episode")), 1)
        clone = Life(self.d)
        self.assertFalse(clone.follow or clone.house or clone.repairs)
        self.assertEqual(len(clone.summary(P)["goals"]), 1)
        await self.save("finish", kind="checkpoint", subject="Ring", value="Montage beendet")
        self.assertFalse(self.l.follow)
        self.assertEqual(j.records(self.db, P, "episode")[0]["body"]["detail"], "Montage beendet")

    async def test_crosscheck_equivalent_decimals_preserve_original_and_unit(self):
        await self.room()
        self.document("Soll.txt", "Breite 09,00 mm\nLänge 9 cm\nHöhe 9 mm oder 11 mm\n"
                                  "Kappe Abstand 100 mm\nKappe Abstand 120 mm\nKappe Tiefe 95 mm")
        doc = (await self.pre("view"))["docs"][0]
        ref = dict(id=doc["id"], hash=doc["hash"])

        async def compare(subject):
            return await self.pre("compare", room=ROOM, subject=subject, document=ref, scan=None)

        for label, unit in (("Breite", "mm"), ("Länge", "cm")):
            for number in ("9", "09", "9,0", "9.00", "8", "9,01"):
                result = await compare(f"{label} {number} {unit}")
                self.assertEqual("Maßangaben weichen ab · " + unit in result["conflicts"],
                                 number in ("8", "9,01"))
                if unit == "mm":
                    self.assertIn("09,00 mm", str(result["reasons"]))
        self.assertIn("nicht eindeutig zuordenbar", str((await compare("Höhe 9 mm"))["conflicts"]))
        self.assertNotIn("Maßangaben", str((await compare("Breite 8 cm"))["conflicts"]))
        self.assertIn("nicht eindeutig zuordenbar", str((await compare("Kappe Abstand 120 mm"))["conflicts"]))
        self.assertNotIn("Maßangaben", str((await compare("Kappe Radius 95 mm"))["conflicts"]))
        self.assertIn("Maßangaben weichen ab · mm", (await compare("Kappe Tiefe 100 mm"))["conflicts"])

    async def test_crosscheck_doc_voice_camera_and_measurements(self):
        await self.setup_devices()
        self.h.presence[P, ROOM] = (time.monotonic() + 15, SimpleNamespace(check=lambda: None))
        frame = dict(
            risk=False, masked=False, signature=base64.b64encode(bytes(range(256)) * 3).decode()
        )
        with patch("app.world.objects.vision.sanitize", AsyncMock(return_value=frame)):
            a = await self.req("image", image="local")
            await self.save("remember", kind="reference", subject="Halter", value="Oben", scan=a["scan"])
            a = await self.req("image", image="local")
        doc = (await self.pre("view"))["docs"][0]
        query = dict(
            room=ROOM,
            subject="Halter Breite 81 mm",
            document=dict(id=doc["id"], hash=doc["hash"]),
            scan=a["scan"],
        )
        result = await self.pre("compare", **query)
        self.assertTrue({"Dokument", "Bild", "Sprache", "Messung"} <= set(result["sources"]))
        self.assertIn("Maßangaben", str(result["conflicts"]))
        same = await self.pre("compare", **dict(query, subject="Halter Breite 080,0 mm"))
        self.assertNotIn("Maßangaben", str(same["conflicts"]))
        self.assertNotIn(frame["signature"], str(result))
        self.d.files._commit(P, doc["name"], b"gewechselt", doc["hash"])
        with self.assertRaises(ValueError):
            await self.pre("compare", **query)
        self.s["worldScan"]["end"] = 0
        with self.assertRaises(ValueError):
            await self.pre("compare", **dict(query, document=None))
        self.assertFalse(self.h.lease)

    async def test_commission_probe_build_not_flash(self):
        await self.room()
        await self.confirm(await base.base.Devices.req(self, "probe"))
        arg = dict(
            device=base.base.DEV,
            spec=base.base.S,
            room=ROOM,
            x=10,
            y=7,
            cap=3,
            name="Testboard",
            checked=True,
        )
        for field in [dict(checked=False), dict(cap=1), dict(device=SENSOR)]:
            with self.assertRaises(ValueError):
                await base.base.Devices.req(self, "commission", **dict(arg, **field))
        await self.confirm(await base.base.Devices.req(self, "commission", **arg))
        await self.drain()
        self.assertIn("build", [x[0] for x in self.calls])
        self.assertNotIn("flash", [x[0] for x in self.calls])
        self.assertEqual(len(self.h.releases(self.h.get(P, base.base.DEV))), 1)

    def replace_output_grant(self):
        row = self.h.get(P, base.SECOND)
        self.d.rights.forget(P, "nodes", row)
        allow(self.d, P, "nodes", row, auto=True)

    async def test_house_waiting_cannot_reuse_replaced_output_permission(self):
        await self.setup_devices(authorize_outputs=True)
        await self.feed(motion=0)
        await self.approve("house", control=Q, minutes=10)
        self.l.tick()
        self.assertIn(P, self.l.house)
        self.assertFalse(self.w.control.runs)
        self.replace_output_grant()
        await self.feed()
        self.l.tick()
        self.assertFalse(self.w.control.runs or self.h.lease or self.l.house)
        await self.approve("house", control=Q, minutes=10)
        self.l.tick()
        self.assertIn(P, self.w.control.runs)

    async def test_house_and_controller_reject_replaced_output_in_preview(self):
        await self.setup_devices(authorize_outputs=True)
        for verb in ("house", "control"):
            with self.subTest(verb=verb):
                pre = (await self.pre("house", control=Q, minutes=10)
                       if verb == "house" else await self.req("control", **Q))
                self.replace_output_grant()
                with self.assertRaises(ValueError):
                    await self.confirm(pre)
                self.assertFalse(self.w.control.runs or self.h.lease or self.l.house)

    async def test_house_requires_every_output_while_waiting(self):
        await self.setup_devices(authorize_outputs=True)
        await self.feed(motion=0)
        self.d.rights.forget(P, "nodes", self.h.get(P, base.SECOND))
        self.assertIn("Simulation", (await self.req("simulate", **Q))["text"])
        with self.assertRaisesRegex(ValueError, "Automatik für dieses Gerät"):
            await self.pre("house", control=Q, minutes=10)
        self.assertFalse(self.w.control.runs or self.h.lease or self.l.house)

    async def test_house_occupancy_vacuum_interlock_then_budget_stop(self):
        await self.setup_devices(authorize_outputs=True)
        await self.feed(motion=0)
        await self.approve("house", control=Q, minutes=10)
        self.l.tick()
        self.assertFalse(self.w.control.runs)
        await self.feed()
        with patch("app.life.routines.vacuum_busy", return_value=True):
            self.l.tick()
            self.assertFalse(self.w.control.runs)
        self.l.tick()
        self.assertIn(P, self.w.control.runs)
        await self.feed()
        self.assertTrue(self.h.lease)
        self.l.halt(P)
        self.assertFalse(self.h.lease or self.w.control.runs or self.l.house)
        self.l.tick()
        self.assertFalse(self.h.lease)

    async def test_house_foreign_change_manual_stop_and_no_restart(self):
        await self.setup_devices(authorize_outputs=True)
        await self.approve("house", control=Q, minutes=10)
        self.w.halt(P, "off")
        self.l.tick()
        self.assertFalse(self.w.control.runs)
        await self.approve("house", control=Q, minutes=10)
        self.h.stop(P, SENSOR)
        self.l.tick()
        self.assertFalse(self.l.house or self.w.control.runs)
        self.assertFalse(self.h.lease)

    def release(self, dev):
        r = self.h.get(P, dev)
        m = dict(device=dev, binding=r["binding"], spec=r["spec"], version=self.version)
        self.db.execute("INSERT INTO node_releases VALUES(?,?,?,?,1)", (P, dev, self.version, c.dump(m)))

    async def test_repair_only_after_verified_sensor_returns_once(self):
        await self.setup_devices()
        with self.assertRaises(ValueError):
            await self.pre("repair", device=LIGHT, minutes=10)
        with self.assertRaises(ValueError):
            await self.pre("repair", device=SENSOR, minutes=10)
        self.release(SENSOR)
        await self.approve("repair", device=SENSOR, minutes=10)
        self.rows[SENSOR]["age"] = c.FRESH + 1
        await self.feed()
        self.l.tick()
        self.assertFalse(self.h.trials)
        self.rows[SENSOR]["age"] = 0
        await self.feed()
        self.l.tick()
        self.assertIn(SENSOR, self.h.trials)
        self.assertNotIn(SENSOR, self.l.repairs)
        await self.feed()
        self.h.live[SENSOR]["stamp"] -= 2
        await self.feed()
        self.l.tick()
        self.assertEqual(self.h.get(P, SENSOR)["state"], "Bereit")
        self.assertFalse(self.h.lease or self.l.testing)
        self.rows[SENSOR]["age"] = c.FRESH + 1
        await self.feed()
        self.l.tick()
        self.assertNotIn(SENSOR, self.h.trials)

    async def test_manual_stop_never_causes_repair(self):
        await self.setup_devices()
        self.release(SENSOR)
        await self.approve("repair", device=SENSOR, minutes=10)
        self.h.stop(P, SENSOR)
        await self.feed()
        self.l.tick()
        self.assertFalse(self.l.repairs or self.h.trials)
        self.assertEqual(self.h.get(P, SENSOR)["state"], "Pausiert")

    async def pair(self, name, room=ROOM):
        code = (await self.save("pair", **dict(PAIR, name=name, room=room)))["pair"]
        return (await self.t.exchange("pair", "", dict(code=code)))["token"]

    async def test_two_rooms_separate_scopes_private_handoff_and_revocation(self):
        await self.setup_devices(extra=True)
        await self.confirm(
            await base.base.Devices.req(self, "room", **dict(base.base.ROOM, name="Flur", x=600))
        )
        node = self.h.get(P, SPARE)
        node["room"] = "Flur"
        self.h.save(node)
        self.rows[SPARE]["sample"]["values"]["lux"] = 789
        self.rows[SPARE]["sample"]["n"] += 1
        await self.h.tick()
        await self.approve("episode", **NOTE)
        await self.save("session", **GOAL)
        a, b = await self.pair("alpha"), await self.pair("beta", "Flur")
        with self.assertRaises(ValueError):
            await self.pre("feed", devices=[SENSOR], name="beta", hints=False)
        await self.approve("feed", devices=[SENSOR, MOTION], name="alpha", hints=True)
        await self.approve("feed", devices=[SPARE], name="beta", hints=False)
        await self.save("transfer", name="alpha", note="Privat")
        ra, rb = [await self.t.exchange("poll", key, {}) for key in (a, b)]
        self.assertEqual(ra["view"]["note"], "Privat")
        self.assertIn("Willkommen", ra["feed"]["hello"])
        self.assertEqual(rb["feed"]["values"][0]["value"], 789)
        self.assertIsNone(rb["view"])
        for text in [NOTE["title"], "Privat", SENSOR, "motion", P, "binding"]:
            self.assertNotIn(text, str(rb))
        await self.t.exchange("roomStop", b, {})
        with self.assertRaises(KeyError):
            await self.t.exchange("poll", b, {})
        self.assertTrue((await self.t.exchange("poll", a, {}))["feed"])
        self.grant(3, roomnet=0)
        self.assertFalse(self.t.clients)

    async def test_stale_poll_repair_must_not_reuse_approval(self):
        await self.setup_devices()
        key = await self.pair("alpha")
        a = dict(name="alpha", devices=[SENSOR], hints=False)
        pre = await self.pre("feed", **a)
        self.t.drop(P, "alpha")
        key = await self.pair("alpha")
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        await self.approve("feed", **a)
        row = self.t.clients[c.digest(key.encode())]
        row["last"] -= 16
        self.assertNotIn("feed", await self.t.exchange("poll", key, {}))
        await self.approve("feed", **a)
        self.h.live[SENSOR]["stamp"] -= c.FRESH + 2
        self.assertNotIn("feed", await self.t.exchange("poll", key, {}))
        await self.feed()
        self.assertNotIn("feed", await self.t.exchange("poll", key, {}))

    async def test_independent_latched_emergency(self):
        await self.setup_devices(authorize_outputs=True)
        await self.approve("profile", **PROFILE)
        await self.approve("follow", **FOLLOW)
        await self.pair("alpha")
        await self.approve("feed", name="alpha", devices=[SENSOR], hints=False)
        await self.approve("house", control=Q, minutes=10)
        self.l.tick()
        await self.feed()
        self.d.initiative.emergency(P)
        self.assertTrue(self.d.policy.stopped)
        self.assertFalse(self.l.house or self.l.follow or self.t.clients or self.h.lease)
        self.assertEqual((await self.pre("view"))["level"], 0)

    async def test_daily_bound_permission_and_restart(self):
        from app.life import daily

        await self.approve("profile", **PROFILE)
        goal = (await self.approve("goal", **PLAN))["ref"]
        await self.approve("watch", ref=goal, rev=1)
        clone = Life(self.d)
        now = int(time.time())
        clone.quiet = lambda p: True
        daily.check(clone, now)
        self.assertEqual(daily.watches(clone, P)[goal]["last"], 0)
        clone.quiet = lambda p: False
        daily.check(clone, now)
        self.assertEqual(daily.watches(clone, P)[goal]["last"], now)
        self.assertEqual(daily.watches(clone, P)[goal]["status"], "Zeitbudget knapp")
        self.assertEqual(self.d.count(P), 1)
        self.assertNotIn(
            PLAN["title"], self.db.execute("SELECT body FROM alerts WHERE project=?", (P,)).fetchone()[0]
        )
        daily.check(clone, now)
        for _ in range(201):
            j.event(self.db, P, "Test", "Test")
        daily.notice(self.db, P, now + 5, 3, ["anderes Ziel"], "Test")
        self.assertEqual(self.d.count(P), 1)
        self.assertFalse(clone.follow or self.h.lease or self.h.jobs)
        clone.unwatch(P, goal)
        self.assertFalse(daily.watches(clone, P))
        await self.approve("watch", ref=goal, rev=1)
        self.grant(3, rules=1)
        self.assertFalse(daily.watches(clone, P))
        with self.assertRaises(ValueError):
            await self.pre("watch", ref=goal, rev=1)

    async def test_voice_style_follows_speaker_across_channels_within_window(self):
        await self.approve("profile", **dict(PROFILE, style="kurz"))
        a = dict(person="1" * 32, name="Test", level=3, style={"cap": 3})
        self.f.speakers = SimpleNamespace(vault=SimpleNamespace(profiles=lambda p: []))
        with patch.object(self.d.initiative, "people", return_value=[a]):
            await self.approve("follow", **FOLLOW, person=a["person"])
        ctx = SimpleNamespace(project=P, source="browser", ident=a["person"], cap=3, rights=("initiative",))
        self.assertIn("knapp", self.l.speaking(ctx))
        ctx.source = "cam/test"
        self.assertIn("knapp", self.l.speaking(ctx))
        ctx.rights = ()
        self.assertFalse(self.l.speaking(ctx))
        ctx.rights = ("initiative",)
        ctx.source = "browser"
        ctx.ident = "2" * 32
        self.assertFalse(self.l.speaking(ctx))
        ctx.ident = a["person"]
        self.d.initiative.drop_voice(P, ctx.ident)
        self.assertFalse(self.l.speaking(ctx))
        self.f.speakers = None

    async def test_voice_in_room_without_private_transfer_and_inflight_revoke(self):
        from collections import deque
        from unittest.mock import Mock

        await self.setup_devices()
        code = (await self.save("pair", **dict(PAIR, room=ROOM, talk=True)))["pair"]
        key = (await self.t.exchange("pair", "", dict(code=code)))["token"]
        await self.approve("feed", devices=[SENSOR], name=PAIR["name"], hints=False)
        r = self.t.clients[c.digest(key.encode())]
        who = SimpleNamespace(level=3, ident="A", rights=["world"])
        res = AsyncMock()
        res.status = 200
        res.read.return_value = b"a" * 100
        http = Mock()
        http.post.return_value.__aenter__ = AsyncMock(return_value=res)
        http.post.return_value.__aexit__ = AsyncMock(return_value=False)
        self.f.http = http
        self.f.voice_headers = {}
        self.f.governor.voice = Mock()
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
            worker=AsyncMock(return_value={"text": "Raumstatus"}),
            vault=SimpleNamespace(identify=lambda p, proof: who, fresh=lambda name, b: True),
        )
        self.f.speakers = hub
        raw = base64.b64encode(b"a" * 36000).decode()
        self.assertIn("160 lx", (await self.t.exchange("voice", key, dict(clip=raw)))["text"])
        self.assertFalse(self.t.focus)
        hub.worker.return_value = {"text": "Arbeitsstand"}
        with self.assertRaises(KeyError):
            await self.t.speak(r, raw)
        hub.worker.return_value = {"text": "Messwerte"}

        async def revoke():
            self.l.halt(P)
            return b"b" * 100

        res.read.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.t.speak(r, raw)
        self.assertEqual(hub.sound.output.call_count, 1)
        self.f.speakers = None

    async def test_denial_of_optimization_snooze_and_expired_identity(self):
        self.grant(3)
        await self.approve("profile", **PROFILE)
        with self.assertRaises(ValueError):
            await self.pre("follow", **FOLLOW)
        await self.approve("follow", **dict(FOLLOW, optimize=False))
        self.d.initiative.pause(P, 10)
        self.assertFalse(self.l.follow)
        self.grant(4)
        await self.setup_devices(authorize_outputs=True)
        await self.approve("house", control=Q, minutes=20)
        self.s["expiry"] = time.monotonic() - 1
        self.l.tick()
        self.assertFalse(self.w.control.runs or self.l.house)

    async def test_real_valetudo_interlock_and_stale_status(self):
        import test_valetudo as vac

        await self.setup_devices(authorize_outputs=True)
        sim = vac.Sim()
        v = self.d.vacuum
        v.enabled = True
        v.call = sim.call
        self.addAsyncCleanup(v.shutdown)
        await self.confirm(await vac.Desk.req(self, "pair", cap=4))
        r = v.get(P, vac.DEV)
        await self.approve("house", control=Q, minutes=20)
        self.l.tick()
        self.assertFalse(self.w.control.runs)
        sim.feed.ingest(vac.v.STATUS, b"cleaning")
        await v.tick(r)
        self.l.tick()
        self.assertFalse(self.w.control.runs)
        sim.feed.ingest(vac.v.STATUS, b"docked")
        await v.tick(r)
        self.l.tick()
        self.assertIn(P, self.w.control.runs)
        await self.feed()
        self.assertTrue(self.h.lease)
        old = v.observed[vac.DEV]
        v.observed[vac.DEV] = (old[0], old[1] - 10, old[2])
        self.l.tick()
        self.assertFalse(self.h.lease or self.w.control.runs or self.l.house)
        self.assertFalse(sim.sent)

    async def test_question_and_data_boundaries(self):
        goal = (await self.approve("goal", **PLAN))["ref"]
        await self.approve("episode", **NOTE, goal=goal)
        text = self.l.answer(P, self.s, "wo waren wir stehen geblieben")
        self.assertIn(NOTE["detail"], text)
        self.assertIn(PLAN["steps"][0], text)
        self.assertIn("Zeitbudget knapp", self.l.answer(P, self.s, "was steht in meinem wochenplan"))
        with self.assertRaises(ValueError):
            self.l.answer(P, self.s.copy(), "was habe ich zuletzt gemacht")
        self.grant(3, plan=0)
        with self.assertRaises(ValueError):
            self.l.answer(P, self.s, "was habe ich zuletzt gemacht")

    async def test_expired_repair_cannot_admit_between_supervisor_ticks(self):
        await self.setup_devices()
        self.release(SENSOR)
        await self.approve("repair", device=SENSOR, minutes=10)
        self.rows[SENSOR]["age"] = c.FRESH + 1
        await self.feed()
        self.rows[SENSOR]["age"] = 0
        await self.feed()
        self.l.tick()
        await self.feed()
        self.assertEqual(self.h.trials[SENSOR]["seen"], 1)
        self.h.live[SENSOR]["stamp"] -= 2
        self.l.testing[SENSOR]["end"] = time.monotonic() - 1
        await self.feed()
        self.assertEqual(self.h.get(P, SENSOR)["state"], "Pausiert")
        self.assertFalse(self.h.trials)
        self.l.tick()
        self.assertFalse(self.l.testing)

    async def test_house_quiet_at_dispatch_drops_outputs_without_scheduler(self):
        await self.setup_devices(authorize_outputs=True)
        await self.approve("house", control=Q, minutes=20)
        self.l.tick()
        await self.feed()
        self.assertTrue(self.h.lease)
        self.l.quiet = lambda p: True
        with self.assertRaises(ValueError):
            self.w.control.guard(P, self.h.lease[LIGHT])
        await self.feed()
        self.assertFalse(self.w.control.runs or self.h.lease)

    async def test_finish_closes_private_work_only_explicit_stop_drops_room(self):
        await self.setup_devices()
        await self.save("session", **GOAL)
        a, b = await self.pair("alpha"), await self.pair("beta")
        await self.approve("feed", name="alpha", devices=[SENSOR], hints=False)
        await self.save("transfer", name="alpha", note="Geheim")
        self.assertIn("Geheim", str(await self.t.exchange("poll", a, {})))
        await self.save("finish", kind="checkpoint", subject="Ring", value="Test beendet")
        state = await self.t.exchange("poll", a, {})
        self.assertIsNone(state["view"])
        self.assertNotIn("Geheim", str(state))
        self.assertIn("feed", state)
        with self.assertRaises(KeyError):
            await self.t.exchange("poll", b, {})
        self.w.halt(P, "stop")
        self.assertFalse(self.t.clients)

    async def test_minute_rounding_on_weekly_estimate(self):
        await self.approve("goal", **dict(PLAN, weekly=90))
        r = j.records(self.db, P, "goal")[0]
        j.forecast([r], [], dict(parts=[], jobs=[], devices=[]), r["body"]["created"] + 5)
        self.assertEqual(r["required"], 90)
        self.assertFalse(r["late"])
