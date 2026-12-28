"""Synthetic, local project text and application checks in Chromium."""
import asyncio
from unittest.mock import patch


async def check_editor(browser, url, key, front, folder):
    context = await browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(7000)
    root = folder / "editor-checks"
    project = root / "Allgemein"
    project.mkdir(parents=True)
    (project / "Eins.txt").write_text("Erste Fassung")
    (project / "Zwei.txt").write_text("Zweite Fassung")
    (project / "Vergleich.txt").write_text("Vorher")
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
            await check_comparison(page, project / "Vergleich.txt")
            await check_screen_text(page)
            await check_leave_drafts(page)
            await check_json_inputs(page)
            await check_desktop_source(page)
            await check_application_git(page, project)
            await check_shared_draft(page, browser, url, key)
        finally:
            await context.close()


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


async def check_comparison(page, source):
    await page.select_option("#toolPath",source.name)
    await page.click("#runTool")
    await page.wait_for_function('()=>$("editor").value==="Vorher"')
    await page.fill("#editor","Mein Entwurf")
    source.write_text("Inzwischen geändert")
    for action in ("#patchFile","#saveFile"):
        await page.click(action)
        await page.wait_for_selector('#deskMessage[role="alert"]:has-text("Aktuellen Stand vergleichen")')
        await page.click("#compareEditor")
        await page.wait_for_selector('#currentSourceLabel:has-text("seit dem Öffnen geändert")')
        assert await page.input_value("#currentText") == source.read_text()
        assert await page.locator("#currentText").evaluate("t=>t.readOnly")
        assert await page.input_value("#editor") == "Mein Entwurf"
        assert not await page.is_visible("#confirm")
    await page.click("#clearEditor")
    await page.click('#consent button[value="yes"]')
    await page.wait_for_function('()=>!$("editor").value && !$("currentText").value')


async def check_screen_text(page):
    await page.select_option("#toolPath","Eins.txt")
    await page.click("#runTool")
    await page.wait_for_function('()=>$("editor").value==="Erste Fassung"')
    await page.fill("#editor","Entwurf")
    await page.fill("#targetFile","Kopie.txt")
    await page.evaluate("""()=>{
        window.testTracks=[];
        navigator.mediaDevices.getDisplayMedia=async()=>{
            if(!window.allowSample)throw new DOMException("Test","NotAllowedError");
            const c=document.createElement("canvas");
            c.width=240;c.height=100;
            const stream=c.captureStream(10);
            c.getContext("2d").fillRect(0,0,240,100);
            testTracks.push(...stream.getTracks());
            return stream;
        };
    }""")
    await page.click("#screen")
    await page.wait_for_selector('#deskMessage:has-text("abgebrochen")')
    await page.evaluate("()=>{window.allowSample=true;}")
    ready,release=asyncio.Event(),asyncio.Event()
    async def simulate(route):
        body=route.request.post_data_json or {}
        if body.get("action")!="screen":
            return await route.fallback()
        if text.strip() and not release.is_set():
            ready.set()
            await release.wait()
        await route.fulfill(json=dict(text=text,label="Testbild"))
    await page.route("**/api/desk",simulate)
    try:
        text="  \n"
        await page.click("#screen")
        await page.wait_for_selector('#deskMessage:has-text("Kein Text erkannt")')
        assert await page.input_value("#editor")=="Entwurf"
        assert await page.input_value("#targetFile")=="Kopie.txt"
        text="TEST"
        await page.click("#screen")
        try:
            await asyncio.wait_for(ready.wait(),5)
            await page.fill("#editor","Neu")
        finally:
            release.set()
        await page.wait_for_selector("#screenText")
        assert await page.input_value("#editor")=="Neu"
        await page.click("#screenDiscard")
        assert await page.input_value("#screenText")==""
        await page.click("#screen")
        await page.wait_for_selector("#screenText")
        await page.locator("#editor").evaluate("e=>e.setSelectionRange(1,2)")
        await page.click("#screenInsert")
        assert await page.input_value("#editor")=="NTESTeu"
        await page.click("#screen")
        await page.click("#screenReplace")
        assert await page.input_value("#editor")=="TEST"
        assert await page.input_value("#targetFile")=="Kopie.txt"
        assert await page.evaluate("testTracks.length===4 && testTracks.every(t=>t.readyState==='ended')")
        await page.click("#compareEditor")
        await page.wait_for_function('()=>$("currentText").value==="Erste Fassung"')
        await page.click("#clearEditor")
        await page.click('#consent button[value="yes"]')
        await page.wait_for_function("()=>!hasDeskDraft()")
    finally:
        await page.unroute("**/api/desk",simulate)
        await page.evaluate("()=>{delete navigator.mediaDevices.getDisplayMedia;delete window.testTracks;delete window.allowSample;}")


