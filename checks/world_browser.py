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
