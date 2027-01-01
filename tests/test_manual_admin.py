"""Equal local controls, synthetic accounts, no shared AI permissions or network."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import test_device_admin as personal
import test_location as location
import test_speakers as voices
import test_system_admin as system
from app import authority, manual


class ManualAccess(voices.Rig, unittest.IsolatedAsyncioTestCase):
    pin = personal.DeviceAdmin.pin
    api = personal.DeviceAdmin.api
    tab = personal.DeviceAdmin.tab
    change = personal.DeviceAdmin.change
    unlock = personal.DeviceAdmin.unlock
    end_devices = personal.DeviceAdmin.end_devices

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.s = self.front.sessions[self.sid]
        self.ident = self.register(rights=[])
        self.cap(0)
        self.assertEqual(await self.change(self.pin), 200)

    async def sign(self, pin):
        if pin:
            await self.unlock()
        else:
            await system.SystemAdmin.sign(self)

    async def request(self, **data):
        response = await self.api(**data)
        self.assertEqual(response.status, 200)
        return await response.json()

    async def test_real_logins_same_views_at_every_level_without_changing_permissions(self):
        for level in (*range(5), None):
            if level is None:
                self.d.set_policy(self.p, 4, dict.fromkeys(authority.TOOLS, 0))
            else:
                self.cap(level)
            policy = self.d.policy.view(self.p)
            for pin in (True, False):
                with self.subTest(level=level, personal=pin):
                    await self.sign(pin)
                    status = await (await self.api("status")).json()
                    self.assertTrue(status["dialogLearning"]["master"]["canManage"])
                    desk = await self.request()
                    self.assertEqual(desk["policy"], policy)
                    self.assertTrue(desk["deviceAdmin"]["system"])
                    self.assertEqual(desk["deviceAdmin"]["personal"], pin)
                    self.assertGreater(desk["deviceSetup"]["rightsSeconds"], 0)
                    self.assertEqual((await self.request(action="inventory", verb="view"))["level"], 4)
                    self.assertEqual((await self.request(action="inventory", verb="view", proof=""))["level"],
                                     min(self.d.policy.limit(self.p, k) for k in ("inventory", "memory")))
                    await self.end_devices()
                    self.assertFalse((await self.request())["deviceAdmin"]["active"])
                    self.assertEqual(self.d.policy.view(self.p), policy)
        self.assertFalse(self.h.sources or self.up.requests)

    async def test_admin_one_off_previews_do_not_enable_periodic_work(self):
        import time

        self.d.automation = True
        engine = self.d.initiative
        initial = engine.config(self.p)
        config = dict(initial[0], simulate=False, agenda=True, learn=False)
        request = dict(action="initiative", verb="test", config=config)
        report = dict(title="Farbauswahl", criteria=["Farbe"], cap=3, due=int(time.time()) + 3600)
        draft = dict(action="mission", verb="dry", value=report)
        for pin in (False, True):
            with self.subTest(pin=pin):
                await self.sign(pin)
                preview = await self.request(**request)
                self.assertEqual(preview["text"], "Test ohne Speicherung")
                result = await self.request(**draft)
                self.assertIn("keine Ausführung", result["text"])
                self.assertFalse(engine.allowed(self.p, config))
                trial = dict(config, simulate=True)
                self.assertFalse(engine.allowed(self.p, trial))
                with self.tab(), manual.controls(self.d, self.p, self.s):
                    self.assertTrue(engine.allowed(self.p, trial, manual=True))
                    self.assertFalse(engine.allowed(self.p, config, manual=True))
                    self.assertFalse(engine.allowed(self.p, trial))
                    self.assertFalse(engine.allowed(self.p, config))
                self.assertNotEqual((await self.api(action="initiative", verb="configure", value=config)).status, 200)
                self.assertNotEqual((await self.api(action="mission", verb="create", value=report)).status, 200)
                self.assertFalse(self.d.board.state(self.p)["orders"])
                self.assertEqual(engine.config(self.p), initial)
                self.assertFalse(engine.state(self.p)["history"])
                await self.end_devices()
                for case in (request, draft):
                    self.assertNotEqual((await self.api(**case, proof="")).status, 200)
        self.assertFalse(self.up.requests)
        self.assertEqual(self.d.policy.view(self.p)["level"], 0)

    async def test_direct_control_never_changes_policy_or_background_tasks(self):
        await self.unlock()
        policy = self.d.policy
        self.d.set_policy("Getrennt", 0, {})
        read = dict(action="inventory", verb="view")
        with self.tab():
            self.assertFalse(manual.active(policy, self.p))
            with manual.controls(self.d, self.p, self.s) as grant:
                self.assertTrue(manual.direct(self.s, grant, read))
                for action in (dict(action="operate", kind="morning"), dict(action="start"),
                               dict(action="operate", kind="delegate"), dict(action="timer"),
                               dict(action="world", verb="control"), dict(action="monitor"),
                               dict(action="operate", kind="unknown"), dict(read, auto=True),
                               dict(action="nodes", verb="rule"), dict(read, project="Getrennt")):
                    self.assertFalse(manual.direct(self.s, grant, action))
                for tool in authority.TOOLS:
                    self.assertEqual(policy.manual_limit(self.p, tool), 4)
                    self.assertEqual(policy.manual_limit(self.p, tool, 1), 1)
                    self.assertEqual(policy.limit(self.p, tool), 0)
                    self.assertEqual(policy.manual_limit("Getrennt", tool), 0)
                self.assertFalse(self.d.house.auto(self.p))
                self.assertFalse(self.d.ops.morning_allowed(self.p, False))

                async def worker():
                    return policy.manual_limit(self.p, "inventory")

                self.assertEqual(await asyncio.create_task(worker()), 0)
                await self.end_devices()
                self.assertFalse(manual.active(policy, self.p))
                self.assertEqual(policy.manual_limit(self.p, "inventory"), 0)
        self.assertFalse(self.h.sources or self.up.requests)

    async def draft(self, name):
        value = dict(name=name, code=name, kind="supply", unit="Stück", amount=8, place="Regal A", minimum=5)
        return await self.request(action="inventory", verb="create", value=value)

    async def test_confirm_reopen_and_revoke_for_each_identity(self):
        initial = self.d.policy.view(self.p)
        for pin in (True, False):
            await self.sign(pin)
            name = "M3X" if pin else "M4X"
            draft = await self.draft(name)
            self.assertTrue(draft["sensitive"])
            self.assertIn((await self.api(action="confirm", token=draft["token"], code="wrong")).status, (403, 422))
            new = await self.draft(name)
            self.assertIn((await self.api(action="confirm", token=new["token"], code=self.code, proof="")).status,
                          (403, 422))
            pending = await self.draft(name)
            await self.end_devices()
            await self.sign(pin)
            self.assertIn((await self.api(action="confirm", token=pending["token"], code=self.code)).status, (403, 422))
            draft = await self.draft(name)
            await self.request(action="confirm", token=draft["token"], code=self.code)
            await self.end_devices()
            self.assertEqual(await self.request(action="inventory", verb="view"), dict(level=0))
            await self.sign(not pin)
            rows = (await self.request(action="inventory", verb="view"))["items"]
            row, = [r for r in rows if r["code"] == name]
            self.assertEqual(row["stock"], 8)
            await self.end_devices()
            self.assertEqual(self.d.policy.view(self.p), initial)

    async def test_manual_workspace_survives_poll_but_not_revocation(self):
        from test_jarvis70 import GOAL

        world = self.d.world
        world.enabled = True
        for pin in (True, False):
            await self.sign(pin)
            draft = await self.request(action="world", verb="session", value=GOAL)
            await self.request(action="confirm", token=draft["token"], code=self.code)
            saved = world.active[self.p]
            self.assertTrue(world.retained(self.p, saved))
            self.assertIsNone(world.scene(self.p))
            self.assertTrue((await self.request(action="world", verb="pulse"))["active"])
            self.assertFalse((await self.request(action="world", verb="view", proof=""))["level"])
            await self.end_devices()
            self.assertFalse(world.retained(self.p, saved))
            self.assertFalse(self.d.life.follow)

    async def test_manual_site_refresh_stays_scoped_and_offline_until_requested(self):
        service = self.d.locations
        service.pull = AsyncMock(side_effect=location.Sites.responses)
        # Drive the queue explicitly, so the first refresh is revoked before
        # any provider starts, regardless of the scheduler's wake-up time.
        with patch.object(service.wake, "set"), patch.object(self.front, "research_enabled", True):
            for pin in (True, False):
                await self.sign(pin)
                slot = "home" if pin else "term/labor"
                async def site(verb, **data):
                    return await self.request(action="location", slot=slot, verb=verb, **data)
                view = await site("read")
                self.assertEqual(view["defaults"]["mode"], "local")
                self.assertFalse(view["defaultPoint"])
                await site("save", version="", code=self.code, config=dict(location.HOME, mode="manual", alerts=[]))
                version, epoch, cfg = service.get(self.p, slot)
                self.assertFalse(service.active(self.p, epoch, cfg))
                await service.tick()
                service.pull.assert_not_called()
                await site("refresh", version=version)
                self.assertIn((self.p, slot), service.requests)
                await self.end_devices()
                await service.tick()
                service.pull.assert_not_called()
                await self.sign(pin)
                await site("refresh", version=version)
                await service.tick()
                service.pull.assert_awaited()
                service.pull.reset_mock()
                await service.tick()
                service.pull.assert_not_called()
                await self.end_devices()
        self.assertFalse(self.up.requests)

    async def test_confirmation_only_for_own_active_profile_and_regular_login_unchanged(self):
        from app.speakers import profiles
        other = self.h.vault.enroll(self.p, profiles.details(dict(voices.fields(), name="Probe B", rights=[])),
                                    voices.references(1))
        peer = next(v for v in self.h.vault.profiles(self.p) if v.ident == other)
        alternate = "75948026"
        self.assertEqual((await self.control("personalCode", id=other, pin=alternate, confirm=True,
                          revision=self.h.codes.offer(self.p, peer)["revision"], devices=True)).status, 200)
        await self.unlock()
        state = self.d.policy.view(self.p)
        until = self.s["deviceAdmin"].setup[2]
        async def edit(code, proof=None):
            return await self.api("speakers", action="update", proof=proof, id=other,
                                  **dict(voices.fields("guest"), name="Probe B", rights=[]), code=code)
        self.assertEqual((await edit(alternate)).status, 403)
        self.assertEqual((await edit(self.pin, proof="")).status, 403)
        self.assertEqual((await edit(self.pin[:4]+" "+self.pin[4:])).status, 200)
        changed = next(v for v in self.h.vault.profiles(self.p) if v.ident == other)
        self.assertEqual(changed.role, "guest")
        self.assertEqual(self.s["deviceAdmin"].setup[2], until)
        self.assertEqual(state, self.d.policy.view(self.p))
        self.assertNotEqual((await self.post("login", code=self.pin)).status, 200)
        await self.end_devices()
        self.assertEqual((await edit(self.pin)).status, 403)

    async def test_personal_confirmation_shares_attempt_limit_and_b1_still_works(self):
        await self.unlock()
        async def toggle(code):
            st = await self.request(action="dialogLearning", verb="status")
            return await self.api(action="dialogLearning", verb="systemStop" if st.get("system") else "systemStart",
                                  code=code, revision=st["master"]["revision"], confirm=True)
        started = await toggle(self.pin)
        self.assertEqual(started.status, 200)
        self.assertTrue((await started.json()).get("system"))
        for _ in range(5):
            self.assertEqual((await toggle("98324170")).status, 403)
        with patch.object(self.h.codes, "derive", new_callable=AsyncMock) as derive:
            self.assertEqual((await toggle(self.pin)).status, 403)
            derive.assert_not_awaited()
        self.assertEqual(len(self.h.codes.failures), 5)
        stopped = await toggle(self.code)
        self.assertEqual(stopped.status, 200)
        self.assertFalse((await stopped.json()).get("system"))
        self.assertEqual(self.d.policy.view(self.p)["level"], 0)

    async def test_confirmation_expires_on_lock_during_derivation_and_cannot_be_reused(self):
        from app import device_admin
        await self.unlock()
        with self.tab():
            fields = dict(code=self.pin)
            await device_admin.confirm_pin(self.d, self.p, self.s, fields)
            with self.assertRaises(ValueError):
                authority.credentials(self.front, str(fields["code"]))
            authority.credentials(self.front, fields["code"])
            with self.assertRaises(ValueError):
                authority.credentials(self.front, fields["code"])
        self.assertFalse(self.h.codes.failures)
        proposal = await self.draft("P8")
        derive = self.h.codes.derive

        async def withdraw(*a):
            outcome = await derive(*a)
            device_admin.end(self.s)
            return outcome

        with patch.object(self.h.codes, "derive", side_effect=withdraw):
            confirmation = await self.api(action="confirm", token=proposal["token"], code=self.pin)
        self.assertEqual(confirmation.status, 403)
        self.assertNotIn("deviceAdmin", self.s)
        await self.unlock()
        self.assertFalse((await self.request(action="inventory", verb="view"))["items"])

    async def test_enrollment_requires_consent_and_same_operator_not_speech_permission(self):
        await self.unlock()
        def create(consent):
            return self.api("speakers", action="begin", code=self.pin, consent=consent,
                            **dict(voices.fields("guest"), name="Neues Profil", rights=[]))
        self.assertEqual((await create(False)).status, 403)
        reply = await create(True)
        self.assertEqual(reply.status, 200)
        token = (await reply.json())["token"]
        self.assertTrue(self.h.current(self.sid, self.p, token))
        with self.tab():
            self.assertTrue(self.d.device_admin(self.p, self.s))
        self.assertEqual(self.d.policy.limit(self.p, "speakers"), 0)
        self.assertFalse(self.h.sources)
        await self.end_devices()
        with self.assertRaises(ValueError):
            self.h.current(self.sid, self.p, token)
        self.assertEqual((await self.api("speakers", action="save", code=self.pin, token=token)).status, 403)
        self.assertEqual(len(list(self.h.vault.profiles(self.p))), 1)

    async def test_manual_knowledge_preview_is_scoped_and_leaves_auto_learning_off(self):
        for pin in (True, False):
            await self.sign(pin)
            async def edit(**data):
                return await self.api("knowledge", **data)
            draft = dict(action="add", kind="fact", body="Das Testregal ist blau.")
            self.assertEqual((await edit(**draft, proof="")).status, 403)
            stale = await (await edit(**draft)).json()
            await self.end_devices()
            await self.sign(pin)
            self.assertEqual((await edit(action="confirm", token=stale["token"])).status, 409)
            preview = await (await edit(**draft)).json()
            self.assertEqual((await edit(action="confirm", token=preview["token"])).status, 200)
            row, = self.d.db.execute("SELECT id FROM items WHERE project=? AND kind='fact'", (self.p,))
            self.assertEqual(self.d.db.execute("SELECT can_learn(?)", (self.p,)).fetchone()[0], 0)
            preview = await (await edit(action="forget", id=row[0])).json()
            self.assertEqual((await edit(action="confirm", token=preview["token"])).status, 200)
            self.assertFalse(self.d.db.execute("SELECT 1 FROM items WHERE id=?", (row[0],)).fetchone())
            await self.end_devices()

    def files(self):
        from pathlib import Path
        root = Path(self.temp.name) / "documents"
        self.d.files.root = root
        folder = root / self.p
        folder.mkdir(parents=True)
        return folder

    def worksheet(self):
        self.files()
        self.d.shelf.enable(self.p)
        name = "Probe.xlsx"
        sha = self.d.files._commit(self.p, name, b"Test", None)
        self.d.shelf.add(self.p, name, "synthetic", sha, [
            ("Blatt Daten · Zeile 1", "B1=10"), ("Blatt Daten · Zeile 2", "B2=15"),
        ])
        return dict(action="mission", verb="begin", value=dict(path=name, sheet="Daten"))

    async def test_manual_table_template_at_zero_is_not_an_order(self):
        begin = self.worksheet()
        show = dict(action="mission", verb="show", value=dict(instruction="Summe B1:B2", expected="25"))
        policy = self.d.policy.view(self.p)
        for pin in (True, False):
            with self.subTest(personal=pin):
                await self.sign(pin)
                self.assertEqual((await self.api(**begin, proof="")).status, 422)
                self.assertEqual(len((await self.request(**begin))["cells"]), 2)
                self.assertIn("25", (await self.request(**show))["text"])
                name = "Probe " + ("A" if pin else "B")
                preview = await self.request(action="mission", verb="learn", value=dict(name=name))
                self.assertTrue(preview["sensitive"])
                self.assertNotIn(name, [row["name"] for row in self.d.board.state(self.p)["lessons"]])
                await self.request(action="confirm", token=preview["token"], code=self.pin if pin else self.code)
                state = self.d.board.state(self.p)
                self.assertIn(name, [row["name"] for row in state["lessons"]])
                self.assertFalse(state["orders"])
                self.assertNotIn("demo55", self.s)
                self.assertEqual(self.d.policy.view(self.p), policy)
                self.assertEqual(self.d.db.execute("SELECT can_learn(?),can_index(?)", (self.p, self.p)).fetchone()[:], (0, 0))
                await self.end_devices()
        self.assertFalse(self.up.requests)

    async def test_table_preview_expires_with_operator_even_with_regular_permissions(self):
        begin = self.worksheet()
        self.cap(4)
        await self.sign(True)
        await self.request(**begin)
        show = dict(action="mission", verb="show", value=dict(instruction="Summe B1:B2", expected="25"))
        for step in (show, begin, dict(action="mission", verb="end")):
            self.assertEqual((await self.api(**step, proof="")).status, 422)
        self.assertIn("25", (await self.request(**show))["text"])
        preview = await self.request(action="mission", verb="learn", value=dict(name="Alt"))
        await self.end_devices()
        self.assertNotIn("demo55", self.s)
        self.assertNotIn("deskPending", self.s)
        await self.sign(True)
        self.assertEqual((await self.api(**show)).status, 422)
        self.assertIn((await self.api(action="confirm", token=preview["token"], code=self.pin)).status, (403, 422))
        self.assertFalse(self.d.board.state(self.p)["lessons"])
        await self.request(**begin)
        await self.request(action="mission", verb="end")
        self.assertNotIn("demo55", self.s)
        await self.end_devices()
        await self.request(**begin, proof="")
        self.assertIn("25", (await self.request(**show, proof=""))["text"])

    async def test_table_after_pin_timeout_allows_fresh_regular_start(self):
        begin = self.worksheet()
        self.cap(2)
        await self.sign(True)
        await self.request(**begin)
        show = dict(action="mission", verb="show", value=dict(instruction="Summe B1:B2", expected="25"))
        await self.request(**show)
        # Another tab may not replace an active attempt. Once the PIN times out
        # the same operator can start again with just the regular project level.
        self.assertEqual((await self.api(**begin, proof="")).status, 422)
        with patch("app.device_admin.time") as clock:
            clock.monotonic.return_value = self.s["deviceAdmin"].setup[2]
            stale = await self.api(**show, proof="")
            self.assertEqual(stale.status, 422)
            self.assertEqual((await stale.json())["error"]["reason"], "lessonEnded")
            self.assertEqual(len((await self.request(**begin, proof=""))["cells"]), 2)
            self.assertFalse(self.s["demo55"]["steps"])
            self.assertIn("25", (await self.request(**show, proof=""))["text"])
            await self.request(action="mission", verb="end", proof="")
        self.assertNotIn("demo55", self.s)
        self.assertFalse(self.d.board.state(self.p)["lessons"])

    async def test_table_after_personal_revocation_accepts_only_a_new_attempt(self):
        begin = self.worksheet()
        self.cap(2)
        await self.sign(True)
        await self.request(**begin)
        show = dict(action="mission", verb="show", value=dict(instruction="Summe B1:B2", expected="25"))
        await self.request(**show)
        self.assertEqual(await self.change(""), 200)
        stale = await self.api(**show, proof="")
        self.assertEqual(stale.status, 422)
        self.assertEqual((await stale.json())["error"]["reason"], "lessonEnded")
        self.assertEqual(len((await self.request(**begin, proof=""))["cells"]), 2)
        self.assertFalse(self.s["demo55"]["steps"])
        self.assertIn("25", (await self.request(**show, proof=""))["text"])
        await self.request(action="mission", verb="end", proof="")
        self.assertFalse(self.d.board.state(self.p)["lessons"])

    async def test_table_pin_timeout_during_sheet_read_discards_unfinished_changes(self):
        import time

        begin = self.worksheet()
        self.cap(4)
        show = dict(action="mission", verb="show", value=dict(instruction="Summe B1:B2", expected="25"))
        read = self.d.files.read
        for phase in ("begin", "show", "confirm"):
            with self.subTest(phase=phase):
                await self.sign(True)
                task = begin
                if phase != "begin":
                    await self.request(**begin)
                    task = show
                if phase == "confirm":
                    await self.request(**show)
                    pre = await self.request(action="mission", verb="learn", value=dict(name="Probe"))
                    task = dict(action="confirm", token=pre["token"], code=self.pin)
                deadline = self.s["deviceAdmin"].setup[2]
                with patch("app.device_admin.time", wraps=time) as clock:
                    def expire(*args):
                        source = read(*args)
                        clock.monotonic.return_value = deadline
                        return source

                    with patch.object(self.d.files, "read", side_effect=expire) as check:
                        reply = await self.api(**task)
                    check.assert_called_once()
                    self.assertEqual(reply.status, 422)
                    self.assertFalse(self.d.board.state(self.p)["lessons"])
                    self.assertNotIn("demo55", list(self.s))
                await self.end_devices()

    async def test_table_requires_learning_and_local_unstopped_project(self):
        begin = self.worksheet()
        await self.sign(False)
        with patch.object(self.front.mind, "learn", False):
            self.assertEqual((await self.api(**begin)).status, 422)
        with patch.dict(self.s, private=True):
            self.assertEqual((await self.api(**begin)).status, 403)
        with patch.object(self.d.policy, "stopped", True):
            self.assertNotEqual((await self.api(**begin)).status, 200)
        self.assertNotIn("demo55", self.s)
        self.assertFalse(self.d.board.state(self.p)["lessons"])

    async def test_manual_scan_is_not_background_permission_and_discards_late_results(self):
        from app import shelf
        folder = self.files()
        self.d.shelf.enable(self.p)
        parse = AsyncMock(return_value={"parts": [("Test", "Eigene Testnotiz")]})
        with patch.object(shelf, "application", parse):
            for pin in (True, False):
                path = "A.txt" if pin else "B.txt"
                (folder / path).write_text("Eigene Testnotiz")
                self.assertEqual(await self.d.shelf.scan(self.p), [])
                await self.sign(pin)
                result = await self.request(action="scan")
                self.assertEqual(result["changes"], [path])
                self.assertEqual(self.d.db.execute("SELECT can_index(?)", (self.p,)).fetchone()[0], 0)
                self.assertTrue(self.d.db.execute("SELECT 1 FROM docs WHERE project=? AND name=?",
                                                  (self.p, path)).fetchone())
                await self.end_devices()
            self.assertEqual(parse.await_count, 2)
        await self.unlock()
        (folder / "C.txt").write_text("Test")
        async def late(*args):
            await self.end_devices()
            return dict(parts=[("Test", "Späte Antwort")])
        with patch.object(shelf, "application", late):
            self.assertIn((await self.api(action="scan")).status, (403, 422))
        self.assertFalse(self.d.db.execute("SELECT 1 FROM docs WHERE name='C.txt'").fetchone())

    async def test_local_design_with_recheck_before_test_results_and_program_changes(self):
        from app import programs
        self.d.python = True
        make = dict(action="design", name="Testfunktion", goal="Bitte Großschreibung verwenden")
        design = AsyncMock(return_value=["upper"])
        with patch.object(self.d.plan, "design", design), patch.object(programs, "run", side_effect=programs.reference):
            for pin in (True, False):
                await self.sign(pin)
                await self.request(**make)
                row, = self.d.db.execute("SELECT id FROM programs")
                for action in ("activate", "pauseProgram", "deleteProgram"):
                    preview = await self.request(action=action, id=row[0])
                    await self.request(action="confirm", token=preview["token"], code=self.pin if pin else self.code)
                self.assertFalse(self.d.db.execute("SELECT 1 FROM programs").fetchone())
                await self.end_devices()
            design.assert_not_awaited()
        await self.unlock()

        async def lock_while_testing(spec, sample):
            from app import device_admin
            device_admin.end(self.s)
            return programs.reference(spec, sample)

        with patch.object(programs, "run", side_effect=lock_while_testing):
            self.assertIn((await self.api(**make)).status, (403, 422))
        self.assertEqual(self.d.db.execute("SELECT tests FROM programs").fetchone()[0], 0)
        self.cap(2)
        await self.unlock()
        with patch.object(self.d.plan, "design", design), patch.object(programs, "run", side_effect=programs.reference):
            await self.request(**make)
        design.assert_awaited_once()

    async def test_local_planning_and_focus_release_without_model_or_other_auto_grants(self):
        from app import personal as pe
        from test_phase12 import t
        self.files()

        async def read(kind, **fields):
            return await self.request(action="operate", kind=kind, **fields)

        async def save(result):
            await self.request(action="confirm", token=result["token"])

        model = AsyncMock()
        with patch.object(self.d.plan, "model", model), patch("time.time", return_value=t(23, 7, 30)):
            for pin in (True, False):
                await self.sign(pin)
                result = await read("suggest", goal="Sortiere nach Monat", model=False)
                self.assertEqual(result["steps"][0]["by"], "month")
                for item in (dict(kind="suggest", goal="Sortiere nach Monat", model=True),
                             dict(kind="dayPlan", ai=True)):
                    self.assertIn((await self.api(action="operate", **item)).status, (403, 422))
                await save(await read("card", item=dict(kind="task", title="Prototyp", minutes=60)))
                task, = [r for r in pe.items(self.d.db, self.p) if r["kind"] == "task" and not r["done"]]
                plan = await read("dayPlan", ai=False)
                await save(await read("reserve", indices=[0], snapshot=plan["snapshot"]))
                event, = [r for r in pe.items(self.d.db, self.p) if r["kind"] == "event" and not r["done"]]
                preview = await read("card", id=task["id"], rev=task["rev"], item=dict(task, done=True),
                                     releaseFocus=[dict(id=event["id"], rev=event["rev"])])
                self.assertIn("Freigeben und abschließen", preview["preview"])
                await save(preview)
                self.assertTrue(all(c["done"] for c in pe.items(self.d.db, self.p)))
                self.assertFalse(self.d.ops.morning_allowed(self.p, False))
                await self.end_devices()
        model.assert_not_awaited()

    async def test_diagnose_runs_in_confirmed_request_and_temporary_terminal_requires_own_access(self):
        import test_wled as light
        world = self.d.world
        world.enabled = world.displays.enabled = True
        self.d.house.enabled = self.d.wled.enabled = True
        sim = light.Controller()
        self.d.wled.call = AsyncMock(side_effect=sim.call)
        self.enterContext(patch.object(light.gateway, "exchange", sim.exchange))
        await self.unlock()
        with self.tab():
            preview = await personal.DeviceAdmin.desk(self, "wled", "pair", **light.PAIR, cap=3, maximum=35)
            await personal.DeviceAdmin.confirm(self, preview)
        await self.end_devices()
        inspect = AsyncMock(return_value=dict(busy=False))
        with patch.object(self.d.wled, "inspect", inspect):
            for pin in (True, False):
                await self.sign(pin)
                await self.request(action="house", verb="diagnose", value={})
                self.assertTrue(self.d.house.checks)
                self.assertFalse(self.d.house.auto(self.p))
                temporary = dict(name="anzeige", room="Labor", minutes=10,
                                 talk=False, camera=False, fixed=False)
                rejected = await self.api(action="world", verb="pair", value=temporary)
                self.assertIn(rejected.status, (403, 422))
                self.assertFalse(world.displays.waiting)
                await self.end_devices()
        self.assertEqual(inspect.await_count, 2)

    async def test_confirmation_must_still_be_current_when_new_pin_is_ready(self):
        from app import device_admin
        await self.unlock()
        person, = self.h.vault.profiles(self.p)
        revision = self.h.codes.offer(self.p, person)["revision"]
        derive = self.h.codes.derive
        count = 0

        async def change_while_deriving(*args):
            nonlocal count
            outcome = await derive(*args)
            count += 1
            if count == 2:
                device_admin.end(self.s)
            return outcome

        with patch.object(self.h.codes, "derive", side_effect=change_while_deriving):
            response = await self.api("speakers", action="personalCode", code=self.pin, id=self.ident,
                                      pin="75948026", confirm=True, revision=revision, devices=True)
        self.assertEqual(count, 2)
        self.assertEqual(response.status, 403)
        self.assertEqual(self.h.codes.offer(self.p, person)["revision"], revision)
        await self.unlock()

    async def test_pin_must_still_be_current_when_voice_worker_is_ready(self):
        from app import device_admin
        from app.speakers import profiles
        self.cap(4)
        await self.unlock()

        async def leave_before_activation(*args):
            device_admin.end(self.s)
            return {"model": profiles.MODEL}

        with patch.object(self.h, "worker", side_effect=leave_before_activation) as worker:
            response = await self.api("speakers", action="arm", code=self.pin, channels=["browser"])
        worker.assert_awaited_once()
        self.assertEqual(response.status, 403)
        self.assertFalse(self.h.sources)

    async def test_profile_enrollment_preserves_other_project_browser_choice(self):
        from app.speakers import inputs, profiles
        db = self.h.vault.db
        with db:
            inputs.save(db, "Andere", ["browser"])
            db.execute("INSERT INTO voice_browser VALUES(1,?,?,?)", ("Andere", 18, profiles.MODEL))
        await self.unlock()
        response = await self.api("speakers", action="begin", code=self.pin, consent=True,
                                  **dict(voices.fields("guest"), name="Probe B", rights=[]))
        self.assertEqual(response.status, 200)
        self.assertEqual(inputs.browser_choice(db, "Andere"), (18, profiles.MODEL, True))
        self.assertFalse(self.h.sources)

    async def test_confirmation_receipt_for_deliberate_self_reset(self):
        self.d.partner.enabled = True
        await self.unlock()
        proposal = await self.request(action="partner", verb="remember", value=dict(
            person="", kind="Präferenz", topic="Maße", value="Länge in cm",
            reason="Werkbank", days=8, context=True,
        ))
        receipt = await self.request(action="confirm", token=proposal["token"], code=self.pin)
        self.assertEqual(set(receipt), {"text"})
        self.assertIn("Bestätigt", receipt["text"])
        self.assertNotIn("deviceAdmin", self.s)
        self.assertEqual(self.d.db.execute(
            "SELECT count(*) FROM partner_notes WHERE project=?", (self.p,)).fetchone()[0], 1)
        self.assertEqual(self.d.policy.view(self.p)["level"], 0)

    async def test_stop_learning_at_zero_cannot_start_new_automatic_actions(self):
        h = self.d.house
        h.enabled = True
        with h.db:
            h.put(self.p, "config", "learn", True)
        await self.unlock()
        proposal = await self.request(action="house", verb="learning", value={"enabled": False})
        await self.request(action="confirm", token=proposal["token"], code=self.pin)
        self.assertIs(h.items(self.p, "config")["learn"], False)
        response = await self.api(action="house", verb="learning", value={"enabled": True})
        self.assertEqual(response.status, 422)
        self.assertIs(h.items(self.p, "config")["learn"], False)

    async def test_cannot_inherit_regular_rights_after_admin_ends_while_waiting(self):
        from app import device_admin
        self.cap(4)
        await self.unlock()
        with self.tab(), manual.controls(self.d, self.p, self.s):
            device_admin.end(self.s)
            self.assertEqual(self.d.policy.manual_limit(self.p, "inventory"), 0)
            with self.assertRaises(authority.Denied):
                self.d.policy.manual_require(self.p, "inventory")
            self.assertEqual(self.d.policy.limit(self.p, "inventory"), 4)
        self.assertEqual(self.d.policy.manual_limit(self.p, "inventory"), 4)

    async def test_expired_admin_during_model_status_cannot_save_or_restart(self):
        from app import device_admin, model_control
        self.cap(4)
        report = self.model.manager.report()
        async def revoked(front):
            device_admin.end(self.s)
            return report
        with patch.object(self.d, "automation", True):
            for action in ("modelPolicy", "modelRetest"):
                for personal_pin in (True, False):
                    with self.subTest(action=action, personal_pin=personal_pin):
                        await self.sign(personal_pin)
                        args = dict(config=self.model.manager.signature[:12], version=0)
                        if action == "modelPolicy":
                            args.update(level=3, dialog="auto", voice="auto")
                        draft = await self.request(action=action, **args)
                        with patch.object(model_control.model_status, "query", side_effect=revoked) as query, \
                                patch.object(model_control.model_status, "restart") as reset:
                            response = await self.api(action="confirm", token=draft["token"],
                                                      code=self.pin if personal_pin else self.code)
                            query.assert_awaited_once()
                            self.assertIn(response.status, (403, 422))
                            self.assertEqual(model_control.settings(self.d, self.p)["version"], 0)
                            reset.assert_not_called()

    async def test_expired_admin_during_replay_preserves_current_lesson(self):
        from app import device_admin, studio
        self.cap(4)
        world = self.d.world
        world.enabled = True
        await self.unlock()

        async def op(verb, **value):
            return await self.request(action="world", verb=verb, value=value)

        with patch("app.world.shelf.application", studio.process):
            for cards in (["drawing", "parts", "record"], ["next", "parts"]):
                trial = await op("trial", name="Montage", description="", cards=cards)
                proposal = await op("teach", trial=trial["trial"])
                await self.request(action="confirm", token=proposal["token"], code=self.pin)
            current, earlier = world.lessons(self.p)
            self.assertTrue(current["active"])
            self.assertFalse(earlier["active"])
            proposal = await op("restore", id=earlier["id"])
            original = world.test
            async def revoke(cards):
                value = await original(cards)
                device_admin.end(self.s)
                return value
            with patch.object(world, "test", side_effect=revoke) as run:
                result = await self.api(action="confirm", token=proposal["token"], code=self.pin)
                run.assert_awaited_once()
            self.assertIn(result.status, (403, 422))
            self.assertEqual(list(world.lessons(self.p)), [current, earlier])

    async def test_administration_does_not_offer_delegated_actions_without_permission(self):
        d = self.d
        d.partner.enabled = d.automation = d.world.enabled = True
        d.shelf.enable(self.p)
        d.shelf.add(self.p, "Test.txt", "local", "stand-1", [("1", "Beispiel")])
        limits = {k: 4 for k in authority.TOOLS}
        for tool in ("rules", "files", "terminals", "world", "partner", "memory", None):
            with self.subTest(tool=tool):
                self.d.set_policy(self.p, 4, (limits | {tool: 0}) if tool else limits)
                await self.sign(False)
                data = await self.request(action="assistance", verb="view")
                self.assertEqual(data["level"], 4)
                self.assertEqual(len(data["docs"]), 1)
                self.assertEqual(data["canWatch"], tool in (None, "terminals", "world"))
                self.assertEqual(data["canNotify"], tool in (None, "files"))
                watch = await self.api(action="assistance", verb="watch", value=dict(document=data["docs"][0]["id"]))
                self.assertEqual(watch.status == 200, data["canWatch"])
                await self.end_devices()
        d.automation = False
        await self.sign(True)
        data = await self.request(action="assistance", verb="view")
        self.assertEqual(data["level"], 4)
        self.assertFalse(data["canWatch"] or data["canNotify"])

    async def test_profile_list_matches_project_after_waiting_for_inventory(self):
        self.cap(4)
        await self.sign(False)
        self.front.rooms.enabled = True
        self.assertIsNone(self.h.project)
        view = dict(action="list")

        async def edit_other_project(*args):
            self.h.lock(project="Nebenraum", keep_browser=True)
            return []

        with patch("app.cameras.hub.request", side_effect=edit_other_project) as other:
            before = await self.api("speakers", **view)
            other.assert_awaited_once()
            self.assertEqual(before.status, 200)
            self.assertEqual((await before.json())["profiles"][0]["level"], 4)

        async def edit_current_project(*args):
            change = await self.api("speakers", action="update", id=self.ident, code=self.code,
                                    **dict(voices.fields("guest"), level=0, rights=[]))
            self.assertEqual(change.status, 200)
            return []

        with patch("app.cameras.hub.request", side_effect=edit_current_project) as same:
            stale = await self.api("speakers", **view)
            same.assert_awaited_once()
            self.assertEqual(stale.status, 403)
        with patch("app.cameras.hub.request", return_value=[]):
            current = await self.api("speakers", **view)
            self.assertEqual(current.status, 200)
            self.assertEqual((await current.json())["profiles"][0]["level"], 0)

    async def check_profile_while_waiting(self, action):
        from app.speakers import profiles
        self.cap(4)
        self.d.automation = True
        self.h.stations.device = "synthetic"
        await self.sign(False)
        self.assertIsNone(self.h.project)
        if action == "stations":
            data = dict(consent=True, resume=True, sources={"device": 3})
        else:
            data = dict(channels=["browser"])
            if action == "remember":
                data.update(consent=True)

        async def edit_profile(*args):
            change = await self.api("speakers", action="update", id=self.ident, code=self.code,
                                    **dict(voices.fields("guest"), level=0, rights=[]))
            self.assertEqual(change.status, 200)
            return {"model": profiles.MODEL}

        with patch.object(self.h, "worker", side_effect=edit_profile) as worker:
            response = await self.api("speakers", action=action, code=self.code, **data)
        worker.assert_awaited_once()
        subject, = self.h.vault.profiles(self.p)
        self.assertEqual(subject.level, 0)
        self.assertEqual(response.status, 403)
        self.assertFalse(self.h.sources or self.h.stations.config)
        for table in ("voice_browser", "station"):
            self.assertFalse(self.h.vault.db.execute("SELECT 1 FROM " + table).fetchall())

    async def test_changed_selection_during_browser_choice(self):
        await self.check_profile_while_waiting("remember")

    async def test_changed_selection_during_voice_activation(self):
        await self.check_profile_while_waiting("arm")

    async def test_changed_selection_during_station_consent(self):
        await self.check_profile_while_waiting("stations")

    async def test_admin_can_copy_cad_at_zero_without_overwriting_source_or_enabling_tools(self):
        import json
        folder = self.files()
        self.d.writes = self.d.partner.enabled = True
        (folder / "Ergebnisse").mkdir()
        assembly = dict(parts=[dict(name="Lager", shape="box", size=[42, 16, 5])])
        body = json.dumps(assembly).encode()
        before = self.d.policy.view(self.p)
        for pin in (True, False):
            name = "Lager-A.json" if pin else "Lager-B.json"
            path = "Ergebnisse/" + name
            (folder / path).write_bytes(body)
            await self.sign(pin)
            draft = dict(action="partner", verb="copyCad", value={"path": path})
            self.assertIn((await self.api(proof="", **draft)).status, (403, 422))
            preview = await self.request(**draft)
            self.assertFalse((folder / name).exists())
            result = await self.request(action="confirm", token=preview["token"],
                                        code=self.pin if pin else self.code)
            self.assertEqual(result["path"], name)
            self.assertEqual((folder / path).read_bytes(), body)
            self.assertEqual(json.loads((folder / name).read_bytes())["parts"][0]["name"], "Lager")
            await self.end_devices()
        self.assertEqual(self.d.policy.view(self.p), before)

    def other_station(self):
        import json
        from app.speakers import profiles, stations
        later = "Nebenraum"
        self.d.set_policy(later, 4, dict.fromkeys(authority.TOOLS, 4))
        self.d.automation = True
        self.h.vault.enroll(later, profiles.details(dict(voices.fields(), name="Probe B")),
                            voices.references(2))
        self.h.stations.device = "synthetic"
        cfg = dict(project=later, epoch=self.d.policy.view(later)["epoch"], sources={"device": 3},
                   resume=True, binding="", audio="synthetic", model=profiles.MODEL)
        with self.h.vault.db:
            self.h.vault.db.execute("INSERT INTO station VALUES(1,?)", (json.dumps(cfg),))
        self.h.stations.install(cfg, stations.STATION)
        self.assertTrue(self.h.valid())
        return cfg

    def assert_other_station(self, cfg):
        import json
        self.assertTrue(self.h.valid())
        self.assertEqual(self.h.stations.config, cfg)
        stored, = self.h.vault.db.execute("SELECT grant_json FROM station WHERE slot=1")
        self.assertEqual(json.loads(stored[0]), cfg)

    async def test_profile_changes_leave_other_station_and_restart_choice_untouched(self):
        cfg = self.other_station()
        await self.unlock()
        denied = await self.api("speakers", action="begin", code=self.pin, consent=True,
                                **dict(voices.fields("guest"), name="Probe A", rights=[]))
        self.assertEqual(denied.status, 409)
        self.assertIsNone(self.h.enrollment)
        self.assert_other_station(cfg)
        await self.api("speakers", action="cancel")
        self.assert_other_station(cfg)
        await self.sign(False)
        for action in ("update", "remove"):
            details = dict(voices.fields("guest"), name="Profil A", rights=[]) if action == "update" else {}
            response = await self.api("speakers", action=action, code=self.code, id=self.ident, **details)
            self.assertEqual(response.status, 200)
            self.assert_other_station(cfg)

    async def test_station_choice_is_revoked_only_in_affected_project(self):
        from app.speakers import profiles
        cfg = self.other_station()
        self.h.vault.enroll(self.p, profiles.details(dict(voices.fields(), name="Test C")),
                            voices.references(3))
        self.assert_other_station(cfg)
        person, = self.h.vault.profiles(cfg["project"])
        self.h.vault.change(cfg["project"], person.ident)
        self.assertIsNone(self.h.vault.db.execute("SELECT 1 FROM station").fetchone())
