"""Exercise the room panel with real browser cookies, sockets and a synthetic red frame."""

import os
import sys
import unittest
from pathlib import Path

from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / folder) for folder in (".", "tests")]
import test_cameras as fixture
from test_integration import secret


class Browser(fixture.RoomRig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = os.environ.copy()
        await super().asyncSetUp()
        os.environ.update(env)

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
                await page.click("#roomPrivacy")
                await page.wait_for_selector('#roomStatus:has-text("Alle Kameras")')
                self.assertEqual(await page.locator("#roomCards canvas").count(), 0)
                self.assertFalse(self.rooms.live)
                self.assertFalse(self.rooms.arms)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