async def check_leave_drafts(page):
    for field in ("entryTitle","officeBody","newSource","editor"):
        if field=="entryTitle":
            await page.click('[data-panel="personal"]')
            await page.click("#newCard")
        elif field=="editor":
            await page.click('[data-panel="tools"]')
        else:
            await page.click('[data-panel="apps"]')
            await page.click(f'details:has(#{field}) > summary')
        assert not await page.evaluate("hasDeskDraft()")
        editor=page.locator("#"+field)
        await editor.fill("Entwurf zum Weiterarbeiten")
        assert await page.evaluate("hasDeskDraft()")
        for control in ("Escape","#deskClose","#keys","#history"):
            await editor.evaluate("e=>{e.focus();e.setSelectionRange(2,7);}")
            if control=="Escape":
                await page.keyboard.press(control)
            else:
                await page.click(control)
            await page.click('#consent button[value="no"]')
            await page.wait_for_selector("#consent",state="hidden")
            # Native focus can return before the dialog's close handler restores the selection.
            await page.wait_for_function(
                """id => {
                    const e=document.getElementById(id);
                    return document.activeElement===e && e.selectionStart===2 && e.selectionEnd===7;
                }""", arg=field
            )
            assert await editor.input_value()=="Entwurf zum Weiterarbeiten"
            position=await editor.evaluate("e=>[document.activeElement.id,e.selectionStart,e.selectionEnd]")
            assert position==[field,2,7], (field,control,position)
        await page.click("#keys")
        await page.click('#consent button[value="yes"]')
        await page.wait_for_selector("#question:visible")
        assert not await editor.input_value()
        await page.click("#work")
        await page.wait_for_selector('#deskProject:has-text("Allgemein")')


async def check_json_inputs(page):
    for section, panel, field, button, valid, hint in (
        ("flows","partsPanel","partSpec","appendPart",'{"parts":[]}',"Bauteile"),
        ("apps","interactivePanel","dynamicEvents","addDynamic","[]","Formularschritte"),
        ("apps","desktopPanel","desktopEvents","startDesktop","[]","Eingabefolge"),
    ):
        await page.click(f'[data-panel="{section}"]')
        await page.click("#"+panel+" > summary")
        editor=page.locator("#"+field)
        with patch("app.flows.worker") as worker:
            for value in (valid[:-1], "{}", "null", "11", '{"parts":0}', '[{"op":3}]'):
                await editor.fill(value)
                await page.click("#"+button)
                await page.wait_for_selector(f'#deskMessage[role="alert"]:has-text("{hint}")')
                assert await editor.evaluate("e=>document.activeElement===e")
                assert await editor.input_value()==value
                assert "Liste" in await page.inner_text("#deskMessage")
                if value==valid[:-1]:
                    assert "Ungültiges JSON" in await page.inner_text("#deskMessage")
            worker.assert_not_called()
        await editor.fill(valid)
        if button!="startDesktop":  # The successful desktop case follows with a test double.
            await page.click("#"+button)
            assert await editor.input_value()!=valid


async def check_desktop_source(page):
    from app import visioncheck
    ready, release = asyncio.Event(), asyncio.Event()
    async def worker(job):
        if job["editor"] == "Zweite Fassung" and not release.is_set():
            ready.set()
            await release.wait()
        return dict(image=visioncheck.tile((10,20,30)),texts=dict(editor=job["editor"],notes="Notiz"))

    await page.click('[data-panel="apps"]')
    for selector in ("details:has(#officeBody)", "#desktopPanel"):
        if not await page.locator(selector).evaluate("d=>d.open"):
            await page.click(selector+" > summary")
    await page.fill("#officeBody","Entwurf")
    with patch("app.flows.worker",side_effect=worker):
        await page.select_option("#appPath","Eins.txt")
        await page.click("#startDesktop")
        await page.wait_for_selector("#desktopImage:not([hidden])")
        await page.select_option("#appPath","Zwei.txt")
        assert await page.is_hidden("#desktopImage")
        for button in ("#editorToDoc","#notesToDoc"):
            await page.click(button)
            assert await page.input_value("#officeBody") == "Entwurf"
            assert not await page.is_visible("#consent")
        await page.click("#startDesktop")
        try:
            await asyncio.wait_for(ready.wait(),5)
            await page.select_option("#appPath","Eins.txt")
            await page.select_option("#appPath","Zwei.txt")
        finally:
            release.set()
        await page.wait_for_selector('#desk[aria-busy="false"]')
        assert await page.is_hidden("#desktopImage")
        await page.click("#startDesktop")
        await page.wait_for_selector("#desktopImage:not([hidden])")
        for invalid in ("[", '[{"op":"ungültig"}]'):
            await page.fill("#desktopEvents",invalid)
            await page.click("#startDesktop")
            await page.wait_for_selector('#deskMessage[role="alert"]')
            assert await page.is_hidden("#desktopImage")
            await page.click("#editorToDoc")
            assert await page.input_value("#officeBody") == "Entwurf"
        await page.fill("#desktopEvents","[]")
        await page.click("#startDesktop")
        await page.wait_for_selector("#desktopImage:not([hidden])")
        await page.click("#editorToDoc")
        await page.click('#consent button[value="yes"]')
        await page.wait_for_function('()=>$("officeBody").value==="Zweite Fassung"')
    await page.fill("#officeBody","")


