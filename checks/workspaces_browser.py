"""All project workspaces, shortcuts and dialogs in an isolated Chromium session."""

import os
import sys
import unittest
from pathlib import Path

from playwright.async_api import async_playwright, expect

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration
from app import authority


AREAS = (
    "life world nodes inventory assistance controlCenter initiative flows eyes apps activity "
    "sources tasks tools scripts investigate control locations power rules"
).split()


class Browser(baseline.Browser):
    test_initiative = None

    async def test_console(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        desk.world.displays.enabled = desk.nodes.enabled = True
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(9000)
                url = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") and not r.url.startswith(url) else None)
                await page.goto(url)
                await page.wait_for_function("""() => {
                    const c=document.querySelector('#gateWave');
                    return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v>0);
                }""")
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                for width, height in ((1440, 900), (390, 844), (320, 680)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    for ident in AREAS:
                        with self.subTest(width=width, area=ident):
                            # Use the same entry point as navigation by speech.
                            await page.evaluate("id=>window.goWorkspace(id)", ident)
                            await page.wait_for_selector('#desk[data-section="'+ident+'"] #areaGuide svg[aria-label]')
                            await page.wait_for_selector("#areaGuide .areaLinks button")
                            self.assertTrue(await page.is_visible("#"+ident))
                            self.assertTrue(await page.locator("#desk").evaluate("d=>d.scrollWidth<=d.clientWidth+1"))
                            self.assertFalse(await page.is_visible("#confirm"))
                await page.evaluate("window.goWorkspace('flows')")
                for width in (320, 360, 375, 390, 412, 430, 480, 768, 1024):
                    await page.set_viewport_size(dict(width=width, height=820))
                    for expanded in (False, True):
                        with self.subTest(width=width, expanded=expanded):
                            layout = await page.evaluate("""expanded=>{
                                for(const d of flows.querySelectorAll('details'))d.open=expanded||d===partsPanel;
                                const labels=[...outputTypes.querySelectorAll('label')];
                                return [desk.scrollWidth<=desk.clientWidth+1, labels.length,
                                  labels.every(n=>n.clientWidth>=n.scrollWidth-1&&n.clientHeight>=40)];
                            }""", expanded)
                            self.assertEqual(layout, [True, 9, True])
                await page.evaluate("window.goWorkspace('partner')")
                await expect(page.locator("#studioStatus[data-state=empty]")).to_be_visible()
                for width, height in ((1440, 920), (1024, 728), (844, 390), (390, 844), (320, 680)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    for tab in ("labModel", "labLearn", "labMemory", "labMetrics"):
                        with self.subTest(width=width, tab=tab):
                            await page.click('[data-tab="'+tab+'"]')
                            await expect(page.locator("#labGuide svg[aria-label]")).to_be_visible()
                            self.assertTrue(await page.evaluate("desk.scrollWidth<=desk.clientWidth+1"))
                            self.assertFalse(await page.is_visible("#confirm"))
                await page.click('[data-tab="labModel"]')
                await page.click('#labGuide button[aria-controls="labCadFile"]')
                await expect(page.locator("#labCadFile")).to_be_focused()
                self.assertTrue(await page.evaluate("desk.scrollWidth<=desk.clientWidth+1"))
                await page.click('[data-panel="control"]')
                controls = page.locator("#caps select")
                before = await controls.evaluate_all("rows=>rows.map(r=>[r.dataset.tool,r.value])")
                self.assertGreater(len(before), 1)
                await controls.first.select_option("1")
                await page.fill("#capFilter", "xxx-kein-treffer")
                await expect(page.locator("#caps select:visible")).to_have_count(0)
                await expect(page.locator("#caps + .emptyHint")).to_be_visible()
                await expect(page.locator("#areaGuide")).to_contain_text("1 ausgeblendet")
                before[0][1] = "1"
                self.assertEqual(await controls.evaluate_all("rows=>rows.map(r=>[r.dataset.tool,r.value])"), before)
                await page.select_option("#projectLevel", "1")
                await expect(page.locator("#areaGuide .big")).to_have_text("1")
                self.assertIn("4", await page.inner_text("#limits"))
                await page.click('[data-panel="power"]')
                self.assertEqual(await page.input_value("#capFilter"), "")
                await page.locator("#areaGuide").get_by_role("button", name="Lernmodus").click()
                await expect(page.locator("#dialogLearning > summary")).to_be_focused()
                self.assertTrue(await page.locator("#dialogLearning").evaluate("d=>d.open"))
                await page.click("#deskOverview")
                self.assertEqual(await page.text_content("#areaGuide"), "")
                await page.click("#prefs")
                await page.click("#knowledge")
                await page.click('#mindLinks [aria-controls="fact"]')
                await expect(page.locator("#fact")).to_be_focused()
                await page.keyboard.press("Escape")
                await page.click("#voiceOpen")
                await page.click('#voiceLinks [aria-controls="voiceDiagnostics"]')
                await expect(page.locator("#voiceDiagnostics summary")).to_be_focused()
                await page.keyboard.press("Escape")
                await page.click("#memory > summary")
                await page.fill("#body", "Lokaler Test")
                await page.click("#notes button")
                await expect(page.locator("#preview")).to_have_text("Lokaler Test")
                await page.keyboard.press("Escape")
                self.assertEqual(await page.input_value("#body"), "Lokaler Test")
                await page.click("#logout")
                await page.wait_for_selector("#gateWave")
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
