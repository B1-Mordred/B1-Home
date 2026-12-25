"""Chromium · workspace and activity-specific cards, no external traffic."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration


class Browser(baseline.Browser):
    test_initiative = None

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

        station.router.add_get("/terminal.{ext:html|css|js}", asset)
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
                await owner.click("#worldTerminals > summary")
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
                await owner.check("#worldTalk")
                await owner.click("#worldPair")
                await confirm()
                await panel.wait_for_selector('#status:has-text("Warte")')
                self.assertFalse(await panel.is_visible("#display"))
                from types import SimpleNamespace
                from unittest.mock import AsyncMock, Mock
                from test_cues import cue_wav
                hub = self.front.speakers
                who = SimpleNamespace(cap=lambda src: 3, rights={"term/werkbank": ["world"]})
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
                    self.assertTrue(await panel.evaluate("()=>tracks.every(t=>t.readyState==='ended')"))
                self.assertFalse(errors, errors)
            finally:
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


if __name__ == "__main__":
    unittest.main()
