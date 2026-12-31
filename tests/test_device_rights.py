"""Device grants bind one project, controller and channel. All I/O is simulated."""

import time
import unittest
from unittest.mock import AsyncMock, patch

import test_jarvis55 as base
import test_wled as light
from app.browser_access import Browsers
from app.device_rights import Rights

P = base.P


class DeviceRights(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.s.update(expiry=time.monotonic() + 900, deviceBrowser="a" * 64)
        self.f.session_valid = lambda s: s["expiry"] > time.monotonic()
        self.f.browsers = Browsers(self.root, self.f.login_key)
        self.addCleanup(self.f.browsers.db.close)
        self.d.rights = Rights(self.d)
        self.d.wled.enabled = self.d.automation = True
        self.light = light.Controller()
        self.d.wled.call = AsyncMock(side_effect=self.light.call)
        self.enterContext(patch.object(light.gateway, "exchange", self.light.exchange))
        self.addAsyncCleanup(self.d.wled.shutdown)
        self.grant(4, wled=0, home=0, nodes=0)

    async def setup_mode(self, verb="unlock"):
        await self.d.dispatch(P, self.s, dict(action="deviceSetup", verb=verb, code="owner"))

    async def rights(self, verb="list", **fields):
        return await self.d.dispatch(P, self.s, dict(action="deviceRights", verb=verb, **fields))

    async def wled(self, verb, **value):
        return await self.d.dispatch(P, self.s, dict(action="wled", verb=verb, value=value))

    async def pair(self, cap=2):
        await self.setup_mode()
        await self.confirm(await self.wled("pair", **light.PAIR, cap=cap, maximum=35))

    async def selection(self, channel="browser"):
        state = await self.rights()
        device, = [r for r in state["devices"] if r["device"] == light.PAIR["device"]]
        actor, = [r for r in state["actors"] if r["channel"] == channel]
        return dict(device=device["key"], actor=actor["key"])

    async def allow(self, channel="browser", *, permanent=False):
        selection = await self.selection(channel)
        await self.rights("grant", **selection, permanent=permanent, code="owner")

    async def command(self, session=None, *, device="ecke", brightness=30):
        value = dict(device=device, command=dict(op="solid", color="rot", brightness=brightness))
        return await self.d.dispatch(
            P, self.s if session is None else session, dict(action="wled", verb="command", value=value)
        )

    async def test_access_overview_distinguishes_browser_auto_and_other_browser(self):
        await self.pair()
        await self.allow(permanent=True)
        await self.allow("auto")
        view = await self.rights()
        device, = [r for r in view["devices"] if r["device"] == light.PAIR["device"]]
        self.assertEqual((device["level"], device["minimum"], device["automatic"]), (2, 2, 0))
        for grant in view["grants"]:
            choice = await self.selection(grant["channel"])
            self.assertEqual((grant["deviceKey"], grant["actorKey"]), (choice["device"], choice["actor"]))
            if grant["channel"] == "auto":
                self.assertGreater(grant["expires"], view["serverTime"])
        self.assertEqual(len(view["grants"]), 2)
        self.s["deviceBrowser"] = "b" * 64
        await self.setup_mode()
        view = await self.rights()
        other, = [r for r in view["grants"] if r["channel"] == "browser"]
        self.assertIsNone(other["actorKey"])
        self.assertFalse(self.light.writes)

    async def test_stored_voice_grant_can_be_revoked_after_last_personal_right_is_removed(self):
        from types import SimpleNamespace
        await self.pair()
        profile = SimpleNamespace(ident="test", name="Profil", level=3, rights={"wled"})
        with patch.object(self.d.rights, "profiles", return_value=[profile]):
            await self.allow("voice", permanent=True)
            profile.rights = set()
            view = await self.rights()
            row, = view["grants"]
            actor = next((a for a in view["actors"] if a.get("profile") == profile.ident), None)
            self.assertIsNotNone(actor)
            self.assertEqual(row["actorKey"], actor["key"])
            self.assertEqual(actor["kinds"], [])
            with self.assertRaises(ValueError):
                await self.rights("grant", device=row["deviceKey"], actor=actor["key"], permanent=True, code="owner")
            await self.rights("revoke", id=row["id"])
            profile.rights.add("wled")
            self.assertEqual((await self.rights())["grants"], [])

    async def test_access_same_labels_keep_separate_choices(self):
        await self.pair()
        choices = [("terminal", value * 64, "Terminal · Wand", {"wled"}) for value in ("b", "c")]
        with patch.object(self.d.rights, "actors", return_value=choices):
            actors = (await self.rights())["actors"]
            self.assertEqual(len({a["label"] for a in actors}), 2)
            self.assertTrue(all("Terminal · Wand" in a["label"] for a in actors))

    async def test_setup_and_grant_are_separate_and_do_not_change_tool_limits(self):
        before = self.d.policy.view(P)
        await self.pair()
        self.assertFalse((await self.rights())["grants"])
        with self.assertRaises(ValueError):
            await self.command()
        await self.allow()
        await self.setup_mode("lock")
        with self.assertRaises(ValueError):
            await self.rights()
        with self.assertRaises(ValueError):
            await self.command(brightness=36)
        self.assertFalse(self.light.writes)
        await self.command()
        self.assertEqual([row["bri"] for row in self.light.writes], [76])
        self.assertEqual(self.d.policy.view(P), before)
        self.assertEqual(self.d.wled.level(P), 0)
        self.assertFalse(self.d.wled.jobs)

    async def test_wrong_code_unknown_device_and_closed_setup_do_not_create_grants(self):
        await self.pair()
        selection = await self.selection()
        with self.assertRaises(ValueError):
            await self.rights("grant", **selection, permanent=True, code="wrong")
        with self.assertRaises(ValueError):
            await self.rights("grant", actor=selection["actor"], device="f" * 64,
                              permanent=True, code="owner")
        self.assertFalse((await self.rights())["grants"])
        await self.setup_mode("lock")
        with self.assertRaises(ValueError):
            await self.rights("grant", **selection, permanent=True, code="owner")
        with self.assertRaises(ValueError):
            await self.command()
        self.assertFalse(self.light.writes)

    async def test_withdraw_below_setup_level_and_clear_all_browsers(self):
        await self.pair()
        await self.allow(permanent=True)
        await self.allow("auto", permanent=True)
        self.grant(2)
        await self.command()
        with self.assertRaises(ValueError):
            await self.rights("withdraw", code="wrong")
        state = await self.rights("withdraw", code="owner")
        row, = [g for g in state["grants"] if "Browser" in g["label"]]
        await self.rights("revoke", id=row["id"], code="owner")
        with self.assertRaises(ValueError):
            await self.command()
        self.grant(4)
        await self.setup_mode()
        await self.allow(permanent=True)
        self.f.browsers.forget()
        with self.assertRaises(ValueError):
            await self.command()
        self.assertEqual([g["channel"] for g in (await self.rights())["grants"]], ["auto"])

    async def test_other_browser_project_device_and_detached_session_are_denied(self):
        await self.pair()
        await self.confirm(await self.wled("pair", device="regal", name="leselicht", cap=2))
        await self.allow()
        await self.setup_mode("lock")
        other = dict(self.s, deviceBrowser="b" * 64)
        self.f.sessions["second"] = other
        with self.assertRaises(ValueError):
            await self.command(other)
        with self.assertRaises(ValueError):
            await self.command(dict(self.s))
        with self.assertRaises(ValueError):
            await self.command(device="regal")
        for change in (dict(project="Anderes"), dict(private=True), dict(expiry=0)):
            with self.subTest(change=change), patch.dict(self.s, change), self.assertRaises(ValueError):
                await self.command()
        self.assertFalse(self.light.writes)
        await self.command()
        self.assertEqual(len(self.light.writes), 1)

    async def test_full_tool_limits_and_automatic_grant_never_authorize_browser(self):
        self.grant(4)
        await self.pair(cap=4)
        with self.assertRaises(ValueError):
            await self.command()
        await self.allow("auto", permanent=True)
        with self.assertRaises(ValueError):
            await self.command()
        self.assertFalse(self.light.writes)
        await self.allow()
        self.assertEqual(len((await self.rights())["grants"]), 2)
        await self.command()
        self.assertEqual(len(self.light.writes), 1)

    async def test_revocation_after_inspection_prevents_apply(self):
        await self.pair()
        await self.allow()
        grant, = (await self.rights())["grants"]

        async def revoke_after_read(service, op, **args):
            result = await self.light.call(service, op, **args)
            if op == "inspect":
                await self.rights("revoke", id=grant["id"])
            return result

        self.d.wled.call.reset_mock()
        self.d.wled.call.side_effect = revoke_after_read
        with self.assertRaises(ValueError):
            await self.command()
        calls = [call.args[1] for call in self.d.wled.call.await_args_list]
        self.assertIn("inspect", calls)
        self.assertNotIn("apply", calls)
        self.assertFalse((await self.rights())["grants"])
        self.assertFalse(self.d.wled.pending)
        self.assertFalse(self.light.writes)

    async def test_permanent_grant_survives_reload_but_not_new_pairing(self):
        await self.pair()
        await self.allow(permanent=True)
        self.f.browsers = Browsers(self.root, self.f.login_key)
        self.addCleanup(self.f.browsers.db.close)
        self.d.rights = Rights(self.d)
        self.assertEqual(len((await self.rights())["grants"]), 1)
        await self.confirm(await self.wled("forget", device="ecke"))
        await self.pair()
        self.assertFalse((await self.rights())["grants"])
        with self.assertRaises(ValueError):
            await self.command()
        self.assertFalse(self.light.writes)
        await self.allow()
        await self.command()
        self.assertEqual(len(self.light.writes), 1)

    async def test_browser_grant_respects_emergency_project_and_device_limits(self):
        await self.pair()
        await self.allow(permanent=True)
        for obj, attr, value in ((self.d.policy, "stopped", True), (self.d.policy, "maximum", 1),
                                 (self.f, "remote", True)):
            with self.subTest(attr=attr), patch.object(obj, attr, value), self.assertRaises(ValueError):
                await self.command()
        await self.confirm(await self.wled("limit", **light.PAIR, cap=1, maximum=35))
        with self.assertRaises(ValueError):
            await self.command()
        self.assertFalse(self.light.writes)

    async def test_same_browser_cannot_manage_another_projects_grant(self):
        await self.pair()
        await self.allow(permanent=True)
        grant, = (await self.rights())["grants"]
        other = "Nebenprojekt"
        self.d.set_policy(other, 4, self.d.policy.view(P)["tools"])
        session = dict(project=other, private=False, deviceBrowser=self.s["deviceBrowser"],
                       expiry=time.monotonic() + 900)
        self.f.sessions["other"] = session
        await self.d.dispatch(other, session, dict(action="deviceSetup", verb="unlock", code="owner"))
        state = await self.d.dispatch(other, session, dict(action="deviceRights", verb="list"))
        self.assertFalse(state["grants"])
        self.assertNotIn("ecke", [row["device"] for row in state["devices"]])
        with self.assertRaises(ValueError):
            await self.d.dispatch(other, session, dict(action="deviceRights", verb="revoke", id=grant["id"]))
        self.assertEqual([row["id"] for row in (await self.rights())["grants"]], [grant["id"]])
        await self.command()
        self.assertEqual(len(self.light.writes), 1)
