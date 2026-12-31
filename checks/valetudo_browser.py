"""Full local Valetudo consent flow in Chromium. Real web, simulated robot."""

import asyncio
import os
import sys
import time
import unittest
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration
from test_survey import grid
from test_valetudo import Sim

from app import authority
from app.valetudo import protocol as v


class Browser(baseline.Browser):
    test_initiative = None

    async def check_vacuum_actions(self, page, sim, confirm):
        async def actions(status, allowed, reason):
            await page.locator("#vacState").filter(has_text=status).wait_for()
            await page.locator("#vacNotice").filter(has_text=reason).wait_for()
            for action in ("start", "pause", "empty", "home", "locate"):
                self.assertEqual(await page.is_enabled(f'[data-vac="{action}"]'), action in allowed)
            for button in ("#vacSim", "#vacClean"):
                self.assertEqual(await page.is_enabled(button), "start" in allowed)
            self.assertTrue(await page.is_enabled("#vacStop"))

        docked = {"start", "empty", "home", "locate"}
        await actions("An der Station", docked, "Pause ist nur")
        await page.click('[data-vac="start"]')
        await page.wait_for_selector("#confirm[open]")
        sim.feed.ingest(v.STATUS, b"cleaning")
        await confirm("Reinigung starten")
        await page.locator("#deskMessage").filter(has_text="kein neuer Start").wait_for()
        await actions("Reinigung läuft", {"pause", "home", "locate"}, "Absaugen ist nur")
        sim.feed.ingest(v.STATUS, b"paused")
        await actions("Pausiert", {"start", "home", "locate"}, "Pause ist nur")
        await page.select_option("#vacMode", "vacuum")
        self.assertTrue(await page.is_disabled("#vacClean"))
        self.assertTrue(await page.is_enabled('[data-vac="start"]'))
        await page.select_option("#vacMode", "")
        sim.feed.values["state"] = (time.monotonic() - v.FRESH - 1, "docked", 1)
        await actions("Keine aktuelle Verbindung", set(), "Kein aktueller Gerätestatus")
        sim.feed.ingest(v.STATUS, b"docked")
        await actions("An der Station", docked, "Pause ist nur")
        self.assertFalse(sim.sent)

    async def test_vacuum(self):
        desk = self.front.desk
        desk.vacuum.enabled = True
        sim = Sim()
        sim.feed.ingest(v.MAP, grid())
        desk.vacuum.call = sim.call
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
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
                    await page.click("#nodesNav")
                    await page.fill("#nodeRoom", "Wohnzimmer")
                    await page.click("#nodeAddObject")
                    await page.fill('#nodeObjects input[data-key="name"]', "Sofa")
                    await page.click("#nodeRoomSave")
                    await confirm("Wohnzimmer")
                    await page.wait_for_selector("#nodeMap .nodeItem")
                    for invalid in ("nicht-registriert", "kein/thema"):
                        await page.get_by_label("Vorhandene MQTT-Kennung").fill(invalid)
                        await page.select_option("#vacCap", "2")
                        await page.click("#vacPair")
                        hint = page.locator("#deskMessage").filter(has_text="Bindung nicht möglich")
                        await hint.wait_for()
                        self.assertIn("kein Fahrbefehl", await hint.text_content())
                        self.assertNotIn("Unbestätigte Befehle", await hint.text_content())
                        self.assertFalse(desk.vacuum.rows())
                        self.assertFalse(sim.sent)
                    await page.fill("#vacId", "flur")
                    await page.select_option("#vacCap", "4")
                    await page.click("#vacPair")
                    await confirm("Roboter binden")
                    await page.wait_for_selector('#vacVitals:has-text("90 %")')
                    await page.locator("#vacNotice").filter(has_text="Browser unter").wait_for()
                    self.assertTrue(await page.is_disabled('[data-vac="start"]'))
                    self.assertTrue(await page.is_enabled("#vacStop"))
                    self.assertFalse(sim.sent)
                    await page.click("#deviceSetup summary")
                    await page.fill("#deviceCode", key)
                    await page.click("#deviceUnlock")
                    await page.click("#deviceList")
                    await page.select_option("#accessDevice", label="Sauger · flur (flur)")
                    await page.select_option("#accessActor", label="Dieser Browser")
                    await page.fill("#accessCode", key)
                    await page.click("#deviceAllow")
                    await page.locator("#preview").filter(has_text="Dieser Browser").wait_for()
                    await page.click('#confirm button[value="yes"]')
                    await page.locator("#deviceGrants").filter(has_text="Dieser Browser").wait_for()
                    await page.click("#deviceLock")
                    await self.check_vacuum_actions(page, sim, confirm)
                    await page.click("#vacMapping summary")
                    await page.click("#vacLink")
                    await confirm("Raum zuordnen")
                    await page.wait_for_selector("#nodeMap .vacMarker")
                    await page.select_option("#vacTarget", "room/Wohnzimmer")
                    await page.click("#vacSim")
                    await page.wait_for_selector('#deskMessage:has-text("Simulation")')
                    self.assertFalse(sim.sent)
                    await page.click("#vacClean")
                    await confirm("Raum reinigen")
                    await page.wait_for_selector('#vacNotice:has-text("Rückmeldung")')
                    self.assertEqual(len(sim.sent), 1)
                    self.assertIn("MapSegmentationCapability", sim.sent[0][0])
                    await page.click("#vacStop")
                    await page.wait_for_selector('#deskMessage:has-text("STOP gesendet")')
                    self.assertEqual(sim.sent[-1][1], "STOP")
                    sent = list(sim.sent)
                    await page.click("#surveyPanel > summary")
                    await page.click("#surveyReport")
                    await page.wait_for_selector('#surveyMeta:has-text("Live-Vorschau")')
                    self.assertTrue(await page.is_disabled("#surveyRows input"))
                    await page.click("#surveyStart")
                    await confirm("Messreihe beginnen")
                    await page.wait_for_selector('#surveyStatus:has-text("Erfassung aktiv")')
                    for _ in range(2):
                        sim.feed.ingest(v.STATUS, b"cleaning")
                        sim.feed.ingest(v.MAP, grid())
                        sim.feed.ingest(v.STATUS, b"docked")
                        sim.feed.ingest(v.MAP, grid())
                        await desk.vacuum.tick(desk.vacuum.rows("Allgemein")[0])
                        await asyncio.gather(*tuple(desk.vacuum.tasks))
                    await page.wait_for_selector('#surveyStatus:has-text("2 Fahrten")')
                    await page.click("#surveySetup summary")
                    for i, (axis, cm) in enumerate([("width", "320"), ("depth", "220")]):
                        await page.select_option(f"#surveyRef{i}", axis + "/Wohnzimmer")
                        await page.fill(f"#surveyCm{i}", cm)
                    await page.click("#surveyReport")
                    await page.wait_for_selector('#surveyMeta:has-text("Restabweichung")')
                    self.assertEqual(await page.locator("#surveyMap rect").count(), 2)
                    self.assertFalse(await page.is_checked("#surveyRows input"))
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(300)
                    self.assertTrue(
                        await page.evaluate(
                            "() => nodeWorkspace.scrollWidth <= nodeWorkspace.clientWidth+2"
                        )
                    )
                    await page.check("#surveyRows input")
                    await page.click("#surveyApply")
                    await confirm("320 × 220")
                    await page.wait_for_selector("#surveyUndo:enabled")
                    await page.click("#surveyPanel > details > summary")
                    async with page.expect_download() as grab:
                        await page.click("#surveyExport")
                        await confirm("Sweet Home 3D")
                    download = await grab.value
                    self.assertEqual(download.suggested_filename, "B1-Grundriss.sh3d")
                    with ZipFile(await download.path()) as archive:
                        self.assertIn(b'x="320"', archive.read("Home.xml"))
                    self.assertEqual(sim.sent, sent)
                    await page.click("#deskClose")
                    self.assertEqual(await page.text_content("#surveyStatus"), "")
                    self.assertEqual(await page.text_content("#vacVitals"), "")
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
