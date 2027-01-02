"""Exercise the room panel with real browser cookies, sockets and a synthetic red frame."""

import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from playwright.async_api import async_playwright, expect

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / folder) for folder in (".", "tests")]
import test_cameras as fixture
from test_integration import secret


class Browser(fixture.RoomRig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = os.environ.copy()
        await super().asyncSetUp()
        os.environ.update(env)

    async def test_camera_live_url_keeps_secure_transport_host_and_port(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page()
                await page.add_script_tag(path=str(Path(__file__).resolve().parents[1] / "app/static/rooms.js"))
                for web, sock in (("https", "wss"), ("http", "ws")):
                    for host in ("labor.invalid:8443", "127.0.0.1:8080", "[::1]:9090"):
                        target = await page.evaluate("u=>roomLiveURL(new URL(u))", f"{web}://{host}/")
                        self.assertEqual(target, f"{sock}://{host}/api/rooms/live")
            finally:
                await browser.close()

    async def test_event_limits_before_camera_access(self):
        from app import authority
        from app.cameras import policy

        self.front.desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        accepted = []
        grant = policy.grant

        def verify_only(desk, scope, device, args, *, admin=None):
            checked = grant(desk, scope, device, args, admin=admin)
            accepted.append((*checked.quiet, checked.maximum, checked.linger))
            raise ValueError("Teststopp nach der Prüfung und vor der Ticketausgabe")

        self.startpatch(patch.object(policy, "grant", verify_only))
        fields = ["#quietStart", "#quietEnd", "#sceneMaximum", "#sceneLinger"]
        defaults = (22, 7, 2, 10)
        custom = (21, 6, 4, 12)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                page.set_default_timeout(7000)
                errors, tickets = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))

                def action(req, name):
                    return req.url.endswith("/api/rooms") and req.method == "POST" and req.post_data_json["action"] == name

                page.on("request", lambda r: tickets.append(r.post_data_json) if action(r, "ticket") else None)

                async def check_defaults():
                    self.assertEqual([await page.input_value(f) for f in fields], list(map(str, defaults)))
                    self.assertEqual(await page.locator("#sceneSettings [aria-invalid]").count(), 0)

                async def open_events():
                    await page.click("#roomNav")
                    await page.fill("#roomCode", secret("login"))
                    await page.click("#roomUnlock")
                    await page.select_option("#roomCap", "4")
                    for flag in ("detect", "presence", "events"):
                        await page.check("#room_" + flag)
                    await check_defaults()

                async def leave(button):
                    async with page.expect_response(lambda r: action(r.request, "end")):
                        await page.click(button)

                async def fill(values):
                    for field, value in zip(fields, values):
                        await page.fill(field, str(value))

                async def verify(values):
                    start, end, maximum, linger = values
                    await page.click("#roomOpen")
                    await page.wait_for_selector("#confirm[open]")
                    self.assertIn(
                        f"Ruhezeit {start}–{end} Uhr · über {maximum} Personen · ab {linger} Minuten",
                        await page.text_content("#preview"),
                    )
                    async with page.expect_response(lambda r: action(r.request, "ticket")) as response:
                        await page.click('#confirm button[value="yes"]')
                    self.assertEqual((await response.value).status, 403)  # deliberate stop in verify_only
                    self.assertEqual(accepted[-1], values)
                    self.assertEqual(tickets[-1]["quiet"], [start, end])
                    self.assertEqual((tickets[-1]["maximum"], tickets[-1]["linger"]), (maximum, linger))
                    self.assertFalse(self.rooms.live or self.rooms.tickets)

                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await open_events()
                await fill(custom)
                await leave("#deskClose")
                await page.click("#work")
                await open_events()
                await fill(("", "", "", ""))
                for field, default, low, high in zip(fields, defaults, (0, 0, 1, 1), (23, 23, 10, 60)):
                    for invalid in ("", str(low - 1), str(high + 1), "1.5"):
                        await page.fill(field, invalid)
                        await page.click("#roomOpen")
                        self.assertFalse(await page.is_visible("#confirm"))
                        self.assertTrue(await page.locator(field).evaluate("e => e === document.activeElement"))
                        self.assertEqual(await page.get_attribute(field, "aria-invalid"), "true")
                        self.assertIn(f"von {low} bis {high}", await page.text_content("#sceneLimitError"))
                    await page.fill(field, str(default))
                await page.fill("#sceneLinger", "")
                await page.uncheck("#room_events")
                await page.click("#roomOpen")
                await page.wait_for_selector("#confirm[open]")
                self.assertNotIn("Ruhezeit", await page.text_content("#preview"))
                await page.click('#confirm button[value="no"]')
                self.assertFalse(tickets)
                await page.check("#room_events")
                await page.fill("#sceneLinger", "10")
                await verify(defaults)
                for values in ((0, 23, 1, 60), (23, 0, 10, 1), (0, 0, 2, 10), custom):
                    await fill(values)
                    await verify(values)
                self.assertEqual(len(accepted), 5)
                await leave('#deskNav [data-panel="sources"]')
                await open_events()
                await fill(custom)
                await leave("#deskClose")
                await page.click("#prefs")
                await page.click("#knowledge")
                await page.wait_for_function("()=>document.querySelector('#scope').value==='Allgemein'")
                await page.fill("#scope", "Zweitprojekt")
                async with page.expect_response(lambda r: "/api/knowledge?" in r.url):
                    await page.click("#settings button")
                await page.click("#library form[method=dialog] button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Zweitprojekt")')
                await page.click("#roomNav")
                await page.wait_for_selector('#roomStatus:has-text("keine Kamera")')
                await check_defaults()
                self.assertFalse(await page.is_visible("#roomSelect"))
                self.assertFalse(self.rooms.live or self.rooms.tickets or self.rooms.arms)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_situations(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#roomNav")
                await page.fill("#roomCode", secret("login"))
                await page.click("#roomUnlock")
                await page.wait_for_selector("#roomOpen")
                self.assertTrue(await page.is_disabled("#room_presence"))
                await page.check("#room_detect")
                await page.check("#room_presence")
                await page.check("#room_locate")
                self.assertTrue(await page.is_disabled("#room_events"))
                self.assertTrue(await page.is_disabled("#room_face"))
                with patch("app.cameras.detect.infer", return_value=[]):
                    await page.click("#roomOpen")
                    await page.wait_for_selector('#preview:has-text("Gegenstände merken")')
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector("#roomCards canvas")
                    stream = next(iter(self.rooms.live))

                    for t in (time.monotonic() - 1, time.monotonic()):
                        stream.scene.update(
                            [fixture.person(), dict(fixture.person(), label="Handy")], t, 10
                        )
                    await page.click("#sceneRefresh")
                    await page.wait_for_selector('#sceneRooms:has-text("Eine Person")')
                    await page.fill("#sceneSearch", "handy")
                    await page.wait_for_selector('#sceneMatches:has-text("Handy")')
                    await page.fill("#sceneSearch", "Tasse")
                    await page.wait_for_selector('#sceneMatches:has-text("Keine passende")')
                    await page.set_viewport_size({"width": 390, "height": 844})
                    self.assertTrue(
                        await page.evaluate(
                            "()=>{const p=document.querySelector('#desk');return p.scrollWidth<=p.clientWidth+1;}"
                        )
                    )
                    await page.click("#roomPrivacy")
                    await page.wait_for_selector('#roomStatus:has-text("Alle Kameras")')
                    self.assertFalse(await page.locator("#sceneRooms section").count())
                    self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_dual_camera_profiles_and_privacy(self):
        from contextlib import asynccontextmanager

        devices = fixture.config.parse(json.dumps([
            dict(fixture.DEVICE, profile="wide", name="Eingang", note="Weitwinkel"),
            dict(fixture.DEVICE, id="zoom", profile="zoom", name="Eingang", note="Türbereich"),
        ]))
        self.startpatch(patch.dict(fixture.ALL, devices, clear=True))

        async def prepare(camera):
            camera.profiles = ["wide", "sub", "zoom"]
            camera.ptz = camera.profile == "zoom"
            camera.channels = [
                dict(profile=name, source=2 if name == "zoom" else 1, video=True,
                     ptz=name == "zoom", mic=name == "zoom", output=name == "zoom",
                     selected=name == camera.profile)
                for name in camera.profiles
            ]
            camera.stream = "/" + camera.profile

        @asynccontextmanager
        async def offer(pipe, output):
            self.assertTrue(pipe.probe)
            yield dict(video=True, listen=pipe.camera.ptz, talk=pipe.camera.ptz)

        self.startpatch(patch.object(fixture.onvif.Camera, "prepare", prepare))
        self.startpatch(patch.object(fixture.onvif.Camera, "stop", AsyncMock()))
        self.startpatch(patch.object(fixture.relay.Relay, "open", offer))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#nodesNav")
                await page.click("#guideStart")
                await page.click('#guideLinks [data-path="camera"]')
                await expect(page.locator("#guideTitle")).to_contain_text("Kanal prüfen")
                await page.click("#guideBack")
                await expect(page.locator("#guidePosition")).to_contain_text("1 von")
                await page.click('#guideLinks [data-path="camera"]')
                await page.fill("#roomCode", secret("login"))
                await page.click("#roomUnlock")
                names = await page.locator("#roomDevice option").all_text_contents()
                self.assertEqual(len(names), 2)
                for n, device in enumerate(("diele", "zoom"), 1):
                    if n == 2:
                        await page.set_viewport_size({"width": 390, "height": 844})
                    expected = f"Eingang · Kanal {n}/2 · Diele · " + devices[device]["note"]
                    self.assertEqual(names[n-1], expected)
                    await page.select_option("#roomDevice", device)
                    self.assertTrue(await page.locator("#desk").evaluate("e => e.scrollWidth<=e.clientWidth+1"))
                    await page.click('[data-setup="camera"]')
                    await expect(page.locator("#guideTitle")).to_contain_text("Kanal prüfen")
                    await page.click("#roomProbe")
                    await expect(page.locator("#guideTitle")).to_contain_text("Kanal geprüft · " + expected)
                    await page.wait_for_selector(f'#roomStatus:has-text("{expected}"):has-text("Bildquelle 2")')
                    info = await page.text_content("#roomStatus")
                    self.assertIn("sub · Bildquelle 1", info)
                    self.assertIn("zoom · Bildquelle 2 · PTZ · Kameraton · Audioausgang", info)
                    self.assertIn("Gewählt · " + devices[device]["profile"], info)
                    self.assertIn("Sprechtaste " + ("fehlt" if n == 1 else "angeboten"), info)
                    self.assertNotIn(fixture.DEVICE["host"], info)
                    self.assertNotIn(fixture.DEVICE["password"], info)
                    self.assertEqual(len(self.rooms.live), n-1)
                    await page.click("#roomOpen")
                    await page.wait_for_selector(f'#preview:has-text("{expected}")')
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_function("""n => {
                      const frames = [...document.querySelectorAll('#roomCards canvas')];
                      return frames.length === n && frames.every(c =>
                        c.getContext('2d').getImageData(400,200,1,1).data[0] > 200);
                    }""", arg=n)
                self.assertEqual(len(self.rooms.live), 2)
                await page.click("#roomPrivacy")
                await page.wait_for_selector('#roomStatus:has-text("Alle Kameras")')
                self.assertEqual(await page.locator("#roomCards canvas").count(), 0)
                await expect(page.locator("#setupGuide")).to_be_hidden()
                self.assertFalse(self.rooms.live or self.rooms.arms or self.rooms.tickets)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_rooms(self):
        chromium = os.getenv("CHROMIUM")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=chromium,
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on(
                    "console",
                    lambda m: (
                        errors.append(m.text[:200]) if m.type == "error" and "401" not in m.text else None
                    ),
                )
                page.set_default_timeout(6500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#roomNav")
                await page.fill("#roomCode", secret("login"))
                await page.click("#roomUnlock")
                await page.wait_for_selector("#roomOpen")
                self.assertTrue(await page.is_checked("#room_video"))
                self.assertFalse(await page.is_checked("#room_listen"))
                self.assertTrue(await page.is_disabled("#room_follow"))
                await page.check("#room_listen")
                await page.click("#roomOpen")
                await page.wait_for_selector('#preview:has-text("Diele")')
                await page.click('#confirm button[value="yes"]')
                await page.wait_for_function("""() => document.querySelector('#roomCards canvas')
                  ?.getContext('2d').getImageData(400,200,1,1).data[0] > 200""")
                self.assertEqual(len(self.rooms.live), 1)
                await page.click('#roomCards button:has-text("Livefenster")')
                await page.wait_for_selector('#desk .livePane canvas')
                await page.click('#desk .livePane button:has-text("Andocken")')
                await page.wait_for_selector("#roomCards canvas")
                await page.click('#roomCards button:has-text("Mithören beenden")')
                await page.wait_for_selector('#roomCards button:has-text("Am B1 mithören")')
                self.assertFalse(next(iter(self.rooms.live)).monitor)
                await page.click('#roomCards button:has-text("Am B1 mithören")')
                await page.wait_for_selector('#roomCards small:has-text("Sprachbefehle pausiert")')
                self.assertTrue(next(iter(self.rooms.live)).monitor)
                await page.set_viewport_size({"width": 390, "height": 840})
                self.assertTrue(
                    await page.evaluate("""() => {
                    let d=document.getElementById('desk');return d.scrollWidth<=d.clientWidth+1;}""")
                )
                await page.click('#roomCards button:has-text("Livefenster")')
                await page.wait_for_selector('#desk .livePane canvas')
                await page.click("#roomPrivacy")
                await page.wait_for_selector('#roomStatus:has-text("Alle Kameras")')
                self.assertEqual(await page.locator("#roomCards canvas, #desk .livePane canvas").count(), 0)
                self.assertFalse(self.rooms.live)
                self.assertFalse(self.rooms.arms)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
