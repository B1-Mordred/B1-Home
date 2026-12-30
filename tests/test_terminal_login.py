"""One-step fixed station registration, isolated from the owner's login and device grants."""

import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import test_terminal_platform as fixed
from app import authority, terminal_gateway
from app.browser_access import Browsers
from app.nodes import catalog
from app.world import stations
from app.world.terminal import Displays

P = fixed.P
LOGIN = dict(project=P, name="werkbank", room="Werkstatt", code="owner")
IP = "192.168.65.2"
CA = "abc123de" * 8
NAME = "jarvis-" + CA[:16] + ".local"
TARGET = NAME + ":8843"


class TerminalLogin(unittest.IsolatedAsyncioTestCase):
    grant = fixed.Fixed.grant
    document = fixed.Fixed.document
    req = fixed.Fixed.req
    save = fixed.Fixed.save
    confirm = fixed.Fixed.confirm
    transport = fixed.Fixed.transport

    def setUp(self):
        fixed.Fixed.setUp(self)
        self.t = self.w.displays
        self.t.enabled = self.w.enabled = True
        self.s["expiry"] = time.monotonic() + 900
        self.f.browsers = Browsers(self.root, self.f.login_key)
        self.addCleanup(self.f.browsers.db.close)
        self.f.session_valid = lambda s: s["expiry"] > time.monotonic() and (
            "browser" not in s or self.f.browsers.valid(s["browser"])
        )

    async def login(self, **changes):
        return await self.t.exchange("login", "", dict(LOGIN, **changes))

    def assert_unpaired(self):
        self.assertFalse(self.t.clients)
        self.assertFalse(self.t.requests)
        self.assertFalse(self.t.waiting)
        self.assertFalse(self.db.execute("SELECT 1 FROM world_stations").fetchone())

    async def test_one_code_registers_only_a_station_in_the_selected_project(self):
        before = self.d.policy.view(P)
        self.f.sessions.update(device=dict(self.s), other=dict(self.s, project="Anderes"))
        result = await self.login()
        self.assertTrue(result["fixed"])
        token = result["token"]
        digest = catalog.digest(token.encode())
        row = self.t.clients[digest]
        self.assertIs(row["s"], self.s)
        self.assertEqual((row["p"], row["name"], row["room"]), (P, "werkbank", "Werkstatt"))
        self.assertFalse(row["talk"] or row["camera"])
        self.assertNotIn("code", row)
        self.assertNotIn("deskPending", self.s)
        self.assertFalse(self.t.waiting or self.t.requests or self.t.focus)
        self.assertEqual(set(self.f.sessions), {"sid", "device", "other"})
        self.assertEqual(self.d.policy.view(P), before)
        self.assertFalse(self.f.browsers.db.execute("SELECT 1 FROM device_permissions").fetchone())
        stored, = self.db.execute("SELECT * FROM world_stations")
        self.assertIn(digest, tuple(stored))
        for secret in (token, LOGIN["code"]):
            self.assertNotIn(secret, str(tuple(stored)))
        poll = await self.t.exchange("poll", token, {})
        self.assertIsNone(poll["view"])
        self.assertFalse(poll.get("feed") or poll.get("talk") or poll.get("handsfree"))
        self.assertEqual(poll["station"]["room"], LOGIN["room"])

    async def test_unavailable_or_ambiguous_project_never_falls_back_to_another_browser(self):
        for sessions in (
            {}, {"device": self.s}, {"one": self.s, "two": dict(self.s)},
            {"other": dict(self.s, project="Anderes")}, {"expired": dict(self.s, expiry=0)},
            {"private": dict(self.s, private=True)}, {"revoked": dict(self.s, browser="b" * 64)},
        ):
            with self.subTest(sessions=list(sessions)), patch.dict(self.f.sessions, sessions, clear=True):
                with self.assertRaises(ValueError):
                    await self.login()
                self.assert_unpaired()

    async def test_no_project_guessing_and_no_client_selected_privileges(self):
        for changes in (dict(project=""), dict(project="Anderes"), dict(name="../station"),
                        dict(talk=True), dict(camera=True), dict(fixed=False), dict(minutes=60),
                        dict(request="replacement"), dict(profile="full"), dict(target=TARGET)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                await self.login(**changes)
        self.assert_unpaired()

    async def test_login_accepts_only_an_unpaired_request_with_explicit_text_fields(self):
        for field in LOGIN:
            missing = LOGIN.copy()
            del missing[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                await self.t.exchange("login", "", missing)
        for code in (False, None, [], {}, "x" * 257):
            with self.assertRaises(ValueError):
                await self.login(code=code)
        with self.assertRaises(ValueError):
            await self.t.exchange("login", "previous-token", LOGIN.copy())
        self.assert_unpaired()

    async def test_owner_registration_does_not_open_workspace(self):
        self.grant(4, terminals=0, world=0, memory=0)
        limits = self.d.policy.view(P)
        result = await self.login()
        state = await self.t.exchange("poll", result["token"], {})
        self.assertTrue(state["locked"])
        self.assertIsNone(state["view"])
        self.assertFalse(self.t.clients)
        info = await self.req("view")
        self.assertTrue(info["terminalSetup"])
        self.assertNotIn("graph", info)
        self.assertEqual(len(info["stations"]), 1)
        self.assertEqual(self.d.policy.view(P), limits)
        with self.assertRaises(ValueError):
            await self.req("repair")

    async def test_fixed_station_ceilings_privacy_and_emergency(self):
        self.grant(3)
        with self.assertRaises(ValueError):
            await self.login()
        self.grant(4)
        for obj, attr, value in ((self.f, "remote", True), (self.d.policy, "stopped", True),
                                 (self.d.policy, "maximum", 3), (self.t, "enabled", False)):
            with self.subTest(attr=attr), patch.object(obj, attr, value), self.assertRaises(ValueError):
                await self.login()
        self.assert_unpaired()

    async def test_bad_attempts_cannot_be_reset_by_changing_station_name(self):
        for index in range(8):
            with self.assertRaises(ValueError):
                await self.login(name=f"panel{index}", code="wrong")
        with self.assertRaises(ValueError):
            await self.login()
        self.assert_unpaired()

    async def test_existing_local_lockout_is_respected_and_never_cleared(self):
        failures = [time.monotonic()] * 8
        self.f.fails.extend(failures)
        with self.assertRaises(ValueError):
            await self.login()
        self.assertEqual(list(self.f.fails), failures)
        self.assert_unpaired()
        self.f.fails.clear()
        self.f.fails.extend(stamp - 61 for stamp in failures)
        self.assertTrue((await self.login())["fixed"])
        self.assertFalse(self.f.fails)

    async def test_success_does_not_clear_local_failure_history(self):
        with self.assertRaises(ValueError):
            authority.credentials(self.f, "wrong")
        failures = list(self.f.fails)
        await self.login()
        self.assertEqual(list(self.f.fails), failures)

    async def test_restart_requires_current_owner_and_revocation_invalidates_the_old_token(self):
        token = (await self.login())["token"]
        await self.t.close()
        self.t = self.w.displays = Displays(self.w)
        self.t.enabled = True
        with patch.dict(self.f.sessions, {}, clear=True):
            self.assertTrue((await self.t.exchange("poll", token, {}))["locked"])
        self.assertIsNone((await self.t.exchange("poll", token, {}))["view"])
        self.w.halt(P, "disconnect", LOGIN["name"])
        with self.assertRaises(KeyError):
            await self.t.exchange("poll", token, {})
        self.assert_unpaired()
        fresh = (await self.login())["token"]
        self.assertNotEqual(fresh, token)
        self.grant(4, terminals=3)
        self.grant(4)
        self.assertTrue((await self.t.exchange("poll", fresh, {}))["locked"])

    async def test_old_station_and_both_existing_pairing_paths_survive(self):
        code = (await self.save("pair", **fixed.PAIR, fixed=True))["pair"]
        old = (await self.t.exchange("pair", "", dict(code=code)))["token"]
        with self.assertRaises(ValueError):
            await self.login(room="Anderer Raum")
        request = await self.t.exchange("request", "", {})
        await self.save("pair", **dict(fixed.PAIR, name="zweites", request=request["label"]))
        fresh = (await self.login(name="drittes"))["token"]
        claimed = await self.t.exchange("claim", request["token"], {})
        self.assertFalse(claimed["fixed"])
        self.assertEqual(len({old, fresh, claimed["token"]}), 3)
        self.assertEqual((await self.t.exchange("poll", old, {}))["station"]["room"], fixed.PAIR["room"])
        await self.t.exchange("close", fresh, {})
        self.assertEqual([x["name"] for x in stations.inventory(self.w, P)], [fixed.PAIR["name"]])

    async def test_login_respects_existing_capacity_including_pending_pairs(self):
        for index in range(16):
            await self.save("pair", **dict(fixed.PAIR, name=f"panel{index}"))
        with self.assertRaises(ValueError):
            await self.login()
        self.assertEqual(len(self.t.waiting), 16)
        self.assertFalse(stations.inventory(self.w, P))


class TerminalLoginGateway(unittest.IsolatedAsyncioTestCase):
    """Call the route and origin guard without listening sockets or certificate files."""

    async def send(self, *, host=TARGET, origin="https://" + TARGET, secure=True,
                   target=TARGET, ca=CA, name=NAME, op="login", status=200, bearer="", body=None, cookie=""):
        with patch.object(terminal_gateway.terminal_downloads, "install"):
            app = terminal_gateway.app(IP, name=name, ca=ca)
        handler, = [r.handler for r in app.router.routes()
                    if r.method == "POST" and r.resource.canonical == "/view/{op}"]
        data = dict(LOGIN) if op == "login" else dict(code="single-use")
        if target is not None:
            data["target"] = target
        raw = json.dumps(data).encode() if body is None else body
        headers = {"Host": host, "Content-Type": "application/json", "X-View": bearer}
        if origin is not None:
            headers["Origin"] = origin
        request = SimpleNamespace(
            method="POST", host=host, headers=headers, match_info={"op": op}, cookies={"__Host-b1view": cookie} if cookie else {},
            content_type="application/json", content_length=len(raw), secure=secure,
            scheme="https" if secure else "http", path="/view/" + op,
            read=AsyncMock(return_value=raw), json=AsyncMock(return_value=data),
        )
        self.upstream = MagicMock()
        result = dict(token="synthetic-station-token", name="werkbank", fixed=True)
        self.upstream.post.return_value.__aenter__.return_value = SimpleNamespace(
            status=status, json=AsyncMock(return_value=result)
        )
        with (patch.object(terminal_gateway.aiohttp, "UnixConnector"),
              patch.object(terminal_gateway.aiohttp, "ClientSession") as client):
            client.return_value.__aenter__.return_value = self.upstream
            response = await app.middlewares[0](request, handler)
        for prepare in app.on_response_prepare:
            await prepare(request, response)
        return response

    async def test_personal_text_requires_paired_https_and_origin(self):
        params = dict(op="personal", body=b'{"action":"status"}', bearer="@paired", cookie="paired")
        for change in (dict(secure=False), dict(bearer="raw"), dict(cookie=""),
                       dict(origin=None), dict(body=b" " * 4097)):
            with self.subTest(change=list(change)):
                self.assertEqual((await self.send(**(params | change))).status, 403)
                self.upstream.post.assert_not_called()
        self.assertEqual((await self.send(**params)).status, 200)
        self.assertEqual(self.upstream.post.call_args.kwargs["headers"]["X-View"], "paired")

    async def test_canonical_https_target_only_and_http_only_station_cookie(self):
        response = await self.send()
        self.assertEqual(response.status, 200)
        self.upstream.post.assert_called_once()
        (url,), options = self.upstream.post.call_args
        self.assertEqual(url, "http://local/login")
        self.assertFalse(options["allow_redirects"])
        payload = options["json"] if "json" in options else json.loads(options["data"])
        self.assertEqual(payload, LOGIN)
        self.assertNotIn(LOGIN["code"], str(options["headers"]))
        self.assertEqual(json.loads(response.body)["token"], "@paired")
        self.assertNotIn(b"synthetic-station-token", response.body)
        self.assertNotIn(LOGIN["code"].encode(), response.body)
        self.assertEqual(set(response.cookies), {"__Host-b1view"})
        cookie = response.cookies["__Host-b1view"]
        self.assertEqual(cookie.value, "synthetic-station-token")
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual((cookie["samesite"], cookie["path"]), ("Strict", "/"))
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_wrong_origin_target_or_transport_never_forwards_a_code(self):
        address = IP + ":8843"
        for changes in (dict(host=address, origin="https://" + address, target=address),
                        dict(origin="https://" + address), dict(origin=None), dict(secure=False),
                        dict(target=None), dict(target=NAME), dict(target=NAME + ":8844"),
                        dict(target="jarvis-0123456789abcdef.local:8843"),
                        dict(bearer="@paired"), dict(body=b"[]"), dict(body=b"{"),
                        dict(body=json.dumps(dict(LOGIN, target=TARGET, room="X" * 2048)).encode())):
            with self.subTest(changes=changes):
                response = await self.send(**changes)
                self.assertEqual(response.status, 403)
                self.upstream.post.assert_not_called()
                self.assertFalse(response.cookies)

    async def test_missing_or_unrelated_ca_blocks_login_but_preserves_legacy_ip_pairing(self):
        for ca in ("", "b" * 64):
            with self.subTest(ca=ca):
                response = await self.send(ca=ca)
                self.assertEqual(response.status, 403)
                self.upstream.post.assert_not_called()
        address = IP + ":8843"
        response = await self.send(host=address, origin="https://" + address, op="pair",
                                   target=None, ca="", name="")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.body)["token"], "@paired")

    async def test_denial_does_not_set_a_cookie_or_expose_login_details(self):
        response = await self.send(status=403)
        self.assertEqual(response.status, 403)
        self.assertEqual(json.loads(response.body), {})
        self.assertFalse(response.cookies)
