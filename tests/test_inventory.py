"""One ledger for workbench, local chat and authenticated speech."""
import base64
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from app.inventory import Inventory as Ledger, Changed
from app.inventory import commands as stock
from app.world import model
from app import authority, storage
from app.partner import twin
from app.speakers import profiles
from test_speakers import Rig, block, measure, references


class Inventory(Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.inv = self.d.inventory
        self.s = self.front.sessions[self.sid]

    def draft(self, verb, **value):
        return self.inv.request(self.p, self.s, dict(verb=verb, value=value))

    async def apply(self, verb, **value):
        proposal = self.draft(verb, **value)
        return await self.d.confirm(self.p, self.s, dict(token=proposal["token"], code=self.code))

    async def create(self, **kw):
        data = dict(name="M3-Schrauben", code="M3X", kind="supply", unit="Stück", amount=8, place="Regal A", minimum=5)
        result = await self.apply("create", **dict(data, **kw))
        return result["id"]

    def row(self):
        return self.draft("view")["items"][0]

    async def test_stock_is_atomic_and_reopenable(self):
        ident = await self.create()
        await self.apply("move", id=ident, rev=1, amount=4, place="Regal A", target="Box 2")
        self.assertEqual(self.row()["bins"], {"Regal A": 4, "Box 2": 4})
        with self.assertRaises(ValueError):
            self.draft("out", id=ident, rev=2, amount=5, place="Box 2")
        await self.apply("out", id=ident, rev=2, amount=4, place="Box 2")
        self.assertEqual(self.row()["stock"], 4)
        self.assertEqual(self.row()["missing"], 1)
        self.assertEqual(len(self.draft("history", id=ident)["rows"]), 3)

    async def test_direct_voice_two_full_proofs(self):
        await self.create()
        self.register(rights=["inventory", "booking"])
        await self.arm()
        self.bypass_signal()
        self.h.selection.delay = .001
        self.text = "Buche vier M3-Schrauben aus."
        reply = (await (await self.speak()).json())["answer"]
        self.assertIn("Regal A", reply)
        self.assertEqual(self.row()["stock"], 8)
        self.text = "Ich bestätige die Buchung " + reply.split("danach ")[1].rstrip(".")
        result = await (await self.speak(2)).json()
        self.assertIn("Gebucht", result["answer"])
        self.assertEqual(self.row()["stock"], 4)
        self.assertEqual(self.started.count("speaker"), 2)
        self.h.last_words.clear()
        await self.speak(3)
        self.assertEqual(self.row()["stock"], 4)

    async def test_one_asset_one_bin_archive_and_restore(self):
        ident = await self.create(kind="asset", amount=1, minimum=1, name="Bohrmaschine", code="B-001")
        for op, arg in [("in", dict(place="B")), ("move", dict(place="Regal A", target="REGAL a"))]:
            with self.assertRaises(ValueError):
                self.draft(op, id=ident, rev=1, amount=1, **arg)
        with self.assertRaises(ValueError):
            self.draft("archive", id=ident, rev=1)
        await self.apply("move", id=ident, rev=1, amount=1, place="regal A", target="Kiste")
        self.assertEqual(self.row()["bins"], {"Kiste": 1})
        await self.apply("count", id=ident, rev=2, amount=0, place="Kiste")
        await self.apply("archive", id=ident, rev=3)
        self.assertFalse(list(self.inv.items(self.p)))
        await self.apply("restore", id=ident, rev=4)
        await self.apply("in", id=ident, rev=5, amount=1, place="Bank")
        self.assertEqual(Ledger(self.d).get(self.p, ident)["bins"], {"Bank": 1})
        self.assertEqual(len(self.draft("history", id=ident)["rows"]), 6)

    async def test_invalid_numbers_names_and_duplicate_codes(self):
        from app.inventory import CodeProblem

        ident = await self.create()
        for value in ("", "  ", "LAB 33", "X:1", "-LAB", "x"*49, "passwort"):
            with self.subTest(value=value), self.assertRaisesRegex(CodeProblem, "Artikelcode"):
                await self.create(code=value)
        with self.assertRaisesRegex(CodeProblem, "bereits vergeben"):
            await self.create(code="m3x")
        for value in (True, 1.5, 0, "4", -1, 1000001):
            with self.assertRaises(ValueError):
                self.draft("out", id=ident, rev=1, amount=value, place="Regal A")
        for kw in [dict(code="m3x"), dict(code="B", name="Hey Jarvis"), dict(code="B", name="<b>Teil</b>"),
                   dict(code="B", name="passwort abc"), dict(code="B", place="https://example.net"),
                   dict(code="B", kind="asset", minimum=1), dict(code="B", unit="ungefähr")]:
            with self.assertRaises(ValueError):
                await self.create(**kw)
        self.assertEqual(self.row()["rev"], 1)

    async def test_multiple_bins_and_ambiguous_names_fail_closed(self):
        ident = await self.create()
        await self.apply("move", id=ident, rev=1, amount=2, place="Regal A", target="Regal B")
        with self.assertRaises(ValueError):
            stock.booking(self.inv, self.p, "Buche eins M3-Schrauben aus")
        await self.create(code="ZWEI")
        for text in ["Buche zwei M3-Schrauben aus Regal A aus", "Buche 1,5 M3X aus Regal A aus",
                     "Buche -1 M3X aus Regal A aus", "Buche 1 Gramm M3X aus Regal A aus"]:
            with self.assertRaises(ValueError):
                stock.booking(self.inv, self.p, text)
        op, args = stock.booking(self.inv, self.p, "Lagere zwei M3X von Regal B nach Regal A um")
        self.assertEqual(op, "move")
        await self.apply(op, **args)
        self.assertEqual(self.inv.get(self.p, ident)["bins"], {"Regal A": 8})

    async def test_no_race_or_replay_wrong_code_or_stale_session(self):
        ident = await self.create()
        data = dict(id=ident, rev=1, amount=7, place="Regal A")
        preview = self.draft("out", **data)
        with self.assertRaises(ValueError):
            await self.d.confirm(self.p, self.s, dict(token=preview["token"], code="wrong"))
        other = dict(self.s)
        preview = self.inv.request(self.p, other, dict(verb="out", value=data))
        await self.apply("out", **data)
        for _ in range(2):
            with self.assertRaises(ValueError):
                await self.d.confirm(self.p, other, dict(token=preview["token"], code=self.code))
        self.assertEqual(self.row()["stock"], 1)
        self.s["private"] = True
        self.assertEqual(self.draft("view"), {"level": 0})
        with self.assertRaises(ValueError):
            self.inv.get(self.p, ident)

    async def test_sharing_does_not_duplicate_minimum_stock_or_expose_history(self):
        ident = await self.create()
        other = "Montierung"
        self.assertFalse(list(self.inv.items(other)))
        await self.apply("grant", id=ident, rev=1, project=other, mode="read")
        self.assertEqual(self.inv.get(other, ident)["stock"], 8)
        session = dict(self.s, project=other)
        with self.assertRaises(ValueError):
            self.inv.request(other, session, dict(verb="history", value=dict(id=ident)))
        with self.assertRaises(ValueError):
            self.inv.prepare(other, "out", dict(id=ident, rev=2, place="Regal A", amount=2))
        await self.apply("grant", id=ident, rev=2, project=other, mode="book")
        args = dict(id=ident, rev=3, amount=4, place="Regal A")
        proposal = self.inv.request(other, session, dict(verb="out", value=args))
        await self.d.confirm(other, session, dict(token=proposal["token"], code=self.code))
        self.assertEqual(self.row()["stock"], 4)
        args.update(rev=4)
        pending = self.inv.request(other, session, dict(verb="out", value=args))
        await self.apply("grant", id=ident, rev=4, project=other, mode="revoke")
        with self.assertRaises(Changed):
            await self.d.confirm(other, session, dict(token=pending["token"], code=self.code))
        with self.assertRaises(Changed):
            self.inv.request(other, session, dict(verb="out", value=args))
        self.assertNotIn("Regal A", str(self.inv.view(other)))
        self.assertFalse(list(self.inv.items(other)))
        self.assertEqual(self.row()["stock"], 4)

    def node(self, project, name, amount, need):
        row = twin.node(self.d, project, dict(name=name, value="3", unit="mm", area="Mechanik", reason="Test",
                                               stock=amount, need=need))
        with self.d.db:
            return twin.save(self.d.db, project, {name: row}, "Test", int(time.time()))

    async def test_import_only_once_and_live_project_shortages(self):
        p = self.p
        rev = self.node(p, "Schrauben", 8, 12)
        args = dict(model=rev, node="Schrauben", kind="supply", code="ABC", minimum=3, place="Fach")
        self.assertEqual(self.draft("view")["items"], [])
        ident = (await self.apply("import", **args))["id"]
        with self.assertRaises(ValueError):
            await self.apply("import", **args)
        await self.apply("out", id=ident, rev=1, amount=3, place="Fach")
        self.assertEqual(self.d.partner.state(p)["rows"][0]["stock"], 5)
        self.assertEqual(twin.read(self.d.db, p)[1]["Schrauben"]["stock"], 8)
        self.assertIn("7 Stück fehlen", twin.snapshot(self.d, p, twin.read(self.d.db, p)[1]))
        graph = model.graph(self.d, p)
        self.assertEqual(graph["parts"][0]["stock"], 5)
        plan = model.plan(graph, p, "Montage", mode="assembly")
        self.assertIn("inventory", plan["step_tools"][0])
        self.assertIn("es fehlen 7", str(self.d.life.summary(p)["advice"]))
        self.d.set_policy(p, 4, dict(dict.fromkeys(authority.TOOLS, 4), inventory=0))
        self.assertIsNone(model.graph(self.d, p)["parts"][0]["stock"])
        self.assertNotIn("es fehlen", str(self.d.life.summary(p)["advice"]))
        self.assertIn("nicht verfügbar", twin.snapshot(self.d, p, twin.read(self.d.db, p)[1]))

    async def test_existing_link_never_adds_project_balance(self):
        rev = self.node(self.p, "Schrauben", 450, 12)
        ident = await self.create()
        await self.apply("link", id=ident, rev=1, model=rev, node="Schrauben")
        self.assertEqual(self.row()["stock"], 8)
        self.assertEqual(self.d.partner.state(self.p)["rows"][0]["stock"], 8)
        await self.apply("unlink", model=rev, node="Schrauben")
        self.assertEqual(self.d.partner.state(self.p)["rows"][0]["stock"], 450)
        self.assertEqual(self.row()["stock"], 8)

    async def test_no_public_fallback_no_typed_post(self):
        await self.create()
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("not a public query"))):
            for prompt in ("Wie viele M3-Schrauben habe ich noch?", "Suche im Inventar nach M3X",
                           "Wo lagern die M3-Schrauben?"):
                response = await self.post("chat", prompt=prompt, mode="web")
                self.assertIn("Regal A", await response.text())
            response = await self.post("chat", prompt="Buche vier M3-Schrauben aus.")
            self.assertIn("Stimmpr", await response.text())
            self.assertEqual(self.row()["stock"], 8)
            self.cap(0)
            response = await self.post("chat", prompt="Inventar M3X")
            self.assertNotIn("Regal A", await response.text())
            self.assertEqual(self.s["history"], [])

    async def test_wipe_requires_fresh_owner_confirmation_and_removes_journal(self):
        ident = await self.create()
        async def token():
            result = await (await self.post("knowledge", action="wipe")).json()
            self.assertTrue(result["sensitive"])
            self.assertIn("M3X", result["label"])
            self.assertIn("1 eigenen Inventareintrag", result["label"])
            return result["token"]
        old = await token()
        await self.apply("in", id=ident, rev=1, amount=2, place="Regal A")
        self.assertEqual((await self.post("knowledge", action="confirm", token=old, code=self.code)).status, 409)
        self.assertEqual((await self.post("knowledge", action="confirm", token=await token())).status, 403)
        self.assertEqual((await self.post("knowledge", action="confirm", token=await token(), code=self.code)).status, 200)
        for table in ("items", "events", "grants", "links"):
            self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM inventory_"+table).fetchone()[0], 0)

    async def setup_voice(self, rights):
        await self.create()
        self.register(rights=rights)
        await self.arm()
        self.bypass_signal()
        self.h.selection.delay = .001

    async def say(self, i, text, device=False):
        self.text = text
        response = await self.speak(i, device=device)
        return (await response.json()).get("answer", "")

    async def test_spoken_part_numbers_stay_local_and_ambiguous_neighbours_need_a_choice(self):
        codes = ("BME280", "BME208", "BME680")
        rows = [await self.create(name="Sensor " + label, code=code, place="Fach " + label)
                for label, code in zip(("Rot", "Blau", "Gelb"), codes)]
        self.register(rights=["inventory", "context", "autoWeb", "research"])
        await self.arm()
        self.bypass_signal()
        self.h.selection.delay = .001
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))) as web:
            for n, (code, label) in enumerate(zip(codes, ("Rot", "Blau", "Gelb"))):
                for i, phrase in enumerate((f"Wie viele {code} sind noch auf Lager?", f"Haben wir {code} noch da?")):
                    spoken = await self.say(1 + 2*n + i, phrase)
                    self.assertIn("Welchen Artikel", spoken)
                    self.assertIn(code, spoken)
                    self.assertNotIn("Fach ", spoken)
                    typed = await self.post("chat", prompt=phrase, mode="web")
                    self.assertIn("Fach " + label, await typed.text())
            for i, phrase in enumerate(("Wie viele BME280 PIN sind noch auf Lager?",
                                        "Wie viele BME280 DE00TESTBANKTESTBANK sind noch auf Lager?")):
                self.text = phrase
                self.assertEqual((await self.speak(7+i)).status, 403)
            self.text = "Wie viele BME280 sind noch auf Lager?"
            self.h.last_words.clear()
            self.assertEqual((await self.speak(9, serial="abgelaufen")).status, 403)
            web.assert_not_awaited()
        self.assertFalse(self.h.dialog.bookings or self.up.requests or self.h.dialog.history)
        self.assertEqual([self.inv.get(self.p, item)["stock"] for item in rows], [8, 8, 8])

    async def test_part_lookup_cannot_fall_back_to_search_without_inventory_grant(self):
        await self.create(code="BME280")
        self.register(rights=["context", "autoWeb", "research"])
        await self.arm()
        self.bypass_signal()
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))) as web:
            for n, phrase in enumerate(("Wie viele BME280 sind noch auf Lager?", "Haben wir BME280 noch da?")):
                self.assertNotIn("Regal A", await self.say(n+1, phrase))
            web.assert_not_awaited()
        self.assertFalse(self.h.dialog.bookings or self.up.requests)
        self.assertEqual(self.row()["stock"], 8)

    async def test_single_spoken_part_requires_inventory_rights(self):
        await self.create(code="BME280")
        self.register(rights=["inventory", "context"])
        await self.arm()
        self.bypass_signal()
        phrase = "Wie viele BME280 sind noch auf Lager?"
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))) as web:
            self.assertIn("Regal A", await self.say(1, phrase))
            self.h.last_words.clear()
            self.cap(0)
            self.assertNotIn("Regal A", await self.say(2, phrase))
            self.assertNotIn("Regal A", await (await self.post("chat", prompt=phrase)).text())
            web.assert_not_awaited()
        self.assertFalse(self.h.dialog.bookings or self.up.requests)
        self.assertEqual([tuple(row) for row in self.d.db.execute("SELECT rev, stock FROM inventory_events")], [(1, 8)])

    async def test_read_only_and_no_grant_never_book_or_leak_into_model(self):
        with self.assertRaises(ValueError):
            profiles.details(dict(role="admin", name="Test", level=4, rights=["booking"]))
        with self.assertRaises(ValueError):
            profiles.details(dict(role="family", name="Test", level=3, rights=["inventory", "booking"]))
        await self.setup_voice(["inventory", "context", "autoWeb", "research"])
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))):
            self.assertIn("Regal A", await self.say(1, "Inventar M3X", device=True))
            self.assertIn("Freigabe", await self.say(2, "Buche vier M3-Schrauben aus"))
            self.assertFalse(self.h.dialog.bookings)
            self.assertFalse(self.h.dialog.history)
            self.assertEqual(self.row()["stock"], 8)

    async def test_typed_cancel_explains_the_voice_boundary(self):
        await self.setup_voice(["inventory", "booking"])
        await self.say(1, "Buche vier M3-Schrauben aus Regal A aus")
        self.assertTrue(self.h.dialog.bookings)
        for text in ("Buchung abbrechen", "Inventarbuchung abbrechen"):
            response = await self.post("chat", prompt=text)
            info = await response.text()
            self.assertIn("nicht abgebrochen", info)
            self.assertNotIn("bestätigen", info)
            self.assertTrue(self.h.dialog.bookings)
        await self.say(2, "Buchung abbrechen")
        self.assertFalse(self.h.dialog.bookings)
        self.assertEqual(self.row()["stock"], 8)

    async def test_challenge_bound_to_profile_input_expiry_and_revision(self):
        await self.create()
        rights = ["inventory", "booking"]
        self.register(rights=rights)
        self.h.vault.enroll(self.p, profiles.details(dict(name="Zwei", role="admin", level=4, rights=rights)), references(1))
        await self.arm()
        self.bypass_signal()
        self.h.selection.delay = .001
        for i, reason in enumerate(("wrong speaker", "device", "stale", "expired", "wrong words", "cancel", "revoke")):
            n = 2*i+1
            reply = await self.say(n, f"Buche {i+1} M3-Schrauben aus")
            self.assertIn("danach", reply)
            confirm = "Ich bestätige die Buchung " + reply.split("danach ")[1]
            if reason == "wrong speaker":
                self.proof = measure(1)
            if reason == "stale":
                await self.apply("in", id=self.row()["id"], rev=1, amount=1, place="Regal A")
            if reason == "expired":
                key, value = next(iter(self.h.dialog.bookings.items()))
                self.h.dialog.bookings[key] = (value[0], 0, *value[2:])
            if reason == "wrong words":
                confirm = "Ich bestätige die Buchung falsches Wort"
            if reason == "cancel":
                confirm = "Buchung abbrechen"
            if reason == "revoke":
                self.d.set_policy(self.p, 4, dict(dict.fromkeys(authority.TOOLS, 4), inventory=0))
            self.assertNotIn("Gebucht", await self.say(n+1, confirm, device=reason == "device"))
            self.proof = measure()
            if reason != "revoke":
                self.assertEqual(self.row()["stock"], 8 if i<2 else 9)
        self.cap(4)
        self.assertEqual(self.row()["stock"], 9)

    async def test_room_terminal_checks_workspace_and_second_clip(self):
        await self.create()
        self.register(rights=["inventory", "booking"])
        await self.arm("browser", "term/labor")
        self.bypass_signal()
        display = self.d.world.displays
        r = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")

        async def speak(i, text):
            self.text = text
            return (await display.speak(r, base64.b64encode(block(i)).decode(), output=False))["text"]

        with patch.object(display, "access", return_value=(None, {"room":"Labor"})):
            with self.assertRaises(ValueError):
                await speak(20, "Inventar M3X")
        with patch.object(display, "access", return_value=(view, None)):
            reply = await speak(21, "Buche drei M3-Schrauben ein")
            self.assertEqual(self.row()["stock"], 8)
            answer = await speak(22, "Ich bestätige die Buchung " + reply.split("danach ")[1])
            self.assertIn("Gebucht", answer)
            self.assertEqual(self.row()["stock"], 11)

    async def test_unprivileged_speaker_cannot_read_or_post(self):
        await self.setup_voice([])
        with patch("app.webreports.report", AsyncMock(side_effect=AssertionError("no web"))):
            self.assertNotIn("Regal A", await self.say(1, "Inventar M3X"))
            self.assertFalse(self.h.dialog.bookings)
            self.assertEqual(self.row()["stock"], 8)

    async def test_no_bare_yes_even_after_authorized_draft(self):
        await self.setup_voice(["inventory", "booking"])
        proposal = await self.say(1, "Buche fünf M3-Schrauben aus")
        self.assertIn("danach", proposal)
        self.assertIn("Keine Buchung", await self.say(2, "Ja"))
        self.assertFalse(self.h.dialog.bookings)
        await self.say(3, "Ich bestätige die Buchung " + proposal.split("danach ")[1])
        self.assertEqual(self.row()["stock"], 8)

    async def test_place_and_minimum_advice_use_live_balance_and_respect_revocation(self):
        ident = await self.create()
        await self.apply("out", id=ident, rev=1, amount=6, place="Regal A")
        await self.apply("edit", id=ident, rev=2, minimum=4, name="Schrauben", code="ABC")
        for text, expected in (("Was lagert in Regal A?", "Schrauben · 2 Stück"),
                               ("Was fehlt im Inventar?", "Schrauben · 2 Stück"),
                               ("Inventar ABC", "Regal A")):
            _, op, arg = stock.parse(text)
            self.assertIn(expected, stock.answer(self.inv, self.p, op, arg))
        self.assertIn("Schrauben", str(self.d.life.summary(self.p)["advice"]))
        self.d.set_policy(self.p, 4, dict(dict.fromkeys(authority.TOOLS, 4), inventory=0))
        self.assertNotIn("Schrauben", str(self.d.life.summary(self.p)["advice"]))
        with self.assertRaises(ValueError):
            stock.answer(self.inv, self.p, "low", "")

    async def test_camera_uses_personal_rights_and_does_not_read_video(self):
        await self.setup_voice(["inventory", "booking"])
        scope = SimpleNamespace(sid=self.sid, project=self.p)
        stream = SimpleNamespace(grant=SimpleNamespace(device="diele", scope=scope, cap=3),
                                 check=lambda flag: self.assertEqual(flag, "identify"),
                                 labels=lambda: self.fail("no video permission"))
        self.text = "Buche zwei M3-Schrauben aus"
        draft = await self.h.hear(self.sid, block(41), self.h.serial, stream)
        self.text = "Ich bestätige die Buchung " + draft.split("danach ")[1]
        answer = await self.h.hear(self.sid, block(42), self.h.serial, stream)
        self.assertIn("Gebucht", answer)
        self.assertEqual(self.row()["stock"], 6)

    async def test_owner_policy_cycle_invalidates_a_shared_voice_proposal(self):
        ident = await self.create()
        other = "Werkstatt"
        self.d.set_policy(other, 4, dict.fromkeys(authority.TOOLS, 4))
        await self.apply("grant", id=ident, rev=1, project=other, mode="book")
        args = dict(id=ident, rev=2, amount=3, place="Regal A")
        proof = self.inv.prepare(other, "out", args, voice=True)
        self.cap(0)
        self.cap(4)
        with self.assertRaises(ValueError):
            self.inv.post(other, "out", args, proof, voice=True)
        self.assertEqual(self.row()["stock"], 8)

    async def test_ledger_rolls_back_if_event_cannot_be_recorded(self):
        ident = await self.create()
        self.d.db.execute("""CREATE TEMP TRIGGER fail_event BEFORE INSERT ON inventory_events
                           BEGIN SELECT RAISE(ABORT, 'journal unavailable'); END;""")
        with self.assertRaisesRegex(Exception, "journal unavailable"):
            await self.apply("out", id=ident, rev=1, amount=3, place="Regal A")
        self.assertEqual(self.row()["stock"], 8)
        self.assertEqual(self.row()["rev"], 1)


