"""Chromium · persistent twin, disposable evidence, simulation and approved routine."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
import time
from types import SimpleNamespace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from playwright.async_api import async_playwright, expect

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration
from test_jarvis60 import studio
from app.partner import practice, twin


async def check_pins(page):
    """Exercise the actual work-to-voice transition and native hit testing."""
    selector = "#pinLayer > .labPane"

    async def visible(count):
        await page.wait_for_function(
            """count=>{
                const layer=document.getElementById("pinLayer"), area=layer.getBoundingClientRect();
                if(layer.hidden||!area.width||layer.children.length!==count)return false;
                if(area.top<document.getElementById("topline").getBoundingClientRect().bottom-1)return false;
                return Array.from(layer.children).every(card=>{
                    const r=card.getBoundingClientRect(), bar=card.querySelector(".bar").getBoundingClientRect();
                    const close=card.querySelector('button[aria-label="Fenster schließen"]'), b=close.getBoundingClientRect();
                    return r.x>=area.x && r.y>=area.y && r.right<=area.right && r.bottom<=area.bottom
                        && bar.bottom<=r.bottom && document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)===close;
                });
            }""", arg=count)

    async def pin_text(label):
        await page.click("#work")
        await page.wait_for_selector('#deskProject:has-text("Allgemein")')
        await page.click('[data-panel="tools"]')
        await page.fill("#editor", label + "\n" + "Arbeitszeile\n" * 50)
        await page.click("#pinText")
        await page.wait_for_selector("#main[data-view=voice]")

    async def move():
        card = page.locator(selector).last
        x = await card.evaluate("el=>el.offsetLeft")
        for i in (1, 2):
            await card.locator("strong").press("ArrowLeft")
            assert await card.evaluate("el=>el.offsetLeft") == x - i * 15
        await card.locator("strong").press("Shift+ArrowDown")
        await visible(1)

    await page.click("#labPin")
    await visible(1)
    await move()
    await page.click(selector + " button")
    for w, h in ((1360, 865), (390, 844), (844, 390)):
        await page.set_viewport_size(dict(width=w, height=h))
        await pin_text("Text")
        await visible(1)
        await page.click(selector + " button")
        await pin_text("Bewegen")
        await visible(1)
        await move()
        await page.click(selector + " button")
    for i in range(1, 4):
        await pin_text("Fenster " + str(i))
        await visible(i)
    for w, h in ((390, 844), (844, 390), (1366, 920)):
        await page.set_viewport_size(dict(width=w, height=h))
        await visible(3)
    await page.locator(selector + " button").first.click()
    await visible(2)
    print("Arbeitskopien · Titel, Schließen und Pfeiltasten in drei Fenstergrößen", flush=True)


class Browser(baseline.Browser):
    test_initiative = None

    @asynccontextmanager
    async def inventory_selection(self, *, shared=True):
        inv=self.front.desk.inventory
        owner="Materiallager" if shared else "Allgemein"
        def persist(verb,**args):
            return inv.post(owner,verb,args,inv.prepare(owner,verb,args))
        ident=persist("create",name="Rohlinge",code="PROBE1",kind="supply",unit="Stück",amount=8,
                      place="Lagerplatz A",minimum=0)["id"]
        def grant(mode):
            persist("grant",id=ident,rev=inv.get(owner,ident)["rev"],project="Allgemein",mode=mode)
        if shared:
            grant("book")
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page(viewport={"width":1280,"height":920})
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#invNav")
                await page.click("#invList button")
                await expect(page.locator("#invBalance")).to_contain_text("8 Stück")
                yield page,owner,ident,grant
            finally:
                await browser.close()

    async def test_inventory_revocation_clears_stale_selection_but_keeps_invalid_input(self):
        async with self.inventory_selection() as (page,owner,ident,grant):
            move=page.locator("#invMove")
            await page.fill("#invAmount","9")
            await move.click()
            await expect(page.locator("#deskMessage")).to_contain_text("Bestand")
            await expect(page.locator("#invAmount")).to_have_value("9")
            await expect(move).to_be_enabled()
            await page.fill("#invAmount","2")
            await move.click()
            await expect(page.locator("#preview")).to_contain_text("Rohlinge")
            grant("read")
            await page.fill("#extraCode",integration.secret("login"))
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#invMeta")).to_contain_text("Freigabe zum Lesen")
            await expect(move).to_be_hidden()
            grant("book")
            await page.click("#deskReload")
            await expect(move).to_be_enabled()
            grant("revoke")
            await move.click()
            await expect(page.locator("#deskMessage")).to_contain_text("nicht verfügbar")
            await expect(move).to_be_hidden()
            await expect(page.locator("#inventory")).not_to_contain_text("Lagerplatz A")
            await expect(page.locator("#invMeta")).to_be_empty()
            self.assertEqual(self.front.desk.inventory.get(owner,ident)["stock"],8)

    async def test_inventory_shows_effective_level_when_owner_retains_book_mode(self):
        from app import authority
        async with self.inventory_selection() as (page,owner,ident,_):
            desk=self.front.desk
            meta,move=page.locator("#invMeta"),page.locator("#invMove")
            await expect(meta).to_contain_text("Zur Buchung freigegeben")
            desk.set_policy(owner,1,dict.fromkeys(authority.TOOLS,1))
            fresh=desk.inventory.get("Allgemein",ident)
            self.assertEqual((fresh["mode"],fresh["level"]),("book",1))
            await move.click()
            await expect(meta).to_contain_text("Freigabe zum Lesen")
            await expect(move).to_be_hidden()
            await page.click("#deskReload")
            await expect(meta).to_contain_text("Freigabe zum Lesen")
            await expect(move).to_be_disabled()
            self.assertEqual(desk.inventory.get(owner,ident)["stock"],8)
            desk.set_policy(owner,2,dict.fromkeys(authority.TOOLS,2))
            await page.click("#deskReload")
            await expect(meta).to_contain_text("Zur Buchung freigegeben")
            await expect(move).to_be_enabled()

    async def test_inventory_preview_offline_no_longer_claims_booking_permission(self):
        async with self.inventory_selection() as (page,owner,ident,_):
            async def disconnect(route):
                req=route.request
                if req.method=="POST" and req.post_data_json.get("verb")=="out":
                    return await route.abort()
                await route.continue_()
            await page.route("**/api/desk",disconnect)
            await page.click("#invMove")
            await expect(page.locator("#invStatus")).to_contain_text("Freigabe nicht prüfbar")
            await expect(page.locator("#invMeta")).to_be_empty()
            await expect(page.locator("#invMove")).to_be_disabled()
            await expect(page.locator("#confirm")).to_be_hidden()
            self.assertEqual(self.front.desk.inventory.get(owner,ident)["stock"],8)

    async def test_inventory_lost_confirmation_reads_back_without_repeating_the_booking(self):
        async with self.inventory_selection(shared=False) as (page,owner,ident,_):
            confirmations=[]
            async def disconnect(route):
                req=route.request
                if req.method!="POST" or req.post_data_json.get("action")!="confirm":
                    return await route.continue_()
                confirmations.append(True)
                if len(confirmations)==2:
                    response=await route.fetch()
                    self.assertTrue(response.ok)
                await route.abort()
            await page.route("**/api/desk",disconnect)
            for attempt,expected in enumerate((8,6),1):
                await page.fill("#invAmount","2")
                await page.click("#invMove")
                await expect(page.locator("#preview")).to_contain_text("Rohlinge")
                await page.fill("#extraCode",integration.secret("login"))
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#invStatus")).to_contain_text("Bestätigung unklar")
                await expect(page.locator("#invMove")).to_be_disabled()
                await expect(page.locator("#invBody")).to_be_hidden()
                await page.click("#invReconcile")
                await expect(page.locator("#invBalance")).to_contain_text(f"{expected} Stück")
                await expect(page.locator("#deskMessage")).to_contain_text("Keine Buchung wiederholt")
                await expect(page.locator("#invAmount")).to_have_value("1")
                self.assertEqual(len(confirmations),attempt)
                self.assertEqual(self.front.desk.inventory.get(owner,ident)["stock"],expected)

    async def test_inventory(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                key = integration.secret("login")

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("Inventar aktualisiert")')

                await page.fill("#code", key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#invNav")
                await page.click("#invNew")
                for k, v in {"Name":"M3-Schrauben","Code":"0123456789","Start":"8","Minimum":"5","Place":"Regal A"}.items():
                    await page.fill("#inv"+k, v)
                await page.click("#invSave")
                await confirm("Anfangsbestand 8")
                await page.wait_for_selector('#invBalance:has-text("8 Stück")')
                await page.fill("#invSearch", "0123456789")
                await page.press("#invSearch", "Enter")
                await page.fill("#invAmount", "4")
                await page.click("#invMove")
                await confirm("Gesamtbestand von 8 auf 4")
                await page.wait_for_selector('#invBalance:has-text("4 Stück")')
                await page.click("#invPlan summary")
                await page.fill("#invHold","2")
                await page.click("#invReserve")
                await confirm("Reservierung von 0 auf 2")
                await page.wait_for_selector('#invCommitments:has-text("reserviert 2")')
                await page.click("#invCatalog summary")
                await page.fill("#invAliases","Zylinderschrauben")
                await page.fill("#invProps","Material = Edelstahl")
                await page.fill("#invTerm","Schraube M3")
                await page.click("#invUpdateCatalog")
                await confirm("Edelstahl")
                await page.wait_for_selector('#invBalance:has-text("4 Stück")')
                await page.fill("#invSearch","Zylinderschrauben")
                await page.wait_for_selector('#invList button:has-text("M3-Schrauben")')
                await page.click("#invOverview summary")
                await page.click('#invShopping button:has-text("1 Stück")')
                await page.click("#invOverview summary")
                from app import pixels
                from test_jarvis90 import picture
                import base64

                async def decode(op,raw):
                    self.assertEqual(op,"barcode")
                    return pixels.barcode(json.loads(raw))

                await page.click("#invScanner summary")
                with patch("app.shelf.application",side_effect=decode):
                    async with page.expect_file_chooser() as picker:
                        await page.click("#invScanFile")
                    await (await picker.value).set_files(dict(name="code.png",mimeType="image/png",
                        buffer=base64.b64decode(picture("QRCode","B1:0123456789"))))
                    await page.wait_for_selector('#invScanInfo:has-text("ausgewählt")')
                await page.click("#invLog summary")
                await page.wait_for_selector('#invEvents:has-text("Entnahme")')
                await page.set_viewport_size({"width":390, "height":844})
                await page.click('#invFilters [data-filter="low"]')
                await page.click("#invList button")
                await page.wait_for_selector('#invList:has-text("1 Stück fehlt")')
                self.assertTrue(await page.evaluate("()=>desk.scrollWidth<=desk.clientWidth+1"))
                await page.click("#deskClose")
                self.assertFalse(await page.text_content("#invTitle"))
                self.assertFalse(await page.input_value("#invProps"))
                self.assertFalse(await page.text_content("#invShopping"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_inventory_creation_requires_unique_code(self):
        inv, project = self.front.desk.inventory, "Allgemein"
        item = dict(kind="supply", code="ALT01", name="Mutter", unit="Stück", amount=1, minimum=0, place="Box")
        inv.post(project, "create", item, inv.prepare(project, "create", item))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(has_touch=True)
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#invNav")
                await page.click("#invNew")
                fields = dict(Name="Prüfschraube", Start="7", Minimum="2", Place="Fach B")
                for field, value in fields.items():
                    await page.fill("#inv" + field, value)
                code = page.locator("#invCode")
                save = page.locator("#invSave")
                hint = page.locator('#deskMessage[role="alert"]')
                await expect(code).to_have_attribute("required", "")

                async def submit(value, touch):
                    await code.fill(value)
                    if touch:
                        await save.tap()
                    else:
                        await save.press("Enter")

                for touch in (False, True):
                    if touch:
                        await page.set_viewport_size(dict(width=390, height=844))
                    for value, expected in (("", "Artikelcode eingeben"), ("   ", "Artikelcode eingeben"),
                                            ("ABC!", "Artikelcode prüfen"), ("alt01", "bereits vergeben")):
                        await submit(value, touch)
                        await expect(hint).to_contain_text(expected)
                        await expect(hint).to_be_in_viewport()
                        await expect(code).to_be_focused()
                        self.assertIn("deskMessage", (await code.get_attribute("aria-describedby") or "").split())
                        self.assertFalse(await page.is_visible("#confirm"))
                        self.assertEqual(await code.input_value(), value)
                        for field, original in fields.items():
                            self.assertEqual(await page.input_value("#inv" + field), original)
                    await submit("m3_7.5-x/9", touch)
                    await page.wait_for_selector('#preview:has-text("M3_7.5-X/9")')
                    await expect(page.locator("#preview")).to_contain_text("Anfangsbestand 7 Stück Fach B")
                    await page.click('#confirm button[value="no"]')
                    await page.wait_for_selector('#deskMessage:has-text("Verworfen")')
                self.assertEqual([row["code"] for row in inv.items(project)], ["ALT01"])
            finally:
                await browser.close()

    async def test_busy_workspace(self):
        import asyncio

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            gate = asyncio.Event()
            try:
                page = await browser.new_page(has_touch=True)
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#partnerNav")
                await page.click('[data-tab="labLearn"]')
                sample = page.locator("#labSample")
                await sample.click()
                name = page.locator("#labSkillName")
                await expect(name).to_have_value("Montagebericht")
                await name.fill("Probe")
                sent = []

                async def hold(route):
                    if route.request.method == "POST":
                        sent.append(route.request.post_data_json.get("verb"))
                        await route.continue_()
                        return
                    response = await route.fetch()
                    await gate.wait()
                    await route.fulfill(response=response)

                await page.route("**/api/desk", hold)
                await page.click("#deskReload")
                await expect(sample).to_be_disabled()
                await expect(page.locator("#desk")).to_have_attribute("aria-busy","true")
                await expect(page.locator("#deskMessage")).to_have_attribute("data-state","loading")
                self.assertEqual(await sample.evaluate("b=>getComputedStyle(b).cursor"), "wait")
                for selector in ("#panic", "#allStop", "#deskClose"):
                    await expect(page.locator(selector)).to_be_enabled()
                await sample.click(force=True)
                await sample.tap(force=True)
                await sample.press("Enter")
                gate.set()
                await expect(sample).to_be_enabled()
                await expect(name).to_have_value("Probe")
                self.assertEqual(sent, [])
                await sample.tap()
                await expect(name).to_have_value("Montagebericht")
                self.assertEqual(sent, ["discover"])
                await page.unroute("**/api/desk", hold)
                await page.route("**/api/desk", lambda r: r.abort(), times=1)
                await page.click("#deskReload")
                await page.wait_for_selector('#deskMessage[role="alert"]')
                await expect(page.locator("#desk")).to_have_attribute("aria-busy","false")
                await expect(page.locator("#deskMessage")).to_have_attribute("data-state","error")
                await expect(sample).to_be_enabled()
                async with page.expect_request("**/api/desk"):
                    await page.click("#deskReload")
                await page.click("#deskClose")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await expect(sample).to_be_enabled()
            finally:
                gate.set()
                await browser.close()

    @asynccontextmanager
    async def organizer_pages(self, count=1):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                pages = []
                for _ in range(count):
                    page = await browser.new_page(viewport={"width": 1366, "height": 920}, has_touch=True)
                    page.set_default_timeout(7000)
                    await page.goto(str(self.site.make_url("/")))
                    await page.fill("#code", integration.secret("login"))
                    await page.click("#login button")
                    await page.click("#work")
                    await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                    await page.click('[data-panel="personal"]')
                    pages.append(page)
                yield pages
            finally:
                await browser.close()

    async def test_hours_merge_clean_fields_and_require_a_conflict_choice(self):
        async def save(page, change):
            await page.click("#saveHours")
            await expect(page.locator("#preview")).to_contain_text(change)
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#deskMessage")).to_have_text("Erledigt.")

        async with self.organizer_pages(2) as (a, b):
            for page in (a, b):
                await page.click("#planPanel > summary")
            await a.fill("#dayStart", "11")
            await a.fill("#dayStop", "19")
            await a.fill("#dayBuffer", "23")
            await a.check("#dayWeekend")
            await save(a, "Beginn · 8 → 11")
            await b.click("#deskReload")
            await expect(b.locator("#dayWeekend")).to_be_checked()
            await b.fill("#dayStart", "9")
            await b.fill("#dayStop", "15")
            await save(b, "Beginn · 11 → 9")
            await a.click("#deskReload")
            await expect(a.locator("#dayStart")).to_have_value("9")
            await expect(a.locator("#dayStop")).to_have_value("15")
            await a.fill("#dayBuffer", "30")
            await save(a, "Puffer · 23 → 30")
            await b.fill("#dayBuffer", "45")
            await b.click("#saveHours")
            await expect(b.locator("#saveHours")).to_be_disabled()
            await expect(b.locator("#dayBuffer")).to_have_value("45")
            await b.get_by_text("Eigene Eingabe behalten", exact=True).click()
            await b.click("#saveHours")
            await expect(b.locator("#preview")).to_contain_text("Puffer · 30 → 45")
            await b.click('#confirm button[value="no"]')
            await a.click("#deskReload")
            await expect(a.locator("#desk")).to_have_attribute("aria-busy","false")
            for key, value in (("Start", "9"), ("Stop", "15"), ("Buffer", "30")):
                await expect(a.locator("#day"+key)).to_have_value(value)

    async def test_capture_german_time_and_keep_withdrawals_out_of_drafts(self):
        async with self.organizer_pages() as (page,):
            await page.click("#capturePanel > summary")
            for phrase, due in (("9 Uhr","2027-03-23T09:00"),("9.30 Uhr","2027-03-23T09:30"),
                                ("09:00 Uhr","2027-03-23T09:00"),("vor 12 Uhr","")):
                body="Die Frist ist aufgehoben. Bitte bis 23.03.2027 "+phrase+" liefern."
                await page.fill("#captureBody",body)
                await page.click("#extractTasks")
                await expect(page.locator("#leadRows")).to_contain_text("Rücknahme")
                drafts=page.locator("#leadRows").get_by_text("Als Entwurf öffnen",exact=True)
                await expect(drafts).to_have_count(1)
                await drafts.click()
                await expect(page.locator("#entryDue")).to_have_value(due)
                await expect(page.locator("#entryTitle")).to_have_value(body.split(". ",1)[1])
                await page.click("#clearCard")
            await expect(page.locator("#agendaList [data-entry]")).to_have_count(0)

    async def test_mail_commitment_links_to_confirmed_edited_card(self):
        async with self.organizer_pages() as (page,):
            await page.click("#archivePanel > summary")
            await page.set_input_files("#emlBatch",dict(
                name="Probe.eml",mimeType="message/rfc822",
                buffer=b"Subject: Probe\nFrom: a@example.org\n\nBitte bis 28.12.2027 um 9 Uhr liefern."))
            await page.click("#importBatch")
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#archiveStatus")).to_contain_text("1 Nachricht")
            await page.click("#capturePanel > summary")
            await expect(page.locator("#getCommitments")).to_contain_text("1 offen")
            await expect(page.locator("#captureTitle")).to_have_text("Aufgaben und Zusagen erkennen")
            rows=page.locator("#leadRows")
            for body,count in (("Heute ist Montag.",0),("Bitte prüfen. Bitte messen. Bitte ablegen.",3)):
                await page.fill("#captureBody",body)
                await expect(rows).to_be_empty()
                await page.click("#extractTasks")
                await expect(rows.get_by_role("status")).to_contain_text(f"Eigener Text · {count} offene Vorschläge")
                await expect(page.locator("#getCommitments")).to_contain_text("1 offen")
            await page.click("#getCommitments")
            await expect(rows.get_by_role("status")).to_contain_text("Mailarchiv · 1 offener Vorschlag")
            await rows.get_by_text("Als Entwurf öffnen",exact=True).click()
            await page.fill("#entryTitle","Eigene Kurzfassung")
            await page.click("#storeCard")
            await expect(page.locator("#preview")).to_contain_text("Fundstelle verknüpfen")
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#agendaList")).to_contain_text("Eigene Kurzfassung")
            await page.click("#deskReload")
            await page.click("#getCommitments")
            await expect(rows).to_contain_text("Bereits übernommen")
            await expect(page.locator("#getCommitments")).to_contain_text("0 offen")
            await expect(rows.get_by_role("status")).to_contain_text("Mailarchiv · 0 offene Vorschläge")
            await expect(rows.get_by_text("Als Entwurf öffnen",exact=True)).to_have_count(0)
            await rows.get_by_text("Eintrag öffnen",exact=True).click()
            await expect(page.locator("#entryTitle")).to_have_value("Eigene Kurzfassung")
            await rows.get_by_text("Weitere Kopie entwerfen",exact=True).click()
            await page.click("#storeCard")
            await expect(page.locator("#preview")).to_contain_text("Weitere Kopie")
            await page.click('#confirm button[value="no"]')
            await expect(page.locator("#agendaList [data-entry]")).to_have_count(1)

    async def test_single_occurrence_from_timeline_and_series_scope(self):
        from datetime import date, timedelta
        async with self.organizer_pages() as (page,):
            today=date.fromisoformat(await page.evaluate('new Date().toLocaleDateString("sv-SE",{timeZone:"Europe/Berlin"})'))
            await page.click("#dayAdd")
            await page.fill("#entryTitle","Montageblock")
            await page.select_option("#repeatMenu","DAILY")
            await page.fill("#repeatCount","4")
            await page.fill("#repeatSkip",str(today+timedelta(days=1)))
            await page.click("#storeCard")
            await page.click('#confirm button[value="yes"]')
            title=page.locator("#dayTrack .dayTitle").filter(has_text="Montageblock")
            await title.press("Enter")
            button=page.locator("#agendaList [data-occurrence]")
            await expect(button).to_be_focused()
            await button.press("Enter")
            await expect(page.locator("#preview")).to_contain_text("Nur diesen Termin erledigen")
            await page.click('#confirm button[value="no"]')
            await expect(page.locator("#desk")).to_have_attribute("aria-busy","false")
            for _ in range(3):
                await page.click("#dayNext")
            await title.tap()
            await button.tap()
            stamp=(today+timedelta(days=3)).strftime("%d.%m.%Y")
            await expect(page.locator("#preview")).to_contain_text(stamp)
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#dayTrack")).to_contain_text("Keine offenen")
            await page.click("#deskReload")
            await expect(page.locator("#dayTrack")).to_contain_text("Keine offenen")
            await page.get_by_text("Diesen Termin wieder öffnen",exact=True).click()
            await page.click('#confirm button[value="yes"]')
            await expect(title).to_be_visible()
            await page.get_by_text("Gesamte Serie abschließen",exact=True).click()
            await expect(page.locator("#preview")).to_contain_text("Dies beendet die gesamte Serie.")
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#dayTrack")).to_contain_text("Keine offenen")
            await page.select_option("#agendaFilter","closed")
            await page.get_by_text("Gesamte Serie wieder öffnen",exact=True).click()
            await page.click('#confirm button[value="yes"]')
            await expect(title).to_be_visible()

    async def test_archive_and_demonstration_counts(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 920})
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await page.click('[data-panel="personal"]')
                await page.click("#archivePanel > summary")
                status = page.locator("#archiveStatus")
                await expect(status).to_have_text("0 Nachrichten · 0 von 0 Textabschnitten mit Vektor")
                with patch("app.mailbox12.embed_batch", return_value=None):
                    for n, label in enumerate((
                        "1 Nachricht · 0 von 1 Textabschnitt mit Vektor",
                        "2 Nachrichten · 0 von 2 Textabschnitten mit Vektor",
                    ), 1):
                        await page.set_input_files("#emlBatch", dict(
                            name=f"Probe{n}.eml", mimeType="message/rfc822",
                            buffer=f"Subject: Probe {n}\nFrom: a@example.org\n\nKurzer Text".encode(),
                        ))
                        await page.click("#importBatch")
                        await page.click('#confirm button[value="yes"]')
                        await expect(status).to_have_text(label)

                await page.click("#partnerNav")
                await page.click('#labTabs button[data-tab="labLearn"]')
                await page.click("#labBegin")
                recorded = page.locator("#labRecorded")
                suffix = " · nur dieser Ablauf · maximal 5 min"
                await expect(recorded).to_have_text("0 Schritte" + suffix)
                await page.click("#flows details:has(#reportBody) > summary")
                for n, label in enumerate(("1 Schritt", "2 Schritte"), 1):
                    await page.fill("#reportName", f"Probe{n}")
                    await page.fill("#reportBody", f"Text {n}")
                    await page.click("#addReport")
                    await expect(recorded).to_have_text(label + suffix)
                    await page.click("#labFinish")
                    await expect(page.locator("#deskMessage")).to_have_text(label + " zur Prüfung übernommen.")
                    if n == 1:
                        await page.click("#labBegin")

                await page.click("#deskClose")

                async def memory_counts(route):
                    response = await route.fetch()
                    state = await response.json()
                    state.update(enabled=True, private=False, learning=True, lab=True, encoder=False,
                                 counts={"fact": n}, pending=n, skills=[], errors=[], items=[])
                    await route.fulfill(json=state)

                await page.route("**/api/knowledge?*", memory_counts)
                await page.click("#prefs")
                for n, label in enumerate((
                    "0 Einträge · Nur Volltext · 0 Lernaufgaben offen",
                    "1 Eintrag · Nur Volltext · 1 Lernaufgabe offen",
                    "2 Einträge · Nur Volltext · 2 Lernaufgaben offen",
                )):
                    await page.click("#updateMind" if n else "#knowledge")
                    await expect(page.locator("#stats")).to_have_text(label)
            finally:
                await browser.close()

    async def test_assistance_comparison_only_displays_current_assignment(self):
        helper=self.front.desk.assistance
        view=helper.view
        docs=[dict(id=i,name=f"Test{i}.txt",hash=f"Stand{i}") for i in (1,2,3)]
        def synthetic(*args):
            items=[dict(id=i,name=f"Bauteil {i}",asset=False,docs=[docs[d]]) for i,d in ((10,0),(11,0),(12,1))]
            return dict(view(*args),docs=docs,items=items)
        self.startpatch(patch.object(helper,"view",side_effect=synthetic))
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            gate,started=asyncio.Event(),asyncio.Event()
            try:
                page=await browser.new_page()
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#assistNav")
                root=page.locator("#assistance")
                await root.get_by_text("Datenblätter und Änderungen",exact=True).click()
                doc=root.get_by_role("combobox",name="Projektdatei",exact=True)
                item=root.get_by_role("combobox",name="Zugeordneter Artikel",exact=True)
                compare=root.get_by_text("Datenblatt vergleichen",exact=True)
                async def answer(route):
                    request=route.request
                    if request.method!="POST" or request.post_data_json.get("verb")!="inspect":
                        return await route.continue_()
                    if request.post_data_json["value"]["item"]==11:
                        started.set();await gate.wait()
                    await route.fulfill(json=dict(source="Test1.txt",item="Bauteil",note="Vergleichsbeleg",values=[]))
                await page.route("**/api/desk",answer)
                await expect(item.locator("option")).to_have_count(2)
                await compare.click()
                await expect(root).to_contain_text("Vergleichsbeleg")
                await item.select_option("11")
                await expect(root).not_to_contain_text("Vergleichsbeleg")
                await compare.click()
                await asyncio.wait_for(started.wait(),5)
                await doc.select_option("2")
                await expect(item).to_have_value("12")
                gate.set()
                await expect(page.locator("#desk")).to_have_attribute("aria-busy","false")
                await expect(root).not_to_contain_text("Vergleichsbeleg")
                await doc.select_option("3")
                await expect(compare).to_be_disabled()
                await expect(root).to_contain_text("Eigenschaften und Dokumente")
            finally:
                gate.set()
                await browser.close()

    async def test_project_pages_current_sources_and_reminders(self):
        desk=self.front.desk
        p="Allgemein"
        with desk.db:
            desk.db.executemany("INSERT INTO plans(project,goal,status,created) VALUES(?,?,?,?)",
                                [(p,"Probe","Fertig",i) for i in range(51)])
        for i in range(31):
            desk.schedule.notify(p,"Titel",str(i))
            desk.schedule.log(p,"Aktion")
        desk.shelf.notes(p,"linked","Gemeinsame Quelle")
        with desk.db:
            desk.db.execute("UPDATE parts SET vector=?",(bytes(16),))
        with self.front.db:
            self.front.db.executemany("INSERT INTO notes VALUES(?,?,?)",
                                      [(s,"Gleicher Anfang "*6+s,0) for s in ("Nord","Süd")])
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page()
                page.set_default_timeout(6500)
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click('[data-panel="tasks"]')
                await expect(page.locator("#plansCount")).to_have_text("50 von 51")
                await page.click("#plansMore")
                await expect(page.locator("#planList > .card")).to_have_count(51)
                await page.click('[data-panel="rules"]')
                await page.click("#alertsMore")
                await expect(page.locator("#inbox > .card")).to_have_count(31)
                await page.locator("#rules summary").filter(has_text="Letzte Aktionen").click()
                await page.click("#logMore")
                await expect(page.locator("#audit p")).to_have_count(31)
                await page.click('[data-panel="sources"]')
                await page.click("#docCount")
                await expect(page.locator("#areaGuide")).to_contain_text("1 Quelle · 1 Abschnitt mit Vektor")
                await expect(page.locator("#docList")).to_contain_text("1 Abschnitt · 1 mit Vektor")
                await expect(page.locator("#sharedNote option")).to_have_count(3)
                for ident in ("Nord","Süd"):
                    await expect(page.locator('#sharedNote option[value="'+ident+'"]')).to_contain_text(ident)
                await page.select_option("#sharedNote","Nord")
                await expect(page.locator("#noteChoice")).to_contain_text("Nord")
                with self.front.db:
                    self.front.db.execute("DELETE FROM notes WHERE id='Nord'")
                    self.front.db.execute("INSERT INTO notes VALUES('Neu','Aktuelle Notiz',1)")
                await page.click("#deskReload")
                await expect(page.locator('#sharedNote option[value="Nord"]')).to_have_count(0)
                await expect(page.locator('#sharedNote option[value="Neu"]')).to_have_count(1)
                await expect(page.locator("#includeNote")).to_be_disabled()
                await page.wait_for_function('()=>announced.has("Neu:1")')
                with self.front.db:
                    self.front.db.execute("DELETE FROM notes WHERE id='Neu'")
                    self.front.db.execute("INSERT INTO notes VALUES('Anders','Neue Fälligkeit',2)")
                await page.evaluate("()=>{noteCheckAt=0;tick()}")
                await page.wait_for_function('()=>announced.has("Anders:2")')
                await page.evaluate("()=>notes()")
                self.assertEqual(await page.evaluate('()=>[...announced].length'),2)
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_privacy_and_confirmation_start(self):
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page(viewport={"width":390,"height":700})
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",integration.secret("login"))
                await page.click("#login button")
                await page.wait_for_function("()=>active")
                await page.evaluate('()=>$("knowledge").click()')
                await page.wait_for_function('()=>$("scope").value.length>0')
                await page.check("#private")
                await page.check("#dictation")
                await expect(page.locator("#dictationPause")).to_be_visible()
                await page.uncheck("#private")
                await expect(page.locator("#dictationPause")).to_be_hidden()
                self.assertTrue(await page.is_checked("#dictation"))
                await page.evaluate('()=>$("library").close()')
                for width,height in ((390,700),(700,390)):
                    await page.set_viewport_size(dict(width=width,height=height))
                    for key in ("Escape","Back"):
                        await page.evaluate("""()=>{
                            $("confirmTitle").textContent="Test";
                            $("preview").textContent="Projekt Alpha\\n"+"Prüfung\\n".repeat(90);
                            openConfirmation($("confirm"));
                        }""")
                        self.assertEqual(await page.evaluate('()=>$("confirm").scrollTop+$("preview").scrollTop'),0)
                        self.assertGreater(await page.evaluate("""()=>{
                            for(const el of [$("confirm"),$("preview")])el.scrollTop=500;
                            return $("confirm").scrollTop+$("preview").scrollTop;
                        }"""),0)
                        if key=="Escape":
                            await page.keyboard.press(key)
                        else:
                            await page.click('#confirm button[value="no"]')
                        await expect(page.locator("#confirm")).to_be_hidden()
            finally:
                await browser.close()

    async def test_assistance_rule_counter_distinguishes_trial_and_active_version(self):
        from app import authority, reading_rules
        self.front.desk.set_policy("Allgemein",4,{k:4 for k in authority.TOOLS})
        self.front.mind.learn=True
        async def sample(server,path,body,timeout):
            self.assertEqual(path,"route-test")
            return json.dumps(reading_rules.trial(body))
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page()
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                key=integration.secret("login")
                await page.fill("#code",key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#assistNav")
                root=page.locator("#assistance")
                guide=page.locator("#areaGuide .areaCaption strong")
                async def counts(stored,tests):
                    await expect(guide).to_have_text(f"Regelversionen {stored} · aktiv {stored} · inaktiv 0 · offene Tests {tests}")
                await root.get_by_text("Leseregeln",exact=True).click()
                await counts(0,0)
                await root.get_by_label("Eigene Formulierung").fill("wie läuft mein vormittag")
                with patch("app.knowledge.local_call",side_effect=sample):
                    await root.get_by_text("Isoliert testen",exact=True).click()
                    await counts(0,1)
                    await root.get_by_label("Leseziel").select_option(index=1)
                    await counts(0,0)
                    await root.get_by_label("Leseziel").select_option(index=0)
                    await page.evaluate("""()=>{
                        const schedule=window.setTimeout;
                        window.setTimeout=(fn,ms,...a)=>{
                            if(ms===90000){
                                window.expireRule=fn;
                                window.setTimeout=schedule;
                            }
                            return schedule(fn,ms,...a);
                        };
                    }""")
                    await root.get_by_text("Isoliert testen",exact=True).click()
                    await counts(0,1)
                    await page.evaluate("()=>window.expireRule()")
                    await expect(root).to_contain_text("Prüfung abgelaufen")
                    await counts(0,0)
                    await root.get_by_text("Isoliert testen",exact=True).click()
                    await counts(0,1)
                    for accept in (False,True):
                        await root.get_by_text("Geprüfte Regel aktivieren",exact=True).click()
                        await expect(page.locator("#preview")).to_contain_text("90 Tage")
                        if accept:
                            await page.fill("#extraCode",key)
                        await page.click('#confirm button[value="'+("yes" if accept else "no")+'"]')
                        await expect(page.locator("#desk")).to_have_attribute("aria-busy","false")
                        await counts(int(accept),int(not accept))
                    await root.get_by_text("Version erneut testen",exact=True).click()
                    await counts(1,1)
                    await root.get_by_label("Eigene Formulierung").fill("Neue Probe")
                    await counts(1,0)
            finally:
                await browser.close()

    async def test_project_assistance(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page=await browser.new_page(viewport={"width":1200,"height":920})
                page.set_default_timeout(7000)
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                key=integration.secret("login")
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#assistNav")
                root=page.locator("#assistance")
                await root.get_by_label("Arbeitsschritt",exact=True).fill("Passprobe")
                await root.get_by_text("Schritt ergänzen",exact=True).click()
                await page.wait_for_selector('#preview:has-text("Passprobe")')
                await page.fill("#extraCode",key)
                await page.click('#confirm button[value="yes"]')
                await root.get_by_text("Passprobe",exact=True).wait_for()
                card=root.locator(".card").filter(has_text="Passprobe")
                await expect(card.get_by_text("Nach oben",exact=True)).to_be_disabled()
                await card.get_by_text("Bearbeiten",exact=True).click()
                await card.get_by_label("Minuten",exact=True).fill("33")
                await card.get_by_text("Änderung prüfen",exact=True).click()
                await expect(page.locator("#preview")).to_contain_text("33 Min.")
                await page.fill("#extraCode",key)
                await page.click('#confirm button[value="yes"]')
                await expect(card).to_contain_text("33 Min.")
                await root.get_by_text("Wissensnetz",exact=True).click()
                name=root.get_by_label("Arbeitsschritt",exact=True)
                mins=root.get_by_label("Aufwand in Minuten",exact=True)
                target=root.get_by_label("Ziel",exact=True)
                await name.fill("Nächste Probe")
                await mins.fill("76")
                await target.fill("Bauabschnitt")
                for button in ("Erledigt","Wieder öffnen","Löschen"):
                    for accept in (False,True):
                        await card.get_by_text(button,exact=True).click()
                        await expect(page.locator("#preview")).to_contain_text("Passprobe")
                        if accept:
                            await page.fill("#extraCode",key)
                        await page.click('#confirm button[value="'+("yes" if accept else "no")+'"]')
                        await expect(page.locator("#desk")).to_have_attribute("aria-busy","false")
                        await expect(name).to_have_value("Nächste Probe")
                        await expect(mins).to_have_value("76")
                        await expect(target).to_have_value("Bauabschnitt")
                await expect(card).to_have_count(0)
                await root.get_by_label("Begriff",exact=True).fill("Temperatursensor")
                await root.get_by_label("Ziel",exact=True).fill("Montierung")
                await root.get_by_text("Beziehung bestätigen",exact=True).click()
                await page.wait_for_selector('#preview:has-text("Montierung")')
                await page.fill("#extraCode",key)
                await page.click('#confirm button[value="yes"]')
                await root.get_by_text("Temperatursensor passt zu Montierung",exact=True).first.wait_for()
                await expect(name).to_have_value("Nächste Probe")
                await expect(target).to_have_value("")
                await page.click("#invNav")
                self.assertEqual(await root.inner_text(),"")
                await page.click("#assistNav")
                await expect(name).to_have_value("")
                self.assertEqual(errors,[])
            finally:
                await browser.close()

    async def test_review_and_commit_bill(self):
        desk=self.front.desk
        inv,p=desk.inventory,"Allgemein"
        row=twin.node(desk,p,dict(name="Halter",value="3",unit="mm",area="Mechanik",reason="Test",stock=0,need=3))
        with desk.db:
            model=twin.save(desk.db,p,{"Halter":row},"Test",int(time.time()))
        def apply(verb,**args):
            return inv.post(p,verb,args,inv.prepare(p,verb,args))
        for code in ("ABC","XYZ"):
            apply("create",code=code,kind="supply",unit="Stück",place="Box",name="Halter "+code,amount=2,minimum=0)
        apply("link",model=model,node="Halter",id=1,rev=1)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(7000)
                key=integration.secret("login")
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#invNav")
                await page.click("#invMaterials summary")
                await page.click("#invBill button")
                await page.click("#invCatalog summary")
                await page.select_option("#invAlternatives",value="2")
                await page.click("#invUpdateCatalog")
                await page.wait_for_selector('#preview:has-text("XYZ")')
                await page.fill("#extraCode",key)
                await page.click('#confirm button[value="yes"]')
                await page.wait_for_selector('#invMaterials:not([open]) #invBill:has-text("XYZ")',state="attached")
                await page.click("#invMaterials summary")
                await page.click("#invBatch")
                await page.wait_for_selector('#preview:has-text("Stückliste")')
                self.assertEqual(inv.get(p,1)["mine"],0)
                await page.fill("#extraCode",key)
                await page.click('#confirm button[value="yes"]')
                await page.wait_for_selector('#invBill:has-text("hier reserviert 2")',state="attached")
                self.assertEqual(inv.get(p,1)["mine"],2)
                self.assertEqual(inv.get(p,2)["mine"],0)
            finally:
                await browser.close()

    async def test_open_project_with_enter(self):
        from app import authority

        desk = self.front.desk
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.wait_for_selector("#work:enabled")
                for mode in ("single", "double", "held"):
                    await page.focus("#work")
                    await page.keyboard.down("Enter")
                    if mode != "held":
                        await page.keyboard.up("Enter")
                    await expect(page.locator("#deskTitle")).to_be_focused()
                    await expect(page.locator("#projectLevel")).to_have_value("4")
                    if mode == "held":
                        await page.keyboard.down("Enter")
                        await page.keyboard.up("Enter")
                    elif mode == "double":
                        await page.keyboard.press("Enter")
                    await page.click("#deskReload")
                    await expect(page.locator("#deskMessage")).not_to_contain_text("Wird verarbeitet")
                    self.assertEqual(desk.policy.view("Allgemein")["level"], 4)
                    if mode != "held":
                        await page.keyboard.press("Escape")
                await page.focus("#deskTitle")
                await page.keyboard.press("Tab")
                await expect(page.locator("#panic")).to_be_focused()
                await page.keyboard.press("Enter")
                await expect(page.locator("#projectLevel")).to_have_value("0")
                self.assertEqual(desk.policy.view("Allgemein")["level"], 0)
            finally:
                await browser.close()

    async def test_studio(self):
        desk = self.front.desk
        desk.files.root = Path(self.temp.name) / "project"
        desk.files.root.mkdir()
        project, name = "Allgemein", "Achse.json"
        parts = [dict(name="Basis", shape="box", size=[78, 64, 7]),
                 dict(name="Lager", shape="cylinder", diameter=40, height=28,
                      holes=[dict(diameter=25)], at=[0, 0, 7])]
        desk.files._commit(project, name, json.dumps(dict(parts=parts)).encode(), None)
        desk.files._commit(project, "Teil.json", json.dumps(dict(parts=parts[:1])).encode(), None)
        rows = twin.from_cad(desk, project, {"path": name}, {})
        twin.save(desk.db, project, rows, "Konstruktion", int(time.time()))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                                               args=["--disable-dev-shm-usage", "--disable-gpu"])
            try:
                page = await browser.new_page(viewport={"width": 1440, "height": 920}, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await expect(page.locator("#projectGroups button")).to_have_count(5)
                await expect(page.locator("#projectSeat #wave")).to_be_visible()
                await page.click("#partnerNav")
                await page.wait_for_selector("#studioSave:enabled")
                await expect(page.locator("#studioFile")).to_have_value(name)
                view = page.locator("#studioView")
                expanded = page.locator('#studio [aria-label="Zerlegt"]')
                await page.evaluate("window.before = studioView.toDataURL()")
                await expanded.click()
                await page.wait_for_selector("#studioSave:enabled")
                await expect(expanded).to_have_attribute("aria-pressed", "true")
                self.assertTrue(await page.evaluate("before !== studioView.toDataURL()"))
                await page.select_option("#studioPart", "1")
                await expect(page.locator("#studioSizes")).to_contain_text("25 mm")
                await page.select_option('#studio [aria-label="Explosionsachse"]', "0")
                await page.wait_for_selector("#studioSave:enabled")
                for key in ("+", "ArrowDown", "0"):
                    await page.evaluate("window.before = studioView.toDataURL()")
                    await view.press(key)
                    await page.wait_for_selector("#studioSave:enabled")
                    self.assertTrue(await page.evaluate("before !== studioView.toDataURL()"), key)
                await page.click('#studio [aria-label="Schnitt"]')
                await page.locator('#studio [aria-label="Schnitttiefe"]').press("ArrowRight")
                await expect(page.locator("#studio output")).to_have_text("51 %")
                async with page.expect_download() as download:
                    await page.click("#studioSave:enabled")
                image = await (await download.value).path()
                self.assertTrue(image.read_bytes().startswith(b"\x89PNG"))
                # The pin owns its renderer after the project dialog has released the source.
                await page.click("#labPin")
                pin = page.locator("#pinLayer .compactModel")
                await expect(pin).to_have_attribute("aria-busy", "false")
                await expect(pin.locator("select").first).to_have_value("1")
                await expect(pin.locator("output")).to_have_text("51 %")
                await expect(pin.get_by_role("button", name="Schnitt")).to_have_attribute("aria-pressed", "true")
                await expect(page.locator("#studioFile option")).to_have_count(0)
                await page.evaluate("window.pinnedCanvas=pinLayer.querySelector('canvas')")
                for key in ("+", "ArrowDown"):
                    await page.evaluate("window.before=pinnedCanvas.toDataURL()")
                    await pin.locator("canvas").press(key)
                    await page.wait_for_function("()=>before!==pinnedCanvas.toDataURL()")
                await pin.get_by_role("button", name="Zerlegt").click()
                await expect(pin.locator('[aria-label="Explosionsachse"]')).to_have_value("0")
                await pin.locator("select").first.select_option("0")
                await expect(pin.locator("small")).to_contain_text("78 × 64 × 7 mm")
                for w, h in ((320, 680), (390, 844), (844, 390), (1440, 920)):
                    await page.set_viewport_size(dict(width=w, height=h))
                    self.assertTrue(await pin.evaluate("el=>el.scrollWidth<=el.clientWidth+1"))
                    await expect(pin.get_by_role("button", name="Zerlegt")).to_be_in_viewport(ratio=0.9)
                    await expect(pin.locator("canvas")).to_be_in_viewport(ratio=0.95)
                await page.click('#pinLayer [aria-label="Fenster schließen"]')
                await expect(pin).to_have_count(0)
                self.assertTrue(await page.evaluate("pinnedCanvas.hidden"))
                await page.click("#work")
                await page.click("#partnerNav")
                await page.wait_for_selector("#studioSave:enabled")
                await page.click("#studioCompare")
                await page.wait_for_selector("#measureData")
                await expect(page.locator("#measureInfo")).to_contain_text(name)
                await expect(page.locator("#studioFile option")).to_have_count(0)
                await page.click("#leaveMeasure")
                await page.click('[data-panel="apps"]')
                await page.select_option("#appPath", "Teil.json")
                await page.click("#openModel")
                await page.wait_for_selector("#studioSave:enabled")
                await expect(page.locator("#studioFile")).to_have_value("Teil.json")
                await expect(expanded).to_be_disabled()
                await expect(page.locator("#studioCompare")).to_be_hidden()
                await page.set_viewport_size({"width": 390, "height": 844})
                self.assertTrue(await page.evaluate("desk.scrollWidth <= desk.clientWidth"))
                await page.click('[data-tab="labModel"]')
                await expect(page.locator("#studioPart option")).to_have_count(0)
                # The confirmed file is selected even if there is another linked assembly.
                from app import craft
                async def generate(mode, raw):
                    self.assertEqual(mode, "craft")
                    return craft.produce(json.loads(raw), desk.files.root)
                desk.writes = True
                await page.click('[data-panel="apps"]')
                await page.fill("#productName", "Neue Platte")
                await page.click("#apps details:has(#makePart) > summary")
                await page.select_option("#cadType", "scad")
                for key, value in [("Width", "90"), ("Depth", "60"), ("Height", "9"), ("Bore", "12")]:
                    await page.fill("#cad" + key, value)
                await page.click("#makePart")
                await expect(page.locator("#preview")).to_contain_text("Neue Platte.scad")
                with patch("app.shelf.application", generate):
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector("#studioSave:enabled")
                await expect(page.locator("#studioFile")).to_have_value("Ergebnisse/Neue Platte.scad")
                await expect(page.locator("#studioSizes")).to_contain_text("90 mm")
                source, target = "Ergebnisse/Neue Platte.scad", "Neue Platte.json"
                raw = desk.files.read(project, source)
                await page.click('[data-tab="labModel"]')
                await page.click("#labModel details:has(#labCadFile) > summary")
                await page.fill("#labCadFile", "Notiz/Test.json")
                await expect(page.locator("#labCadHint")).to_contain_text("Notiz/ ist gesperrt")
                await expect(page.locator("#labCadCopy")).to_be_hidden()
                await page.click("#labCadBrowse")
                await page.select_option("#labCadOptions", source)
                await expect(page.locator("#labCadHint")).to_contain_text("Ergebnisse/ ist keine Eingabe")
                for selector in ("#labCad", "#labBuild"):
                    await expect(page.locator(selector)).to_be_disabled()
                await page.click("#labCadCopy")
                await expect(page.locator("#preview")).to_contain_text(target)
                await page.click('#confirm button[value="no"]')
                await expect(page.locator("#deskMessage")).to_contain_text("Verworfen")
                self.assertIsNone(desk.files.current(project, target))
                for selector in ("#labCadCopy", "#labCad"):
                    await page.click(selector)
                    await page.fill("#extraCode", integration.secret("login"))
                    await page.click('#confirm button[value="yes"]')
                    await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
                    await expect(page.locator("#labCadFile")).to_have_value(target)
                await expect(page.locator("#labRows")).to_contain_text(target)
                await page.click("#labBuild")
                await expect(page.locator("#flows")).to_be_visible()
                steps = json.loads(await page.locator("#flowJson").input_value())
                self.assertEqual(len(steps), 2)
                self.assertEqual(steps[0]["path"], target)
                self.assertEqual(desk.files.read(project, source), raw)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_console(self):
        desk = self.front.desk
        desk.files.root = Path(self.temp.name) / "project"
        desk.files.root.mkdir()
        p, name = "Allgemein", "Basis.json"
        body = json.dumps(dict(parts=[dict(name="Basis", shape="box", size=[78, 64, 7])]))
        desk.files._commit(p, name, body.encode(), None)
        rows = twin.from_cad(desk, p, {"path": name}, {})
        rows["1 Basis · X"]["value"] = "80"
        twin.save(desk.db, p, rows, "Konstruktion", int(time.time()))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 850})
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: external.append(r.url)
                        if r.url.startswith("http") and not r.url.startswith(origin) else None)
                page.set_default_timeout(8000)
                await page.goto(origin)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.wait_for_selector("#main[data-view=voice] #work:enabled")
                await page.wait_for_function("() => wave.width >= 520")
                await page.evaluate("window.firstRing = document.querySelector('#wave')")
                await page.evaluate("window.frameOne = firstRing.toDataURL()")
                await page.wait_for_function("() => firstRing.toDataURL() !== frameOne")
                wide = await page.locator("#core").bounding_box()
                mic = await page.locator("#mic").bounding_box()
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                for width in (1366, 390):
                    await page.set_viewport_size({"width": width, "height": 850})
                    tabs = page.locator("#deskNav button:visible")
                    await tabs.first.focus()
                    count = await tabs.count()
                    for direction in ("Tab", "Shift+Tab"):
                        for _ in range(count - 1):
                            await page.keyboard.press(direction)
                            self.assertTrue(await page.evaluate("""() => {
                                const b=document.activeElement, bar=document.getElementById("deskNav");
                                const r=b.getBoundingClientRect(), area=bar.getBoundingClientRect();
                                return bar.contains(b) && r.left>=area.left-1 && r.right<=area.right+1;
                            }"""), (width, direction))
                    await page.keyboard.press("Enter")
                    await expect(tabs.first).to_have_attribute("aria-current", "true")
                    await page.keyboard.press("Tab")
                    await page.keyboard.press("Space")
                    await expect(tabs.nth(1)).to_have_attribute("aria-current", "true")
                    await page.click('[data-panel="sources"]')
                await page.click("#deskClose")
                await page.set_viewport_size({"width": 1366, "height": 850})
                await page.click("#dockToggle")
                await page.click("#dockMeasure")
                await page.wait_for_selector('#deltaSize:has-text("2,0")')
                self.assertEqual(await page.inner_text("#targetSize"), "80,0 mm")
                self.assertEqual(await page.inner_text("#fileSize"), "78,0 mm")
                self.assertIn("Basis.json", await page.inner_text("#measureInfo"))
                self.assertTrue(await page.is_hidden("#demoModel"))
                await page.wait_for_function("""() => {
                    const c=document.querySelector('#modelView');
                    return c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data[3]===255;
                }""")
                await page.evaluate("window.modelOne = modelView.toDataURL()")
                await page.locator("#modelView").press("ArrowLeft")
                await page.wait_for_function("() => modelView.toDataURL() !== modelOne")
                await page.select_option("#measureAxis", "2")
                self.assertEqual(await page.inner_text("#fileSize"), "7,0 mm")
                async with page.expect_download() as download:
                    await page.click("#measureReport")
                report = await (await download.value).path()
                self.assertIn("Basis · Breite · Soll 80,0 mm · Ist 78,0 mm", report.read_text())
                await page.wait_for_function("() => !core.getAnimations().length")
                small = await page.locator("#core").bounding_box()
                self.assertLess(small["width"], wide["width"] / 3)
                self.assertEqual(mic, await page.locator("#mic").bounding_box())
                self.assertTrue(await page.evaluate("firstRing === document.querySelector('#wave')"))
                await page.click("#core")
                await page.wait_for_selector("#main[data-view=voice] #wave")
                self.assertEqual(await page.text_content("#measureProject"), "")
                await page.emulate_media(reduced_motion="reduce")
                await page.set_viewport_size({"width": 390, "height": 844})
                await page.click("#work")
                await page.click("#dimensionNav")
                await page.wait_for_selector("#measureData")
                self.assertTrue(await page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                self.assertTrue(await page.evaluate("!core.getAnimations().length"))
                self.assertEqual(await page.get_attribute("#mic", "aria-pressed"), "false")
                await page.keyboard.press("Escape")
                await page.wait_for_selector("#main[data-view=voice]")
                await page.keyboard.press("a")
                self.assertEqual(await page.input_value("#question"), "a")
                await page.keyboard.press("Escape")
                await page.click("#prefs")
                await page.click("#logout")
                await page.wait_for_selector("#gate")
                self.assertFalse(errors, errors)
                self.assertFalse(external, external)
            finally:
                await browser.close()

    async def test_first_project_response_keeps_open_dock(self):
        """A slow initial status must neither expose early controls nor swallow the first click."""
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            release=asyncio.Event()
            try:
                page=await browser.new_page()
                page.set_default_timeout(7000)
                arrived=asyncio.Event()
                async def hold(route):
                    response=await route.fetch()
                    arrived.set()
                    await release.wait()
                    await route.fulfill(response=response)
                await page.goto(str(self.site.make_url("/")))
                await page.route("**/api/status",hold)
                await page.fill("#code",integration.secret("login"))
                await page.click("#login button")
                await asyncio.wait_for(arrived.wait(),7)
                await page.click("#dockToggle")
                self.assertTrue(await page.is_hidden("#dockLab"))
                release.set()
                await page.wait_for_selector("#work:enabled")
                self.assertEqual(await page.get_attribute("#dockToggle","aria-expanded"),"true")
                await page.click("#dockLab")
                await page.wait_for_selector("#labCount strong")
            finally:
                release.set()
                await browser.close()

    async def test_memory_keeps_authorized_profile_and_reloads_its_notes(self):
        people = [dict(person=k * 32, name=k.upper()) for k in ("a", "b")]
        key = integration.secret("login")
        with patch.object(self.front.desk.partner, "people", return_value=people):
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                    args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
                try:
                    page = await browser.new_page()
                    page.set_default_timeout(7000)
                    await page.goto(str(self.site.make_url("/")))
                    await page.fill("#code", key)
                    await page.click("#login button")
                    await page.click("#work")
                    await page.click("#partnerNav")
                    await page.click('[data-tab="labMemory"]')
                    selected, cards = page.locator("#labPerson"), page.locator("#labNotes")

                    async def ready(person="a" * 32):
                        await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
                        await expect(selected).to_have_value(person)
                        await expect(page.locator("#labRemember")).to_be_enabled()

                    async def confirm():
                        await page.fill("#extraCode", key)
                        await page.click('#confirm button[value="yes"]')
                        await ready()

                    await selected.select_option("a" * 32)
                    await ready()
                    for field, value in (("Topic", "Testfarbe"), ("Fact", "Blau"), ("Source", "Muster")):
                        await page.fill("#lab" + field, value)
                    await page.click("#labRemember")
                    await confirm()
                    await expect(cards).to_contain_text("Blau")
                    await expect(page.locator("#labGuide")).to_contain_text("1 Angabe")
                    await page.click("#deskReload")
                    await ready()
                    await cards.get_by_text("Bearbeiten", exact=True).click()
                    await page.fill("#labFact", "Grün")
                    await page.click("#labRemember")
                    await page.click('#confirm button[value="no"]')
                    await ready()
                    await expect(cards).to_contain_text("Blau")
                    await page.click("#labRemember")
                    await confirm()
                    await expect(cards).to_contain_text("Grün")
                    for other in ("b" * 32, ""):
                        await selected.select_option(other)
                        await ready(other)
                        await expect(cards).to_be_empty()
                    await selected.select_option("a" * 32)
                    await ready()
                    await cards.get_by_text("Vergessen", exact=True).click()
                    await confirm()
                    await expect(cards).to_be_empty()
                    await page.fill("#labFact", "Eigener Entwurf")
                    people.pop(0)
                    await page.click("#deskReload")
                    await ready("")
                    await expect(page.locator("#labFact")).to_have_value("")
                    await expect(cards).to_contain_text("nicht mehr verfügbar")
                finally:
                    await browser.close()

    async def test_partner(self):
        desk = self.front.desk
        desk.files.root = Path(self.temp.name) / "project"
        desk.files.root.mkdir()
        key = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 920})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("bestätigt")')

                async def fits():
                    self.assertTrue(
                        await page.evaluate(
                            "()=>{const p=document.querySelector('#desk');return p.scrollWidth<=p.clientWidth+1;}"
                        )
                    )

                async def tab(name):
                    await page.click('#labTabs button[data-tab="' + name + '"]')

                await page.fill("#code", key)
                await page.click("#login button")
                await page.click("#dockToggle")
                await page.click("#dockLab")
                await page.wait_for_selector("#labCount strong")
                await tab("labModel")
                await page.click("#labForm summary")
                for id, value in {"Name": "Rohr", "Value": "80", "High": "86", "Why": "Messung"}.items():
                    await page.fill("#lab" + id, value)
                await page.select_option("#labUnit", "mm")
                await page.click("#labNode")
                await confirm("Merkmal speichern")
                await page.wait_for_selector('#labRows:has-text("Rohr")')
                await page.click("#labForm summary")
                await page.select_option("#labRoot", "Rohr")
                await expect(page.locator("#labGuide")).to_contain_text("Rohr · 80 mm")
                await page.fill("#labTarget", "91")
                await page.click("#labSimulate")
                await page.wait_for_selector('#labResult:has-text("Grenzen")')
                await page.click('#labChoices button:has-text("86")')
                await confirm("Variante übernehmen")
                await page.wait_for_selector('#labRows:has-text("86 mm")')
                await fits()
                if os.getenv("B1_QA_SCREEN"):
                    await page.screenshot(path=os.environ["B1_QA_SCREEN"] + ".png")
                await check_pins(page)
                await page.click("#work")
                await page.click("#partnerNav")
                await tab("labLearn")
                await page.click("#labBegin")
                await page.wait_for_selector("#labRecord")
                await page.click("#labCancel")
                await page.locator("#flows details:has(#flowJson) > summary").click()
                editor = page.locator("#flowJson")
                demo = [dict(mode="document", name="Probe", format="docx", body="Fassung A", pdf=False)]
                with patch.object(practice, "samples", wraps=practice.samples) as selected:
                    for command, draft, hint in (
                        ("labBegin", "[", "Ungültiges JSON"),
                        ("labBegin", "null", "Liste von Ablaufschritten"),
                        ("labTake", "[}", "Ungültiges JSON"),
                        ("labBegin", json.dumps(demo), "Schritte aktualisieren"),
                    ):
                        await editor.fill(draft)
                        await page.click("#partnerNav")
                        await page.click("#" + command)
                        await page.wait_for_selector(f'#deskMessage:has-text("{hint}")')
                        self.assertEqual(await editor.input_value(), draft)
                        self.assertTrue(await editor.is_visible())
                        self.assertTrue(await editor.evaluate("el=>el===document.activeElement && el.getAttribute('aria-describedby')==='deskMessage'"))
                        self.assertTrue(await page.is_hidden("#labRecord"))
                        self.assertEqual(await page.text_content("#labRecorded"), "")
                    await page.click("#replaceFlow")
                    await page.click("#partnerNav")
                    await page.click("#labBegin")
                    await page.wait_for_selector('#labRecorded:has-text("1 Schritt ·")')
                    demo[0]["body"] = "Fassung B"
                    await editor.fill(json.dumps(demo))
                    await page.click("#labFinish")
                    await page.wait_for_selector('#deskMessage:has-text("Schritte aktualisieren")')
                    self.assertTrue(await page.is_visible("#labRecord"))
                    selected.assert_not_called()
                    await page.click("#replaceFlow")
                    await page.click("#labFinish")
                    await page.wait_for_selector('#labDemonstration:has-text("Fassung B")', state="attached")
                    selected.assert_called_once_with(demo)
                    self.assertTrue(await page.is_hidden("#labRecord"))
                await page.click("#labSample")
                await page.wait_for_selector(
                    '#labDemonstration:has-text("Variante A")', state="attached"
                )
                with (
                    patch("app.flows.shelf.application", studio),
                    patch(
                        "app.delegation.runner.shutil.disk_usage",
                        return_value=SimpleNamespace(free=8 * 1024**3),
                    ),
                ):
                    await page.click("#labTrial")
                    await page.wait_for_selector("#labLearnNow:enabled")
                    report = page.locator("#labResult")
                    await expect(report).to_contain_text("Bestanden")
                    await page.fill("#labExpected2", "Variante C")
                    await expect(report).to_be_empty()
                    await expect(page.locator("#labLearnNow")).to_be_disabled()
                    await page.click("#labTrial")
                    await page.wait_for_selector('#deskMessage[role="alert"]')
                    await expect(report).to_be_hidden()
                    await expect(page.locator("#labLearnNow")).to_be_disabled()
                    await page.fill("#labExpected2", "Variante B")

                    async def edit_during_trial(route):
                        result = await route.fetch()
                        await page.fill("#labExpected2", "Variante C")
                        await route.fulfill(response=result)

                    await page.route("**/api/desk", edit_during_trial, times=1)
                    await page.click("#labTrial")
                    await expect(page.locator("#deskMessage")).to_contain_text("erneut testen")
                    await expect(report).to_be_empty()
                    await expect(page.locator("#labLearnNow")).to_be_disabled()
                    await page.fill("#labExpected2", "Variante B")
                    await page.click("#labTrial")
                    await page.wait_for_selector("#labLearnNow:enabled")
                    await expect(page.locator("#labGuide")).to_contain_text("Beide Tests bestanden")
                    await page.click("#labLearnNow")
                    await confirm("Fähigkeit aktivieren")
                    await page.wait_for_selector('#labSkills:has-text("Aktiv")')
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await fits()
                    if os.getenv("B1_QA_SCREEN"):
                        await page.screenshot(path=os.environ["B1_QA_SCREEN"] + "-mobile.png")
                    await page.click('#labSkills button:has-text("Auftrag prüfen")')
                    await confirm("Montagebericht")
                    await page.wait_for_selector('#wOrders:has-text("Montagebericht")')
                    await page.click('#wOrders button:has-text("Ablage prüfen")')
                    await page.fill("#extraCode", key)
                    self.front.governor.data.update(free=12000, cpu=0, battery=False)
                    self.front.governor.last = time.monotonic()
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector('#deskMessage:has-text("abgelegt")')
                await page.click("#partnerNav")
                await tab("labMetrics")
                await page.wait_for_selector('#labHealth:has-text("Lernprobe")')
                await fits()
                await page.click("#deskClose")
                await page.click("#prefs")
                await page.click("#logout")
                await page.wait_for_selector(".labPane", state="detached")
                self.assertFalse(errors, errors)
            except Exception:
                print("UI status", (await page.text_content("#deskMessage"))[:160], errors[:3])
                raise
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
