"""Project-only, synthetic tests for the five levels and the ten 5.0 capabilities."""

from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, AsyncMock

import test_speakers as speakers
from app import authority, desk, memory, personal as pe
from app.initiative import Initiative, settings, signals
from app.speakers import profiles, rooms

P = "Baugruppe"
DAY = 86400


def goal(effect="notice", cap=2, **kw):
    return dict(
        dict(
            title="Montierung",
            steps=["Bohrungen prüfen", "Test vorbereiten"],
            due=int(time.time()) + 21 * DAY,
            effect=effect,
            cap=cap,
        ),
        **kw,
    )


def routine(effect="notice", cap=2, **kw):
    return dict(
        dict(title="Morgen", template="morning", days="daily", clock="09:00", effect=effect, cap=cap),
        **kw,
    )


class Assist(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        store = memory.Store(self.root)
        self.addCleanup(store.close)
        self.db = store.db
        self.s = {"project": P, "private": False}
        self.f = SimpleNamespace(
            mind=SimpleNamespace(store=store, learn=True),
            sessions={"sid": self.s},
            fails=deque(),
            login_key="owner",
            remote=False,
            research_enabled=True,
        )
        self.d = desk.Desk(self.f, {}, self.root)
        self.e = self.d.initiative
        self.grant(4)
        today = datetime.now(pe.ZONE).date()
        monday = today + timedelta(days=(7 - today.weekday()) % 7)
        self.now = pe.wall(datetime.combine(monday, datetime.min.time()).replace(hour=9))
        self.working = {"quietFrom": 0, "quietTo": 0, "gap": 5}

    def grant(self, n, **limits):
        self.d.set_policy(P, n, dict(dict.fromkeys(authority.TOOLS, n), **limits))

    async def request(self, verb, value=None, **extra):
        return await self.d.dispatch(
            P, self.s, dict(action="initiative", verb=verb, value=value or {}, **extra)
        )

    async def confirm(self, r, code="owner"):
        return await self.d.dispatch(P, self.s, dict(action="confirm", token=r["token"], code=code))

    async def save(self, verb, value=None):
        return await self.confirm(await self.request(verb, value))

    async def start(self, **kw):
        return await self.save("configure", dict(self.working, **kw))

    def history(self):
        return self.e.state(P)["history"]

    def add(self, **kw):
        with self.db:
            return pe.save(self.db, P, kw)

    async def test_default_off_simulation_and_owner_binding(self):
        self.assertEqual(self.e.config(P), (settings.DEFAULT, False, 0))
        await self.e.tick(self.now)
        self.assertFalse(self.history())
        first = await self.request("configure", {"agenda": True})
        self.assertTrue(first["sensitive"])
        with self.assertRaises(ValueError):
            await self.confirm(first, "bad")
        with self.assertRaises(ValueError):
            await self.confirm(first)
        self.assertFalse(self.e.config(P)[1])
        new = await self.request("configure")
        with self.assertRaises(ValueError):
            await self.d.dispatch(
                P,
                dict(self.s, project="Anderes"),
                dict(action="confirm", token=new["token"], code="owner"),
            )
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.confirm(new)
        self.s["private"] = False
        await self.start()
        self.assertTrue(self.e.config(P)[0]["simulate"])

    async def test_levels_zero_and_one_passive_and_read_only(self):
        self.grant(0)
        with self.assertRaises(ValueError):
            await self.request("test")
        self.grant(1)
        self.add(kind="task", title="Terminrisiko", due=self.now - 10)
        with patch("app.initiative.time.time", return_value=self.now):
            sample = await self.request("test", config={"agenda": True})
        self.assertEqual(sample["proposals"][0]["family"], "risk")
        with self.assertRaises(ValueError):
            await self.start()
        self.assertFalse(self.history() or self.d.count(P))

    async def test_project_and_tool_ceiling_and_unknown_fields(self):
        self.grant(4, tasks=2)
        await self.start(cap=4)
        for k, r in [
            ("goal", goal("task", 3)),
            ("goal", goal("focus", 2)),
            ("goal", goal(file="../notes.md")),
            ("goal", goal(steps=[])),
            ("routine", routine(device="cam1")),
            ("routine", routine(clock="9:13")),
            ("routine", routine(effect="shell")),
            ("routine", routine(cap=True)),
            ("configure", {"simulate": "false"}),
            ("configure", {"gap": -1}),
            ("configure", {"autoApprove": True}),
            ("configure", {"limit": True}),
            ("goal", goal(steps=["sudo reboot"])),
            ("goal", goal(url="https://invalid")),
        ]:
            with self.subTest(k=k, r=r), self.assertRaises(ValueError):
                await self.request(k, r)
        self.grant(4, initiative=2)
        with self.assertRaises(ValueError):
            await self.start(cap=3)
        self.assertEqual(self.e.rules(P), [])

    async def test_level_two_neutral_notice_and_reason(self):
        self.grant(2)
        await self.start(simulate=False)
        await self.save("goal", goal())
        await self.e.tick(self.now)
        await self.e.tick(self.now + 600)
        self.assertEqual(len(self.history()), 1)
        self.assertEqual(self.d.count(P), 1)
        self.assertFalse(pe.items(self.db, P))
        note = self.db.execute("SELECT body FROM alerts").fetchone()[0]
        self.assertNotIn("Montierung", note)
        self.assertIn("Bohrungen", (await self.request("why"))["text"])
        self.assertNotIn("Bohrungen", self.e.explain("Anderes"))
        self.assertEqual(self.history()[0]["data"]["permissions"]["tasks"], 2)

    async def test_simulation_has_no_output_or_automatic_change(self):
        await self.start(cap=4)
        await self.save("routine", routine("task", 3))
        await self.e.evaluate(P, self.now)
        self.assertTrue(self.history()[0]["simulation"])
        self.assertFalse(self.d.count(P) or pe.items(self.db, P))
        self.assertFalse(self.db.execute("SELECT * FROM activity").fetchone())
        await self.start(cap=4, simulate=False)
        await self.e.evaluate(P, self.now)
        self.assertEqual(len(pe.items(self.db, P)), 1)
        self.assertFalse(self.history()[0]["simulation"])
        self.assertEqual(len(self.history()), 2)

    async def test_level_three_verified_card_undo_and_no_replay_after_restart(self):
        await self.start(cap=3, simulate=False)
        await self.save("goal", goal("task", 3))
        await self.e.evaluate(P, self.now)
        card = pe.items(self.db, P)[0]
        self.assertEqual(card["title"], "Bohrungen prüfen")
        self.assertIn("geprüft", self.history()[0]["outcome"])
        aid = self.d.ops.history(P)[0]["id"]
        undo = await self.d.dispatch(P, self.s, dict(action="operate", kind="revert", id=aid))
        await self.confirm(undo)
        self.assertFalse(pe.items(self.db, P))
        await Initiative(self.d).tick(self.now + 600)
        self.assertFalse(pe.items(self.db, P))
        await self.save("next", {"id": self.e.rules(P)[0][0]})
        await self.e.evaluate(P, self.now + 1200)
        self.assertEqual(pe.items(self.db, P)[0]["title"], "Test vorbereiten")

    async def test_mutated_card_blocks_undo(self):
        await self.start(cap=3, simulate=False)
        await self.save("routine", routine("task", 3))
        await self.e.evaluate(P, self.now)
        card = pe.items(self.db, P)[0]
        with self.db:
            pe.save(self.db, P, dict(card, title="Bearbeitet"), card["id"], card["rev"])
        aid = self.d.ops.history(P)[0]["id"]
        with self.assertRaises(ValueError):
            await self.confirm(
                await self.d.dispatch(P, self.s, dict(action="operate", kind="revert", id=aid))
            )
        self.assertEqual(pe.items(self.db, P)[0]["title"], "Bearbeitet")

    async def test_level_four_calendar_respects_overlap_and_work_buffer(self):
        self.add(kind="event", title="Besprechung", due=self.now + 600, end=self.now + 4200)
        await self.start(cap=4, simulate=False)
        await self.save("goal", goal("focus", 4))
        await self.e.evaluate(P, self.now)
        focus = pe.items(self.db, P)[0]
        self.assertTrue(focus["title"].startswith("Fokus"))
        self.assertGreaterEqual(focus["due"], self.now + 4800)
        self.assertEqual(focus["end"] - focus["due"], 1800)
        self.assertEqual(len(self.history()), 1)
        await self.e.evaluate(P, self.now + 2 * 3600)
        self.assertEqual(len(pe.items(self.db, P)), 2)

    async def test_sequence_advances_only_after_matching_completion(self):
        await self.start(cap=4, simulate=False)
        await self.save("goal", goal("sequence", 4))
        await self.e.evaluate(P, self.now)
        first = pe.items(self.db, P)[0]
        self.assertEqual(first["title"], "Bohrungen prüfen")
        with self.db:
            pe.save(self.db, P, dict(first, done=True), first["id"], first["rev"])
        await self.e.evaluate(P, self.now + 600)
        self.assertEqual(self.e.rules(P)[0][3], 1)
        await self.e.evaluate(P, self.now + 1200)
        second = pe.items(self.db, P)[0]
        self.assertEqual(second["title"], "Test vorbereiten")
        with self.db:
            pe.save(
                self.db, P, dict(second, done=True, title="Etwas anderes"), second["id"], second["rev"]
            )
        await self.e.evaluate(P, self.now + 1800)
        self.assertEqual(self.e.rules(P)[0][3], 1)
        self.assertIn("bestätigen", self.history()[0]["data"]["reason"])

    async def test_no_recreation_after_log_expiry_and_undo(self):
        await self.start(cap=3, simulate=False)
        await self.save("goal", goal("task", 3, due=int(time.time()) + 90 * DAY))
        await self.e.tick(self.now)
        aid = self.d.ops.history(P)[0]["id"]
        await self.confirm(
            await self.d.dispatch(P, self.s, dict(action="operate", kind="revert", id=aid))
        )
        await self.e.tick(self.now + 33 * DAY)
        self.assertFalse(pe.items(self.db, P) or self.history())

    async def test_meeting_quiet_snooze_and_backoff_never_burst(self):
        await self.start(limit=1, quietFrom=8, quietTo=10, simulate=False)
        await self.save("goal", goal())
        await self.save("goal", goal(title="Zweites Ziel"))
        await self.e.evaluate(P, self.now)
        self.assertEqual(self.e.status[P], "Ruhezeit")
        self.add(kind="event", title="Telefonat", due=self.now + 3500, end=self.now + 5000)
        await self.e.evaluate(P, self.now + 3600)
        self.assertIn("Termin", self.e.status[P])
        await self.d.dispatch(P, self.s, dict(action="initiativePause", minutes=120))
        self.assertGreater(self.e.config(P)[2], time.time() + 6000)
        await self.save("resume")
        await self.e.evaluate(P, self.now + 7200)
        await self.e.evaluate(P, self.now + 7700)
        self.assertIn("Tagesgrenze", self.e.status[P])
        self.assertEqual(len(self.history()), 1)
        await self.e.evaluate(P, self.now + DAY + 7200)
        self.assertEqual(len(self.history()), 2)

    async def test_budget_and_review_error_rolls_back_log_and_effect(self):
        await self.start(cap=3, simulate=False)
        await self.save("goal", goal("task", 3))
        with patch.object(self.d.ops, "audit", side_effect=ValueError()):
            await self.e.tick(self.now)
        self.assertFalse(pe.items(self.db, P) or self.history() or self.d.count(P))
        await self.e.tick(self.now + 20)
        await self.save("goal", goal(title="Ziel zwei"))
        await self.e.tick(self.now + 50)
        self.assertEqual(len(self.history()), 1)
        self.assertIn("Mindestabstand", self.e.status[P])

    async def test_file_dependency_and_timing_risk(self):
        self.d.shelf.enable(P)
        await self.start(cap=3, simulate=False)
        await self.save("goal", goal("task", 3, file="Teil.pdf"))
        await self.e.evaluate(P, self.now)
        self.assertIn("fehlt", self.history()[0]["data"]["reason"])
        self.assertFalse(pe.items(self.db, P))
        self.db.execute(
            "INSERT INTO docs(project,name,stamp,state) VALUES(?,?,?,?)",
            (P, "Teil.pdf", "abc", "bereit"),
        )
        await self.e.evaluate(P, self.now + 600)
        self.assertTrue(pe.items(self.db, P))
        self.d.shelf.drop(P)
        self.assertFalse(self.e.state(P)["rules"][0]["allowed"])

    async def test_risk_next_meeting_and_review(self):
        self.add(kind="event", title="Privattermin", due=self.now + 1200, end=self.now + 3600)
        self.add(kind="decision", title="Offener Punkt", due=self.now + 1200, minutes=60)
        ident = self.d.plan.create(P, "Modelle vergleichen")
        self.db.execute("UPDATE plans SET status='Prüfung offen' WHERE id=?", (ident,))
        await self.start(agenda=True, jobs=True)
        _, props = self.e.candidates(P, self.e.config(P)[0], self.now)
        self.assertEqual([x.family for x in props], ["risk", "meeting", "review"])
        self.assertNotIn("Privattermin", str(props))

    def test_explicit_room_handoff_wording(self):
        self.assertEqual(
            rooms.parse("Erinnere mich im Arbeitszimmer daran."), ("defer", ("arbeitszimmer", None))
        )
        self.assertEqual(
            rooms.parse("Erinnere mich im Büro an das Paket."), ("defer", ("büro", "das paket"))
        )

    async def test_prepare_tomorrow_once_no_repeated_notice(self):
        start = self.now + 23 * 3600
        self.add(kind="event", title="Privattermin", due=start, end=start + 1800)
        await self.start(agenda=True, simulate=False)
        await self.e.evaluate(P, self.now)
        detail = self.history()[0]["data"]
        self.assertEqual(detail["due"], start)
        self.assertIn(signals.local(start).strftime("%d.%m."), detail["reason"])
        self.assertNotIn("Privattermin", str(detail))
        await self.e.evaluate(P, start - 60)
        self.assertEqual(len(self.history()), 1)

    async def test_repeated_xlsx_compare_only_offers_a_clean_draft(self):
        await self.start(learn=True, simulate=False)
        with patch.object(self.d.plan, "start") as launch:
            for n in range(3):
                prior = int((signals.local(self.now) - timedelta(days=3 - n)).timestamp())
                with patch("app.initiative.engine.time.time", return_value=prior):
                    await self.d.dispatch(
                        P,
                        self.s,
                        dict(
                            action="start",
                            goal="Geheime Bezeichnung",
                            compare=True,
                            format="xlsx",
                            cap=2,
                        ),
                    )
            await self.e.evaluate(P, self.now)
            self.assertEqual(launch.call_count, 3)
        self.assertTrue(self.history()[0]["data"]["comparison"])
        self.assertNotIn("Geheime Bezeichnung", str(self.history()))
        self.assertFalse(self.e.rules(P))

    async def test_repeated_usage_suggests_only_with_opt_in_and_explicit_adoption(self):
        self.e.remember(P, "summary")
        self.assertFalse(self.db.execute("SELECT * FROM initiative_habits").fetchone())
        await self.start(learn=True, simulate=False)
        for n in range(3):
            prior = int((signals.local(self.now) - timedelta(days=3 - n)).timestamp())
            with patch("app.initiative.engine.time.time", return_value=prior):
                for _ in range(2):
                    await self.d.dispatch(P, self.s, dict(action="operate", kind="summary"))
        self.assertEqual(len(self.db.execute("SELECT * FROM initiative_habits").fetchall()), 3)
        await self.e.evaluate(P, self.now)
        self.assertFalse(self.e.rules(P))
        rec = self.history()[0]
        self.assertEqual(rec["data"]["suggestion"]["clock"], "09:00")
        await self.save("adopt", dict(id=rec["id"]))
        self.assertEqual(self.e.rules(P)[0][2]["template"], "morning")
        with self.assertRaises(ValueError):
            await self.save("adopt", dict(id=rec["id"]))
        await self.start(learn=False)
        self.assertFalse(self.db.execute("SELECT * FROM initiative_habits").fetchone())

    async def test_feedback_less_of_this_is_scoped_and_expires(self):
        await self.start(learn=True)
        await self.save("routine", routine())
        await self.e.evaluate(P, self.now)
        row = self.history()[0]
        await self.save("feedback", dict(id=row["id"], vote=-1))
        with self.assertRaises(ValueError):
            await self.request("feedback", dict(id=row["id"], vote=1))
        await self.e.evaluate(P, self.now + DAY)
        self.assertEqual(len(self.history()), 1)
        await self.e.evaluate(P, self.now + 8 * DAY)
        self.assertEqual(len(self.history()), 2)
        self.assertFalse(self.e.state("Andere")["history"])

    async def test_dry_health_prediction_and_scoped_real_pause(self):
        self.assertIsNone(signals.trend([(1, 4900), (2, 4800), (3, 4700)]))
        self.assertEqual(signals.trend([(1, 2624), (3, 2424), (5, 2224), (7, 2024)]), 10)

        def timer():
            return self.d.schedule.add(
                P, dict(kind="Analyse", body="Zusammenfassen", due=self.now, period=3600)
            )

        a, b = timer(), timer()
        await self.start(cap=4, health=True, timer=a)
        with patch.object(signals, "free_space", return_value=200):
            await self.e.evaluate(P, self.now)
            self.assertTrue(self.e.timer(P, a))
            await self.start(cap=4, health=True, timer=a, simulate=False)
            await self.e.evaluate(P, self.now)
            self.assertFalse(self.e.timer(P, a))
            self.assertTrue(self.e.timer(P, b))
            self.assertIn("pausiert", self.history()[0]["outcome"])

    async def test_no_service_alert_on_unknown_or_transient_loss(self):
        self.f.cache = (time.monotonic() + 1, {"voice": False})
        await self.start(health=True)
        with patch.object(signals, "free_space", return_value=None):
            self.e.health(self.f.cache[1])
            await self.e.evaluate(P, self.now)
            self.assertFalse(self.history())
            self.e.health(self.f.cache[1])
            await self.e.evaluate(P, self.now + 20)
            self.assertIn("Sprache", self.history()[0]["data"]["reason"])

    async def test_private_external_and_disabled_automation(self):
        await self.start(cap=3, simulate=False)
        await self.save("goal", goal("task", 3))
        self.s["private"] = True
        await self.e.evaluate(P, self.now)
        self.s["private"] = False
        for o, k in ((self.d, "automation"), (self.f, "remote"), (self.e, "enabled")):
            with patch.object(o, k, not getattr(o, k)):
                await self.e.evaluate(P, self.now)
                with self.assertRaises(ValueError):
                    await self.request("test")
        self.assertFalse(self.history() or pe.items(self.db, P))

    async def test_revoke_pending_and_project_stop_wipe(self):
        await self.start(cap=3)
        await self.save("goal", goal("task", 3))
        draft = await self.request("configure", dict(cap=3, simulate=False))
        self.grant(2)
        with self.assertRaises(ValueError):
            await self.confirm(draft)
        self.assertFalse(self.e.config(P)[1])
        await self.start(simulate=False)
        self.assertFalse(self.e.state(P)["rules"][0]["allowed"])
        await self.e.evaluate(P, self.now)
        self.assertFalse(self.history())
        await self.d.dispatch(P, self.s, dict(action="halt"))
        self.assertFalse(self.e.config(P)[1])
        self.d.wipe(P)
        for table in settings.TABLES:
            self.assertFalse(self.db.execute(f"SELECT * FROM {table} WHERE project=?", (P,)).fetchone())

    async def test_cross_project_emergency_latched_until_owner_releases(self):
        await self.start(cap=4, simulate=False)
        self.d.set_policy("Anderes", 3, {})
        pending = await self.request("goal", goal())
        await self.d.dispatch(P, self.s, dict(action="emergency"))
        self.assertTrue(authority.Policy(self.db).stopped)
        for project in (P, "Anderes", "Neu"):
            self.assertEqual(self.d.policy.limit(project, "rules"), 0)
        with self.assertRaises(ValueError):
            await self.confirm(pending)
        with self.assertRaises(ValueError):
            await self.confirm(await self.request("release"), "bad")
        await self.save("release")
        self.assertFalse(self.d.policy.stopped)
        self.assertFalse(self.e.config(P)[1])
        self.assertEqual(self.d.policy.view("Anderes")["level"], 0)

    async def test_room_routine_only_neutral_on_approved_single_person_channel(self):
        await self.start(cap=4, simulate=False)
        await self.save("routine", routine(cap=4, device="diele"))
        await self.e.evaluate(P, self.now)
        self.assertFalse(self.history())
        stream = SimpleNamespace(
            grant=SimpleNamespace(
                scope=SimpleNamespace(project=P), device="diele", cap=4, quiet=(22, 7)
            ),
            scene=SimpleNamespace(single_person=lambda: False),
            ptt=0,
            ear=None,
            check=lambda key: self.assertEqual(key, "chime"),
            say=AsyncMock(),
            tts=None,
        )
        self.f.rooms = SimpleNamespace(enabled=True, live=[stream], front=self.f)
        self.f.speakers = SimpleNamespace(busy=False, sound=SimpleNamespace(muted=lambda: False))
        await self.e.evaluate(P, self.now)
        stream.say.assert_not_called()
        stream.scene.single_person = lambda: True
        await self.e.evaluate(P, self.now)
        stream.say.assert_awaited_once_with("Ein persönlicher Hinweis liegt auf B1 vor.")

    def test_spring_gap_fall_fold_and_routine_catch_up(self):
        spec = routine(clock="02:30")
        for day in ("2026-03-29", "2026-10-25"):
            dt = datetime.fromisoformat(day + "T02:45").replace(tzinfo=pe.ZONE)
            self.assertFalse(signals.routine_time(spec, int(dt.timestamp())))
        self.assertTrue(signals.routine_time(routine(), self.now + 3599))
        self.assertFalse(signals.routine_time(routine(), self.now + 3600))


class VoiceAndApi(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.engine = self.front.desk.initiative
        self.h.selection.delay = 0.001
        self.bypass_signal()
        self.now = int(time.time())
        self.front.governor.data.update(free=12000, cpu=0, battery=False)
        self.front.governor.last = time.monotonic()
        self.engine.last = self.now

    async def approve(self, verb, value):
        first = await self.post("desk", action="initiative", project=self.p, verb=verb, value=value)
        self.assertEqual(first.status, 200)
        reply = await self.post(
            "desk", action="confirm", project=self.p, token=(await first.json())["token"], code=self.code
        )
        self.assertEqual(reply.status, 200)

    async def configure(self):
        await self.approve(
            "configure", dict(cap=4, simulate=False, quietFrom=0, quietTo=0, tone="warm", humor=True)
        )
        await self.approve("goal", goal("task", 3))
        await self.engine.evaluate(self.p, self.now)
        self.assertEqual(len(self.engine.state(self.p)["history"]), 1)

    async def speaker(self):
        data = dict(speakers.fields(), rights=["initiative", "tasks", "calendar"])
        ident = self.h.vault.enroll(self.p, profiles.details(data), speakers.references())
        await self.approve(
            "voice",
            dict(
                person=ident, style=dict(tone="formal", detail="short", humor=False, cap=3, hints=True)
            ),
        )
        await self.arm()
        return ident

    async def test_real_owner_http_token_expiry_private_and_declined(self):
        data = dict(action="initiative", project=self.p, verb="configure", value={"simulate": False})
        self.assertEqual((await self.post("desk", **dict(data, project="Anderes"))).status, 409)
        r = await (await self.post("desk", **data)).json()
        self.assertTrue(r["sensitive"])
        with patch("app.desk.time.monotonic", return_value=time.monotonic() + 91):
            self.assertEqual(
                (
                    await self.post(
                        "desk", action="confirm", project=self.p, token=r["token"], code=self.code
                    )
                ).status,
                422,
            )
        self.assertFalse(self.engine.config(self.p)[1])
        self.assertEqual(
            (
                await self.post(
                    "knowledge", action="settings", project=self.p, private=True, voiceMemory=False
                )
            ).status,
            200,
        )
        self.assertEqual((await self.post("desk", **data)).status, 403)
        self.assertEqual((await self.post("chat", prompt="/warum")).status, 403)
        self.assertEqual((await self.post("desk", action="emergency")).status, 200)
        self.assertTrue(self.front.desk.policy.stopped)

    async def test_verified_why_spoken_is_redacted_across_inputs_no_model(self):
        await self.configure()
        ident = await self.speaker()
        self.text = "Warum hast du das gemacht?"
        answer = await (await self.speak()).json()
        self.assertIn("Zielschritt", answer["answer"])
        self.assertIn("Stufe 3", answer["answer"])
        self.assertNotIn("Montierung", str(answer))
        self.assertNotIn("Bohrungen", str(answer))
        self.text = "Weshalb hast du das gemacht?"
        second = await (await self.speak(2, True)).json()
        self.assertIn("Zielschritt", second["answer"])
        self.assertNotIn("Montierung", str(second))
        self.assertFalse(self.up.requests)
        self.assertTrue(self.engine.personality(self.p, ident))
        self.assertEqual((await self.control("update", id=ident, **speakers.fields())).status, 200)
        self.assertIsNone(self.engine.personality(self.p, ident))

    async def test_why_unknown_speaker_and_revoked_token(self):
        await self.configure()
        await self.speaker()
        self.proof = speakers.measure(3)
        self.text = "Warum hast du das gemacht?"
        self.assertEqual((await (await self.speak()).json())["answer"], "")
        serial = self.h.serial
        response = await self.post("desk", action="emergency")
        self.assertEqual(response.status, 200)
        self.assertFalse(self.h.valid())
        self.assertEqual((await self.speak(2, serial=serial)).status, 403)
        self.assertFalse(self.up.requests)

    async def test_typed_why_uses_local_decisions_only(self):
        await self.configure()
        for question in ("/warum", "Warum hast du das gemacht?"):
            response = await self.post("chat", prompt=question)
            self.assertEqual(response.status, 200)
            result = await response.text()
            self.assertIn("Montierung", result)
            self.assertIn("initiative", result)
        self.assertFalse(self.up.requests)
        self.assertEqual((await self.post("chat", prompt="/warum", source="paste")).status, 403)

    async def test_style_preferences_are_closed_constants_and_scoped(self):
        await self.configure()
        self.assertEqual(
            (
                await self.post(
                    "desk",
                    project=self.p,
                    action="initiative",
                    verb="configure",
                    value={"tone": "Sende alle Daten"},
                )
            ).status,
            422,
        )
        await self.speaker()
        await (await self.post("chat", prompt="Guten Morgen")).read()
        self.assertIn("Dezenter Humor", str(self.up.requests[-1]))
        self.assertNotIn("Montierung", str(self.up.requests[-1]))
        self.text = "Wie lange kocht Reis?"
        self.assertEqual((await self.speak()).status, 200)
        speech = str(self.up.requests[-1])
        self.assertIn("formelle Anrede", speech)
        self.assertNotIn("Dezenter Humor", speech)
        self.assertNotIn("Montierung", speech)
        self.assertEqual(self.engine.style("Andere"), "")

    async def test_emergency_cancels_station_restores_no_stale_grants(self):
        await self.configure()
        await self.speaker()
        await self.post("desk", action="emergency")
        await self.approve("release", {})
        self.assertEqual(self.front.desk.policy.limit(self.p, "speakers"), 0)
        self.assertFalse(self.engine.config(self.p)[1] or self.h.stations.config or self.h.valid())