@unittest.skipUnless(storage.cipher, "SQLCipher im Docker-Image")
class Recovery(unittest.TestCase):
    def test_restore_keeps_stock_and_ledger_without_reactivating_old_shares(self):
        import secrets
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from app import inventory
        from deploy import backup

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("keys", "state", "backups"):
                (root/name).mkdir()
            (root/"keys/login").write_text("test-login")
            env, key, path = root/"settings", root/"master", root/"state/memory.sqlite"
            key.write_text(secrets.token_hex(32))
            env.write_text("TEST=local")
            with closing(storage.connect(path, master=key, rows=True)) as db, db:
                db.executescript(inventory.SCHEMA)
                db.execute("""INSERT INTO inventory_items(id,project,rev,code,name,kind,unit,minimum,bins)
                              VALUES(1,'Lager',1,'M3','Testschrauben','supply','Stück',3,'{"Regal":8}')""")
                db.execute("INSERT INTO inventory_events VALUES(1,1,1,'Oberfläche','Eingang',8)")
                db.execute("INSERT INTO inventory_grants VALUES(1,'Bau','book')")
                db.execute("INSERT INTO inventory_links VALUES('Bau','Schraube',1)")
            with patch.multiple(backup, root=root, dest=root/"backups", settings=env), patch.object(storage, "MASTER", key):
                backup.snapshot()
                snap = next((root/"backups").iterdir())
                self.assertFalse(storage.plain(snap/"memory.sqlite"))
                self.assertNotIn(b"Testschrauben", (snap/"memory.sqlite").read_bytes())
                with closing(storage.connect(path, master=key)) as db, db:
                    db.execute("DELETE FROM inventory_grants")
                backup.restore(snap.name)
            with closing(storage.connect(path, master=key, rows=True)) as db:
                self.assertEqual(db.execute("SELECT stock FROM inventory_events").fetchone()[0], 8)
                self.assertEqual(db.execute("SELECT name FROM inventory_items").fetchone()[0], "Testschrauben")
                self.assertFalse(db.execute("SELECT * FROM inventory_grants").fetchall())
                self.assertEqual(db.execute("SELECT item FROM inventory_links").fetchone()[0], 1)
