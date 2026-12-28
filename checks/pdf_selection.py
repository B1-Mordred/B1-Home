"""A failed change of document or page must revoke the earlier preview."""
import base64
import json
from unittest.mock import patch

from app import visioncheck


async def check_pdf_selection(page):
    async def raster(kind, raw):
        assert kind == "raster"
        request = json.loads(raw)
        if request["page"] not in (1, 2) or base64.b64decode(request["pdf"]) != b"sample":
            raise ValueError()
        return dict(image=visioncheck.tile((50, 80, 90 * request["page"])))

    await page.click("details:has(> div > #eyePdf) > summary")
    with patch("app.shelf.application", side_effect=raster):
        for data, number, ok in ((b"sample", 1, True), (b"sample", 2, True),
                                (b"sample", 3, False), (b"sample", 1, True), (b"invalid", 1, False)):
            if data != b"sample" or number == 1:
                await page.set_input_files("#eyePdf", dict(name="Probe.pdf", mimeType="application/pdf", buffer=data))
            await page.fill("#eyePage", str(number))
            assert not await page.is_visible("#eyeReady")
            await page.click("#eyeRaster")
            await page.wait_for_selector('#desk[aria-busy="false"]')
            if ok:
                await page.click("#eyePreview")
                await page.wait_for_selector("#eyeReady:visible")
                if number == 2:
                    before = await page.is_checked("#eyeDense")
                    await page.click("#eyeRetry")
                    await page.wait_for_selector('#desk[aria-busy="false"]')
                    assert await page.is_checked("#eyeDense") != before
                    assert await page.is_visible("#eyeReady")
                    assert not await page.is_visible("#eyeStorage")
                    assert not await page.inner_text("#eyeAnswer")
            else:
                assert not await page.is_visible("#eyeRaw")
                assert not await page.is_visible("#eyeAnalyze")
                assert not await page.is_visible("#eyeStorage")
                assert await page.evaluate("document.getElementById('eyeCanvas').width") == 1
