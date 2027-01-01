"""Chromium · workspace and activity-specific cards, no external traffic."""

import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import async_playwright, expect

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration


class TerminalLogin(unittest.IsolatedAsyncioTestCase):
    async def test_personal_terminal_commands_lock_expiry_and_late_reply(self):
        import asyncio
        from app.terminal_gateway import PUBLIC

        static = Path(__file__).resolve().parents[1] / "app" / "static"
        origin = "https://jarvis-0123456789abcdef.local:8843"
        assets = {origin + path: static / file for path, file in PUBLIC.items()}
        state = dict(view=None, station=dict(name="werkbank", room="Werkstatt"), fixed=True,
                     profile="full", talk=True, personal=False, unlocked=False, remaining=0)
        pin, command = "05162738", "Welche Aufgaben habe ich?"
        calls, errors = [], []
        waiting, release = asyncio.Event(), asyncio.Event()

        async def offline(route):
            req = route.request
            if pin in req.url or pin in str(req.headers):
                errors.append("Code außerhalb des Anfragekörpers")
            if req.method == "GET" and req.url in assets:
                return await route.fulfill(path=assets[req.url])
            if req.method == "POST" and req.headers.get("x-view") == "@paired":
                data = req.post_data_json
                if req.url == origin + "/view/poll" and pin not in str(data) and command not in str(data):
                    return await route.fulfill(json=state)
                if req.url == origin + "/view/personal":
                    calls.append(data)
                    if data == dict(action="unlock", pin=pin):
                        state.update(unlocked=True, remaining=899, personalRevision="synthetic")
                        return await route.fulfill(json=dict(unlocked=True, remaining=899, revision="synthetic"))
                    if data == dict(action="lock"):
                        state.update(unlocked=False, remaining=0)
                        return await route.fulfill(json=dict(unlocked=False))
                    if state["unlocked"] and data == dict(action="command", text=command, revision="synthetic"):
                        return await route.fulfill(json=dict(text="Aufgabe <b>Probe</b>"))
                    if state["unlocked"] and data == dict(action="command", text="Raumstatus", revision="synthetic"):
                        waiting.set()
                        await release.wait()
                        return await route.fulfill(json=dict(text="Verspätete Antwort", screen="options"))
            errors.append((req.method, req.url))
            await route.abort()

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(service_workers="block", viewport={"width": 360, "height": 780})
                page.set_default_timeout(12000)
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.add_init_script('localStorage.setItem("b1.paired","1")')
                await page.route("**/*", offline)
                await page.goto(origin + "/")
                await page.wait_for_selector('#status:has-text("Festgerät")')
                self.assertFalse(await page.is_visible("#personalPanel"))
                state["personal"] = True
                await page.evaluate("window.dispatchEvent(new Event('online'))")
                await page.click("#personalPanel summary")
                self.assertEqual(await page.get_attribute("#personalCode", "type"), "password")
                self.assertEqual(await page.get_attribute("#personalCode", "autocomplete"), "off")
                for expire in (False, True):
                    await page.fill("#personalCode", pin[:4] + " " + pin[4:] if expire else pin)
                    self.assertEqual(await page.eval_on_selector("#personalUnlock",
                        "f=>{f.requestSubmit();return f.querySelector('input').value}"), "")
                    await page.wait_for_selector("#personalText")
                    await page.fill("#personalText", command)
                    await page.press("#personalText", "Enter")
                    await page.wait_for_selector('#personalStatus:has-text("Aufgabe")')
                    self.assertEqual(await page.inner_text("#personalStatus"), "Aufgabe <b>Probe</b>")
                    self.assertEqual(await page.input_value("#personalText"), "")
                    self.assertTrue(await page.evaluate("document.body.scrollWidth <= innerWidth"))
                    if expire:
                        await page.fill("#personalText", "Privater Entwurf")
                        state["remaining"] = 0
                        await page.evaluate("window.dispatchEvent(new Event('online'))")
                    else:
                        await page.fill("#personalText", "Raumstatus")
                        await page.eval_on_selector("#personalCommand",
                            "f=>{window.late=f.onsubmit(new Event('submit',{cancelable:true}))}")
                        await asyncio.wait_for(waiting.wait(), timeout=12)
                        await page.click("#personalLock")
                    await page.wait_for_selector("#personalLock", state="hidden")
                    self.assertEqual(calls[-1], {"action": "lock"})
                    if not expire:
                        release.set()
                        await page.evaluate("window.late")
                        await page.set_viewport_size({"width": 1024, "height": 720})
                    self.assertTrue(await page.is_visible("#personalCode"))
                    self.assertEqual(await page.input_value("#personalText"), "")
                    self.assertEqual(await page.text_content("#personalStatus"), "")
                    self.assertFalse(await page.evaluate("document.getElementById('options').open"))
                    stored = await page.evaluate("JSON.stringify([localStorage,sessionStorage,document.body.textContent])")
                    for value in (pin, command, "Privater Entwurf", "Verspätete Antwort", "Aufgabe <b>Probe</b>"):
                        self.assertNotIn(value, stored)
                self.assertEqual([x["action"] for x in calls],
                                 ["unlock", "command", "command", "lock", "unlock", "command", "lock"])
                self.assertEqual(errors, [])
            finally:
                release.set()
                await browser.close()

    async def test_terminal_login_only_on_named_https_and_resume_without_code(self):
        from app.terminal_gateway import PUBLIC

        static = Path(__file__).resolve().parents[1] / "app" / "static"
        host = "jarvis-0123456789abcdef.local:8843"
        origin = "https://" + host
        blocked = ("https://192.168.65.2:8843", "http://" + host, origin.replace(":8843", ":8844"))
        assets = {base + path: static / file for base in (*blocked, origin) for path, file in PUBLIC.items()}
        station = dict(name="werkbank", room="Werkstatt")
        codes = ("fixture-rejected", "fixture-accepted")
        logins, polls, errors = [], [], []

        async def offline(route):
            # Fulfil the entire page in memory. No DNS, certificate or LAN listener required.
            req = route.request
            if req.method == "GET" and req.url in assets:
                return await route.fulfill(path=assets[req.url], headers={"Referrer-Policy": "no-referrer"})
            if any(code in req.url or code in str(req.headers) for code in codes):
                errors.append("Code in URL or headers")
            if req.method == "POST" and req.url == origin + "/view/login":
                logins.append((req.headers.get("origin"), req.headers.get("x-view", ""), req.post_data_json))
                if len(logins) == 1:
                    return await route.fulfill(status=403, json={})
                return await route.fulfill(json=dict(token="@paired", fixed=True, name=station["name"]))
            if req.method == "POST" and req.url == origin + "/view/poll":
                polls.append((req.headers.get("x-view"), req.post_data_json))
                return await route.fulfill(json=dict(view=None, station=station, fixed=True, profile="full"))
            errors.append((req.method, req.url))
            await route.abort()

        async def check_forgotten(page):
            self.assertEqual(await page.input_value("#loginCode"), "")
            state = await page.evaluate("""JSON.stringify([localStorage, sessionStorage, document.cookie,
                window.name, location.href, document.body.innerText])""")
            for code in codes:
                self.assertNotIn(code, state)

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(service_workers="block", viewport={"width": 390, "height": 844})
                page.set_default_timeout(12000)
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.route("**/*", offline)
                for target in blocked:
                    await page.goto(target + "/")
                    self.assertTrue(await page.evaluate("!!document.getElementById('loginTerminal').onclick"))
                    self.assertFalse(await page.is_visible("#directLogin"))
                    self.assertTrue(await page.is_visible("#request"))
                    self.assertTrue(await page.is_visible("#pair"))

                await page.goto(origin + "/")
                self.assertIn(host, await page.inner_text("#loginServer"))
                self.assertEqual(await page.get_attribute("#loginCode", "type"), "password")
                self.assertEqual(await page.get_attribute("#loginCode", "autocomplete"), "off")
                await page.fill("#loginProject", "Allgemein")
                await page.fill("#loginName", station["name"])
                await page.fill("#loginRoom", station["room"])
                await page.fill("#loginCode", codes[0])
                await page.click("#loginTerminal")
                await page.wait_for_selector('#status:has-text("Anmeldung abgelehnt")')
                await check_forgotten(page)
                self.assertIsNone(await page.evaluate("localStorage.getItem('b1.paired')"))
                self.assertEqual(polls, [])

                await page.fill("#loginCode", codes[1])
                await page.click("#loginTerminal")
                for resume in (False, True):
                    if resume:
                        await page.reload()
                    await page.wait_for_selector('#status:has-text("Festgerät · mit B1 verbunden")')
                    self.assertFalse(await page.is_visible("#join"))
                    self.assertEqual(await page.evaluate("localStorage.getItem('b1.paired')"), "1")
                    await check_forgotten(page)
                self.assertEqual(logins, [(origin, "", dict(target=host, project="Allgemein", code=code, **station))
                                          for code in codes])
                self.assertTrue(any(data["restart"] for _, data in polls))
                for token, data in polls:
                    self.assertEqual(token, "@paired")
                    self.assertFalse(any(code in str(data) for code in codes))
                self.assertEqual(errors, [])
            finally:
                await browser.close()


