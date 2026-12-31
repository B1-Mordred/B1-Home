"""Verify the manual draft against a disposable project and the real preview."""
import json
import tempfile
from unittest.mock import patch


async def check_flow_draft(page, front):
    editor = page.locator("#flowJson")
    await page.locator("#flows details:has(#flowJson) > summary").click()
    await page.locator("#flows details:has(#addReport) > summary").click()
    before = await editor.get_attribute("aria-describedby")
    current = await editor.input_value()
    await editor.fill('[{"mode":"virtual"}]')
    await page.click("#deskClose")
    await page.click('#consent button[value="no"]')
    assert await editor.input_value()=='[{"mode":"virtual"}]'
    await page.click("#discardFlowEdit")
    for text,position in [('x[]',"Zeile 1, Spalte 1"), ('[\n  {"mode":x"virtual"}\n]',"Zeile 2, Spalte 11"),
                          ('[{"mode":"virtual"}',"Zeile 1, Spalte 20")]:
        await editor.fill(text)
        await page.click("#replaceFlow")
        await page.wait_for_selector('#deskMessage[role="alert"]:has-text("Ungültiges JSON")')
        message = await page.inner_text("#deskMessage")
        if "Zeile" in message:
            assert position in message, message
            expected = text.index("x") if "x" in text else len(text)
            assert await editor.evaluate("e=>e.selectionStart") == expected
        assert await editor.input_value() == text
        await page.click("#discardFlowEdit")
        assert await editor.input_value() == current
    for action in ("#replaceFlow", "#executeFlow"):
        await editor.fill('[\n  {"mode": "virtual"X}\n]')
        await page.click(action)
        await page.wait_for_selector('#deskMessage[role="alert"]:has-text("Zeile 2, Spalte 21")')
        assert await editor.evaluate("e=>document.activeElement===e && e.value.slice(e.selectionStart,e.selectionEnd)==='X'")
        assert "deskMessage" in (await editor.get_attribute("aria-describedby")).split()
        assert not await page.get_attribute(action,"aria-describedby")
        await page.keyboard.press("Delete")
        assert json.loads(await editor.input_value()) == [dict(mode="virtual")]
        await page.click("#discardFlowEdit")
        assert await editor.input_value() == current
        assert await editor.get_attribute("aria-describedby") == before
    rows = json.loads(await editor.input_value())
    rows[0].update(folder="Ordner", target="MeinManuellesZiel")
    draft = json.dumps(rows)
    await page.check("#flowAuto")
    await editor.fill(draft)
    assert not await page.is_checked("#flowAuto")
    await page.click("#executeFlow")
    await page.wait_for_selector('#deskMessage:has-text("zuerst aktualisieren")')
    await page.click("#addReport")
    await page.wait_for_selector('#deskMessage:has-text("eigenen Berichtstext")')
    assert await editor.input_value() == draft
    await page.fill("#reportBody", "Text zur Sortierung")
    await page.click("#addReport")
    rows = json.loads(await editor.input_value())
    assert len(rows) == 2 and rows[0]["target"] == "MeinManuellesZiel"
    assert rows[1]["body"] == "Text zur Sortierung"
    with tempfile.TemporaryDirectory() as folder, patch.object(front.desk.files, "root", folder):
        front.desk.files.write("Allgemein", "Ordner/Probe.md", "Synthetische Probe", None)
        await page.click("#executeFlow")
        await page.wait_for_selector('#preview:has-text("MeinManuellesZiel/Texte/Probe.md")')
        await page.click('#confirm button[value="no"]')
        await page.wait_for_selector('#flowOutput:has-text("Verworfen")')
        assert list(front.desk.files.files("Allgemein")) == ["Ordner/Probe.md"]

    await page.fill("#reportBody", "")
    await page.fill("#reportName", "Folgebericht")
    await page.click("#addReport")
    assert json.loads(await editor.input_value())[-1]["body"] == "{{bericht}}"
    await page.locator("#flowRows").get_by_text("Entfernen", exact=True).last.click()
    await page.fill("#flowGoal", "Sortiere nach Monaten")
    rows[0]["target"] = "AnderesZiel"
    shift = page.locator("#flowRows").get_by_text("Nach unten", exact=True)
    remove = page.locator("#flowRows").get_by_text("Entfernen", exact=True).first
    for text, hint in ((json.dumps(rows), "zuerst aktualisieren"), ('[\n  {"mode": ]', "Ungültiges JSON")):
        await editor.fill(text)
        for control in (shift, remove, page.locator("#clearFlow"), page.locator("#proposeFlow")):
            await control.click()
            await page.wait_for_selector(f'#deskMessage:has-text("{hint}")')
            assert await editor.input_value() == text
    await page.click("#addReport")
    assert await editor.input_value() == text
    await page.click("#discardFlowEdit")
    assert json.loads(await editor.input_value())[0]["target"] == "MeinManuellesZiel"
    await editor.fill(json.dumps(rows))
    await page.click("#replaceFlow")
    await shift.click()
    assert json.loads(await editor.input_value())[1]["target"] == "AnderesZiel"
    await remove.click()
    assert json.loads(await editor.input_value()) == [rows[0]]
    await page.click("#proposeFlow")
    await page.wait_for_selector('#flowRows:has-text("Ablage")')
    assert json.loads(await editor.input_value())[0]["by"] == "month"
    print("Ablaufentwurf · JSON, Sortierung, Bericht und Vorschau OK", flush=True)
