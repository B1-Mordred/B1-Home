"""Intercept local and public form requests before the backend can fetch anything."""
import json


async def check_form_target(page):
    seen = []
    url = "https://beispiel.invalid/optik"
    pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="

    async def intercept(route):
        body = route.request.post_data_json if route.request.method == "POST" else {}
        if body.get("kind") == "findFiles":
            await route.fulfill(json=dict(paths=["Form.html", "Seite.htm"], count=2, text="Testauswahl"))
        elif body.get("kind") == "interactive":
            seen.append(body)
            await route.fulfill(json=dict(text=f"Testansicht {len(seen)}", image=pixel, fields=[], count=0))
        else:
            await route.fallback()

    await page.route("**/api/desk", intercept)
    try:
        await page.click('[data-panel="apps"]')
        await page.locator("#apps details:has(#pathSearch) > summary").click()
        await page.click("#pathSearch")
        await page.select_option("#appPath", "Form.html")
        await page.click("#interactivePanel summary")
        await page.fill("#dynamicUrl", url)
        assert await page.input_value("#dynamicSource") == "public"
        assert await page.is_disabled("#dynamicToFlow")
        await page.fill("#dynamicTarget", "#stadt")
        await page.fill("#dynamicValue", "Beispiel")
        await page.click("#addDynamic")
        await page.fill("#dynamicValue", "Noch ein Wert")
        await page.click("#dynamicClear")
        for field in ("dynamicUrl", "dynamicTarget", "dynamicValue"):
            assert not await page.input_value("#" + field)
        assert await page.input_value("#dynamicEvents") == "[]"
        assert await page.input_value("#dynamicSource") == "local"
        assert await page.input_value("#appPath") == "Form.html"
        await page.click("#dynamicRun")
        await page.wait_for_selector('#dynamicText:has-text("Testansicht 1")')
        assert seen[0]["path"] == "Form.html" and "url" not in seen[0] and not seen[0]["events"]
        await page.click("#dynamicToFlow")
        await page.wait_for_selector('#flowRows:has-text("HTML-Formular")')
        step, = json.loads(await page.input_value("#flowJson"))
        assert step["path"] == "Form.html" and "url" not in step
        await page.click("#clearFlow")
        await page.click('[data-panel="apps"]')
        await page.select_option("#dynamicSource", "public")
        await page.click("#dynamicRun")
        await page.wait_for_selector('#deskMessage:has-text("HTTPS-Adresse prüfen")')
        assert len(seen) == 1
        await page.fill("#dynamicUrl", url)
        await page.click("#dynamicRun")
        await page.wait_for_selector('#dynamicText:has-text("Testansicht 2")')
        assert seen[1]["url"] == url and "path" not in seen[1]
        await page.select_option("#appPath", "Seite.htm")
        assert not await page.input_value("#dynamicUrl")
        assert await page.is_hidden("#dynamicImage")
        await page.click("#dynamicRun")
        await page.wait_for_selector('#dynamicText:has-text("Testansicht 3")')
        assert seen[2]["path"] == "Seite.htm" and "url" not in seen[2]
        await page.click("#dynamicClear")
        assert await page.is_hidden("#dynamicImage") and not await page.text_content("#dynamicText")
    finally:
        await page.unroute("**/api/desk", intercept)
    print("Formularziel · Leeren, lokale Übernahme und Quellenwechsel OK", flush=True)