class Browser(baseline.Browser):
    test_initiative = None

    async def test_terminal_downloads_before_login_and_pairing(self):
        import hashlib
        import tempfile
        import zipfile
        from aiohttp import web
        from app import terminal_downloads as downloads
        from app.terminal_gateway import PUBLIC

        async def asset(req):
            return web.FileResponse(Path(__file__).resolve().parents[1] / "app" / "static" / PUBLIC[req.path])

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        station = web.Application()
        for path in PUBLIC:
            station.router.add_get(path, asset)
        address = "192.168.65.2"
        # No certificate generator or private material in the browser image.
        digest_ca = "a" * 64
        downloads.install(station, address, digest_ca, root, ca_path=root/"missing.crt")
        server = await self.listen(station)
        # Here we test rendering. The gateway suite builds and checks actual X.509 bundles.
        site_download = web.Application()
        for path in PUBLIC:
            site_download.router.add_get(path, asset)
        sample = b"browser-ui-fixture"
        fingerprint = hashlib.sha256(sample).hexdigest()
        with patch.object(downloads, "read_ca", return_value=sample):
            downloads.install(site_download, address, fingerprint, root)
        ready = await self.listen(site_download)
        apk = root / downloads.release_name("JARVIS.apk", address, digest_ca)
        with zipfile.ZipFile(apk, "w") as archive:
            archive.writestr("AndroidManifest.xml",b"fixture")
            archive.writestr("classes.dex",b"sample")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                for site, platform, filename in ((self.site, "Windows NT 10.0", "JARVIS-Windows.zip"),
                                                  (server, "Android", "JARVIS.apk"),
                                                  (ready, "Linux", "JARVIS-Debian.zip")):
                    page = await browser.new_page(viewport={"width":390, "height":844},
                                                  user_agent="Mozilla/5.0 (" + platform + ")")
                    page.set_default_timeout(12000)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    await page.goto(str(site.make_url("/")))
                    await page.click("#terminalDownloads > summary")
                    first = page.locator("#terminalDownloads a").first
                    await first.wait_for()
                    self.assertEqual(await first.get_attribute("download"),filename)
                    self.assertEqual(await page.locator("#terminalDownloads a[download]").count(), 4)
                    self.assertEqual(await page.get_by_role("button", name="Gespeicherte APK prüfen").count(),
                                     int(site is server))
                    if site is ready:
                        self.assertIn("inkl. Terminal-CA",await first.text_content())
                        self.assertIn(fingerprint,await page.text_content("#terminalDownloads details"))
                    if site is server:
                        # The Android shell checks this before switching from the search screen.
                        self.assertTrue(await page.evaluate(
                            "!!(window.stationUI && document.getElementById('pair')?.onclick)"))
                        self.assertEqual(await page.evaluate("stationUI.client"), "android")
                        self.assertEqual(await page.locator('#terminalDownloads a[download="JARVIS-Debian.zip"]').count(), 0)
                        self.assertIn("Terminal-CA",await page.text_content("#terminalDownloads [role=status]"))
                        self.assertEqual(await page.locator("#terminalDownloads a:not([download])").get_attribute("href"),
                                         "https://jarvis-aaaaaaaaaaaaaaaa.local:8843/")
                    await page.click("#terminalDownloads details summary")
                    self.assertTrue(await page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    async with page.expect_download() as job:
                        await first.click()
                    saved = await job.value
                    self.assertEqual(saved.suggested_filename, filename)
                    package = await saved.path()
                    digest = hashlib.sha256(Path(package).read_bytes()).hexdigest()
                    self.assertIn(digest,await page.text_content("#terminalDownloads details"))
                    if site is self.site:
                        with zipfile.ZipFile(package) as archive:
                            self.assertIn("Installieren.cmd",archive.namelist())
                        self.assertEqual((await page.request.get(str(site.make_url("/api/desk")))).status,401)
                    elif site is ready:
                        with zipfile.ZipFile(package) as archive:
                            self.assertEqual(archive.read("terminals/desktop/ca.crt"), sample)
                    else:
                        self.assertEqual(Path(package).read_bytes(),apk.read_bytes())
                        async with page.expect_download() as job:
                            await page.locator('a[download="JARVIS-Android.zip"]').click()
                        saved_zip = await job.value
                        self.assertEqual(saved_zip.suggested_filename, "JARVIS-Android.zip")
                        with zipfile.ZipFile(await saved_zip.path()) as archive:
                            self.assertEqual(archive.namelist(), ["JARVIS.apk"])
                            self.assertEqual(archive.read("JARVIS.apk"), apk.read_bytes())
                    self.assertEqual(await page.input_value("#code"),"")
                    self.assertFalse(errors, errors)
                    await page.close()
                embedded = await browser.new_page(user_agent="Mozilla/5.0 (Linux; Android 15; Test; wv)")
                await embedded.goto(str(server.make_url("/")))
                await embedded.click("#terminalDownloads > summary")
                await embedded.get_by_text("Zum Prüfen der APK", exact=False).wait_for()
                self.assertEqual(await embedded.get_by_role("button", name="Gespeicherte APK prüfen").count(), 0)
                self.assertTrue(await embedded.locator("#pair").is_visible())
                await embedded.close()
            finally:
                await browser.close()

    async def test_local_apk_check_before_login(self):
        import hashlib
        apk = b"PK\x03\x04synthetic-package"
        index = {"JARVIS.apk": {"size": len(apk), "sha256": hashlib.sha256(apk).hexdigest()}}

        async def catalog(route):
            await route.fulfill(json=index)

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width":360, "height":740}, user_agent="Android")
                page.set_default_timeout(10000)
                await page.route("**/terminal-apps/index.json", catalog)
                await page.goto(str(self.site.make_url("/")))
                await page.click("#terminalDownloads > summary")
                check = page.get_by_role("button", name="Gespeicherte APK prüfen")
                await check.wait_for()
                await page.context.set_offline(True)
                requests = []
                page.on("request", lambda r: requests.append(r.method))
                for name, data, message in (
                    ("lokal.apk", apk, "APK stimmt mit dem B1-Download überein"),
                    ("lokal.apk", apk[:-1]+b"!", "Prüfsumme abweichend"),
                    ("lokal.apk", apk[:-1], "Größe abweichend"),
                    ("lokal.zip", apk, "ZIP zuerst entpacken"),
                    ("lokal.apk", apk, "APK stimmt mit dem B1-Download überein"),
                ):
                    async with page.expect_file_chooser() as picker:
                        await check.click()
                    await (await picker.value).set_files({
                        "name": name, "mimeType": "application/octet-stream", "buffer": data})
                    await page.locator("#terminalDownloads .downloads [role=status]").filter(
                        has_text=message).wait_for()
                    self.assertNotIn(name, await page.text_content("#terminalDownloads"))
                self.assertEqual(await page.locator('#login input[type="file"]').count(), 0)
                self.assertEqual(await page.input_value("#code"), "")
                self.assertTrue(await page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                await page.evaluate("Object.defineProperty(window, 'crypto', {value: {}})")
                await check.click()
                await page.get_by_text("Prüfung nicht verfügbar", exact=False).wait_for()
                self.assertEqual(requests, [])
            finally:
                await browser.close()

    async def test_desktop_discovery_chooser_and_manual_address(self):
        import tempfile
        from shutil import copyfile
        a, b = "jarvis-0123456789abcdef.local", "jarvis-fedcba9876543210.local"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            screen = root/"search.html"
            copyfile(Path(__file__).resolve().parents[1]/"terminals/desktop/search.html",screen)
            routes = root/"routes.js"
            routes.write_text(f'stations("","",["{a}","{b}","8.8.8.8","fake.local"]);')
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                    args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
                try:
                    page = await browser.new_page(viewport={"width":390,"height":700})
                    page.set_default_timeout(12000)
                    await page.route("https://**", lambda route: route.fulfill(body="QA", content_type="text/html"))
                    await page.goto(screen.as_uri())
                    await page.wait_for_selector("#list button")
                    self.assertEqual(await page.locator("#list button").count(), 2)
                    await page.click("summary")
                    await page.fill("input","8.8.8.8")
                    await page.click("form button")
                    self.assertEqual(page.url, screen.as_uri())
                    await page.click("#list button:first-child")
                    await page.wait_for_url(f"https://{a}:8843/")
                    routes.write_text(f'stations("{b}","",["{a}","{b}"]);')
                    await page.goto(screen.as_uri())
                    await page.wait_for_url(f"https://{b}:8843/")
                finally:
                    await browser.close()

    async def test_regulation_channels(self):
        from unittest.mock import AsyncMock

        from app import authority
        from app.nodes import catalog as c
        from app.nodes import twin
        from device_grants import allow

        desk = self.front.desk
        home = desk.nodes
        # Isolate the simulation from the independent five-second MQTT telemetry poll.
        # Any device call made by the controls must still fail assert_not_called below.
        self.startpatch(patch.object(desk.house, "refresh", AsyncMock()))
        home.call = AsyncMock()
        home.enabled = home.online = True
        room = twin.room(dict(name="Werkstatt", width=420, depth=350))
        for project in ("Allgemein", "Zweitprojekt"):
            desk.set_policy(project, 4, dict.fromkeys(authority.TOOLS, 4))
            desk.db.execute("INSERT INTO node_rooms VALUES(?,?,?)", (project, room["name"], c.dump(room)))
        parts = [
            ("led", {}), ("led", {}), ("lux", dict(lux=170)), ("lux", dict(lux=175)),
            ("motion", dict(motion=1)), ("fan", {}), ("bme", dict(temperature=28, humidity=50, pressure=1013)),
        ]
        for i, (part, values) in enumerate(parts, 1):
            device = f"esp-{i:012x}"
            spec = c.profile(dict(board="esp32dev", parts=[part], maximum=60))
            home.save(dict(
                project="Allgemein", device=device, name=f"{part} {i}", room=room["name"], x=11, y=10,
                binding="b"*32, generation="d"*32, spec=spec, cap=4, state="Bereit", note="",
                active="a"*32, target="", manual={}, rule=None, stats=twin.new_stats(twin.clock()),
            ))
            home.live[device] = dict(
                stamp=time.monotonic(), faults=[],
                sample=dict(version="a"*32, n=1, guard=True, levels=c.zero(spec), values=values, ack=0),
            )

        def measurements():
            for frame in home.live.values():
                frame["stamp"] = time.monotonic()

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                page.set_default_timeout(7000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))

                async def channels():
                    options = await page.locator("#worldChannel option").evaluate_all("opts=>opts.map(o=>o.value)")
                    self.assertEqual(options, ["led", "fan"])
                    self.assertEqual(await page.locator("#worldRequest option").all_text_contents(), ["Einmalcode erzeugen"])

                async def open_room(project):
                    measurements()
                    await page.click("#work")
                    await page.locator("#deskProject").filter(has_text=project).wait_for()
                    await page.click("#worldNav")
                    await page.select_option("#worldRoom", room["name"])
                    await page.click("#worldControl > summary")
                    await channels()
                    self.assertEqual(await page.input_value("#worldChannel"), "led")
                    self.assertEqual(await page.locator("#worldOutputs input:checked").count(), 0)

                async def blocked():
                    for button in ("Simulate", "Regulate", "House"):
                        self.assertTrue(await page.is_disabled("#world" + button))

                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await open_room("Allgemein")
                self.assertEqual(await page.locator("#worldSensor option").count(), 2)
                self.assertEqual(await page.locator("#worldOutputs input").count(), 2)
                await blocked()
                await page.select_option("#worldSensor", label="lux 3")
                await page.select_option("#worldStandby", label="lux 4")
                for output in await page.locator("#worldOutputs input").all():
                    await output.check()
                measurements()
                await page.click("#worldSimulate")
                await page.wait_for_selector('#worldSimulation:has-text("170 lx · erster Sollwert 10 %")')
                self.assertIn("450–550 lx", await page.text_content("#worldSimulation"))
                # A simulation needs no write access. Every real output must be approved.
                allow(desk, "Allgemein", "nodes", home.get("Allgemein", "esp-000000000001"), auto=True)
                for button in ("Regulate", "House"):
                    measurements()
                    await page.locator("#deskMessage").evaluate("el => el.textContent = ''")
                    await page.click("#world" + button)
                    await page.locator("#deskMessage").filter(has_text="Automatik für dieses Gerät").wait_for()
                    self.assertFalse(await page.is_visible("#confirm"))
                    self.assertFalse(desk.world.control.runs or desk.life.house)
                    home.call.assert_not_called()
                allow(desk, "Allgemein", "nodes", home.get("Allgemein", "esp-000000000002"), auto=True)
                for button in ("Regulate", "House"):
                    measurements()
                    await page.click("#world" + button)
                    await page.wait_for_selector('#preview:has-text("450–550 lx")')
                    await page.click('#confirm button[value="no"]')
                    await page.wait_for_selector('#deskMessage:has-text("Verworfen")')

                # Exercise the real grant and stop routes, without a controller tick.
                with patch.object(desk.world.control, "tick"):
                    for stop, result in (("Off", "Freigabe widerrufen"), ("Halt", "Arbeitsplatz gestoppt")):
                        measurements()
                        await page.click("#worldRegulate")
                        await page.fill("#extraCode", integration.secret("login"))
                        await page.click('#confirm button[value="yes"]')
                        await page.wait_for_selector('#deskMessage:has-text("Freigabe erteilt")')
                        if stop == "Off":
                            with patch.object(desk.world, "halt", side_effect=ValueError):
                                await page.click("#worldOff")
                                await page.wait_for_selector('#deskMessage:has-text("Stopp nicht bestätigt")')
                            self.assertTrue(desk.world.control.runs)
                        await page.click("#world" + stop)
                        await page.wait_for_selector(f'#deskMessage:has-text("{result}")')
                        await page.wait_for_function('()=>$("worldOff").disabled')
                        self.assertFalse(desk.world.control.runs)
                        self.assertNotIn("Freigabe erteilt", await page.text_content("#deskMessage"))
                        if stop == "Off":
                            await page.wait_for_selector('#worldLive:has-text("Manuell beendet")')

                del home.live["esp-000000000004"]
                measurements()
                await page.click("#deskReload")
                await page.wait_for_function("()=>document.querySelector('#worldSensor').options.length===1")
                await channels()
                self.assertEqual(await page.input_value("#worldStandby"), "")
                await page.select_option("#worldChannel", "fan")
                self.assertEqual(await page.input_value("#worldLow"), "23")
                self.assertEqual(await page.input_value("#worldHigh"), "25")
                self.assertEqual(await page.locator("#worldSensor option").all_text_contents(), ["bme 7"])
                self.assertEqual(await page.locator("#worldOutputs input").count(), 1)
                await blocked()
                await page.check("#worldOutputs input")
                measurements()
                await page.click("#worldSimulate")
                await page.wait_for_selector('#worldSimulation:has-text("28 °C · erster Sollwert 10 %")')
                self.assertIn("23–25 °C", await page.text_content("#worldSimulation"))
                await page.eval_on_selector("#worldChannel", "e=>{e.selectedIndex=-1;e.dispatchEvent(new Event('change'))}")
                self.assertIn("Ziel", await page.text_content("#worldSimulation"))
                await blocked()
                await page.select_option("#worldChannel", "fan")
                await page.check("#worldOutputs input")
                await page.click("#worldDevices")
                await page.wait_for_selector("#nodes")
                await page.click("#deskClose")
                await open_room("Allgemein")
                self.assertEqual(await page.input_value("#worldLow"), "450")
                self.assertEqual(await page.input_value("#worldHigh"), "550")
                self.assertFalse(home.lease or desk.world.control.runs or desk.life.house)
                home.call.assert_not_called()

                await page.locator("#worldOutputs input").first.check()
                await page.click("#deskClose")
                await page.click("#prefs")
                await page.click("#knowledge")
                await page.wait_for_function("()=>document.querySelector('#scope').value==='Allgemein'")
                await page.fill("#scope", "Zweitprojekt")
                async with page.expect_response(lambda r: "/api/knowledge?" in r.url):
                    await page.click("#settings button")
                await page.click("#library form[method=dialog] button")
                await open_room("Zweitprojekt")
                self.assertEqual(await page.locator("#worldSensor option, #worldMotion option, #worldOutputs input").count(), 0)
                self.assertIn("kein passender Ausgang", await page.text_content("#worldSimulation"))
                await blocked()
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_terminal_model_palette_and_revocation(self):
        """Real renderer, synthetic media stream and isolated terminal replies."""
        from aiohttp import web
        from app import assembly
        from app.terminal_gateway import PUBLIC

        parts = assembly.normalize({"parts": [
            dict(name="Basis", shape="box", size=[78, 64, 7]),
            dict(name="Lager", shape="cylinder", diameter=40, height=28,
                 holes=[dict(diameter=25)], at=[0, 0, 7]),
        ]})["parts"]
        state = dict(operatingMode="learning", projection=None, talk=True,
                     view=dict(title="Montage", room="Werkstatt", name="werkbank", activity="Arbeit",
                               note="", steps=[], panels=[], objects=[], dialog=[]))
        station = web.Application()

        async def asset(req):
            return web.FileResponse(Path(__file__).resolve().parents[1] / "app" / "static" / PUBLIC[req.path])

        async def reply(req):
            op = req.match_info["op"]
            if op == "pair":
                return web.json_response(dict(token="synthetic"))
            if op == "voice":
                state["projection"] = "visible"
                drawing = dict(rev=7, parts=parts, seconds=30, display=state["projection"])
                return web.json_response(dict(text="Modell", drawing=drawing))
            if op == "poll":
                return web.json_response(state)
            raise web.HTTPForbidden()

        for path in PUBLIC:
            station.router.add_get(path, asset)
        station.router.add_post("/view/{op}", reply)
        site = await self.listen(station)
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport=dict(width=800, height=480), reduced_motion="reduce")
                page.set_default_timeout(8000)
                url = str(site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") and not r.url.startswith(url) else None)
                await page.add_init_script("""{
                    const interval=window.setInterval.bind(window);
                    window.setInterval=(fn,ms,...args)=>{
                      if(ms!==2200)return interval(fn,ms,...args);
                      window.checkDisplay=fn;
                    };
                    navigator.mediaDevices.getUserMedia=async()=>{
                      const context=new AudioContext(),dest=context.createMediaStreamDestination();
                      const tone=context.createOscillator();tone.connect(dest);tone.start();
                      return dest.stream;
                    };
                }""")
                await page.goto(url)
                await page.fill("#code","synthetic")
                await page.click("#pair")
                await page.wait_for_selector('#operating:has-text("Lernmodus aktiv")')
                await page.click("#talk")
                await page.wait_for_selector('body[data-state=talk]')
                state["operatingMode"]="alarm"
                await page.evaluate("window.checkDisplay()")
                await page.wait_for_selector('body[data-state=talk][data-operating-mode=alarm]')
                await page.wait_for_timeout(650)
                await page.click("#talk")
                await page.wait_for_selector('#projection .compactModel[aria-busy=false] canvas')
                await page.click('#projection [aria-label="Zerlegt"]')
                await page.wait_for_selector('#projection [aria-label="Explosionsachse"]')
                await page.select_option("#projection select[aria-label=Bauteil]","1")
                await page.wait_for_selector('#projection small:has-text("Ø 40")')
                await page.evaluate("window.c=document.querySelector('#projection canvas');window.before=c.toDataURL()")
                await page.locator("#projection canvas").press("+")
                await page.wait_for_function("()=>before!==c.toDataURL()")
                for name, rgb in (("quiet","89,255,164"),("normal","79,214,255")):
                    await page.evaluate("window.before=c.toDataURL()")
                    state["operatingMode"]=name
                    await page.evaluate("window.checkDisplay()")
                    await page.wait_for_function("()=>before!==c.toDataURL()")
                    await page.wait_for_function("rgb=>getComputedStyle(document.body).getPropertyValue('--ring-light')===rgb", arg=rgb)
                    self.assertTrue(await page.evaluate("c.isConnected"))
                    self.assertEqual(await page.get_attribute('#projection [aria-label="Zerlegt"]',"aria-pressed"),"true")
                for width,height in ((800,480),(320,620),(390,844),(1280,720)):
                    await page.set_viewport_size(dict(width=width,height=height))
                    self.assertTrue(await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                state["projection"]=None
                await page.evaluate("window.checkDisplay()")
                await page.wait_for_selector("#projection canvas", state="detached")
                self.assertTrue(await page.evaluate("c.hidden"))
                self.assertEqual(await page.text_content("#projection"),"")
                self.assertTrue(await page.is_visible("#talk"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_terminal_handoff_and_revoke(self):
        from aiohttp import web

        from app import authority

        desk = self.front.desk
        desk.set_policy("Allgemein", 3, dict.fromkeys(authority.TOOLS, 3))
        displays = desk.world.displays
        displays.enabled = True
        # The gateway's TLS and Unix transport are exercised by terminals_docker.
        # Use a second loopback origin with exactly the station UI and its RPC handler here.
        station = web.Application()

        async def asset(req):
            return web.FileResponse(
                Path(__file__).resolve().parents[1]
                / "app"
                / "static"
                / ("terminal." + req.match_info["ext"])
            )

        station.router.add_get("/terminal.{ext:html|css|js|start.js|downloads.js|webmanifest|svg}", asset)

        async def shared(req):
            return web.FileResponse(Path(__file__).resolve().parents[1] / "app" / "static" / req.path[1:])

        for asset_name in ("ring.js", "model_view.js", "surfaces.css", "model.js", "player.js", "cinema.css"):
            station.router.add_get("/" + asset_name, shared)

        async def microphone(_):
            return web.FileResponse(Path(__file__).resolve().parents[1] / "app" / "static" / "mic.js")

        station.router.add_get("/mic.js", microphone)
        station.router.add_post("/view/{op}", displays.handle)
        site = await self.listen(station)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                owner = await browser.new_page(viewport={"width": 1280, "height": 920})
                panel = await browser.new_page(viewport={"width": 390, "height": 844})
                owner.set_default_timeout(7000)
                panel.set_default_timeout(9000)
                errors = []
                for page in [owner, panel]:
                    page.on("pageerror", lambda e: errors.append(str(e)))
                key = integration.secret("login")

                async def confirm():
                    await owner.fill("#extraCode", key)
                    await owner.click('#confirm button[value="yes"]')
                    await owner.wait_for_selector("#confirm", state="hidden")

                await owner.goto(str(self.site.make_url("/")))
                await owner.fill("#code", key)
                await owner.click("#login button")
                await owner.click("#work")
                await owner.click("#worldNav")
                await owner.fill("#worldGoal", "Montage TeSeek")
                await owner.click("#worldStart")
                await confirm()
                await owner.wait_for_selector('#worldTitle:has-text("Aktiv · Montage")')
                await owner.click("#nodesNav")
                await owner.press("#guideStart", "Enter")
                await owner.get_by_role("button", name="Raumterminal", exact=True).press("Enter")
                await owner.get_by_role("button", name="Neue Kopplung", exact=True).press("Enter")
                await expect(owner.locator("#worldStation")).to_be_focused()
                await owner.fill("#worldStation", "werkbank")
                await owner.fill("#worldPlace", "Werkstatt")
                await owner.click("#worldPair")
                await confirm()
                await owner.wait_for_selector('#worldCode:has-text("Einmalcode")')
                code = (await owner.text_content("#worldCode")).split()[-1]
                await panel.goto(str(site.make_url("/terminal.html")))
                await panel.fill("#code", code)
                await panel.click("#pair")
                await panel.wait_for_selector('#status:has-text("Warte")')
                self.assertFalse(await panel.is_visible("#display"))
                await owner.fill("#worldNote", "Halter links")
                await owner.click('#worldClients button:has-text("Stand übergeben")')
                await confirm()
                await panel.wait_for_selector('#note:has-text("Halter links")')
                self.assertFalse(await panel.is_visible("#talk"))
                self.assertFalse(await panel.is_visible("#photo"))
                self.assertEqual(await panel.context.cookies(), [])
                await owner.click("#worldDisconnect")
                await panel.wait_for_selector("#join", state="visible")
                self.assertEqual(await panel.text_content("#note"), "")

                # No PIN on the terminal, compare its label on the owner UI instead.
                await panel.click("#request")
                await panel.wait_for_selector('#status:has-text("Anzeige bestätigen")')
                label = next(iter(displays.requests))
                self.assertIn(label, await panel.text_content("#status"))
                await owner.wait_for_function("()=>document.querySelector('#worldRequest').options.length===2")
                await owner.select_option("#worldRequest", label)
                async def reopen_requests(expected):
                    await owner.click("#deskClose")
                    await owner.click("#work")
                    await owner.click("#worldNav")
                    await owner.wait_for_selector('#worldTitle:has-text("Aktiv · Montage")')
                    if not await owner.locator("#worldTerminals").evaluate("el=>el.open"):
                        await owner.click("#worldTerminals > summary")
                    await owner.wait_for_selector("#worldRequest")
                    choices = owner.locator("#worldRequest option")
                    self.assertEqual(await choices.evaluate_all("opts=>opts.map(o=>o.value)"), ["", *expected])
                    self.assertEqual(await owner.input_value("#worldRequest"), "")

                await reopen_requests([label])
                displays.requests["Zweites Testgerät"] = ("0"*64, time.monotonic()+120)
                await owner.wait_for_function("()=>document.querySelector('#worldRequest').options.length===3")
                await reopen_requests([label, "Zweites Testgerät"])
                displays.requests["Zweites Testgerät"] = ("0"*64, time.monotonic()-1)
                await owner.wait_for_function("()=>document.querySelector('#worldRequest').options.length===2")
                self.assertIn(label, displays.requests)
                await owner.fill("#worldStation", "werkbank")
                await owner.fill("#worldPlace", "Werkstatt")
                await owner.select_option("#worldRequest", label)
                await owner.check("#worldTalk")
                await owner.click("#worldPair")
                await confirm()
                await panel.wait_for_selector('#status:has-text("Warte")')
                self.assertFalse(await panel.is_visible("#display"))
                from types import SimpleNamespace
                from unittest.mock import AsyncMock, Mock
                from test_cues import cue_wav
                hub = self.front.speakers
                who = SimpleNamespace(level=3, rights=["world"])
                await panel.evaluate("""()=>{
                  window.tracks=[];
                  navigator.mediaDevices.getUserMedia=async()=>{
                    const ctx=new AudioContext(),stream=ctx.createMediaStreamDestination().stream;
                    window.tracks.push(...stream.getTracks());return stream;
                  };
                }""")
                with patch.object(hub, "project", "Allgemein"), patch.object(hub, "sources", {"term/werkbank"}), \
                     patch.object(hub, "valid", return_value=True), patch.object(hub.vault, "profiles", return_value=[who]), \
                     patch.object(hub, "worker", AsyncMock(return_value={"awake":False})) as worker, \
                     patch.object(hub, "forget", Mock()):
                    await owner.click('#worldClients button:has-text("Stand übergeben")')
                    await confirm()
                    await panel.wait_for_selector("#voiceOptions")
                    await panel.click("#place")
                    await panel.wait_for_selector('#micState:has-text("Warte auf")')
                    self.assertTrue(await panel.is_checked("#wake"))
                    self.assertTrue(await panel.is_checked("#speak"))
                    await panel.wait_for_timeout(550)
                    self.assertIn("room-wake", [call.args[0] for call in worker.await_args_list])
                    with patch.object(hub.cues, "render", AsyncMock(return_value=(cue_wav(), .08))) as render:
                        worker.return_value = {"awake": True}
                        await panel.wait_for_selector('#micState:has-text("Ich höre zu")')
                        self.assertEqual(await panel.text_content("#phase"), "Ich höre zu")
                        render.assert_awaited_once()
                        self.assertIn(render.await_args.args[0], self.front.character.data["profiles"][0]["cues"])
                        self.assertFalse(hub.sound.muted())
                        worker.return_value = {"awake": False}
                    await panel.uncheck("#wake")
                    self.assertTrue(await panel.evaluate("()=>tracks.every(t=>t.readyState==='ended')"))
                    await panel.check("#wake")
                    await panel.wait_for_function("()=>tracks.some(t=>t.readyState==='live')")
                    await owner.click("#worldDisconnect")
                    await panel.wait_for_selector("#join", state="visible")
                    self.assertFalse(await panel.is_visible("#talk"))
                    self.assertEqual(await panel.text_content("#micState"), "")
                    self.assertEqual(await panel.text_content("#phase"), "Raumterminal")
                    self.assertTrue(await panel.evaluate("()=>tracks.every(t=>t.readyState==='ended')"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_wall_display_reconnect_and_revoke(self):
        from aiohttp import web
        from app.terminal_gateway import PUBLIC

        site = web.Application()
        state = "online"
        requests = []

        async def serve(req):
            return web.FileResponse(Path(__file__).resolve().parents[1] / "app" / "static" / PUBLIC[req.path])

        async def poll(req):
            requests.append((req.headers["X-View"], await req.json()))
            if state == "offline":
                return web.json_response({}, status=503)
            if state == "revoked":
                return web.json_response({}, status=403)
            view = None
            if state == "online":
                view = dict(activity="Aufbau", title="Baugruppe", name="wand", room="Werkstatt",
                            steps=["Teil A"], note="Vertraulicher Schritt", panels=[], dialog=[])
            return web.json_response(dict(station=dict(name="wand", room="Werkstatt"),
                                          operatingMode="quiet", profile="full", fixed=True, view=view))

        for path in PUBLIC:
            site.router.add_get(path, serve)
        site.router.add_post("/view/poll", poll)
        server = await self.listen(site)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width":800, "height":480})
                page.set_default_timeout(16000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.add_init_script('localStorage.setItem("b1.paired","1")')
                await page.goto(str(server.make_url("/")))
                await page.wait_for_selector('#note:has-text("Vertraulicher Schritt")')
                self.assertEqual(requests[0][0], "@paired")
                self.assertTrue(requests[0][1]["restart"])
                self.assertEqual(await page.get_attribute("body","data-operating-mode"), "quiet")
                self.assertNotIn("Vertraulicher", await page.evaluate("JSON.stringify(localStorage)"))
                await page.click("#options summary")
                await page.uncheck("#night")
                self.assertFalse(await page.is_checked("#night"))
                state = "offline"
                await page.wait_for_selector('#status:has-text("nicht erreichbar")')
                self.assertEqual(await page.text_content("#note"), "")
                self.assertFalse(await page.is_visible("#join"))
                state = "recovered"
                await page.evaluate("window.dispatchEvent(new Event('online'))")
                await page.wait_for_selector('#status:has-text("Festgerät")')
                self.assertTrue(any(row[1]["restart"] for row in requests[2:]))
                self.assertEqual(await page.text_content("#note"), "")
                self.assertFalse(await page.is_visible("#talk"))
                self.assertTrue(await page.evaluate("document.body.scrollWidth <= innerWidth"))
                state = "revoked"
                await page.wait_for_selector("#join")
                self.assertIsNone(await page.evaluate('localStorage.getItem("b1.paired")'))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_pulse_and_preview_share_the_session(self):
        import asyncio

        from app.world import model

        world = self.front.desk.world
        graph, request = model.graph, world.request
        calls, errors, responses = [], [], []
        gates = {}
        fail_pulse = False

        def workshop(desk, project):
            data = graph(desk, project)
            data["rooms"] = ["Werkstatt"]
            data["devices"] = [dict(
                name="Messung", room="Werkstatt", device="esp-000000000001", state="Bereit",
                valid=True, parts=["lux"], versions=[], warnings=[], values={"lux": 170},
            )]
            return data

        def hold(verb):
            gates[verb] = (asyncio.Event(), asyncio.Event())
            return gates[verb]

        async def controlled(project, session, data):
            verb = data["verb"]
            calls.append(verb)
            result = await request(project, session, data)
            if verb in gates:
                # The actual desk handler still holds its normal session lock here.
                started, release = gates[verb]
                started.set()
                await asyncio.wait_for(release.wait(), 12)
                del gates[verb]
            if verb == "pulse" and fail_pulse:
                raise ValueError("Synthetischer Ausfall")
            return result

        self.startpatch(patch.object(model, "graph", workshop))
        self.startpatch(patch.object(world, "request", controlled))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                page.set_default_timeout(7000)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("response", lambda r: responses.append(r.status) if r.url.endswith("/api/desk") else None)
                # Drive the normal timer callback without depending on wall-clock delays.
                await page.add_init_script("""{
                  const interval=window.setInterval.bind(window);
                  window.setInterval=(fn,ms,...args)=>{
                    if(ms!==3200||fn.name!=="pulse")return interval(fn,ms,...args);
                    window.testPulse=fn;
                    return interval(()=>{},600000);
                  };
                }""")

                async def start_pulse():
                    started, release = hold("pulse")
                    await page.evaluate("()=>{window.inFlight=window.testPulse()}")
                    await asyncio.wait_for(started.wait(), 5)
                    return release

                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#worldNav")
                await page.fill("#worldGoal", "Bauteil messen")
                await page.select_option("#worldRoom", "Werkstatt")
                await page.select_option("#worldMode", "assembly")
                await page.fill("#worldMinutes", "20")
                await page.wait_for_function("()=>typeof window.testPulse==='function'")

                release = await start_pulse()
                await page.dblclick("#worldDesign")
                self.assertNotIn("design", calls)
                release.set()
                await page.wait_for_selector('#worldTitle:has-text("Vorschau · Montage")')
                self.assertEqual(await page.locator("#worldCards [data-phase]").count(), 7)
                self.assertEqual(calls.count("design"), 1)

                started, release = hold("design")
                await page.fill("#worldGoal", "Zweites Bauteil messen")
                await page.click("#worldDesign")
                await asyncio.wait_for(started.wait(), 5)
                await asyncio.wait_for(page.evaluate("()=>window.testPulse()"), 4)
                self.assertEqual(calls.count("pulse"), 1)
                self.assertNotIn("Rückmeldung fehlt", await page.text_content("#worldLive"))
                release.set()
                await page.wait_for_selector('#worldReasons:has-text("Zweites Bauteil messen")')
                self.assertEqual(calls.count("design"), 2)

                last = await page.text_content("#worldLive")
                stamp = await page.text_content("#worldReceived")
                self.assertIn("Stand", stamp)
                fail_pulse = True
                await page.evaluate("()=>window.testPulse()")
                self.assertIn(last, await page.text_content("#worldLive"))
                self.assertIn("Rückmeldung fehlt", await page.text_content("#worldLive"))
                self.assertEqual(await page.text_content("#worldReceived"), stamp)
                fail_pulse = False
                await page.evaluate("()=>window.testPulse()")
                self.assertEqual(await page.text_content("#worldLive"), last)

                release = await start_pulse()
                await page.click("#worldStart")
                await page.click("#worldHalt")
                await page.wait_for_selector('#worldStatus:has-text("Arbeitsplatz gestoppt")')
                release.set()
                await page.wait_for_selector('#worldTitle:text-is("Arbeitsplatz")')
                self.assertFalse(await page.is_visible("#confirm"))
                self.assertIn("Arbeitsplatz gestoppt", await page.text_content("#deskMessage"))
                release = await start_pulse()
                await page.click("#worldStart")
                await page.click("#deskClose")
                release.set()
                await page.evaluate("()=>window.inFlight")
                self.assertNotIn("session", calls)
                self.assertFalse(world.control.runs or world.active)
                self.assertEqual(await page.text_content("#worldLive"), "")
                self.assertEqual(await page.text_content("#worldReceived"), "")
                self.assertNotIn(409, responses)
                self.assertEqual(responses.count(422), 1)
                self.assertFalse(errors, errors)
            finally:
                for _, release in gates.values():
                    release.set()
                await browser.close()

    async def test_world(self):
        from app import shelf, studio

        self.startpatch(patch.object(shelf, "application", studio.process))
        key = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on(
                    "request",
                    lambda r: (
                        external.append(r.url)
                        if r.url.startswith("http") and not r.url.startswith(origin)
                        else None
                    ),
                )
                page.set_default_timeout(6500)

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector("#confirm", state="hidden")

                try:
                    await page.goto(origin)
                    await page.fill("#code", key)
                    await page.click("#login button")
                    await page.click("#work")
                    await page.click("#worldNav")
                    await page.fill("#worldGoal", "Messstift verwenden")
                    await page.fill("#worldMinutes","12")
                    await page.select_option("#worldMode","auto")
                    async with page.expect_response(lambda r:r.url.endswith("/api/desk") and r.status==422) as denied:
                        await page.click("#worldStart")
                    self.assertEqual((await (await denied.value).json())["error"]["reason"],"worldMode")
                    await page.wait_for_selector("#worldMode:focus")
                    self.assertIn("Tätigkeit auswählen",await page.inner_text("#deskMessage"))
                    self.assertFalse(await page.is_visible("#confirm"))
                    await page.click("#worldDesign")
                    await page.wait_for_selector('#worldReasons:has-text("Bitte Tätigkeit festlegen")')
                    await page.click("#worldStart")
                    await page.wait_for_selector("#worldMode:focus")
                    self.assertFalse(await page.is_visible("#confirm"))
                    await page.select_option("#worldMode","assembly")
                    await page.click("#worldStart")
                    await page.wait_for_selector('#preview:has-text("Montage")')
                    await page.click('#confirm button[value="no"]')
                    await page.wait_for_selector('#deskMessage:has-text("Verworfen")')
                    await page.select_option("#worldMode","auto")
                    await page.fill("#worldGoal", "An der TeSeek-Mini-Montierung weiterarbeiten")
                    await page.click("#worldDesign")
                    await page.wait_for_selector('#worldTitle:has-text("Vorschau · Montage")')
                    self.assertTrue(await page.is_visible('#worldCards [data-phase="inspect"]'))
                    await page.click("#worldStart")
                    await confirm("Arbeitsplatz vorbereiten")
                    await page.wait_for_selector('#worldTitle:has-text("Aktiv · Montage")')
                    await page.click("#worldMemory > summary")
                    await page.select_option("#worldKind", "decision")
                    await page.fill("#worldSubject", "Halter")
                    await page.fill("#worldValue", "Zwei Teile verwenden")
                    await page.click("#worldSave")
                    await confirm("Eintrag speichern")
                    await page.wait_for_selector('#worldRecords:has-text("Zwei Teile verwenden")')
                    await page.click("#worldLearn > summary")
                    await page.fill("#worldName", "Am Tisch")
                    await page.fill("#worldDescription", "Zeichnung, dann Material")
                    await page.click("#worldTrial")
                    await page.wait_for_selector('#worldResults:has-text("ohne Daten")')
                    await page.click("#worldTeach")
                    await confirm("Vorführung übernehmen")
                    await page.wait_for_selector('#worldVersions:has-text("Am Tisch")')
                    await page.click("#worldHalt")
                    await page.wait_for_selector('#worldTitle:text-is("Arbeitsplatz")')
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(300)
                    self.assertTrue(
                        await page.evaluate("() => world.scrollWidth <= world.clientWidth+2")
                    )
                    await page.click("#deskClose")
                    self.assertEqual(await page.text_content("#worldRecords"), "")
                    await page.set_viewport_size({"width": 1280, "height": 920})
                    await page.click("#keys")
                    await page.fill("#question", "Halte meinen Arbeitsplatz zwischen 420 und 540 Lux")
                    await page.click("#send")
                    await page.click('#feed button:has-text("Arbeitsplatz öffnen")')
                    await page.wait_for_selector('#worldTitle:has-text("Vorschau · Wohnung")')
                    self.assertEqual(await page.input_value("#worldLow"), "420")
                    self.assertEqual(await page.input_value("#worldHigh"), "540")
                    self.assertFalse(self.front.desk.world.control.runs)
                    self.assertFalse(errors or external, (errors, external))
                except Exception:
                    print(
                        errors,
                        await page.text_content("#deskMessage"),
                        await page.text_content("#alerts"),
                    )
                    raise
            finally:
                await browser.close()


import test_speakers as voices


class StationNavigation(voices.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        browser = {key: os.environ[key] for key in ("HOME", "PLAYWRIGHT_BROWSERS_PATH", "CHROMIUM") if key in os.environ}
        await super().asyncSetUp()
        os.environ.update(browser)

    async def test_setup_only_follows_new_terminal_requests_without_workspace(self):
        desk = self.front.desk
        desk.set_policy(self.p, 4, dict(world=0, memory=0, terminals=0))
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        w = desk.world
        w.enabled = w.displays.enabled = True
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"])
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                url = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name": "b1home", "value": self.sid, "url": url}])
                await page.goto(url)
                await page.click("#work")
                await page.click("#worldNav")
                await page.wait_for_selector("#worldTerminals[open]")
                self.assertFalse(await page.is_visible("#worldStart"))
                self.assertFalse(await page.is_visible("#worldPortable"))
                self.assertTrue(await page.is_checked("#worldFixed"))
                self.assertTrue(await page.is_disabled("#worldFixed"))
                pending = await w.displays.exchange("request", "", {})
                await page.wait_for_function(
                    "label => Array.from(document.querySelector('#worldRequest').options).some(o=>o.value===label)",
                    arg=pending["label"])
                w.displays.requests.clear()
                await page.wait_for_function("() => document.querySelector('#worldRequest').options.length===1")
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_terminal_settings_and_rights_at_both_widths(self):
        from app.world import stations
        from app.nodes import catalog

        self.register(rights=["partner", "settings", "context"])
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        desk = self.front.desk
        w = desk.world
        w.enabled = w.displays.enabled = True
        for name, room in (("tisch", "Werkstatt"), ("wand", "Flur")):
            stations.remember(w, catalog.digest(name), dict(
                p=self.p, name=name, room=room, talk=False, camera=False, minutes=10,
                epoch=w.epoch(self.p), profile="full" if name == "tisch" else "display",
            ))
        untouched = list(stations.configurations(w, self.p))[1]
        lamp = dict(device="probe", project=self.p, name="Arbeitsleuchte am großen Werktisch", room="Werkstatt",
                    cap=2, maximum=60, scenes={},
                    board=dict(mac="0123456789af", pixels=12, rgb=True, white=False, slots=1, effects=2))
        with desk.db:
            desk.db.execute("INSERT INTO wled_lights VALUES(?,?,?,?)",
                            (self.p, lamp["device"], lamp["board"]["mac"], catalog.dump(lamp)))
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"])
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                url = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name": "b1home", "value": self.sid, "url": url}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");localStorage.setItem("b1.voice.speak","off");')
                await page.goto(url)
                await page.click("#work")
                await page.click("#nodesNav")
                await page.click("#guideStart")
                await page.get_by_role("button", name="Raumterminal", exact=True).click()
                buttons = page.locator('#worldClients button:has-text("Konfigurieren")')
                for width in (1280, 360):
                    await page.set_viewport_size({"width":width, "height":820})
                    await buttons.nth(1).click()
                    self.assertEqual(await page.input_value("#worldStationRoom"), "Flur")
                    await expect(page.locator("#guideTitle")).to_contain_text("Flur")
                    self.assertTrue(await page.is_disabled("#worldStationDevices"))
                    self.assertIn("Voll- oder Kompaktterminal", await page.inner_text("#worldStationAccessHint"))
                    await buttons.first.click()
                    await page.wait_for_selector('#worldStationTitle:has-text("tisch")')
                    self.assertEqual(await page.input_value("#worldStationRoom"), "Werkstatt")
                    self.assertTrue(await page.evaluate("()=>$('worldStationPanel').scrollWidth <= $('worldStationPanel').clientWidth+1"))
                    await page.click("#worldStationPersonal")
                    await page.wait_for_selector("#voiceTerminalPerson option:nth-child(2)", state="attached")
                    self.assertIn("tisch", await page.inner_text("#voiceTerminalName"))
                    self.assertEqual(await page.input_value("#voiceTerminalPerson"), "")
                    self.assertFalse(await page.is_visible("#voicePeople"))
                    await page.select_option("#voiceTerminalPerson", index=1)
                    self.assertTrue(await page.is_checked('#voiceRights [data-permission="settings"]'))
                    await page.click("#voiceTerminalBack")
                    await page.wait_for_selector('#worldStationTitle:has-text("tisch")')
                    await page.click("#worldStationDevices")
                    await page.wait_for_selector('#worldStationRightsTitle:has-text("tisch")')
                    if width == 1280:
                        self.assertTrue(await page.is_visible("#deviceCode"))
                        self.assertFalse(await page.is_visible("#deviceChoices"))
                        await page.fill("#deviceCode", self.code)
                        await page.click("#deviceUnlock")
                    await page.wait_for_selector("#worldStationRights #deviceChoices")
                    self.assertNotIn("wand", await page.inner_text("#deviceGrants"))
                    self.assertEqual(await page.input_value("#deviceCode"), "")
                    self.assertEqual(await page.input_value("#accessDevice"), "")
                    self.assertEqual(await page.text_content("#accessSelection"), "")
                    if width == 1280:
                        for size in (320, 390, 900, 910, 1024, 1460):
                            await page.set_viewport_size(dict(width=size, height=910))
                            self.assertTrue(await page.eval_on_selector("#accessDevice", """s => {
                                const ctx = document.createElement('canvas').getContext('2d');
                                const css = getComputedStyle(s);
                                ctx.font = css.fontSize + ' ' + css.fontFamily;
                                const text = ctx.measureText(s.selectedOptions[0].textContent).width;
                                return s.clientWidth >= text + parseFloat(css.paddingLeft) + 24 &&
                                    s.scrollHeight <= s.clientHeight + 1;
                            }"""), size)
                    await page.set_viewport_size(dict(width=width, height=820))
                    label = f'WLED · {lamp["name"]} (probe)'
                    await page.select_option("#accessDevice", label=label)
                    self.assertEqual(await page.inner_text("#accessSelection"), label + " → Terminal · tisch")
                    self.assertTrue(await page.eval_on_selector("#deviceChoices", "e => e.scrollWidth <= e.clientWidth+1"))
                    await page.click("#worldStationReturn")
                    self.assertFalse(await page.is_visible("#worldStationRights"))
                    self.assertEqual(await page.text_content("#accessSelection"), "")
                    self.assertIn("tisch", await page.inner_text("#worldStationTitle"))
                    title = "Werkbank " + str(width)
                    await page.fill("#worldStationLabel", title)
                    await page.click("#worldStationSave")
                    await page.wait_for_selector('#preview:has-text("'+title+'")')
                    await page.fill("#extraCode", self.code)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#worldStationTitle:has-text("'+title+'")')
                    self.assertIn(title, await page.inner_text("#guideTitle"))
                    self.assertEqual(list(stations.configurations(w, self.p))[1], untouched)
                await page.click("#worldStationDevices")
                await page.wait_for_selector("#worldStationRights #deviceChoices")
                with desk.db:
                    w.displays.revoke(self.p, "tisch")
                await page.wait_for_selector("#worldStationPanel", state="hidden")
                self.assertEqual(await page.inner_text("#worldStationNotice"), "Diese Kopplung ist nicht mehr verfügbar.")
                self.assertEqual(await page.text_content("#worldStationTitle"), "")
                self.assertFalse(await page.is_visible("#deviceChoices"))
                self.assertEqual(await buttons.count(), 1)
                await buttons.first.click()
                await page.evaluate("()=>window.deskReset()")
                self.assertEqual(await page.text_content("#worldStationTitle"), "")
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
