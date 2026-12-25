"""Chromium · owner setup with simulated serial device, no external traffic."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock
from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration


class Browser(baseline.Browser):
    test_initiative = None

    async def test_nodes(self):
        desk = self.front.desk
        desk.nodes.enabled = True
        desk.nodes.call = AsyncMock(return_value=dict(device="esp-000102030405", board="esp32dev"))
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
                    await page.click("#nodeSetup summary")
                    await page.click("#nodeProbe")
                    await confirm("USB-Chip")
                    await page.wait_for_selector('#nodeIdentity:has-text("esp-000102030405")')
                    await page.click("#nodeExample")
                    await page.click("#nodeDraft")
                    await page.wait_for_selector('#nodeWiring:has-text("GPIO 25")')
                    await page.check("#nodeChecked")
                    await page.click("#nodeRegister")
                    await confirm("Eckleuchte")
                    await page.wait_for_selector('#nodeLive:has-text("Neu")')
                    self.assertTrue(await page.is_disabled("#nodeSet"))
                    self.assertEqual(await page.locator("#nodeMap circle").count(), 1)
                    await page.click("#nodeHalt")
                    await page.wait_for_selector('#nodeLive:has-text("Pausiert")')
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(300)
                    self.assertTrue(
                        await page.evaluate(
                            "() => nodeWorkspace.scrollWidth <= nodeWorkspace.clientWidth+2"
                        )
                    )
                    await page.click("#deskClose")
                    self.assertEqual(await page.text_content("#nodePlan"), "")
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
