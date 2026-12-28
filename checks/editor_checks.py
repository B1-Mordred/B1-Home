"""Synthetic, local project text and application checks in Chromium."""
from unittest.mock import patch


async def check_editor(browser, url, key, front, folder):
    page = await browser.new_page()
    page.set_default_timeout(7000)
    root = folder / "editor-checks"
    project = root / "Allgemein"
    project.mkdir(parents=True)
    with patch.object(front.desk.files, "root", root):
        try:
            await page.goto(url)
            await page.fill("#code", key)
            await page.click("#login button")
            await page.click("#work")
            await page.wait_for_selector('#deskProject:has-text("Allgemein")')
            await page.click('[data-panel="tools"]')
            await page.fill("#targetFile", "Grenze.txt")
            for char, limit in [("A", 128000), ("Ä", 64000), ("🌿", 32000)]:
                for n in (limit-1, limit, limit+1):
                    await page.evaluate("""([char,n])=>{
                        const field=$("editor");field.value=char.repeat(n);
                        field.dispatchEvent(new Event("input"));
                    }""", [char, n])
                    assert await page.locator("#editor").evaluate("el=>el.validity.valid") == (n <= limit)
                await page.click("#saveFile")
                await page.wait_for_selector('#deskMessage[role="alert"]:has-text("128.000")')
                assert await page.input_value("#editor") == char * (limit+1)
                assert not await page.is_visible("#confirm") and not (project / "Grenze.txt").exists()
        finally:
            await page.close()
