"""Location UI through Chromium. Synthetic positions, private fields, no outside network."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from playwright.async_api import async_playwright, expect

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/f) for f in (".","tests","checks")]
from browser_roles import ordinary_browser
import initiative_browser as baseline
import test_integration as integration
import test_location
from app import authority


class Browser(baseline.Browser):
    test_initiative=None

    async def test_system_admin_local_profile_and_lock_without_location_requests(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 0, dict.fromkeys(authority.TOOLS, 0))
        desk.locations.pull = AsyncMock(side_effect=AssertionError("external request"))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 800})
                page.set_default_timeout(7500)
                await page.goto(str(self.site.make_url("/")))
                code = integration.secret("login")
                await page.fill("#code", code)
                await page.click("#login button")
                await page.click("#work")
                await page.click('button[data-panel="locations"]')
                await expect(page.locator("#siteStatus")).to_contain_text("Nur lokal voreingestellt")
                city = page.locator("#siteForm [name=city]")
                mode = page.locator("#siteForm [name=mode]")
                await expect(page.locator("#siteAdminHelp")).to_contain_text("einzelne Abrufe")
                await expect(page.locator("#siteAdminHelp")).to_be_visible()
                await expect(mode).to_be_enabled()
                await expect(mode).to_have_value("local")
                await expect(page.locator("#siteForm [name=precise]")).not_to_be_checked()
                await city.fill("Beispielstadt")
                await page.fill("#siteCode", code)
                await page.click("#siteSave")
                await expect(page.locator("#siteEdit")).to_be_visible()
                await expect(page.locator("#siteUpdate")).to_be_hidden()
                await page.fill("#siteCode", code)
                await page.click("#siteEdit")
                await expect(city).to_have_value("Beispielstadt")
                await expect(page.locator("#siteDelete")).to_be_visible()
                await page.fill("#siteCode", code)
                await page.click("#manageOpen")
                await page.click("#manageAdminLock")
                await expect(page.locator("#siteForm")).to_be_hidden()
                await expect(city).to_have_value("")
                await expect(page.locator("#siteCode")).to_have_value("")
                await expect(page.locator("#siteDelete")).to_be_hidden()
                desk.locations.pull.assert_not_called()
            finally:
                await browser.close()

    async def test_manual_coordinates_have_separate_hit_targets(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        desk.locations.pull = AsyncMock(side_effect=AssertionError("no fetch"))
        async with async_playwright() as pw:
            for engine in (pw.chromium, pw.firefox, pw.webkit):
                browser = await engine.launch(headless=True)
                try:
                    page = await browser.new_page(viewport={"width": 390, "height": 680})
                    page.set_default_timeout(10000)
                    await page.goto(str(self.site.make_url("/")))
                    await page.fill("#code", integration.secret("login"))
                    await page.click("#login button")
                    await page.click("#work")
                    await page.click('button[data-panel="locations"]')
                    for width in (320, 340, 375, 390, 1280):
                        await page.set_viewport_size({"width": width, "height": 680})
                        for name in ("lat", "lon"):
                            field = page.locator(f"#siteForm [name={name}]")
                            await field.evaluate("e => e.scrollIntoView({block:'center',behavior:'instant'})")
                            hit = await field.evaluate("""e => {
                                const r=e.getBoundingClientRect();
                                return r.width>=120 && [r.left+5,r.left+r.width/2,r.right-5].every(
                                  x=>document.elementFromPoint(x,r.top+r.height/2)===e);
                            }""")
                            self.assertTrue(hit, (engine.name, width, name))
                finally:
                    await browser.close()
        desk.locations.pull.assert_not_called()

    async def test_local_setup(self):
        desk=self.front.desk
        desk.set_policy("Allgemein",4,dict(location=0))
        desk.locations.pull=AsyncMock(side_effect=AssertionError("external request"))
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page(viewport={"width":390,"height":800})
                page.set_default_timeout(6500)
                await page.goto(str(self.site.make_url("/")))
                key=integration.secret("login")
                await page.fill("#code",key)
                await page.click("#login button")
                await ordinary_browser(page)
                await page.click("#work")
                await page.click('button[data-panel="locations"]')
                await page.fill("#siteCode",key)
                await page.click("#siteConfigure")
                city=page.locator("#siteForm [name=city]")
                await city.fill("Beispielstadt")
                await expect(page.locator("#siteForm [name=mode]")).to_be_disabled()
                await expect(page.locator("#siteForm [name=mode]")).to_have_value("local")
                await page.fill("#siteCode",key)
                await page.click("#siteSave")
                await expect(page.locator("#siteConfigure")).to_be_visible()
                await expect(city).to_have_value("")
                await page.fill("#siteCode",key)
                await page.click("#siteConfigure")
                await expect(city).to_have_value("Beispielstadt")
                await expect(page.locator("#siteUpdate")).to_be_hidden()
                desk.locations.pull.assert_not_called()
            finally:
                await browser.close()

    async def test_location(self):
        desk=self.front.desk
        desk.set_policy("Allgemein",4,dict.fromkeys(authority.TOOLS,4))
        desk.locations.pull=AsyncMock(side_effect=test_location.Sites.responses)
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page(viewport={"width":1280,"height":920},permissions=["geolocation"],
                                            geolocation={"latitude":48.2,"longitude":11.2})
                page.set_default_timeout(7000)
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                await page.goto(str(self.site.make_url("/")))
                key=integration.secret("login")
                await page.fill("#code",key)
                await page.click("#login button")
                await page.click("#work")
                await page.click('button[data-panel="locations"]')
                await page.fill('#siteForm [name=city]',"Beispielstadt")
                await page.fill('#siteForm [name=address]',"Testweg 3")
                limits = page.locator("#siteLimits")
                await expect(limits).to_contain_text("ab Stufe 2 für das lokale Profil und die öffentliche Ortsmitte")
                await expect(limits).to_contain_text("GPS-Koordinaten für Wetter und Luft ab Stufe 3")
                await expect(page.locator('#siteForm select[name=mode] [value="manual"]')).to_have_text("Auf Abruf")
                await expect(page.locator('#siteForm select[name=mode] [value="auto"]')).to_contain_text("Stufe 4")
                await page.click("#siteGPS")
                # The page's content security policy forbids evaluating strings.
                await expect(page.locator("#siteForm [name=lat]")).to_have_js_property("valueAsNumber", 48.2)
                await expect(page.locator("#siteForm [name=lon]")).to_have_js_property("valueAsNumber", 11.2)
                self.assertEqual(await page.input_value("#siteForm [name=mode]"),"auto")
                for name in ("weather","air","news"):
                    self.assertTrue(await page.is_checked(f'#siteForm [value={name}]'))
                self.assertTrue(await page.is_checked('#siteForm [name=precise]'))
                self.assertIn("eigene GPS-Koordinaten",await page.inner_text("#siteScope"))
                await page.uncheck('#siteForm [name=precise]')
                await page.select_option("#siteForm [name=mode]","manual")
                await page.fill("#siteCode",key)
                await page.click("#siteSave")
                self.assertFalse(await page.is_visible("#confirm"))
                await page.wait_for_selector('#siteStatus:has-text("Sonnenaufgang")')
                self.assertEqual(await page.input_value("#siteCode"),"")
                self.assertEqual(await page.input_value('#siteForm [name=address]'),"")
                desk.locations.pull.assert_not_called()
                await page.click("#siteUpdate")
                await page.wait_for_selector('#siteCards:has-text("15 °C")')
                self.assertNotIn("48.2",str(desk.locations.pull.await_args_list))
                await page.fill("#siteCode",key)
                await page.click("#siteEdit")
                await page.wait_for_selector('#siteForm [name=address]')
                self.assertEqual(await page.input_value('#siteForm [name=address]'),"Testweg 3")
                self.assertFalse(await page.is_checked('#siteForm [name=precise]'))
                self.assertEqual(await page.input_value('#siteForm [name=mode]'),"manual")
                await page.click('button[data-panel="sources"]')
                self.assertEqual(await page.input_value('#siteForm [name=address]'),"")
                await page.click('button[data-panel="locations"]')
                await page.click("#sitePause")
                await page.wait_for_selector('#siteStatus:has-text("Nur lokal")')
                self.assertEqual(await page.inner_text("#siteCards"),"")
                await page.set_viewport_size({"width":390,"height":840})
                await page.fill("#siteName","mobil")
                await page.click("#siteAdd")
                await page.wait_for_selector("#siteForm")
                self.assertEqual(await page.input_value("#siteSlot"),"term/mobil")
                self.assertTrue(await page.evaluate("document.getElementById('locations').scrollWidth<=document.getElementById('locations').clientWidth+1"))
                await page.fill('#siteForm [name=city]',"Beispielstadt")
                self.assertEqual(await page.input_value("#siteForm [name=mode]"),"auto")
                await page.fill('#siteForm [name=district]',"54321")
                self.assertTrue(await page.is_checked('#siteForm [value=warnings]'))
                await page.uncheck('#siteForm [value=warnings]')
                await page.check('#siteForm [value=route]')
                self.assertTrue(await page.is_checked('#siteForm [name=autoRoute]'))
                self.assertIn("alle 24 Stunden",await page.inner_text("#siteScope"))
                await page.fill('#siteForm [name=target]',"Ziel")
                await page.fill("#siteCode",key)
                await page.click("#siteSave")
                self.assertFalse(await page.is_visible("#confirm"))
                await page.wait_for_selector('#siteCards:has-text("90 Minuten")',timeout=20000)
                self.assertTrue(await page.is_visible("#siteMap"))
                self.assertNotIn("warnings",desk.locations.get("Allgemein","term/mobil")[2]["feeds"])
                await page.fill("#siteCode",key)
                await page.click("#siteEdit")
                await page.wait_for_selector("#siteForm")
                await page.select_option("#siteForm [name=mode]","manual")
                await page.fill('#siteForm [name=target]',"")
                await page.click("#siteSave")
                await page.wait_for_selector('#deskMessage:has-text("Zielort")')
                self.assertTrue(await page.evaluate('document.activeElement.name==="target"'))
                for feed in ("nearby","traffic","transit","warnings"):
                    await page.check(f'#siteForm [value={feed}]')
                await page.fill('#siteForm [name=station]',"123")
                await page.fill('#siteForm [name=district]',"")
                await page.select_option("#siteForm [name=mode]","local")
                await page.select_option("#siteForm [name=mode]","manual")
                self.assertEqual(await page.input_value('#siteForm [name=station]'),"123")
                await page.select_option("#siteForm [name=mode]","local")
                calls=desk.locations.pull.call_count
                await page.fill("#siteCode",key)
                await page.click("#siteSave")
                await page.wait_for_selector('#siteStatus:has-text("Nur lokal")')
                saved=desk.locations.get("Allgemein","term/mobil")[2]
                self.assertEqual(saved["mode"],"local")
                self.assertFalse({"route","nearby","traffic","transit","warnings"} & set(saved["feeds"]))
                self.assertIn("weather",saved["feeds"])
                self.assertFalse(saved["autoRoute"] or saved["precise"] or saved["alerts"])
                self.assertEqual(desk.locations.pull.call_count,calls)
                self.assertEqual(errors,[])
            finally:
                await browser.close()


if __name__=="__main__":
    unittest.main()
