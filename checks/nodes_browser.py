"""Chromium · owner setup with simulated serial device, no external traffic."""

import asyncio
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from playwright.async_api import async_playwright, expect

from browser_roles import ordinary_browser

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration


class Browser(baseline.Browser):
    test_initiative = None

    async def check_assignment_fields(self, page):
        original = page.viewport_size
        for width in (320, 390, 768, 1380):
            await page.set_viewport_size(dict(width=width, height=844))
            self.assertTrue(await page.eval_on_selector("#discoveryEdit", """box => {
                const fields = [...box.querySelectorAll("input,select")].filter(e => e.offsetWidth);
                const last = Math.max(...fields.map(e => e.getBoundingClientRect().bottom));
                const buttons = [...box.querySelectorAll("button")].filter(e => e.offsetWidth);
                return box.scrollWidth <= box.clientWidth + 1 && fields.length >= 3 &&
                    fields.every(e => e.clientWidth >= 145 && e.scrollWidth <= e.clientWidth + 1) &&
                    buttons.length && buttons.every(b => b.getBoundingClientRect().top >= last);
            }"""), width)
        await page.set_viewport_size(original)

    async def check_recovery(self, page):
        from app.nodes import catalog
        desk, project = self.front.desk, "Allgemein"
        tools = dict(nodes=4, home=4, firmware=4)
        desk.set_policy(project, 4, tools)
        device, = desk.nodes.devices(project)
        device["cap"] = 4
        previous, current = "a"*32, "b"*32

        def image(version, tested):
            manifest = dict(version=version, sha=version*2, stamp=1, size=8192,
                            **{k: device[k] for k in ("spec", "device", "binding")})
            desk.db.execute("INSERT OR REPLACE INTO node_releases VALUES(?,?,?,?,?)",
                            (project, device["device"], version, catalog.dump(manifest), tested))

        async def refresh():
            await page.click("#deskReload")
            await page.wait_for_selector("#deskReload:not([aria-disabled])")

        async def open_after_policy_change():
            # The normal status poll closes a scoped view when its policy epoch changes.
            # Exercise that revocation before interacting with the new project state.
            await page.evaluate("()=>refresh()")
            await expect(page.locator("#desk")).to_be_hidden()
            await page.click("#work")
            await page.click("#nodesNav")
            await page.evaluate('()=>$("nodeFlashPanel").open=true')
            await page.evaluate("()=>refresh()")
            await expect(page.locator("#deskReload")).to_be_visible()
            await refresh()

        with desk.db:
            desk.nodes.save(device)
            image(current, False)
        await open_after_policy_change()
        await expect(page.locator("#nodeRecoverHint")).to_contain_text("Keine aktive")
        for id in ("nodeRollback", "nodeRecover"):
            self.assertTrue(await page.is_disabled("#"+id))
        await page.check("#nodeErase")
        await page.click("#nodeFlash")
        await page.click('#confirm button[value="no"]')
        await expect(page.locator("#deskMessage")).to_contain_text("Verworfen")
        with desk.db:
            device["active"] = previous
            desk.nodes.save(device)
            image(previous, False)
        await refresh()
        await expect(page.locator("#nodeVersion option")).to_have_count(2)
        self.assertTrue(await page.is_disabled("#nodeRecover"))
        with desk.db:
            image(previous, True)
        await refresh()
        await page.select_option("#nodeVersion", current)
        await page.check("#nodeRecover")
        await page.select_option("#nodeVersion", previous)
        self.assertTrue(await page.is_disabled("#nodeRecover"))
        self.assertFalse(await page.is_checked("#nodeRecover"))
        await page.select_option("#nodeVersion", current)
        await page.check("#nodeRecover")
        desk.set_policy(project, 4, dict(tools, firmware=3))
        await open_after_policy_change()
        await page.select_option("#nodeVersion", current)
        await expect(page.locator("#nodeRecoverHint")).to_contain_text("Stufe 4")
        self.assertTrue(await page.is_disabled("#nodeRecover"))
        self.assertFalse(await page.is_checked("#nodeRecover"))
        self.assertFalse(desk.nodes.jobs)
        self.assertFalse(any(c.args[:2] == ("usb", "flash") for c in desk.nodes.call.await_args_list))

    async def check_visuals(self, page):
        from app.discovery.directory import TYPES
        from app.discovery.visuals import OPTIONS

        variants = {key: title for group in OPTIONS.values() for key, title in group.items()}
        assert await page.evaluate(
            """async ([classes, variants])=>{
              const worker=new Worker("/model.js");
              try{
                for(const kind of classes){
                  const icon=deviceArt.icon({kind});
                  if(deviceArt.model({kind})!==kind||!icon.querySelector('path[d]'))return false;
                }
                for(const [visual,title] of Object.entries(variants)){
                  if(deviceArt.model({visual})!==visual||deviceArt.label({visual})!==title)throw Error(visual);
                }
                if(deviceArt.model({kind:"constructor",visual:"toString"})!=="other")return false;
                for(const key of [...classes,...Object.keys(variants)]){
                  const parts=deviceModels[key]();
                  if(parts.length<2||parts.some(p=>!p.name))return false;
                  const frame=await new Promise((ok,fail)=>{
                    worker.onmessage=e=>ok(e.data);worker.onerror=fail;
                    worker.postMessage({parts,part:0,turn:-.51,tilt:.32,width:112,height:90,hologram:true});
                  });
                  if(frame.ids.filter(p=>p!==255).length<50||!frame.centres.flat().every(Number.isFinite))
                    throw Error(key);
                }
                return true;
              }finally{worker.terminate();}
            }""",
            [list(TYPES), variants],
        )

    async def test_settings_write_across_reopening_and_external_change(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                context = await browser.new_context()
                page = await context.new_page()
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#prefs")
                await page.click("#knowledge")
                scope = page.locator("#scope")
                await expect(scope).to_be_editable()
                ready, release = asyncio.Event(), asyncio.Event()
                posted = []

                async def hold(route):
                    posted.append(route.request.post_data_json["expected"]["project"])
                    ready.set()
                    await release.wait()
                    await route.continue_()

                await page.route("**/api/knowledge", hold)
                try:
                    await page.fill("#scope", "Zweitprojekt")
                    await page.click("#settings button")
                    await asyncio.wait_for(ready.wait(), 5)
                    await page.click("#library form[method=dialog] button")
                    await page.click("#knowledge")
                    await expect(page.locator("#settings :disabled")).to_have_count(4)
                    await expect(page.locator("#mindcontents")).to_be_hidden()
                finally:
                    release.set()
                await expect(scope).to_be_editable()
                await expect(scope).to_have_value("Zweitprojekt")
                self.assertEqual(posted, ["Allgemein"])
                await page.unroute("**/api/knowledge", hold)
                # Another page with the same browser cookie changes only voice memory.
                other = await context.new_page()
                await other.goto(str(self.site.make_url("/")))
                await other.evaluate("""async()=>await api("knowledge",{action:"settings",project:"Zweitprojekt",
                    private:false,voiceMemory:true}).then(r=>r.json())""")
                await page.evaluate("()=>refresh()")
                await expect(scope).to_be_disabled()
                await expect(page.locator("#minderror")).to_contain_text("anderen Tab")
                await page.click("#library form[method=dialog] button")
                await page.click("#knowledge")
                await expect(scope).to_be_editable()
                await expect(page.locator("#dictation")).to_be_checked()
                # Let the library GET win the race with the next status poll.
                await page.route("**/api/status", lambda route: route.abort())
                await page.click('#mindcontents summary:has-text("Angabe hinzufügen")')
                await page.fill("#fact", "Entwurf für das Zweitprojekt")
                await other.evaluate("""async()=>await api("knowledge",{action:"settings",project:"Allgemein",
                    private:false,voiceMemory:false}).then(r=>r.json())""")
                await page.evaluate("async()=>{await loadMemory()}")
                await expect(scope).to_have_value("Allgemein")
                await expect(page.locator("#fact")).to_have_value("")
            finally:
                await browser.close()

    async def test_plan_views(self):
        """Real project switches, a synthetic SH3D import and read-only room views."""
        import io
        import zipfile
        from app import apartment_import
        from app.nodes import twin

        desk = self.front.desk
        first, second = "Allgemein", "Zweitprojekt"
        plan = [
            ("Wohnzimmer", 0, 0, 460, 370), ("Küche", 0, 380, 460, 260),
            ("Schlafzimmer", 470, 0, 320, 260), ("Bad", 800, 0, 200, 260),
            ("Flur", 470, 270, 530, 130), ("Arbeitszimmer", 470, 410, 375, 230),
        ]
        for project in (first, second):
            desk.set_policy(project, 3, dict(nodes=3, home=3, house=3))
            xml = ['<home><wall xStart="0" xEnd="1000" yStart="0" yEnd="0" thickness="10"/>']
            with desk.db:
                for name, x, y, w, h in plan:
                    desk.nodes.store_room(project, twin.room(dict(name=name, x=x, y=y, width=w, depth=h)))
                    xml.append(f'<room name="{name}"><point x="{x}" y="{y}"/><point x="{x+w}" y="{y}"/>'
                               f'<point x="{x+w}" y="{y+h}"/><point x="{x}" y="{y+h}"/></room>')
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("Home.xml", "".join(xml) + "</home>")
            scene = apartment_import.convert(archive.getvalue(), desk.nodes.rooms(project))
            apartment_import.install(desk.db, project, scene)

        def stored():
            return [desk.db.execute(sql).fetchall() for sql in (
                "SELECT * FROM node_rooms ORDER BY project,name",
                "SELECT * FROM house_data ORDER BY project,kind,name",
                "SELECT * FROM authority ORDER BY project",
            )]

        before = stored()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
                page.set_default_timeout(10000)
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("request", lambda r: external.append(r.resource_type) if
                        r.url.startswith(("http:", "https:")) and not r.url.startswith(origin) else None)

                async def sensors(route):
                    response = await route.fetch()
                    data = await response.json()
                    if data.get("level", 0) >= 3 and data["project"] == first:
                        readings = [(21.5, 48, True), (20.8, 52, False), (19.5, 47, False),
                                    (22.6, 63, False), (20.1, 45, False), (21.3, 46, True)]
                        data["sensors"] = {
                            room[0]: dict(temperature=t, humidity=h, presence=p)
                            for room, (t, h, p) in zip(plan, readings, strict=True)
                        }
                    await route.fulfill(response=response, json=data)

                async def switch(project):
                    await page.click("#deskClose")
                    if not await page.is_visible("#knowledge"):
                        await page.click("#prefs")
                    scope = page.locator("#scope")
                    close = "#library form[method=dialog] button"
                    if project == first:
                        # The previous form still holds exactly the value we expect.
                        # A matching project name alone is not proof of a fresh read.
                        ready, release = asyncio.Event(), asyncio.Event()

                        async def delayed(route):
                            ready.set()
                            await release.wait()
                            await route.continue_()

                        async def failure(route):
                            await route.fulfill(status=503, json={"error": {"message": "Ladeprobe"}})

                        locked = page.locator("#settings input:disabled, #settings button:disabled")
                        await page.route("**/api/knowledge?*", failure, times=1)
                        await page.click("#knowledge")
                        await expect(page.locator("#minderror")).to_contain_text("Ladeprobe")
                        await expect(locked).to_have_count(4)
                        await page.click(close)
                        await page.route("**/api/knowledge?*", delayed, times=1)
                        try:
                            await page.click("#knowledge")
                            await asyncio.wait_for(ready.wait(), 5)
                            await expect(locked).to_have_count(4)
                            await expect(page.locator("#mindcontents")).to_be_hidden()
                        finally:
                            release.set()
                    else:
                        await page.click("#knowledge")
                    await expect(scope).to_be_editable()
                    await expect(scope).to_have_value(first if project == second else second)
                    await page.fill("#scope", project)
                    async with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url == origin + "api/knowledge"
                    ) as saved:
                        await page.click("#settings button")
                    response = await saved.value
                    self.assertTrue(response.ok)
                    self.assertEqual(response.request.post_data_json["action"], "settings")
                    self.assertEqual((await response.json())["project"], project)
                    await expect(scope).to_be_editable()
                    await expect(scope).to_have_value(project)
                    await page.click(close)
                    await page.click("#roomView")
                    await expect(page.locator("#deskProject")).to_contain_text(project)

                async def reload():
                    await page.reload()
                    await page.wait_for_selector("#roomView")
                    await page.click("#roomView")

                async def visible_plan():
                    await expect(page.locator("#apLabels .apName")).to_have_count(len(plan))
                    await page.wait_for_function("""() => {
                      const desk=$('desk').getBoundingClientRect();
                      const inside=id=>{
                        const r=$(id).getBoundingClientRect();
                        return r.width>0 && r.left>=desk.left && r.right<=desk.right && r.bottom<=desk.bottom;
                      };
                      const names=[...document.querySelectorAll('#apLabels .apName')].map(e=>e.getBoundingClientRect());
                      return ['apBar','roomFocus','apReadings','apLayerToggle'].every(inside)&&
                        names.every((r,i)=>names.slice(i+1).every(b=>
                          r.right<=b.left || r.left>=b.right || r.bottom<=b.top || r.top>=b.bottom));
                    }""")

                async def check_selection():
                    # In these two views the old labels crowded out the selected room.
                    for metric in ("humidity", "presence", "temperature"):
                        await page.click("#apLayer" + metric)
                        await expect(page.locator("#apLayer" + metric)).to_have_attribute("aria-pressed", "true")
                        await visible_plan()
                        await expect(chosen).to_contain_text("Wohnzimmer")
                        await expect(page.locator("#apReadings strong")).to_have_text(["21,5 °C", "48 %", "Belegt"])
                        await chosen.focus()
                        await expect(chosen).to_be_focused()

                await page.route("**/api/desk?*apartment=live*", sensors)
                await page.goto(origin)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#roomView")
                await expect(page.locator("#apPlan")).to_have_attribute("aria-pressed", "true")
                chosen = page.locator("#apLabels .apChosen")
                await expect(chosen).to_contain_text("Wohnzimmer")
                await expect(chosen.locator("small")).to_have_text("21,5 °C")
                await expect(page.locator("#apReadings strong")).to_have_text(["21,5 °C", "48 %", "Belegt"])
                await expect(page.locator("#apSize")).to_contain_text("17,0 m²")
                await visible_plan()
                await page.click("#apLayerhumidity")
                await expect(chosen.locator("small")).to_have_text("48 %")
                await page.click("#apLayerpresence")
                await expect(chosen.locator("small")).to_have_text("Belegt")
                await page.click("#apLayerpresence")
                await expect(chosen.locator("small")).to_have_count(0)
                await page.click("#apLayertemperature")
                await page.locator("#apLabels .apName").filter(has_text="Küche").press("Enter")
                await expect(page.locator("#roomFocus")).to_have_value("Küche")
                await expect(chosen).to_contain_text("Küche")
                await expect(page.locator("#apReadings strong")).to_have_text(["20,8 °C", "52 %", "Frei"])
                await expect(chosen).to_be_focused()
                await expect(page.locator("#apLabels .apName")).to_have_count(6)
                await page.click("#apFocus")
                await expect(page.locator("#apLabels .apName")).to_have_count(1)
                await expect(page.locator("#apFocus")).to_have_text("Alle Räume")
                await page.click("#apFocus")
                await page.click("#apNext")
                await page.click("#apPrev")
                await expect(chosen).to_contain_text("Küche")
                await page.select_option("#roomFocus", "Wohnzimmer")
                await page.click("#apSpace")
                await check_selection()
                await page.set_viewport_size({"width": 390, "height": 844})
                await page.click("#apPlan")
                await check_selection()
                await page.click("#apLayerToggle")
                await expect(page.locator("#apLayers button")).to_have_count(4)
                await page.click("#apLayeritems")
                await page.keyboard.press("Escape")
                await expect(page.locator("#apLayerToggle")).to_be_focused()
                await expect(page.locator("#apLayers")).to_be_hidden()
                await page.click("#apAdjustToggle")
                await page.click("#apPlus")
                await page.click("#apFit")
                await page.keyboard.press("Escape")
                await expect(page.locator("#apAdjustToggle")).to_be_focused()
                await expect(page.locator("#apFull svg path")).to_have_count(1)
                if await page.evaluate("document.fullscreenEnabled"):
                    await page.locator("#apFull").press("Enter")
                    await expect(page.locator("#apFull")).to_have_accessible_name("Vollbild beenden")
                    await page.click("#apFocus")
                    await expect(page.locator("#apLabels .apName")).to_have_count(1)
                    await page.click("#apFocus")
                    await expect(page.locator("#apLabels .apName")).to_have_count(len(plan))
                    await page.keyboard.press("Escape")
                    await expect(page.locator("#apFull")).to_have_accessible_name("Vollbild")
                    await expect(page.locator("#desk")).to_be_visible()

                await page.set_viewport_size({"width": 320, "height": 640})
                await page.evaluate("""() => {
                  $('deskMessage').textContent='Testhinweis zur Anzeige.';
                  $('deskMessage').hidden=false;
                  $('desk').scrollTop=0;
                }""")
                await page.click("#apSpace")
                await visible_plan()
                await expect(chosen).to_contain_text("Wohnzimmer")
                await page.set_viewport_size({"width": 1366, "height": 768})
                await page.wait_for_function("""() => Object.keys(localStorage).some(
                    k=>k.startsWith('b1.rooms.view.')&&localStorage.getItem(k)==='3d')""")
                await reload()
                await expect(page.locator("#apSpace")).to_have_attribute("aria-pressed", "true")
                await switch(second)
                await expect(page.locator("#apPlan")).to_have_attribute("aria-pressed", "true")
                await expect(page.locator("#apReadings strong")).to_have_text(["Keine Meldung"] * 3)
                await page.click("#apSketch")
                await switch(first)
                await expect(page.locator("#apSpace")).to_have_attribute("aria-pressed", "true")
                await switch(second)
                await expect(page.locator("#apSketch")).to_have_attribute("aria-pressed", "true")
                await expect(page.locator("#apCanvas")).to_be_hidden()
                await expect(page.locator("#apReadings")).to_be_empty()
                self.assertTrue(await page.evaluate("""() => {
                  const names=Object.keys(localStorage).filter(k=>k.startsWith('b1.rooms.view.'));
                  return names.length===2 && names.every(k=>/^b1[.]rooms[.]view[.][a-f0-9]{64}$/.test(k))
                    && names.map(k=>localStorage.getItem(k)).sort().join(',')==='3d,sketch';
                }"""))
                await page.add_init_script("""{
                  const storage=Storage.prototype;
                  for(const key of ['getItem','setItem']){
                    const original=storage[key];
                    storage[key]=function(k,...args){
                      if(k.startsWith('b1.rooms.'))throw new DOMException('Storage disabled');
                      return original.call(this,k,...args);
                    };
                  }
                }""")
                await reload()
                await expect(page.locator("#apPlan")).to_have_attribute("aria-pressed", "true")
                await page.click("#apSpace")
                await expect(chosen).to_be_visible()
                self.assertEqual(stored(), before)
                await page.click("#apSketch")
                await page.evaluate("() => {window.Worker=class {constructor(){throw Error('kein Worker')}}}")
                await page.click("#apSpace")
                await expect(page.locator("#apNote")).to_contain_text("nicht verfügbar")
                await expect(page.locator("#floorModel")).to_be_visible()
                await expect(page.locator("#apCanvas")).to_be_hidden()
                await reload()
                await expect(chosen).to_be_visible()
                desk.set_policy(second, 0, dict(nodes=0, home=0, house=0))
                await page.evaluate("() => refresh()")
                await expect(page.locator("#desk")).to_be_hidden()
                await expect(page.locator("#apLabels")).to_be_empty()
                await expect(page.locator("#apReadings")).to_be_empty()
                await page.click("#roomView")
                await expect(page.locator("#deskProject")).to_contain_text(second)
                await expect(page.locator("#apStage")).to_be_hidden()
                self.assertFalse(errors or external)
            finally:
                await browser.close()

    async def test_plan_light_reading(self):
        """A low reading and a pending slider target must not change the power state."""
        from app.nodes import catalog, twin
        from app.wled import gateway, protocol
        import test_wled

        desk, project = self.front.desk, "Allgemein"
        desk.set_policy(project, 3, dict(nodes=3, home=3, house=3, wled=3))
        desk.nodes.enabled = desk.wled.enabled = True
        desk.nodes.store_room(project, twin.room(dict(name="Wohnzimmer", width=410, depth=385)))
        controller = test_wled.Controller()
        controller.state.update(on=True, bri=166)
        self.enterContext(patch.object(gateway, "exchange", controller.exchange))
        desk.wled.call = controller.call
        board = protocol.identity(controller.info)
        row = dict(project=project, device="ecke", name="eckleuchte", room="wohnzimmer",
                   cap=3, board=board, maximum=80, scenes={})
        with desk.db:
            desk.db.execute("INSERT INTO wled_lights VALUES(?,?,?,?)",
                            (project, row["device"], board["mac"], catalog.dump(row)))

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(reduced_motion="reduce")
                page.set_default_timeout(10000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#roomView")
                await expect(page.locator("#apSketch")).to_have_attribute("aria-pressed", "true")
                await page.click("#apPlan")
                lamp = page.locator("#apReadings .apLamp strong")
                await expect(lamp).to_have_text("65 %")
                await expect(page.locator(".roomDirectoryHead")).to_contain_text("Verbindung")
                await expect(page.locator("#roomContents .dvRoomDevice")).to_contain_text("Status unbekannt")
                await page.fill(".roomLightControls input", "31")
                await expect(page.locator(".roomLightControls output")).to_have_text("31 %")
                await expect(lamp).to_have_text("65 %")
                await page.click("#apLayerToggle")
                for on, raw, text in ((True, 1, "0,4 %"), (True, 0, "An · 0 %"),
                                      (False, 166, "Aus"), (True, 166, "65 %")):
                    controller.state.update(on=on, bri=raw)
                    await page.click("#apLayerlights")
                    await expect(lamp).to_have_count(0)
                    await page.click("#apLayerlights")
                    await expect(lamp).to_have_text(text)
                    await expect(page.locator(".roomLightControls input")).to_have_value("31")
                self.assertFalse(controller.writes)
                await page.click("#apLayerToggle")
                await page.click("#apPlace summary")
                for width, height in ((844, 390), (667, 375), (568, 320)):
                    await page.set_viewport_size(dict(width=width, height=height))
                    await page.fill("#apX", "64")
                    await page.fill("#apY", "83")
                    await page.click("#apViewDraft")
                    await expect(page.locator("#apLabels .apDraft")).to_be_in_viewport()
                    await expect(page.locator("#apBackToField")).to_be_in_viewport()
                    await page.click("#apBackToField")
                    await expect(page.locator("#apY")).to_be_focused()
                    await expect(page.locator("#apY")).to_be_in_viewport()
                    self.assertEqual(await page.input_value("#apX"), "64")
                    self.assertEqual(await page.input_value("#apY"), "83")
                self.assertFalse(controller.writes)
            finally:
                await browser.close()

    async def test_plan_device(self):
        import io
        import zipfile
        from app import apartment_import
        from app.nodes import catalog, rpc, twin

        desk, project = self.front.desk, "Allgemein"
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        desk.discovery.path = Path(fixture.name) / "services.json"
        rpc.save(desk.discovery.path, {"at": time.monotonic(), "status": "ready", "items": [
            {"id": "c" * 64, "kind": "media", "via": "SSDP"}
        ]})
        desk.set_policy(project, 3, dict(nodes=3, home=3, house=3))
        name = "Wohnzimmer"
        with desk.db:
            desk.nodes.store_room(project, twin.room(dict(name=name, width=410, depth=385)))
        # Standalone fixture. The browser test image has no discovery client dependencies.
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("Home.xml", f"""<home>
              <room name="{name}"><point x="0" y="0"/><point x="410" y="0"/>
                <point x="410" y="385"/><point x="0" y="385"/></room>
              <wall xStart="0" xEnd="410" yStart="0" yEnd="0" thickness="10"/>
              <pieceOfFurniture model="display.obj" x="85" y="160" width="100"
                  depth="10" height="60" elevation="45" angle="0"/>
            </home>""")
            bundle.writestr("display.obj", (
                "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv 0 0 1\nv 1 0 1\nv 1 1 1\nv 0 1 1\n"
                "f 1 2 3 4\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8\n"
            ))
        scene = apartment_import.convert(archive.getvalue(), desk.nodes.rooms(project))
        scene["definitions"] = [{"piece": 0, "label": "Fernseher Testmodell"}]
        scene["id"] = catalog.digest({k: v for k, v in scene.items() if k != "id"})
        apartment_import.install(desk.db, project, scene)
        key = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                page.set_default_timeout(12000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                # Click a visible triangle, not its floating name or the room label.
                await page.add_init_script("""{
                  const Base=window.Worker;
                  window.Worker=class extends Base {
                    constructor(...args){super(...args);this.addEventListener("message",({data})=>{
                      if(!data.hits)return;
                      const first=data.hits.indexOf(1),last=data.hits.lastIndexOf(1);
                      if(first<0){window.hit=null;return;}
                      const i=data.hits.indexOf(1,Math.floor((first+last*4)/5));
                      window.hit=[i%data.image.width,Math.floor(i/data.image.width),data.frame];
                    });}
                  };
                }""")

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector("#confirm", state="hidden")

                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", key)
                await page.click("#login button")
                await page.click("#work")
                await page.click("#nodesNav")
                await page.locator("#discoveryList .dvLaunch").first.click()
                await page.wait_for_selector('#dvPiece optgroup[label*="Geräteklasse"]', state="attached")
                await page.select_option("#dvPiece", "0")
                ready = '#deviceView[open][data-model="plan"] #dvCanvas[aria-busy=false]'
                await page.wait_for_selector(ready)
                await expect(page.locator("#dvMeasure")).to_contain_text("100 × 10 × 60")
                self.assertFalse(desk.house.items(project, "twin"))
                await page.click("#dvLink")
                await confirm("Fernseher Testmodell")
                await expect(page.locator("#dvKind")).to_contain_text("VERKNÜPFT", timeout=12000)
                await page.click("#dvClose")
                await expect(page.locator("#discoveryList")).to_contain_text("Fernseher Testmodell")
                await page.click("#roomView")
                await expect(page.locator("#apPlan")).to_have_attribute("aria-pressed", "true")
                await page.wait_for_selector("#apLabels .apPin")
                await page.wait_for_function("() => window.hit && Number($('apCanvas').dataset.frame)===hit[2]")
                await page.click("#apSpace")
                await page.click("#apLayerToggle")
                await page.click("#apLayeritems")
                await page.keyboard.press("Escape")
                await expect(page.locator("#apLayerToggle")).to_be_focused()
                await page.wait_for_function("() => window.hit && Number($('apCanvas').dataset.frame)===hit[2]")
                point = await page.evaluate("""() => {
                    const el=$('apCanvas');
                    return {x:(hit[0]+.5)*el.clientWidth/el.width, y:(hit[1]+.5)*el.clientHeight/el.height};
                }""")
                await page.locator("#apCanvas").click(position=point)
                await page.wait_for_selector(ready)
                await expect(page.locator("#dvRoom")).to_have_text(name)
                await page.click("#dvUnlink")
                await confirm("lösen")
                await expect(page.locator("#dvUnlink")).to_be_hidden(timeout=12000)
                self.assertFalse(desk.house.items(project, "twin"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_directory_without_broker(self):
        from app.discovery.lan import key
        from app.nodes import rpc

        desk = self.front.desk
        desk.set_policy("Allgemein", 3, dict(nodes=3, home=3, vacuum=3))
        desk.discovery.enabled = True
        desk.vacuum.enabled = False
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"

        def publish(*items):
            rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=items))

        publish()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                for selector in ("#login button", "#work", "#nodesNav"):
                    await page.click(selector, timeout=8000)
                rows = page.locator("#discoveryList .discoveryRow")
                await expect(page.locator("#discoveryPanel")).to_be_visible()
                await expect(page.locator("#vacPanel")).to_be_hidden()
                # The robot joins after the page is already open. No reload or manual search.
                publish(
                    dict(kind="valetudo", id=key("valetudo", "test"), via="mDNS", profiles=["Eureka E20 Evo Plus"]),
                    dict(kind="other", id=key("other", "test"), via="SSDP", profiles=["UPnP"]),
                    dict(kind="neighbor", id=key("neighbor", "test"), via="ARP"),
                )
                await expect(rows).to_have_count(3, timeout=12000)
                await expect(page.locator("#vacPanel")).to_be_visible()
                await expect(page.locator("#vacFound")).to_contain_text("Eureka E20 Evo Plus")
                await expect(page.locator("#vacFoundHint")).to_contain_text("ausgeschaltet")
                for selector in ("#vacPairBox", "#vacSelect", "#vacStop", "#vacBody"):
                    await expect(page.locator(selector)).to_be_hidden()
                await page.fill("#discoverySearch", "eureka VALETUDO")
                await expect(rows).to_have_count(1)
                await expect(rows).to_contain_text("Eureka E20 Evo Plus")
                await expect(rows).to_contain_text("mDNS")
                await expect(rows).to_contain_text("separat über MQTT")
                await expect(rows.get_by_role("button", name="Einrichten")).to_have_count(0)
                await rows.get_by_role("button", name="Zum Sauger").click()
                await expect(page.locator("#vacPanel")).to_be_focused()
                await page.fill("#discoverySearch", "arp")
                await expect(rows).to_contain_text("Unbekannt")
                await expect(page.locator("#vacFound")).to_contain_text("Eureka E20 Evo Plus")
                await expect(rows.get_by_role("button", name="Benennen")).to_have_count(0)
                await page.select_option("#discoveryFilter", "online")
                await expect(rows).to_have_count(0)
                await page.fill("#discoverySearch", "")
                await expect(rows).to_have_count(2)
                await page.select_option("#discoveryFilter", "all")
                await page.set_viewport_size({"width": 1280, "height": 920})
                await expect(rows).to_have_count(3)
                publish()
                await expect(page.locator("#vacPanel")).to_be_hidden(timeout=12000)
                await expect(page.locator("#vacFoundList li")).to_have_count(0)
                self.assertFalse(errors)
            finally:
                await browser.close()

    async def test_unpaired_valetudo_never_becomes_a_control_target(self):
        from app.discovery.lan import key
        from app.nodes import rpc

        desk = self.front.desk
        desk.set_policy("Allgemein", 3, dict(nodes=3, home=3, vacuum=3))
        desk.discovery.enabled = desk.vacuum.enabled = True
        desk.vacuum.call = AsyncMock(return_value={"devices": []})
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(kind="valetudo", id=key("valetudo", "lan"), via="SSDP", profiles=["Valetudo"])
        ]))
        await desk.discovery.robots()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page()
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                for selector in ("#login button", "#work", "#nodesNav"):
                    await page.click(selector, timeout=8000)
                found = page.locator("#vacFoundList")
                await expect(found).to_contain_text("Valetudo-Saugroboter")
                await expect(found).to_contain_text("SSDP")
                await expect(page.locator("#vacFoundHint")).to_contain_text("Noch keine aktuelle MQTT-Meldung")
                desk.vacuum.call.side_effect = ValueError()
                with self.assertRaises(ValueError):
                    await desk.discovery.robots()
                await page.click("#deskReload")
                await expect(page.locator("#vacFoundHint")).to_contain_text("MQTT-Geräteabfrage nicht verfügbar")
                await expect(found).to_contain_text("SSDP")
                desk.vacuum.call.side_effect = None
                desk.vacuum.call.return_value = {"devices": [{"device": "eureka", "online": True, "actions": []}]}
                await desk.discovery.robots()
                await expect(found).to_contain_text("eureka", timeout=12000)
                await expect(page.locator("#vacFoundHint")).not_to_contain_text("nicht verfügbar")
                await expect(found.locator("li")).to_have_count(2)
                await expect(page.locator("#vacId")).to_have_value("")
                await expect(page.locator("#vacSelect option")).to_have_count(0)
                await expect(page.locator("#vacStop")).to_be_hidden()
                self.assertFalse(desk.vacuum.rows())
                self.assertTrue(all(call.args in (("vacuum", "discover"), ("vacuum", "reservations"))
                                    and not call.kwargs for call in desk.vacuum.call.await_args_list))
                desk.set_policy("Allgemein", 3, dict(nodes=3, home=3, vacuum=0))
                await expect(found.locator("li")).to_have_count(0, timeout=12000)
            finally:
                await browser.close()

    async def test_printer_status(self):
        await self.check_equipment(False)

    async def test_av_receiver(self):
        await self.check_equipment(True)

    async def test_printer_status_allows_pause(self):
        await self.check_equipment(False, interrupt="pause")

    async def test_printer_status_allows_admin_lock(self):
        await self.check_equipment(False, interrupt="lock")

    async def check_equipment(self, avr, interrupt=None):
        from app.nodes import rpc
        from app.discovery.lan import key
        desk = self.front.desk
        p = "Allgemein"
        desk.set_policy(p, 4, dict(nodes=4, home=4, cinema=4, adapters=3, house=3, rules=3, initiative=4))
        if interrupt == "pause":
            from app.initiative.settings import DEFAULT, encode
            with desk.db:
                desk.db.execute("INSERT OR REPLACE INTO initiative VALUES(?,1,?,?,0)",
                                (p, desk.policy.view(p)["epoch"], encode(dict(DEFAULT, simulate=True))))
        desk.discovery.enabled = desk.adapters.enabled = True
        kind, via, title = ("media","SSDP","Heimkino") if avr else ("print3d","mDNS","Werkstattdrucker")
        dev = key(kind, "fake")
        item = dict(kind=kind, id=dev, via=via, route="a"*64)
        if avr:
            item.update(driver="avr", visual="avr")
        else:
            item.update(profiles=["Creality K2"], driver="creality")
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[item]))
        with desk.db:
            desk.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                            (p, dev, kind, via, title, "Werkstatt"))
        code = integration.secret("login")
        commands = []
        real = rpc.call

        async def mock(service, op, **args):
            if service != "equipment":
                return await real(service, op, **args)
            self.assertEqual(args["id"],dev)
            self.assertEqual(args["route"],"a"*64)
            commands.append(op)
            if avr:
                if op=="prepare":
                    self.assertEqual(args["action"],"mute")
                    return {"ticket":"f"*48}
                self.assertEqual(args["ticket"],"f"*48)
                return {"text":"TV · -30 dB · Stumm"}
            return {"text":"Druck läuft · 41 % · Schicht 82/200"}
        self.enterContext(patch.object(rpc, "call", mock))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width":390,"height":844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", code)
                await page.click("#login button")
                if interrupt:
                    await self.check_pending_status(page, title, interrupt)
                    self.assertEqual(commands, ["status"])
                    self.assertFalse(errors, errors)
                    return
                await ordinary_browser(page)
                for selector in ("#work","#nodesNav","#deviceSetup summary"):
                    await page.click(selector)
                await page.fill("#deviceCode", code)
                await page.click("#deviceUnlock")
                await page.click("#deviceList")
                label = await page.locator("#accessDevice option", has_text=title).inner_text()
                await page.select_option("#accessDevice", label=label)
                await page.select_option("#accessActor", label="Dieser Browser")
                await page.fill("#accessCode", code)
                await page.click("#deviceAllow")
                await page.wait_for_selector("#confirm[open]")
                # The grant closes the dialog before the new device list arrives.
                # Hold that refresh so a fast server cannot hide a lost first click.
                refreshing = asyncio.Event()
                resume = asyncio.Event()

                async def hold_refresh(route):
                    if route.request.method == "GET":
                        refreshing.set()
                        await resume.wait()
                    await route.continue_()

                row = page.locator("#discoveryList .discoveryRow", has_text=title)
                status = row.get_by_role("button", name="Status lesen")
                receiver = row.get_by_role("button", name="AV-Receiver", exact=True)
                await page.route("**/api/desk", hold_refresh)
                try:
                    await page.click('#confirm button[value="yes"]')
                    await asyncio.wait_for(refreshing.wait(), 12)
                    await expect(status).to_be_disabled()
                    if avr:
                        await expect(receiver).to_be_disabled()
                finally:
                    resume.set()
                await expect(page.locator("#desk")).to_have_attribute("aria-busy", "false")
                await expect(status).to_be_enabled()
                self.assertEqual(commands, [])
                if avr:
                    await receiver.click()
                    await expect(page.locator("#preview")).to_contain_text("Stummschalten")
                    self.assertEqual(commands, [])
                    await page.fill("#extraCode", code)
                    await page.click('#confirm button[value="yes"]')
                    await expect(row).to_contain_text("TV · -30 dB · Stumm")
                    self.assertEqual(commands, ["prepare","apply"])
                else:
                    await status.click()
                    await expect(row).to_contain_text("Schicht 82/200")
                    self.assertEqual(commands, ["status"])
                self.assertTrue(await page.locator("#desk").evaluate("e => e.scrollWidth<=e.clientWidth+1"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def check_pending_status(self, page, title, interrupt):
        await page.click("#work")
        await page.click("#nodesNav")
        row = page.locator("#discoveryList .discoveryRow", has_text=title)
        received = asyncio.get_running_loop().create_future()
        resume = asyncio.Event()

        async def hold_status(route):
            request = route.request
            data = request.post_data_json if request.method == "POST" else {}
            if data.get("action") != "equipment" or data.get("verb") != "status":
                return await route.continue_()
            response = await route.fetch()
            received.set_result(response.status)
            await resume.wait()
            await route.fulfill(response=response)

        # Keep the simulated reply in flight until the higher-priority action succeeds.
        await page.route("**/api/desk", hold_status)
        try:
            button = await row.get_by_role("button", name="Status lesen").element_handle()
            await button.click()
            self.assertEqual(await asyncio.wait_for(received, 12), 200)
            if interrupt == "pause":
                await page.click("#initiativeNav")
                await page.click("#initQuiet")
                await expect(page.locator("#initStatus")).to_contain_text("Ruhe bis")
            else:
                async with page.expect_response(lambda r: r.url.endswith("/api/personal")
                                                and r.request.post_data_json == {"action": "endDevices"}) as lock:
                    await page.click("#deviceAdminLock")
                self.assertEqual((await lock.value).status, 200)
                await expect(page.locator("#systemUnlock")).to_be_visible()
        finally:
            resume.set()
        # Wait for the original handler, even if the refresh replaced its row.
        await page.wait_for_function("b => !b.disabled", arg=button)
        await expect(row).not_to_contain_text("Schicht 82/200")

    async def test_tuya(self):
        from app.nodes import rpc
        from app.tuya import gateway, transports, protocol

        desk, p = self.front.desk, "Allgemein"
        desk.set_policy(p, 4, dict(nodes=3, home=3, house=3, rules=3))
        desk.discovery.enabled = desk.adapters.enabled = True
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[]))
        lamp = dict(via="wifi", id="synthetic001", ip="192.168.3.8", version="3.4", profile="light")
        service = gateway.Gateway({})
        self.enterContext(patch.object(gateway,"announcements",lambda:{gateway.validate(lamp):dict(lamp,profile="observe")}))
        raw = {"20": False, "22": 440}
        writes = []
        original = rpc.call

        async def mock(name, op, **args):
            if name != "tuya":
                return await original(name, op, **args)
            return await service.request(op, args)

        async def sdk(row, password, data, account):
            self.assertEqual(password, "synthetic-only!!")
            if data:
                writes.append(data)
                raw.update(data)
            return protocol.project(row, raw)

        self.enterContext(patch.object(rpc, "call", mock))
        self.enterContext(patch.object(transports, "execute", sdk))
        self.enterContext(patch.object(desk.tuya, "current", lambda: desk.tuya.seen))
        await desk.tuya.refresh()
        with desk.db:
            desk.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                            (p, gateway.validate(lamp), "tuya", "WLAN", "Leselicht", "Büro"))
        code = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width":390,"height":844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", code)
                await page.click("#login button")
                await ordinary_browser(page)
                for selector in ("#work","#nodesNav","#deviceSetup summary"):
                    await page.click(selector)
                await page.fill("#deviceCode", code)
                await page.click("#deviceUnlock")
                await expect(page.locator("#shPanel")).to_be_hidden()
                await page.click("#manageOpen")
                await page.fill("#manageSearch","Smart Life")
                await page.press("#manageSearch","Enter")
                await expect(page.locator("#tyPanel")).to_be_focused()
                await page.fill("#tyIdentity", lamp["id"])
                await page.select_option("#tyProfile", "light")
                await page.fill("#tyPassword", "synthetic-only!!")
                await page.check("#tyStore")
                await page.click("#tyPair")
                await expect(page.locator("#preview")).to_contain_text("Local Key")
                await expect(page.locator("#tyPassword")).to_have_value("")
                await page.fill("#extraCode", code)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#tyInfo")).to_contain_text("WLAN")
                await expect(page.locator("#tyOn")).to_be_hidden()
                await page.click("#deviceList")
                label = await page.locator("#accessDevice option", has_text="Tuya · Leselicht").inner_text()
                await page.select_option("#accessDevice", label=label)
                await page.select_option("#accessActor", label="Dieser Browser")
                await page.fill("#accessCode", code)
                await page.click("#deviceAllow")
                await page.click('#confirm button[value="yes"]')
                await page.click("#tyRead")
                await expect(page.locator("#tyReading")).to_contain_text("44 %")
                row = page.locator("#discoveryList .discoveryRow", has_text="Leselicht")
                await expect(row).to_contain_text("44 %")
                await expect(row).to_contain_text("WLAN · Licht")
                await expect(row).not_to_contain_text("nur lesen")
                await page.fill("#tyLevel","32")
                await page.click("#tyDim")
                await expect(page.locator("#preview")).to_contain_text("32 %")
                self.assertFalse(writes)
                await page.fill("#extraCode", code)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#tyReading")).to_contain_text("32 %")
                self.assertEqual(writes, [{"20":True,"22":320}])
                self.assertTrue(await page.locator("#tyPanel").evaluate("el=>el.scrollWidth<=el.clientWidth+1"))
                self.assertFalse(errors, errors)
            finally:
                await browser.close()

    async def test_shelly(self):
        from app.nodes import rpc
        from app.discovery.lan import key as make_id
        from app.nodes.catalog import digest
        from app.shelly import control
        desk = self.front.desk
        p = "Allgemein"
        desk.set_policy(p, 4, dict(nodes=3, home=3, house=3, rules=3))
        desk.discovery.enabled = True
        desk.adapters.enabled = True
        dev = make_id("shelly", digest("shellyplugmg3-112233445566.local."))
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(kind="shelly", id=dev, via="mDNS", profiles=["Shelly"], visual="plugm")]))
        with desk.db:
            desk.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                            (p, dev, "shelly", "mDNS", "Tisch", "Büro"))
        code = integration.secret("login")
        commands = []
        real = rpc.call

        async def mock(service, op, **args):
            if service != "shelly":
                return await real(service, op, **args)
            commands.append(op)
            if op == "prepare":
                self.assertIs(args["on"], True)
                return {"ticket": "test", "values": {"switch:0": {"on": False, "fault": False}}}
            if op == "inspect":
                self.assertEqual(args["password"], "test-only")
            return dict(board=dict(model="S3PL-30110EU", gen=3, auth=True, fingerprint="f"*64),
                        values={"switch:0": dict(on=op=="apply", fault=False, watts=7.5, wh=1250)})
        self.enterContext(patch.object(control.rpc, "call", mock))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width":390,"height":844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", code)
                await page.click("#login button")
                await ordinary_browser(page)
                for selector in ("#work","#nodesNav","#deviceSetup summary"):
                    await page.click(selector)
                await page.fill("#deviceCode", code)
                await page.click("#deviceUnlock")
                await page.locator('#discoveryList button:has-text("Bearbeiten")').click()
                await expect(page.locator("#discoveryName")).to_have_value("Tisch")
                await expect(page.locator("#discoveryRoom")).to_have_value("Büro")
                await expect(page.locator("#discoveryForget")).to_be_visible()
                await self.check_assignment_fields(page)
                await page.fill("#shPassword", "test-only")
                await page.check("#shStore")
                await page.click("#shPair")
                await expect(page.locator("#preview")).to_contain_text("verschlüsselt")
                await expect(page.locator("#shPassword")).to_have_value("")
                await page.fill("#extraCode", code)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#shInfo")).to_contain_text("S3PL-30110EU")
                await expect(page.locator("#shOn")).to_be_hidden()
                await page.click("#deviceList")
                label = await page.locator("#accessDevice option", has_text="Shelly · Tisch").inner_text()
                await page.select_option("#accessDevice", label=label)
                await page.select_option("#accessActor", label="Dieser Browser")
                await page.fill("#accessCode", code)
                await page.click("#deviceAllow")
                await page.click('#confirm button[value="yes"]')
                await page.click("#shRead")
                await expect(page.locator("#shReading")).to_contain_text("1,25 kWh")
                row = page.locator("#discoveryList .discoveryRow", has_text="Tisch")
                await expect(row).to_contain_text("1,25 kWh")
                await expect(page.locator("#shUsage")).to_contain_text("Zweiter Messwert")
                await expect(page.locator("#shDim")).to_be_hidden()
                await page.click("#shOn")
                await expect(page.locator("#preview")).to_contain_text("Einschalten")
                self.assertEqual(commands, ["inspect", "inspect"])
                await page.fill("#extraCode", code)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#shReading")).to_contain_text("Ein")
                self.assertEqual(commands, ["inspect", "inspect", "prepare", "apply"])
                await page.click("#shDelete")
                await page.fill("#extraCode", code)
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#shMessage")).to_contain_text("gesperrt")
                await expect(page.locator("#shOn")).to_be_hidden()
                assert not errors, errors
            finally:
                await browser.close()

    async def test_local_device_setup(self):
        desk = self.front.desk
        desk.nodes.enabled = False
        desk.wled.enabled = desk.vacuum.enabled = True
        from app.nodes import catalog
        lamp = dict(device="probe",project="Allgemein",name="Tisch",room="Büro",cap=2,maximum=60,
                    scenes={},board=dict(mac="0123456789af",pixels=12,rgb=True,white=False,slots=1,effects=2))
        with desk.db:
            desk.db.execute("INSERT INTO wled_lights VALUES(?,?,?,?)",
                            ("Allgemein","probe",lamp["board"]["mac"],catalog.dump(lamp)))
        desk.set_policy("Allgemein", 4, dict(wled=0, home=0, nodes=0, vacuum=0))
        key = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(6500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", key)
                await page.click("#login button")
                await ordinary_browser(page)
                await page.click("#manageOpen")
                await page.click('[data-route="nodes#deviceSetup"]')
                await expect(page.locator("#guideTitle")).to_be_visible()
                await page.get_by_role("button", name="WLED-Leuchte", exact=True).click()
                await expect(page.locator("#guideMessage")).to_contain_text("freigeben")
                await expect(page.locator("#deviceCode")).to_be_focused(timeout=1500)
                await page.press("#guideBack", "Enter")
                await page.get_by_role("button", name="WLED-Leuchte", exact=True).click()
                for button in ("#vacPair", "#wledPair"):
                    await expect(page.locator(button)).to_be_disabled()
                await page.fill("#deviceCode", key)
                await page.click("#deviceUnlock")
                await expect(page.locator("#deviceLock")).to_be_visible()
                await expect(page.locator("#deviceCode")).to_have_value("")
                await expect(page.locator("#nodeWorkspace")).to_be_visible()
                await expect(page.locator("#guideMessage")).to_be_empty()
                await expect(page.locator("#wledKey")).to_be_focused()
                await page.press("#guideCancel", "Enter")
                for button in ("#vacPair", "#wledPair"):
                    await expect(page.locator(button)).to_be_enabled()
                await expect(page.locator("#wledApply")).to_be_disabled()
                await expect(page.locator("#wledOff")).to_be_disabled()
                await page.click("#manageOpen")
                await page.click('[data-route="!manual"]')
                await expect(page.locator("#deviceCode")).to_be_hidden()
                await page.select_option("#accessDevice", label="WLED · Tisch (probe)")
                await page.select_option("#accessActor", label="Dieser Browser")
                await page.select_option("#accessDuration", "forever")
                await page.fill("#accessCode", key)
                await page.click("#deviceAllow")
                await expect(page.locator("#preview")).to_contain_text("Bis Widerruf")
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#deviceGrants")).to_contain_text("Dieser Browser")
                await expect(page.locator("#accessCode")).to_have_value("")
                await expect(page.locator("#wledApply")).to_be_enabled()
                await expect(page.locator("#wledOff")).to_be_enabled()
                await expect(page.locator("#wledSchedule")).to_be_disabled()
                await expect(page.locator("#deviceGrants")).to_contain_text("Erlaubt")
                await page.select_option("#accessDevice", label="WLED · Tisch (probe)")
                await page.select_option("#accessActor", label="Dieser Browser")
                await expect(page.locator("#accessState")).to_contain_text("Erlaubt")
                await page.select_option("#accessDuration", "forever")
                await expect(page.locator("#deviceAllow")).to_be_disabled()
                await page.select_option("#accessPurpose", "auto")
                await expect(page.locator("#accessActor")).not_to_contain_text("Dieser Browser")
                await page.select_option("#accessActor", index=1)
                await expect(page.locator("#accessState")).to_contain_text("Gesperrt")
                await page.click("#deviceGrants button")
                await expect(page.locator("#wledApply")).to_be_disabled()
                await page.click("#deviceLock")
                await expect(page.locator("#setupGuide")).to_be_hidden()
                await expect(page.locator("#deviceUnlock")).to_be_visible()
                for button in ("#vacPair", "#wledPair"):
                    await expect(page.locator(button)).to_be_disabled()
                assert not errors, errors
            finally:
                await browser.close()

    async def test_local_media_setup(self):
        media = self.front.desk.cinema
        media.enabled = True

        async def service(access, op, **args):
            if op == "state":
                return {"targets": [], "sources": []}
            if op == "setup":
                return {"overview": dict(entries=[], folders=[], online=False),
                        "discover": dict(devices=[])}[args["action"]]
            raise ValueError()

        media._rpc = service
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(6500)
                await page.goto(str(self.site.make_url("/")))
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await ordinary_browser(page)
                await page.wait_for_selector("#dockCinema:not([hidden])", state="attached")
                for n, cap in ((4, 2), (4, 0), (3, 2)):
                    self.front.desk.set_policy("Allgemein", n, dict(cinema=cap, home=3, nodes=3))
                    await page.evaluate("refresh()")
                    if await page.is_hidden("#dockTools"):
                        await page.click("#dockToggle")
                    await page.click("#dockCinema")
                    if cap:
                        await page.click("#cinemaSetup")
                    else:
                        assert not await page.is_visible("#cinemaPanel")
                    if n == 4:
                        await page.fill("#mwCode", integration.secret("login"))
                        await page.press("#mwCode", "Enter")
                        await page.click("#mwBody [data-kind=devices]")
                        await page.click('#mwBody button:has-text("Manuell hinzufügen")')
                        await page.wait_for_selector("#mwRoom")
                        await page.fill("#mwName", "Noch nicht gespeichert")
                        await page.get_by_role("button", name="Zurück zu Geräten", exact=True).click()
                        await page.click('#mwBody button:has-text("Manuell hinzufügen")')
                        await expect(page.locator("#mwName")).to_have_value("")
                    else:
                        assert await page.is_hidden("#mwCode")
                        assert "Mediathek" in await page.inner_text("#mwStatus")
                        assert "Arbeit" in await page.inner_text("#mwStatus")
                    await page.click("#mwClose")
                    if cap:
                        await page.click("#cinemaClose")
                    if n == 4 and cap:
                        await page.click("#work")
                        await page.click("#nodesNav")
                        await page.click("#guideStart")
                        await page.click('#guideLinks [data-path="media"]')
                        await page.fill("#mwCode", integration.secret("login"))
                        await page.press("#mwCode", "Enter")
                        await page.click('#mwBody button:has-text("Manuell hinzufügen")')
                        await expect(page.locator("#mwRoom")).to_be_visible()
                        await page.click("#mwClose")
                        await expect(page.locator("#guideTitle")).to_contain_text("Welches Gerät")
                        await page.click("#guideCancel")
                        await page.click("#deskClose")
                # A second pairing of an existing device writes a binding even without editing its name.
                writes = []
                found = dict(type="samsung", name="Testgerät", ref="tv", ticket="synthetic")
                replies = [[], [found], [found, dict(found, name="Zweites Gerät")], [found]]

                async def television(route):
                    action = route.request.post_data_json["action"]
                    if action == "discover":
                        return await route.fulfill(json={"devices":replies.pop(0), "discoveryStatus":"ready"})
                    if action == "pair":
                        writes.append(action)
                    fixtures = {"unlock":{"grant":"synthetic"},"lock":{},
                                "overview":{"profiles":[],"entries":[dict(group="targets",type="samsung",
                                    id="oldtv",name="TV",room="Test",editable=True)]},
                                "probe":{"text":"Geprüft"},"pair":{"text":"Gekoppelt"}}
                    await route.fulfill(json=fixtures[action])

                await page.route("**/api/cinema", television)
                await page.evaluate("""() => {
                  window.refreshed=0;
                  mediaSetup.open("Allgemein",null,null,async()=>{window.refreshed++;});
                }""")
                await page.fill("#mwCode", "synthetic")
                await page.press("#mwCode", "Enter")
                await page.click("#mwBody [data-kind=oldtv]")
                await page.click('#mwBody button:has-text("Verbindungsoptionen")')
                await page.click('#mwBody button:has-text("Fähigkeiten prüfen")')
                await expect(page.locator("#mwStatus")).to_have_text("Geprüft")
                await expect(page.locator("#mwClose")).to_have_text("Abbrechen")
                await page.click('#mwBody button:has-text("TV koppeln")')
                await expect(page.locator("#mwStatus")).to_have_text("Gekoppelt")
                await expect(page.locator("#mwClose")).to_have_text("Schließen")
                await page.click("#mwClose")
                self.assertEqual(await page.evaluate("window.refreshed"), 1)
                for ref in [None,"tv"]:
                    await page.evaluate('ref=>mediaSetup.open("Allgemein","devices",ref)',ref)
                    await page.fill("#mwCode", "synthetic")
                    await page.press("#mwCode", "Enter")
                    await expect(page.locator("#mwBody [data-kind=receiver]")).to_have_count(2 if ref else 0)
                    await page.get_by_role("button", name="Erneut prüfen", exact=True).click()
                    if ref:
                        await expect(page.locator("#mwName")).to_have_value("Testgerät")
                    else:
                        await expect(page.locator("#mwBody [data-kind=receiver]")).to_have_count(1)
                    await page.click("#mwClose")
                self.assertFalse(replies)
                self.assertEqual(writes, ["pair"])
                assert not errors, errors
            finally:
                await browser.close()

    async def test_device_guide_paths(self):
        """Check navigation at both sizes, including interrupted and stale replies."""
        self.enterContext(patch.dict(os.environ, {"B1_CONNECT_ENABLED":"true"}))
        desk = self.front.desk
        desk.set_policy("Allgemein", 4, dict(nodes=3, home=3, adapters=3, house=3,
                                             rules=3, cameras=3, world=3))
        desk.nodes.enabled = desk.discovery.enabled = desk.adapters.enabled = True
        desk.wled.enabled = desk.vacuum.enabled = True
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        from app.nodes import rpc
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[]))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
            try:
                page = await browser.new_page()
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: external.append(True)
                        if r.url.startswith("http") and not r.url.startswith(origin) else None)
                page.set_default_timeout(5000)
                await page.goto(origin)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await page.click("#work")
                await page.click("#nodesNav")
                await page.wait_for_selector("#guideStart")
                await page.wait_for_selector("#deskReload:not([aria-disabled])")
                reads = []

                async def entities(route):
                    req = route.request
                    if req.method == "POST" and req.post_data_json.get("action") == "operate":
                        reads.append(req.post_data_json.get("kind"))
                        if len(reads) % 5 == 1:
                            return await route.fulfill(status=503, json={"error":"Lokaler Dienst nicht erreichbar"})
                        return await route.fulfill(json={"entities":["light.test"] if len(reads) % 5 in (0,3) else []})
                    await route.continue_()

                await page.route("**/api/desk", entities)
                for width in [360,1280]:
                    await page.set_viewport_size({"width":width,"height":840})
                    await page.press("#guideStart", "Enter")
                    await expect(page.locator("#guideTitle")).to_be_focused()
                    paths = ["shelly","tuya","vacuum","wled","esp","ir","gateway","adapter",
                             "house","camera","media","home","station","terminal","directory"]
                    await expect(page.locator("#guideLinks [data-path]")).to_have_count(len(paths))
                    # The picker replaces the matching form shortcuts while it is open.
                    await expect(page.locator("#desk .guideEntry:visible")).to_have_count(0)
                    await expect(page.get_by_role("button", name="Sauger mit MQTT-Zugang")).to_have_count(1)
                    for route in paths:
                        await expect(page.locator(f'#guideLinks [data-path="{route}"]')).to_be_visible()
                    # Model an unavailable service at the selector. No selection alone may run a check.
                    await page.evaluate("""() => {
                      const g=window.setupGuide;
                      const routes={esp:"nodeSetup",ir:"nodeSetup",gateway:"nodeSetup",
                        vacuum:"vacId",wled:"wledKey",house:"house",camera:"roomNav",
                        adapter:"adapterPanel",media:"mediaConnect",home:"homeSection",
                        station:"voiceOpen",terminal:"worldNav",directory:"discoveryPanel",
                        shelly:"discoveryPanel",tuya:"discoveryPanel"};
                      for(const [kind,id] of Object.entries(routes)){
                        const anchor=$(id),hidden=anchor.hidden;
                        anchor.hidden=true;
                        g.start(kind);
                        const again=$("guideLinks").querySelector("button");
                        if(!again?.textContent.includes("erneut prüfen"))throw Error("Fehlender Wiederanlauf "+kind);
                        again.click();
                        if($("guideProgress").value!==2||!$("guideHint").textContent)throw Error(kind);
                        anchor.hidden=hidden;
                        $("guideBack").click();
                        if($("guideProgress").value!==1)throw Error("Zurück "+kind);
                      }
                    }""")
                    for route in ["esp","ir","gateway","house","adapter","shelly","tuya","directory"]:
                        await page.press(f'#guideLinks [data-path="{route}"]', "Enter")
                        await expect(page.locator("#guidePosition")).to_contain_text("2 von")
                        self.assertTrue(await page.locator("#setupGuide").evaluate(
                            "e=>e.clientWidth>0 && e.scrollWidth<=e.clientWidth+1"))
                        await page.press("#guideBack","Enter")
                        await expect(page.locator("#guideTitle")).to_be_focused()
                    await page.click('#guideLinks [data-path="home"]')
                    await expect(page.locator("#guideTitle")).to_contain_text("Freigegebene Geräte ansehen")
                    await page.click("#loadEntities")
                    await expect(page.locator("#guideMessage")).to_contain_text("Schritt offen")
                    await page.click("#loadEntities")
                    await expect(page.locator("#guideMessage")).to_contain_text("Keine Geräte")
                    await page.click("#loadEntities")
                    await expect(page.locator("#guideTitle")).to_contain_text("Geräteliste geladen")
                    await expect(page.locator("#entity")).to_have_value("light.test")
                    await page.click("#loadEntities")
                    await expect(page.locator("#entity option")).to_have_count(0)
                    await expect(page.locator("#guidePosition")).to_contain_text("2 von")
                    await expect(page.locator("#guideMessage")).to_contain_text("Keine Geräte")
                    await page.click("#loadEntities")
                    await expect(page.locator("#guideTitle")).to_contain_text("Geräteliste geladen")
                    await page.press("#guideCancel","Enter")
                    await expect(page.locator("#setupGuide")).to_be_hidden()
                    await expect(page.locator("#guideStart")).to_be_focused()
                    await expect(page.locator('#desk .guideEntry[data-setup="vacuum"]')).to_be_visible()
                    await page.evaluate("""() => {
                      const g=window.setupGuide;
                      // The LAN name never substitutes for the confirmed board identity.
                      for(const kind of ["ir","gateway"]){
                        g.start(kind,{id:"first"});
                        if(g.prepared("esp-000102030405","other"))throw Error("fremder Chip");
                        if(!guideMessage.textContent.includes("nicht zum LAN-Fund"))throw Error("Chip-Hinweis fehlt");
                        if(!g.prepared("esp-000102030405","first"))throw Error("passender Chip fehlt");
                        let refused=false;
                        try{g.nodeGuard("esp-000102030405",{parts:[]});}catch{refused=true;}
                        if(!refused)throw Error("abweichendes Profil");
                        g.nodeDraft("esp-000102030405");
                        if(guideProgress.value!==4)throw Error("Plan fehlt");
                        g.lostProbe();
                        if(!guideMessage.textContent.includes("abgelaufen"))throw Error("Ablauf übersehen");
                        g.reset();
                      }
                    }""")
                self.assertEqual(reads, ["options"]*10)
                # Small synthetic device adapters drive the same handlers as the real panels.
                for width in [360,1280]:
                    await page.set_viewport_size({"width":width,"height":840})
                    failures = await page.evaluate("""async () => {
                      const g=window.setupGuide,failures=[],handlers={},calls=[];
                      const check=(ok,msg)=>{if(!ok)failures.push(msg);};
                      const panel={open:true,dataset:{}};
                      const stub={
                        panel,bind:(id,fn)=>handlers[id]=fn,val:id=>$(id).value,
                        confirmAction:async()=>true,empty:(...names)=>names.forEach(id=>$(id).replaceChildren()),
                        options:(id,rows)=>$(id).replaceChildren(...rows.map(([k,v])=>new Option(v,k))),
                        reload:async()=>{},sendAction:async (op,q)=>{
                          calls.push(op);return {text:"Probe",preview:"Test",token:"test"};
                        }
                      };
                      const project="Allgemein";
                      g.setContext({project,policy:{epoch:13},deviceAdmin:{active:true},initiative:{}});
                      let reloading=async()=>{};
                      const lamps=window.wledUI({...stub,reload:()=>reloading()});
                      const found={catalogId:"ref",device:"neue",pixels:3,blocked:false};
                      const old={name:"Alt",device:"bisher",pixels:4,slots:2,rgb:true,scenes:[],maximum:60};
                      const lights=(candidates,devices=[old])=>lamps.render({project,wled:{
                        enabled:true,level:3,devices,discovery:{candidates}}});
                      for(const entry of [()=>lamps.openLight("ref"),()=>$("wledChoose").click()]){
                        lights([found]);entry();
                        check($("wledKey").value==="neue","Fundkennung");
                        $("wledName").value="Neu";
                        check($("wledLimit").disabled&&$("wledForget").disabled,"Ändern und Entfernen");
                        for(const action of ["wledForget","wledLimit"]){
                          try{await handlers[action]();}catch{}
                        }
                        check(!calls.length,"kein Zugriff auf Alt");
                        lights([found]);
                        check($("wledName").value==="Neu"&&$("wledKey").value==="neue","Entwurf erhalten");
                        $("wledKey").value="andere";
                        try{await handlers.wledPair();}catch{}
                        check(!calls.length,"Kennung gebunden");
                        g.reset();
                        check($("wledName").value==="Alt"&&!$("wledLimit").disabled,"Abbruch");
                      }
                      lamps.openLight("ref");lights([]);
                      check($("setupGuide").hidden&&$("wledKey").value==="bisher","veralteter Treffer");
                      lights([found]);lamps.openLight("ref");
                      const wasHidden=$("roomNav").hidden;
                      $("roomNav").hidden=true;g.start("camera");g.reset();$("roomNav").hidden=wasHidden;
                      check($("wledKey").value==="bisher"&&!$("wledForget").disabled,"Wechsel zu gesperrtem Kanal");
                      calls.length=0;
                      const third={...found,device:"dritte",catalogId:"ref3"};
                      lights([found,third]);lamps.openLight("ref");
                      reloading=async()=>{
                        $("wledCandidate").value="dritte";
                        $("wledCandidate").onchange();$("wledChoose").click();
                        $("wledName").value="Dritter Entwurf";
                        lights([third],[old,{...old,...found,name:"Neu"}]);
                      };
                      await handlers.wledPair();
                      check(calls.join()==="wled,confirm"&&$("wledKey").value==="dritte"&&
                        $("wledName").value==="Dritter Entwurf"&&$("guideProgress").value===2,"späte WLED-Antwort");
                      g.reset();
                      check($("wledKey").value==="bisher"&&!$("wledForget").disabled,"Abbruch nach Wechsel");
                      lamps.openLight("ref3");
                      reloading=async()=>lights([],[old,{...old,...third,name:"Dritte"}]);
                      await handlers.wledPair();
                      check($("guideProgress").value===3&&$("guideTitle").textContent.includes("Dritte"),"richtige Leuchte");
                      g.reset();
                      const directory=window.discoveryUI({...stub,reload:async()=>{
                        data.discovery.devices=[{...row,saved:true,name:"Sauger"}];directory.render(data);
                      }});
                      const row={kind:"valetudo",title:"Sauger",id:"v1",online:true,editable:true,name:"",room:""};
                      const data={project,discovery:{level:4,devices:[row]},adapters:{level:4,
                        versions:["v1","v2"].map(digest=>({digest,mapping:[]})),
                        devices:[{id:"sensor",saved:true,values:[],versions:["v1","v2"]}]}};
                      directory.render(data);
                      const name=[...$("discoveryList").querySelectorAll("button")].find(b=>b.textContent==="Benennen");
                      name.click();
                      check($("setupGuide").dataset.path==="directory","Benennen ohne MQTT");
                      await handlers.discoverySave();
                      check($("guideTitle").textContent.includes("Benannt"),"Name gespeichert");
                      g.reset();
                      for(const replace of [false,true]){
                        $("adapterVersion").value="v1";
                        g.start("adapter");
                        await handlers.adapterTrial();
                        check($("guideTitle").textContent.includes("Einzelmessung abgeschlossen"),"Einzelmessung");
                        if(replace){data.adapters.versions.shift();directory.render(data);}
                        else{$("adapterVersion").value="v2";$("adapterVersion").onchange();}
                        check($("setupGuide").hidden,"Version gewechselt");
                      }
                      const pending=()=>new Promise(resolve=>{queueMicrotask(()=>{g.leave();resolve({
                        probe:{device:"esp-000102030405",board:"esp32dev",catalogId:"other"}});});});
                      window.nodeUI({...stub,levels:[],sendAction:async op=>op==="confirm"?pending():{preview:"USB"}});
                      g.start("ir",{id:"ref"});
                      try{await handlers.nodeProbe();}catch{failures.push("verspätete Probe verarbeitet");}
                      check($("nodeIdentity").textContent==="Kein Chip gewählt","späte USB-Antwort");
                      g.start("adapter");const active=g.track("adapter","sensor");
                      g.setContext({project,policy:{epoch:13},initiative:{}});
                      check(!active()&&$("setupGuide").hidden&&!$("guidePosition").textContent,"Widerruf");
                      panel.open=false;
                      directory.reset();lamps.reset();
                      return failures;
                    }""")
                    self.assertEqual(failures, [])
                self.assertFalse(desk.nodes.jobs or desk.nodes.devices("Allgemein") or desk.adapters.leases)
                self.assertFalse(errors or external)
            finally:
                await browser.close()

    async def test_nodes(self):
        from app.nodes import rpc, catalog
        from app.wled import protocol
        import test_wled
        desk = self.front.desk
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        desk.discovery.path = Path(fixture.name) / "services.json"
        rpc.save(desk.discovery.path, {"at": time.monotonic(), "status": "ready", "items": [
            {"id": "c" * 64, "kind": "media", "via": "SSDP"}
        ]})
        desk.nodes.enabled = True
        desk.nodes.call = AsyncMock(return_value=dict(device="esp-000102030405", board="esp32dev"))
        tools = dict(nodes=3, home=3, house=3, firmware=3, memory=3, world=3, journey=3)
        desk.set_policy("Allgemein", 3, dict(tools, journey=2))
        desk.wled.enabled=True
        desk.wled.call=AsyncMock(side_effect=ValueError())
        controller=test_wled.Controller()
        board=protocol.identity(controller.info)
        row=dict(project="Allgemein",device="ecke",name="eckleuchte",room="wohnzimmer",cap=2,board=board,maximum=60,scenes={})
        with desk.db:
            desk.db.execute("INSERT INTO wled_lights VALUES(?,?,?,?)",("Allgemein","ecke",board["mac"],catalog.dump(row)))
        key = integration.secret("login")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            try:
                page = await browser.new_page(viewport={"width": 1280, "height": 920})
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on(
                    "request",
                    lambda r: (
                        external.append(r.url)
                        if r.url.startswith("http") and not r.url.startswith(origin)
                        else None
                    ),
                )
                page.set_default_timeout(6500)

                async def confirm(text):
                    await page.locator("#preview").filter(has_text=text).wait_for()
                    await page.fill("#extraCode", key)
                    await page.click('#confirm button[value="yes"]')
                    await page.wait_for_selector("#confirm", state="hidden")

                async def probe():
                    await page.click("#nodeSetup summary")
                    await page.click('[data-setup="esp"]')
                    await expect(page.locator("#guidePosition")).to_contain_text("2 von 5")
                    await page.click("#nodeProbe")
                    await confirm("USB-Chip")
                    await page.wait_for_selector('#nodeIdentity:has-text("esp-000102030405")')
                    await expect(page.locator("#guidePosition")).to_contain_text("3 von 5")
                    await page.select_option("#nodeGateway", "w5500")
                    await expect(page.locator("#nodePart-ir")).to_be_checked()
                    await expect(page.locator("#nodePart-led")).to_be_disabled()
                    await page.click("#nodeDraft")
                    await expect(page.locator("#nodeWiring")).to_contain_text("W5500")
                    await expect(page.locator("#guidePosition")).to_contain_text("4 von 5")
                    await page.check("#nodeChecked")
                    await page.select_option("#nodeGateway", "wifi")
                    await expect(page.locator("#nodeChecked")).not_to_be_checked()
                    await page.click("#nodeDraft")
                    await expect(page.locator("#nodeWiring")).to_contain_text("CC2652P7")
                    await expect(page.locator("#nodeWiring")).not_to_contain_text("W5500")
                    await page.click("#nodeExample")
                    await expect(page.locator("#nodeGateway")).to_have_value("")

                async def check_wiring(level):
                    await page.select_option("#nodeCap", level)
                    await page.click("#nodeDraft")
                    await page.wait_for_selector('#nodeWiring:has-text("GPIO 25")')
                    await page.check("#nodeChecked")
                    self.assertTrue(await page.is_enabled("#nodeRegister"))

                try:
                    await page.goto(origin)
                    await page.fill("#code", key)
                    await page.click("#login button")
                    notice = page.locator("#deviceNotice")
                    await expect(notice).to_be_visible()
                    await self.check_visuals(page)
                    await page.click("#work")
                    await expect(notice).to_be_hidden()
                    await page.click("#nodesNav")
                    await expect(page.locator("#wledMinutes")).to_have_value("15")
                    await page.evaluate("""() => {
                        $("wledMinutes").value = 180;
                        $("wledRGB").value = "#000000";
                        $("wledWhite").value = "";
                        $("wledSpeed").value = $("wledIntensity").value = 128;
                    }""")
                    await page.click("#deskClose")
                    await expect(notice).to_be_visible()
                    await page.click("#work")
                    await expect(notice).to_be_hidden()
                    await page.click("#nodesNav")
                    await expect(page.locator("#wledMinutes")).to_have_value("15")
                    self.assertTrue(await page.is_disabled("#wledTimer"))
                    for field,value in (("RGB","#0088ff"),("White","0"),("Speed","115"),("Intensity","110")):
                        await expect(page.locator("#wled"+field)).to_have_value(value)
                    await page.locator("#discoveryList button").filter(has_text="Benennen").click()
                    await page.fill("#discoveryName", "Fernseher")
                    await page.fill("#discoveryRoom", "Wohnzimmer")
                    await page.fill("#discoveryNote", "Links am Fenster")
                    await page.select_option("#discoveryVisual", "ks7090")
                    await expect(page.locator("#discoveryForget")).to_be_hidden()
                    await self.check_assignment_fields(page)
                    await page.click("#discoverySave")
                    await confirm("Fernseher")
                    await expect(page.locator("#guideTitle")).to_contain_text("Benannt")
                    await page.wait_for_selector('#discoveryList:has-text("Fernseher · Wohnzimmer")')
                    await expect(page.locator("#discoveryList")).to_contain_text("Samsung UE49KS7090")
                    await expect(page.locator("#discoveryList")).to_contain_text("Links am Fenster")
                    self.assertIn("Nur Ankündigungsstatus", await page.text_content("#discoveryList"))
                    await page.locator('#discoveryList button:has-text("Bearbeiten")').click()
                    await expect(page.locator("#discoveryName")).to_have_value("Fernseher")
                    await expect(page.locator("#discoveryRoom")).to_have_value("Wohnzimmer")
                    await expect(page.locator("#discoveryNote")).to_have_value("Links am Fenster")
                    await expect(page.locator("#discoveryVisual")).to_have_value("ks7090")
                    await expect(page.locator("#discoveryForget")).to_be_visible()
                    await self.check_assignment_fields(page)
                    await page.select_option("#discoveryFilter", "new")
                    self.assertNotIn("Fernseher", await page.text_content("#discoveryList"))
                    await page.select_option("#discoveryFilter", "all")
                    await page.click("#adapterImport summary")
                    await page.click("#adapterExample")
                    await page.click("#adapterAdd")
                    await confirm("klimabox")
                    await expect(page.locator("#adapterDoc")).to_have_value("")
                    self.assertIn("klimabox", {d["family"] for d in desk.adapters.documents("Allgemein").values()})
                    self.assertTrue(await page.is_hidden("#adapterSelection"))
                    self.assertFalse(desk.adapters.leases)
                    await page.click("#adapterImport summary")
                    await page.fill("#nodeRoom", "Wohnzimmer")
                    await page.click("#nodeAddObject")
                    await page.fill('#nodeObjects input[data-key="name"]', "Sofa")
                    await page.click("#nodeRoomSave")
                    await confirm("Wohnzimmer")
                    await page.wait_for_selector("#nodeMap .nodeItem")
                    await expect(page.locator('#nodeMap .devicePin[aria-label*="Fernseher"]')).to_have_count(1)
                    await page.click("#roomView")
                    await expect(page.locator("#floorModel .floorObject title")).to_have_text("Sofa")
                    await page.click('#floorModel .devicePin[aria-label*="Fernseher"]')
                    await page.wait_for_selector('#deviceView[open][data-model="ks7090"] #dvCanvas[aria-busy=false]')
                    await expect(page.locator("#dvRoom")).to_have_text("Wohnzimmer")
                    await page.click("#dvClose")
                    directory = page.get_by_role("group", name="Geräteverzeichnis und Verbindungsstatus")
                    await expect(directory.locator(".roomDirectoryHead span")).to_have_text(
                        ["Geräteverzeichnis", "Verbindung"]
                    )
                    await directory.locator(".dvRoomDevice").filter(has_text="Fernseher").click()
                    await expect(page.locator("#dvTitle")).to_have_text("Fernseher")
                    await expect(page.locator("#dvFeatures")).to_contain_text("Links am Fenster")
                    await page.select_option("#dvPart", label="Display")
                    rpc.save(desk.discovery.path, {"at": time.monotonic(), "status": "ready", "items": []})
                    await expect(page.locator("#dvState")).to_have_text("Offline", timeout=12000)
                    await expect(page.locator("#dvPart option:checked")).to_have_text("Display")
                    await expect(page.locator('#floorModel .devicePin[aria-label*="Fernseher"]')).to_have_attribute("data-state", "offline")
                    await page.keyboard.press("Escape")
                    await expect(page.locator("#deviceView")).to_be_hidden()
                    await page.click("#floorModel .lampPin")
                    await expect(page.locator("#roomFocus")).to_have_value("Wohnzimmer")
                    await expect(page.locator('#roomContents [aria-label="Leuchte"]')).to_have_value("ecke")
                    await page.locator("#roomContents input").press("ArrowRight")
                    await expect(page.locator("#roomContents output")).to_have_text("31 %")
                    await page.click("#apSpace")
                    await page.wait_for_selector("#apCanvas[data-frame]")
                    await expect(page.locator("#apLabels button")).to_have_text("Wohnzimmer")
                    await page.click("#apLayerToggle")
                    await page.click("#apLayeritems")
                    await expect(page.locator("#apLayeritems")).to_have_attribute("aria-pressed","false")
                    await page.click("#apPlace summary")
                    await expect(page.locator("#apPlan")).to_have_attribute("aria-pressed","true")
                    await expect(page.locator("#apLabels .apDraft")).to_be_visible()
                    await page.select_option("#apDevice", label="Fernseher")
                    await page.fill("#apX","48")
                    await page.fill("#apY","61")
                    # The editor must not scroll the draft out of the visible desk.
                    await page.wait_for_function("""() => {
                      const plan=$('apStage').getBoundingClientRect();
                      return plan.top>=$('deskSwitch').getBoundingClientRect().bottom-1 &&
                        plan.bottom<=$('desk').getBoundingClientRect().bottom+1;
                    }""")
                    await page.click("#apSave")
                    await confirm("Mittelpunkt")
                    await expect(page.locator("#apRemove")).to_be_visible()
                    await page.click("#apPlace summary")
                    await page.click("#apSpace")
                    await expect(page.locator("#apLabels .apPin")).to_be_visible()
                    await page.locator("#apLabels button.apPin").filter(has_text="Fernseher").click()
                    await page.wait_for_selector('#deviceView[open][data-model="ks7090"] #dvCanvas[aria-busy=false]')
                    await page.click("#dvClose")
                    await expect(page.locator("#floorModel")).to_be_hidden()
                    await page.click("#apFocus")
                    await page.click("#apSketch")
                    await expect(page.locator("#floorModel .lampPin")).to_be_visible()
                    await page.click("#roomDevices")
                    await page.click("#house > summary")
                    await expect(page.locator("#haMap")).to_contain_text("Wohnzimmer")
                    await expect(page.locator('#haMap .devicePin[aria-label*="Fernseher"]')).to_have_count(1)
                    await page.locator('#haMap .devicePin[aria-label*="Fernseher"]').press("Enter")
                    await expect(page.locator("#dvState")).to_have_text("Offline")
                    with patch.object(desk.discovery, "enabled", False):
                        await expect(page.locator("#deviceView")).to_be_hidden(timeout=12000)
                        await expect(page.locator("#dvTitle")).to_be_empty()
                        await expect(page.locator(".devicePin,.dvRoomDevice,.dvLaunch")).to_have_count(0)
                    await page.click('[data-setup="house"]')
                    await expect(page.locator("#guideTitle")).to_have_text("Geräte und Räume prüfen")
                    await page.click("#haComposer > summary")
                    await page.fill("#haName","Kino")
                    await page.select_option('#haMembers select[aria-label="eckleuchte Aktion"]',"solid")
                    self.enterContext(patch.object(desk.house, "refresh", AsyncMock()))
                    now = time.monotonic()
                    desk.house.mqtt["Allgemein"] = (now, {
                        "lichtprobe": ("b"*64, ["lux"], {}),
                        "badwasser": ("c"*64, ["water"], {"water":(now,True)}),
                        "trocken": ("d"*64, ["water"], {"water":(now,False)}),
                        "keller": ("e"*64, ["water"], {"water":(now-120,False)}),
                        "luft": ("f"*64, ["pm25","co2"], {"pm25":(now,11),"co2":(now,650)}),
                    })
                    await page.click("#haSave")
                    await confirm("Gruppenszene speichern")
                    await expect(page.locator("#haScenes")).to_contain_text("kino")
                    await expect(page.locator("#guideTitle")).to_have_text("Gruppe gespeichert")
                    await page.press("#guideCancel", "Enter")
                    await expect(page.locator("#haDevices")).to_contain_text("Wasser erkannt")
                    await expect(page.locator("#haDevices")).to_contain_text("Wassermelder trocken")
                    await expect(page.locator("#haDevices")).to_contain_text("Wassermelder ohne aktuellen Messwert")
                    await expect(page.locator("#haDevices")).to_contain_text("Feinstaub PM2,5 11 µg/m³")
                    await page.click("#haEditor > summary")
                    await page.click("#haSim")
                    await expect(page.locator("#haPreview")).to_contain_text("Simulation ohne Schaltung")
                    lux = await page.locator('#haSource option[value$="/lux"]').first.get_attribute("value")
                    await page.select_option("#haSource", lux)
                    await page.fill("#haValue", "40")
                    for value in ("39,5", "39.5"):
                        await page.fill("#haExample", value)
                        await page.click("#haSim")
                        await expect(page.locator("#haPreview")).to_contain_text("Beispielwert 39,5 lx · Bedingung erfüllt")
                    with patch.object(desk.house, "request", wraps=desk.house.request) as house_call:
                        await page.fill("#haExample", "kein Wert")
                        await page.click("#haSim")
                        await expect(page.locator("#deskMessage")).to_contain_text("Testwert als Zahl")
                        await expect(page.locator("#haPreview")).to_be_empty()
                        house_call.assert_not_called()
                    await page.fill("#haExample", "")
                    await page.click("#haSim")
                    await expect(page.locator("#haPreview")).to_contain_text("Aktueller Stand")
                    self.assertTrue(await page.is_disabled("#haArm"))
                    self.assertFalse(any(c.args[1] in ("apply","off","group_off") for c in desk.wled.call.await_args_list))
                    await page.click("#house > summary")
                    # The confirmed administrator can prepare a manual build,
                    # despite journey=2. A flash still needs another confirmation.
                    await probe()
                    await check_wiring("3")
                    await expect(page.locator("#nodeCommission")).to_be_enabled()
                    await page.click("#nodeCommission")
                    await page.locator("#preview").filter(has_text="Firmware automatisch bauen").wait_for()
                    self.assertIn("USB-Schreiben separat bestätigen", await page.inner_text("#preview"))
                    await page.click('#confirm button[value="no"]')
                    await page.wait_for_selector('#deskMessage:has-text("Verworfen")')
                    self.assertFalse(desk.nodes.jobs)
                    self.assertFalse(desk.nodes.devices("Allgemein"))
                    await page.click("#deskClose")
                    await ordinary_browser(page)
                    await page.click("#work")
                    await page.click("#nodesNav")
                    await probe()
                    await check_wiring("3")
                    self.assertTrue(await page.is_disabled("#nodeCommission"))
                    self.assertRegex(await page.inner_text("#nodeSetup"), r"(?i)Freigabe|Recht")

                    # The policy can change while another tab in this workspace is open.
                    await page.click('[data-panel="control"]')
                    desk.set_policy("Allgemein", 3, tools)
                    await page.click("#deskReload")
                    await page.wait_for_selector('#deskReload:not([aria-disabled])')
                    await page.click("#nodesNav")
                    self.assertFalse(await page.is_checked("#nodeChecked"))
                    self.assertFalse(await page.text_content("#nodeWiring"))
                    self.assertTrue(await page.is_disabled("#nodeCommission"))
                    await page.click("#deskClose")
                    await page.click("#work")
                    await page.click("#nodesNav")
                    await probe()
                    self.assertEqual(await page.input_value("#nodeCap"), "2")
                    await check_wiring("2")
                    self.assertTrue(await page.is_disabled("#nodeCommission"))
                    self.assertRegex(await page.inner_text("#nodeSetup"), r"(?i)Gerätestufe[^\n]{0,40}\b3\b")
                    await check_wiring("3")
                    await page.click("#nodeCommission")
                    await page.locator("#preview").filter(has_text="Firmware automatisch bauen").wait_for()
                    self.assertIn("USB-Schreiben separat bestätigen", await page.inner_text("#preview"))
                    await page.click('#confirm button[value="no"]')
                    await page.wait_for_selector('#deskMessage:has-text("Verworfen")')
                    self.assertFalse(desk.nodes.jobs)
                    self.assertFalse(desk.nodes.devices("Allgemein"))
                    self.assertFalse(any(s.get("deskPending") for s in self.front.sessions.values()))
                    for call in desk.nodes.call.await_args_list:
                        self.assertIn(call.args, (("usb", "probe"), ("bus", "snapshot"), ("bus", "telemetry")))

                    desk.nodes.call.return_value = dict(device="esp-000102030406", board="esp32dev")
                    await page.click("#nodeProbe")
                    await confirm("USB-Chip")
                    await page.wait_for_selector('#nodeIdentity:has-text("esp-000102030406")')
                    self.assertFalse(await page.is_checked("#nodeChecked"))
                    self.assertEqual(await page.text_content("#nodeWiring"), "")
                    self.assertTrue(await page.is_disabled("#nodeCommission"))
                    await check_wiring("2")
                    await page.click("#nodeRegister")
                    await confirm("Eckleuchte")
                    await page.wait_for_selector('#nodeLive:has-text("Neu")')
                    await expect(page.locator("#guidePosition")).to_contain_text("5 von 5")
                    await expect(page.locator("#guideTitle")).to_contain_text("Zugeordnet")
                    self.assertEqual(desk.nodes.devices("Allgemein")[0]["cap"], 2)
                    self.assertFalse(desk.nodes.jobs)
                    self.assertTrue(await page.is_disabled("#nodeSet"))
                    self.assertEqual(await page.locator("#nodeMap .nodeReady,#nodeMap .nodeMissing").count(), 1)
                    await page.click("#nodeHalt")
                    await page.wait_for_selector('#nodeLive:has-text("Pausiert")')
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(300)
                    self.assertTrue(
                        await page.evaluate(
                            "() => nodeWorkspace.scrollWidth <= nodeWorkspace.clientWidth+2"
                        )
                    )
                    await self.check_recovery(page)
                    await page.click("#deskClose")
                    self.assertEqual(await page.text_content("#nodePlan"), "")
                    # The countdown is advisory. Its expiry may only enable a fresh request.
                    await page.evaluate("""() => {
                      const row={name:"Probe",saved:true,current:"v",versions:["v"],values:[]};
                      const ui=window.discoveryUI({panel:{open:false},bind:()=>{},val:id=>$(id).value,
                        sendAction:()=>{throw Error("Kein automatischer Lesetest erlaubt");}});
                      ui.render({project:"Probe",discovery:{level:4,devices:[]},adapters:{
                        level:4,automatic:true,background:true,versions:[{digest:"v",mapping:[]}],
                        devices:[{...row,id:"a",retryMs:900},{...row,id:"b",retryMs:0}]}});
                      const blocked=()=>["Trial","Activate","Persist"].map(id=>$("adapter"+id).disabled);
                      if(!blocked().every(Boolean)||!$("adapterInfo").textContent.includes("Lesetest in"))throw Error("Wartezeit");
                      $("adapterDevice").value="b";$("adapterDevice").onchange();
                      if(blocked().some(Boolean))throw Error("Falscher Sensor gesperrt");
                      $("adapterDevice").value="a";$("adapterDevice").onchange();
                      if(!blocked().every(Boolean))throw Error("Wartezeit beim Wechsel verloren");
                    }""")
                    await page.wait_for_function('()=>!$("adapterActivate").disabled&&!$("adapterTrial").disabled&&!$("adapterPersist").disabled')
                    # Exercise both handlers against a local stub, without raising the device cap.
                    await page.evaluate("""async () => {
                        const handlers={}, calls=[], input=$("wledMinutes");
                        const demo=window.wledUI({
                          bind:(id,fn)=>handlers[id]=fn, panel:{open:false},
                          empty:(...names)=>names.forEach(id=>$(id).replaceChildren()),
                          options:(id,rows)=>$(id).replaceChildren(...rows.map(([k,v])=>new Option(v,k))),
                          val:id=>$(id).value, reload:async()=>{},
                          sendAction:async (_,data)=>{calls.push(data);return {text:"Probe"};}
                        });
                        for(const white of [true,false]){
                            demo.render({project:white?"A":"B", wled:{enabled:true,level:2,devices:[{
                                device:"probe",pixels:12,slots:2,rgb:true,white,level:2,control:true,maximum:60,scenes:[]
                            }]}});
                            $("wledColor").value="rgbw";
                            const field=$("wledWhite");
                            for(const id of ["wledSim","wledApply"]){
                                if(white)for(const bad of ["","-1","1.5","256"]){
                                    field.value=bad;
                                    let error;
                                    try{await handlers[id]();}catch(e){error=e;}
                                    if(error?.field!==field||calls.length)throw Error(id+" Weißwert "+bad);
                                }
                                field.value=white?"0":"";
                                await handlers[id]();
                                const data=calls.pop();
                                if(data.verb!==(id==="wledSim"?"simulate":"command")||
                                   data.value.command.color.join()!=="0,136,255,0")throw Error(id);
                            }
                        }
                        for(const id of ["wledTimer","wledSchedule"]){
                            for(const bad of ["","0","2.5","181"]){
                                input.value=bad;
                                let error;
                                try{await handlers[id]();}catch(e){error=e;}
                                if(error?.field!==input||calls.length)throw Error(id+" "+bad);
                            }
                            for(const good of [1,15,180]){
                                input.value=good;
                                await handlers[id]();
                                if(calls.pop()?.value.minutes!==good)throw Error(id+" "+good);
                            }
                        }
                    }""")
                    self.assertFalse(errors or external, (errors, external))
                except Exception:
                    print(
                        errors,
                        await page.text_content("#deskMessage"),
                        await page.text_content("#alerts"),
                    )
                    raise
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
