"""Verify the explicit switch to an ordinary browser before testing its rights."""
from playwright.async_api import expect


async def ordinary_browser(page):
    await page.wait_for_selector("#allStop")
    await page.click("#manageOpen")
    await expect(page.locator("#manageAdminLock")).to_contain_text("Systemadministrator")
    async with page.expect_response(lambda r: r.url.endswith("/api/personal")
                                    and r.request.post_data_json == {"action": "endDevices"}) as lock:
        await page.click("#manageAdminLock")
    assert (await lock.value).ok
    await expect(page.locator("#manageAdminLock")).to_be_hidden()
    if await page.is_visible("#manageClose"):
        await page.click("#manageClose")
    await page.evaluate("refresh()")
    assert not await page.evaluate("deviceAccess.active()")
