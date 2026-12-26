"""Chromium · persistent twin, disposable evidence, simulation and approved routine."""

import json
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
from app.partner import twin


class Browser(baseline.Browser):
    test_initiative = None

    async def test_inventory(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                key = integration.secret("login")

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("Inventar aktualisiert")')

                await page.fill("#code", key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#invNav")
                await page.click("#invNew")
                for k, v in {"Name":"M3-Schrauben","Code":"0123456789","Start":"8","Minimum":"5","Place":"Regal A"}.items():
                    await page.fill("#inv"+k, v)
                await page.click("#invSave")
                await confirm("Anfangsbestand 8")
                await page.wait_for_selector('#invBalance:has-text("8 Stück")')
                await page.fill("#invSearch", "0123456789")
                await page.press("#invSearch", "Enter")
                await page.fill("#invAmount", "4")
                await page.click("#invMove")
                await confirm("Gesamtbestand von 8 auf 4")
                await page.wait_for_selector('#invBalance:has-text("4 Stück")')
                await page.click("#invPlan summary")
                await page.fill("#invHold","2")
                await page.click("#invReserve")
                await confirm("Reservierung von 0 auf 2")
                await page.wait_for_selector('#invCommitments:has-text("reserviert 2")')
                await page.click("#invCatalog summary")
                await page.fill("#invAliases","Zylinderschrauben")
                await page.fill("#invProps","Material = Edelstahl")
                await page.fill("#invTerm","Schraube M3")
                await page.click("#invUpdateCatalog")
                await confirm("Edelstahl")
                await page.wait_for_selector('#invBalance:has-text("4 Stück")')
                await page.fill("#invSearch","Zylinderschrauben")
                await page.wait_for_selector('#invList button:has-text("M3-Schrauben")')
                await page.click("#invOverview summary")
                await page.click('#invShopping button:has-text("1 Stück")')
                await page.click("#invOverview summary")
                from app import pixels
                from test_jarvis90 import picture
                import base64

                async def decode(op,raw):
                    self.assertEqual(op,"barcode")
                    return pixels.barcode(json.loads(raw))

                await page.click("#invScanner summary")
                with patch("app.shelf.application",side_effect=decode):
                    async with page.expect_file_chooser() as picker:
                        await page.click("#invScanFile")
                    await (await picker.value).set_files(dict(name="code.png",mimeType="image/png",
                        buffer=base64.b64decode(picture("QRCode","B1:0123456789"))))
                    await page.wait_for_selector('#invScanInfo:has-text("ausgewählt")')
                await page.click("#invLog summary")
                await page.wait_for_selector('#invEvents:has-text("Entnahme")')
                await page.set_viewport_size({"width":390, "height":844})
                await page.click('#invFilters [data-filter="low"]')
                await page.click("#invList button")
                await page.wait_for_selector('#invList:has-text("1 Stück fehlt")')
                self.assertTrue(await page.evaluate("()=>desk.scrollWidth<=desk.clientWidth+1"))
                await page.click("#deskClose")
                self.assertFalse(await page.text_content("#invTitle"))
                self.assertFalse(await page.input_value("#invProps"))
                self.assertFalse(await page.text_content("#invShopping"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_console(self):
        desk = self.front.desk
        desk.files.root = Path(self.temp.name) / "project"
        desk.files.root.mkdir()
        p, name = "Allgemein", "Basis.json"
        body = json.dumps(dict(parts=[dict(name="Basis", shape="box", size=[78, 64, 7])]))
        desk.files._commit(p, name, body.encode(), None)
        rows = twin.from_cad(desk, p, {"path": name}, {})
        rows["1 Basis · X"]["value"] = "80"
        twin.save(desk.db, p, rows, "Konstruktion", int(time.time()))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 850})
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: external.append(r.url)
                        if r.url.startswith("http") and not r.url.startswith(origin) else None)
                page.set_default_timeout(8000)
                await page.goto(origin)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.wait_for_selector("#main[data-view=voice] #work:enabled")
                await page.wait_for_function("() => wave.width >= 520")
                await page.evaluate("window.firstRing = document.querySelector('#wave')")
                await page.evaluate("window.frameOne = firstRing.toDataURL()")
                await page.wait_for_function("() => firstRing.toDataURL() !== frameOne")
                wide = await page.locator("#core").bounding_box()
                mic = await page.locator("#mic").bounding_box()
                await page.click("#dockToggle")
                await page.click("#dockMeasure")
                await page.wait_for_selector('#deltaSize:has-text("2,0")')
                self.assertEqual(await page.inner_text("#targetSize"), "80,0 mm")
                self.assertEqual(await page.inner_text("#fileSize"), "78,0 mm")
                self.assertIn("Basis.json", await page.inner_text("#measureInfo"))
                self.assertTrue(await page.is_hidden("#demoModel"))
                await page.wait_for_function("""() => {
                    const c=document.querySelector('#modelView');
                    return c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data[3]===255;
                }""")
                await page.evaluate("window.modelOne = modelView.toDataURL()")
                await page.locator("#modelView").press("ArrowLeft")
                await page.wait_for_function("() => modelView.toDataURL() !== modelOne")
                await page.select_option("#measureAxis", "2")
                self.assertEqual(await page.inner_text("#fileSize"), "7,0 mm")
                async with page.expect_download() as download:
                    await page.click("#measureReport")
                report = await (await download.value).path()
                self.assertIn("Basis · Breite · Soll 80,0 mm · Ist 78,0 mm", report.read_text())
                await page.wait_for_function("() => !core.getAnimations().length")
                small = await page.locator("#core").bounding_box()
                self.assertLess(small["width"], wide["width"] / 3)
                self.assertEqual(mic, await page.locator("#mic").bounding_box())
                self.assertTrue(await page.evaluate("firstRing === document.querySelector('#wave')"))
                await page.click("#core")
                await page.wait_for_selector("#main[data-view=voice] #wave")
                self.assertEqual(await page.text_content("#measureProject"), "")
                await page.emulate_media(reduced_motion="reduce")
                await page.set_viewport_size({"width": 390, "height": 844})
                await page.click("#work")
                await page.click("#dimensionNav")
                await page.wait_for_selector("#measureData")
                self.assertTrue(await page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                self.assertTrue(await page.evaluate("!core.getAnimations().length"))
                self.assertEqual(await page.get_attribute("#mic", "aria-pressed"), "false")
                await page.keyboard.press("Escape")
                await page.wait_for_selector("#main[data-view=voice]")
                await page.keyboard.press("a")
                self.assertEqual(await page.input_value("#question"), "a")
                await page.keyboard.press("Escape")
                await page.click("#prefs")
                await page.click("#logout")
                await page.wait_for_selector("#gate")
                self.assertFalse(errors, errors)
                self.assertFalse(external, external)
            finally:
                await browser.close()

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
                await page.click("#prefs")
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
