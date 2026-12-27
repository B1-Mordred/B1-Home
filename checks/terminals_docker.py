"""Validate the LAN listener and the narrow Unix link under Docker --network none."""

import ssl
import tempfile
import unittest
from pathlib import Path

from aiohttp import ClientSession, web

from app.nodes.gate import certificates
from app.terminal_gateway import app


class Gateway(unittest.IsolatedAsyncioTestCase):
    async def test_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            host = "192.168.65.2"
            root = Path(tmp)
            socket = tmp + "/view"
            ca, _ = certificates(root, host)
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(root / "server.crt", root / "server.key")
            client = ssl.create_default_context(cadata=ca)
            requests = []

            async def accept(req):
                requests.append(
                    (req.path, req.headers.get("X-View"), req.headers.get("Cookie"), await req.json())
                )
                if req.path in ("/request", "/claim"):
                    return web.json_response({"token":"pending-ticket" if req.path=="/request" else "new-device"})
                return web.json_response({"view": None})

            local = web.Application()
            local.router.add_post("/{op}", accept)
            inside = web.AppRunner(local)
            outside = web.AppRunner(app(host, socket))
            await inside.setup()
            await outside.setup()
            try:
                await web.UnixSite(inside, socket).start()
                await web.TCPSite(outside, "127.0.0.1", 0, ssl_context=server).start()
                base = "https://127.0.0.1:" + str(outside.addresses[0][1])
                headers = {
                    "Host": host + ":8843",
                    "Origin": "https://" + host + ":8843",
                    "Cookie": "sid=owner",
                    "X-View": "display",
                }
                async with ClientSession() as http:
                    for url in ("/", "/terminal.js", "/terminal.css", "/mic.js", "/ring.js",
                                "/model_view.js", "/surfaces.css", "/model.js"):
                        async with http.get(base + url, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status, 200)
                            self.assertEqual(r.headers["Cache-Control"], "no-store")
                            self.assertTrue(await r.read())
                    for url in ("/workspaces.js", "/desk.js", "/viewer.js", "/ui.js", "/api/desk"):
                        async with http.get(base + url, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status, 404)
                    for url, change, code in (
                        ("/api/desk", {}, 404),
                        ("/view/desk", {}, 403),
                        ("/view/house", {}, 403),
                        ("/view/feed", {}, 403),
                        ("/view/roomStop", {"Origin": "https://wrong"}, 403),
                        ("/view/poll", {"Origin": "https://wrong"}, 403),
                        ("/view/poll", {"Host": "wrong"}, 403),
                        ("/view/poll", {}, 200),
                        ("/view/roomStop", {}, 200),
                    ):
                        async with http.post(
                            base + url, json={}, headers={**headers, **change}, ssl=client
                        ) as r:
                            self.assertEqual(r.status, code)
                    self.assertEqual(
                        requests, [("/poll", "display", None, {}), ("/roomStop", "display", None, {})]
                    )
                    for op, marker, name, secret in (
                        ("request", "", "__Host-b1request", "pending-ticket"),
                        ("claim", "@pending", "__Host-b1view", "new-device"),
                    ):
                        async with http.post(base + "/view/" + op, json={},
                                             headers={**headers, "X-View": marker}, ssl=client) as r:
                            self.assertEqual(r.status, 200)
                            self.assertNotIn(secret, await r.text())
                            cookie = r.cookies[name]
                            self.assertTrue(cookie["secure"] and cookie["httponly"])
                            self.assertEqual(cookie["samesite"], "Strict")
                            headers["Cookie"] = name + "=" + cookie.value
                    self.assertEqual(requests[-1], ("/claim", "pending-ticket", None, {}))
                    async with http.post(base + "/view/wake", json={"clip": "test"},
                                         headers={**headers, "X-View": "@paired"}, ssl=client) as r:
                        self.assertEqual(r.status, 200)
                    self.assertEqual(requests[-1], ("/wake", "new-device", None, {"clip":"test"}))
                    async with http.post(base + "/view/cue", json={"cue": "once"},
                                         headers={**headers, "X-View": "@paired"}, ssl=client) as r:
                        self.assertEqual(r.status, 200)
                    self.assertEqual(requests[-1], ("/cue", "new-device", None, {"cue": "once"}))
            finally:
                await outside.cleanup()
                await inside.cleanup()


if __name__ == "__main__":
    unittest.main()
