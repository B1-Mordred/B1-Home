"""Direct B1 login, deliberate administration and ordinary sessions use synthetic data only."""
import time
import unittest
from unittest.mock import AsyncMock, patch

import test_location as location
import test_speakers as voices
import test_wled as light
from app import dayplan, device_admin, model_control


class SystemAdmin(voices.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d = self.front.desk
        self.cap(0)
        self.policy = self.d.policy.view(self.p)
        await self.sign()

    async def sign(self):
        reply = await self.post("login", code=self.code)
        self.assertEqual(reply.status, 200)
        self.assertEqual(reply.headers.get("Cache-Control"), "no-store")
        grant = (await reply.json())["deviceAdmin"]
        self.assertTrue(grant["system"])
        self.assertNotIn("profileName", grant)
        self.assertLessEqual(grant["seconds"], 43200)
        self.proof = grant["proof"]
        self.sid = reply.cookies["b1home"].value
        self.s = self.front.sessions[self.sid]

    async def api(self, route, proof=None, **data):
        headers = {**self.origin, "X-B1-Devices": self.proof if proof is None else proof}
        if data:
            return await self.client.post("/api/" + route, headers=headers, json=data)
        if route in {"reset", "logout"}:
            return await self.client.post("/api/" + route, headers=headers, json={})
        return await self.client.get("/api/" + route, headers=headers)

    async def locked(self, proof=None):
        reply = await self.api("status", proof)
        self.assertEqual(reply.status, 200)
        return not ((await reply.json()).get("deviceAdmin") or {}).get("active")

    async def act(self, action, **data):
        return await self.api("desk", project=self.p, action=action, **data)

    async def confirm(self, proposal, code=None):
        self.assertEqual(proposal.status, 200)
        token = (await proposal.json())["token"]
        return await self.act("confirm", token=token, code=self.code if code is None else code)

    async def test_login_no_profile_at_every_project_level_no_inherited_access(self):
        self.assertFalse(list(self.h.vault.profiles(self.p)))
        for level in range(5):
            self.cap(level)
            old = self.proof
            await self.sign()
            for proof, admin in [("", False), (old, False), (self.proof, True)]:
                reply = await self.api("desk", proof)
                self.assertEqual(reply.status, 200)
                view = await reply.json()
                self.assertEqual(view["policy"]["level"], level)
                self.assertIs(view["deviceAdmin"]["system"], admin)
                self.assertIs(bool((view["deviceSetup"] or {}).get("seconds")), admin)
                self.assertNotIn("proof", view["deviceAdmin"])
            self.assertNotIn("personalAccess", self.s)
            self.assertFalse(self.h.sources)
        self.assertFalse(self.d.rights.db.execute("SELECT COUNT(*) FROM device_permissions").fetchone()[0])

    async def test_resume_requires_deliberate_confirmation_and_lock_cannot_reopen(self):
        label = (await (await self.post("browser", action="request")).json())["label"]
        self.front.browsers.approve(label)
        resumed = await self.post("browser", action="resume")
        self.assertTrue((await resumed.json())["ok"])
        self.assertTrue(await self.locked())
        for project, code in ((self.p, "wrong"), ("Beta", self.code)):
            reply = await self.post("personal", action="system", project=project, code=code)
            self.assertEqual(reply.status, 403)
        response = await self.post("personal", action="system", project=self.p, code=self.code)
        self.assertEqual(response.status, 200)
        key = (await response.json())["deviceAdmin"]["proof"]
        self.assertFalse(await self.locked(key))
        await self.api("personal", action="endDevices")
        self.assertFalse(await self.locked(key))
        await self.api("personal", key, action="endDevices")
        self.assertTrue(await self.locked(key))
        self.assertTrue(await self.locked())
        self.assertEqual(self.policy, self.d.policy.view(self.p))

    async def test_source_boundary_keeps_b1_login_only_and_clear_keeps_original_expiry(self):
        mind = self.front.mind
        self.assertTrue(mind.begin(self.s, False, "typed", "Wie lange dauert eine Stunde?"))
        self.s["history"].append("Testbeitrag")
        self.s["summary"].append("Testzusammenfassung")
        self.s["deskPending"] = (self.p, "pending", time.monotonic()+10, "location", (), 0)
        self.s["adminPreview"] = (self.s["deskPending"], self.s["deviceAdmin"])
        agent = self.s["agent_id"]
        end = self.s["expiry"]
        self.assertFalse(mind.begin(self.s, False, "paste", "Beispiel"))
        self.assertNotEqual(self.s["agent_id"], agent)
        self.assertFalse(self.s["history"] or self.s["summary"])
        self.assertFalse({"deskPending", "adminPreview"} & self.s.keys())
        self.assertFalse(await self.locked())
        self.assertTrue(mind.begin(self.s, False, "typed", "Wie lange dauert eine Stunde?"))
        old = self.s
        self.assertEqual((await self.api("reset")).status, 200)
        self.s = self.front.sessions[self.sid]
        self.assertIsNot(old, self.s)
        self.assertEqual(self.s["expiry"], end)
        self.assertFalse(await self.locked())
        self.assertEqual((await self.api("reset", "")).status, 200)
        self.assertTrue(await self.locked())

    async def test_project_renewal_is_explicit_and_never_grants_private_access(self):
        async def change(project, private=False, proof=None):
            data = dict(project=project, private=private, voiceMemory=False)
            expected = {key: self.s[key] for key in data}
            reply = await self.api("knowledge", proof, action="settings", expected=expected, **data)
            self.assertEqual(reply.status, 200)
            return (await reply.json()).get("deviceAdmin")
        end = self.s["expiry"]
        grant = await change("Beta")
        self.assertEqual(grant["project"], "Beta")
        self.assertEqual(self.s["expiry"], end)
        self.assertTrue(await self.locked())
        self.assertFalse(await self.locked(grant["proof"]))
        self.assertIsNone(await change(self.p, proof=""))
        self.assertTrue(await self.locked(grant["proof"]))
        await self.sign()
        self.assertIsNone(await change(self.p, private=True))
        self.assertTrue(await self.locked())
        self.assertEqual((await self.post("personal", action="system", project=self.p, code=self.code)).status, 403)
        self.assertIsNone(await change(self.p))
        self.assertTrue(await self.locked())

    async def test_browser_stop_expiry_and_remote_never_substitute_a_personal_identity(self):
        with device_admin.select(self.s, self.proof):
            for change in (dict(private=True), dict(project="Beta"), dict(deviceBrowser=""),
                           dict(voice=True), dict(expiry=0)):
                with patch.dict(self.s, change):
                    self.assertFalse(self.d.device_setup(self.p, self.s))
            with patch.object(self.front, "remote", True):
                self.assertFalse(self.d.device_setup(self.p, self.s))
            self.assertTrue(self.d.device_setup(self.p, self.s))
        with patch.object(self.front, "remote", True):
            reply = await self.post("login", code=self.code)
            self.assertNotIn("deviceAdmin", await reply.json())
        self.d.policy.stopped = True
        reply = await self.post("login", code=self.code)
        self.assertNotIn("deviceAdmin", await reply.json())
        self.assertEqual((await self.post("personal", action="system", project=self.p, code=self.code)).status, 403)

    async def test_local_site_needs_preview_and_new_code_even_for_removal(self):
        service = self.d.locations
        service.pull = AsyncMock(side_effect=AssertionError())
        async def site(verb, version="", **extra):
            return await self.act("location", slot="home", verb=verb, version=version, **extra)
        cfg = dict(location.HOME, mode="local", alerts=[])
        self.assertEqual((await site("save", config=location.HOME, code=self.code)).status, 422)
        self.assertEqual((await site("save", config=cfg, code=self.code)).status, 200)
        version = service.get(self.p, "home")[0]
        self.assertEqual((await site("refresh", version)).status, 422)
        self.assertEqual((await self.confirm(await site("delete", version), "wrong")).status, 422)
        preview = await site("delete", version)
        await self.api("personal", action="endDevices")
        self.assertEqual((await self.confirm(preview)).status, 422)
        self.assertEqual(service.get(self.p, "home")[0], version)
        await self.sign()
        self.assertEqual((await self.confirm(await site("delete", version))).status, 200)
        self.assertIsNone(service.get(self.p, "home")[2])
        self.assertFalse(service.requests)
        service.pull.assert_not_called()
        self.assertEqual(self.policy, self.d.policy.view(self.p))

    async def test_manual_apartment_reads_with_device_cap_and_only_in_confirmed_tab(self):
        from app.nodes import catalog, twin
        from app.wled import protocol

        self.d.nodes.enabled = self.d.wled.enabled = True
        self.d.nodes.store_room(self.p, twin.room(dict(name="Wohnzimmer", width=410, depth=385)))
        lamp = light.Controller()
        lamp.state.update(on=True, bri=166)
        self.enterContext(patch.object(light.gateway, "exchange", lamp.exchange))
        self.d.wled.call = AsyncMock(side_effect=lamp.call)
        board = protocol.identity(lamp.info)
        row = dict(project=self.p, device="ecke", name="leuchte", room="wohnzimmer",
                   cap=3, board=board, maximum=80, scenes={})
        with self.d.db:
            self.d.db.execute("INSERT INTO wled_lights VALUES(?,?,?,?)",
                              (self.p, row["device"], board["mac"], catalog.dump(row)))

        async def view(kind, proof=None):
            return await self.api("desk?project=" + self.p + "&apartment=" + kind + "&lights=1", proof)

        self.assertEqual((await view("live", "")).status, 403)
        target, = (await (await view("live")).json())["devices"]
        self.assertEqual(target["light"]["brightness"], 65)
        self.assertEqual(target["level"], 3)
        self.d.wled.call.reset_mock()
        placement = await (await view("layout")).json()
        self.assertTrue(placement["layout"])
        self.assertFalse(placement["sensors"])
        self.assertNotIn("light", placement["devices"][0])
        self.assertEqual((await view("layout", "")).status, 403)
        self.d.set_policy(self.p, 3, dict(nodes=3, home=3, house=3, wled=0))
        await self.sign()
        mixed = await (await view("live")).json()
        target, = mixed["devices"]
        self.assertTrue(target["canPlace"])
        self.assertEqual(target["light"]["brightness"], 65)
        self.assertEqual(target["level"], 3)
        self.d.wled.call.reset_mock()
        self.assertFalse((await (await view("live", "")).json())["devices"])
        self.d.wled.call.assert_not_awaited()
        self.cap(3)
        await self.sign()
        target, = (await (await view("live")).json())["devices"]
        self.assertTrue(target["canPlace"])
        self.assertEqual(target["light"]["brightness"], 65)
        self.assertFalse(lamp.writes)

    async def test_manual_retest_needs_confirmation_and_keeps_background_planning_off(self):
        async def preference():
            return await self.act("modelPolicy", level=3, dialog="auto", voice="auto",
                                  config=self.model.manager.signature[:12], version=0)
        with patch.object(model_control.model_status, "restart") as start:
            preview = await preference()
            await self.api("personal", action="endDevices")
            self.assertEqual((await self.confirm(preview)).status, 422)
            self.assertEqual((await preference()).status, 422)
            await self.sign()
            self.assertEqual((await self.confirm(await preference())).status, 200)
            self.assertEqual(model_control.settings(self.d, self.p)["effective"], 0)
            args = dict(config=self.model.manager.signature[:12], version=1)
            self.assertEqual((await self.api("desk", "", project=self.p, action="modelRetest", **args)).status, 422)
            with patch.object(self.d, "automation", True):
                preview = await self.act("modelRetest", **args)
                self.assertEqual((await self.confirm(preview, "wrong")).status, 422)
                start.assert_not_called()
                self.assertEqual((await self.confirm(await self.act("modelRetest", **args))).status, 200)
                start.assert_awaited_once()
                self.assertEqual(model_control.settings(self.d, self.p)["effective"], 0)
        self.d.automation = True
        hours = dict(dayplan.DEFAULT, start=9, stop=16, buffer=20, weekend=True)
        rev = self.d.ops.companion.state(self.p)["hoursRev"]
        async def store(**values):
            return await self.act("operate", kind="workHours", settings=dict(hours, **values), hoursRev=rev)
        self.assertEqual((await store(warn=True)).status, 422)
        self.assertEqual((await store(refresh=True)).status, 422)
        self.assertEqual((await self.confirm(await store())).status, 200)
        self.assertEqual(dayplan.settings(self.d.db, self.p), hours)
        self.assertEqual(self.policy, self.d.policy.view(self.p))
        self.assertFalse(self.started or self.up.requests)

    async def test_speech_configuration_changes_no_permissions_or_recordings(self):
        ident = self.register(rights=["initiative", "context"])
        async def speaker(action, **data):
            return await self.api("speakers", project=self.p, action=action, code=self.code, **data)
        view = (await (await speaker("list")).json())["profiles"][0]["tuning"]
        args = dict(id=ident, level=3, revision=view["revision"], consent=True)
        self.assertEqual((await self.control("speechLevel", **args)).status, 403)
        self.assertEqual((await speaker("speechLevel", **args)).status, 200)
        self.assertEqual((await speaker("speechCompare", id=ident, consent=True)).status, 403)
        after = (await (await speaker("list")).json())["profiles"][0]["tuning"]
        self.assertEqual((after["level"], after["effective"]), (3, 0))
        self.assertFalse(after["collecting"] or after["automatic"] or after["series"])
        style = dict(tone="formal", detail="short", humor=True, cap=0, hints=False)
        async def propose(**extra):
            value = dict(person=ident, style=dict(style, **extra))
            return await self.act("initiative", verb="voiceStyle", value=value)
        self.assertEqual((await propose(hints=True)).status, 422)
        self.assertEqual((await self.confirm(await propose())).status, 200)
        self.assertFalse(self.d.initiative.style(self.p))
        self.assertEqual(self.policy, self.d.policy.view(self.p))
        self.assertFalse(self.started or self.h.sources)

    async def test_explicit_browser_assignment_is_independent_of_automation(self):
        sim = light.Controller()
        self.d.wled.enabled = True
        self.d.wled.call = AsyncMock(side_effect=sim.call)
        self.enterContext(patch.object(light.gateway, "exchange", sim.exchange))
        with device_admin.select(self.s, self.proof):
            first = await self.d.dispatch(self.p, self.s, dict(action="wled", verb="pair",
                                            value=dict(light.PAIR, cap=3, maximum=35)))
            await self.d.dispatch(self.p, self.s, dict(action="confirm", token=first["token"], code=self.code))
        row = self.d.wled.get(self.p, "ecke")
        key = self.d.rights.binding(self.p, "wled", row)
        async def grant(channel, subject, code):
            return await self.act("deviceRights", verb="grant", actor=self.d.rights.key(channel, subject),
                                  device=key, permanent=False, code=code)
        for channel in ("auto", "adapt"):
            self.assertEqual((await grant(channel, self.p, self.code)).status, 422)
        self.assertEqual((await grant("browser", self.s["deviceBrowser"], "wrong")).status, 422)
        self.assertFalse(self.d.rights.db.execute("SELECT COUNT(*) FROM device_permissions").fetchone()[0])
        self.assertEqual((await grant("browser", self.s["deviceBrowser"], self.code)).status, 200)
        self.assertEqual(self.d.rights.db.execute("SELECT channel FROM device_permissions").fetchall(), [("browser",)])
        self.assertEqual(self.policy, self.d.policy.view(self.p))
        self.assertEqual((await self.api("logout")).status, 200)
        self.assertFalse(self.d.rights.db.execute("SELECT COUNT(*) FROM device_permissions").fetchone()[0])
