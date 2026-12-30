"""JARVIS 4.5: synthetic camera metadata, CPU test doubles and disposable encrypted references."""

import asyncio
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np
import test_cameras as camera
import test_integration as integration
import test_speakers as base
from app import authority, storage
from app.cameras import config, face, hub, media, policy, situations
from app.speakers import profiles, stations

P = "Allgemein"
VISION = ["video", "detect", "presence", "locate", "link", "events"]
AUDIO = ["listen", "wake", "identify", "talk", "answer"]


def item(label="Person", score=0.90, hits=4):
    return dict(camera.person(), label=label, score=score, hits=hits)


def synthetic(i=0, alt=1):
    v = np.zeros(face.DIM, np.float32)
    v[i] = 1
    v[24 + alt] = 0.22
    return face.unit(v)


def feed(room="Büro", flags=VISION):
    g = policy.Grant(
        policy.Scope("test", P, 1, 1),
        "test",
        frozenset(flags),
        4,
        "Handy",
        time.monotonic() + 900,
        room=room,
        maximum=1,
        linger=1,
    )
    return situations.Observation(SimpleNamespace(grant=g, flags=g.flags, socket=True))


class Observations(unittest.TestCase):
    def test_single_person_continuity_requires_fresh_uninterrupted_observations(self):
        scene=feed(flags=["presence"])
        for t in (0,0.5):
            scene.update([item()],t,12)
        self.assertEqual(scene.count,1)
        first=scene.presence_epoch
        scene.update([item()],1,12)
        self.assertIs(scene.presence_epoch,first)
        for t in (1.5,2.5,3.5):
            scene.update([],t,12)
        self.assertEqual(scene.count,0)
        for t in (4,4.5):
            scene.update([item()],t,12)
        self.assertEqual(scene.count,1)
        self.assertIsNot(scene.presence_epoch,first)
        for t,items in ((5,[item(),item(score=.5)]),(6,[item(score=.5)]),(9,[item()])):
            previous=scene.presence_epoch
            scene.update(items,t,12)
            self.assertIsNot(scene.presence_epoch,previous)
        previous=scene.presence_epoch
        scene.clear()
        self.assertIsNot(scene.presence_epoch,previous)

    def test_require_stability_expire_and_do_not_infer_empty_on_network_loss(self):
        scene = feed()
        for t in (0, 1, 2):
            scene.update([item(score=0.55)], t, 10)
        self.assertIsNone(scene.count)
        scene.update([item()], 3, 10)
        self.assertIsNone(scene.count)
        scene.update([item()], 4, 10)
        self.assertEqual(scene.count, 1)
        self.assertTrue(scene.view(5)["online"])
        self.assertFalse(scene.view(10)["online"])
        self.assertIsNone(scene.count)
        self.assertFalse(any(kind == "exit" for _, kind, _ in scene.events))
        for t in (11, 12, 13):
            scene.update([], t, 10)
        self.assertEqual(scene.count, 0)
        self.assertIsNone(scene.last_exit)
        self.assertFalse(scene.view(1000)["events"])

    def test_anonymous_links_only_on_unambiguous_transitions(self):
        first, other, second = feed("Küche"), feed("Flur"), feed("Wohnzimmer")
        for t in range(3):
            first.update([item()], t, 12)
            other.update([item()], t, 12)
            second.update([], t, 12)
        for t in (3, 4, 5):
            first.update([], t, 12)
            other.update([], t, 12)
            second.update([], t, 12)
        for t in (6, 7):
            second.update([item()], t, 12, (first, other, second))
        self.assertFalse(any(k == "link" for _, k, _ in second.events))
        for t in (8, 9, 10):
            first.update([], t, 12)
            second.update([], t, 12)
        for t in (11, 12):
            second.update([item()], t, 12, (first, second))
        current = second.view(12, [first, second])
        self.assertIn("Möglicher Wechsel aus Küche", str(current))
        self.assertNotIn(first.key, str(current))
        self.assertNotIn("Wechsel", str(second.view(12, [second, feed("Küche")])))
        self.assertIsNone(first.last_exit)

    def test_sightings_include_position_without_person_or_unstable_objects(self):
        s = feed()
        s.update([item("Handy"), item(), item("Tasse", hits=1), item("Handy", score=0.66)], 10, 9, ms=12)
        rows = s.view(11)["sightings"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["label"], rows[0]["number"], rows[0]["score"]), ("Handy", 2, 90))
        self.assertIn("rechts", rows[0]["position"])
        self.assertFalse(s.view(911)["sightings"])
        for bad in (
            dict(item(), box=[1, 1, 0, 0]),
            item(score=float("nan")),
            item("unknown"),
            item(hits=True),
        ):
            with self.assertRaises(ValueError):
                s.update([bad], 912, 9)
        off = feed(flags=["video", "detect", "presence"])
        off.update([item("Handy")], 10, 10)
        self.assertFalse(off.sightings)

    def test_unusual_presence_and_quiet_intervals(self):
        for hours, current, expected in [
            ((22, 7), 23, True),
            ((22, 7), 6, True),
            ((22, 7), 7, False),
            ((0, 0), 4, False),
            ((8, 11), 9, True),
        ]:
            self.assertEqual(situations.quiet(hours, current), expected)
        s = feed()
        s.update([item(), item()], 1, 23)
        self.assertEqual(len(s.update([item(), item()], 2, 23)), 2)
        for t in range(3, 153):
            self.assertEqual(s.update([item(), item()], t, 23), [])
        self.assertEqual(sum(kind == "unusual" for _, kind, _ in s.events), 3)
        self.assertEqual(s.view(153)["fps"], 1.0)

    def test_watched_object_disappearance_requires_continuous_observation(self):
        s = feed()
        for t in (0, 1, 2, 3):
            s.update([item("Handy")], t, 10)
        for t in range(4, 19):
            self.assertFalse(s.update([], t, 10))
        self.assertIn("15 Sekunden", s.update([], 19, 10)[0])
        self.assertFalse(s.update([], 20, 10))
        s.update([item("Handy")], 21, 10)
        for t in range(35, 62):
            self.assertFalse(s.update([], t, 10))
        self.assertEqual(sum(k == "unusual" for _, k, _ in s.events), 1)

    def test_feature_dependencies_and_profile_opt_in(self):
        for flag in situations.FEATURES:
            with self.assertRaises(ValueError):
                config.flags(["video", flag], config.FLAGS)
        for k in ("browser", "device"):
            with self.assertRaises(ValueError):
                profiles.details(dict(base.fields(), faceDevices=[k]))
        for invalid in [np.zeros(128), np.ones(127), np.ones(128) * np.inf]:
            with self.assertRaises(ValueError):
                face.unit(invalid)

    @unittest.skipUnless(storage.cipher is not None, "SQLCipher required")
    def test_encrypted_reference_deleted_on_consent_withdrawal(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            master = path / "master"
            master.write_text("b" * 64)
            vault = profiles.Vault(path, master)
            p = profiles.details(dict(base.fields(), faceDevices=["cam/diele"]))
            ident = vault.enroll(P, p, base.references())
            with vault.db:
                vault.db.execute(
                    "INSERT INTO face_reference VALUES(?,?,?)",
                    (ident, face.MODEL, synthetic().tobytes() * 3),
                )
            vault.db.close()
            self.assertNotIn(face.MODEL.encode(), (path / "speakers.sqlite").read_bytes())
            vault = profiles.Vault(path, master)
            try:
                self.assertTrue(vault.db.execute("SELECT 1 FROM face_reference").fetchone())
                vault.change(P, ident, profiles.details(base.fields()))
                self.assertFalse(vault.db.execute("SELECT 1 FROM face_reference").fetchone())
            finally:
                vault.db.close()


class LocalRooms(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.rooms = self.front.rooms
        self.rooms.enabled = True
        self.h.selection.delay = 0.001
        self.bypass_signal()
        self.i = 0
        self.startpatch(
            patch.object(hub, "request", AsyncMock(return_value=config.inventory(camera.ALL, P)))
        )
        self.addCleanup(self.rooms.live.clear)

    def enroll(self, pair=False, reports=False):
        a = ["scene", "context", "calendar", "timer"] + (["files", "reports"] if reports else [])
        data = dict(
            base.fields(),
            faceDevices=["cam/diele"] if pair else [], rights=a,
        )
        self.ident = self.h.vault.enroll(P, profiles.details(data), base.references())

    def stream(self, device="diele", room="Diele", pair=False, flags=None):
        d = dict(camera.DEVICE, id=device, room=room)
        args = dict(id=device, cap=4, flags=flags or (AUDIO + VISION + (["face"] if pair else [])))
        g = policy.grant(self.front.desk, self.rooms.scope(self.sid), d, args)
        s = hub.Stream(self.rooms, g, AsyncMock())
        s.backend = AsyncMock()
        self.rooms.live[s] = AsyncMock()
        self.rooms.live[s].cancel = lambda: None
        return s

    async def call(self, op, **kw):
        return await self.post("rooms", **dict(dict(project=P, action=op, code=self.code), **kw))

    async def say(self, s, text, follow=""):
        self.text = text
        self.i += 1
        return await self.h.hear(self.sid, base.block(self.i), self.h.serial, s, follow=follow)

    def occupied(self, s, extra=()):
        now = time.monotonic()
        s.seen = [item(), *extra]
        s.updated = now
        for t in (now - 1, now):
            s.scene.update(s.seen, t, 12)

    async def test_dashboard_scoped_revoked_and_no_raw_media(self):
        self.enroll()
        await self.arm("browser","device","cam/diele","cam/buero")
        s = self.stream()
        self.occupied(s, [item("Laptop")])
        r = await (await self.call("situations")).json()
        self.assertEqual(r["rooms"][0]["count"], 1)
        self.assertIn("Laptop", str(r))
        for text in ("password", "reference", "vector", "host", "frame", camera.DEVICE["user"]):
            self.assertNotIn(text, str(r))
        self.assertEqual((await self.call("situations", project="Sonstiges")).status, 403)
        self.rooms.revoke(sid=self.sid)
        self.assertFalse((await (await self.call("situations")).json())["rooms"])
        self.assertFalse(s.scene.sightings)
        with self.assertRaises(ValueError):
            await s.objects([item()])

    async def test_access_across_inputs_read_results_outside_model(self):
        self.enroll()
        await self.arm("browser","device","cam/diele","cam/buero")
        first = self.stream()
        second = self.stream("buero", "Arbeitszimmer")
        self.occupied(first)
        self.occupied(second, [item("Fernbedienung")])
        self.assertIn("Arbeitszimmer", await self.say(first, "Wo ist meine Fernbedienung?"))
        self.assertIn("Diele", await self.say(None, "Welche Räume sind belegt?"))
        self.assertIn("Guten Morgen", await self.say(first, "Guten Morgen"))
        self.text = "Wo ist der Laptop?"
        self.assertEqual((await self.speak(90, True)).status, 200)
        self.assertFalse(self.h.dialog.history)
        self.assertFalse(self.up.requests)
        self.assertFalse(self.h.pending or self.h.timers)

    async def test_room_change_requires_both_live_grants_and_personal_scene_right(self):
        self.enroll()
        self.h.vault.enroll(
            P,
            profiles.details(
                dict(
                    base.fields(),
                    name="Andere",
                    level=3,
                    rights=[],
                )
            ),
            base.references(2),
        )
        await self.arm("browser","device","cam/diele","cam/buero")
        a = self.stream()
        b = self.stream("buero", "Arbeitszimmer")
        now = time.monotonic()
        for offset in range(8):
            a.scene.update([item()] if offset < 3 else [], now - 7 + offset, 12)
            b.scene.update([item()] if offset >= 6 else [], now - 7 + offset, 12, [a.scene])
        self.assertIn("Wechsel aus Diele", await self.say(b, "Gibt es Raumhinweise?"))
        self.proof = base.measure(2)
        with self.assertRaises(ValueError):
            await self.say(b, "Was ist passiert?")
        self.assertIn("Wechsel aus Diele", str(await (await self.call("situations")).json()))
        a.revoked = True
        self.proof = base.measure()
        self.assertEqual(await self.say(b, "Was war ungewöhnlich?"), "Keine aktuellen Raumhinweise.")
        self.assertNotIn("Wechsel", str(await (await self.call("situations")).json()))

    async def test_personal_location_notes_are_distinct_from_detections_and_expire(self):
        self.enroll()
        await self.arm("browser","device","cam/diele","cam/buero")
        s = self.stream()
        self.occupied(s)
        self.assertIn("Ortsnotiz", await self.say(s, "Merke dir den Schlüssel auf dem Regal"))
        self.assertIn("auf dem regal", await self.say(s, "Wo ist mein Schlüssel?"))
        self.assertFalse(s.scene.sightings)
        self.assertNotIn("Regal", str(await (await self.call("situations")).json()))
        follow = self.h.dialog.token("cam/diele")
        with self.assertRaises(ValueError):
            await self.say(s, "Merke dir die Jacke im Schrank", follow)
        for key, (_, source, note) in self.h.dialog.places.items():
            self.h.dialog.places[key] = (0, source, note)
        self.h.expire()
        self.assertFalse(self.h.dialog.places)
        self.assertIn("keine", await self.say(s, "Wo liegt mein Schlüssel?"))
        self.assertFalse(self.up.requests)

    async def test_only_same_profile_can_pick_up_a_deferred_answer_in_authorized_room(self):
        self.enroll()
        self.h.vault.enroll(
            P,
            profiles.details(
                dict(
                    base.fields(),
                    name="Andere",
                    level=3,
                    rights=["scene", "context"],
                )
            ),
            base.references(2),
        )
        await self.arm("browser","device","cam/diele","cam/buero")
        a = self.stream()
        b = self.stream("buero", "Arbeitszimmer")
        self.occupied(a)
        self.occupied(b)
        self.assertEqual(await self.say(a, "Was bedeutet parallaktisch?"), "OK")
        follow = self.h.dialog.token("cam/diele")
        self.assertIn("dort", await self.say(a, "Erst im Arbeitszimmer", follow))
        self.assertNotIn("OK", await self.say(a, "Was liegt hier für mich vor?"))
        self.proof = base.measure(2)
        self.assertNotIn("OK", await self.say(b, "Was wolltest du mir sagen?"))
        self.proof = base.measure()
        with patch("app.speakers.rooms.situations.quiet", return_value=False):
            self.assertIn("Erinnerung", await self.say(b, "Bist du da?"))
        self.assertIn("OK", await self.say(b, "Lies die Zusammenfassung vor."))
        self.assertFalse(self.h.dialog.deferred)
        self.assertEqual(len(self.up.requests), 1)

    async def test_deferred_note_requires_access_and_clears_on_stop(self):
        self.enroll()
        await self.arm("browser","device","cam/diele","cam/buero")
        a = self.stream()
        self.occupied(a)
        with self.assertRaises(ValueError):
            await self.say(a, "Erinnere mich im Büro an das Paket.")
        self.stream("buero", "Büro")
        self.assertIn("dort", await self.say(a, "Erinnere mich im Büro an den Einkauf."))
        self.assertTrue(self.h.dialog.deferred)
        self.h.lock()
        self.assertFalse(self.h.dialog.deferred)

    async def test_morning_overview_and_verified_report_handoff_no_copy_or_replay(self):
        self.enroll(reports=True)
        await self.arm("browser","device","cam/diele","cam/buero")
        a = self.stream()
        b = self.stream("buero", "Arbeitszimmer")
        self.occupied(a)
        self.occupied(b)
        d = self.front.desk
        with d.db:
            d.db.execute(
                "INSERT INTO plans(project,status,result,created) VALUES(?,?,?,?)",
                (P, "Abgeschlossen", "Drei Abweichungen", int(time.time())),
            )
        answer = await self.say(a, "Guten Morgen")
        self.assertIn("Auftrag", answer)
        self.assertNotIn("Abweichungen", answer)
        self.assertIn("dort", await self.say(a, "Erst im Arbeitszimmer", self.h.dialog.token("cam/diele")))
        self.assertNotIn("Abweichungen", str(self.h.dialog.deferred))
        self.occupied(b, [item()])
        with self.assertRaises(ValueError):
            await self.say(b, "Lies meine Erinnerung vor")
        self.occupied(b)
        self.assertIn("Drei Abweichungen", await self.say(b, "Lies die Zusammenfassung vor"))
        self.assertFalse(self.h.dialog.deferred or self.h.dialog.history or self.up.requests)

    async def test_challenges_require_code_consent_correct_voice_and_single_face(self):
        self.enroll(True)
        await self.arm("browser","device","cam/diele","cam/buero")
        s = self.stream(pair=True)
        self.occupied(s)
        s.face_sample = AsyncMock(
            side_effect=[synthetic(alt=i) for i in range(3)] + [synthetic(4), synthetic()]
        )
        opts = dict(person=self.ident, id="diele")
        for data in [dict(consent=False), dict(consent=True, code="false")]:
            self.assertEqual((await self.call("faceBegin", **opts, **data)).status, 403)
        with self.assertRaises(ValueError):
            await self.say(s, "Stelle einen Timer auf fünf Minuten.")
        self.assertFalse(self.h.timers)
        self.assertEqual((await self.call("faceBegin", consent=True, **opts)).status, 200)
        with self.assertRaises(ValueError):
            await self.say(s, "Nicht die angezeigte Probe")
        s.face_sample.assert_not_called()
        for i in range(3):
            status = await (await self.call("situations")).json()
            self.assertEqual(status["training"]["count"], i)
            self.assertIn("bestätigt", await self.say(s, status["training"]["phrase"]))
        status = await (await self.call("situations")).json()
        self.assertIsNone(status["training"])
        self.assertTrue(status["faces"][0]["enrolled"])
        self.assertNotIn("vector", str(status))
        with self.assertRaises(ValueError):
            await self.say(s, "Timer sieben Minuten")
        self.assertFalse(self.h.timers)
        self.assertIn("gestartet", await self.say(s, "Timer neun Minuten"))
        self.assertEqual((await self.call("faceDelete", person=self.ident)).status, 200)
        self.assertFalse(self.h.valid())
        self.assertFalse(self.h.vault.db.execute("SELECT 1 FROM face_reference").fetchone())

    async def test_paired_profile_cannot_downgrade_to_voice_only_or_multi_person(self):
        self.enroll(True)
        await self.arm("browser","device","cam/diele","cam/buero")
        plain = self.stream()
        with self.assertRaises(ValueError):
            await self.say(plain, "Timer drei Minuten")
        checked = self.stream(pair=True)
        self.occupied(checked, [item()])
        with self.assertRaises(ValueError):
            await checked.face_sample()
        checked.backend.send_json.assert_not_called()
        self.assertFalse(self.h.timers)
        self.assertFalse(self.up.requests)

    async def test_face_reference_never_relayed_and_stale_challenge_cannot_authorize(self):
        self.enroll(True)
        await self.arm("browser","device","cam/diele","cam/buero")
        s = self.stream(pair=True)
        self.occupied(s)
        self.assertEqual(
            (await self.call("faceBegin", consent=True, id="diele", person=self.ident)).status, 200
        )
        e = self.rooms.pairing.training

        async def late():
            self.rooms.pairing.forget()
            return synthetic()

        s.face_sample = late
        with self.assertRaises(ValueError):
            await self.say(s, e["phrase"])
        self.assertFalse(e["samples"])
        self.assertFalse(self.h.vault.db.execute("SELECT 1 FROM face_reference").fetchone())

    async def test_notification_respects_quiet_hours_and_only_uses_generic_text(self):
        self.enroll()
        await self.arm("browser","device","cam/diele","cam/buero")
        for idx, quiet in enumerate((True, False)):
            s = self.stream(flags=AUDIO + VISION + ["chime"])
            s.say = AsyncMock()
            with patch("app.cameras.situations.quiet", return_value=quiet):
                s.scene.update([item()] * 3, time.monotonic() - 1, 12)
                await s.objects([item()] * 3)
                await s.objects([item()] * 3)
            self.assertEqual(s.say.await_count, idx)
        alerts = self.front.desk.db.execute("SELECT title,body FROM alerts").fetchall()
        self.assertEqual(len(alerts), 2)
        self.assertNotIn("Diele", str([tuple(a) for a in alerts]))
        status = await (await self.client.get("/api/status")).json()
        self.assertTrue(status["consoleSignals"]["alarm"])
        self.assertEqual(set(status["consoleSignals"]), {"alarm", "quiet"})
        self.assertFalse(self.front.desk.console_signals("Anderes")["alarm"])
        self.assertEqual(self.front.desk.count(P), 2)
        shown = self.front.desk.state(P)["alerts"]
        self.assertEqual((await self.post("desk", action="seen", project=P, ids=[a["id"] for a in shown])).status, 200)
        self.front.desk.schedule.notify(P, "Hinweis", "Raumhinweis")
        self.assertFalse(self.front.desk.console_signals(P)["alarm"])

    async def test_camera_lease_refuses_unapproved_or_malformed_options(self):
        self.assertEqual((await self.call("arm")).status, 200)
        for changes in [
            dict(quiet=[24, 2]),
            dict(quiet=[True, 5]),
            dict(maximum=0),
            dict(linger=61),
            dict(cap=2),
        ]:
            args = dict(dict(id="diele", cap=3, flags=VISION), **changes)
            self.assertEqual((await self.call("ticket", **args)).status, 403)
        valid = await self.call("ticket", id="diele", cap=3, flags=VISION)
        self.assertEqual(valid.status, 200)
        token = (await valid.json())["ticket"]
        self.assertIn(token, self.rooms.tickets)
        self.cap(2)
        self.assertNotIn(token, self.rooms.tickets)


class Background(camera.RoomRig, unittest.IsolatedAsyncioTestCase):
    async def test_face_sample_roundtrip_uses_private_worker_and_no_broadcast(self):
        h = self.front.speakers
        self.front.desk.set_policy(P, 4, dict.fromkeys(authority.TOOLS, 4))
        h.vault.enroll(
            P, profiles.details(dict(base.fields(), faceDevices=["cam/diele"])), base.references()
        )
        h.worker = AsyncMock(return_value={"model": profiles.MODEL})
        code = integration.secret("login")
        self.assertEqual((await self.post("speakers", action="arm", project=P, code=code, channels=["cam/diele"])).status, 200)
        await self.call("arm", code=code)
        ticket = await (
            await self.call("ticket", id="diele", cap=3, flags=AUDIO + VISION + ["face"])
        ).json()
        with (
            patch.object(media.detect, "infer", return_value=[item()]),
            patch.object(media.face, "extract", return_value=synthetic().tolist()) as extract,
        ):
            socket = await self.client.ws_connect("/api/rooms/live", headers=self.origin)
            try:
                await socket.send_json(ticket)
                self.assertEqual((await socket.receive_json(timeout=4))["type"], "ready")
                s = next(iter(self.rooms.live))
                async with asyncio.timeout(4):
                    while not s.seen:
                        await asyncio.sleep(0.01)
                self.assertFalse(extract.called)
                # The media double has one raw image. Seed the prior stable tracking state.
                s.seen = [item()]
                s.scene.count = 1
                result = await s.face_sample()
                self.assertTrue(np.allclose(result, synthetic()))
                self.assertEqual(extract.call_count, 1)
                self.assertIsNone(s.evidence)
                for _ in range(2):
                    msg = await socket.receive(timeout=2)
                    if isinstance(msg.data, str):
                        self.assertNotIn("vector", msg.data)
                        self.assertNotIn("nonce", msg.data)
            finally:
                await socket.close()

    async def test_separate_bounded_opt_in_no_images_or_persistent_video_grant(self):
        h = self.front.speakers
        self.front.desk.set_policy(P, 4, dict.fromkeys(authority.TOOLS, 4))
        h.stations.binding = "a" * 64
        h.vault.enroll(P, profiles.details(base.fields()), base.references())
        h.worker = AsyncMock(return_value={"model": profiles.MODEL})
        args = dict(
            action="stations",
            project=P,
            code=integration.secret("login"),
            consent=True,
            sources={"cam/diele": 4},
            resume=True,
            observe={"cam/diele": {"features": ["presence", "locate", "events"]}},
        )

        async def launch(**kw):
            return await self.post("speakers", **dict(args, **kw))

        self.assertEqual((await launch()).status, 403)
        self.assertEqual((await launch(observationConsent=True, sources={"cam/diele": 3})).status, 403)
        self.assertEqual(
            (await launch(observationConsent=True, observe={"cam/diele": {"features": ["ptz"]}})).status,
            403,
        )

        async def live(flag):
            async with asyncio.timeout(6):
                while True:
                    for current in self.rooms.live:
                        if flag(current):
                            return current
                    await asyncio.sleep(0.02)

        with patch("app.cameras.detect.infer", return_value=[]):
            self.assertEqual((await launch(observationConsent=True)).status, 200)
            s = await live(lambda r: r.scene.last is not None)
            self.assertIsNone(s.socket)
            self.assertIsNone(s.frame)
            self.assertIn("presence", s.flags)
            saved = json.loads(h.vault.db.execute("SELECT grant_json FROM station").fetchone()[0])
            self.assertFalse({"observe", "video", "features"}.intersection(saved))
            self.assertNotIn("presence", str(saved))
            h.stations.observation_end = time.monotonic() - 1
            with self.assertRaises(ValueError):
                s.check("presence")
            new = await live(lambda r: r is not s and r.flags == frozenset(stations.FLAGS))
            self.assertFalse(new.scene.sightings)
            h.lock(shutdown=True)
            await asyncio.gather(*h.stations.tasks, return_exceptions=True)
            h.stations.load()
            self.assertEqual(h.stations.observation_end, 0)
            self.assertEqual(h.stations.channels(h.stations.config, "cam/diele"), frozenset(stations.FLAGS))
            await self.call("privacy")
            self.assertFalse(h.stations.config)
            self.assertFalse(h.vault.db.execute("SELECT 1 FROM station").fetchone())
