"""Transfer from the isolated desktop, with synthetic window contents and image."""
from unittest.mock import AsyncMock, patch

from app import visioncheck


async def check_desktop_transfer(page):
    await page.click('[data-panel="apps"]')
    for selector in ("details:has(#officeBody)", "#desktopPanel"):
        if not await page.locator(selector).evaluate("d=>d.open"):
            await page.click(selector + " > summary")
    picture = visioncheck.tile((40, 80, 120))
    draft = "Eigener Office-Entwurf"
    await page.fill("#officeBody", draft)
    with patch("app.flows.worker", new_callable=AsyncMock) as worker:
        for value in ("", " \n\t", "X" * 40001, "  Übernahme\nmit Zeilenumbruch  "):
            worker.return_value = dict(image=picture, texts=dict(editor=value, notes=value))
            await page.click("#clearDesktop")
            await page.click("#startDesktop")
            await page.wait_for_selector("#desktopImage:not([hidden])", state="attached")
            for button in ("#editorToDoc", "#notesToDoc"):
                await page.fill("#officeBody", draft)
                await page.click(button)
                if value.strip() and len(value) <= 40000:
                    await page.click('#consent button[value="no"]')
                    assert await page.input_value("#officeBody") == draft
                    await page.click(button)
                    await page.click('#consent button[value="yes"]')
                    await page.wait_for_function('value=>$("officeBody").value===value',arg=value)
                    assert await page.input_value("#officeBody") == value
                    assert await page.is_visible("#officeBody:focus")
                else:
                    assert await page.input_value("#officeBody") == draft
                    assert await page.is_visible('#deskMessage[role="alert"]')
        assert worker.await_count == 4
        await page.click("#clearDesktop")
        await page.select_option("#desktopOp", "type")
        for window in ("notes", "editor"):
            await page.select_option("#desktopWin", window)
            await page.fill("#desktopArg", "Nur hier")
            await page.click("#desktopSend")
            await page.wait_for_selector("#desktopImage:not([hidden])", state="attached")
            assert worker.await_args.args[0]["events"][-1] == dict(op="type", text="Nur hier", window=window)
        await page.click("#backDesktop")
        await page.wait_for_selector("#desktopImage:not([hidden])", state="attached")
        assert worker.await_args.args[0]["events"] == [dict(op="type", text="Nur hier", window="notes")]
    await page.click("#clearDesktop")
    await page.fill("#officeBody", "")
    print("Desktop · leere Fenster erhalten den Office-Entwurf, gültiger Text bleibt unverändert", flush=True)