async def check_application_git(page, project):
    section = "details:has(#newSource)"
    if not await page.locator(section).evaluate("d=>d.open"):
        await page.click(section+" > summary")
    await page.fill("#productName","Vorschlag")
    await page.select_option("#appPath","Eins.txt")
    await page.click("#readSource")
    await page.wait_for_function('()=>$("newSource").value==="Erste Fassung"')
    await page.fill("#newSource","Entwurf Eins")
    await page.select_option("#appPath","Zwei.txt")
    for action in ("#gitPatch","#gitBundle"):
        await page.click(action)
        await page.wait_for_selector('#deskMessage[role="alert"]:has-text("Projekttext öffnen")')
        assert not await page.is_visible("#confirm")
    await page.click("#readSource")
    await page.click('#consent button[value="no"]')
    assert await page.input_value("#newSource") == "Entwurf Eins"
    await page.click("#readSource")
    await page.click('#consent button[value="yes"]')
    await page.wait_for_function('()=>$("newSource").value==="Zweite Fassung"')
    await page.fill("#newSource","Entwurf Zwei")
    (project / "Zwei.txt").write_text("Geändert")
    await page.click("#gitPatch")
    await page.wait_for_selector('#deskMessage[role="alert"]:has-text("Projekttext fehlt oder wurde geändert")')
    assert await page.input_value("#newSource") == "Entwurf Zwei"
    assert not await page.is_visible("#confirm")
    await page.click("#readSource")
    await page.click('#consent button[value="yes"]')
    await page.wait_for_function('()=>$("newSource").value==="Geändert"')
    await page.fill("#newSource","Geändert und ergänzt")
    for action in ("#gitPatch","#gitBundle"):
        await page.click(action)
        await page.wait_for_selector('#preview:has-text("Zwei.txt")')
        assert "Geändert und ergänzt" in await page.inner_text("#preview")
        await page.click('#confirm button[value="no"]')
        await page.wait_for_selector('#desk[aria-busy="false"]')
    await page.fill("#newSource","Geändert")


async def check_shared_draft(page, browser, url, key):
    await page.click('[data-panel="personal"]')
    await page.click("#newCard")
    await page.fill("#entryTitle","Blaue Musterkarte")
    await page.fill("#entryBody","Text nur für diesen Tab")
    await page.fill("#entryDue","2030-07-12T10:00")
    async def switch(tab):
        tab.set_default_timeout(7000)
        await tab.goto(url)
        if tab.context is not page.context:
            await tab.fill("#code",key)
            await tab.click("#login button")
        await tab.click("#prefs")
        await tab.click("#knowledge")
        await tab.wait_for_function('()=>$("scope").value==="Allgemein"')
        await tab.fill("#scope","Anderes Muster")
        await tab.click("#settings button")
    other = await browser.new_page()
    try:
        await switch(other)
        await other.wait_for_function('()=>settingsProject==="Anderes Muster"')
        await page.evaluate("()=>refresh()")
        assert await page.input_value("#entryTitle") == "Blaue Musterkarte"
    finally:
        await other.close()
    shared = await page.context.new_page()
    try:
        await switch(shared)
        await shared.click('#consent button[value="no"]')
        await page.evaluate("()=>refresh()")
        assert await page.input_value("#entryBody") == "Text nur für diesen Tab"
        assert await page.input_value("#entryDue") == "2030-07-12T10:00"
        await shared.click("#settings button")
        await shared.click('#consent button[value="yes"]')
        await shared.wait_for_function('()=>settingsProject==="Anderes Muster"')
        await page.evaluate("()=>refresh()")
        assert not await page.is_visible("#desk")
        assert not await page.input_value("#entryTitle")
        assert not await page.input_value("#entryBody")
        assert not await shared.input_value("#entryTitle")
    finally:
        await shared.close()
