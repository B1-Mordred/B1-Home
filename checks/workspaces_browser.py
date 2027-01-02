"""All project workspaces, shortcuts and dialogs in an isolated Chromium session."""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import async_playwright, expect

from browser_roles import ordinary_browser

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_desk
import test_integration as integration
from app import authority, device_admin


AREAS = (
    "life world nodes inventory assistance controlCenter initiative flows eyes apps activity "
    "sources tasks tools scripts investigate control locations power rules"
).split()


class Browser(baseline.Browser):
    test_initiative = None

    async def test_project_sources(self):
        root = Path(self.temp.name) / "sources"
        root.mkdir()
        self.front.desk.files.root = root
        self.startpatch(patch("app.shelf.application", test_desk.decode))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(reduced_motion="reduce", timezone_id="Europe/Berlin")
                page.set_default_timeout(7000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await page.click('[data-panel="rules"]')
                await page.click("#rules details:has(#event) > summary")
                await page.fill("#timerBody", "Uhr prüfen")
                await page.fill("#startAt", "2027-03-28T02:30")
                await page.click("#addTimer")
                await expect(page.locator('#deskMessage[role="alert"]')).to_contain_text("Zeitumstellung")
                await expect(page.locator("#confirm")).not_to_be_visible()
                await page.fill("#startAt", "2027-10-31T02:30")
                await page.click("#addTimer")
                await expect(page.locator("#timerChoice")).to_be_visible()
                await expect(page.locator("#confirm")).not_to_be_visible()
                for index,utc in ((1,"00:30"),(2,"01:30")):
                    await page.select_option("#timerOccurrence", index=index)
                    await page.click("#addTimer")
                    await expect(page.locator("#preview")).to_contain_text(utc)
                    await page.click('#confirm button[value="no"]')
                    await expect(page.locator("#deskMessage")).to_have_text("Verworfen.")
                await page.fill("#startAt", "2027-03-28T03:30")
                await expect(page.locator("#timerChoice")).to_be_hidden()
                await page.click("#addTimer")
                await expect(page.locator("#preview")).to_contain_text("Lokale Zeit")
                await expect(page.locator("#preview")).to_contain_text("03:30")
                await page.click('#confirm button[value="no"]')
                await expect(page.locator("#deskMessage")).to_have_text("Verworfen.")
                await page.select_option("#event", "Dateiänderung")
                await page.select_option("#timerKind", "Projektfrage")
                await page.fill("#timerBody", "Was hat sich im Bauplan geändert?")
                await page.click("#addTimer")
                await expect(page.locator('#deskMessage[role="alert"]')).to_contain_text("Ordner freigeben")
                await expect(page.locator("#timerBody")).to_have_value("Was hat sich im Bauplan geändert?")
                await page.click('[data-panel="sources"]')
                await page.click("#indexToggle")
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#indexToggle")).to_have_text("Index entfernen")
                scans = []
                page.on("request", lambda r: scans.append(r) if r.url.endswith("/api/desk")
                        and r.method == "POST" and r.post_data_json.get("action") == "scan" else None)
                await page.set_input_files("#sourceFile", dict(name="Probe.md", mimeType="text/plain", buffer=b"Orion"))
                await page.click("#importSource")
                await page.click('#confirm button[value="no"]')
                await expect(page.locator("#deskMessage")).to_have_text("Verworfen.")
                self.assertFalse(scans)
                self.assertFalse((root / "Allgemein" / "Probe.md").exists())
                await page.click("#importSource")
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#deskMessage")).to_contain_text("Für die Suche eingelesen")
                await expect(page.locator("#docList")).to_contain_text("Probe.md")
                self.assertEqual(len(scans), 1)
                await page.set_input_files("#sourceFile", dict(name="Leer.pdf", mimeType="application/pdf", buffer=b"%PDF-broken"))
                with patch("app.shelf.application", side_effect=ValueError()):
                    await page.click("#importSource")
                    await page.click('#confirm button[value="yes"]')
                    await expect(page.locator("#deskMessage")).to_contain_text("Fehler beim Einlesen")
                await expect(page.locator("#docList")).to_contain_text("Leer.pdf")
                self.assertEqual(len(scans), 2)
                await page.click('[data-panel="rules"]')
                await page.click("#addTimer")
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#timerList strong")).to_have_text("Projektfrage · Aktiv")
                await page.click('[data-panel="sources"]')
                await page.click("#indexToggle")
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#indexToggle")).to_have_text("Ordner freigeben")
                await page.click('[data-panel="rules"]')
                await expect(page.locator("#timerList strong")).to_have_text("Projektfrage · Ausgesetzt")
                await expect(page.locator("#areaGuide")).to_contain_text("0 aktiv · 1 ausgesetzt")
                await expect(page.locator("#initTimer option").last).to_contain_text("Ausgesetzt")
                from app import programs
                desk, project = self.front.desk, "Allgemein"
                ident = programs.draft(desk.db, project, "Testskill", programs.rules("Zeilen sortieren"), "B\nA")
                with desk.db:
                    desk.db.execute("UPDATE programs SET status='aktiv' WHERE id=?", (ident,))
                    desk.db.execute("INSERT INTO program_rights VALUES(?,0,1,0)", (ident,))
                desk.schedule.add(project, dict(kind="Python", body="Probe", program=ident, due=3000000000, period=3600))
                with desk.db:
                    desk.db.execute("UPDATE program_rights SET timers=0 WHERE program=?", (ident,))
                await page.click("#deskReload")
                await expect(page.locator("#areaGuide")).to_contain_text("0 aktiv · 2 ausgesetzt")
                await expect(page.locator("#timerList")).to_contain_text("Programmfreigabe fehlt")
                await page.click('#timerList button:has-text("Testskill · v1 prüfen")')
                await expect(page.locator(f"#programVersion{ident}")).to_be_focused()
                self.assertFalse(await page.is_visible("#confirm"))
            finally:
                await browser.close()

    async def test_application_revocation_clears_source_and_desktop(self):
        desk = self.front.desk
        desk.files.root = Path(self.temp.name) / "revoked"
        desk.files.root.mkdir()
        desk.files.write("Allgemein", "Probe.txt", "Nur im Test", None)
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(9000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await page.evaluate("window.goWorkspace('apps')")
                await page.click("details:has(#newSource) > summary")
                await page.select_option("#appPath", "Probe.txt")
                await page.click("#readSource")
                await expect(page.locator("#newSource")).to_have_value("Nur im Test")
                await page.evaluate("()=>refresh()")
                await expect(page.locator("#newSource")).to_have_value("Nur im Test")
                await page.evaluate("""()=>{
                    desktopImage.src=document.createElement("canvas").toDataURL();
                    desktopImage.hidden=false;
                }""")
                desk.set_policy("Allgemein", 1, dict.fromkeys(authority.TOOLS, 1))
                await page.evaluate("()=>refresh()")
                await expect(page.locator("#desk")).to_be_hidden()
                await expect(page.locator("#newSource")).to_have_value("")
                self.assertTrue(await page.evaluate("desktopImage.hidden&&!desktopImage.hasAttribute('src')"))
            finally:
                await browser.close()

    async def test_code_login_and_project_change_ignore_late_status(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 0, dict.fromkeys(authority.TOOLS, 0))
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(reduced_motion="reduce", viewport=dict(width=390, height=844))
                page.set_default_timeout(8500)
                url = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("request", lambda r: errors.append("external")
                        if r.url.startswith("http") and not r.url.startswith(url) else None)
                delayed, release, sent = asyncio.Event(), asyncio.Event(), asyncio.Event()

                async def hold(route):
                    reply = await route.fetch()
                    delayed.set()
                    await release.wait()
                    try:
                        await route.fulfill(response=reply)
                    finally:
                        sent.set()

                await page.route("**/api/status", hold, times=1)
                await page.goto(url)
                await asyncio.wait_for(delayed.wait(), 6)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.wait_for_selector("#allStop")
                release.set()
                await asyncio.wait_for(sent.wait(), 6)
                await page.evaluate("refresh()")
                await page.click("#manageOpen")
                await expect(page.locator("#manageAdminLock")).to_contain_text("Systemadministrator")
                await page.click('[data-route="!manual"]')
                await expect(page.locator("#accessDevice")).to_be_visible()
                await expect(page.locator("#accessPurpose")).to_have_value("manual")
                await page.click("#manageOpen")
                await page.click("#manageProject")
                await page.fill("#scope", "Zweites")
                delayed.clear()
                release.clear()
                sent.clear()
                await page.route("**/api/knowledge", hold, times=1)
                try:
                    await page.click("#settings button")
                    await asyncio.wait_for(delayed.wait(), 6)
                    await page.evaluate("refresh()")
                finally:
                    release.set()
                await page.wait_for_function("() => settingsProject==='Zweites' && !$('scope').disabled")
                await page.click('#library form[method=dialog] button')
                await page.click("#manageOpen")
                await page.evaluate("refresh()")
                await expect(page.locator("#manageProject")).to_contain_text("Zweites")
                await expect(page.locator("#manageAdminLock")).to_be_visible()
                await page.click("#manageAdminLock")
                await expect(page.locator("#manageAdminLock")).to_be_hidden()
                await page.click('[data-route="nodes#deviceAdmin"]')
                await page.click("#systemUnlock summary")
                await page.fill("#systemCode", integration.secret("login"))
                await page.press("#systemCode", "Enter")
                await expect(page.locator("#deviceAdminTitle")).to_have_text("Systemadministrator")
                self.assertEqual(await page.input_value("#systemCode"), "")
                await page.reload()
                await page.wait_for_selector("#allStop")
                await page.click("#manageOpen")
                await expect(page.locator("#manageAdminLock")).to_be_hidden()
                self.assertEqual(desk.policy.view("Allgemein")["level"], 0)
                self.assertEqual(desk.policy.view("Zweites")["level"], 2)
                self.assertFalse(errors)
            finally:
                release.set()
                await browser.close()

    async def test_system_learning_at_zero(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 0, dict.fromkeys(authority.TOOLS, 0))
        limits = desk.policy.view("Allgemein")
        code = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(reduced_motion="reduce", viewport=dict(width=390, height=844))
                page.set_default_timeout(8500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", code)
                await page.click("#login button")
                await page.click("#manageOpen")
                await expect(page.locator("#manageAdminLock")).to_contain_text("Systemadministrator")
                await page.click('[data-route="@learning"]')
                await expect(page.locator("#learnStart")).to_be_hidden()
                await expect(page.locator("#learnSystem")).to_be_visible()
                await expect(page.locator("#learnSystemExpand")).to_be_hidden()

                async def confirm(button, yes=True):
                    await page.fill("#learnCode", code)
                    await page.click(button)
                    if button == "#learnSystemExpand" or not yes:
                        await expect(page.locator("#consent")).to_contain_text("Werkzeugstufe 0")
                    await page.click('#consent button[value="' + ("yes" if yes else "no") + '"]')
                    await expect(page.locator("#learnCode")).to_have_value("")

                await confirm("#learnSystem", False)
                await expect(page.locator("#learnGlobal")).to_contain_text("Bereit")
                await confirm("#learnSystem")
                await expect(page.locator("#learnGlobal")).to_contain_text("alle Projektstufen")
                await expect(page.locator("#learningIndicator")).to_contain_text("ganz B1")
                await expect(page.locator("#learnState")).to_contain_text("Systemweit aktiv")
                self.assertTrue(await page.evaluate("""async () => {
                    const r=await api("chat",{prompt:"Warum ist der Himmel blau?",source:"typed",skipAutoSearch:true});
                    await r.text();
                    return r.ok;
                }"""))
                await page.click("#learnRefresh")
                await expect(page.locator("#learnState")).to_contain_text("1 Beitrag im laufenden Zeitraum")
                await expect(page.locator("#learnState")).to_contain_text("Browsersprache braucht")
                await confirm("#learnSystemReport")
                await expect(page.locator("#learnReport")).to_contain_text("1 Vorgang · 1 Dialogpaar")
                await expect(page.locator("#learnPairs")).to_contain_text("Warum ist der Himmel blau?")
                await confirm("#learnSystem")
                await expect(page.locator("#learnGlobal")).to_contain_text("Pausiert")
                await expect(page.locator("#learnReport")).to_be_empty()

                # An earlier browser confirmed only the original, level-dependent scope.
                await page.evaluate("""async code => {
                    const s=(await (await api("status")).json()).dialogLearning;
                    await api("desk",{action:"dialogLearning",project:s.project,verb:"systemStart",
                        code,revision:s.master.revision,confirm:true});
                    await refresh();
                }""", code)
                await expect(page.locator("#learnGlobal")).to_contain_text("bisherige Freigabe")
                await expect(page.locator("#learnReach")).to_contain_text("Erst nach bestätigter Erweiterung")
                await expect(page.locator("#learnSystemReport")).to_be_hidden()
                await confirm("#learnSystemExpand", False)
                await expect(page.locator("#learnState")).to_contain_text("Erfassung hier gesperrt")
                await expect(page.locator("#learnReach")).to_contain_text("Erst nach bestätigter Erweiterung")
                await confirm("#learnSystemExpand")
                await expect(page.locator("#learnGlobal")).to_contain_text("alle Projektstufen")
                await expect(page.locator("#learnReach")).to_contain_text("alle Nutzer und Projekte")
                await expect(page.locator("#learnSystemExpand")).to_be_hidden()
                with desk.db:
                    desk.db.execute("UPDATE dialog_system SET reminded=reminded-90000")
                await page.evaluate("""async () => {
                    const r=await api("chat",{prompt:"Warum ist der Himmel blau?",source:"typed",skipAutoSearch:true});
                    await r.text();
                    await refresh();
                }""")
                await expect(page.locator("#learnState")).to_contain_text("1 Beitrag")
                await expect(page.locator("#learningInfo")).to_contain_text("1 Beitrag")
                await confirm("#learnSystemReport")
                await expect(page.locator("#learnReport")).to_contain_text("systemweiter Lauf")
                self.assertFalse(await page.evaluate("$('learningAck').hidden"))
                await page.click("#manageOpen")
                await page.evaluate("""() => {
                    const real=api;
                    let release;
                    const held=new Promise(resolve=>release=resolve);
                    api=async (path,...args)=>{
                        const reply=await real(path,...args);
                        if(path==="status")await held;
                        return reply;
                    };
                    window.releaseStatus=()=>{api=real;release();delete window.releaseStatus;};
                }""")
                try:
                    await page.click("#manageAdminLock")
                    await expect(page.locator("#learnReport")).to_be_empty()
                    await expect(page.locator("#learnSystemReport")).to_be_hidden()
                    await expect(page.locator("#learnSystem")).to_be_hidden()
                    await expect(page.locator("#learnState")).not_to_contain_text("1 Beitrag")
                    await expect(page.locator("#learningInfo")).not_to_contain_text("1 Beitrag")
                    await expect(page.locator("#learningInfo")).to_contain_text("Systemweit aktiv")
                    self.assertTrue(await page.evaluate("$('learningAck').hidden && $('learnAuth').hidden"))
                finally:
                    await page.evaluate("window.releaseStatus()")
                await page.evaluate("refresh()")
                await expect(page.locator("#learnState")).not_to_contain_text("1 Beitrag")

                # The status that reports the end of the role also contains the new public state.
                await page.close()
                page = await browser.new_page(reduced_motion="reduce", viewport=dict(width=390, height=844))
                page.set_default_timeout(8500)
                # Control the status poll in this page only. An unrelated later poll
                # must neither supersede our read nor repair a missing update.
                await page.add_init_script("""{
                    const repeat = window.setInterval.bind(window);
                    window.setInterval = (fn, delay, ...args) => {
                        if (fn === window.refresh && delay === 6000) {
                            window.testStatusPoll = fn;
                            window.setInterval = repeat;
                            return 0;
                        }
                        return repeat(fn, delay, ...args);
                    };
                }""")
                await page.goto(str(self.site.make_url("/")))
                self.assertTrue(await page.evaluate("window.testStatusPoll === refresh"))
                await page.fill("#code", code)
                await page.click("#login button")
                await page.click("#manageOpen")
                await page.click('[data-route="@learning"]')
                await page.evaluate("refresh()")
                await expect(page.locator("#learnState")).to_contain_text("1 Beitrag")
                await expect(page.locator("#learnGlobal")).to_contain_text("Systemweit eingeschaltet")
                for session in self.front.sessions.values():
                    device_admin.end(session)
                with desk.db:
                    desk.db.execute("UPDATE dialog_master SET enabled=0 WHERE id=1")
                # Trigger overlapping reads deliberately. Only the newest reply may render.
                state = await page.evaluate("""async () => {
                    await Promise.all([refresh(), window.testStatusPoll()]);
                    return $("learnGlobal").textContent;
                }""")
                self.assertIn("Pausiert", state)
                self.assertNotIn("1 Beitrag", await page.text_content("#learningInfo"))
                self.assertTrue(await page.evaluate("$('learningAck').hidden && $('learnSystem').hidden"))
                self.assertEqual(desk.policy.view("Allgemein"), limits)
            finally:
                await browser.close()

    async def test_management(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        desk.world.displays.enabled = desk.nodes.enabled = True
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(6200)
                url = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: errors.append("external") if r.url.startswith("http") and not r.url.startswith(url) else None)
                await page.goto(url)
                await expect(page.locator("#manageOpen")).to_be_hidden()
                code = integration.secret("login")
                await page.fill("#code", code)
                await page.click("#login button")
                await ordinary_browser(page)
                await page.wait_for_selector("#allStop")
                await page.click("#manageOpen")
                await expect(page.locator("#manageSearch")).to_be_focused()
                for w, h in ((320, 620), (390, 844), (700, 360), (1280, 900)):
                    await page.set_viewport_size(dict(width=w, height=h))
                    self.assertTrue(await page.evaluate("""() => {
                      const bar=$('topline'), items=[...bar.children].filter(e=>e.getClientRects().length);
                      return items.every(e=>e.getBoundingClientRect().right<=innerWidth+1)&&
                        ['management','manageResults'].every(id=>$(id).scrollWidth<=$(id).clientWidth+1)&&
                        [...$('manageResults').querySelectorAll('button:not([hidden])')].every(b=>
                          b.scrollHeight<=b.clientHeight+1&&b.scrollWidth<=b.clientWidth+1)&&
                        $('manageStop').getBoundingClientRect().height>0;
                    }"""), w)
                for term,route in (("Tuya","nodes#tyPanel"),("Shelly","nodes#shPanel"),
                                   ("Material und Bestand","inventory#invMaterials"),
                                   ("Inventarwerkstatt","inventory#invWorkbench")):
                    await page.fill("#manageSearch",term)
                    await page.click(f'[data-route="{route}"]')
                    await expect(page.locator("#manageHint")).to_be_focused()
                    await expect(page.locator("#manageHint")).to_contain_text(term)
                    await page.click("#manageOpen")
                await page.click('#manageTabs button:has-text("Geräte und Räume")')
                for term in ("Gerätefreigabe", "Bedienfreigabe", "Fernseher", "TV", "bedienen"):
                    await page.fill("#manageSearch", term)
                    await expect(page.locator('[data-route="!manual"]')).to_be_visible()
                await page.fill("#manageSearch", "Projektstufe")
                await page.click("#manageElsewhere")
                await expect(page.locator("#manageSearch")).to_have_value("Projektstufe")
                await expect(page.locator('[data-route="@autonomy"]')).to_be_visible()
                await page.click('#manageTabs button:has-text("Inventar")')
                await page.fill("#manageSearch", "kein ergebnis hier")
                await expect(page.locator("#manageEmpty")).to_be_visible()
                await page.click("#manageAll")
                await page.fill("#manageSearch", "Lagerorte")
                await page.press("#manageSearch", "Enter")
                await expect(page.locator("#invSearch")).to_be_focused()
                await page.click("#manageOpen")
                await expect(page.locator("#manageSearch")).to_have_value("Lagerorte")
                await page.fill("#manageSearch", "")
                await page.click('[data-route="world#worldTerminals"]')
                await expect(page.locator("#worldTerminals > summary")).to_be_focused()
                await page.click("#manageOpen")
                await page.click('[data-route="@rights"]')
                await expect(page.locator("#voicePanel")).to_be_visible()
                await page.keyboard.press("Escape")
                await expect(page.locator("#management")).to_be_visible()
                await page.click('[data-route="@learning"]')
                await expect(page.locator("#learnGlobal")).to_contain_text("Bereit")
                await page.fill("#learnCode", code)
                await page.click("#learnToggle")
                await page.click('#consent button[value="no"]')
                await expect(page.locator("#learnCode")).to_have_value("")
                await expect(page.locator("#learnGlobal")).to_contain_text("Bereit")
                for state in ("Pausiert", "Bereit"):
                    await page.fill("#learnCode", code)
                    await page.click("#learnToggle")
                    await page.click('#consent button[value="yes"]')
                    await expect(page.locator("#learnGlobal")).to_contain_text(state)
                    await expect(page.locator("#learnCode")).to_have_value("")
                    if state == "Pausiert":
                        await expect(page.locator("#learnStart")).to_be_hidden()
                # Delay a completed detail read past a change from another tab.
                await page.evaluate("""async code=>{
                  const real=api;
                  const previous=(await (await real("status")).json()).dialogLearning;
                  let unblock, ready;
                  const hold=new Promise(r=>unblock=r),started=new Promise(r=>ready=r);
                  api=async(path,args,...rest)=>{
                    const reply=await real(path,args,...rest);
                    if(path!=="desk"||args?.verb!=="status"||args.action!=="dialogLearning")return reply;
                    const snapshot=await reply.json();
                    ready();
                    await hold;
                    return {json:async()=>snapshot};
                  };
                  try{
                    $("learnRefresh").click();
                    await started;
                    await real("desk",{action:"dialogLearning",verb:"master",project:previous.project,
                        enabled:false,revision:previous.master.revision,confirm:true,code});
                    await refresh();
                    if(!$("learnToggle").textContent.includes("fortsetzen"))throw Error("Poll fehlte");
                  }finally{
                    api=real;unblock();
                  }
                  await new Promise(resolve=>requestAnimationFrame(resolve));
                }""", code)
                self.assertIn("Pausiert", await page.text_content("#learnGlobal"))
                await page.fill("#learnCode", code)
                await page.click("#learnToggle")
                await page.click('#consent button[value="yes"]')
                await expect(page.locator("#learnGlobal")).to_contain_text("Bereit")
                await expect(page.locator("#learnStart")).to_be_visible()
                await page.fill("#learnCode",code)
                await page.click("#learnSystem")
                await page.click('#consent button[value="no"]')
                await expect(page.locator("#learnCode")).to_have_value("")
                for label in ("Systemweit eingeschaltet","Pausiert"):
                    await page.fill("#learnCode",code)
                    await page.click("#learnSystem")
                    await page.click('#consent button[value="yes"]')
                    await expect(page.locator("#learnGlobal")).to_contain_text(label)
                    await expect(page.locator("#learnCode")).to_have_value("")
                    if label=="Systemweit eingeschaltet":
                        await expect(page.locator("#learnToggle")).to_be_hidden()
                        await expect(page.locator("#learnStart")).to_be_hidden()
                        await expect(page.locator("#learningIndicator")).to_contain_text("ganz B1")
                        await expect(page.locator("#learningStop")).to_be_hidden()
                        await page.fill("#learnCode",code)
                        await page.click("#learnSystemReport")
                        await page.click('#consent button[value="yes"]')
                        await expect(page.locator("#learnReport")).to_contain_text("systemweiter Lauf")
                        await page.click("#manageOpen")
                        await expect(page.locator('[data-route="@learning"]')).to_contain_text("Systemweit aktiv")
                        await page.click('[data-route="@learning"]')
                        await page.evaluate("""async()=>{
                          const d=(await (await api("status")).json()).dialogLearning;
                          dialogLearning.status({...d,speechHint:["nano"]},dialogLearning.revision());
                          if(!$("learnState").textContent.includes("Cohere Nano"))throw Error("Zweitmodellhinweis fehlt");
                        }""")
                await page.fill("#learnCode",code)
                await page.click("#learnToggle")
                await page.click('#consent button[value="yes"]')
                await expect(page.locator("#learnGlobal")).to_contain_text("Bereit")
                await page.click("#manageOpen")
                await page.click("#manageProject")
                await page.fill("#scope", "Zweites")
                await page.click("#settings button")
                await page.wait_for_function("() => settingsProject==='Zweites' && !$('scope').disabled")
                await page.click('#library form[method=dialog] button')
                await page.click("#manageOpen")
                await expect(page.locator("#manageProject")).to_contain_text("Zweites")
                await expect(page.locator('[data-route="nodes#deviceSetup"]')).to_have_attribute("aria-disabled", "true")
                await page.click('[data-route="!manual"]')
                await page.wait_for_selector('#desk[data-section="nodes"]')
                self.assertTrue(await page.is_visible("#accessUnavailable"))
                await expect(page.locator("#accessUnavailable")).to_be_focused()
                await expect(page.locator("#accessReason")).to_contain_text("Projektstufe 2")
                await expect(page.locator("#accessReason")).to_contain_text("Projektstufe 4")
                await page.click("#accessCheck")
                await expect(page.locator("#projectLevel")).to_have_value("2")
                desk.set_policy("Zweites",0,dict.fromkeys(authority.TOOLS,3))
                await page.evaluate("refresh()")
                await expect(page.locator("#limits")).to_contain_text("Aktiv · 0")
                await page.click("#manageOpen")
                await page.fill("#manageSearch","Projektstufe")
                await expect(page.locator('[data-route="@autonomy"]')).to_contain_text("Projektstufe 0")
                await page.fill("#manageSearch","Gerätefreigabe")
                await page.press("#manageSearch","Enter")
                await expect(page.locator("#accessReason")).to_contain_text("Projektstufe 0")
                await expect(page.locator("#accessReason")).not_to_contain_text("Notstopp aktiv")
                await page.click("#manageOpen")
                await page.click("#manageProject")
                await page.check("#private")
                await page.click("#settings button")
                await page.wait_for_function("() => $('manageOpen').hidden === false && settingsBase.private")
                await page.click('#library form[method=dialog] button')
                await page.click("#manageOpen")
                await expect(page.locator("#manageProject")).to_have_text("Privatmodus")
                await expect(page.locator('[data-route="@learning"]')).to_have_attribute("aria-disabled", "true")
                await page.click("#manageStop")
                await expect(page.locator("#allStop")).to_have_text("Stopp aktiv")
                await page.click("#manageOpen")
                await page.fill("#manageSearch", "Gerät")
                self.front.sessions.clear()
                await page.evaluate("refresh()")
                await expect(page.locator("#management")).to_be_hidden()
                await expect(page.locator("#manageSearch")).to_have_value("")
                await expect(page.locator("#manageOpen")).to_be_hidden()
                self.assertEqual(errors, [])
            finally:
                await browser.close()

    async def test_console(self):
        desk = self.front.desk
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        desk.world.displays.enabled = desk.nodes.enabled = True
        errors = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(9000)
                url = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") and not r.url.startswith(url) else None)
                await page.goto(url)
                await page.wait_for_function("""() => {
                    const c=document.querySelector('#gateWave');
                    return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v>0);
                }""")
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                await expect(page.locator("[data-product]")).to_have_text(["JARVIS 14.5"] * 8)
                await page.reload()
                await expect(page.locator("[data-product]")).to_have_text(["JARVIS 14.5"] * 8)
                await page.click("#work")
                await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                for area, name in (("tasks", "planList"), ("rules", "timerList"), ("scripts", "catalog")):
                    await page.evaluate("id=>window.goWorkspace(id)", area)
                    link = page.locator('#areaGuide button[aria-controls="'+name+'Region"]')
                    region = page.locator("#"+name+"Region")
                    await expect(link).to_be_visible()
                    for size in (0, 1, 3):
                        await page.locator("#"+name).evaluate("""(list,n)=>{
                            list.replaceChildren(...Array.from({length:n},()=>{
                                const item=document.createElement("button");
                                item.textContent="Eintrag";
                                return item;
                            }));
                        }""", size)
                        for key in ("Enter", "Space"):
                            await link.press(key)
                            await expect(region).to_be_focused()
                            self.assertTrue(await region.evaluate("""r=>r.offsetHeight>0 &&
                                r.getAttribute('aria-label') && getComputedStyle(r).outlineStyle==='solid'"""))
                            self.assertEqual(await region.locator(".emptyHint").is_visible(), not size)
                            if size:
                                await page.keyboard.press("Tab")
                                await expect(region.locator("button").first).to_be_focused()
                            self.assertFalse(await page.is_visible("#confirm"))
                    await page.locator("#"+name).evaluate("list=>list.replaceChildren()")
                for width, height in ((1440, 900), (390, 844), (320, 680)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    for ident in AREAS:
                        with self.subTest(width=width, area=ident):
                            # Use the same entry point as navigation by speech.
                            await page.evaluate("id=>window.goWorkspace(id)", ident)
                            await page.wait_for_selector('#desk[data-section="'+ident+'"] #areaGuide svg[aria-label]')
                            await page.wait_for_selector("#areaGuide .areaLinks button")
                            self.assertTrue(await page.is_visible("#"+ident))
                            self.assertTrue(await page.locator("#desk").evaluate("d=>d.scrollWidth<=d.clientWidth+1"))
                            self.assertFalse(await page.is_visible("#confirm"))
                await page.evaluate("window.goWorkspace('flows')")
                caption = page.locator("#areaGuide .areaCaption strong")
                await expect(caption).to_have_text("Ablauf entwerfen")
                await page.click("#flows details:has(#reportName) > summary")
                for count, phrase in enumerate(("1 Schritt", "2 Schritte"), 1):
                    await page.fill("#reportName", "Bericht "+str(count))
                    await page.fill("#reportBody", "Probe")
                    await page.click("#addReport")
                    await expect(caption).to_have_text(phrase+" im Entwurf")
                for _ in range(2):
                    await page.locator("#flowRows").get_by_text("Entfernen", exact=True).last.click()
                await expect(caption).to_have_text("Ablauf entwerfen")
                for width in (320, 360, 375, 390, 412, 430, 480, 768, 1024):
                    await page.set_viewport_size(dict(width=width, height=820))
                    for expanded in (False, True):
                        with self.subTest(width=width, expanded=expanded):
                            layout = await page.evaluate("""expanded=>{
                                for(const d of flows.querySelectorAll('details'))d.open=expanded||d===partsPanel;
                                const labels=[...outputTypes.querySelectorAll('label')];
                                return [desk.scrollWidth<=desk.clientWidth+1, labels.length,
                                  labels.every(n=>n.clientWidth>=n.scrollWidth-1&&n.clientHeight>=40)];
                            }""", expanded)
                            self.assertEqual(layout, [True, 9, True])
                desk.files.root = Path(self.temp.name) / "groups"
                desk.files.root.mkdir()
                for path, phrase, app_count in (
                    (None, "0 Dateien · 0 Gruppen", "0 Projektdateien"),
                    ("a.txt", "1 Datei · 1 Gruppe", "1 Projektdatei"),
                    ("b.txt", "2 Dateien · 1 Gruppe", "2 Projektdateien"),
                    ("c.md", "3 Dateien · 2 Gruppen", "3 Projektdateien"),
                ):
                    if path:
                        desk.files.write("Allgemein", path, "Probe", None)
                    await page.evaluate("window.goWorkspace('tools')")
                    await page.click("#deskReload")
                    # An empty project's caption may already match before the reload completes.
                    await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
                    await expect(caption).to_have_text(phrase)
                    await page.evaluate("window.goWorkspace('apps')")
                    await expect(caption).to_have_text(app_count)
                    await page.evaluate("window.goWorkspace('tasks')")
                await page.evaluate("window.goWorkspace('partner')")
                await expect(page.locator("#studioStatus[data-state=empty]")).to_be_visible()
                for width, height in ((1440, 920), (1024, 728), (844, 390), (390, 844), (320, 680)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    for tab in ("labModel", "labLearn", "labMemory", "labMetrics"):
                        with self.subTest(width=width, tab=tab):
                            await page.click('[data-tab="'+tab+'"]')
                            await expect(page.locator("#labGuide svg[aria-label]")).to_be_visible()
                            self.assertTrue(await page.evaluate("desk.scrollWidth<=desk.clientWidth+1"))
                            self.assertFalse(await page.is_visible("#confirm"))
                await page.click('[data-tab="labModel"]')
                await page.click('#labGuide button[aria-controls="labCadFile"]')
                await expect(page.locator("#labCadFile")).to_be_focused()
                self.assertTrue(await page.evaluate("desk.scrollWidth<=desk.clientWidth+1"))
                await page.click('[data-panel="control"]')
                controls = page.locator("#caps select")
                before = await controls.evaluate_all("rows=>rows.map(r=>[r.dataset.tool,r.value])")
                self.assertGreater(len(before), 1)
                await controls.first.select_option("1")
                await page.fill("#capFilter", "xxx-kein-treffer")
                await expect(page.locator("#caps select:visible")).to_have_count(0)
                await expect(page.locator("#caps + .emptyHint")).to_be_visible()
                await expect(page.locator("#areaGuide")).to_contain_text("1 ausgeblendet")
                before[0][1] = "1"
                self.assertEqual(await controls.evaluate_all("rows=>rows.map(r=>[r.dataset.tool,r.value])"), before)
                await page.select_option("#projectLevel", "1")
                await expect(page.locator("#areaGuide .big")).to_have_text("1")
                self.assertIn("4", await page.inner_text("#limits"))
                await page.fill("#ownerCode",integration.secret("login"))
                await page.click("#applyCaps")
                await expect(page.locator("#confirm")).to_be_visible()
                await expect(page.locator("#projectLevel")).to_be_disabled()
                await expect(controls.first).to_be_disabled()
                await page.click('#confirm button[value="no"]')
                await expect(page.locator("#projectLevel")).to_be_enabled()
                await expect(controls.first).to_be_enabled()
                await page.click("#deskReload")
                await expect(page.locator("#desk")).to_have_attribute("aria-busy","false")
                self.assertEqual(await page.input_value("#projectLevel"),"1")
                self.assertEqual(await controls.evaluate_all("rows=>rows.map(r=>[r.dataset.tool,r.value])"),before)
                desk.set_policy("Allgemein",0,dict.fromkeys(authority.TOOLS,4))
                await page.evaluate("refresh()")
                await expect(page.locator("#limits")).to_contain_text("Aktiv · 0")
                await expect(page.locator("#caps small").first).to_contain_text("Wirksam 0")
                self.assertEqual(await page.input_value("#projectLevel"),"1")
                await page.click("#discardCaps")
                await expect(page.locator("#projectLevel")).to_have_value("0")
                desk.set_policy("Allgemein",4,dict.fromkeys(authority.TOOLS,4))
                await page.evaluate("refresh()")
                await expect(page.locator("#limits")).to_contain_text("Aktiv · 4")
                await expect(page.locator("#projectLevel")).to_have_value("4")
                await page.click('[data-panel="power"]')
                self.assertEqual(await page.input_value("#capFilter"), "")
                await page.locator("#areaGuide").get_by_role("button", name="Lernmodus").click()
                await expect(page.locator("#dialogLearning > summary")).to_be_focused()
                self.assertTrue(await page.locator("#dialogLearning").evaluate("d=>d.open"))
                await page.click("#deskOverview")
                self.assertEqual(await page.text_content("#areaGuide"), "")
                await page.click("#prefs")
                await page.click("#knowledge")
                await page.click('#mindLinks [aria-controls="fact"]')
                await expect(page.locator("#fact")).to_be_focused()
                await page.keyboard.press("Escape")
                await page.click("#voiceOpen")
                await check_voice_jumps(page)
                await page.click('#voiceLinks [aria-controls="voiceDiagnostics"]')
                await expect(page.locator("#voiceDiagnostics summary")).to_be_focused()
                await page.keyboard.press("Escape")
                await page.click("#memory > summary")
                await page.fill("#body", "Lokaler Test")
                await page.click("#notes button")
                await expect(page.locator("#preview")).to_have_text("Lokaler Test")
                await page.keyboard.press("Escape")
                self.assertEqual(await page.input_value("#body"), "Lokaler Test")
                await page.click("#logout")
                await page.wait_for_selector("#gateWave")
                self.assertFalse(errors, errors)
            finally:
                await browser.close()


async def check_voice_jumps(page):
    original=page.viewport_size
    for width,height in ((320,688),(340,844),(360,844),(390,844),(480,844),(844,390)):
        await page.set_viewport_size(dict(width=width,height=height))
        await page.evaluate('()=>$("voiceScope").textContent="Testprojekt mit langem Namen und großen Bedientasten"')
        links=page.locator("#voiceLinks button:visible")
        count=await links.count()
        assert count>=2
        await links.first.focus()
        opened=await page.locator("#voicePanel details[open]").count()
        for key,indices in (("Tab",range(1,count)),("Shift+Tab",range(count-2,-1,-1))):
            for index in indices:
                await page.keyboard.press(key)
                await expect(links.nth(index)).to_be_focused()
                assert await links.nth(index).evaluate("""button=>{
                    const r=button.getBoundingClientRect(),p=button.parentElement.getBoundingClientRect();
                    return r.left>=p.left-1&&r.right<=p.right+1;
                }""")
                assert await page.locator("#voicePanel details[open]").count()==opened
        for target in ("voiceEdit","voiceStations","voiceDiagnostics"):
            jump=page.locator(f'#voiceLinks [aria-controls="{target}"]')
            if not await jump.is_visible():
                continue
            await jump.click()
            await page.wait_for_function("""id=>{
              const s=$(id).querySelector('summary'), rect=s.getBoundingClientRect();
              const d=$("voicePanel").getBoundingClientRect(), header=$("voicePanel").querySelector(".bar");
              const top=getComputedStyle(header).position==="sticky"?header.getBoundingClientRect().bottom:d.top;
              const hit=document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2);
              return document.activeElement===s && rect.top>=top && rect.bottom<d.bottom && s.contains(hit);
            }""",arg=target)
            await page.keyboard.press("Enter")
        await page.locator("#voicePanel").evaluate("panel=>panel.scrollTop=0")
        await expect(page.locator("#voiceStop")).to_be_in_viewport()
        await expect(page.locator("#voiceClose")).to_be_in_viewport()
    await page.set_viewport_size(original)


if __name__ == "__main__":
    unittest.main()
