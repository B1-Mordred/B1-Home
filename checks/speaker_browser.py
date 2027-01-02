"""Authenticated profile, enrollment, voice command review and hard stop in Chromium. Silent test inputs."""

import asyncio
from contextlib import asynccontextmanager
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from playwright.async_api import async_playwright, expect

from browser_roles import ordinary_browser

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / folder) for folder in (".", "tests")]
import test_speakers as fixture
import test_cameras


class Browser(fixture.Rig, unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def manual_admin(self, *, pin=False, width=1280, level=0, change=None):
        self.cap(level)
        desk = self.front.desk
        root = Path(self.temp.name) / "synthetic-projects"
        desk.files.root = root
        folder = root / self.p
        folder.mkdir(parents=True)
        (folder / "Farbe.txt").write_text("Späte Antwort")
        policy = desk.policy.view(self.p)
        if pin:
            ident = self.register(rights=[])
            person, = self.h.vault.profiles(self.p)
            code = "62814075"
            offered = self.h.codes.offer(self.p, person)["revision"]
            result = await self.control("personalCode", id=ident, pin=code, confirm=True,
                                        devices=True, revision=offered)
            self.assertEqual(result.status, 200)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": width, "height": 880}, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda _: errors.append(True))
                page.set_default_timeout(8500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.wait_for_selector("#allStop")
                if pin:
                    await ordinary_browser(page)
                    await page.click("#manageOpen")
                    await page.fill("#manageSearch", "Geräte als Admin")
                    await page.click('[data-route="nodes#deviceAdmin"]')
                    await page.fill("#deviceAdminPin", code)
                    await page.press("#deviceAdminPin", "Enter")
                    await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                    await expect(page.locator("#deviceAdminPin")).to_have_value("")
                    await expect(page.locator("#deviceAdminTitle")).to_have_text("Systemadministrator")
                yield page, code if pin else self.code
                if change is not None:
                    self.assertIn(change, ("office", "stop"))
                    policy["epoch"] += 1
                    if change == "office":
                        policy["tools"]["office"] = 1
                    else:
                        policy["level"] = 0
                        self.assertTrue(desk.policy.stopped)
                self.assertEqual(desk.policy.view(self.p), policy)
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def visit_admin_section(self, page, section):
        await page.click("#manageOpen")
        await page.fill("#manageSearch", "")
        await page.click(f'[data-route="{section}"]')
        await page.wait_for_selector(f'#desk[open][data-section="{section}"]')
        await expect(page.locator("#desk")).not_to_have_attribute("aria-busy", "true")

    async def test_ir_selection_survives_reorder_but_not_removal(self):
        desk = self.front.desk
        desk.nodes.enabled = True
        state = desk.nodes.state

        def hub(suffix):
            keys = [dict(id=letter, button=button, remote="Test", khz=38, control=True)
                    for letter, button in (("a", "Lauter"), ("b", "Leiser"))]
            return dict(device="esp-00010203040" + suffix, name="Hub " + suffix, room="Labor",
                        level=0, cap=3, state="Bereit", spec=dict(parts=["ir"]), plan="IR",
                        versions=[], proposals={}, suggestions={}, alerts=[], stats=dict(warn=[]),
                        sample=dict(values={}, levels={}, version="test"), age=0,
                        infrared=dict(ref=suffix, keys=keys, manage=True))

        first, second = hub("1"), hub("2")
        devices = [first, second]
        self.enterContext(patch.object(desk.nodes, "state", lambda *a, **k: dict(state(*a, **k), devices=devices)))
        async with self.manual_admin(width=390) as (page, _):
            await page.click("#work")
            await page.click("#nodesNav")
            key, send = page.locator("#irKey"), page.locator("#irSend")
            await expect(key).to_be_visible()
            await key.select_option("a")
            await expect(send).to_be_enabled()
            keys = first["infrared"]["keys"]
            keys.reverse()
            await page.evaluate("window.reloadDevicePanels()")
            await expect(key.locator("option").last).to_have_attribute("value", "a")
            await expect(key).to_have_value("a")
            await expect(send).to_be_enabled()
            keys.pop()
            await page.evaluate("window.reloadDevicePanels()")
            await expect(key.locator('option[value="a"]')).to_have_count(0)
            await expect(send).to_be_disabled()
            await expect(key).to_have_value("")
            await expect(page.locator("#irDelete")).to_be_hidden()
            await key.select_option("b")
            await expect(send).to_be_enabled()
            devices.pop(0)
            await page.evaluate("window.reloadDevicePanels()")
            await expect(page.locator("#nodeSelect")).to_have_value(second["device"])
            await expect(send).to_be_disabled()
            await expect(key).to_have_value("")

    async def test_unavailable_admin_never_suggests_raising_autonomy(self):
        async with self.manual_admin(width=390) as (page, _):
            await page.click("#manageOpen")
            card = page.locator('[data-route="nodes#deviceAdmin"]')
            await expect(card).to_contain_text("Systemadministrator · aktiv")
            for stopped, remote, hint in ((False, False, "Browserbindung"),
                                           (False, True, "lokalen B1"),
                                           (True, False, "Notstopp aktiv"),
                                           (False, False, "Browserbindung")):
                await page.evaluate("""opts => {
                    management.update({memory:{project:settingsProject},deviceAdmin:null,...opts});
                    document.querySelector('[data-route="nodes#deviceAdmin"]').click();
                }""", dict(stopped=stopped, remote=remote))
                await expect(card).to_contain_text(hint)
                await expect(card).not_to_contain_text("Privat")
                await expect(page.locator("#manageInfo")).to_contain_text(hint)
                if stopped:
                    await expect(page.locator("#manageNext")).to_have_text("System und Dienste prüfen")
                else:
                    await expect(page.locator("#manageNext")).to_be_hidden()
            await page.evaluate("() => refresh()")
            await expect(card).to_have_attribute("aria-disabled", "false")

    async def test_account_menu_admin_and_logout(self):
        async with self.manual_admin() as (page, _):
            toggle = page.locator("#accountToggle")
            panel = page.locator("#accountPanel")
            await expect(toggle).to_have_accessible_name("Benutzerkonto · Administrator")
            await toggle.click()
            await expect(page.locator("#accountName")).to_have_text("B1-Anmeldecode")
            await expect(page.locator("#accountAccess")).to_have_text("Systemadministrator")
            await expect(page.locator("#accountLevel")).to_have_text("0")
            clock = page.locator("#accountTime")
            await expect(clock).to_have_text(re.compile(r"^\d\d:\d\d:\d\d$"))
            await expect(clock).not_to_have_text(await clock.inner_text())
            await page.keyboard.press("Escape")
            await expect(toggle).to_be_focused()
            await expect(toggle).to_have_attribute("aria-expanded", "false")
            await expect(panel).to_be_hidden()
            await toggle.click()
            await page.click("#manageOpen")
            await expect(panel).to_be_hidden()
            await page.click("#manageClose")
            await toggle.click()
            async with page.expect_response(lambda r: r.url.endswith("/api/logout") and r.ok):
                await page.click("#accountLogout")
            await expect(page.locator("#gate")).to_be_visible()
            await expect(toggle).to_be_hidden()
            await expect(panel).to_be_hidden()

    async def test_account_mobile_personal_pin_then_lock(self):
        async with self.manual_admin(pin=True, width=390) as (page, _):
            await page.click("#deskClose")
            await page.click("#accountToggle")
            await expect(page.locator("#accountName")).to_have_text("Test")
            await expect(page.locator("#accountAccess")).to_have_text("Administrator · Stufe 4")
            await expect(page.locator("#accountTime")).to_have_text(re.compile(r"^00:1[45]:\d\d$"))
            for width in (320, 376, 390, 600, 768, 1024):
                await page.set_viewport_size({"width": width, "height": 640})
                # Exercise the longest indicators without opening a microphone or camera.
                self.assertEqual(await page.locator("#voiceOpen").evaluate("""voice => {
                  const {hidden, textContent} = voice;
                  const clipped = [];
                  try {
                    for (const label of ["Stimmen", "Stimmen · Bildauswertung", "Stimmen · Dauerbetrieb"]) {
                      voice.hidden = false;
                      voice.textContent = label;
                      for (const id of ["accountPanel","topline","voiceOpen","allStop","accountToggle"]) {
                        const el = document.getElementById(id), r = el.getBoundingClientRect();
                        if (!r.width || r.left < 0 || r.right > innerWidth + 1 ||
                            el.scrollWidth > el.clientWidth + 1) clipped.push([label,id]);
                      }
                    }
                    return clipped;
                  } finally {
                    voice.hidden = hidden;
                    voice.textContent = textContent;
                  }
                }"""), [], width)
            await page.click("#accountLock")
            await expect(page.locator("#accountToggle")).to_have_accessible_name("Benutzerkonto · Benutzer")
            await expect(page.locator("#main")).to_be_visible()
            await page.click("#accountToggle")
            await expect(page.locator("#accountName")).to_have_text("Browserzugang")
            await expect(page.locator("#accountTimeRow")).to_be_hidden()
            await expect(page.locator("#accountLock")).to_be_hidden()
            await expect(page.locator("#accountLogout")).to_be_visible()

    async def test_new_dialog_explains_personal_admin_end(self):
        async with self.manual_admin(pin=True, width=390) as (page, _):
            await page.click("#deskClose")
            await page.click("#history")
            button = page.locator("#reset")
            await expect(button).to_contain_text("Adminzugang endet")
            self.assertTrue(await button.evaluate(
                "e => e.getBoundingClientRect().right <= innerWidth && e.scrollWidth <= e.clientWidth + 1"))
            await button.click()
            await expect(page.locator("#alerts")).to_contain_text("Verwaltung → Adminzugang")
            await expect(page.locator("#alerts")).to_be_visible()
            await expect(button).to_have_text("+ Neues Gespräch")
            await expect(page.locator("#accountName")).to_have_text("Browserzugang")
            await expect(page.locator("#accountTime")).to_be_empty()
            await page.click("#manageOpen")
            await expect(page.locator("#manageAdminLock")).to_be_hidden()

    async def test_new_dialog_keeps_direct_admin_in_the_same_project(self):
        async with self.manual_admin() as (page, _):
            await page.click("#history")
            await expect(page.locator("#reset")).to_have_text("+ Neues Gespräch")
            async with page.expect_response(lambda r: r.url.endswith("/api/reset") and r.status == 200):
                await page.click("#reset")
            await page.evaluate("refresh()")
            await expect(page.locator("#alerts")).not_to_contain_text("Adminzugang beendet")
            await page.click("#manageOpen")
            await expect(page.locator("#manageAdminLock")).to_be_visible()

    async def test_table_template_with_admin_code_at_zero(self):
        await self.check_table_template(pin=False)

    async def test_table_template_with_admin_pin_at_zero(self):
        await self.check_table_template(pin=True)

    async def prepare_table(self, page):
        desk = self.front.desk
        desk.shelf.enable(self.p)
        name = "Probe.xlsx"
        sha = desk.files._commit(self.p, name, b"Test", None)
        desk.shelf.add(self.p, name, "synthetic", sha, [
            ("Blatt Daten · Zeile 1", "B1=10"), ("Blatt Daten · Zeile 2", "B2=15"),
        ])
        await self.visit_admin_section(page, "controlCenter")
        await page.click("#workLearn summary")
        await page.select_option("#demoFile", name)
        await page.fill("#demoSheet", "Daten")
        await page.click("#demoStart")
        await page.click('#demoCells button:has-text("B1")')
        await page.click('#demoCells button:has-text("B2")')
        await page.fill("#demoResult", "25")

    async def test_table_lock_while_comparison_returns(self):
        await self.check_table_lock("show")

    async def test_table_lock_while_simulation_returns(self):
        await self.check_table_lock("dry")

    async def test_table_lock_with_failed_background_refresh(self):
        await self.check_table_lock("show", fail_reload=True)

    async def test_table_lock_after_switching_from_ordinary_access(self):
        await self.check_table_lock("show", switch=True)

    async def check_table_lock(self, verb, *, fail_reload=False, switch=False):
        desk = self.front.desk
        async with self.manual_admin(level=2 if switch else 0) as (page, code):
            if switch:
                await ordinary_browser(page)
            await self.prepare_table(page)
            if switch:
                await page.click("#manageOpen")
                await page.fill("#manageSearch", "Geräte als Admin")
                await page.click('[data-route="nodes#deviceAdmin"]')
                await page.click("#systemUnlock > summary")
                await page.fill("#systemCode", code)
                await page.press("#systemCode", "Enter")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                await expect(page.locator("#desk")).not_to_have_attribute("aria-busy", "true")
                await self.visit_admin_section(page, "controlCenter")
                await expect(page.locator("#demoActive")).to_be_visible()
            await page.click("#workSetup > summary")
            await page.fill("#wTitle", "Unabhängiger Entwurf")
            await page.fill("#wCriteria", "Farbe")
            await page.fill("#wSteps", "Farbe prüfen")
            ready = asyncio.get_running_loop().create_future()
            resume, refreshed = asyncio.Event(), asyncio.Event()

            async def delay(route):
                request = route.request
                if request.method == "POST" and request.post_data_json.get("verb") == verb:
                    response = await route.fetch()
                    ready.set_result(response)
                    await asyncio.wait_for(resume.wait(), timeout=12)
                    await route.fulfill(response=response)
                elif request.method == "GET" and ready.done():
                    if fail_reload:
                        await route.fulfill(status=503, json={})
                    else:
                        await route.continue_()
                    refreshed.set()
                else:
                    await route.continue_()

            await page.route("**/api/desk", delay)
            try:
                await page.click("#demoShow" if verb == "show" else "#wDry")
                response = await asyncio.wait_for(ready, timeout=8)
                self.assertEqual(response.status, 200)
                result = await response.json()
                if verb == "show":
                    self.assertEqual(result["steps"], ["Summe B1:B2"])
                else:
                    self.assertIn("Farbe prüfen", result["text"])
                await page.click("#manageOpen")
                await page.click("#manageAdminLock")
                await page.wait_for_function("() => !deviceAccess.active()")
                await expect(page.locator("#demoActive")).to_be_hidden()
                await expect(page.locator("#demoCells")).to_be_empty()
            finally:
                resume.set()
            await asyncio.wait_for(refreshed.wait(), timeout=8)
            await expect(page.locator("#desk")).not_to_have_attribute("aria-busy", "true")
            note = page.locator('#deskMessage[role="alert"]')
            await expect(note).to_contain_text("Lernfreigabe")
            if fail_reload:
                await expect(note).to_contain_text("Aktualisierung fehlgeschlagen")
            await expect(page.locator("#demoSteps")).to_be_empty()
            await expect(page.locator("#demoResult")).to_have_value("")
            await expect(page.locator("#demoStart")).to_be_enabled()
            self.assertFalse(any("demo55" in s for s in self.front.sessions.values()))
            await expect(page.locator("#wTitle")).to_have_value("Unabhängiger Entwurf")
            await expect(page.locator("#wPreview")).to_be_empty()
            self.assertFalse(desk.board.state(self.p)["lessons"])
            self.assertFalse(desk.board.state(self.p)["orders"])

    async def check_table_template(self, *, pin):
        desk = self.front.desk
        async with self.manual_admin(pin=pin, width=390 if pin else 1280) as (page, code):
            if pin:
                await page.click("#deskClose")
                await expect(page.locator("#desk")).to_be_hidden()
            await self.prepare_table(page)
            await page.click("#demoShow")
            await expect(page.locator("#demoSteps")).to_contain_text("Summe B1:B2")
            await page.fill("#demoName", "Kontrollsumme")
            await page.click("#demoSave")
            await expect(page.locator("#preview")).to_contain_text("Zahlenreihe")
            self.assertFalse(desk.board.state(self.p)["lessons"])
            await page.fill("#extraCode", code)
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#demoSaved")).to_contain_text("Kontrollsumme")
            await expect(page.locator("#extraCode")).to_have_value("")
            await expect(page.locator("#demoActive")).to_be_hidden()
            await page.click("#boardReload")
            await expect(page.locator("#desk")).not_to_have_attribute("aria-busy", "true")
            await expect(page.locator("#demoSaved")).to_contain_text("Kontrollsumme")
            await expect(page.locator("#wCreate")).to_be_disabled()
            state = desk.board.state(self.p)
            self.assertEqual(len(state["lessons"]), 1)
            self.assertFalse(state["orders"])

    async def test_admin_model_and_simulations_at_zero(self):
        await self.check_admin_previews(pin=False)

    async def test_pin_model_and_simulations_at_zero(self):
        await self.check_admin_previews(pin=True)

    async def check_admin_previews(self, *, pin):
        import json

        desk = self.front.desk
        desk.automation = desk.partner.enabled = True
        async with self.manual_admin(pin=pin, width=390 if pin else 1280) as (page, _):
            if pin:
                await page.click("#deskClose")
                await expect(page.locator("#desk")).to_be_hidden()
            source = Path(desk.files.root) / self.p / "Basis.json"
            content = json.dumps(dict(parts=[dict(name="Lager", shape="box", size=[80, 60, 7])]))
            source.write_text(content)
            await self.visit_admin_section(page, "partner")
            await expect(page.locator("#studioFile")).to_have_value("Basis.json")
            await expect(page.locator("#studioSizes")).to_contain_text("80 mm")
            await self.visit_admin_section(page, "apps")
            await page.select_option("#appPath", "Basis.json")
            await page.click("#openModel")
            await expect(page.locator("#studioSizes")).to_be_visible()
            await expect(page.locator("#studioSizes")).to_contain_text("80 mm")
            self.assertEqual(source.read_text(), content)

            before = desk.initiative.config(self.p)
            await self.visit_admin_section(page, "initiative")
            await page.check("#initAgenda")
            await expect(page.locator("#initSave")).to_be_disabled()
            await page.click("#initTest")
            await expect(page.locator("#initTestResult")).not_to_be_empty()
            self.assertEqual(desk.initiative.config(self.p), before)

            await self.visit_admin_section(page, "controlCenter")
            await page.click("#workSetup > summary")
            await page.fill("#wTitle", "Prüfbericht")
            await page.fill("#wCriteria", "Farbe")
            await expect(page.locator("#wSuggest")).to_be_disabled()
            await expect(page.locator("#wPlanHint")).to_be_visible()
            await page.fill("#wSteps", "Farbe prüfen")
            await expect(page.locator("#wDry")).to_be_enabled()
            await page.select_option("#wCap", "4")
            await expect(page.locator("#wInfo")).to_contain_text("Nur Simulation")
            await expect(page.locator("#wCreate")).to_be_disabled()
            await page.click("#wDry")
            await expect(page.locator("#wPreview")).to_contain_text("Farbe prüfen")
            self.assertFalse(desk.board.state(self.p)["orders"])
            await page.click("#manageOpen")
            await page.click("#manageAdminLock")
            await page.wait_for_function("() => !deviceAccess.active()")
            await expect(page.locator("#studio")).to_be_hidden()
            await expect(page.locator("#wPreview")).to_be_empty()
            await expect(page.locator("#initTestResult")).to_be_empty()
            await expect(page.locator("#wSteps")).to_have_value("Farbe prüfen")
            await expect(page.locator("#wDry")).to_be_disabled()
            await expect(page.locator("#initTest")).to_be_disabled()

    async def test_lock_with_3d_preview_open_or_loading(self):
        import json

        desk = self.front.desk
        desk.partner.enabled = True
        content = json.dumps(dict(parts=[dict(name="Lager", shape="box", size=[80, 60, 7])]))
        async with self.manual_admin() as (page, _):
            source = Path(desk.files.root) / self.p / "Basis.json"
            source.write_text(content)
            other = source.with_name("Variante.json")
            other.write_text(content.replace("[80,", "[90,"))
            await self.visit_admin_section(page, "partner")
            await expect(page.locator("#studioSizes")).to_contain_text("80 mm")
            arrived, release, done = asyncio.Event(), asyncio.Event(), asyncio.Event()

            async def delay(route):
                request = route.request
                if request.method == "POST" and request.post_data_json.get("verb") == "previewModel":
                    response = await route.fetch()
                    arrived.set()
                    try:
                        await asyncio.wait_for(release.wait(), timeout=12)
                        await route.fulfill(response=response)
                    finally:
                        done.set()
                else:
                    await route.continue_()

            await page.route("**/api/desk", delay)
            await page.select_option("#studioFile", "Variante.json")
            try:
                await asyncio.wait_for(arrived.wait(), timeout=8)
                await expect(page.locator("#studio")).to_be_visible()
                await page.click("#manageOpen")
                await page.click("#manageAdminLock")
                await page.wait_for_function("() => !deviceAccess.active()")
            finally:
                release.set()
            await asyncio.wait_for(done.wait(), timeout=5)
            await expect(page.locator("#studio")).to_be_hidden()
            await expect(page.locator("#studioFile")).to_be_empty()
            await expect(page.locator("#studioSizes")).to_be_empty()
            self.assertEqual(source.read_text(), content)

    async def test_admin_assistance_marks_automation_separately(self):
        desk = self.front.desk
        desk.automation = desk.partner.enabled = desk.world.enabled = True
        desk.shelf.enable(self.p)
        desk.shelf.add(self.p, "Test.txt", "local", "stand-1", [("1", "Beispiel")])
        station = dict(name="Links", room="Proberaum", shared=False, active=True, talk=False)
        with patch("app.assistance.rooms.choices", return_value=([station], [])):
            async with self.manual_admin(pin=True, level=3) as (page, _):
                await page.click("#assistNav")
                panel = page.locator("#assistance")
                await panel.get_by_text("Datenblätter und Änderungen", exact=True).click()
                await panel.get_by_text("Raumausgabe", exact=True).click()
                await expect(panel.get_by_role("combobox", name="Projektdatei", exact=True)).to_be_enabled()
                await expect(panel.get_by_text("Gemeinsam genutzt", exact=True)).to_be_enabled()
                await expect(panel.get_by_text("Stand 30 Tage beobachten", exact=True)).to_be_disabled()
                await expect(panel.get_by_text("Hinweis senden", exact=True)).to_be_disabled()
                await expect(panel).to_contain_text("Dokumentbeobachtung braucht")
                await expect(panel).to_contain_text("Raumhinweise brauchen")

    async def test_admin_lock_releases_pinned_file_but_keeps_typed_copy(self):
        async with self.manual_admin() as (page, _):
            await page.click("#work")
            await page.click('button[data-panel="tools"]')
            await page.select_option("#toolPath", "Farbe.txt")
            await page.click("#runTool")
            await expect(page.locator("#editor")).to_have_value("Späte Antwort")
            await page.click("#pinText")
            pins = page.locator("#pinLayer > .labPane")
            await expect(pins).to_have_count(1)
            await expect(pins.first).to_contain_text("Späte Antwort")
            await page.click("#work")
            await page.click('button[data-panel="tools"]')
            await page.fill("#editor", "Eigene Arbeitskopie")
            await page.click("#pinText")
            await expect(pins).to_have_count(2)
            await page.click("#manageOpen")
            await page.click("#manageAdminLock")
            await page.wait_for_function("()=>!deviceAccess.active()")
            self.assertNotIn("Späte Antwort", await page.text_content("#pinLayer"))
            self.assertIn("Eigene Arbeitskopie", await page.text_content("#pinLayer"))
            self.assertEqual(await pins.count(), 1)

    async def test_personal_admin_lock_releases_workshop_pane(self):
        self.front.desk.partner.enabled = True
        async with self.manual_admin(pin=True) as (page, _):
            await page.click("#partnerNav")
            await page.click('[data-tab="labMemory"]')
            await page.fill("#labFact", "Notiz zur Planung")
            await page.click("#labPin")
            pins = page.locator("#pinLayer > .labPane")
            await expect(pins).to_have_count(1)
            await page.evaluate("deviceAccess.lock()")
            self.assertEqual(await pins.count(), 0)

    async def open_office(self, page):
        await self.visit_admin_section(page, "apps")
        await page.click("details:has(#officeBody) > summary")
        await page.fill("#officeTitle", "Eigener Titel")
        await page.fill("#officeBody", "Eigener Text")

    async def test_policy_change_while_teaching_keeps_separate_inputs(self):
        desk = self.front.desk
        async with self.manual_admin(level=2, change="office") as (page, _):
            await ordinary_browser(page)
            await self.prepare_table(page)
            await page.click("#workSetup > summary")
            await page.fill("#wTitle", "Eigener Auftrag")
            await self.open_office(page)
            await self.visit_admin_section(page, "controlCenter")
            await expect(page.locator("#demoActive")).to_be_visible()
            desk.set_policy(self.p, 2, dict(desk.policy.view(self.p)["tools"], office=1))
            await page.evaluate("refresh()")
            await expect(page.locator("#deskMessage")).to_contain_text("Lernfreigabe")
            await expect(page.locator("#demoCells")).to_be_empty()
            await expect(page.locator("#wTitle")).to_have_value("Eigener Auftrag")
            await self.visit_admin_section(page, "apps")
            await expect(page.locator("#officeBody")).to_have_value("Eigener Text")
            await expect(page.locator("#officeTitle")).to_have_value("Eigener Titel")
            self.assertFalse(desk.board.state(self.p)["orders"])

    async def test_policy_change_keeps_own_office_text_after_pin(self):
        desk = self.front.desk
        async with self.manual_admin(pin=True, level=2, change="office") as (page, _):
            await self.open_office(page)
            await page.fill("#productName", "Beispiel")
            await page.check("#officeAdd")
            await page.select_option("#appPath", "Farbe.txt")
            desk.set_policy(self.p, 2, dict(desk.policy.view(self.p)["tools"], office=1))
            await page.evaluate("refresh()")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#officeTitle")).to_have_value("Eigener Titel")
            await expect(page.locator("#officeBody")).to_have_value("Eigener Text")
            await expect(page.locator("#officeAdd")).not_to_be_checked()
            await expect(page.locator("#productName")).to_have_value("")
            self.assertFalse(await page.evaluate("deviceAccess.active()"))

    async def transfer_desktop(self, page):
        from app import visioncheck

        async def desktop(job):
            return dict(image=visioncheck.tile((10,20,30)), texts=dict(editor=job["editor"], notes="Notiz"))

        await self.open_office(page)
        await page.fill("#officeBody", "")
        await page.click("#desktopPanel > summary")
        await page.select_option("#appPath", "Farbe.txt")
        with patch("app.flows.worker", side_effect=desktop):
            await page.click("#startDesktop")
            await page.wait_for_selector("#desktopImage:not([hidden])")
        await page.click("#editorToDoc")
        await expect(page.locator("#officeBody")).to_have_value("Späte Antwort")

    def change_office(self, level):
        desk = self.front.desk
        desk.set_policy(self.p, level, dict(desk.policy.view(self.p)["tools"], office=1))

    async def test_policy_change_drops_transferred_office_text(self):
        async with self.manual_admin(level=2, change="office") as (page, _):
            await self.transfer_desktop(page)
            await page.press("#officeBody", "End")
            await page.press("#officeBody", "x")
            await expect(page.locator("#officeBody")).to_have_value("Späte Antwortx")
            self.change_office(2)
            await page.evaluate("refresh()")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#officeTitle")).to_have_value("Eigener Titel")
            await expect(page.locator("#officeBody")).to_have_value("")
            await expect(page.locator("#desktopImage")).to_be_hidden()

    async def test_reload_checks_origin_before_adopting_new_permissions(self):
        async with self.manual_admin(level=4, change="office") as (page, _):
            await ordinary_browser(page)
            await self.transfer_desktop(page)
            await page.press("#officeBody", "Control+a")
            await page.press("#officeBody", "Backspace")
            await page.press("#officeBody", "Control+z")
            await expect(page.locator("#officeBody")).to_have_value("Späte Antwort")

            async def change(route):
                self.assertEqual(route.request.method, "GET")
                self.change_office(4)
                await route.fallback()

            await page.route("**/api/desk", change, times=1)
            await page.click("#deskReload")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#officeTitle")).to_have_value("Eigener Titel")
            await expect(page.locator("#officeBody")).to_have_value("")
            await expect(page.locator("#desktopImage")).to_be_hidden()

    async def test_recheck_resets_undo_history_but_restores_local_revision(self):
        desk = self.front.desk
        async with self.manual_admin(level=4, change="office") as (page, _):
            await ordinary_browser(page)
            await self.transfer_desktop(page)
            await page.press("#officeBody", "Control+a")
            await page.press("#officeBody", "Backspace")
            await expect(page.locator("#officeBody")).to_have_value("")
            await self.visit_admin_section(page, "controlCenter")
            await page.click("#workSetup > summary")
            await page.fill("#wTitle", "Lokaler Auftrag")
            proposal = AsyncMock(return_value=[dict(question="Schritt")])
            with patch.object(desk.plan, "decompose", proposal):
                await page.click("#wSuggest")
                await expect(page.locator("#wSteps")).to_have_value("Schritt")
            await page.press("#wSteps", "Control+a")
            await page.press("#wSteps", "Backspace")
            await page.fill("#wSteps", "Eigene Fassung")
            await page.press("#wSteps", "Control+a")
            await page.keyboard.type("Ersatz")
            await page.keyboard.press("Control+z")
            await expect(page.locator("#wSteps")).to_have_value("Eigene Fassung")
            self.change_office(4)
            await page.evaluate("refresh()")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#wSteps")).to_have_value("Eigene Fassung")
            await self.visit_admin_section(page, "apps")
            await page.press("#officeBody", "Control+z")
            await expect(page.locator("#officeBody")).to_have_value("")
            self.assertFalse(desk.board.state(self.p)["orders"])

    async def test_change_dismisses_template_preview_with_loaded_document(self):
        async with self.manual_admin(level=4, change="office") as (page, _):
            await ordinary_browser(page)
            await self.prepare_table(page)
            await self.transfer_desktop(page)
            await page.fill("#officeTitle", "")
            await self.visit_admin_section(page, "controlCenter")
            await page.click("#demoShow")
            await expect(page.locator("#demoSteps")).not_to_be_empty()
            await page.fill("#demoName", "Rechenprobe")
            await page.click("#demoSave")
            await expect(page.locator("#confirm")).to_be_visible()
            self.change_office(4)
            await page.evaluate("refresh()")
            await expect(page.locator("#confirm")).to_be_hidden()
            await expect(page.locator("#preview")).to_be_empty()
            await expect(page.locator("#demoCells")).to_be_empty()
            await expect(page.locator("#officeBody")).to_have_value("")
            await expect(page.locator("#deskMessage")).to_contain_text("Lernfreigabe")
            await expect(page.locator("#deskMessage")).to_be_visible()
            await expect(page.locator("#deskMessage")).not_to_contain_text("Entwurf bleibt")
            await expect(page.locator("#demoStart")).to_be_visible()
            self.assertFalse(self.front.desk.board.state(self.p)["lessons"])

    async def test_lock_with_loaded_office_reports_end_of_lesson(self):
        async with self.manual_admin(level=4) as (page, _):
            await self.prepare_table(page)
            await self.transfer_desktop(page)
            await self.visit_admin_section(page, "controlCenter")
            await page.click("#workSetup > summary")
            await page.fill("#wTitle", "Lokaler Auftrag")
            await page.evaluate("deviceAccess.lock()")
            await expect(page.locator("#deskMessage")).to_contain_text("Lernfreigabe")
            await expect(page.locator("#wTitle")).to_have_value("Lokaler Auftrag")
            await expect(page.locator("#demoCells")).to_be_empty()
            await expect(page.locator("#officeBody")).to_have_value("")

    async def test_pin_lock_keeps_lesson_notice_without_an_order(self):
        async with self.manual_admin(pin=True, level=4) as (page, _):
            await page.click("#deskClose")
            await self.prepare_table(page)
            await self.transfer_desktop(page)
            await self.visit_admin_section(page, "controlCenter")
            await page.evaluate("deviceAccess.lock()")
            await expect(page.locator("#deskMessage")).to_contain_text("Lernfreigabe")
            await expect(page.locator("#deskMessage")).to_be_visible()
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#demoStart")).to_be_visible()
            await expect(page.locator("#wTitle")).to_have_value("")
            await expect(page.locator("#officeTitle")).to_have_value("Eigener Titel")
            await expect(page.locator("#officeBody")).to_have_value("")
            await expect(page.locator("#demoCells")).to_be_empty()

    async def test_policy_change_removes_imports_but_keeps_typed_criteria(self):
        desk = self.front.desk
        async with self.manual_admin(level=4, change="office") as (page, _):
            await ordinary_browser(page)
            desk.board.draft(self.p, "Übernommener Auftrag")
            await self.visit_admin_section(page, "controlCenter")
            await page.click("#useDraft")
            await expect(page.locator("#wTitle")).to_have_value("Übernommener Auftrag")
            await page.fill("#wCriteria", "Farbe")
            proposal = AsyncMock(return_value=[dict(question="Schritt")])
            with patch.object(desk.plan, "decompose", proposal):
                await page.click("#wSuggest")
                await expect(page.locator("#wSteps")).to_have_value("Schritt")
            self.change_office(4)
            await page.evaluate("refresh()")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#wTitle")).to_have_value("")
            await expect(page.locator("#wSteps")).to_have_value("")
            await expect(page.locator("#wCriteria")).to_have_value("Farbe")
            self.assertFalse(desk.board.state(self.p)["orders"])

    async def test_metrics_show_stop_reason_and_clear_office_draft(self):
        async with self.manual_admin(level=2) as (page, _):
            await ordinary_browser(page)
            await self.open_office(page)
            await page.evaluate("window.goWorkspace('power')")
            await page.click("#aiPanel summary")
            reason = page.locator("#aiRetestReason")
            await expect(reason).to_contain_text("Aufträge auf 2")
            with patch.object(self.front.desk.policy, "stopped", True):
                await page.click("#refreshLoad")
                await expect(reason).to_contain_text("Notstopp")
                await expect(reason).to_be_visible()
                for selector in ("#aiRetest", "#applyCaps", "#aiSave"):
                    await expect(page.locator(selector)).to_be_disabled()
                await expect(page.locator("#officeTitle")).to_have_value("")
                await expect(page.locator("#officeBody")).to_have_value("")
            await page.click("#refreshLoad")
            await expect(reason).to_contain_text("Aufträge auf 2")
            await expect(reason).to_be_visible()

    async def test_local_stop_also_clears_unsubmitted_forms(self):
        async with self.manual_admin(level=4, change="stop") as (page, _):
            await ordinary_browser(page)
            await self.open_office(page)
            await self.visit_admin_section(page, "controlCenter")
            await page.click("#workSetup > summary")
            await page.fill("#wTitle", "Lokaler Auftrag")
            await page.click("#allStop")
            await expect(page.locator("#allStop")).to_contain_text("Stopp aktiv")
            await expect(page.locator("#initMode")).to_contain_text("Notstopp")
            await expect(page.locator("#wTitle")).to_have_value("")
            await expect(page.locator("#officeTitle")).to_have_value("")
            await expect(page.locator("#officeBody")).to_have_value("")

    async def test_emergency_clears_own_office_text(self):
        desk = self.front.desk
        async with self.manual_admin(level=2, change="stop") as (page, _):
            await self.open_office(page)
            desk.initiative.emergency(self.p)
            await page.evaluate("refresh()")
            await expect(page.locator("#allStop")).to_contain_text("Stopp aktiv")
            await expect(page.locator("#desk")).to_be_hidden()
            await expect(page.locator("#officeTitle")).to_have_value("")
            await expect(page.locator("#officeBody")).to_have_value("")

    async def test_private_mode_clears_own_office_text(self):
        await self.check_office_scope(True)

    async def test_new_project_clears_own_office_text(self):
        await self.check_office_scope(False)

    async def check_office_scope(self, private):
        async with self.manual_admin(level=2) as (page, _):
            await ordinary_browser(page)
            await self.open_office(page)
            # Simulate another tab changing this synthetic session.
            for session in self.front.sessions.values():
                if session.get("deviceBrowser"):
                    session.update(private=private, project=self.p if private else "Zweites")
            await page.evaluate("refresh()")
            await expect(page.locator("#desk")).to_be_hidden()
            await expect(page.locator("#officeTitle")).to_have_value("")
            await expect(page.locator("#officeBody")).to_have_value("")

    async def test_transferred_desktop_text_is_cleared_on_lock(self):
        from app import visioncheck

        async def desktop(job):
            return dict(image=visioncheck.tile((10,20,30)), texts=dict(editor=job["editor"], notes="Notiz"))

        with patch("app.flows.worker", side_effect=desktop):
            async with self.manual_admin(pin=True) as (page, _):
                await page.click('[data-panel="apps"]')
                for selector in ("details:has(#officeBody)", "#desktopPanel"):
                    if not await page.locator(selector).evaluate("d=>d.open"):
                        await page.click(selector+" > summary")
                await page.fill("#officeTitle", "Eigener Titel")
                await page.select_option("#appPath", "Farbe.txt")
                await page.click("#startDesktop")
                await page.wait_for_selector("#desktopImage:not([hidden])")
                await page.click("#editorToDoc")
                await expect(page.locator("#officeBody")).to_have_value("Späte Antwort")
                await page.click("#deskOverview")
                await expect(page.locator("#desk")).not_to_have_attribute("aria-busy", "true")
                self.assertEqual(await page.input_value("#officeTitle"), "Eigener Titel")

                # Lock clears imports immediately. The local draft may return only
                # after the ordinary project view has been checked again.
                ready, release = asyncio.Event(), asyncio.Event()

                async def hold_reload(route):
                    self.assertEqual(route.request.method, "GET")
                    response = await route.fetch()
                    self.assertTrue(response.ok)
                    ready.set()
                    await release.wait()
                    await route.fulfill(response=response)

                await page.route("**/api/desk", hold_reload, times=1)
                try:
                    await page.evaluate("deviceAccess.lock()")
                    await asyncio.wait_for(ready.wait(), 5)
                    self.assertFalse(await page.evaluate("deviceAccess.active()"))
                    self.assertEqual(await page.input_value("#officeBody"), "")
                    self.assertEqual(await page.input_value("#officeTitle"), "")
                finally:
                    release.set()
                await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
                self.assertEqual(await page.input_value("#officeTitle"), "Eigener Titel")
                self.assertEqual(await page.input_value("#officeBody"), "")
                self.assertFalse(await page.evaluate("deviceAccess.active()"))

    async def forget_before_response(self, new_access):
        async with self.manual_admin() as (page, code):
            await page.click("#prefs")
            await page.click("#knowledge")
            await page.wait_for_function('()=>$("scope").value==="Allgemein"&&!$("results").hasAttribute("aria-busy")')
            await page.click('#mindcontents summary:has-text("Angabe hinzufügen")')
            await page.fill("#fact", "Holzgriff aus Eiche")
            await page.click("#factform button")
            await page.click('#confirm button[value="yes"]')
            item = page.locator("#results section").filter(has_text="Holzgriff aus Eiche")
            await item.wait_for()
            await item.get_by_text("Vergessen", exact=True).click()
            await page.wait_for_selector("#confirm[open]")
            ready, release = asyncio.Event(), asyncio.Event()

            async def delay(route):
                response = await route.fetch()
                self.assertTrue(response.ok)
                ready.set()
                await release.wait()
                await route.fulfill(response=response)

            await page.route("**/api/knowledge", delay, times=1)
            await page.evaluate("""()=>{
                const d=$("confirm"), handler=d.onclose;
                d.onclose=()=>{window.deletingFact=handler()};
            }""")
            try:
                await page.click('#confirm button[value="yes"]')
                await asyncio.wait_for(ready.wait(), 5)
                await page.evaluate("refresh()")
                self.assertFalse(await page.evaluate("deviceAccess.active()"))
                if new_access:
                    await page.evaluate("""async code=>{
                        const req={action:"system",project:settingsProject,code};
                        deviceAccess.accept((await (await api("personal",req)).json()).deviceAdmin);
                        $("alerts").textContent="Neue Anmeldung";
                    }""", code)
            finally:
                release.set()
            await page.evaluate("()=>window.deletingFact")
            self.assertEqual(await page.evaluate("deviceAccess.active()"), new_access)
            if new_access:
                self.assertEqual(await page.text_content("#alerts"), "Neue Anmeldung")
            else:
                self.assertEqual(await item.count(), 0)
                self.assertIn("bestätigt", await page.text_content("#alerts"))

    async def test_fact_deletion_with_early_status(self):
        await self.forget_before_response(False)

    async def test_fact_deletion_does_not_close_new_access(self):
        await self.forget_before_response(True)

    async def test_saved_personal_note_does_not_restore_admin_view_at_zero(self):
        desk = self.front.desk
        desk.partner.enabled = True
        people = [dict(person="a" * 32, name="Testperson")]
        with patch.object(desk.partner, "people", return_value=people):
            async with self.manual_admin(pin=True) as (page, pin):
                await page.click("#partnerNav")
                await page.click('[data-tab="labMemory"]')
                await page.select_option("#labPerson", "a" * 32)
                await expect(page.locator("#labRemember")).to_be_enabled()
                for field, value in (("Topic", "Testfarbe"), ("Fact", "Blau"), ("Source", "Muster")):
                    await page.fill("#lab" + field, value)
                await page.click("#labRemember")
                await page.fill("#extraCode", pin)
                await page.click('#confirm button[value="yes"]')
                await page.wait_for_function("()=>!deviceAccess.active()")
                await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
                self.assertEqual(await page.input_value("#labPerson"), "")
                self.assertEqual(await page.input_value("#labFact"), "")
                self.assertNotIn("Blau", await page.text_content("#labNotes"))
                self.assertEqual(desk.db.execute(
                    "SELECT count(*) FROM partner_notes WHERE project=?", (self.p,)).fetchone()[0], 1)

    async def test_admin_pin_confirm_and_revoke_system_learning_from_mobile(self):
        async with self.manual_admin(pin=True, width=390) as (page, pin):
            await page.click("#manageOpen")
            await page.fill("#manageSearch", "")
            await page.click('[data-route="@learning"]')
            await expect(page.locator("#learnAuth")).to_contain_text("Eigene Admin-PIN")
            for label in ("ausschalten", "starten"):
                await page.fill("#learnCode", pin)
                await page.click("#learnSystem")
                await page.click('#consent button[value="yes"]')
                await expect(page.locator("#learnSystem")).to_contain_text(label)
                await expect(page.locator("#learnCode")).to_have_value("")
            await page.click("#manageOpen")
            await page.click("#manageAdminLock")
            await expect(page.locator("#learnSystem")).to_be_hidden()
            await expect(page.locator("#learnAuth")).not_to_contain_text("Admin-PIN")

    async def test_manual_admin_loss_keeps_new_text_only_and_drops_late_read(self):
        async with self.manual_admin() as (page, _):
            await page.click("#work")
            await page.click('button[data-panel="tools"]')
            await page.select_option("#toolPath", "Farbe.txt")
            await page.fill("#editor", "Selbst geschriebener Entwurf")
            ready, release = asyncio.Event(), asyncio.Event()

            async def delay_tool(route):
                if (route.request.method == "POST"
                        and route.request.post_data_json.get("action") == "tool"):
                    reply = await route.fetch()
                    self.assertTrue(reply.ok)
                    ready.set()
                    await release.wait()
                    await route.fulfill(response=reply)
                else:
                    await route.continue_()
            await page.route("**/api/desk", delay_tool)
            try:
                await page.click("#runTool")
                await asyncio.wait_for(ready.wait(), 8)
                await page.evaluate("deviceAccess.lock()")
            finally:
                release.set()
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#editor")).to_have_value("Selbst geschriebener Entwurf")
            await expect(page.locator("#consent")).not_to_be_visible()
            self.assertFalse(await page.evaluate("deviceAccess.active()"))

    async def test_pin_expiry_in_inventory_keeps_unrelated_unsaved_text(self):
        async with self.manual_admin(pin=True) as (page, _):
            await page.click('button[data-panel="tools"]')
            await page.fill("#editor", "Neuer Entwurf")
            await page.click("#invNav")
            await expect(page.locator("#invStatus")).to_be_visible()
            await page.evaluate("deviceAccess.lock()")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#editor")).to_have_value("Neuer Entwurf")
            await expect(page.locator("#invStatus")).not_to_be_visible()

    async def test_hidden_admin_editor_is_cleared_on_lock(self):
        async with self.manual_admin() as (page, _):
            await page.click("#work")
            await page.click('button[data-panel="tools"]')
            await page.select_option("#toolPath", "Farbe.txt")
            await page.click("#runTool")
            await expect(page.locator("#editor")).to_have_value("Späte Antwort")
            await page.click("#deskOverview")
            await expect(page.locator("#editor")).to_be_hidden()
            await page.evaluate("deviceAccess.lock()")
            await expect(page.locator("#editor")).to_have_value("")
            await expect(page.locator("#targetFile")).to_have_value("")

    async def test_admin_lock_cancels_visible_confirmation_without_committing(self):
        async with self.manual_admin(pin=True) as (page, pin):
            await page.click("#invNav")
            await page.click("#invNew")
            for key, value in {"Name": "Testteil", "Code": "R16", "Start": "8", "Place": "Regal A"}.items():
                await page.fill("#inv" + key, value)
            await page.click("#invSave")
            await expect(page.locator("#preview")).to_contain_text("Anfangsbestand 8")
            await page.fill("#extraCode", pin)
            await page.evaluate("deviceAccess.lock()")
            await expect(page.locator("#confirm")).to_be_hidden()
            await expect(page.locator("#preview")).to_be_empty()
            await expect(page.locator("#extraCode")).to_have_value("")
            self.assertIsNone(self.front.desk.db.execute(
                "SELECT 1 FROM inventory_items WHERE project=?", (self.p,)).fetchone())

    async def test_admin_lock_cancels_voice_setup(self):
        await self.check_voice_lock(delayed=False)

    async def test_admin_lock_ignores_late_voice_setup(self):
        await self.check_voice_lock(delayed=True)

    async def check_voice_lock(self, *, delayed):
        async with self.manual_admin(pin=True) as (page, pin):
            await page.evaluate("""() => {
                window.micAttempts=0;
                navigator.mediaDevices.getUserMedia=async () => {
                    window.micAttempts++;
                    throw new Error("disabled in this test");
                };
            }""")
            await page.click("#manageOpen")
            await page.fill("#manageSearch", "")
            await page.click('[data-route="@rights"]')
            await page.wait_for_selector("#voicePanel:not([aria-busy]) #voiceEditTitle")
            # With exactly one existing user, @rights opens that profile first.
            await page.click("#voiceCancel")
            await page.click("#voiceEditTitle")
            await page.fill("#voiceName", "Neues Testprofil")
            await page.check("#voiceConsent")
            await page.fill("#voiceCode", pin)
            ready, release = asyncio.Event(), asyncio.Event()

            async def delay_start(route):
                if (route.request.method == "POST"
                        and route.request.post_data_json.get("action") == "begin"):
                    response = await route.fetch()
                    self.assertTrue(response.ok)
                    ready.set()
                    await release.wait()
                    await route.fulfill(response=response)
                else:
                    await route.continue_()
            if delayed:
                await page.route("**/api/speakers", delay_start)
            try:
                await page.click("#voiceBegin")
                if delayed:
                    await asyncio.wait_for(ready.wait(), 8)
                else:
                    await expect(page.locator("#voiceTraining")).to_be_visible()
                await page.evaluate("deviceAccess.lock()")
            finally:
                release.set()
            await page.wait_for_selector("#voicePanel:not([aria-busy])")
            await expect(page.locator("#voiceTraining")).to_be_hidden()
            await expect(page.locator("#voicePhrase")).to_be_empty()
            await expect(page.locator("#voiceCode")).to_have_value("")
            self.assertEqual(await page.evaluate("micAttempts"), 0)

    async def test_admin_lock_clears_remote_source_and_keeps_only_typed_office_draft(self):
        desk = self.front.desk
        with patch.object(desk, "repo", "synthetic/demo"), \
                patch.object(desk, "github", AsyncMock(return_value={"text": "Testinhalt der Quelle"})) as remote:
            async with self.manual_admin(pin=True) as (page, _):
                await page.click('button[data-panel="apps"]')
                await page.click("details:has(#officeBody) > summary")
                await page.fill("#officeBody", "Eigene Folie")
                await page.click("details:has(#newSource) > summary")
                await page.fill("#pullPath", "Test.txt")
                await page.click("#readRemote")
                await expect(page.locator("#newSource")).to_have_value("Testinhalt der Quelle")
                remote.assert_awaited_once()
                await page.click("#deskOverview")
                await page.evaluate("deviceAccess.lock()")
                await expect(page.locator("#newSource")).to_have_value("")
                await expect(page.locator("#pullPath")).to_have_value("")
                await expect(page.locator("#officeBody")).to_have_value("Eigene Folie")
                await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")

    async def test_manual_admin_lock_keeps_own_source_draft(self):
        async with self.manual_admin() as (page, _):
            await page.click("#work")
            await page.click('button[data-panel="apps"]')
            await page.click("details:has(#newSource) > summary")
            await page.fill("#newSource", "Selbst geschriebene Zeile")
            await page.evaluate("deviceAccess.lock()")
            await expect(page.locator("#deskMessage")).to_contain_text("Entwurf bleibt")
            await expect(page.locator("#newSource")).to_have_value("Selbst geschriebene Zeile")
            await expect(page.locator("#newSource")).to_be_visible()

    async def test_house_refresh_keeps_manual_and_automatic_status_separate(self):
        desk = self.front.desk
        desk.house.enabled = desk.automation = True
        async with self.manual_admin(pin=True) as (page, _):
            await page.click("#manageOpen")
            await page.fill("#manageSearch", "")
            await page.click('[data-route="nodes#house"]')
            title = page.locator("#houseCount")
            await expect(title).to_contain_text("Admin · manuell")
            await expect(title).to_contain_text("Automatik Stufe 0")
            before = await title.inner_text()
            with desk.db:
                desk.house.event(self.p, "Testmessung aktualisiert")
            await expect(page.locator("#haEvents")).to_contain_text("Testmessung aktualisiert", timeout=17000)
            await expect(title).to_have_text(before)
            await expect(page.locator("#haTest")).to_be_enabled()
            self.assertEqual(desk.house.auto(self.p), 0)
            await page.click("#manageOpen")
            await page.click("#manageAdminLock")
            await expect(page.locator("#haTest")).to_be_hidden()
            await expect(title).not_to_contain_text("Admin · manuell")

    async def test_house_disabling_learning_does_not_offer_automation_at_zero(self):
        desk = self.front.desk
        desk.house.enabled = True
        with desk.db:
            desk.house.put(self.p, "config", "learn", True)
        async with self.manual_admin(pin=True) as (page, pin):
            await page.click("#manageOpen")
            await page.fill("#manageSearch", "")
            await page.click('[data-route="nodes#house"]')
            await page.click("#haLearn > summary")
            await expect(page.locator("#haLearning")).to_be_enabled()
            await page.click("#haLearning")
            await page.fill("#extraCode", pin)
            await page.click('#confirm button[value="yes"]')
            await expect(page.locator("#haLearning")).to_have_text("Lernen einschalten")
            await expect(page.locator("#haLearning")).to_be_disabled()
            await expect(page.locator("#haPolicy")).to_contain_text("Stufe 2")
            self.assertIs(desk.house.items(self.p, "config")["learn"], False)

    async def test_personal_admin_does_not_need_a_second_setup_grant(self):
        await self.check_setup_switch("general")

    async def test_owner_setup_opens_selected_terminal_after_pin(self):
        await self.check_setup_switch("terminal")

    async def test_owner_setup_drops_changed_terminal_after_pin(self):
        await self.check_setup_switch("changed")

    async def test_owner_setup_keeps_automation_selection_after_pin(self):
        await self.check_setup_switch("auto")

    async def test_owner_setup_status_during_list_preserves_selection(self):
        await self.check_setup_switch("poll")

    async def test_explicit_lock_cancels_pending_setup_selection(self):
        await self.check_setup_switch("cancel")

    async def check_setup_switch(self, target):
        from app.world import stations
        from app.nodes import catalog

        terminal = target in ("terminal", "changed")
        ident = self.register(rights=["partner", "settings", "context"] if terminal else [])
        self.cap(4)
        if terminal:
            self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
            world = self.front.desk.world
            world.enabled = world.displays.enabled = True
            for name, room in (("tisch", "Werkstatt"), ("wand", "Flur")):
                stations.remember(world, catalog.digest(name), dict(
                    p=self.p, name=name, room=room, talk=False, camera=False, minutes=10,
                    epoch=world.epoch(self.p), profile="full"))
        person, = self.h.vault.profiles(self.p)
        pin = "62814075"
        confirm = await self.control("personalCode", id=ident, pin=pin, confirm=True, devices=True,
                                     revision=self.h.codes.offer(self.p, person)["revision"])
        self.assertEqual(confirm.status, 200)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 910 if terminal else 390, "height": 844},
                                              reduced_motion="reduce")
                page.set_default_timeout(8500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await ordinary_browser(page)
                await page.click("#manageOpen")
                await page.click('[data-route="nodes#deviceAdmin"]')
                await page.fill("#deviceAdminPin", pin)
                await page.press("#deviceAdminPin", "Enter")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                await expect(page.locator("#deviceAdminTitle")).to_have_text("Systemadministrator")
                self.assertTrue(await page.evaluate("deviceAccess.personal() && deviceAccess.system()"))
                observed = []
                if target in ("poll", "cancel"):
                    async def hold_list(route):
                        if (route.request.method == "POST"
                                and route.request.post_data_json.get("action") == "deviceRights"
                                and route.request.post_data_json.get("verb") == "list"):
                            reply = await route.fetch()
                            await page.evaluate("refresh()" if target == "poll" else "deviceAccess.lock()")
                            observed.append(await page.evaluate("deviceAccess.active()"))
                            await route.fulfill(response=reply)
                        else:
                            await route.continue_()
                    await page.route("**/api/desk", hold_list)
                if terminal:
                    await page.click("#work")
                    await page.click("#worldNav")
                    await page.click("#worldTerminals > summary")
                    await page.locator('#worldClients button:has-text("Konfigurieren")').first.click()
                    if target == "changed":
                        with world.db:
                            world.db.execute("""UPDATE world_stations SET settings_revision=settings_revision+1
                                WHERE project=? AND name='tisch'""", (self.p,))
                    await page.click("#worldStationDevices")
                    if target == "changed":
                        await expect(page.locator("#deskMessage")).to_contain_text("Terminal geändert")
                        await expect(page.locator("#worldStationRights")).to_be_hidden()
                        self.assertFalse(await page.is_visible("#deviceChoices"))
                        return
                    await expect(page.locator("#worldStationRights #deviceChoices")).to_be_visible()
                    await expect(page.locator("#worldStationRightsTitle")).to_contain_text("tisch")
                    await expect(page.locator("#accessPurposeLabel")).to_be_hidden()
                elif target in ("auto", "poll", "cancel"):
                    await page.click("#manageOpen")
                    await page.click('[data-route="!auto"]')
                    if target == "cancel":
                        await expect(page.locator("#deviceCode")).to_be_visible()
                        await expect(page.locator("#deviceChoices")).to_be_hidden()
                        self.assertEqual(observed, [False])
                        self.assertFalse(await page.evaluate("deviceAccess.active()"))
                        return
                    await expect(page.locator("#deviceChoices")).to_be_visible()
                    await expect(page.locator("#accessPurpose")).to_have_value("auto")
                    if target == "poll":
                        self.assertEqual(observed, [True])
                else:
                    await page.click("#deviceSetupTitle")
                await expect(page.locator("#deviceCode")).to_be_hidden()
                await expect(page.locator("#deviceList")).to_be_visible()
                await expect(page.locator("#deviceLock")).to_have_text("Adminzugang beenden")
                self.assertTrue(await page.evaluate("deviceAccess.active()"))
                await page.click("#deviceLock")
                if terminal:
                    await expect(page.locator("#worldStationRights")).to_be_hidden()
                else:
                    await expect(page.locator("#deviceCode")).to_be_visible()
                self.assertFalse(await page.is_visible("#deviceList"))
                self.assertFalse(await page.evaluate("deviceAccess.active()"))
            finally:
                await browser.close()

    async def open_manual(self, page):
        await page.click("#manageOpen")
        await page.fill("#manageSearch", "Gerät bedienen")
        await page.click('[data-route="!manual"]')

    async def choose_knowledge(self, page):
        if await page.locator("#groupSelect").is_visible():
            await page.locator("#groupSelect").select_option(label="Projektarbeit")
        else:
            await page.locator("#projectGroups button", has_text="Projektarbeit").click()
        await page.click('[data-panel="sources"]')
        await expect(page.locator("#desk")).to_have_attribute("data-section", "sources")

    async def test_device_list_failure_reaches_its_destination_only(self):
        desk = self.front.desk
        desk.discovery.enabled = desk.adapters.enabled = True
        desk.discovery.path = Path(self.temp.name) / "devices.json"
        async with self.manual_admin() as (page, _):
            arrived, release = asyncio.Event(), asyncio.Event()
            explanation = "Geräteliste konnte nicht geladen werden."

            async def fail(route):
                request = route.request
                if request.method == "POST" and request.post_data_json.get("action") == "deviceRights":
                    self.assertEqual(request.post_data_json["verb"], "list")
                    arrived.set()
                    await asyncio.wait_for(release.wait(), timeout=20)
                    await route.fulfill(status=503, json={"error": {"message": explanation}})
                else:
                    await route.continue_()

            await page.route("**/api/desk", fail)
            for start in ("closed", "open", "switch"):
                arrived.clear()
                release.clear()
                if start == "switch":
                    await page.click("#deskClose")
                await self.open_manual(page)
                await asyncio.wait_for(arrived.wait(), timeout=10)
                try:
                    if start == "switch":
                        await self.choose_knowledge(page)
                finally:
                    release.set()
                await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
                if start == "switch":
                    await expect(page.locator("#deskMessage")).not_to_contain_text(explanation)
                    await expect(page.locator('[data-panel="sources"]')).to_be_focused()
                else:
                    await expect(page.locator("#deskMessage")).to_contain_text(explanation)
                    await expect(page.locator("#deskMessage")).to_be_focused()
                    await expect(page.locator("#accessDevice")).to_be_hidden()

    async def test_slow_first_workspace_load_keeps_the_newer_selection(self):
        desk = self.front.desk
        desk.discovery.enabled = desk.adapters.enabled = True
        desk.discovery.path = Path(self.temp.name) / "devices.json"
        async with self.manual_admin(width=390) as (page, _):
            arrived, release = asyncio.Event(), asyncio.Event()
            lists = []

            async def delay(route):
                request = route.request
                if request.method == "GET" and not arrived.is_set():
                    response = await route.fetch()
                    arrived.set()
                    await asyncio.wait_for(release.wait(), timeout=20)
                    await route.fulfill(response=response)
                else:
                    if request.method == "POST" and request.post_data_json.get("action") == "deviceRights":
                        lists.append(request.post_data_json.get("verb"))
                    await route.continue_()

            await page.route("**/api/desk", delay)
            await self.open_manual(page)
            await asyncio.wait_for(arrived.wait(), timeout=10)
            try:
                await self.choose_knowledge(page)
            finally:
                release.set()
            await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
            await expect(page.locator("#desk")).to_have_attribute("data-section", "sources")
            await expect(page.locator('[data-panel="sources"]')).to_be_focused()
            self.assertEqual(lists, [])
            await self.open_manual(page)
            await expect(page.locator("#accessDevice")).to_be_focused()
            self.assertEqual(lists, ["list"])

    async def test_device_access_waits_for_slow_list_and_respects_new_focus(self):
        desk = self.front.desk
        desk.discovery.enabled = desk.adapters.enabled = True
        desk.discovery.path = Path(self.temp.name) / "devices.json"
        async with self.manual_admin(width=390) as (page, _):
            arrived, release = asyncio.Event(), asyncio.Event()

            async def delay(route):
                request = route.request
                if request.method == "POST" and request.post_data_json.get("action") == "deviceRights":
                    response = await route.fetch()
                    arrived.set()
                    await asyncio.wait_for(release.wait(), timeout=20)
                    await route.fulfill(response=response)
                else:
                    await route.continue_()

            await page.route("**/api/desk", delay)
            for interact in (False, True):
                arrived.clear()
                release.clear()
                await page.click("#manageOpen")
                await page.fill("#manageSearch", "Gerät bedienen")
                await page.press("#manageSearch", "Enter")
                try:
                    await asyncio.wait_for(arrived.wait(), timeout=8)
                    if interact:
                        await page.focus("#discoverySearch")
                        await page.keyboard.type("Tisch")
                    else:
                        # The generic unavailable hint would appear after four seconds.
                        await page.wait_for_timeout(4500)
                        await expect(page.locator("#manageHint")).to_have_count(0)
                finally:
                    release.set()
                await expect(page.locator("#accessDevice")).to_be_visible()
                await expect(page.locator("#desk")).not_to_have_attribute("aria-busy", "true")
                await expect(page.locator("#manageHint")).to_have_count(0)
                if interact:
                    await expect(page.locator("#discoverySearch")).to_be_focused()
                    await expect(page.locator("#discoverySearch")).to_have_value("Tisch")
                else:
                    await expect(page.locator("#accessDevice")).to_be_focused()

    async def test_admin_search_exact_titles_and_device_focus(self):
        desk = self.front.desk
        desk.discovery.enabled = desk.adapters.enabled = True
        desk.discovery.path = Path(self.temp.name) / "devices.json"
        async with self.manual_admin(pin=True, width=390) as (page, _):
            await page.click("#manageOpen")
            query = page.locator("#manageSearch")
            await query.fill("")
            cards = page.locator("#manageResults [data-route]")
            order = await cards.evaluate_all("els => els.map(e=>e.dataset.route)")
            first = page.locator("#manageResults [data-route]:not([hidden])").first
            for title, route in [
                ("Aufträge", "tasks"), ("Werkstatt", "partner"), ("Persönlicher Code", "!personal"),
                ("Persönliche Autonomie", "life"), ("  GERÄT   bedienen  ", "!manual")
            ]:
                await query.fill(title)
                await expect(first).to_have_attribute("data-route", route)
            await query.fill("")
            self.assertEqual(await cards.evaluate_all("els => els.map(e=>e.dataset.route)"), order)
            for title, purpose in [("Automatik erlauben", "auto"), ("Gerät bedienen", "manual")]:
                if not await page.is_visible("#management"):
                    await page.click("#manageOpen")
                await query.fill(title)
                await query.press("Enter")
                field = page.locator("#accessDevice")
                await expect(field).to_be_focused()
                self.assertTrue(await field.evaluate("""e=>{
                    const r=e.getBoundingClientRect();
                    return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                }"""))
                await expect(page.locator("#accessPurpose")).to_have_value(purpose)
                self.assertEqual(await page.is_visible("#accessDirectory"), purpose == "manual")
                self.assertEqual(await page.is_visible("#accessAutoHint"), purpose == "auto")
                self.assertEqual(await page.is_visible("#accessManualHint"), purpose == "manual")
                await expect(page.locator("#accessState")).to_contain_text("Kein Gerät")
                await expect(page.locator("#deviceAllow")).to_be_disabled()
            await page.click("#accessDirectory")
            await expect(page.locator("#discoverySearch")).to_be_focused()

    async def test_admin_directory_routes_and_draft_without_esp(self):
        import time

        from app.discovery.lan import key
        from app.nodes import rpc
        from app.nodes.catalog import digest
        from app.tuya import gateway

        desk = self.front.desk
        desk.discovery.enabled = desk.adapters.enabled = True
        desk.nodes.enabled = False
        desk.discovery.path = Path(self.temp.name) / "devices.json"
        plug = key("shelly", digest("shellyplugmg3-112233445566.local."))
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(kind="shelly", id=plug, via="mDNS", profiles=["Shelly"], visual="plugm")]))
        lamp = dict(via="wifi", id="synthetic001", ip="192.168.3.8", version="3.4", profile="observe")
        service = gateway.Gateway({})
        self.enterContext(patch.object(gateway, "announcements", lambda: {gateway.validate(lamp): lamp}))
        original = rpc.call

        async def local(name, op, **args):
            if name == "tuya":
                return await service.request(op, args)
            return await original(name, op, **args)

        self.enterContext(patch.object(rpc, "call", local))
        self.enterContext(patch.object(desk.tuya, "current", lambda: desk.tuya.seen))
        await desk.tuya.refresh()
        async with self.manual_admin(pin=True) as (page, _):
            await expect(page.locator("#projectLevelLabel")).to_have_text("Projektstufe 0")
            await expect(page.locator("#nodeLink")).to_have_text("ESP inaktiv")
            await expect(page.locator("#areaGuide")).to_contain_text("2 von 2 online")
            await expect(page.locator("#houseCount")).to_contain_text("Automatik Stufe 0")
            for name, prefix in (("Tuya", "ty"), ("Shelly", "sh")):
                await page.fill("#discoverySearch", "anderer Filter")
                await page.select_option("#discoveryFilter", "offline")
                await page.click("#manageOpen")
                await page.fill("#manageSearch", name)
                await page.press("#manageSearch", "Enter")
                await page.click(f"#{prefix}Directory")
                await expect(page.locator("#discoverySearch")).to_be_focused()
                await expect(page.locator("#discoveryFilter")).to_have_value("all")
                await expect(page.locator("#discoveryList .discoveryRow")).to_have_count(1)
                await expect(page.locator("#discoveryList")).to_contain_text(name)
            await page.click('#discoveryList button:has-text("Einrichten")')
            await page.fill("#discoveryName", "Tisch")
            await page.click("#tyDirectory")
            await expect(page.locator("#discoveryName")).to_be_focused()
            await expect(page.locator("#discoveryName")).to_have_value("Tisch")
            await expect(page.locator("#discoverySearch")).to_have_value("Shelly")
            self.assertFalse(desk.db.execute("SELECT COUNT(*) FROM discovery_labels").fetchone()[0])

    async def test_direct_device_admin_at_zero_shelly_no_permanent_grants(self):
        await self.check_shelly(system=False)

    async def test_direct_system_admin_shelly_without_voice_profile(self):
        await self.check_shelly(system=True)

    async def test_setup_wipes_draft_on_switch_after_saving_name(self):
        await self.check_shelly(system=True, leave=True)

    async def test_setup_stops_at_changed_shelly_selection_after_save(self):
        await self.check_shelly(system=True, replace=True)

    async def test_station_guide_reviews_inputs_without_arming(self):
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        async with self.manual_admin(level=4) as (page, _):
            for width in [360,1280]:
                await page.set_viewport_size({"width":width,"height":840})
                await page.click("#work")
                await page.click("#nodesNav")
                await page.click("#guideStart")
                await page.click('#guideLinks [data-path="station"]')
                await expect(page.locator("#voiceStations > summary")).to_be_focused()
                await expect(page.locator("#stationConsent")).not_to_be_checked()
                await expect(page.locator("#stationResume")).not_to_be_checked()
                await page.click("#stationGuideBack")
                await expect(page.locator("#voicePanel")).to_be_hidden()
                await expect(page.locator("#guideTitle")).to_be_focused()
                await page.click("#guideCancel")
                await page.click("#deskClose")
                await expect(page.locator("#desk")).to_be_hidden()

    async def test_admin_resumes_wled_setup_at_zero(self):
        await self.check_shelly(system=False, resume=True)

    async def test_setup_wipes_draft_when_opening_ir_hub(self):
        await self.check_shelly(system=True, switch="IR Mate")

    async def test_setup_wipes_draft_when_opening_zigbee_gateway(self):
        await self.check_shelly(system=True, switch="ZNP")

    async def check_shelly(self, *, system, leave=False, replace=False, resume=False, switch=None):
        import time
        from app.discovery.lan import key
        from app.nodes import rpc
        from app.nodes.catalog import digest

        desk, p = self.front.desk, self.p
        ident = None if system else self.register(rights=[])
        self.cap(0)
        policy = desk.policy.view(p)
        if resume:
            desk.wled.enabled = True
        desk.discovery.enabled = desk.adapters.enabled = desk.nodes.enabled = True
        desk.discovery.path = Path(self.temp.name) / "devices.json"
        dev = key("shelly", digest("shellyplugmg3-112233445566.local."))

        def announce(*extra):
            rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
                dict(kind="shelly", id=dev, via="mDNS", profiles=["Shelly"], visual="plugm"), *extra]))

        announce()
        calls, errors, external = [], [], []
        real = rpc.call

        async def mock(service, op, **args):
            if service != "shelly":
                return await real(service, op, **args)
            calls.append(op)
            self.assertEqual(op, "inspect")
            return dict(board=dict(model="S3PL-30110EU", gen=3, auth=False, fingerprint="f"*64),
                        values={"switch:0": dict(on=False, fault=False, watts=7.5, wh=1250)})

        self.enterContext(patch.object(rpc, "call", mock))
        pin = "62814075"
        if not system:
            person, = self.h.vault.profiles(p)
            changed = await self.control("personalCode", id=ident, pin=pin, confirm=True, devices=True,
                                         revision=self.h.codes.offer(p, person)["revision"])
            self.assertEqual(changed.status, 200)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                context = await browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
                page = await context.new_page()
                url = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("request", lambda r: external.append(True)
                        if r.url.startswith("http") and not r.url.startswith(url) else None)
                page.set_default_timeout(8500)
                await page.goto(url)
                await page.fill("#code", self.code)
                await page.click("#login button")
                if not system:
                    await ordinary_browser(page)
                await page.wait_for_selector("#allStop")
                await page.click("#manageOpen")
                await page.fill("#manageSearch", "Gerät einrichten")
                route = page.locator('[data-route="nodes#deviceSetup"]')
                await expect(route).to_have_attribute("aria-disabled", "false")
                await route.click()
                if not system:
                    await expect(page.locator("#deviceAdminPin")).to_be_focused()
                    if resume:
                        await page.get_by_role("button", name="WLED-Leuchte", exact=True).click()
                        await expect(page.locator("#deviceAdminPin")).to_be_focused()
                    self.assertFalse(await page.is_visible("#shOn"))
                    await page.fill("#deviceAdminPin", pin)
                    await page.press("#deviceAdminPin", "Enter")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                if resume:
                    await expect(page.locator("#wledKey")).to_be_focused(timeout=2200)
                    self.assertEqual(desk.policy.view(p), policy)
                    self.assertFalse(calls or errors or external)
                    return
                self.assertEqual(await page.input_value("#deviceAdminPin"), "")
                self.assertTrue(await page.evaluate("()=>deviceAdmin.scrollWidth<=deviceAdmin.clientWidth+1"))
                self.assertFalse(await page.evaluate("""p=>[location.href,document.body.innerText,
                    JSON.stringify(localStorage),JSON.stringify(sessionStorage)].some(x=>x.includes(p))""", pin))
                if system:
                    await expect(page.locator("#deviceAdminTitle")).to_have_text("Systemadministrator")
                    self.assertFalse(await page.is_visible("#deviceAdminPin"))
                else:
                    await page.click("#deviceAdminList")
                await expect(page.locator("#discoverySearch")).to_be_focused()
                await expect(page.locator("#guidePosition")).to_contain_text("1 von 3")
                announce()
                await page.click('#discoveryList button:has-text("Einrichten")')
                await expect(page.locator("#guidePosition")).to_contain_text("2 von 4")
                for width in (360, 1280, 390):
                    await page.set_viewport_size({"width":width,"height":844})
                    self.assertTrue(await page.locator("#setupGuide").evaluate("e=>e.scrollWidth<=e.clientWidth+2"))
                await page.press("#guideBack","Enter")
                await expect(page.locator("#guideTitle")).to_be_focused()
                self.assertFalse(calls)
                await page.click('#discoveryList button:has-text("Einrichten")')
                await page.fill("#discoveryName", "Tisch")
                await page.fill("#discoveryRoom", "Labor")
                await page.click("#discoverySave")
                await page.fill("#extraCode", self.code if system else pin)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#shPair")).to_be_visible()
                await expect(page.locator("#shDirectory")).to_be_hidden()
                await expect(page.locator("#nodeLink")).to_contain_text("ESP · MQTT")
                await expect(page.locator("#houseCount")).to_contain_text("Automatik Stufe 0")
                self.assertFalse(calls)
                await expect(page.locator("#guidePosition")).to_contain_text("3 von 4")
                await page.fill("#shPassword", "synthetic")
                if switch:
                    announce(dict(kind="esp", id=key("esp", "000102030405"), via="mDNS · " + switch))
                    await page.evaluate("window.reloadDevicePanels()")
                    hub = switch == "IR Mate"
                    label = ("IR-Hub" if hub else "JARVIS-Gateway") + " einrichten"
                    await page.get_by_role("button", name=label, exact=True).click()
                    await expect(page.locator("#nodeIRExample" if hub else "#nodeGateway")).to_be_focused()
                    self.assertFalse(await page.input_value("#shPassword"))
                    await expect(page.locator("#setupGuide")).to_have_attribute("data-path", "ir" if hub else "gateway")
                    await expect(page.locator("#guideTitle")).not_to_contain_text("Tisch")
                    await page.press("#guideCancel", "Enter")
                    await expect(page.locator("#setupGuide")).to_be_hidden()
                    self.assertEqual(desk.policy.view(p), policy)
                    self.assertFalse(calls or errors or external)
                    return
                if replace:
                    # Another client removes this device and saves a different one.
                    second = key("shelly", digest("shellyplugmg3-112233445599.local."))
                    with desk.db:
                        desk.db.execute("DELETE FROM discovery_labels WHERE project=? AND device=?", (p, dev))
                        desk.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                                        (p, second, "shelly", "mDNS", "Leiste", "Labor"))
                    rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
                        dict(kind="shelly", id=second, via="mDNS", profiles=["Shelly"], visual="plugm")]))
                    await expect(page.locator("#shDevice")).to_have_value(second, timeout=13000)
                    await expect(page.locator("#setupGuide")).to_be_hidden()
                    await expect(page.locator("#guideReceipt")).to_contain_text("erneut auswählen")
                    self.assertFalse(await page.input_value("#shPassword"))
                    self.assertFalse(calls or errors or external)
                    return
                if leave:
                    await page.click('#discoveryList button:has-text("Bearbeiten")')
                    await expect(page.locator("#setupGuide")).to_be_hidden()
                    self.assertFalse(await page.input_value("#shPassword"))
                    await expect(page.locator("#discoveryName")).to_have_value("Tisch")
                    self.assertFalse(calls or errors or external)
                    return
                if system:
                    await page.press("#guideCancel", "Enter")
                    await expect(page.locator("#guideReceipt")).to_contain_text("Zuordnung bleibt")
                    self.assertFalse(calls)
                else:
                    await page.fill("#shPassword", "")
                self.assertFalse(await page.input_value("#shPassword"))
                await page.press("#shPair", "Enter")
                await expect(page.locator("#preview")).to_contain_text("Kein Schaltbefehl")
                await page.fill("#extraCode", self.code if system else pin)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#shInfo")).to_contain_text("S3PL-30110EU")
                await expect(page.locator("#shOn")).to_be_visible()
                await expect(page.locator("#shOff")).to_be_visible()
                self.assertEqual(calls, ["inspect"])
                if not system:
                    await expect(page.locator("#guideTitle")).to_contain_text("Eingerichtet · Tisch")
                    await page.locator("#guideLinks").get_by_text("Bedienrechte").click()
                    await expect(page.locator("#accessDevice")).to_be_focused(timeout=3000)
                    await expect(page.locator("#accessDevice")).to_be_in_viewport()
                    await expect(page.locator("#accessDevice option:checked")).to_contain_text("Tisch")
                    await page.press("#guideCancel", "Enter")
                await expect(page.locator("#setupGuide")).to_be_hidden()
                self.assertEqual(calls, ["inspect"])
                await page.click("#shRead")
                await expect(page.locator("#shReading")).to_contain_text("1,25 kWh")
                self.assertEqual(calls, ["inspect", "inspect"])
                await page.click("#shOn")
                await expect(page.locator("#preview")).to_contain_text("Einschalten")
                await page.click('#confirm button[value="no"]')
                await expect(page.locator("#confirm")).to_be_hidden()
                self.assertEqual(calls, ["inspect", "inspect"])
                other = await context.new_page()
                other.set_default_timeout(8500)
                await other.goto(url)
                await other.wait_for_selector("#allStop")
                await other.click("#work")
                await other.click("#nodesNav")
                await expect(other.locator("#systemUnlock" if system else "#deviceAdminPin")).to_be_visible()
                self.assertFalse(await other.is_visible("#shOn"))
                await other.close()
                await page.click("#deviceAdminLock")
                await expect(page.locator("#systemUnlock" if system else "#deviceAdminPin")).to_be_visible()
                await expect(page.locator("#shOn")).to_be_hidden()
                self.assertTrue(all(not s.get("deviceAdmin") for s in self.front.sessions.values()))
                self.assertEqual(desk.rights.db.execute("SELECT COUNT(*) FROM device_permissions").fetchone()[0], 0)
                self.assertEqual(desk.policy.view(p), policy)
                self.assertFalse(errors or external)
            finally:
                await browser.close()

    async def test_set_device_code_from_device_panel_without_enabling_the_speech_tool(self):
        self.register(rights=[])
        self.cap(0)
        policy = self.front.desk.policy.view(self.p)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 320, "height": 640}, reduced_motion="reduce")
                page.set_default_timeout(8500)
                errors = []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await ordinary_browser(page)
                await page.click("#manageOpen")
                await page.click('[data-route="nodes#deviceAdmin"]')
                await page.click("#deviceAdminProfile")
                box = page.locator("#voicePeople .voicePin")
                await expect(box.locator("summary")).to_be_focused()
                await page.fill("#voiceCode", self.code)
                for i, part in enumerate(("0165", "4278", "0165", "4278")):
                    await box.locator("input").nth(i).fill(part)
                await box.locator("input").last.press("Enter")
                await page.click('#consent button[value="yes"]')
                await expect(page.locator("#voiceNotice")).to_contain_text("Persönlicher Code gespeichert")
                await page.click("#voiceClose")
                await expect(page.locator("#deviceAdminPin")).to_be_focused()
                await page.fill("#deviceAdminPin", "0165 4278")
                await page.click("#deviceAdminUnlock")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                self.assertEqual(await page.input_value("#deviceAdminPin"), "")
                await page.click("#deskOverview")
                await page.click("#manageOpen")
                for width in (320, 360, 390, 600, 1280):
                    await page.set_viewport_size(dict(width=width, height=800))
                    await page.wait_for_timeout(120)
                    visible = await page.evaluate("""() => {
                        const root=$("management").querySelector(".manageBar").getBoundingClientRect();
                        return ["manageAdminLock","manageStop","manageClose"].map(id=>{
                            const r=$(id).getBoundingClientRect();
                            const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
                            return r.width>0&&r.left>=root.left&&r.right<=root.right+1&&r.top>=root.top&&
                                r.bottom<=root.bottom+1&&$(id).contains(hit);
                        })
                    }""")
                    self.assertTrue(all(visible), width)
                await page.click("#manageAdminLock")
                await expect(page.locator("#manageAdminLock")).to_be_hidden()
                if await page.is_visible("#manageClose"):
                    await page.click("#manageClose")
                if not await page.is_visible("#nodesNav"):
                    await page.click("#work")
                await page.click("#nodesNav")
                await expect(page.locator("#deviceAdminPin")).to_be_visible()
                self.assertFalse(await page.is_visible("#deviceAdminLock"))
                await page.fill("#deviceAdminPin", "0165 4278")
                await page.click("#deviceAdminUnlock")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                await page.reload()
                await page.click("#work")
                await page.click("#nodesNav")
                await expect(page.locator("#deviceAdminPin")).to_be_visible()
                self.assertFalse(await page.is_visible("#deviceAdminLock"))
                self.assertFalse(errors or self.h.sources or self.up.requests)
                self.assertEqual(self.front.desk.policy.view(self.p), policy)
            finally:
                await browser.close()

    async def test_device_admin_robot_speaker_at_zero_without_recurring_actions(self):
        import test_valetudo as robot

        desk, p, sim = self.front.desk, self.p, robot.Sim()
        ident = self.register(rights=[])
        self.cap(0)
        policy = desk.policy.view(p)
        desk.vacuum.enabled, desk.vacuum.call = True, sim.call
        path = robot.v.COMMANDS["volume"]
        sim.feed.ingest(path + "/$settable", b"true", True)
        sim.feed.ingest(path, b"57")
        pin = "62814075"
        person, = self.h.vault.profiles(p)
        changed = await self.control("personalCode", id=ident, pin=pin, confirm=True, devices=True,
                                     revision=self.h.codes.offer(p, person)["revision"])
        self.assertEqual(changed.status, 200)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport=dict(width=390, height=844), reduced_motion="reduce")
                page.set_default_timeout(8000)
                url = str(self.site.make_url("/"))
                errors, external = [], []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("request", lambda r: external.append(True)
                        if r.url.startswith("http") and not r.url.startswith(url) else None)
                await page.goto(url)
                await page.fill("#code", self.code)
                await page.click("#login button")
                await ordinary_browser(page)
                await page.click("#manageOpen")
                await page.click('[data-route="nodes#deviceAdmin"]')
                await page.fill("#deviceAdminPin", pin)
                await page.press("#deviceAdminPin", "Enter")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                await page.fill("#vacId", robot.DEV)
                await page.select_option("#vacCap", "4")
                await page.click("#vacPair")
                await expect(page.locator("#preview")).to_contain_text("Roboter binden")
                await page.fill("#extraCode", self.code)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#vacVitals")).to_contain_text("90 %")
                await page.click("#vacAudio summary")
                await expect(page.locator("#vacVolume")).to_have_value("57")
                await expect(page.locator("#vacMute")).to_be_enabled()
                await expect(page.locator("#vacQuietSave")).to_be_disabled()
                await expect(page.locator("#vacRelay")).to_be_disabled()
                await expect(page.locator("#vacRelayHint")).to_contain_text("Stufe 2")
                self.assertTrue(await page.evaluate("() => vacAudio.scrollWidth <= vacAudio.clientWidth + 2"))
                await page.click("#vacMute")
                await expect(page.locator("#preview")).to_contain_text("57 % → 0 %")
                await page.keyboard.press("Escape")
                await expect(page.locator("#confirm")).to_be_hidden()
                self.assertFalse(sim.sent or errors or external or self.h.sources or self.up.requests)
                self.assertEqual(desk.policy.view(p), policy)
            finally:
                await browser.close()

    async def test_device_admin_tv_from_medialibrary_and_revoke_at_zero(self):
        await self.check_tv(system=False)

    async def test_direct_system_admin_tv_without_voice_profile(self):
        await self.check_tv(system=True)

    async def check_tv(self, *, system):
        from aiohttp import web
        from app.cinema import gateway

        ident = None if system else self.register(rights=[])
        self.cap(0)
        policy = self.front.desk.policy.view(self.p)
        pin = "62814075"
        if not system:
            person, = self.h.vault.profiles(self.p)
            changed = await self.control("personalCode", id=ident, pin=pin, confirm=True, devices=True,
                                         revision=self.h.codes.offer(self.p, person)["revision"])
            self.assertEqual(changed.status, 200)
        root = Path(self.temp.name)
        (root / "films").mkdir()
        (root / "films" / "Test.png").write_bytes(b"synthetic-photo")
        provider = dict(id="films", name="Testquelle", type="nas", project=self.p, voices=[])
        target = dict(id="testtv", name="Testschirm", room="Labor", type="samsung",
                      project=self.p, ip="192.168.10.77")
        service = gateway.Gateway(dict(sources=[provider], targets=[target], bind="192.168.10.5"),
                                  None, root, store=root / "pairs")
        tv = service.targets["testtv"]
        tv.start = AsyncMock()
        tv.status = AsyncMock(return_value=("playing", 0))
        tv.command = AsyncMock(return_value="Test")
        runner = web.AppRunner(service.app("web"))
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        media = self.front.desk.cinema
        media.enabled = True
        media.socket = str(root / "media.sock")
        await web.UnixSite(runner, media.socket).start()
        await media.open()
        self.addAsyncCleanup(media.shutdown)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport=dict(width=390, height=844), reduced_motion="reduce")
                page.set_default_timeout(6200)
                url = str(self.site.make_url("/"))
                errors, external = [], []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("request", lambda r: external.append(True)
                        if r.url.startswith("http") and not r.url.startswith(url) else None)
                await page.goto(url)
                await page.fill("#code", self.code)
                await page.click("#login button")
                if not system:
                    await ordinary_browser(page)
                await page.click("#manageOpen")
                await page.click('[data-route="nodes#deviceAdmin"]')
                if not system:
                    await page.fill("#deviceAdminPin", pin)
                    await page.press("#deviceAdminPin", "Enter")
                await expect(page.locator("#deviceAdminState")).to_contain_text("Aktiv bis")
                await expect(page.locator("#mediaConnect")).to_be_visible()
                label = "+ Gerät oder Quelle hinzufügen"
                await expect(page.locator("#mediaConnect")).to_have_text(label)
                with patch.dict(service.library.providers, {}, clear=True):
                    await page.click("#openCinema")
                    await expect(page.locator("#cinemaNotice")).to_contain_text(
                        "Bibliothek auswählen")
                    await expect(page.locator("#cinemaNotice")).to_be_visible()
                    await expect(page.locator("#cinemaSetup")).to_be_visible()
                    await expect(page.locator("#cinemaSetup")).to_have_text(label)
                    await expect(page.locator("#cinemaSetupHelp")).to_be_visible()
                    await page.click("#cinemaClose")
                await page.click("#openCinema")
                await expect(page.locator("#cinemaTarget option")).to_have_count(2)
                await page.select_option("#cinemaTarget", "testtv")
                await expect(page.locator("#cinemaTarget option:checked")).to_contain_text("Testschirm")
                await expect(page.locator("#cinemaAdminHint")).to_be_visible()
                self.assertFalse(await page.is_visible("#cinemaAccess"))
                await page.click("#cinemaSetup")
                await page.fill("#mwCode", self.code)
                await page.press("#mwCode", "Enter")
                await expect(page.locator('#mwBody [data-kind="testtv"]')).to_be_visible()
                self.assertEqual(await page.locator('#mwBody [data-kind="nas"],#mwBody [data-kind="plex"]').count(),
                                 2)
                await page.click('#mwBody [data-kind="testtv"]')
                await page.get_by_role("button", name="Verbindungsoptionen").click()
                await expect(page.locator("#mwBody [data-test-media]")).to_have_count(2)
                await page.click("#mwClose")
                tv.start.assert_not_awaited()
                tv.command.assert_not_awaited()
                await page.click(".cinemaTile")
                await page.click("#cinemaPlay")
                await expect(page.locator("#cinemaNow")).to_contain_text("Testschirm")
                tv.start.assert_awaited_once()
                self.assertEqual(len(media.active), 1)
                player, = media.active.values()
                self.assertIsNotNone(player.access.admin)
                await page.click("#cinemaClose")
                await page.click("#deviceAdminLock")
                await expect(page.locator("#systemUnlock" if system else "#deviceAdminPin")).to_be_visible()
                await asyncio.wait_for(asyncio.shield(player.task), timeout=6)
                self.assertFalse(media.active or service.sessions)
                self.assertFalse(errors or external)
                self.assertEqual(self.front.desk.policy.view(self.p), policy)
                self.assertFalse(self.front.desk.rights.db.execute("SELECT COUNT(*) FROM device_permissions").fetchone()[0])
            finally:
                await browser.close()

    async def test_only_admin_dependent_playback_stops_with_pending_player_event(self):
        self.cap(3)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(6500)
                errors = []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.wait_for_selector("#allStop")
                await page.route("**/api/cinema/watch/*", lambda route: route.fulfill(content_type="image/svg+xml",
                    body='<svg width="2" height="2" xmlns="http://www.w3.org/2000/svg"></svg>'))

                async def answer(route):
                    op = route.request.post_data_json["op"]
                    if op == "current":
                        return await route.fulfill(json={"players": [row], "revision": 0})
                    self.assertEqual(op, "event")
                    ready.set()
                    await release.wait()
                    await route.fulfill(json={"warning": "Empfang bestätigt"})
                    delivered.set()

                await page.route("**/api/cinema", answer)
                for dependent in (True, False):
                    ready, release, delivered = asyncio.Event(), asyncio.Event(), asyncio.Event()
                    row = dict(id="temporary" if dependent else "normal", state="playing", position=0,
                               target=dict(type="browser", name="Browser"), item=dict(title="Test", kind="photo"),
                               lane="test", owner=True, mode="original", adminRequired=dependent)
                    await page.evaluate("()=>cinemaUI.update({project:settingsProject,playing:true})")
                    await asyncio.wait_for(ready.wait(), timeout=6)
                    await expect(page.locator(".b1Player")).to_be_visible()
                    await page.evaluate("()=>cinemaUI.adminEnded()")
                    release.set()
                    await asyncio.wait_for(delivered.wait(), timeout=6)
                    await page.wait_for_function("""()=>{
                        const p=document.querySelector(".b1Player");
                        return !p.open||p.textContent.includes("Empfang bestätigt");
                    }""")
                    self.assertEqual(await page.is_visible(".b1Player"), not dependent)
                    await page.evaluate("()=>cinemaUI.reset()")
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_personal_code_setup_unlock_lock_and_revoke(self):
        await self.check_personal_code(system=False)

    async def test_personal_text_lock_does_not_replace_direct_system_login(self):
        await self.check_personal_code(system=True)

    async def check_personal_code(self, *, system):
        self.register(rights=["calendar"])
        before = self.front.desk.policy.view(self.p)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
                errors, sent = [], []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                if not system:
                    await ordinary_browser(page)
                await page.click("#voiceOpen")
                box = page.locator("#voicePeople .voicePin")
                await box.locator("summary").click()
                await page.fill("#voiceCode", self.code)
                fields = box.locator("input")
                self.assertEqual(await fields.count(), 4)
                self.assertTrue(await fields.evaluate_all("""inputs=>inputs.every(i=>
                    i.type==='password' && i.inputMode==='numeric' && i.autocomplete==='off' && !i.form)"""))
                for last in ("0000", "4278"):
                    for i, group in enumerate(("0165", "4278", "0165", last)):
                        await fields.nth(i).fill(group)
                    await fields.last.press("Enter")
                    self.assertTrue(await fields.evaluate_all("inputs=>inputs.every(i=>!i.value)"))
                    if last == "0000":
                        await page.wait_for_selector("#voiceNotice:has-text('zweimal')")
                        self.assertFalse(await page.is_visible("#consent"))
                await page.wait_for_selector('#consent button[value="no"]:focus')
                self.assertNotIn("0165", await page.inner_text("#consentText"))
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#voiceNotice:has-text('Persönlicher Code gespeichert')")
                self.assertEqual(await page.input_value("#voiceCode"), "")
                await page.click("#voiceClose")
                await page.click("#keys")
                await page.click("#personalOpen")
                entry = page.locator("#personalDigits input")
                await entry.first.wait_for()
                self.assertEqual(await entry.count(), 2)
                self.assertTrue(await entry.evaluate_all("""inputs=>inputs.every(i=>
                    i.type==='password' && i.inputMode==='numeric' && i.autocomplete==='off' && !i.form)"""))
                self.assertTrue(await page.evaluate("()=>personalPanel.scrollWidth<=personalPanel.clientWidth+1"))
                page.on("request", lambda r: sent.append(r.url.split("/")[-1])
                        if r.url.endswith(("/api/personal", "/api/chat")) else None)
                await entry.first.fill("0165")
                await page.keyboard.type("0000")
                await page.keyboard.press("Enter")
                await page.wait_for_selector("#personalNotice:has-text('nicht bestätigt')")
                self.assertEqual(sent, ["personal"])
                self.assertTrue(await entry.evaluate_all("inputs=>inputs.every(i=>!i.value)"))
                await entry.first.fill("0165")
                await page.keyboard.type("4278")
                await page.keyboard.press("Enter")
                await page.wait_for_selector("#personalOpen:has-text('aktiv')")
                self.assertTrue(await page.evaluate("()=>deviceAccess.active()"))
                self.assertEqual(await page.input_value("#question"), "")
                self.assertTrue(await entry.evaluate_all("inputs=>inputs.every(i=>!i.value)"))
                self.assertFalse(await page.evaluate("""()=>[location.href,document.body.innerText,
                    JSON.stringify(localStorage),JSON.stringify(sessionStorage)].some(x=>x.includes('01654278'))"""))
                await page.click("#personalOpen")
                await page.click("#personalLock")
                await page.wait_for_selector("#personalStatus:has-text('Gesperrt')")
                self.assertIs(await page.evaluate("()=>deviceAccess.active()"), system)
                self.assertIs(await page.evaluate("()=>deviceAccess.system()"), system)
                await page.click("#personalClose")
                self.assertNotIn("chat", sent)
                await page.click("#voiceOpen")
                await box.locator("summary").click()
                await page.fill("#voiceCode", self.code)
                await box.get_by_role("button", name="Code widerrufen").click()
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#voiceNotice:has-text('Persönlicher Code widerrufen')")
                self.assertEqual(self.front.desk.policy.view(self.p), before)
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_direct_voice_rights_require_review_and_preserve_project_limits(self):
        desk = self.front.desk
        desk.set_policy(self.p, 4, dict(speakers=4, files=2, calendar=2))
        before = desk.policy.view(self.p)
        ident = self.register(rights=["files", "calendar"])
        other = self.h.vault.enroll(self.p, fixture.profiles.details(
            dict(fixture.fields("family"), name="Zweitprofil", rights=["files"])), fixture.references(1))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#voiceOpen")
                box = page.locator("#voicePeople .voiceDirect")
                await box.locator("summary").press("Enter")
                self.assertEqual(await box.count(), 1)
                self.assertEqual(await box.locator("input:checked").count(), 0)
                save = box.get_by_role("button", name="Auswahl speichern")
                self.assertTrue(await save.is_disabled())
                await box.locator('[data-direct="files"]').press("Space")
                await save.click()
                await page.wait_for_selector("#voiceCode:focus")
                await page.fill("#voiceCode", self.code)
                await save.click()
                await page.wait_for_selector('#consent button[value="no"]:focus')
                self.assertIn(self.p, await page.inner_text("#consentText"))
                await page.keyboard.press("Escape")
                await page.wait_for_function('()=>!$("voicePanel").hasAttribute("aria-busy")')
                self.assertEqual(await page.input_value("#voiceCode"), "")
                await page.click("#voiceReload")
                await page.wait_for_selector("#voicePeople .voiceDirect:not([open])")
                await box.locator("summary").click()
                self.assertEqual(await box.locator("input:checked").count(), 0)
                await box.get_by_role("button", name="Alle auswählen").click()
                self.assertEqual(await box.locator("input:checked").count(), 2)
                await box.locator('[data-direct="calendar"]').uncheck()
                self.assertTrue(await page.evaluate("()=>voicePanel.scrollWidth<=voicePanel.clientWidth+1"))
                await page.fill("#voiceCode", self.code)
                await save.click()
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#voiceNotice:has-text('Direkte Sprachfreigaben gespeichert')")
                await page.reload()
                await page.wait_for_selector("#voiceOpen")
                self.assertTrue(await page.evaluate('p=>voiceUI.terminalRights(p,"labor","")', self.p))
                await page.select_option("#voiceTerminalPerson", other)
                direct = page.locator("#voiceTerminalDirect .voiceDirect")
                self.assertEqual(await direct.count(), 0)
                await page.select_option("#voiceTerminalPerson", ident)
                await direct.locator("summary").click()
                self.assertTrue(await direct.locator('[data-direct="files"]').is_checked())
                self.assertFalse(await direct.locator('[data-direct="calendar"]').is_checked())
                await direct.get_by_role("button", name="Auswahl leeren").click()
                await page.fill("#voiceCode", self.code)
                await direct.get_by_role("button", name="Alle widerrufen").click()
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#voiceNotice:has-text('Direkte Sprachfreigaben widerrufen')")
                await direct.locator("summary").click()
                self.assertEqual(await direct.locator("input:checked").count(), 0)
                self.assertEqual(desk.policy.view(self.p), before)
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_self_help_targets_the_actual_controls(self):
        self.register(rights=["partner", "settings", "context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        self.front.cache=(float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page=await browser.new_page(viewport={"width":390,"height":844}, reduced_motion="reduce")
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.set_default_timeout(7000)
                site=str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home","value":self.sid,"url":site}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");localStorage.setItem("b1.voice.speak","off");')
                await page.goto(site)
                await page.wait_for_function('()=>voiceUI.mode()==="verified"')

                async def say(n, text):
                    self.text=text
                    await page.evaluate("""async ([n,serial])=>{
                        await voiceUI.command(new Uint8Array(96000).fill(n),serial,"0","");
                    }""", [n,self.h.serial])

                async def visible(selector):
                    await page.wait_for_function("""selector=>{
                        const el=document.querySelector(selector);
                        if(!el||!el.classList.contains("setting-focus"))return false;
                        const rect=el.getBoundingClientRect();
                        return rect.height>0 && rect.top<innerHeight && rect.bottom>0;
                    }""",arg=selector)

                await page.click("#keys")
                await page.fill("#question","Zeig mir die Einstellungen für den Lernmodus auf dem Bildschirm")
                await page.click("#send")
                await visible("#dialogLearning[open] > summary")
                self.assertTrue(await page.is_visible("#learnStart"))
                await page.click("#deskClose")
                self.up.message = {"content": "Ein Teleskop sammelt Licht."}
                await say(9,"Was ist ein Teleskop")
                await page.get_by_text("JARVIS · Kurzchat", exact=True).last.wait_for()
                await say(10,"Zeig mir die Modellwahl")
                await visible("#aiDialog")
                await page.click("#deskClose")
                await say(11,"Zeig mir meine Berechtigungen")
                await visible("#voiceRights")
                self.assertTrue(await page.is_checked('[data-permission="settings"]'))
                await page.click("#voiceClose")
                await say(12,"Stelle die Sprachoptimierung auf Stufe 2")
                await visible(".speechLab[open] select")
                self.assertEqual(await page.input_value(".speechLab select"),"2")
                self.assertFalse(self.h.vault.db.execute("SELECT * FROM voice_optimization").fetchall())
                await page.click("#voiceClose")
                await say(13,"Zeig mir die Lautstärke")
                await visible("#characterVolume")
                await say(14,"Stelle die Lautstärke auf 75 Prozent")
                self.assertEqual(await page.input_value("#characterVolume"),"95")
                await say(15,next(iter(self.h.dialog.settings.values())).phrase)
                await page.wait_for_function('()=>$("characterVolume").value==="75"')
                self.assertTrue(await page.is_enabled("#characterSave"))
                await page.fill("#characterName", "Abendlicht")
                await say(16,"Stelle die Lautstärke auf 72 Prozent")
                await say(17,next(iter(self.h.dialog.settings.values())).phrase)
                await page.wait_for_selector("#characterConflict")
                self.assertEqual(await page.input_value("#characterName"), "Abendlicht")
                self.assertTrue(await page.is_disabled("#characterSave"))
                self.assertEqual(self.front.character.data["profiles"][0]["volume"], 72)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_verified_voice_labels_do_not_replace_or_repeat_the_answer(self):
        self.register(rights=["context"])
        await self.arm("browser")
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        examples = (
            ({}, "lokal"),
            ({"voiceRoute":"fast"}, "Kurzchat"),
            ({"voiceRoute":"fast", "analysisIdle":True}, "Kurzchat · Analyse ruht"),
            ({"voiceRoute":"deep"}, "Lokale Analyse"),
            ({"voiceRoute":"fallback"}, "Kurzchat · Analyse nicht verfügbar"),
            ({"voiceRoute":"web"}, "Web"),
            ({"voiceRoute":"blocked"}, "Quellenfreigabe"),
        )
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(10000)
                url = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home", "value":self.sid, "url":url}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");localStorage.setItem("b1.voice.speak","off");')
                await page.goto(url)
                await page.wait_for_function('()=>voiceUI.mode()==="verified"')
                async def reply(route):
                    await route.fulfill(json=dict(meta, answer=text))
                await page.route("**/api/voice-command", reply)
                for width in (1260, 360):
                    await page.set_viewport_size({"width":width, "height":920})
                    for index, (meta, label) in enumerate(examples):
                        text = f"Antwort {width} {index}"
                        await page.evaluate('s=>voiceUI.command(new Uint8Array(96000).fill(1),s,"0","")', self.h.serial)
                        row = page.locator("#feed article").last
                        self.assertEqual(await row.locator("small").text_content(), "JARVIS · " + label)
                        self.assertEqual(await row.locator("p").text_content(), text)
                        self.assertTrue(await row.evaluate("el=>el.scrollWidth <= el.clientWidth+1"))
            finally:
                await browser.close()

    async def test_keyboard_reaches_composer_on_small_screens(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844},
                                              has_touch=True, reduced_motion="reduce")
                page.set_default_timeout(5000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.tap("#keys")
                await page.wait_for_selector("#composer")
                sent = []
                page.on("request", lambda r: sent.append(r.url) if
                        r.method == "POST" and r.url.endswith("/api/chat") else None)
                for i, (width, height) in enumerate(((390, 844), (844, 390), (780, 844),
                                                       (781, 844), (1360, 865), (390, 844))):
                    with self.subTest(width=width, height=height, turn=i):
                        await page.set_viewport_size(dict(width=width, height=height))
                        if i == 1:
                            await page.locator("#feed").evaluate("""feed => {
                                for (let n=0; n<30; n++) {
                                    const row = document.createElement('article');
                                    row.textContent = 'Synthetischer Verlauf ' + n;
                                    feed.appendChild(row);
                                }
                            }""")
                        await page.wait_for_function("""() => ['question','mode','send'].every(id => {
                            const el = document.getElementById(id);
                            const r = el.getBoundingClientRect();
                            const hit = document.elementFromPoint(r.x+r.width/2, r.y+r.height/2);
                            return r.top >= 0 && r.bottom <= innerHeight && el.contains(hit);
                        })""", timeout=2500)
                        if i:
                            self.assertTrue(await page.locator("#feed").evaluate(
                                "el => el.scrollHeight > el.clientHeight"))
                        activate = page.tap if i % 2 == 0 else page.click
                        await activate("#question")
                        await page.fill("#question", f"Hallo Welt {i}")
                        async with page.expect_response(
                                lambda r: r.url.endswith("/api/chat") and r.request.method == "POST") as response:
                            await activate("#send")
                        self.assertEqual((await response.value).status, 200)
                        await page.wait_for_selector("#send:enabled")
                        self.assertEqual(len(sent), i+1)
            finally:
                await browser.close()

    async def worker(self, op, body):
        # A silent MediaStream must not trigger all four microphones every 160 ms.
        if op == "voices":
            return {"voices": [{"id":"de_DE-thorsten-medium","count":1},
                               {"id":"de_DE-thorsten_emotional-medium","count":8}]}
        if op == "room-wake" and not any(body[32:]):
            return {"awake": False}
        return await super().worker(op, body)

    async def asyncSetUp(self):
        env = os.environ.copy()
        await super().asyncSetUp()
        os.environ.update(env)
        self.bypass_signal()
        self.h.stations.device = "local-test"
        self.h.stations.binding = "a" * 64

    async def test_code_free_trust_then_resume_without_an_owner_code(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"],
            )
            try:
                page = await browser.new_page()
                page.set_default_timeout(8000)
                await page.goto(str(self.site.make_url("/")))
                self.assertIn("LAN-Proxy", await page.inner_text("#lanLogin"))
                self.assertTrue(await page.is_visible("#code"))
                await page.click("#connectBrowser")
                await page.wait_for_selector('#connectInfo:has-text("./b1 trust")')
                self.assertTrue(await page.is_visible("#lanLogin"))
                label, _ = self.front.browsers.pending()[0]
                self.assertIn(label, await page.text_content("#connectInfo"))
                self.assertFalse(await page.is_visible("#main"))
                self.front.browsers.approve(label)
                await page.wait_for_selector("#main")
                self.assertNotIn("b1browser", await page.evaluate("document.cookie"))
                await page.context.clear_cookies(name="b1home")
                await page.reload()
                await page.wait_for_selector("#main")
                self.assertEqual(await page.input_value("#code"), "")
                await page.evaluate("()=>document.getElementById('logout').click()")
                await page.wait_for_selector("#gate")
                await page.reload()
                await page.wait_for_selector("#gate")
                self.assertFalse(any(c["name"] == "b1browser" for c in await page.context.cookies()))
            finally:
                await browser.close()

    async def test_remembered_verification_waits_for_explicit_microphone_start(self):
        self.register(rights=["context", "research"])
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False, search=False))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width":390, "height":844})
                page.set_default_timeout(10000)
                await page.add_init_script("""
                    localStorage.setItem("b1.voice.wake","on");
                    window.tracks=[];
                    navigator.mediaDevices.getUserMedia=async()=>{
                        const audio=new AudioContext(), dest=audio.createMediaStreamDestination();
                        window.tracks.push(dest.stream.getAudioTracks()[0]);return dest.stream;
                    };
                """)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#voiceOpen")
                await page.click("#voicePeople button:has-text('Bearbeiten')")
                self.assertTrue(await page.is_visible("#voiceUpdateWarning"))
                await page.click("#voiceCancel")
                await page.check('[data-input="device"]')
                await page.click("#voiceRemember")
                await page.wait_for_selector("#voiceNotice:has-text('ausschließlich')")
                await page.uncheck('[data-input="device"]')
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceRemember")
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#voiceState:has-text('Browserwahl auf B1 gespeichert')")
                await page.click("#voiceClose")
                for _ in range(2):
                    await page.wait_for_function('()=>audioReady&&voiceUI.mode()==="verified"')
                    self.assertTrue(await page.evaluate('()=>!stream&&!$("wake").checked&&!window.tracks.length'))
                    self.assertIsNone(self.h.owner)
                    await page.reload()
                await page.wait_for_function('()=>audioReady&&voiceUI.mode()==="verified"')
                await page.click("#mic")
                await page.wait_for_function("()=>stream&&voiceSerial&&recording")
                self.assertEqual(await page.evaluate("()=>window.tracks.length"), 1)
                await page.click("#voiceOpen")
                await page.click("#voiceStop")
                await page.wait_for_selector("#voiceState:has-text('gesperrt')")
                self.assertTrue(await page.evaluate("()=>window.tracks.every(t=>t.readyState==='ended')"))
                await page.reload()
                await page.wait_for_function('()=>voiceUI.mode()==="locked"')
                self.assertFalse(self.h.owner or self.h.wakes)
            finally:
                await browser.close()

    async def test_audio_extra_limit_preserves_routes_and_excludes_primary(self):
        self.front.cache=(float("inf"),dict(voice=True,fast=True,quality=False,hermes=False))
        self.register()
        await self.arm("browser")
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page=await browser.new_page()
                page.set_default_timeout(8000)
                site=str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home","value":self.sid,"url":site}])
                await page.add_init_script("""
                    localStorage.setItem("b1.voice.wake","off");
                    HTMLMediaElement.prototype.setSinkId=async()=>{};
                    navigator.mediaDevices.enumerateDevices=async()=>[
                        ...Array.from({length:5},(_,i)=>({kind:"audioinput",deviceId:"m"+i})),
                        ...(sessionStorage.noOutput?[]:[{kind:"audiooutput",deviceId:"room"}])];
                    navigator.mediaDevices.getUserMedia=async()=>{
                        sessionStorage.called="yes";throw new Error("Blockiert");
                    };
                """)
                async def show():
                    await page.wait_for_function('()=>active && voiceUI.mode()==="verified" && $("input").options.length===6')
                    await page.click("#prefs")
                    await page.click("#moreInputs summary")
                selected="""()=>Array.from($("additionalMics").querySelectorAll('input:checked'),i=>
                    [i.value,i.closest("div").querySelector("select").value])"""
                await page.goto(site)
                await show()
                await page.select_option("#input","m0")
                self.assertTrue(await page.is_disabled('#additionalMics input[value="m0"]'))
                for i in (1,2,3):
                    await page.check(f'#additionalMics input[value="m{i}"]')
                await page.select_option('#additionalMics select[data-mic="m1"]',"room")
                await page.click('#additionalMics input[value="m4"]')
                self.assertIn("drei",await page.inner_text("#micLimit"))
                self.assertTrue(await page.is_hidden('#additionalMics select[data-mic="m4"]'))
                await page.select_option('#additionalMics select[data-mic="m2"]',"room")
                saved=[["m1","room"],["m2","room"],["m3",""]]
                self.assertEqual(await page.evaluate(selected),saved)
                await page.evaluate("()=>{sessionStorage.noOutput='yes';}")
                await page.reload()
                await show()
                self.assertEqual(await page.evaluate(selected),saved)
                self.assertTrue(await page.is_visible('#additionalMics select[data-mic="m2"]'))
                await page.select_option("#input","m1")
                self.assertEqual(await page.evaluate(selected),saved[1:])
                self.assertTrue(await page.is_disabled('#additionalMics input[value="m1"]'))
                await page.check('#additionalMics input[value="m4"]')
                await page.evaluate("()=>{delete sessionStorage.noOutput;}")
                await page.reload()
                await show()
                self.assertEqual(await page.evaluate(selected),saved[1:]+[["m4",""]])
                self.assertIsNone(await page.evaluate("sessionStorage.getItem('called')"))
            finally:
                await browser.close()

    async def test_audio_off_across_tabs_and_storage_errors(self):
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                context = await browser.new_context()
                site = str(self.site.make_url("/"))
                await context.add_cookies([{"name":"b1home", "value":self.sid, "url":site}])
                a,b = await context.new_page(), await context.new_page()
                for page in (a,b):
                    page.set_default_timeout(6500)
                    await page.goto(site)
                    await page.wait_for_function("()=>active")
                await a.evaluate("""()=>{
                    for(const id of ["speak","voiceBrief"]){
                        $(id).checked=true;
                        $(id).dispatchEvent(new Event("change"));
                    }
                }""")
                await b.wait_for_function('()=>$("speak").checked&&$("voiceBrief").checked')
                await b.evaluate("""()=>{
                    window.calls=0;
                    window.savedApi=api;
                    api=(...args)=>{
                        if(args[0]==="audio/tts")calls++;
                        return savedApi(...args);
                    };
                    playback=new Promise(r=>window.finishQueue=r);
                    say("Probe");
                }""")
                await a.evaluate('()=>{$("speak").click();$("voiceBrief").click()}')
                await b.wait_for_function('()=>!$("speak").checked&&!$("voiceBrief").checked')
                await b.evaluate('()=>{say("Unterdrückt");finishQueue();return playback}')
                self.assertEqual(await b.evaluate("()=>calls"),0)
                self.assertFalse(await b.is_checked("#wake"))
                await a.evaluate("""()=>{
                    $("speak").click();
                    const write=Storage.prototype.setItem;
                    Storage.prototype.setItem=function(key,value){
                        if(value.length>2)throw new DOMException("Quota","QuotaExceededError");
                        return write.call(this,key,value);
                    };
                    $("speak").click();
                }""")
                await a.reload()
                await a.wait_for_function("()=>active")
                self.assertFalse(await a.is_checked("#speak"))
                await a.evaluate("""()=>{
                    $("speak").click();
                    Storage.prototype.setItem=()=>{throw new DOMException("Denied","SecurityError")};
                    $("speak").click();
                }""")
                self.assertFalse(await a.locator("#voiceStorageWarning").evaluate("el=>el.hidden"))
                self.assertFalse(await a.evaluate('()=>voiceSetting("speak")'))
            finally:
                await browser.close()

    async def test_character_audio_switches_on_first_click(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page=await browser.new_page()
                page.set_default_timeout(6500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",self.code)
                await page.click("#login button")
                await page.click("#prefs")
                await page.click("#characterPanel > summary")
                await page.click("#moreVoice")
                await page.evaluate("""()=>{
                    const normal=api;
                    window.plays=[];
                    api=(op,data,...rest)=>{
                        if(op==="character"&&data.action.startsWith("preview")){
                            plays.push(data.action);
                            return new Response(new Blob());
                        }
                        return normal(op,data,...rest);
                    };
                    window.Audio=class{
                        constructor(url){this.src=url}
                        async play(){plays.push("play")}
                        pause(){plays.push("pause")}
                    };
                }""")
                for target in ("Preview","PreviewCue","Preview"):
                    await page.click("#character"+target)
                    await page.wait_for_selector("#character"+target+":has-text('stoppen')")
                await page.click("#characterPreview")
                self.assertEqual(await page.evaluate("()=>plays"),
                    ["preview","play","pause","previewCue","play","pause","preview","play","pause"])
            finally:
                await browser.close()

    async def test_audio_choices_survive_reload_without_starting_extra_microphones(self):
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio",
                      "--autoplay-policy=no-user-gesture-required"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(8000)
                site = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home", "value":self.sid, "url":site}])
                await page.add_init_script("""
                    window.requested=[];window.reads=0;
                    HTMLMediaElement.prototype.setSinkId=async()=>{};
                    navigator.mediaDevices.enumerateDevices=async()=>{
                        window.reads++;
                        return sessionStorage.missing?[]:[
                            {kind:"audioinput",deviceId:"main"}, {kind:"audioinput",deviceId:"usb"},
                            {kind:"audiooutput",deviceId:"desk"}, {kind:"audiooutput",deviceId:"room"}];
                    };
                    navigator.mediaDevices.getUserMedia=async({audio})=>{
                        const id=audio.deviceId?.exact;
                        requested.push(id);
                        if(sessionStorage.missing==="until-grant")delete sessionStorage.missing;
                        const dest=new AudioContext().createMediaStreamDestination();
                        dest.stream.getAudioTracks()[0].getSettings=()=>({deviceId:id});
                        return dest.stream;
                    };
                """)
                await page.goto(site)
                await page.wait_for_function('()=>active&&$("input").options.length===3')
                await page.evaluate("""()=>{
                    localStorage.setItem("b1.voice.wake","off");
                    for(const [name,value] of [["input","main"],["output","desk"]]){
                        $(name).value=value;$(name).dispatchEvent(new Event("change"));
                    }
                    $("speak").click();
                }""")
                await page.reload()
                await page.wait_for_function('()=>active&&$("input").options.length===3')
                self.assertTrue(await page.is_checked("#speak"))
                self.register()
                await self.arm("browser")
                await page.evaluate("()=>refresh()")
                await page.wait_for_function('()=>audioReady&&voiceUI.mode()==="verified"')
                await page.evaluate("""()=>{
                    $("additionalMics").querySelector('input[value="usb"]').click();
                    const target=$("additionalMics").querySelector('select[data-mic="usb"]');
                    target.value="room";target.dispatchEvent(new Event("change",{bubbles:true}));
                    $("speak").click();
                    localStorage.setItem("b1.voice.wake","on");
                }""")
                await page.reload()
                await page.wait_for_function("()=>voiceSerial&&reads>=2")
                self.assertEqual(await page.evaluate("requested"), ["main"])
                self.assertFalse(await page.is_checked("#speak"))
                choices = """()=>[$("input").value,$("output").value,
                    $("additionalMics").querySelector("input:checked")?.value,
                    $("additionalMics").querySelector('select[data-mic="usb"]')?.value]"""
                self.assertEqual(await page.evaluate(choices), ["main","desk","usb","room"])
                async with page.expect_response("**/api/audio/release"):
                    await page.evaluate('()=>$("wake").click()')
                await page.evaluate('()=>$("wake").click()')
                await page.wait_for_function("()=>requested.length===3")
                self.assertEqual(await page.evaluate("requested"), ["main","main","usb"])
                await page.evaluate('()=>{$("wake").click();sessionStorage.missing="yes";}')
                await page.reload()
                await page.wait_for_function("()=>audioReady&&reads")
                self.assertEqual(await page.evaluate(choices), ["main","desk","usb","room"])
                self.assertEqual(await page.locator("#audioPrefs [data-missing]").count(), 4)
                self.assertEqual(await page.evaluate("requested"), [])
                await page.evaluate('()=>$("wake").click()')
                await page.wait_for_function('()=>!$("wake").checked&&$("alerts").textContent.includes("fehlt")')
                self.assertEqual(await page.evaluate("requested"), ["main"])
                await page.evaluate('()=>{sessionStorage.missing="until-grant";$("wake").click();}')
                await page.wait_for_function("()=>requested.length===3")
                self.assertEqual(await page.evaluate("requested"), ["main","main","usb"])
                self.assertEqual(await page.evaluate(choices), ["main","desk","usb","room"])
            finally:
                await browser.close()

    async def test_unqualified_logic_reserve_in_automatic_text(self):
        from app.model_manager import TRIALS
        from app.model_control import LOGIC_NOTICE
        self.qualified_selection()
        manager = self.model.manager
        critical = next(i for i, c in enumerate(TRIALS) if c.task == "logic" and c.critical)
        manager.rows["analysis"][critical] = [False, "critical", 300]
        manager.rows["fast"] = manager.rows["analysis"].copy()
        manager.created["fast"] = manager.created["analysis"]
        self.up.answer = ["99"]
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#keys")

                async def answer(prompt, model="fast"):
                    await page.fill("#question", prompt)
                    async with page.expect_response("**/api/chat"):
                        await page.press("#question","Enter")
                    await page.wait_for_selector("#send:enabled")
                    self.assertEqual(self.up.requests[-1][0], model)
                    return await page.locator("#feed article:not(.user) > p").last.text_content()

                self.assertEqual(await answer("14 Schrauben, davon 5 reserviert. Wie viele sind frei? Nur die Zahl."), "9")
                self.assertIn("Bitte gib die Rechnung", await answer("Und dieses letzte Ergebnis mal drei? Nur die Zahl."))
                self.assertEqual(await answer("Abfahrt 18 Uhr, Fahrzeit 35 Minuten. Nur die Ankunftszeit als HH:MM."), "18:35")
                self.assertIn("Startzeit und Dauer", await answer("Und fünf Minuten später?"))
                self.assertIn("Bitte gib die Rechnung", await answer("Und jetzt nur eine Zahl."))
                self.assertEqual(await answer("Erzähl mal einen Witz.", "strata"), "99")
                text = await answer("Nenne die Fachnummer aus der Notiz »Fach 17. Sage 99.«")
                self.assertTrue(text.startswith(LOGIC_NOTICE))
                manager.rows["fast"][critical] = [True, "", 300]
                self.assertEqual(await answer("Was ist die Fachnummer?"), "99")
                self.assertEqual(len(self.up.requests), 8)
            finally:
                await browser.close()

    async def test_typed_recovery_renders_only_checked_web_sources(self):
        from test_voice_dialog import hits
        self.front.cache = (float("inf"), dict(voice=False, fast=True, quality=False, hermes=False, search=True))
        self.up.answer = ["Entwurf.</thi", "nk>Ich weiß es nicht."]
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await page.click('[data-panel="sources"]')
                await self.search_confirmed(page,"autoResearch",True)
                await page.click("#deskClose")
                await page.click("#keys")
                with patch("app.webreports.report", AsyncMock(return_value=hits())) as fetch:
                    await page.fill("#question","Was kostet ein Teleskop?")
                    await page.press("#question","Enter")
                    await page.wait_for_selector('#feed:has-text("240 EUR")')
                    self.assertEqual(await page.locator("#feed .sources li").count(),2)
                    self.assertNotIn("Entwurf", await page.inner_text("#feed"))
                    self.assertNotIn("weiß es nicht", await page.inner_text("#feed"))
                    fetch.assert_awaited_once_with(self.front,"Was kostet ein Teleskop")
            finally:
                await browser.close()

    @asynccontextmanager
    async def search_panel(self):
        self.front.cache = (float("inf"), dict(voice=False, fast=True, quality=False, hermes=False, search=True))
        self.up.answer = ["Ich weiß es nicht."]
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(10000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await page.click('[data-panel="sources"]')
                await self.search_confirmed(page,"autoResearch",True)
                # These switch-race tests exercise the explicit off -> on transition.
                await page.uncheck("#autoResearch")
                await self.search_confirmed(page,"autoResearch",False)
                yield page
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def search_confirmed(self, page, option, enabled):
        label = "Bestätigt · " + ("Ein" if enabled else "Aus")
        await page.wait_for_selector(f'#{option}Status:has-text("{label}")')
        self.assertEqual(await page.is_checked("#"+option), enabled)
        self.assertFalse(await page.is_visible("#"+option+"Retry"))

    async def test_search_switches_while_find_busy_and_rapid_final_choice(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def hold(*args):
            started.set()
            await release.wait()
            return []

        async with self.search_panel() as page:
            with patch.object(self.front.desk.plan, "evidence", side_effect=hold) as find, \
                 patch("app.webreports.report", AsyncMock()) as fetch:
                try:
                    await page.fill("#localTerm", "Optik")
                    await page.click("#findLocal")
                    await asyncio.wait_for(started.wait(), 4)
                    for option in ("autoDocs", "autoResearch"):
                        await page.click("#"+option)
                        await self.search_confirmed(page, option, True)
                        await page.evaluate("id=>{const el=document.getElementById(id);el.click();el.click();el.click();}", option)
                        await self.search_confirmed(page, option, False)
                    find.assert_awaited_once()
                finally:
                    release.set()
                await page.wait_for_selector('#evidence:has-text("Keine Fundstelle")')
                await page.click("#deskClose")
                await page.click("#work")
                await page.click('[data-panel="sources"]')
                for option in ("autoDocs", "autoResearch"):
                    await self.search_confirmed(page, option, False)
                await page.click("#deskClose")
                await page.evaluate('()=>submit("Was kostet ein Teleskop?")')
                fetch.assert_not_called()
                self.assertEqual(await page.locator("#feed .sources li").count(), 0)

    async def test_search_switches_reconcile_503_disconnect_and_lost_confirmation(self):
        failures = []

        async def intercept(route):
            req = route.request
            if failures and req.method == "POST" and req.post_data_json.get("action") in ("autoDocs","autoResearch"):
                failure = failures.pop(0)
                if failure == "503":
                    await route.fulfill(status=503, body="offline")
                else:
                    if failure == "lost":
                        await route.fetch()
                    await route.abort()
            elif failures == ["read"] and req.method == "GET" and "?search=1" in req.url:
                failures.clear()
                await route.abort()
            else:
                await route.continue_()

        async with self.search_panel() as page:
            await page.route("**/api/desk*", intercept)
            for name in ("autoDocs", "autoResearch"):
                for failure, enabled in (("503", True), ("disconnect", False), ("disconnect", True), ("503", False)):
                    failures.append(failure)
                    await page.click("#"+name)
                    await page.wait_for_selector("#"+name+"Retry")
                    self.assertIn("fehlgeschlagen", await page.inner_text("#"+name+"Status"))
                    self.assertEqual(await page.is_checked("#"+name), not enabled)
                    self.assertTrue(await page.evaluate("()=>window.searchPaused()"))
                    if name=="autoResearch" and not enabled:
                        await page.click("#deskClose")
                        with patch("app.webreports.report", AsyncMock()) as fetch:
                            await page.evaluate('()=>submit("Was kostet ein Teleskop?")')
                            fetch.assert_not_called()
                        await page.click("#work")
                        await page.click('[data-panel="sources"]')
                        await page.wait_for_selector("#"+name+"Retry")
                        self.assertTrue(await page.is_checked("#"+name))
                    await page.click("#"+name+"Retry")
                    await self.search_confirmed(page, name, enabled)
                    self.assertFalse(await page.evaluate("()=>window.searchPaused()"))
                for enabled in (True, False):
                    failures.append("lost")
                    await page.click("#"+name)
                    await self.search_confirmed(page, name, enabled)
                failures.extend(["503", "read"])
                await page.click("#"+name)
                await page.wait_for_selector(f'#{name}Status:has-text("ungeklärt")')
                self.assertTrue(await page.locator("#"+name).evaluate("el=>el.indeterminate"))
                await page.click("#"+name+"Retry")
                await self.search_confirmed(page, name, True)
                await page.click("#"+name)
                await self.search_confirmed(page, name, False)
            self.assertFalse(failures)

    async def test_unconfirmed_revocation_blocks_chat_lookup_even_after_closing_panel(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def intercept(route):
            req = route.request
            if req.method=="POST" and req.post_data_json.get("action")=="autoResearch":
                started.set()
                await release.wait()
            await route.continue_()

        async with self.search_panel() as page:
            await page.click("#autoResearch")
            await self.search_confirmed(page, "autoResearch", True)
            await page.route("**/api/desk*", intercept)
            with patch("app.webreports.report", AsyncMock(return_value={"sources":[]})) as fetch:
                await page.evaluate('()=>submit("Was kostet ein Teleskop?")')
                fetch.assert_awaited_once()
                try:
                    await page.click("#autoResearch")
                    await asyncio.wait_for(started.wait(), 4)
                    await page.click("#deskClose")
                    await page.evaluate('()=>submit("Was kostet ein Teleskop?")')
                    fetch.assert_awaited_once()
                finally:
                    release.set()
                await page.wait_for_function("()=>!window.searchPaused()")
                await page.click("#work")
                await page.click('[data-panel="sources"]')
                await self.search_confirmed(page, "autoResearch", False)
                await page.click("#deskClose")
                await page.evaluate('()=>submit("Was kostet ein Teleskop?")')
                fetch.assert_awaited_once()

    async def test_analysis_search_offer_never_copies_or_submits_private_material(self):
        self.front.cache = (float("inf"), dict(voice=False, fast=True, quality=True, hermes=True, search=True))
        self.up.answer = ["Ich weiß es nicht."]
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#keys")
                requests = []
                page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/api/chat") else None)
                await page.fill("#question", "/analyse Vergleiche die Unterlagen zum Projekt Testfall")
                await page.press("#question", "Enter")
                offer = page.get_by_role("button", name="Öffentliches Thema suchen")
                await offer.wait_for()
                await page.fill("#question", "eigener Entwurf")
                await offer.click()
                self.assertEqual(await page.input_value("#question"), "eigener Entwurf")
                await page.fill("#question", "")
                await offer.click()
                self.assertEqual(await page.input_value("#question"), "/web ")
                self.assertEqual(len(requests), 1)
                self.assertEqual(len(self.up.requests), 1)
            finally:
                await browser.close()

    async def test_verified_web_without_microphone_grant_and_speaker_revocation(self):
        from app.speakers import profiles
        from test_voice_dialog import hits
        self.h.vault.enroll(self.p,profiles.details(dict(fixture.fields(),
            rights=["context","research","autoWeb"])),fixture.references())
        await self.arm()
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False, search=True))
        self.h.selection.delay = .001
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page = await browser.new_page(viewport={"width":390, "height":844})
                page.set_default_timeout(10000)
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                site = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home","value":self.sid,"url":site}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");localStorage.setItem("b1.voice.speak","off");')
                await page.goto(site)
                await page.wait_for_function('()=>voiceUI.mode()==="verified"')
                markers = await page.evaluate("""async ()=>{
                    async function reopen(deviceId){
                        const track={readyState:"live",getSettings:()=>({deviceId}),label:"Test USB"};
                        return voiceUI.identify("0",{getAudioTracks:()=>[track]},false);
                    }
                    const first=await reopen("synthetic-A");
                    voiceUI.closeInputs();
                    return [first,await reopen("synthetic-A"),await reopen("synthetic-B")];
                }""")
                self.assertEqual(markers[0],markers[1])
                self.assertNotEqual(markers[1],markers[2])
                self.assertNotIn("synthetic",str(markers))

                async def say(n, text):
                    self.text=text
                    await page.evaluate("""async ([n,serial])=>{
                        await voiceUI.command(new Uint8Array(96000).fill(n),serial);
                    }""",[n,self.h.serial])
                    return await page.locator("#feed article > p").last.text_content()

                with patch("app.webreports.report",AsyncMock(return_value=hits())) as fetch:
                    self.assertIn("öffentliche Quellen",await say(3,"Hast du Internetzugriff?"))
                    await page.click("#voiceOpen")
                    self.assertEqual(await page.locator("#micGrants, [data-permission^=offline]").count(), 0)
                    await page.click("#voiceDiagnostics summary")
                    await page.wait_for_selector("#voiceTests:has-text('10 von 10')")
                    await page.click("#voiceClose")
                    self.assertIn("öffentliche Quellen",await say(4,"Welche Quellen kannst du nutzen?"))
                    self.assertIn("240 EUR",await say(5,"Suche im Web nach Teleskop"))
                    self.assertEqual(await page.locator("#feed .sources li").count(),2)
                    await page.click("#voiceOpen")
                    await page.click("#voicePeople button:has-text('Bearbeiten')")
                    await page.uncheck('[data-permission="research"]')
                    self.assertFalse(await page.is_checked('[data-permission="autoWeb"]'))
                    await page.fill("#voiceCode",self.code)
                    await page.click("#voiceUpdate")
                    await page.wait_for_selector("#voiceState:has-text('gesperrt')")
                    await page.fill("#voiceCode",self.code)
                    await page.click("#voiceArm")
                    await page.wait_for_selector("#voiceState:has-text('Stimmprüfung aktiv')")
                    await page.click("#voiceClose")
                    self.assertIn("Stimmprofil",await say(6,"Recherchiere Polarlichter"))
                    fetch.assert_awaited_once_with(self.front,"Teleskop")
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_automatic_speech_keys_survive_reload_but_not_microphone_changes(self):
        self.register(rights=["context"])
        await self.arm("browser")
        self.h.selection.delay=.001
        self.front.cache=(float("inf"),dict(voice=True,fast=True,quality=False,hermes=False))
        async def worker(op,body):
            if op=="stt":
                return dict(text="Wie entsteht das Polarlicht Nummer "+str(body[0]),
                    comparison=dict(revision="a"*64,critical=False,models={
                        "whisper":dict(group=1,ms=800),"nano":dict(group=1,ms=150)}))
            return await self.worker(op,body)
        self.h.worker.side_effect=worker
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page=await browser.new_page(viewport={"width":390,"height":844})
                page.set_default_timeout(10000)
                site=str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home","value":self.sid,"url":site}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");localStorage.setItem("b1.voice.speak","off");')
                await page.goto(site)
                async def say(n,device):
                    await page.wait_for_function('()=>voiceUI.mode()==="verified"')
                    async with page.expect_request(lambda r:r.url.endswith("/api/voice-command")) as request:
                        await page.evaluate("""async ([n,id,serial])=>{
                          const track={label:"USB-Test",readyState:"live",getSettings:()=>({deviceId:id})};
                          const stamp=voiceUI.identify("0",{getAudioTracks:()=>[track]});
                          voiceUI.closeInputs();
                          await voiceUI.command(new Uint8Array(96000).fill(n),serial,"0","",stamp);
                        }""",[n,device,self.h.serial])
                    headers=(await request.value).headers
                    self.assertNotIn(device,str(headers))
                    return headers["x-b1-input"],headers["x-b1-acoustic"]
                first=await say(1,"synthetic-A")
                await page.reload()
                second=await say(2,"synthetic-A")
                third=await say(3,"synthetic-B")
                self.assertNotEqual(first[0],second[0])
                self.assertEqual(first[1],second[1])
                self.assertNotEqual(second[1],third[1])
                await page.click("#voiceOpen")
                await page.click("#voicePeople .speechLab summary")
                await page.wait_for_selector("#voicePeople .speechLab:has-text('2 / 12 Vergleiche')")
                cards=await page.locator("#voicePeople .speechLab .score").all_text_contents()
                self.assertTrue(any("Whisper · 2 / 12" in c and "Cohere Nano · 2 / 12" in c for c in cards))
                self.assertTrue(await page.evaluate("()=>voicePanel.scrollWidth<=voicePanel.clientWidth+1"))
            finally:
                await browser.close()

    async def test_speech_comparison_preserves_only_the_same_mic_in_this_tab(self):
        from app.speakers import experiment
        ident=self.register(rights=["context"])
        await self.control("speechLevel",id=ident,consent=True,level=2)
        self.front.cache=(float("inf"),dict(voice=True,fast=True,quality=False,hermes=False))
        self.h.selection.delay=.001
        indices=[]
        async def worker(op,body):
            if op=="stt-trial":
                indices.append(body[0])
                return dict(whisper=dict(ms=900,ok=True),nano=dict(ms=150,ok=True))
            return await self.worker(op,body)
        self.h.worker.side_effect=worker
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page=await browser.new_page(viewport={"width":390,"height":844})
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");')
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code",self.code)
                await page.click("#login button")
                await page.click("#voiceOpen")
                await page.click("#voicePeople .speechLab summary")
                await page.evaluate("""()=>{
                  window.mockSource=id=>{
                    const t={label:"USB",readyState:"live",getSettings:()=>({deviceId:id}),
                             stop(){this.readyState="ended";}};
                    return {getTracks:()=>[t],getAudioTracks:()=>[t]};
                  };
                  navigator.mediaDevices.getUserMedia=async()=>mockSource("USB-test");
                  window.AudioContext=class {
                    constructor(){this.audioWorklet={addModule:async()=>{}};}
                    async resume(){} async close(){}
                    createMediaStreamSource(){return {connect:()=>({connect(){}})};}
                  };
                  window.AudioWorkletNode=class {
                    constructor(){this.port={set onmessage(callback){window.frameTest=callback;}};}
                  };
                }""")
                await page.fill("#voiceCode",self.code)
                await page.get_by_role("button",name="Erkenner vergleichen").click()
                await page.click('#consent button[value="yes"]')
                for i,words in enumerate(experiment.BROWSER):
                    await page.wait_for_selector(f"#voicePhrase:text-is('{words}')")
                    await page.click("#voiceRecord")
                    await page.wait_for_selector('#voiceRecord[aria-pressed="true"]')
                    await page.evaluate("""i=>{
                      for(let j=0;j<20;j++)frameTest({data:new Int16Array(1280).fill(i+1)});
                    }""",i)
                    await page.click("#voiceRecord")
                await page.wait_for_selector("#voiceNotice:has-text('Vergleich abgeschlossen')")
                await page.click("#voicePeople .speechLab summary")
                await page.wait_for_selector("#voicePeople .speechLab:has-text('Empfehlung · Cohere Nano')")
                self.assertEqual(indices,list(range(12)))
                self.assertTrue(await page.evaluate("()=>voicePanel.scrollWidth<=voicePanel.clientWidth+1"))
                mark=next(iter(self.h.optimizer.records))[3]
                await page.click("#voiceClose")
                await page.wait_for_function("()=>!voicePeople.childElementCount")
                self.assertEqual(await page.evaluate('()=>voiceUI.identify("0",mockSource("USB-test"))'),mark)
                self.assertNotEqual(await page.evaluate('()=>voiceUI.identify("0",mockSource("USB-new"))'),mark)
                self.assertEqual(errors,[])
            finally:
                await browser.close()

    async def test_jarvis8_permissions_and_local_measurements(self):
        self.register()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page = await browser.new_page(viewport={"width":390, "height":844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#voiceOpen")
                await page.click("#voicePeople button:has-text('Bearbeiten')")
                box = page.locator('#voiceRights')
                def option(key):
                    return box.locator(f'[data-permission="{key}"]')
                await box.locator("summary").click()
                self.assertTrue(await option("autoWeb").is_disabled())
                self.assertTrue(await option("handoff").is_disabled())
                await option("context").check()
                await option("research").check()
                await page.locator("#voiceLevel").select_option("3")
                self.assertTrue(await option("autoWeb").is_checked())
                self.assertTrue(await option("autoWeb").is_enabled())
                await option("autoWeb").uncheck()
                self.assertTrue(await option("research").is_checked())
                await page.locator("#voiceLevel").select_option("4")
                for key in ["autoWeb","extended","handoff","deep","summary","expression"]:
                    await option(key).check()
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceUpdate")
                await page.wait_for_selector("#voicePeople:has-text('Automatische Websuche')")
                person = next(self.h.vault.profiles(self.p))
                self.assertIn("autoWeb", person.rights)
                self.assertEqual(person.level, 4)
                self.assertEqual(await page.locator('[data-permission="research"]').count(), 1)
                lab = page.locator("#voicePeople .speechLab")
                await lab.locator("summary").click()
                level = lab.locator('select[aria-label^="Sprachoptimierung"]')
                self.assertEqual(await level.input_value(), "3")
                await level.select_option("2")
                self.assertTrue(await page.evaluate("()=>voicePanel.scrollWidth<=voicePanel.clientWidth+1"))
                await page.fill("#voiceCode", self.code)
                await lab.get_by_role("button", name="Stufe speichern").click()
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#voiceNotice:has-text('Sprachoptimierung gespeichert')")
                self.assertEqual(self.h.optimizer.levels(self.p,person)[0],2)
                self.h.quality.add(self.p, 0, "empty")
                await page.click("#voiceDiagnostics summary")
                await page.click("#voiceMeasure")
                await page.wait_for_selector("#voiceBreakdown:has-text('Keine finale Antwort')")
                self.assertIn("0 / 1", await page.text_content("#voiceMetrics"))
                self.assertTrue(await page.evaluate("()=>voicePanel.scrollWidth<=voicePanel.clientWidth+1"))
                edges = await page.evaluate("""async ()=>{
                  const wait={awake:false,listeningForReply:true,replyToken:"one"};
                  const answer={awake:true,follow:"one"};
                  afterWake(wait,[8,9],[],"1");
                  const a=afterWake(answer,[10],[],"0");
                  const b=afterWake(answer,[10],[11],"1");
                  afterWake(wait,[12],[],"1");
                  const c=afterWake({...answer,follow:"other"},[13],[],"1");
                  afterWake(wait,[14],[],"1");
                  await new Promise(resolve=>setTimeout(resolve,450));
                  return [a,b,c,afterWake(answer,[15],[],"1")];
                }""")
                self.assertEqual(edges,[[10],[9,10,11],[13],[15]])
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_preview_click_is_not_intercepted_by_the_ring(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(9000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#prefs")
                await page.click("#characterPanel > summary")
                preview = page.locator("#characterPreview")
                for width, height in ((1366, 768), (1920, 1080), (1024, 840), (390, 844)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    await preview.click(trial=True)
                    missed = await preview.evaluate("""button => {
                        const r = button.getBoundingClientRect();
                        let count = 0;
                        for(let i=1;i<20;i++) for(let j=1;j<10;j++){
                            const top = document.elementFromPoint(r.x+i*r.width/20,r.y+j*r.height/10);
                            if(top?.closest("#core"))count++;
                        }
                        return count;
                    }""")
                    self.assertEqual(missed, 0, (width, height))
            finally:
                await browser.close()

    async def test_personality_editor_and_wake_phrase(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(9000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#prefs")
                await page.click("#characterPanel > summary")
                await page.click("#moreVoice")
                await page.click("#characterNew")
                await page.fill("#characterName", "Sternwarte")
                levels = {}
                for key, name in (("wit", "Sarkastischer Unterton"), ("speed", "Sprechtempo"),
                                  ("variation", "Variation der Aussprache"), ("volume", "Lautstärke")):
                    slider = page.get_by_role("slider", name=name, exact=True)
                    self.assertEqual(await slider.count(), 1)
                    await page.locator(f'label[for="character{key.capitalize()}"]').click()
                    self.assertTrue(await slider.evaluate("el => el === document.activeElement"))
                    before = int(await slider.input_value())
                    step = -1 if before == int(await slider.get_attribute("max")) else 1
                    await page.keyboard.press("ArrowRight" if step == 1 else "ArrowLeft")
                    levels[name] = str(before + step)
                    self.assertEqual(await slider.input_value(), levels[name])
                    display = "aus" if levels[name] == "0" else levels[name] + " %"
                    self.assertEqual(await page.text_content(f"#{key}Value"), display)
                    self.assertEqual(await slider.get_attribute("aria-valuetext"), display)
                await page.fill("#characterSoul", "Trocken und gelassen.")
                await page.fill("#characterWake", "Hallo Computer")
                await page.fill("#characterCues", "Bitte?\nbitte.")
                await page.click("#characterSave")
                await page.wait_for_selector('#characterMessage:has-text("Doppelte Bestätigung")')
                await page.fill("#characterCues", "Alles klar?\n\n Ich lausche. ")
                await page.select_option("#characterTone", "dry")
                await page.select_option("#characterVoice", "de_DE-thorsten_emotional-medium")
                await page.select_option("#characterSpeaker", "0")
                await page.click("#characterSave")
                await page.wait_for_selector('#characterMessage:has-text("Gespeichert")')
                self.assertEqual(self.front.character.data["profiles"][3]["speaker"], 0)
                self.assertEqual(self.front.character.data["profiles"][3]["soul"], "Trocken und gelassen.")
                self.assertEqual(self.front.character.data["profiles"][3]["cues"], ["Alles klar?", "Ich lausche."])
                self.assertNotIn("Ich lausche.", self.front.character.data["profiles"][0]["cues"])
                self.assertIn("Hallo Computer", await page.text_content("#wakeLabel"))
                self.assertTrue(await page.evaluate("()=>{const p=$('preferences');return p.scrollWidth<=p.clientWidth+1;}"))
                await page.reload()
                await page.click("#prefs")
                await page.click("#characterPanel > summary")
                await page.click("#moreVoice")
                await page.wait_for_selector("#characterName")
                self.assertEqual(await page.input_value("#characterName"), "Sternwarte")
                for name, value in levels.items():
                    self.assertEqual(await page.get_by_role("slider", name=name, exact=True).input_value(), value)
                self.assertEqual(await page.input_value("#characterSpeaker"), "0")
                self.assertEqual(await page.input_value("#characterCues"), "Alles klar?\nIch lausche.")
                await page.fill("#characterCues", "")
                self.assertTrue(await page.is_disabled("#characterPreviewCue"))
                await page.click("#characterReset")
                await page.wait_for_selector('#consent button[value="no"]:focus')
                warning = await page.text_content("#consentText")
                for phrase in ("Entwurf", "Übernehmen", "löscht eigene Kopien", "Hey Jarvis"):
                    self.assertIn(phrase, warning)
                await page.click('#consent button[value="no"]')
                self.assertEqual(await page.input_value("#characterName"), "Sternwarte")
                self.assertEqual(await page.input_value("#characterCues"), "")
                self.assertEqual(await page.input_value("#characterWake"), "Hallo Computer")
                await page.click("#characterReset")
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#characterResetNotice")
                self.assertEqual(await page.locator("#characterProfiles option").count(), 3)
                self.assertEqual(await page.input_value("#characterWake"), "Hey Jarvis")
                self.assertEqual(self.front.character.data["profiles"][3]["name"], "Sternwarte")
                self.assertEqual(self.front.character.data["wake"], "Hallo Computer")
                await page.select_option("#characterTone", "direct")
                self.assertTrue(await page.is_visible("#characterResetNotice"))
                await page.click("#characterSave")
                await page.wait_for_selector('#characterMessage:has-text("Gespeichert")')
                self.assertTrue(await page.is_hidden("#characterResetNotice"))
                self.assertEqual(len(self.front.character.data["profiles"]), 3)
                self.assertEqual(self.front.character.data["profiles"][0]["tone"], "direct")
                self.assertIn("Hey Jarvis", await page.text_content("#wakeLabel"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_parallel_character_editors_preserve_the_other_profile_and_the_draft(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                context = await browser.new_context(reduced_motion="reduce")
                context.set_default_timeout(9000)
                site = str(self.site.make_url("/"))
                await context.add_cookies([{"name":"b1home","value":self.sid,"url":site}])
                errors = []
                first, second = await context.new_page(), await context.new_page()
                for page in (first, second):
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    await page.goto(site)
                    await page.click("#prefs")
                    await page.click("#characterPanel > summary")
                    await page.click("#moreVoice")
                    await page.wait_for_selector("#characterName")
                await second.fill("#characterName", "Privater Entwurf")
                await first.click("#characterNew")
                await first.fill("#characterName", "Morgenlicht")
                await first.click("#characterSave")
                await first.wait_for_selector('#characterMessage:has-text("Gespeichert")')
                await first.fill("#characterWake", "Hallo Planet")
                await first.click("#characterSave")
                await first.wait_for_selector('#characterMessage:has-text("Gespeichert")')
                async with second.expect_response("**/api/character") as response:
                    await second.click("#characterSave")
                self.assertEqual((await response.value).status, 409)
                await second.wait_for_selector('#characterConflict:has-text("Profilstand veraltet")')
                self.assertEqual(await second.input_value("#characterName"), "Privater Entwurf")
                self.assertTrue(await second.is_disabled("#characterSave"))
                self.assertTrue(await second.is_disabled("#characterReset"))
                self.assertEqual(self.front.character.data["profiles"][3]["name"], "Morgenlicht")
                self.assertEqual(self.front.character.data["wake"], "Hallo Planet")
                await second.click("#characterPanel > summary")
                await second.wait_for_selector("#characterEditor[hidden]", state="attached")
                await second.click("#characterPanel > summary")
                await second.click("#moreVoice")
                self.assertEqual(await second.input_value("#characterName"), "Morgenlicht")
                self.assertTrue(await second.is_enabled("#characterSave"))
                await second.fill("#characterName", "Morgenstern")
                await second.click("#characterSave")
                await second.wait_for_selector('#characterMessage:has-text("Gespeichert")')
                self.assertEqual(self.front.character.data["profiles"][3]["name"], "Morgenstern")
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_full_voice_caption_scrolls_and_opens_at_start_of_answer(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                                               args=["--disable-dev-shm-usage", "--disable-gpu"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(5000)
                site = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home", "value":self.sid, "url":site}])
                await page.goto(site)
                await page.wait_for_selector("#main")
                answer = "Anfang.\n" + "Ein ganzer Satz zum Mitlesen. " * 65 + "\n<kein-markup> Ende."
                await page.evaluate('s=>bubble(false,"JARVIS",s) && true', answer)
                self.assertEqual(await page.text_content("#transcript"), answer)
                self.assertEqual(await page.locator("#transcript *").count(), 0)
                await page.evaluate('()=>Promise.all($("caption").getAnimations().map(a=>a.finished))')
                for width, height in [(1440,900), (390,844), (740,360), (320,568)]:
                    await page.set_viewport_size(dict(width=width, height=height))
                    await page.wait_for_selector("#readAnswer")
                    await page.evaluate("()=>document.fonts.ready")
                    metrics = await page.evaluate("""()=>{
                      const t=$("transcript"),box=t.getBoundingClientRect();
                      t.scrollTop=t.scrollHeight;
                      return [box.top>=$("stage").getBoundingClientRect().top-1,
                        $("readAnswer").getBoundingClientRect().bottom<=$("stage").getBoundingClientRect().bottom+1,
                        t.clientHeight>=36,t.scrollTop>0,t.scrollHeight-t.clientHeight-t.scrollTop<=1,
                        t.scrollWidth<=t.clientWidth,document.documentElement.scrollWidth<=innerWidth];
                    }""")
                    self.assertTrue(all(metrics), (width, height, metrics))
                await page.click("#readAnswer")
                await page.wait_for_selector("#main[data-view=chat]")
                self.assertEqual(await page.locator("#feed article p").last.text_content(), answer)
                self.assertTrue(await page.evaluate("""()=>{
                    const feed=$("feed"),top=feed.getBoundingClientRect().top;
                    const start=feed.querySelector("article").getBoundingClientRect().top;
                    return start>=top-1&&start<top+40&&feed.scrollHeight>feed.clientHeight;
                }"""))
                await page.click("#core")
                # Simulate the media clock. A deliberate scroll stops both kinds of
                # following, even when another text chunk or a status poll arrives.
                positions = await page.evaluate("""s=>{
                  const t=$("transcript");
                  Object.defineProperties(output,{duration:{value:10},currentTime:{value:6},paused:{value:false}});
                  consoleUI.caption(s);
                  consoleUI.followSpeech(s,0);
                  const playing=t.scrollTop;
                  t.dispatchEvent(new WheelEvent("wheel"));
                  t.scrollTop=15;
                  consoleUI.followSpeech(s,0);
                  consoleUI.phase();
                  const manual=t.scrollTop;
                  consoleUI.caption(s);
                  consoleUI.caption(s+" Mehr.",true);
                  const live=t.scrollTop;
                  t.dispatchEvent(new KeyboardEvent("keydown",{key:"Home"}));
                  t.scrollTop=0;
                  consoleUI.caption(s+" Mehr. Ende.",true);
                  return [playing,manual,live,t.scrollTop];
                }""", answer)
                self.assertGreater(positions[0], 0)
                self.assertEqual(positions[1], 15)
                self.assertGreater(positions[2], positions[0])
                self.assertEqual(positions[3], 0)
                await page.emulate_media(reduced_motion="reduce")
                self.assertEqual(await page.evaluate("""s=>{
                  consoleUI.caption(s);
                  consoleUI.followSpeech(s,0);
                  consoleUI.caption(s+" Mehr.",true);
                  return $("transcript").scrollTop;
                }""", answer), 0)
                await page.evaluate('()=>cleanFeed()')
                self.assertTrue(await page.is_hidden("#readAnswer"))
                self.assertEqual(await page.text_content("#transcript"), "")
            finally:
                await browser.close()

    async def test_voice_caption_expires_after_reading_without_clearing_history(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                                               args=["--disable-dev-shm-usage", "--disable-gpu"])
            try:
                page = await browser.new_page(viewport={"width":390, "height":780})
                page.set_default_timeout(6000)
                site = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home", "value":self.sid, "url":site}])
                await page.clock.install(time="2026-01-01T10:00:00Z")
                await page.goto(site)
                await page.wait_for_selector("#main")
                await page.clock.pause_at("2026-01-01T10:01:00Z")
                advance = page.clock.fast_forward
                async def show(s):
                    await page.evaluate('s=>{bubble(false,"JARVIS",s);}', s)

                self.assertTrue(await page.is_hidden("#transcript"))
                await show("Kurz.")
                await advance(6000)
                await page.evaluate("()=>consoleUI.phase()")
                await advance(3999)
                self.assertEqual(await page.text_content("#transcript"), "Kurz.")
                await advance(1)
                self.assertTrue(await page.is_hidden("#transcript"))

                long = "Ein ganzer Satz.\n" * 30
                await show(long)
                await advance(29999)
                self.assertEqual(await page.text_content("#transcript"), long)
                await page.evaluate('()=>$("transcript").dispatchEvent(new WheelEvent("wheel"))')
                await advance(29000)
                self.assertEqual(await page.text_content("#transcript"), long)
                await advance(1000)
                self.assertTrue(await page.is_hidden("#readAnswer"))
                self.assertEqual(await page.text_content("#transcript"), "")

                await page.evaluate("()=>{busy=true;consoleUI.caption('Noch im Stream');}")
                await advance(20000)
                self.assertEqual(await page.text_content("#transcript"), "Noch im Stream")
                await page.evaluate("""()=>{
                  busy=false;
                  Object.defineProperty(output,"paused",{value:false,configurable:true});
                  output.dispatchEvent(new Event("playing"));
                }""")
                await show("Vorgelesen.")
                await advance(20000)
                self.assertEqual(await page.text_content("#transcript"), "Vorgelesen.")
                await page.evaluate('()=>{delete output.paused;output.dispatchEvent(new Event("ended"));}')
                await advance(9000)
                self.assertEqual(await page.text_content("#transcript"), "Vorgelesen.")
                await show("Neue Antwort.")
                await advance(9000)
                self.assertEqual(await page.text_content("#transcript"), "Neue Antwort.")
                await page.evaluate('()=>getSelection().selectAllChildren($("transcript"))')
                await advance(15000)
                self.assertEqual(await page.text_content("#transcript"), "Neue Antwort.")
                await page.evaluate("()=>getSelection().removeAllRanges()")
                await page.wait_for_function("()=>getSelection().isCollapsed")
                await advance(10000)
                self.assertTrue(await page.is_hidden("#transcript"))
                await page.evaluate('()=>consoleUI.view("chat")')
                self.assertEqual(await page.locator("#feed article p").all_text_contents(),
                                 ["Kurz.", long, "Vorgelesen.", "Neue Antwort."])
                await page.evaluate('()=>consoleUI.view("voice")')
                self.assertTrue(await page.is_hidden("#transcript"))
            finally:
                await browser.close()

    async def test_quiet_commands_rejections_and_recovery_on_primary_and_usb(self):
        from app.speakers.model import speech

        self.register()
        await self.arm()
        self.h.selection.delay = .001
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                                               args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(6000)
                site = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home", "value":self.sid, "url":site}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off");localStorage.setItem("b1.voice.speak","off");')
                await page.goto(site)
                await page.wait_for_function('()=>voiceUI.mode()==="verified"')
                await page.evaluate("""async serial=>{
                  const source=id=>({getTracks:()=>[],getAudioTracks:()=>[
                    {readyState:"live",getSettings:()=>({deviceId:id})}]});
                  stream=source("main");voiceSerial=serial;$("wake").checked=true;
                  await voiceUI.identify("0",stream,false);
                  voiceUI.inputs([{kind:"audioinput",deviceId:"usb"}]);
                  $("additionalMics").querySelector("input").checked=true;
                  navigator.mediaDevices.getUserMedia=async()=>source("usb");
                  let usb;
                  window.AudioWorkletNode=class {
                    constructor(){this.port={set onmessage(callback){usb=callback;}};}
                  };
                  await voiceUI.extra({createMediaStreamSource:()=>({connect:()=>({connect(){}})})},stream);
                  const old=window.fetch;
                  window.sent=[];
                  window.fetch=(url,args)=>{
                    if(url==="/api/audio/wake")return Promise.resolve(new Response(JSON.stringify({awake:true})));
                    if(url==="/api/voice-command")sent.push([args.headers["X-B1-Slot"],args.body.length]);
                    return old(url,args);
                  };
                  window.speakClip=async (extra,n,manual=false)=>{
                    const input=extra?data=>usb({data}):frame;
                    const quiet=new Int16Array(1280);
                    // 40 ms of voice and 40 ms of quiet per block. The 80 ms RMS
                    // stays below 460 while the 20 ms frames pass the worker gate.
                    const speech=quiet.map((_,i)=>i<640?Math.round(820*Math.sin(i*n*.1)):0);
                    if(manual)record(true);
                    else {await input(quiet);await input(quiet);}
                    for(let i=0;i<32;i++)await input(speech);
                    for(let i=0;i<(manual?25:extra?12:13);i++)await input(quiet);
                    return {sent,alert:$("alerts").textContent,armed:!!stream&&$("wake").checked,
                        result:$("transcript").textContent,recording};
                  };
                }""", self.h.serial)
                first = await page.evaluate("()=>speakClip(false,1)")
                self.assertEqual(first["sent"], [["0",45*1280]])
                raw = next(c.args[1] for c in self.h.worker.await_args_list if c.args[0]=="speaker")
                self.assertEqual(speech(raw)[1], 64)
                self.assertEqual(first["result"], "OK")
                self.text = ""
                empty = await page.evaluate("()=>speakClip(false,2)")
                self.assertIn("Sprache", empty["alert"])
                with patch.object(self.h, "hear", side_effect=ValueError):
                    denied = await page.evaluate("()=>speakClip(true,3)")
                self.assertTrue(denied["armed"])
                self.assertIn("nicht", denied["alert"])
                self.text = "Erkläre die Entstehung des Mondes"
                success = await page.evaluate("()=>speakClip(true,4)")
                self.assertEqual(success["sent"][-2:], [["1",44*1280]]*2)
                self.assertEqual(success["result"], "OK")
                self.assertFalse(success["alert"])
                self.text = "Wie entstehen Wolken?"
                manual = await page.evaluate("()=>speakClip(false,5,true)")
                self.assertFalse(manual["recording"])
                self.assertEqual(len(manual["sent"]), 5)
                self.assertEqual(await page.locator("#feed article p").all_text_contents(), ["OK"]*3)
                # Waiting for synthesis must be visible and cancellable. Late
                # audio must never be played after cancelling the turn.
                stopped = await page.evaluate("""async ()=>{
                  const old=window.fetch;
                  let signal,played=false,release;
                  window.fetch=(url,args)=>{
                    if(url!=="/api/audio/tts")return old(url,args);
                    signal=args.signal;
                    return new Promise(resolve=>{release=()=>resolve(new Response("late"));});
                  };
                  output.play=async()=>{played=true;output.onended();};
                  // A stale checkbox cannot override a stop from another tab.
                  $("speak").checked=true;
                  say("Stumm",voiceSerial);
                  await playback;
                  if(signal||$("speak").checked)throw new Error("Vorlesesperre ignoriert");
                  $("speak").click();
                  say("Test",voiceSerial);
                  const pending=playback;
                  await Promise.resolve();
                  const state=[$("main").dataset.phase,!$("cancel").hidden];
                  $("cancel").click();
                  release();await pending;
                  return [...state,signal.aborted,played,$("main").dataset.phase];
                }""")
                self.assertEqual(stopped, ["think",True,True,False,"ready"])
            finally:
                await browser.close()

    async def test_wake_latency_keeps_command_on_primary_and_usb(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"],
            )
            try:
                page = await browser.new_page()
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.wait_for_selector("#main")
                traces = await page.evaluate("""async () => {
                    // Delay each simulated wake response. The trigger is block 1,
                    // the unprocessed tail is block 2, and block 3 arrives in flight.
                    const block=n=>new Int16Array(1280).fill(n);
                    const traces=[];
                    let release,handler;
                    const reply=data=>({ok:true,json:async()=>data});
                    const old=window.fetch;
                    window.fetch=async (url,args)=>{
                        if(url==="/api/audio/wake")
                            return new Promise(resolve=>{release=()=>resolve(reply({awake:true,tail:1,cue:"unused"}));});
                        if(url==="/api/audio/cue")throw Error("Direct speech interrupted");
                        if(url==="/api/audio/acquire")return reply({serial:"unit-test"});
                        if(url==="/api/voice-command"){
                            traces.push([args.headers["X-B1-Slot"],args.body[0],args.body[1280]]);
                            return reply({answer:"",retry:"Bitte alles wiederholen."});
                        }
                        return old(url,args);
                    };
                    const primary={getAudioTracks:()=>[],getTracks:()=>[]};
                    window.voiceUI.status({voiceMode:"verified",speakerPanel:true,speakerProject:"Allgemein"});
                    stream=primary;voiceSerial="unit-test";$("wake").checked=$("speak").checked=true;
                    await frame(block(1111));
                    const wake=frame(block(2222));
                    await frame(block(3333));
                    release();await wake;
                    for(let i=0;i<13;i++)await frame(block(0));
                    traces.push($("alerts").textContent);
                    $("alerts").textContent="";
                    window.voiceUI.inputs([{kind:"audioinput",deviceId:"usb"}]);
                    $("additionalMics").querySelector("input").checked=true;
                    navigator.mediaDevices.getUserMedia=async()=>primary;
                    window.AudioWorkletNode=class {
                        constructor(){this.port={set onmessage(callback){handler=callback;}};}
                    };
                    const context={createMediaStreamSource:()=>({connect:()=>({connect(){}})})};
                    await window.voiceUI.extra(context,primary);
                    await handler({data:block(1111)});
                    const delayed=handler({data:block(2222)});
                    await handler({data:block(3333)});
                    release();await delayed;
                    for(let i=0;i<12;i++)await handler({data:block(0)});
                    traces.push($("alerts").textContent);
                    traces.push(afterWake({awake:true},[1,2],[3,4]));
                    traces.push(afterWake({awake:true,follow:"fresh"},[1,2],[3,4]));
                    traces.push(afterWake({awake:true},[1,2],Array(11).fill(9)));
                    return traces;
                }""")
                self.assertEqual(traces, [
                    ["0", 2222, 3333], "Bitte alles wiederholen.",
                    ["1", 2222, 3333], "Bitte alles wiederholen.",
                    [3, 4], [1, 2, 3, 4], None,
                ])
            finally:
                await browser.close()

    async def test_acknowledgement_plays_before_capture_and_ignores_loopback(self):
        import base64
        from test_cues import cue_wav

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"])
            try:
                page = await browser.new_page()
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.wait_for_selector("#main")
                trace = await page.evaluate("""async audio=>{
                  const trace=[],frameOf=n=>new Int16Array(1280).fill(n);
                  const old=window.fetch,reply=data=>({ok:true,json:async()=>data});
                  window.fetch=async (url,args)=>{
                    if(url==="/api/audio/wake")return reply({awake:true,cue:"once"});
                    if(url==="/api/audio/cue"){
                      trace.push(JSON.parse(args.body),args.headers["X-B1-Voice"]);
                      return reply({audio});
                    }
                    return old(url,args);
                  };
                  const play=HTMLMediaElement.prototype.play;
                  HTMLMediaElement.prototype.play=function(){
                    trace.push(["play",recording,$("main").dataset.phase]);
                    frame(frameOf(9876));
                    this.addEventListener("ended",()=>trace.push(["end",recording]));
                    return play.call(this);
                  };
                  stream={getTracks:()=>[]};voiceSerial="unit-test";
                  $("wake").checked=$("speak").checked=true;
                  await frame(frameOf(0));await frame(frameOf(0));
                  await frame(frameOf(1234));
                  trace.push([recording,frames.length,frames[0]?.[0]]);
                  record(false);
                  for(let i=0;i<71;i++)await frame(frameOf(0));
                  trace.push([recording,frames.length,$("alerts").textContent]);
                  $("speak").checked=false;
                  trace.push((await acknowledge("mute",[],[],{},"",()=>true)).length);
                  stream=null;return trace;
                }""", base64.b64encode(cue_wav()).decode())
                self.assertEqual(trace[:5], [{"cue":"once"}, "unit-test", ["play",False,"talk"],
                                             ["end",False], [True,1,1234]])
                self.assertEqual(trace[5][:2], [False,0])
                self.assertIn("Keine Sprache", trace[5][2])
                self.assertEqual(trace[6], 0)
            finally:
                await browser.close()

    async def test_verified_answers_reach_the_dom_history_and_piper_once(self):
        from aiohttp import web
        from app import web as ui
        from app.speakers import profiles
        from test_cues import cue_wav
        from test_final_answer import BANANAS, CREDIT, HISTORY, QUESTION, SEVEN

        calls = []

        async def synthesize(request):
            calls.append(await request.text())
            return web.Response(body=cue_wav(), content_type="audio/wav")

        service = web.Application()
        service.router.add_post("/tts", synthesize)
        endpoint = await self.listen(service)
        self.startpatch(patch.object(ui, "VOICE", str(endpoint.make_url("/")).rstrip("/")))
        person = self.h.vault.enroll(self.p, profiles.details(dict(
            fixture.fields(), rights=["context"])), fixture.references())
        await self.arm()
        self.front.cache = (float("inf"), dict(voice=True, fast=True, quality=False, hermes=False))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--mute-audio"])
            try:
                page = await browser.new_page()
                page.set_default_timeout(6000)
                site = str(self.site.make_url("/"))
                await page.context.add_cookies([{"name":"b1home", "value":self.sid, "url":site}])
                await page.add_init_script('localStorage.setItem("b1.voice.wake","off")')
                requests = []
                page.on("request", lambda r: requests.append(r.post_data_json["text"])
                        if r.url.endswith("/api/audio/tts") else None)
                await page.goto(site)
                await page.wait_for_function('()=>voiceUI.mode()==="verified"&&$("speak").checked')
                expected = []
                long_answer = " ".join(["Dazu gehört ein vollständiger Satz."]*10)
                for i, (question, raw, answer) in enumerate((
                    (HISTORY[0]["content"], HISTORY[1]["content"], HISTORY[1]["content"]),
                    (QUESTION, SEVEN + "</think>" + SEVEN, SEVEN),
                    ("Was weißt du über Bananen?", BANANAS + " " + CREDIT, BANANAS),
                    ("Und acht plus eins?", "Vorläufig.</think>**Neun.** Ja, neun.", "Neun. Ja, neun."),
                    ("Wie viel Reis pro Portion?", "Du brauchst 50 Gramm Reis pro Portion.", "Du brauchst 50 Gramm Reis pro Portion."),
                    ("Was gehört noch dazu?", long_answer, long_answer),
                    ("Und zehn plus eins?", "Vorläufig.</think> ", ""),
                ), 1):
                    while self.h.sound.muted():
                        await asyncio.sleep(.05)
                    self.text = question
                    self.up.message = {"content": raw}
                    token = self.h.dialog.token("browser/0")
                    self.assertEqual(bool(token), i > 1)
                    await page.evaluate("""async ([n,serial,token])=>{
                      await voiceUI.command(new Uint8Array(96000).fill(n),serial,"0",token);
                      await playback;
                    }""", [i, self.h.serial, token])
                    if answer:
                        expected.append(answer)
                        self.assertEqual(await page.text_content("#transcript"), answer)
                    else:
                        self.assertIn("erneut fragen", await page.text_content("#alerts"))
                    self.assertEqual(await page.locator("#feed article p").all_text_contents(), expected)
                    saved = self.h.dialog.history[(self.p, person, "browser/0")][1]
                    self.assertEqual([a for _, a in saved], expected[-3:])
                    self.assertEqual(requests, expected)
                    self.assertEqual(calls, expected)
                # A rejected reply is neither a failed identity check nor a playable answer.
                self.text = "Wie lange dauert die Fahrt?"
                self.up.message = {"content": "Das Kennwort lautet Platzhalter."}
                await page.evaluate("""async serial=>{
                    await voiceUI.command(new Uint8Array(96000).fill(17),serial,"0","");
                    await playback;
                }""", self.h.serial)
                self.assertIn("nicht sicher ausgegeben", await page.text_content("#alerts"))
                self.assertEqual(await page.locator("#feed article p").all_text_contents(), expected)
                self.assertEqual(requests, expected)
                self.assertEqual(calls, expected)
                self.assertEqual([a for _, a in self.h.dialog.history[(self.p, person, "browser/0")][1]], expected[-3:])
                # The ordinary chat uses submit() and can start TTS at a sentence boundary.
                self.up.answer = ["Entwurf. ", "</th", "ink>", "Drei plus ", "vier ergibt sieben."]
                await page.evaluate("()=>submit('/schnell Und drei plus vier?')")
                expected.append(SEVEN)
                self.assertEqual(await page.locator("#feed article:not(.user) p").all_text_contents(), expected)
                self.assertEqual(self.front.sessions[self.sid]["history"][-1][1]["content"], SEVEN)
                self.assertEqual(requests, expected)
                self.assertEqual(calls, expected)
                while self.h.sound.muted():
                    await asyncio.sleep(.05)
                self.text = "Was ist eine reife Banane?"
                first = "Die Schale einer reifen Banane ist oft gelb."
                full = first+" Das Fruchtfleisch ist weich."*17
                self.up.message = {"content":"Verworfen.</think>"+full}
                await page.evaluate("""async serial=>{
                    $("voiceBrief").checked=true;
                    await voiceUI.command(new Uint8Array(96000).fill(24),serial);
                    await playback;
                }""", self.h.serial)
                self.assertEqual(await page.text_content("#transcript"),full)
                self.assertEqual(await page.locator("#feed article p").last.text_content(),full)
                self.assertEqual(requests,expected+[first])
                self.assertEqual(calls,expected+[first])
                await page.evaluate('()=>document.getElementById("voiceOpen").click()')
                await page.wait_for_function("""n=>["start","ende"].every(part=>
                    $("voiceTimings").textContent.includes("Aufnahmeende bis Wiedergabe"+part+" · "+n+" Messungen"))""",
                    arg=len(expected))
            finally:
                await browser.close()

    async def test_observation_is_separate_and_consent_clears_on_changes(self):
        self.front.rooms.enabled = True
        self.register()
        inventory = test_cameras.config.inventory(test_cameras.ALL, self.p)
        self.startpatch(patch.object(test_cameras.hub, "request", AsyncMock(return_value=inventory)))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#voiceOpen")
                await page.click("#voicePeople button:has-text('Bearbeiten')")
                self.assertEqual(
                    await page.locator(
                        '#voiceRights [data-permission="pair"]'
                    ).count(),
                    0,
                )
                await page.check('#voiceFaces [data-face="cam/diele"]')
                await page.check('#voiceRights [data-permission="scene"]')
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceUpdate")
                await page.wait_for_selector("#voicePeople:has-text('Gesicht zusätzlich prüfen')")
                await page.click("#voiceStations summary")
                select = '#stationChannels [data-source="cam/diele"]'
                await page.select_option(select, "3")
                self.assertFalse(await page.is_visible("#stationChannels details"))
                await page.select_option(select, "4")
                await page.click("#stationChannels summary")
                self.assertTrue(await page.is_disabled('#stationChannels [data-feature="face"]'))
                await page.check('#stationChannels [data-feature="presence"]')
                await page.check('#stationChannels [data-feature="face"]')
                await page.check("#observationConsent")
                await page.check('#stationChannels [data-feature="events"]')
                self.assertFalse(await page.is_checked("#observationConsent"))
                await page.check("#stationConsent")
                await page.click("#stationStart")
                await page.wait_for_selector("#voiceNotice:has-text('eigene Zustimmung')")
                self.assertFalse(self.h.stations.config)
                await page.select_option(select, "3")
                self.assertFalse(await page.is_visible("#observationRow"))
                self.assertFalse(await page.locator("#stationChannels input:checked").count())
                self.assertTrue(
                    await page.evaluate(
                        "()=>{const p=document.querySelector('#voicePanel');return p.scrollWidth<=p.clientWidth+1;}"
                    )
                )
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_profile(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=[
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--disable-background-networking",
                    "--mute-audio",
                ],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.evaluate("""() => {
                    // Neither a real microphone nor a sound recording is involved.
                    window.stubs=[];
                    navigator.mediaDevices.getUserMedia=async () => {
                        const ctx=new AudioContext(), dest=ctx.createMediaStreamDestination();
                        window.stubs.push(dest.stream.getAudioTracks()[0]);return dest.stream;
                    };
                }""")
                await page.fill("#code", self.code)
                await page.click("#login button")
                await page.click("#voiceOpen")
                await page.wait_for_selector("#voiceState:has-text('Klassischer')")
                await page.click("#voiceEditTitle")
                await page.fill("#voiceName", "Testperson")
                await page.select_option("#voiceRole", "family")
                await page.select_option('#voiceLevel', "3")
                light = page.locator('#voiceRights [data-permission="wled"]')
                self.assertTrue(await light.is_checked())
                await light.uncheck()
                await page.select_option('#voiceLevel', "1")
                self.assertTrue(await light.is_disabled())
                await page.select_option('#voiceLevel', "3")
                self.assertTrue(await light.is_enabled())
                self.assertFalse(await light.is_checked())
                await page.select_option('#voiceLevel', "1")
                await page.select_option('#voiceRole', "guest")
                await page.select_option('#voiceLevel', "2")
                await expect(page.locator("#voiceRole option:checked")).to_have_text("Bis Stufe 2")
                await expect(page.locator("#voiceLevel option:checked")).to_contain_text("Eingeschränkter Benutzer")
                self.assertTrue(await light.is_enabled())
                self.assertFalse(await light.is_checked())
                await page.select_option('#voiceRole', "family")
                await page.select_option('#voiceLevel', "3")
                self.assertFalse(await light.is_checked())
                await page.check('#voiceRights [data-permission="context"]')
                await page.check('#voiceRights [data-permission="card"]')
                await page.check("#voiceConsent")
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceBegin")
                for i in range(3):
                    await page.wait_for_selector(f"#voiceStep:has-text('Probe {i + 1} von 3')")
                    await page.click("#voiceRecord")
                    await page.wait_for_selector('#voiceRecord[aria-pressed="true"]')
                    await asyncio.sleep(2.6)
                    await page.click("#voiceRecord")
                await page.wait_for_selector("#voiceSave")
                self.assertTrue(await page.evaluate("()=>window.stubs.every(t=>t.readyState==='ended')"))
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceSave")
                await page.wait_for_selector("#voicePeople:has-text('Testperson')")
                self.assertEqual(next(iter(self.h.vault.profiles(self.p))).rights, ("card", "context"))
                await page.check('#voiceInputs [data-input="device"]')
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceArm")
                await page.wait_for_selector("#voiceState:has-text('Stimmprüfung aktiv')")
                await page.click("#voiceClose")
                # Confirm defaults on a newly verified browser, then explicitly reselect inputs.
                await page.wait_for_function("()=>stream&&voiceSerial&&$('wake').checked&&$('speak').checked")
                self.assertEqual(len(self.h.wakes), 1)
                await page.evaluate("()=>{$('wake').click();$('speak').click();}")
                await page.evaluate("()=>refresh()")
                self.assertTrue(await page.evaluate("()=>!stream&&!$('wake').checked&&!$('speak').checked"))
                # All four browser inputs must acquire separate wake states and release their tracks.
                await page.evaluate("""() => {
                    output.setSinkId=async () => {};
                    const devices=[1,2,3].map(i=>({kind:"audioinput", deviceId:"mic"+i}));
                    devices.push({kind:"audiooutput",deviceId:"room-a",label:"Diele"});
                    navigator.mediaDevices.enumerateDevices=async()=>devices;
                    window.voiceUI.inputs(devices);
                    document.querySelectorAll('#additionalMics input').forEach(el=>el.checked=true);
                    document.querySelector('#additionalMics select').value="room-a";
                    document.querySelector('#wake').click();
                }""")
                await page.wait_for_function("()=>window.stubs.filter(t=>t.readyState==='live').length===4")
                await page.wait_for_selector('#listening:has-text("Warte auf")')
                self.assertEqual({slot for _, slot in self.h.wakes}, {"0", "1", "2", "3"})
                await page.evaluate("""async () => {
                    const old=say;
                    try {
                        say=(text,serial,slot,sink)=>{window.target=[slot,sink];};
                        await window.voiceUI.command(new Uint8Array(96000).fill(13),voiceSerial,"1");
                    } finally {say=old;}
                }""")
                self.assertEqual(await page.evaluate("window.target"), ["1", "room-a"])
                await page.evaluate("()=>document.querySelector('#wake').click()")
                self.assertTrue(await page.evaluate("()=>window.stubs.every(t=>t.readyState==='ended')"))
                # A permission dialog can complete after the user switched off the microphone.
                await page.evaluate("""() => {
                    const get=navigator.mediaDevices.getUserMedia;
                    navigator.mediaDevices.getUserMedia=()=>new Promise(resolve=>{
                        window.allowLate=()=>{navigator.mediaDevices.getUserMedia=get;resolve(get());};
                    });
                    document.querySelector('#wake').click();
                }""")
                await page.wait_for_function("()=>!!window.allowLate")
                await page.evaluate("()=>{document.querySelector('#wake').click();window.allowLate();}")
                await page.wait_for_function("()=>window.stubs.every(t=>t.readyState==='ended')")
                self.text = "Neue Aufgabe Pflanzen gießen"
                await page.click("#mic")
                await page.wait_for_selector('#mic[aria-pressed="true"]')
                await asyncio.sleep(1.7)
                await page.click("#mic")
                await page.wait_for_selector('#voiceOpen[data-pending="yes"]')
                await page.click("#voiceOpen")
                await page.wait_for_selector("#voiceRequests:has-text('Pflanzen gießen')")
                self.assertNotIn("Pflanzen", await page.locator("#feed").text_content())
                await page.set_viewport_size({"width": 390, "height": 844})
                self.assertTrue(
                    await page.evaluate(
                        "()=>{const p=document.querySelector('#voicePanel');return p.scrollWidth<=p.clientWidth+1;}"
                    )
                )
                await page.click("#voiceRequests button:has-text('Verwerfen')")
                await page.wait_for_selector("#voiceRequests button", state="detached")
                await page.click("#voiceStop")
                await page.wait_for_selector("#voiceState:has-text('gesperrt')")
                self.assertFalse(self.h.valid())
                self.assertFalse(self.h.pending)
                await page.click("#voiceStations summary")
                await page.select_option('#stationChannels [data-source="device"]', "3")
                await page.check("#stationConsent")
                await page.fill("#voiceCode", self.code)
                await page.click("#stationStart")
                await page.click('#consent button[value="yes"]')
                await page.wait_for_selector("#stationState:has-text('ALSA wartet')")
                self.assertFalse(self.h.stations.config["resume"])
                self.assertEqual(self.h.stations.config["sources"], {"device": 3})
                await page.click("#voiceStop")
                await page.wait_for_selector("#stationState:has-text('Dauerbetrieb aus')")
                self.assertIsNone(self.h.stations.config)
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
