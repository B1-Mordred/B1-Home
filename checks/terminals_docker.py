"""Validate the LAN listener and the narrow Unix link under Docker --network none."""

import asyncio
import importlib.util
import hashlib
from types import SimpleNamespace
import io
import ssl
import socket as network
import zipfile
import tempfile
import unittest
from pathlib import Path

from aiohttp import ClientSession, web

from app.nodes.gate import certificates
from app.terminal_gateway import app, identity
from app import terminal_lan as lan
from app import terminal_downloads as downloads


def load_room():
    spec = importlib.util.spec_from_file_location("room", downloads.ROOT/"terminals/desktop/room.py")
    room = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(room)
    return room


class Gateway(unittest.IsolatedAsyncioTestCase):
    def test_select_one_lan_and_service(self):
        def nic(name, address):
            return SimpleNamespace(name=name, ips=[SimpleNamespace(ip=address, network_prefix=24)])
        adapters = [nic("docker0", "172.17.0.1"), nic("eth0", "192.168.65.2"),
                    nic("tun0", "10.0.0.1"), nic("eth2", "203.0.113.1")]
        self.assertEqual(lan.select(adapters), ("eth0","192.168.65.2"))
        adapters.append(nic("wlan0", "10.0.1.1"))
        self.assertIsNone(lan.select(adapters))
        self.assertEqual(lan.select(adapters, "wlan0"), ("wlan0","10.0.1.1"))
        self.assertIsNone(lan.select(adapters, "eth0", "10.0.1.1"))
        self.assertIsNone(lan.select(adapters, "eth2"))
        name = "jarvis-0123456789abcdef.local"
        info = lan.service_info(name, "192.168.65.2")
        self.assertEqual(info.server, name + ".")
        self.assertEqual(info.name, name[:-6]+"._b1-jarvis._tcp.local.")
        self.assertEqual(info.port, 8843)
        self.assertEqual(info.properties, {b"v": b"1"})
        for invalid in ("example.org", "jarvis-1234.local", "a." + name):
            with self.assertRaises(ValueError):
                lan.service_info(invalid, "192.168.65.2")

    async def test_discovery_tls_relay_dhcp_and_legacy(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ip = "192.168.65.2"
                if legacy:
                    old_ca, _ = certificates(root, ip)
                public = root / "public.crt"
                context, name, digest = identity(root, ip, publish=public)
                base = root / "discovery" if legacy else root
                ca = (base / "ca.crt").read_text()
                self.assertEqual(public.read_text(), ca)
                self.assertEqual(name, "jarvis-" + hashlib.sha256(ca.encode()).hexdigest()[:16] + ".local")
                new_ip = "192.168.65.99"
                context, new_name, new_digest = identity(root, new_ip)
                self.assertEqual((new_name, new_digest), (name, digest))
                self.assertEqual(downloads.release_name("JARVIS.apk", ip, digest),
                                 downloads.release_name("JARVIS.apk", new_ip, digest))
                socket = root / "https.sock"
                server = web.AppRunner(app(ip, ca=digest, name=name, ca_path=public))
                await server.setup()
                await web.UnixSite(server, str(socket), ssl_context=context).start()
                sessions = set()
                async def forward(reader, writer):
                    await lan.relay(reader, writer, sessions, str(socket))

                proxy = await asyncio.start_server(forward, "127.0.0.1", 0)
                port = proxy.sockets[0].getsockname()[1]
                async with proxy, ClientSession() as http:
                    url = f"https://127.0.0.1:{port}"
                    # Route the real desktop TLS probe through the loopback relay.
                    # DNS and routing are fixtures. SNI, trust and HTTP remain real.
                    room = load_room()
                    def route(target, timeout):
                        self.assertEqual(target, (new_ip, 8843))
                        return network.create_connection(("127.0.0.1", port), timeout=timeout)
                    room.socket = SimpleNamespace(
                        AF_INET=network.AF_INET, SOCK_STREAM=network.SOCK_STREAM,
                        getaddrinfo=lambda *args: [(None,None,None,None,(ip,8843)) for ip in ("8.8.8.8",new_ip)],
                        create_connection=route)
                    _, trust = room.certificate(base, digest)
                    leaf = await asyncio.to_thread(room.probe, name, trust)
                    self.assertEqual(leaf, ssl.PEM_cert_to_DER_cert((base/"server.crt").read_text()))
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        await asyncio.to_thread(room.probe, name, ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
                    authority = name + ":8843"
                    tls = dict(ssl=ssl.create_default_context(cadata=ca), server_hostname=name)
                    # Check the DNS identity with the strict OpenSSL policy even on Python 3.12.
                    tls["ssl"].verify_flags |= ssl.VERIFY_X509_STRICT
                    async with http.get(url+"/.well-known/b1-terminal",
                                        headers={"Host":authority}, **tls) as r:
                        self.assertEqual(r.status, 200)
                        self.assertEqual(await r.json(), dict(service="b1-jarvis", version=1, name=name))
                        self.assertFalse(r.cookies)
                    async with http.post(url+"/view/pair",headers={"Host":authority,
                                         "Origin":"https://"+ip+":8843"},json={},**tls) as r:
                        self.assertEqual(r.status,403)
                    async with http.get(url+"/",headers={"Host":"wrong.local:8843"},**tls) as r:
                        self.assertEqual(r.status,403)
                    async with http.get(url+"/terminal-apps/index.json",headers={"Host":authority},**tls) as r:
                        self.assertEqual(r.headers["X-B1-Terminal"], name)
                        self.assertEqual(r.headers["X-B1-Terminal-CA"], digest)
                        listing = await r.json()
                    for filename in downloads.DESKTOP:
                        async with http.get(url+downloads.PREFIX+filename,
                                            headers={"Host":authority}, **tls) as r:
                            self.assertEqual(r.status, 200)
                            package = await r.read()
                            self.assertEqual(hashlib.sha256(package).hexdigest(), listing[filename]["sha256"])
                        with zipfile.ZipFile(io.BytesIO(package)) as archive:
                            entry = "installieren.sh" if "Debian" in filename else "Installieren.cmd"
                            self.assertEqual(set(archive.namelist()), {
                                "terminals/desktop/ca.crt", "terminals/desktop/room.py", entry,
                                "Anleitung.md", *("terminals/" + f for f in downloads.KITS[filename])})
                            self.assertEqual(archive.read("terminals/desktop/ca.crt"), ca.encode())
                            self.assertIn(digest.encode(), archive.read(entry))
                            self.assertIn(name.encode(), archive.read(entry))
                            self.assertNotIn(b"PRIVATE KEY", archive.read("terminals/desktop/ca.crt"))
                    async with http.get(url+"/", ssl=ssl.create_default_context(cadata=old_ca if legacy else ca),
                                        server_hostname=ip, headers={"Host":ip+":8843"}) as r:
                        self.assertEqual(r.status,200)
                    with self.assertRaises(ssl.SSLError):
                        await asyncio.open_connection("127.0.0.1", port, ssl=tls["ssl"],
                                                      server_hostname="jarvis-0000000000000000.local")
                await server.cleanup()
                await asyncio.sleep(.05)
                self.assertFalse(sessions)

    async def test_public_ca_boundary_and_install(self):
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            address = "192.168.65.2"
            public = root / "public.crt"
            _, name, digest = identity(root, address, publish=public)
            pem = public.read_bytes()
            # Simulate the web container with access only to the public file.
            async def desktop(available):
                site = web.Application()
                downloads.install(site, address, digest, root, ca_path=public)
                async with TestClient(TestServer(site)) as client:
                    index = await client.get(downloads.PREFIX+"index.json")
                    files = await index.json()
                    self.assertEqual(index.headers["X-B1-Terminal-CA"], digest if available else "")
                    for item in downloads.DESKTOP:
                        self.assertEqual(item in files, available)
                        response = await client.get(downloads.PREFIX+item)
                        self.assertEqual(response.status, 200 if available else 404)
                        if available:
                            with zipfile.ZipFile(io.BytesIO(await response.read())) as archive:
                                self.assertEqual(archive.read("terminals/desktop/ca.crt"), pem)
                    self.assertEqual((await client.get(downloads.PREFIX+"ca.crt")).status, 404)
            await desktop(True)
            public.unlink()
            await desktop(False)
            public.symlink_to(root/"ca.crt")
            await desktop(False)
            public.unlink()
            other = root/"other"
            other.mkdir()
            identity(other, address, publish=public)
            await desktop(False)
            room = load_room()
            dest = root/"sites"
            (root/"room.py").write_bytes(Path(room.__file__).read_bytes())
            self.assertFalse(room.install(root, dest, name, digest, lambda *_: False))
            self.assertFalse(dest.exists())
            self.assertTrue(room.install(root, dest, name, digest, lambda *_: True))
            self.assertTrue(room.install(root, dest, name, digest, lambda *_: self.fail("repeat prompt")))
            self.assertEqual(set(p.name for p in (dest/digest).iterdir()), {"ca.crt","room.py"})
            self.assertEqual(room.certificate(dest/digest, digest)[1].cert_store_stats()["x509_ca"], 1)
            with self.assertRaises(ValueError):
                room.install(other, dest, name, digest, lambda *_: True)
            for bad in (pem+pem, pem+(root/"server.key").read_bytes(),
                        (root/"server.crt").read_bytes(), b"x" * 17000):
                public.write_bytes(bad)
                with self.assertRaises((ValueError, ssl.SSLError)):
                    downloads.read_ca(public)
                (dest/digest/"ca.crt").write_bytes(bad)
                with self.assertRaises((ValueError, ssl.SSLError)):
                    room.certificate(dest/digest, hashlib.sha256(bad).hexdigest())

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
                if req.path == "/pair":
                    return web.json_response({"token":"fixed-device", "fixed":True})
                if req.path == "/poll" and req.headers.get("X-View") == "fixed-device":
                    return web.json_response({"view":None, "fixed":True})
                if req.path in ("/request", "/claim"):
                    return web.json_response({"token":"pending-ticket" if req.path=="/request" else "new-device"})
                return web.json_response({"view": None})

            local = web.Application()
            local.router.add_post("/{op}", accept)
            inside = web.AppRunner(local)
            outside = web.AppRunner(app(host, socket, ca="test-ca", downloads=root))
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
                    for url in ("/", "/terminal.js", "/terminal.css", "/mic.js", "/ring.js", "/model_view.js", "/surfaces.css", "/model.js",
                                "/terminal.start.js", "/terminal.downloads.js", "/terminal.svg", "/terminal.sw.js", "/terminal.webmanifest"):
                        async with http.get(base + url, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status, 200)
                            self.assertEqual(r.headers["Cache-Control"], "no-store")
                            self.assertTrue(await r.read())
                    for url in ("/workspaces.js", "/desk.js", "/viewer.js", "/ui.js", "/api/desk"):
                        async with http.get(base + url, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status, 404)
                    # Only the named downloads are public. The request never reaches B1's socket.
                    public = base + downloads.PREFIX
                    async with http.get(public+"index.json", headers=headers, ssl=client) as r:
                        self.assertEqual(r.status, 200)
                        packages = await r.json()
                        self.assertEqual(set(packages), set(downloads.KITS))
                    for name, entries in downloads.KITS.items():
                        async with http.get(public+name, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status, 200)
                            self.assertIn("attachment;",r.headers["Content-Disposition"])
                            self.assertIn(name,r.headers["Content-Disposition"])
                            data = await r.read()
                            self.assertEqual(hashlib.sha256(data).hexdigest(),packages[name]["sha256"])
                            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                                allowed = {"terminals/"+entry for entry in entries} | {"Anleitung.md"}
                                if name == "JARVIS-Windows.zip":
                                    allowed.add("Installieren.cmd")
                                    self.assertIn(host.encode(),archive.read("Installieren.cmd"))
                                if name == "JARVIS-Debian.zip":
                                    allowed.add("installieren.sh")
                                    self.assertIn(host.encode(),archive.read("installieren.sh"))
                                self.assertEqual(set(archive.namelist()),allowed)
                    for name in ("server.key","ca.crt","JARVIS.apk","JARVIS-Android.zip",
                                 "station.local.h","firmware.bin","index.json/"):
                        async with http.get(public+name, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status, 404)
                    original = root / downloads.release_name("JARVIS.apk",host,"different-ca")
                    with zipfile.ZipFile(original, "w") as archive:
                        archive.writestr("AndroidManifest.xml",b"fixture")
                        archive.writestr("classes.dex",b"sample")
                    current = root / downloads.release_name("JARVIS.apk",host,"test-ca")
                    current.symlink_to(original)
                    for name in ("JARVIS.apk", "JARVIS-Android.zip"):
                        async with http.get(public+name, headers=headers, ssl=client) as r:
                            self.assertEqual(r.status,404)
                    current.unlink()
                    original.rename(current)
                    async with http.get(public+"JARVIS.apk", headers=headers, ssl=client) as r:
                        self.assertEqual(r.status,200)
                        self.assertEqual(r.content_type,"application/vnd.android.package-archive")
                        self.assertEqual(await r.read(),current.read_bytes())
                    async with http.get(public+"index.json", headers=headers, ssl=client) as r:
                        catalog = await r.json()
                    async with http.get(public+"JARVIS-Android.zip", headers=headers, ssl=client) as r:
                        self.assertEqual(r.status, 200)
                        self.assertEqual(r.content_type, "application/zip")
                        self.assertEqual(r.headers["Cache-Control"], "no-store")
                        payload = await r.read()
                    self.assertEqual(catalog["JARVIS-Android.zip"], {
                        "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()})
                    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                        self.assertEqual(archive.namelist(), ["JARVIS.apk"])
                        self.assertEqual(archive.read("JARVIS.apk"), current.read_bytes())
                    current.write_bytes(b"broken")
                    async with http.get(public+"JARVIS-Android.zip", headers=headers, ssl=client) as r:
                        self.assertEqual(r.status, 404)
                    async with http.get(public+"index.json", headers=headers, ssl=client) as r:
                        self.assertFalse({"JARVIS.apk", "JARVIS-Android.zip"}.intersection(await r.json()))
                    self.assertFalse(requests)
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
                    async with http.post(base+"/view/pair", json={"code":"one-use"}, headers=headers, ssl=client) as r:
                        self.assertEqual(await r.json(), {"token":"@paired", "fixed":True})
                        auth = r.cookies["__Host-b1view"]
                        self.assertEqual(str(auth["max-age"]), "31536000")
                        self.assertTrue(auth["httponly"] and auth["secure"])
                    headers.update({"Cookie":"__Host-b1view=fixed-device","X-View":"@paired"})
                    async with http.post(base+"/view/poll", json={}, headers=headers, ssl=client) as r:
                        self.assertNotIn("fixed-device", await r.text())
                        self.assertEqual(r.cookies["__Host-b1view"].value, "fixed-device")
                    async with http.post(base+"/view/close", json={}, headers=headers, ssl=client) as r:
                        self.assertEqual(str(r.cookies["__Host-b1view"]["max-age"]), "0")
                    await inside.shutdown()
                    Path(socket).unlink(missing_ok=True)
                    async with http.post(base+"/view/poll", json={}, headers=headers, ssl=client) as r:
                        self.assertEqual(r.status, 503)
                        self.assertNotIn("__Host-b1view", r.cookies)
            finally:
                await outside.cleanup()
                await inside.cleanup()


if __name__ == "__main__":
    unittest.main()
