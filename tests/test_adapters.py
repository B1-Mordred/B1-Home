"""Synthetic services and owner sessions. No physical target or external model."""

import copy
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import test_discovery as directory
import test_integration as integration
import test_jarvis55 as base
import test_speakers as speakers
from aiohttp.test_utils import TestClient, TestServer

from app import skill_lab
from app.adapters import lab, manager, reader
from app.adapters import protocol as v
from app.discovery import lan
from app.nodes import catalog as c
from app.nodes import rpc

P = base.P
DEV = c.digest("test-service")
IP = "192.168.65.92"
MAC = "112233445566"
DOC = {
    "family": "gartenbox",
    "path": "/status",
    "sample": {
        "serial": "001122334455",
        "inside": {"temp_f": 68, "rh": 55},
        "pressure_pa": 101300,
    },
}
LIVE = {"serial": MAC, "inside": {"temp_f": 68, "rh": 55}, "pressure_pa": 101300}


def target(family="gartenbox", ip=IP, serial=MAC):
    return reader.observed(SimpleNamespace(server=f"{family}-{serial}.local."), ip)


def response(plan):
    return v.measurements(plan, LIVE, v.serial(MAC))


class Engine(unittest.IsolatedAsyncioTestCase):
    async def test_real_lab_endpoint_and_conversion(self):
        plan = v.fallback(v.describe(DOC))
        self.assertEqual(
            response(plan), {"temperature": 20, "humidity": 55, "pressure": 1013}
        )
        async with TestClient(TestServer(skill_lab.lab())) as client:
            test = await client.post("/adapter-test", json=plan)
            self.assertEqual(test.status, 200)
            self.assertEqual(
                await test.json(), {"passed": 37, "digest": c.digest(plan)}
            )
            rejected = await client.post("/adapter-test", json={**plan, "exec": "run"})
            self.assertNotEqual(rejected.status, 200)

    def test_examples_are_not_programs(self):
        for change in (
            {"path": "/api/turnOn"},
            {"path": "//example.invalid/status"},
            {"family": "x.local/"},
            {"path": "/status?set=1"},
            {"sample": {"temp_c": 3}},
            {"units": {"inside.rh": "command"}},
            {"units": {"inside.rh": "F"}},
            {"sample": {"serial": MAC, "password": "ignore", "co2": 10}},
            {"sample": {"serial": MAC, "x": 5}},
        ):
            with self.assertRaises((ValueError, TypeError)):
                v.describe({**DOC, **change})
        self.assertNotIn("001122334455", c.dump(v.describe(DOC)))
        for bad in ('{"x":true,"x":1}', '{"x":NaN}'):
            with self.assertRaises(ValueError):
                v.strict_json(bad)
        plan = v.fallback(v.describe(DOC))
        for bad in (
            {"serial": "aabbccddeeff"},
            {"inside": {"temp_f": 42, "rh": 101}},
            {"pressure_pa": False},
            {"pressure_pa": float("inf")},
            {"pressure_pa": None},
        ):
            with self.assertRaises(ValueError):
                v.measurements(plan, {**LIVE, **bad}, v.serial(MAC))

    async def test_model_mapping_and_unsafe_output_fallback(self):
        doc = v.describe(v.BUILTINS[0])
        plan = v.fallback(doc)
        fields = copy.deepcopy(plan["mapping"])
        for f in fields:
            if f["output"] == "temperature":
                f["index"] = next(
                    i for i, field in enumerate(doc["fields"]) if field["unit"] == "F"
                )
        model = AsyncMock(return_value={"mapping": fields})
        mapped, origin = await lab.design(SimpleNamespace(model=model), doc)
        self.assertEqual(origin, "Modell")
        self.assertNotEqual(plan, mapped)
        self.assertNotIn("shelly", str(model.call_args))
        self.assertEqual(lab.simulate(mapped)["passed"], 27)
        for bad in (
            {"url": "http://example.invalid", "mapping": fields},
            {"mapping": fields[:1]},
            {"mapping": fields + fields},
            {"mapping": [{"index": False, "output": "humidity"}]},
        ):
            model.return_value = bad
            self.assertEqual(
                await lab.design(SimpleNamespace(model=model), doc), (plan, "Regeln")
            )

    async def test_approved_transport_strict_get_only(self):
        async def chunks(size):
            yield json.dumps(LIVE).encode()

        with patch.object(reader.aiohttp, "ClientSession") as sessions:
            client = sessions.return_value.__aenter__.return_value
            response = MagicMock(
                status=200,
                content_type="application/json",
                headers={},
                content_length=None,
            )
            response.content.iter_chunked = chunks
            client.get = MagicMock()
            client.get.return_value.__aenter__.return_value = response
            self.assertEqual(await reader.get(IP, "/status"), LIVE)
            client.get.assert_called_once_with(
                "http://" + IP + "/status", allow_redirects=False
            )
            self.assertFalse(sessions.call_args.kwargs["trust_env"])
            for attr, value in (
                ("status", 302),
                ("content_type", "text/html"),
                ("headers", {"Content-Encoding": "gzip"}),
                ("content_length", reader.LIMIT + 1),
            ):
                with patch.object(response, attr, value), self.assertRaises(ValueError):
                    await reader.get(IP, "/status")

            async def oversized(size):
                for _ in range(reader.LIMIT // size + 1):
                    yield b" " * size

            response.content.iter_chunked = oversized
            with self.assertRaises(ValueError):
                await reader.get(IP, "/status")
            sessions.reset_mock()
            for ip, path in (
                (IP, "/set"),
                ("127.0.0.1", "/status"),
                ("192.168.65.92:8000", "/status"),
            ):
                with self.assertRaises(ValueError):
                    await reader.get(ip, path)
            sessions.assert_not_called()

    async def test_only_supported_advertisements_and_opaque_hints(self):
        for host in (
            "unrelated.local.",
            "device.example.com.",
            "invalid-112233.local.",
            "abc-000000000000.local.",
        ):
            self.assertIsNone(reader.observed(SimpleNamespace(server=host), IP))

        async def service(profiles, local, observe, **kwargs):
            info = SimpleNamespace(server="airgradient_112233445566.local.")
            observe("_http._tcp.local.", info, "opaque", IP)
            return {
                "_http._tcp.local.": {"opaque": IP},
                "_https._tcp.local.": {"additional": IP},
                "_airgradient._tcp.local.": {"family": IP},
            }

        hints = {}
        with (
            patch.object(lan.dns, "browse_many", service),
            patch.object(lan, "responses", AsyncMock(return_value=[])),
        ):
            status, items = await lan.collect([object()], hints)
            self.assertEqual(status, "ready")
            self.assertNotIn(IP, json.dumps(items))
            self.assertNotIn(MAC, json.dumps(items))
            self.assertEqual([x["kind"] for x in items], ["unknown"])
            self.assertEqual(hints[items[0]["id"]]["ip"], IP)
        with (
            patch.object(lan.dns, "browse_many", service),
            patch.object(
                lan,
                "responses",
                AsyncMock(return_value=[("camera", "cam", IP, "WS-Discovery")]),
            ),
        ):
            _, items = await lan.collect([object()], hints)
            self.assertEqual(items[0]["kind"], "camera")
            self.assertFalse(hints)


class Library(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document
    confirm = base.Orders.confirm

    def setUp(self):
        base.Orders.setUp(self)
        self.d.automation = True
        self.a = self.d.adapters
        self.d.discovery.path = self.root / "directory.json"
        self.path = self.root / "http.json"
        self.reader = reader.Reader(self.path)
        self.get = self.enterContext(
            patch.object(reader, "get", AsyncMock(return_value=LIVE))
        )
        self.d.plan.model = AsyncMock(side_effect=ValueError())
        self.a.test = AsyncMock(side_effect=lab.simulate)
        self.a.call = self.call
        self.network()

    def network(self, devices=None, age=0):
        devices = {DEV: target()} if devices is None else devices
        rpc.save(self.path, {"at": time.monotonic() - age, "targets": devices})
        rpc.save(
            self.d.discovery.path,
            {
                "status": "ready",
                "at": time.monotonic(),
                "items": [
                    {"kind": "unknown", "id": ident, "via": "mDNS"} for ident in devices
                ],
            },
        )

    async def call(self, service, op, **kw):
        self.assertEqual(service, "sensor")
        return await self.reader.request(op, kw)

    async def req(self, verb, **kwargs):
        return await self.d.dispatch(
            P, self.s, {"action": "adapter", "verb": verb, "value": kwargs}
        )

    async def save(self, ident=DEV):
        await self.confirm(
            await self.d.dispatch(
                P,
                self.s,
                {
                    "action": "discovery",
                    "verb": "save",
                    "value": {"id": ident, "name": "Wetter", "room": "Garten"},
                },
            )
        )

    async def register(self, doc=DOC):
        await self.confirm(await self.req("import", source=json.dumps(doc)))
        await self.a.refresh()
        await self.a.build_next()

    async def trial(self, monitor=False):
        result = self.a.state(P)
        device = next(d for d in result["devices"] if d["id"] == DEV)
        return await self.req(
            "trial", device=DEV, digest=device["current"], monitor=monitor
        )

    def expire_test_interval(self):
        self.reader.last[DEV] -= v.READ_SPACING
        self.a.read_after[P, DEV] -= v.READ_SPACING

    async def test_cooldown_is_per_device_and_never_activates_or_renews_a_grant(self):
        await self.register()
        await self.save()
        await self.confirm(await self.trial())
        self.assertGreater(self.a.state(P)["devices"][0]["retryMs"], 0)
        self.assertEqual(self.a.wait_ms(P, c.digest("other")), 0)
        with self.assertRaises(manager.SensorWait):
            await self.trial(True)
        self.assertFalse(self.a.leases)
        # A restarted web service may not yet know the reader's deadline.
        self.a.read_after.clear()
        with self.assertRaises(manager.SensorWait):
            await self.confirm(await self.trial(True))
        self.get.assert_awaited_once()
        self.assertFalse(self.a.leases or self.a.background_rows())
        self.expire_test_interval()
        self.assertEqual(self.a.state(P)["devices"][0]["retryMs"], 0)
        fresh = await self.trial(True)
        self.assertFalse(self.a.leases)
        await self.confirm(fresh)
        self.assertEqual(self.get.await_count, 2)
        await self.req("stop", device=DEV)
        self.expire_test_interval()
        await self.a.poll()
        self.assertFalse(self.a.leases)
        self.assertEqual(self.get.await_count, 2)

    async def test_default_autodesign_and_reuse_without_network(self):
        self.grant(2)
        self.network({DEV: target("airgradient")})
        await self.a.refresh()
        await self.a.build_next()
        state = self.a.state(P)
        self.assertEqual(len(state["versions"]), 1)
        self.assertIn("47", str(state["versions"][0]["passed"]))
        self.assertNotIn(IP, c.dump(state))
        self.assertNotIn(MAC, c.dump(state))
        self.assertFalse(self.db.execute("SELECT * FROM discovery_labels").fetchall())
        other = c.digest("other")
        self.network(
            {
                DEV: target("airgradient"),
                other: target("airgradient", "192.168.65.93", "aabbccddee77"),
            }
        )
        await self.a.refresh()
        await self.a.build_next()
        self.assertEqual(len(self.a.state(P)["devices"]), 2)
        self.assertEqual(self.a.test.await_count, 1)
        self.assertEqual(self.d.plan.model.await_count, 1)
        self.assertFalse(self.get.called)
        self.assertFalse(self.a.state("anders")["versions"])
        self.assertFalse(self.a.leases)
        self.assertEqual(len(manager.Workshop(self.d).versions(P)), 1)
        with self.assertRaises(ValueError):
            await self.trial()

    async def test_unknown_waits_for_document_then_stage_three_test(self):
        self.grant(3)
        await self.a.refresh()
        await self.a.build_next()
        self.assertIn("fehlt", self.a.state(P)["devices"][0]["status"])
        self.assertFalse(self.d.plan.model.called)
        await self.register()
        with self.assertRaises(ValueError):
            await self.trial()
        await self.save()
        with self.assertRaises(ValueError):
            await self.trial(True)
        with self.assertRaises(ValueError):
            await self.confirm(await self.trial(), "wrong")
        self.assertFalse(self.get.called)
        preview = await self.trial()
        self.assertIn("Einmal lesen", preview["preview"])
        await self.confirm(preview)
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.get.assert_awaited_once_with(IP, "/status")
        self.assertIn("Temperatur 20 °C", self.a.state(P)["devices"][0]["values"])
        self.assertFalse(self.a.leases)
        self.assertFalse(manager.Workshop(self.d).notes)

    async def test_two_projects_ambiguous_never_claim_or_leak(self):
        self.f.sessions["other"] = {"project": "anders"}
        self.network({DEV: target("shellyplusht")})
        await self.a.refresh()
        await self.a.build_next()
        self.assertFalse(self.a.versions(P))
        await self.save()
        await self.a.build_next()
        self.assertTrue(self.a.versions(P))
        self.assertFalse(self.a.state("anders")["devices"])
        self.assertFalse(self.a.versions("anders"))

    async def test_rollback_to_last_verified_version_then_stop(self):
        await self.register()
        await self.save()
        await self.confirm(await self.trial(True))
        self.assertEqual(self.a.leases[P, DEV]["version"]["rev"], 1)
        self.assertIn("Temperatur 20", self.a.spoken(P))
        self.a.notes[P, DEV]["at"] -= 91
        self.assertNotIn("Temperatur", self.a.spoken(P))
        self.expire_test_interval()
        await self.register({**DOC, "path": "/api/status"})
        await self.confirm(await self.trial(True))
        self.assertEqual(self.a.leases[P, DEV]["version"]["rev"], 2)
        self.get.return_value = {**LIVE, "pressure_pa": None}
        self.expire_test_interval()
        self.a.leases[P, DEV]["next"] = 0
        await self.a.poll()
        self.assertEqual(self.a.leases[P, DEV]["version"]["rev"], 1)
        self.assertIn("Rückkehr", self.a.state(P)["devices"][0]["result"])
        # Invalid measurements fail inside the reader. Only it knows when the read began.
        self.assertEqual(self.a.wait_ms(P, DEV), 0)
        self.reader.last[DEV] -= v.READ_SPACING
        self.a.leases[P, DEV]["next"] = 0
        await self.a.poll()
        self.assertFalse(self.a.leases)
        self.assertFalse(self.a.state(P)["devices"][0]["values"])

    async def test_cancel_during_read_and_after_preview(self):
        await self.register()
        await self.save()
        pre = await self.trial(True)
        await self.req("stop", device=DEV)
        with self.assertRaises(ValueError):
            await self.confirm(pre)
        self.assertFalse(self.get.called)

        async def stop(*args):
            self.a.abort(P, DEV)
            return LIVE

        self.get.side_effect = stop
        with self.assertRaises(ValueError):
            await self.confirm(await self.trial(True))
        self.assertFalse(self.a.notes or self.a.leases)

    async def test_changes_of_device_ip_or_policy_invalidate_grants(self):
        await self.register()
        await self.save()
        preview = await self.trial(True)
        self.network({DEV: target(ip="192.168.65.50")})
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertFalse(self.get.called)
        self.assertNotIn(DEV, self.reader.last)
        self.assertEqual(self.a.wait_ms(P, DEV), 0)
        await self.a.refresh()
        await self.confirm(await self.trial(True))
        self.assertGreater(self.a.wait_ms(P, DEV), 0)
        self.grant(4, adapters=0)
        self.assertFalse(self.a.leases or self.a.state(P)["devices"])
        self.grant(4)
        self.assertFalse(self.a.leases)

    async def test_disconnected_stale_and_replaced_while_reading(self):
        await self.register()
        await self.save()

        async def swap(*args):
            self.network({DEV: target(serial="123456789012")})
            return LIVE

        self.get.side_effect = swap
        with self.assertRaises(ValueError):
            await self.confirm(await self.trial(True))
        self.assertFalse(self.a.notes or self.a.leases)
        self.network(age=reader.FRESH + 1)
        await self.a.refresh()
        self.assertFalse(self.a.state(P)["devices"])

    async def test_lab_failure_or_missing_permissions_never_publishes(self):
        self.a.test.return_value = {"passed": 0}
        self.a.test.side_effect = None
        await self.register()
        self.assertFalse(self.a.versions(P))
        self.assertTrue(self.a.defer)
        self.a.defer.clear()

        async def revoke(plan):
            self.grant(1)
            return lab.simulate(plan)

        self.a.test.side_effect = revoke
        await self.a.build_next()
        self.assertFalse(self.a.versions(P))
        self.assertFalse(self.get.called)

    async def test_private_expired_and_emergency(self):
        await self.register()
        await self.save()
        await self.confirm(await self.trial(True))
        self.s["private"] = True
        await self.a.poll()
        self.assertFalse(self.a.leases or self.a.state(P)["devices"])
        self.s["private"] = False
        self.expire_test_interval()
        await self.confirm(await self.trial(True))
        self.s["expiry"] = time.monotonic() - 1
        await self.a.poll()
        self.assertFalse(self.a.leases)
        self.s.pop("expiry")
        self.expire_test_interval()
        await self.confirm(await self.trial(True))
        self.d.initiative.emergency(P)
        self.assertFalse(self.a.leases or self.a.state(P)["devices"])

    async def test_forget_wipe_and_unsupported_targets(self):
        await self.register()
        await self.save()
        await self.confirm(await self.trial(True))
        await self.confirm(
            await self.d.dispatch(
                P,
                self.s,
                {"action": "discovery", "verb": "forget", "value": {"id": DEV}},
            )
        )
        self.assertFalse(self.a.leases or self.a.notes)
        self.network({DEV: dict(target(), ip="127.0.0.1")})
        await self.a.refresh()
        self.assertFalse(self.a.catalog)
        self.d.wipe(P)
        self.assertFalse(self.a.versions(P))
        self.assertNotIn(c.digest("gartenbox"), self.a.documents(P))

    async def test_reject_transport_injection(self):
        for op, params in (
            ("read", {"device": DEV, "url": "http://other"}),
            ("catalog", {"host": IP}),
            ("set", {}),
        ):
            with self.assertRaises(ValueError):
                await self.reader.request(op, params)
        self.assertFalse(self.get.called)


class Web(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = integration.Integration.asyncSetUp
    startpatch = integration.Integration.startpatch
    listen = integration.Integration.listen
    login = integration.Integration.login
    post = integration.Integration.post

    async def test_wait_response_is_distinct_from_an_invalid_measurement(self):
        await self.login()
        with patch.object(self.front.desk.adapters, "request", side_effect=manager.SensorWait(1300)):
            result = await self.post("desk", project="Allgemein", action="adapter", verb="trial", value={})
        self.assertEqual(result.status, 429)
        error = (await result.json())["error"]
        self.assertEqual(error["reason"], "adapterWait")
        self.assertIn("2 s", error["message"])

    async def test_real_model_router_and_authenticated_import(self):
        await self.login()
        doc = v.describe(DOC)
        self.up.message = {
            "content": json.dumps({"mapping": v.fallback(doc)["mapping"]})
        }
        self.assertEqual((await lab.design(self.front.desk.plan, doc))[1], "Regeln")
        speakers.Rig.qualified_selection(self)
        plan, origin = await lab.design(self.front.desk.plan, doc)
        self.assertEqual(origin, "Modell")
        self.assertEqual(plan, v.fallback(doc))
        self.assertTrue(self.up.requests)
        self.assertNotIn("gartenbox", str(self.up.requests))
        result = await self.post(
            "desk",
            project="Allgemein",
            action="adapter",
            verb="import",
            value={"source": json.dumps(DOC)},
        )
        self.assertEqual(result.status, 200)
        pre = await result.json()
        self.assertIn("gartenbox", pre["preview"])
        result = await self.post(
            "desk",
            project="Allgemein",
            action="confirm",
            code=integration.secret("login"),
            token=pre["token"],
        )
        self.assertEqual(result.status, 200)
        self.assertIn(doc, self.front.desk.adapters.documents("Allgemein").values())
        self.assertFalse(self.front.desk.adapters.leases)


class Dialogue(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.001
        self.bypass_signal()

    say = directory.Dialogue.say

    async def test_speaks_only_recent_authorized_values(self):
        self.register(rights=["nodes", "adapterRead"])
        await self.arm()
        self.assertIn(
            "keine frischen", await self.say(1, "Welche Sensorwerte gibt es?")
        )
        self.assertFalse(self.up.requests)

    async def test_denies_without_explicit_speaker_right(self):
        self.register(rights=["nodes"])
        await self.arm()
        with self.assertRaises(ValueError):
            await self.say(1, "Lies die Sensorwerte vor.")
        self.assertFalse(self.up.requests)
