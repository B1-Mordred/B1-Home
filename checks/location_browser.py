"""Location UI through Chromium. Synthetic positions, private fields, no outside network."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from playwright.async_api import async_playwright

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/f) for f in (".","tests","checks")]
import initiative_browser as baseline
import test_integration as integration
import test_location
from app import authority


class Browser(baseline.Browser):
    test_initiative=None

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
                await page.click("#siteGPS")
                await page.wait_for_function("document.querySelector('#siteForm [name=lat]').valueAsNumber===48.2")
                await page.select_option("#siteForm [name=mode]","manual")
                await page.fill("#siteCode",key)
                await page.click("#siteSave")
                await page.locator("#preview").filter(has_text="Beispielstadt").wait_for()
                self.assertNotIn("Testweg",await page.inner_text("#preview"))
                await page.click('#confirm button[value="yes"]')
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
                await page.select_option("#siteForm [name=mode]","auto")
                await page.check('#siteForm [value=route]')
                self.assertFalse(await page.is_checked('#siteForm [name=autoRoute]'))
                await page.check('#siteForm [name=autoRoute]')
                await page.fill('#siteForm [name=target]',"Ziel")
                await page.fill("#siteCode",key)
                await page.click("#siteSave")
                await page.locator("#preview").filter(has_text="alle 24 Stunden").wait_for()
                await page.click('#confirm button[value="yes"]')
                await page.wait_for_selector('#siteCards:has-text("90 Minuten")',timeout=20000)
                self.assertTrue(await page.is_visible("#siteMap"))
                self.assertEqual(errors,[])
            finally:
                await browser.close()


if __name__=="__main__":
    unittest.main()
