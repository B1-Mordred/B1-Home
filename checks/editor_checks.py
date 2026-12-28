"""Synthetic, local project text and application checks in Chromium."""
import asyncio
from unittest.mock import patch


async def check_editor(browser, url, key, front, folder):
    page = await browser.new_page()
    page.set_default_timeout(7000)
    root = folder / "editor-checks"
    project = root / "Allgemein"
    project.mkdir(parents=True)
    (project / "Eins.txt").write_text("Erste Fassung")
    (project / "Zwei.txt").write_text("Zweite Fassung")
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
            await page.click("#clearEditor")
            await page.click('#consent button[value="yes"]')
            for width in (1366,390):
                await page.set_viewport_size(dict(width=width,height=844))
                await check_draft(page)
        finally:
            await page.close()


async def check_draft(page):
    await page.select_option("#toolPath","Eins.txt")
    await page.click("#runTool")
    await page.wait_for_function('()=>$("editor").value==="Erste Fassung"')
    await page.fill("#editor","Eigener Entwurf")
    await page.click('[data-panel="sources"]')
    await page.click('[data-panel="tools"]')
    await page.select_option("#toolPath","Zwei.txt")
    await page.click("#runTool")
    await page.click('#consent button[value="no"]')
    assert await page.input_value("#editor") == "Eigener Entwurf"
    assert await page.input_value("#targetFile") == "Eins.txt"
    await page.click("#runTool")
    await page.click('#consent button[value="yes"]')
    await page.wait_for_function('()=>$("editor").value==="Zweite Fassung"')
    ready,release = asyncio.Event(),asyncio.Event()

    async def hold(route):
        response=await route.fetch()
        ready.set()
        await release.wait()
        await route.fulfill(response=response)

    await page.select_option("#toolPath","Eins.txt")
    await page.route("**/api/desk",hold,times=1)
    await page.click("#runTool")
    try:
        await asyncio.wait_for(ready.wait(),5)
        await page.fill("#editor","Noch nicht gespeichert")
    finally:
        release.set()
    await page.click('#consent button[value="no"]')
    await page.click("#deskClose")
    await page.click('#consent button[value="no"]')
    assert await page.input_value("#editor") == "Noch nicht gespeichert"
    assert await page.input_value("#targetFile") == "Zwei.txt"
    await page.click("#clearEditor")
    await page.click('#consent button[value="yes"]')
    await page.wait_for_function('()=>!$("editor").value')
