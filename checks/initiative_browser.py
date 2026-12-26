"""JARVIS 5.0, local owner UI with simulated services and real Chromium."""

import os
from datetime import timedelta
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import AsyncMock

from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / folder) for folder in (".", "tests")]
import test_integration as integration
from app import personal as pe
from app.initiative.signals import local


class Browser(unittest.IsolatedAsyncioTestCase):
    startpatch = integration.Integration.startpatch
    listen = integration.Integration.listen

    async def asyncSetUp(self):
        env = os.environ.copy()
        await integration.Integration.asyncSetUp(self)
        os.environ.update(env)
        # Drive evaluation at deterministic times regardless of Docker startup latency.
        self.front.desk.initiative.tick = AsyncMock()

    async def test_initiative(self):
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
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                key = integration.secret("login")

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("bestätigt")')

                await page.fill("#code", key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#initiativeNav")
                await page.wait_for_selector('#initMode:has-text("Pausiert")')
                self.assertEqual(await page.input_value("#initSim"), "yes")
                self.assertTrue(await page.is_disabled("#initAddGoal"))
                await page.fill("#initFrom", "0")
                await page.fill("#initTo", "0")
                await page.check("#initAgenda")
                await page.check("#initLearn")
                await page.click("#initSave")
                await confirm("Simulation")
                await page.wait_for_selector('#initMode:has-text("Simulation")')
                await page.click("#initGoals summary")
                await page.fill("#initGoal", "Montierung")
                await page.fill("#initSteps", "Maße kontrollieren\nTest vorbereiten")
                stamp = int(time.time())
                await page.fill("#initDue", local(stamp + 10 * 86400).strftime("%Y-%m-%dT12:00"))
                await page.click("#initAddGoal")
                await confirm("Test vorbereiten")
                await page.wait_for_selector('#initRules:has-text("Montierung")')
                await page.click("#initTest")
                await page.wait_for_selector('#initTestResult:has-text("Maße kontrollieren")')
                p = "Allgemein"
                engine = self.front.desk.initiative
                self.front.governor.data.update(free=12000, cpu=0, battery=False)
                self.front.governor.last = time.monotonic()
                await engine.evaluate(p, stamp)
                self.assertFalse(pe.items(engine.db, p))
                self.assertEqual(self.front.desk.count(p), 0)
                await page.click("#deskReload")
                await page.wait_for_selector('#initHistory:has-text("Simulation")')
                await page.click("#initWhy")
                await page.wait_for_selector('#initReason:has-text("Stufe 2")')
                for n in (1, 2, 3):
                    noon = local(stamp).replace(hour=12) - timedelta(days=n)
                    engine.remember(p, "comparison", int(noon.timestamp()))
                await engine.evaluate(p, stamp + 1900)
                await page.click("#deskReload")
                await page.get_by_text("XLSX-Vergleich entwerfen", exact=True).click()
                self.assertEqual(await page.input_value("#resultFormat"), "xlsx")
                self.assertTrue(await page.is_checked("#compareValues"))
                self.assertTrue(await page.is_checked("#grounded"))
                self.assertFalse(engine.db.execute("SELECT id FROM plans").fetchone())
                await page.click("#initiativeNav")
                await page.set_viewport_size({"width": 390, "height": 844})
                self.assertTrue(
                    await page.evaluate(
                        "()=>{const p=document.querySelector('#desk');return p.scrollWidth<=p.clientWidth+1;}"
                    )
                )
                # A pending read must not defer an explicit pause.
                import asyncio
                release = asyncio.Event()

                async def hold(route):
                    await release.wait()
                    await route.abort()

                await page.route("**/api/desk", hold, times=1)
                try:
                    async with page.expect_request("**/api/desk"):
                        await page.click("#deskReload")
                    self.assertTrue(await page.is_disabled("#deskReload"))
                    await page.click("#initQuiet")
                    await page.wait_for_selector('#initStatus:has-text("Ruhe bis")')
                finally:
                    release.set()
                await page.click("#allStop")
                await page.wait_for_selector('#initMode:has-text("Notstopp")')
                self.assertFalse(engine.config(p)[1])
                await page.click("#initRelease")
                await confirm("Stufe 0")
                self.assertEqual(self.front.desk.policy.limit(p, "initiative"), 0)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
