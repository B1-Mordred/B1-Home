"""Private, paired terminals and verified speakers act only on their own device grants."""

import json
import os
from unittest.mock import AsyncMock, patch
import unittest
from types import SimpleNamespace

import test_device_rights as controls
import test_jarvis70 as world
import test_speakers as speakers
import test_terminal_platform as stations
import test_valetudo as robot
from app.assistance import rooms
from app.device_rights import propose_output
from app.nodes import catalog
from app.speakers import commands, profiles
from app.wled import voice
from app.world import device_panel
from device_grants import allow

P = controls.P


class StationControls(unittest.IsolatedAsyncioTestCase):
    setUp = controls.DeviceRights.setUp
    grant = controls.DeviceRights.grant
    document = controls.DeviceRights.document
    confirm = controls.DeviceRights.confirm
    setup_mode = controls.DeviceRights.setup_mode
    rights = controls.DeviceRights.rights
    selection = controls.DeviceRights.selection
    authorize_light = controls.DeviceRights.allow
    wled = controls.DeviceRights.wled
    pair_light = controls.DeviceRights.pair
    command = controls.DeviceRights.command
    req = stations.Fixed.req
    save = stations.Fixed.save
    pair_terminal = stations.Fixed.pair
    room = world.Companion.room
    transport = world.Companion.transport

    async def asyncSetUp(self):
        self.w = self.d.world
        self.w.enabled = True
        self.addAsyncCleanup(self.w.shutdown)
        await self.pair_terminal()
        await self.pair_light()

    async def panel(self, **data):
        return await self.t.exchange("devices", self.key, data)

    async def choice(self, text):
        options = (await self.panel())["options"]
        choice, = [item["choice"] for item in options if text in item["label"]]
        return choice

    async def revoke(self, channel):
        grant, = [g for g in (await self.rights())["grants"] if g["channel"] == channel]
        await self.rights("revoke", id=grant["id"])

    async def test_only_compatible_terminal_is_a_playback_target(self):
        self.d.cinema.enabled = True
        self.row.update(client="linux")
        full = self.row
        await self.pair_terminal(profile="compact", name="kompakt")
        info = await self.rights()
        self.assertEqual(len([a for a in info["actors"] if a["channel"] == "terminal"]), 2)
        self.assertEqual([x["device"] for x in info["devices"] if x["kind"] == "screen"],
                         ["term." + full["name"]])
        full.update(client="esp32")
        self.assertFalse(any(x["kind"] == "screen" for x in (await self.rights())["devices"]))

    async def test_browser_and_terminal_never_inherit_each_others_grant(self):
        self.assertEqual(self.d.wled.level(P), 0)
        await self.authorize_light("browser")
        self.assertFalse((await self.panel())["options"])
        await self.command()
        await self.revoke("browser")
        await self.authorize_light("terminal")
        await self.setup_mode("lock")
        with self.assertRaises(ValueError):
            await self.command()
        choice = await self.choice("Licht an · 35 %")
        with self.assertRaises(ValueError):
            await self.panel(choice=choice, brightness=100)
        await self.panel(choice=choice)
        self.assertEqual([x["bri"] for x in self.light.writes], [76, 89])
        await self.panel(choice=await self.choice("Licht aus"))
        self.assertFalse(self.light.state["on"])

    async def test_regrant_cannot_replay_an_old_choice_or_a_pending_write(self):
        await self.authorize_light("terminal")
        old = await self.choice("Licht an · 20 %")
        await self.revoke("terminal")
        self.assertFalse((await self.panel())["options"])
        await self.authorize_light("terminal")
        current = await self.choice("Licht an · 20 %")
        self.assertNotEqual(old, current)
        with self.assertRaises((ValueError, KeyError)):
            await self.panel(choice=old)

        async def revoke_after_inspection(service, op, **args):
            result = await self.light.call(service, op, **args)
            if op == "inspect":
                await self.revoke("terminal")
            return result

        self.d.wled.call.side_effect = revoke_after_inspection
        with self.assertRaises(ValueError):
            await self.panel(choice=current)
        self.assertFalse((await self.panel())["options"])
        self.assertFalse(self.light.writes)

    async def test_second_owner_and_shared_display_block_existing_choices(self):
        await self.authorize_light("terminal")
        choice = await self.choice("Licht an · 20 %")
        self.f.sessions["second"] = dict(self.s, deviceBrowser="b" * 64)
        with self.assertRaises(ValueError):
            await self.panel(choice=choice)
        self.f.sessions.pop("second")
        self.assertEqual(await self.choice("Licht an · 20 %"), choice)
        with self.db:
            rooms.apply(self.d, P, "shared", dict(identity=self.row["identity"], value=True))
        with self.assertRaises(ValueError):
            await self.panel()
        with self.assertRaises(ValueError):
            await self.panel(choice=choice)
        self.assertFalse(self.light.writes)
        with self.db:
            rooms.apply(self.d, P, "shared", dict(identity=self.row["identity"], value=False))
        self.assertNotEqual(await self.choice("Licht an · 20 %"), choice)
        with self.assertRaises((ValueError, KeyError)):
            await self.panel(choice=choice)

    async def test_replacement_at_same_station_cannot_reuse_grant(self):
        await self.authorize_light("terminal", permanent=True)
        old = self.key
        choice = await self.choice("Licht an · 20 %")
        self.w.halt(P, "disconnect", self.row["name"])
        await self.pair_terminal()
        self.assertNotEqual(old, self.key)
        with self.assertRaises(ValueError):
            await self.t.exchange("devices", old, {})
        self.assertFalse((await self.panel())["options"])
        with self.assertRaises((ValueError, KeyError)):
            await self.panel(choice=choice)
        self.assertFalse(self.light.writes)
        await self.authorize_light("terminal")
        await self.panel(choice=await self.choice("Licht an · 20 %"))
        self.assertEqual(len(self.light.writes), 1)

    async def decide(self, request, *, accept=True, code="owner"):
        data = dict(action="stationDecision", id=request["id"], accept=accept, code=code)
        return await self.d.dispatch(P, self.s, data)

    async def test_same_name_in_two_rooms_has_distinct_controls(self):
        media = self.d.cinema
        media.enabled = True
        rows = [("cinema", dict(name="TV", room=room, actions=["off"], id=k, binding=k * 64))
                for k, room in (("a", "Salon"), ("b", "Büro"))]
        for kind, row in rows:
            allow(self.d, P, kind, row, terminal=catalog.digest(self.key.encode()))
        with patch.object(self.d.rights, "inventory", AsyncMock(return_value=(rows, ""))):
            options = (await self.panel())["options"]
            self.assertEqual(len(options), 2)
            self.assertEqual(len({option["label"] for option in options}), 2)
            self.assertIn("Salon", options[0]["label"])
            self.assertIn("Büro", options[1]["label"])
            rows[0][1].update(room="Flur")
            with self.assertRaises((ValueError, KeyError)):
                await self.panel(choice=options[0]["choice"])

    async def test_home_assistant_via_terminal_needs_owner_and_recheck(self):
        target = dict(id="switch.test", binding="a" * 64)
        sent = []

        async def service(p, action, **args):
            if action == "controls":
                return [target]
            if action == "options":
                return {"entities": [target["id"]]}
            if action == "prepareLight":
                self.d.rights.forget(P, "ha", target)
                return {"ticket": "synthetic"}
            sent.append(args)
            return {"text": "OK"}

        with patch.dict(os.environ, B1_CONNECT_ENABLED="true"), patch("app.connections.call", service):
            allow(self.d, P, "ha", target, terminal=catalog.digest(self.key.encode()))
            await self.panel(choice=await self.choice("Ein · Bestätigung"))
            request = device_panel.pending(self.d, P, self.s)
            self.assertIn(target["id"], request["preview"])
            with self.assertRaises(ValueError):
                await self.decide(request)
            self.assertFalse(sent)

    async def test_vacuum_handoff_is_local_single_use_and_revocable(self):
        sim = robot.Sim()
        vacuum = self.d.vacuum
        vacuum.enabled = True
        vacuum.call = sim.call
        self.addAsyncCleanup(vacuum.shutdown)
        await self.confirm(await robot.Desk.req(self, "pair", cap=3))
        row = vacuum.get(P, robot.DEV)
        allow(self.d, P, "vacuum", row, terminal=catalog.digest(self.key.encode()))
        choice = await self.choice("Start · Bestätigung")
        reply = await self.panel(choice=choice)
        self.assertEqual(set(reply), {"text"})
        request = device_panel.pending(self.d, P, self.s)
        self.assertIn(self.row["name"], request["preview"])
        self.assertNotIn(request["id"], reply["text"])
        with self.assertRaises(ValueError):
            await self.panel(choice=choice, code="owner")
        await self.panel(choice=choice)
        self.assertEqual(device_panel.pending(self.d, P, self.s), request)
        self.s["stationRequest"] = (P, 0, *self.s["stationRequest"][2:])
        with self.assertRaises(ValueError):
            await self.decide(request)
        await self.panel(choice=choice)
        request = device_panel.pending(self.d, P, self.s)
        with self.assertRaises(ValueError):
            await self.decide(request, code="incorrect")
        with self.assertRaises(ValueError):
            await self.decide(request)
        await self.panel(choice=choice)
        request = device_panel.pending(self.d, P, self.s)
        await self.revoke("terminal")
        with self.assertRaises(ValueError):
            await self.decide(request)
        self.assertFalse(sim.sent)
        allow(self.d, P, "vacuum", row, terminal=catalog.digest(self.key.encode()))
        await self.panel(choice=await self.choice("Start · Bestätigung"))
        request = device_panel.pending(self.d, P, self.s)
        await self.decide(request)
        with self.assertRaises(ValueError):
            await self.decide(request)
        self.assertEqual([value for _, value in sim.sent], ["START"])

    def speech(self, right):
        vault = profiles.Vault(self.root)
        self.addCleanup(vault.db.close)
        details = profiles.details(dict(speakers.fields("family"), rights=[right]))
        ident = vault.enroll(P, details, speakers.references())
        self.f.desk = self.d
        self.f.speakers = hub = SimpleNamespace(
            front=self.f, available=True, sound=SimpleNamespace(epoch=0), pending={}, vault=vault
        )
        return SimpleNamespace(
            hub=hub, project=P, source="browser", ident=ident, person=next(vault.profiles(P)),
            cap=3, rights={right}, check=lambda: None, previous="", stream=None, booking=None,
            overlap=False, short=False, unsafe_transcript=False,
        )

    async def test_voice_at_tool_zero_requires_the_current_profile_and_device(self):
        ctx = self.speech("wled")
        ctx.intent = commands.parse("Stelle die Eckleuchte auf 30 Prozent Warmweiß.")
        await self.authorize_light("terminal")
        with self.assertRaises(ValueError):
            await voice.handle(ctx.hub, ctx, ctx.intent)
        allow(self.d, P, "wled", self.d.wled.get(P, "ecke"), voice=ctx.ident)
        await voice.handle(ctx.hub, ctx, ctx.intent)
        changed = profiles.details(dict(speakers.fields("family"), rights=[]))
        ctx.hub.vault.change(P, ctx.ident, changed)
        with self.assertRaises(ValueError):
            await voice.handle(ctx.hub, ctx, ctx.intent)
        self.assertEqual([x["bri"] for x in self.light.writes], [76])
        self.assertEqual(self.d.wled.level(P), 0)

    async def test_esp_terminal_and_spoken_output_require_local_confirmation(self):
        self.h = self.d.nodes
        self.h.enabled = True
        self.h.call = self.transport
        self.rows, self.calls, self.version = {}, [], "a" * 32
        self.addAsyncCleanup(self.h.shutdown)
        await world.Companion.setup_devices(self)
        row = self.h.get(P, world.LIGHT)
        row["name"] = "Lampe"
        self.h.save(row)
        allow(self.d, P, "nodes", row, terminal=catalog.digest(self.key.encode()))
        result = await self.panel(choice=await self.choice("LED · 30 %"))
        self.assertEqual(set(result), {"text"})
        self.assertFalse(self.h.lease)
        await self.decide(device_panel.pending(self.d, P, self.s), accept=False)
        ctx = self.speech("nodes")
        intent = commands.parse("Setze LED an Lampe auf 30 Prozent für 30 Sekunden")
        self.assertEqual(intent.arg, "output")
        fields = json.loads(intent.value)
        with self.assertRaises(ValueError):
            await propose_output(ctx.hub, ctx, fields)
        allow(self.d, P, "nodes", row, voice=ctx.ident)
        await propose_output(ctx.hub, ctx, fields)
        self.assertFalse(self.h.lease)
        token, (_, draft, _, _) = ctx.hub.pending.popitem()
        self.assertNotIn("set", [op for op, _ in self.calls])
        await self.d.dispatch(P, draft, dict(action="confirm", token=token, code="owner"))
        self.assertEqual(self.h.lease[world.LIGHT]["levels"], {"led": 30})
        await self.h.tick()
        self.assertEqual([args["levels"] for op, args in self.calls if op == "set"], [{"led": 30}])
