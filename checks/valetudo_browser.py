"""Full local Valetudo consent flow in Chromium. Real web, simulated robot."""

import os
import sys
import unittest
from pathlib import Path

from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration
from test_valetudo import Sim

from app import authority


class Browser(baseline.Browser):
    test_initiative = None

    async def test_vacuum(self):
        desk = self.front.desk
        desk.vacuum.enabled = True
        sim = Sim()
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
                    await page.fill("#vacId", "flur")
                    await page.select_option("#vacCap", "4")
                    await page.click("#vacPair")
                    await confirm("Roboter binden")
                    await page.wait_for_selector('#vacVitals:has-text("90 %")')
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
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(300)
                    self.assertTrue(
                        await page.evaluate(
                            "() => nodeWorkspace.scrollWidth <= nodeWorkspace.clientWidth+2"
                        )
                    )
                    await page.click("#deskClose")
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
