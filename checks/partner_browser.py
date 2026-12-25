"""Chromium · persistent twin, disposable evidence, simulation and approved routine."""

import os
import time
from types import SimpleNamespace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration
from test_jarvis60 import studio


class Browser(baseline.Browser):
    test_initiative = None

    async def test_partner(self):
        desk = self.front.desk
        desk.files.root = Path(self.temp.name) / "project"
        desk.files.root.mkdir()
        key = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 920})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("bestätigt")')

                async def fits():
                    self.assertTrue(
                        await page.evaluate(
                            "()=>{const p=document.querySelector('#desk');return p.scrollWidth<=p.clientWidth+1;}"
                        )
                    )

                async def tab(name):
                    await page.click('#labTabs button[data-tab="' + name + '"]')

                await page.fill("#code", key)
                await page.click("#login button")
                await page.click("#dockToggle")
                await page.click("#dockLab")
                await page.wait_for_selector("#labCount strong")
                await tab("labModel")
                await page.click("#labForm summary")
                for id, value in {"Name": "Rohr", "Value": "80", "High": "86", "Why": "Messung"}.items():
                    await page.fill("#lab" + id, value)
                await page.select_option("#labUnit", "mm")
                await page.click("#labNode")
                await confirm("Merkmal speichern")
                await page.wait_for_selector('#labRows:has-text("Rohr")')
                await page.click("#labForm summary")
                await page.select_option("#labRoot", "Rohr")
                await page.fill("#labTarget", "91")
                await page.click("#labSimulate")
                await page.wait_for_selector('#labResult:has-text("Grenzen")')
                await page.click('#labChoices button:has-text("86")')
                await confirm("Variante übernehmen")
                await page.wait_for_selector('#labRows:has-text("86 mm")')
                await fits()
                if os.getenv("B1_QA_SCREEN"):
                    await page.screenshot(path=os.environ["B1_QA_SCREEN"] + ".png")
                await page.click("#labPin")
                await page.wait_for_selector(".labPane")
                await page.locator(".labPane strong").press("ArrowLeft")
                await page.click("#work")
                await page.click("#partnerNav")
                await tab("labLearn")
                await page.click("#labBegin")
                await page.wait_for_selector("#labRecord")
                await page.click("#labCancel")
                await page.click("#partnerNav")
                await page.click("#labSample")
                await page.wait_for_selector(
                    '#labDemonstration:has-text("Variante A")', state="attached"
                )
                with (
                    patch("app.flows.shelf.application", studio),
                    patch(
                        "app.delegation.runner.shutil.disk_usage",
                        return_value=SimpleNamespace(free=8 * 1024**3),
                    ),
                ):
                    await page.click("#labTrial")
                    await page.wait_for_selector("#labLearnNow:enabled")
                    await page.click("#labLearnNow")
                    await confirm("Fähigkeit aktivieren")
                    await page.wait_for_selector('#labSkills:has-text("Aktiv")')
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await fits()
                    if os.getenv("B1_QA_SCREEN"):
                        await page.screenshot(path=os.environ["B1_QA_SCREEN"] + "-mobile.png")
                    await page.click('#labSkills button:has-text("Auftrag prüfen")')
                    await confirm("Montagebericht")
                    await page.wait_for_selector('#wOrders:has-text("Montagebericht")')
                    await page.click('#wOrders button:has-text("Ablage prüfen")')
                    await page.fill("#extraCode", key)
                    self.front.governor.data.update(free=12000, cpu=0, battery=False)
                    self.front.governor.last = time.monotonic()
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("abgelegt")')
                await page.click("#partnerNav")
                await tab("labMetrics")
                await page.wait_for_selector('#labHealth:has-text("Lernprobe")')
                await fits()
                await page.click("#deskClose")
                await page.click("#logout")
                await page.wait_for_selector(".labPane", state="detached")
                self.assertFalse(errors, errors)
            except Exception:
                print("UI status", (await page.text_content("#deskMessage"))[:160], errors[:3])
                raise
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
