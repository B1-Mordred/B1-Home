"""Direct voice grants are narrow, opt-in and separate from the project policy."""
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import test_jarvis45 as cameras
import test_self_help as help_cases
import test_speakers as base
from app import authority
from app.speakers import capabilities, commands, direct, profiles
from app.speakers.hub import Speakers


class Direct(base.Rig, unittest.IsolatedAsyncioTestCase):
    say = help_cases.Help.say
    propose = help_cases.Help.propose

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.d.set_policy(self.p, 4, dict(speakers=4, home=3, nodes=3, adapters=3, rules=3))
        self.before = self.d.policy.view(self.p)
        self.rights = [*direct.LABELS, "context", "nodes", "semantic"]
        self.ident = self.register(rights=self.rights)
        self.h.selection.delay = .001
        self.bypass_signal()
        self.i = 0

    async def person(self, ident=None):
        rows = (await (await self.control("list")).json())["profiles"]
        return next(r for r in rows if r["id"] == (ident or self.ident))

    async def save(self, *rights, **extra):
        offer = (await self.person())["direct"]
        data = dict(id=self.ident, revision=offer["revision"], confirm=True, rights=list(rights))
        return (await self.control("direct", **(data | extra))).status

    async def enable(self, *rights):
        self.assertEqual(await self.save(*rights), 200)
        await self.arm("browser")

    async def test_only_one_profile_persists_without_change_to_project_or_ai(self):
        another = self.h.vault.enroll(self.p, profiles.details(dict(base.fields(), name="Zweit",
                                      rights=["files"])), base.references(1))
        foreign = self.h.vault.enroll("Anderes", profiles.details(base.fields()), base.references())
        old = await self.person()
        self.assertEqual(len([s for s in old["access"] if s.startswith("Gesperrt")]), 15)
        self.assertFalse(old["direct"]["selected"])
        self.assertEqual(len(old["direct"]["choices"]), 16)
        self.assertEqual(await self.save(*direct.LABELS), 200)
        now = await self.person()
        self.assertEqual(set(now["direct"]["selected"]), set(direct.LABELS))
        self.assertFalse(any(s.startswith("Gesperrt") for s in now["access"]))
        self.assertFalse((await self.person(another))["direct"]["selected"])
        self.assertEqual(now["rights"], old["rights"])
        self.assertEqual(self.d.policy.view(self.p), self.before)
        self.assertEqual(self.d.policy.limit(self.p, "plan"), 2)
        self.assertRaises(ValueError, self.d.policy.require, self.p, "inventory", 3)
        self.h.lock(shutdown=True)
        recovered = Speakers(self.front, Path(self.temp.name))
        self.addCleanup(recovered.vault.db.close)
        person = recovered.vault.identify(self.p, base.measure())
        self.assertEqual(set(direct.selected(self.before, person)), set(direct.LABELS))
        other = recovered.vault.identify("Anderes", base.measure())
        self.assertEqual(other.ident, foreign)
        self.assertFalse(other.direct)
        self.assertEqual(authority.Policy(self.d.db).view(self.p), self.before)
        self.assertFalse(self.up.requests)

    async def test_explicit_code_review_no_stale_or_inline_grants(self):
        offer = (await self.person())["direct"]
        for fields in (dict(confirm=False), dict(confirm=1), dict(code="wrong"), dict(rights=["timer"]),
                       dict(rights=["files", "files"]), dict(rights=["files", 3]), dict(revision="old"),
                       dict(project="Anderes"), dict(id="missing")):
            self.assertEqual(await self.save("files", **fields), 403)
        self.assertFalse((await self.person())["direct"]["selected"])
        self.assertEqual(await self.save("calendar"), 200)
        self.assertEqual(await self.save("tasks", revision=offer["revision"]), 403)
        def edit(**fields):
            return self.control("update", **(dict(base.fields(), id=self.ident, rights=self.rights) | fields))
        self.assertEqual((await edit(name="Neu", direct={"rights":["files"]})).status, 200)
        self.assertEqual((await self.person())["direct"]["selected"], ["calendar"])
        self.assertEqual((await edit(rights=["calendar"])).status, 200)
        self.assertFalse((await self.person())["direct"]["selected"])
        self.assertEqual(await self.save("files"), 403)
        self.assertEqual((await edit(role="family",level=3,rights=["calendar"])).status, 200)
        self.assertIsNone((await self.person())["direct"])
        self.assertEqual(self.d.policy.view(self.p), self.before)

    async def test_only_a_current_verified_unambiguous_command(self):
        await self.enable("calendar")
        ctx = self.h.channel(self.sid)
        person = self.h.vault.identify(self.p, base.measure())
        ctx.cap, ctx.ident, ctx.person, ctx.rights = 4, person.ident, person, person.rights
        ctx.intent = commands.parse("Termine heute")
        self.assertFalse(capabilities.permitted(ctx, "calendar"))
        self.assertRaises(ValueError, ctx.check)
        direct.bind(ctx,ctx.intent)
        ctx.check()
        for change in (dict(intent=replace(ctx.intent)), dict(short=True), dict(overlap=True),
                       dict(unsafe_transcript=True), dict(cancelled=True), dict(ident="other"),
                       dict(serial="expired"), dict(source="device"), dict(cap=2), dict(rights=()),
                       dict(project="Anderes")):
            self.assertRaises(ValueError, replace(ctx, **change).check)
        self.assertFalse(any(r["tool"] == "calendar" for r in capabilities.catalogue(ctx)))
        self.assertEqual(await self.save(), 200)
        self.assertRaises(ValueError, ctx.check)
        v = profiles.Vault(Path(self.temp.name))
        self.addCleanup(v.db.close)
        self.assertFalse(v.identify(self.p, base.measure()).direct)
        self.assertEqual(self.d.policy.view(self.p), self.before)

    async def test_limits_and_emergency_never_revive_grants(self):
        await self.enable("files")
        self.d.set_policy(self.p, 4, dict(self.before["tools"], files=1))
        self.assertNotIn("files", (await self.person())["direct"]["choices"])
        self.d.set_policy(self.p, 4, self.before["tools"])
        self.assertFalse((await self.person())["direct"]["selected"])
        await self.enable("files")
        self.d.initiative.emergency(self.p)
        self.assertIsNone((await self.person())["direct"])
        self.assertEqual(self.h.state(self.sid), "locked")

    async def test_direct_answers_and_card_still_requires_owner(self):
        await self.enable("files","tasks","calendar","card")
        for text, expected in (("Termine heute", "Kein Termin"), ("Meine offenen Aufgaben", "Keine offenen Aufgaben"),
                               ("Projektwissen Regenbogen", "Projektwissen")):
            self.assertIn(expected, (await self.say(text))["answer"])
        self.assertIn("B1", (await self.say("Neue Aufgabe Labor prüfen"))["answer"])
        token, = self.h.pending
        count = lambda: self.d.db.execute("SELECT count(*) FROM cards").fetchone()[0]
        self.assertEqual(count(), 0)
        self.assertEqual((await self.control("approve", token=token)).status, 200)
        self.assertEqual(count(), 1)
        await self.say("Neue Aufgabe Labor lüften")
        pending, = self.h.pending
        self.assertEqual(await self.save("files"), 200)
        self.assertEqual((await self.control("approve", token=pending)).status, 403)
        self.assertEqual(count(), 1)
        self.assertEqual(self.d.policy.view(self.p), self.before)

    async def test_only_reply_preferences_and_browser_navigation(self):
        await self.enable("preferences","partner")
        self.assertIn("kurze antworten", (await self.say("Antworte mir kurz"))["answer"])
        self.assertIn("kurze antworten", (await self.say("Welche Vorlieben hast du gespeichert"))["answer"])
        self.text = "Merke dir automatische Gesprächsübergabe"
        self.assertEqual((await self.speak(37)).status,403)
        rows = self.h.vault.db.execute("SELECT kind FROM voice_preferences").fetchall()
        self.assertEqual(rows,[("length",)])
        self.assertIn("setting",await self.say("Zeig mir die Spracherkennung"))
        self.assertNotIn("characterChanged",await self.say("Stelle die Lautstärke auf siebzig Prozent"))
        self.assertFalse(self.h.dialog.settings)
        self.assertEqual(self.d.policy.view(self.p), self.before)

    async def test_paging_requires_fresh_access_to_same_source(self):
        await self.enable("tasks")
        rows = [dict(id=i, priority=1, title=f"Schritt {i}", done=False, kind="task", due=0, end=0)
                for i in range(1, 6)]
        with patch("app.personal.items", return_value=rows):
            first = (await self.say("Meine offenen Aufgaben"))["answer"]
            self.assertIn("Die nächsten drei", first)
            another = (await self.say("Die nächsten drei bitte"))["answer"]
            self.assertNotEqual(first, another)
            self.assertIn("Schritt", another)
        self.assertEqual(await self.save(), 200)
        self.assertFalse(self.h.dialog.references)

    async def test_system_setting_is_separate_and_requires_second_phrase(self):
        await self.enable("settings")
        self.assertIn("Einstellungen mit Bestätigung erlaubt", (await self.say("Welche Rechte habe ich?"))["answer"])
        phrase = await self.propose("Stelle die Lautstärke auf siebzig Prozent")
        self.assertNotEqual(self.front.character.data["profiles"][0]["volume"], 70)
        self.assertEqual((await self.say(phrase))["characterChanged"], ["volume",70])
        self.assertFalse(self.h.dialog.settings)
        self.assertEqual(await self.save(), 200)
        self.h.last_words.clear()
        self.assertIn("Einstellungen hier gesperrt", (await self.say("Welche Rechte habe ich?"))["answer"])
        self.assertEqual(self.d.policy.view(self.p), self.before)

    async def test_station_and_unrelated_turn_survive_revoke_and_stale_regrant(self):
        other = self.h.vault.enroll(self.p, profiles.details(dict(base.fields(), name="Zweit",
                                      rights=["files"])), base.references(1))
        await self.arm("browser")
        ctx = self.h.channel(self.sid)
        speaker = self.h.vault.identify(self.p, base.measure(1))
        ctx.person, ctx.ident, ctx.cap, ctx.rights = speaker, other, 4, speaker.rights
        initial = (await self.person())["direct"]
        with patch.object(self.h.stations, "stop") as stop:
            self.assertEqual(await self.save("files"), 200)
            self.assertEqual(await self.save(), 200)
            self.assertEqual(await self.save("files", revision=initial["revision"]), 403)
            stop.assert_not_called()
        ctx.check()
        self.assertEqual(self.h.state(self.sid), "verified")

    async def test_workplace_and_mandates_are_read_only_or_drafts(self):
        await self.enable("world","delegation","partner","inventory","tasks","calendar")
        self.assertIn("0 offene Projektaufträge",(await self.say("Projektstand"))["answer"])
        with patch.object(self.d.inventory, "project_rows", wraps=self.d.inventory.project_rows) as links:
            self.assertIn("Vorschau", (await self.say("Arbeitsstand"))["answer"])
            self.assertTrue(links.call_args.kwargs["own_only"])
        self.assertIn("Ablageort", (await self.say("Wo habe ich den Hammer hingelegt"))["answer"])
        self.assertFalse(self.d.world.active)
        self.assertFalse(self.d.db.execute("SELECT id FROM mandates").fetchall())
        self.assertEqual(self.d.policy.view(self.p), self.before)
        for op in ("standing","watchInbox","watchQuiet","tomorrow","quiet","picture"):
            self.assertIsNone(direct.command(commands.Intent("mission",3,"delegation",op)))

    async def test_camera_reply_rechecks_presence_and_grant_during_playback(self):
        self.d.set_policy(self.p, 4, dict(self.before["tools"], cameras=4, vision=4, rules=4))
        self.rooms = self.front.rooms
        self.rooms.enabled = True
        self.addCleanup(self.rooms.live.clear)
        self.startpatch(patch.object(cameras.hub, "request",
                                    return_value=cameras.config.inventory(cameras.camera.ALL, self.p)))
        self.assertEqual(await self.save("calendar"), 200)
        await self.arm("browser", "cam/diele")
        stream = cameras.LocalRooms.stream(self)
        cameras.LocalRooms.occupied(self, stream)
        reply = {}
        self.text = "Termine morgen"
        result = await self.h.hear(self.sid, base.block(2), self.h.serial, stream, camera_reply=reply)
        self.assertIn("Kein Termin", result)
        guard = reply["guard"]
        guard()
        with patch.object(stream.scene, "single_person", return_value=False):
            self.assertRaises(ValueError, guard)
        self.assertEqual(await self.save(), 200)
        self.assertRaises(ValueError, guard)
        self.assertEqual(await self.save("calendar"), 200)
        self.assertRaises(ValueError, guard)

    async def test_ptz_only_one_explicitly_authorized_active_camera(self):
        await self.enable("ptz")
        self.rooms = self.front.rooms
        self.rooms.enabled = True
        self.addCleanup(self.rooms.live.clear)
        one = cameras.LocalRooms.stream(self, flags=["video","ptz"])
        self.assertIn("Kamerabefehl",(await self.say("Kamera links"))["answer"])
        one.backend.send_json.assert_awaited_once_with(dict(type="move",direction="left"))
        two = cameras.LocalRooms.stream(self, "tuer", flags=["video","ptz"])
        self.text = "Kamera rechts"
        self.assertEqual((await self.speak(72)).status,403)
        self.assertEqual(one.backend.send_json.await_count, 1)
        two.backend.send_json.assert_not_awaited()
        self.assertEqual(self.d.policy.view(self.p), self.before)
