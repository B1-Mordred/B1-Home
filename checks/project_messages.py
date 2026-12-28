"""Verify that the failed action, correction and accessible explanation stay together."""


async def check_project_messages(browser, url, key):
    page = await browser.new_page(has_touch=True)
    page.set_default_timeout(7000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    async def visible_error(target, detail):
        notice = page.locator('#deskMessage[role="alert"]')
        await notice.wait_for()
        assert detail in await notice.inner_text()
        await page.wait_for_function(
            """target => {
                const field=document.querySelector(target), msg=document.getElementById('deskMessage');
                const top=document.getElementById('deskNav').getBoundingClientRect().bottom;
                const bottom=document.getElementById('desk').getBoundingClientRect().bottom;
                const a=msg.getBoundingClientRect(), b=field.getBoundingClientRect();
                return document.activeElement===field && field.getAttribute('aria-describedby')?.split(' ').includes(msg.id)
                    && a.top>=top-1 && a.bottom<=b.top+1 && b.bottom<=bottom+1
                    && document.elementFromPoint(a.left+a.width/2,a.top+a.height/2)===msg;
            }""", arg=target)

    try:
        await page.goto(url)
        await page.fill("#code", key)
        await page.click("#login button")
        for width, height in ((1366, 800), (390, 844)):
            await page.set_viewport_size(dict(width=width, height=height))
            await page.click("#work")
            await page.wait_for_selector('#deskProject:has-text("Allgemein")')
            await page.click('[data-panel="sources"]')
            hint = await page.inner_text("#sourceImportHint")
            assert "8 MiB" in hint and "HTML" in hint and "Projektordner" in hint
            assert ".htm" not in await page.get_attribute("#sourceFile", "accept")
            name = "Probe.HTML" if width == 1366 else "Probe.htm"
            await page.set_input_files("#sourceFile", dict(name=name, mimeType="text/html", buffer=b"<p>Probe</p>"))
            await page.click("#importSource")
            await visible_error("#sourceFile", "Projektordner")
            assert not await page.is_visible("#confirm")
            await page.set_input_files("#sourceFile", [])
            await page.click('[data-panel="apps"]')
            await page.click("details:has(#officeBody) > summary")
            await page.fill("#officeBody", "Unveränderter Entwurf")
            await page.click("#desktopPanel > summary")
            if width == 390:
                await page.tap("#editorToDoc")
            else:
                await page.click("#editorToDoc")
            await visible_error("#editorToDoc", "Text")
            assert await page.input_value("#officeBody") == "Unveränderter Entwurf"
            await page.press("#makeDocument", "Enter")
            await visible_error("#productName", "Dateinamen")
            assert not await page.get_attribute("#editorToDoc", "aria-describedby")
            await page.click('[data-panel="personal"]')
            assert not await page.inner_text("#deskMessage")
            assert not await page.get_attribute("#productName", "aria-describedby")
            await page.click("#newCard")
            await page.select_option("#entryType", "event")
            await page.fill("#entryTitle", "Prüftermin")
            await page.fill("#entryDue", "2027-01-04T10:00")
            await page.fill("#entryEnd", "2027-01-04T09:00")
            await page.click("#storeCard")
            await visible_error("#entryEnd", "Terminende")
            assert await page.input_value("#entryTitle") == "Prüftermin"
            # A duration over 31 days is rejected by the server, not by the date order check.
            await page.fill("#entryEnd", "2027-03-04T11:00")
            async with page.expect_response(lambda r: r.url.endswith("/api/desk") and r.status == 422):
                await page.click("#storeCard")
            await visible_error("#storeCard", "prüfen")
            await page.fill("#entryEnd", "2027-01-04T11:00")
            await page.click("#storeCard")
            await page.wait_for_selector('#preview:has-text("Prüftermin")')
            await page.click('#confirm button[value="no"]')
            await page.wait_for_selector('#deskMessage[role="status"]:has-text("Verworfen")')
            assert not await page.get_attribute("#storeCard", "aria-describedby")
            assert not await page.get_attribute("#entryEnd", "aria-describedby")
            await page.click("#deskClose")
            await page.click('#consent button[value="no"]')
            assert await page.input_value("#entryTitle") == "Prüftermin"
            assert await page.input_value("#officeBody") == "Unveränderter Entwurf"
            await page.click("#deskClose")
            await page.click('#consent button[value="yes"]')
            await page.wait_for_selector("#desk",state="hidden")
            assert not await page.input_value("#entryTitle")
            assert not await page.input_value("#officeBody")
        assert not errors, errors
    finally:
        await page.close()
    print("Projekte · sichtbare Fehler mit Maus, Taste und Touch bei zwei Fenstergrößen", flush=True)
