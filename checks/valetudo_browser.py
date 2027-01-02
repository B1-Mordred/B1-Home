"""Full local Valetudo consent flow in Chromium. Real web, simulated robot."""

import asyncio
import io
import os
import re
import secrets
import ssl
import sys
import tempfile
import time
import unittest
import wave
from unittest.mock import patch
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import async_playwright, expect

from browser_roles import ordinary_browser

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
import test_integration as integration
from test_survey import grid
from test_valetudo import Sim
from device_grants import allow

from app import authority
from app.discovery.lan import key as device_id
from app.nodes import rpc
from app.valetudo import protocol as v


class Browser(baseline.Browser):
    test_initiative = None

    async def test_setup_from_discovery(self):
        desk = self.front.desk
        desk.discovery.enabled = desk.vacuum.enabled = True
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        sim = Sim()
        # A syntactically valid MQTT ID can be unsuitable for display. It
        # stays usable when typed by the owner, never as an empty option.
        opaque = "sauger-20261231"
        sim.g.accounts[opaque] = {"link": secrets.token_hex(16)}
        sim.g.links[opaque] = sim.g.accounts[opaque]["link"]
        sim.g.feeds[opaque] = v.Feed()
        sim.g.feeds[opaque].ingest("$state", b"ready")
        sim.g.feeds[opaque].ingest(v.STATUS, b"docked")
        desk.vacuum.call = sim.call
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        ids = sorted(device_id("valetudo", n) for n in ("one", "two"))
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(kind="valetudo", id=i, via="mDNS", profiles=["Eureka E20 Evo Plus"]) for i in ids]))
        await desk.discovery.robots()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda _: errors.append(True))
                page.on("request", lambda r: external.append(True)
                        if r.url.startswith("http") and not r.url.startswith(origin) else None)
                page.set_default_timeout(7000)
                await page.goto(origin)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await ordinary_browser(page)
                for selector in ("#work", "#nodesNav"):
                    await page.click(selector)
                rows = page.locator("#discoveryList .discoveryRow").filter(has_text="Eureka E20 Evo Plus")
                await expect(rows).to_have_count(2)
                await rows.nth(1).get_by_role("button", name="Einrichten", exact=True).click()
                await expect(page.locator("#vacSource")).to_contain_text(ids[1][:8])
                # A reordering of like-named devices must not change the selected source.
                rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
                    dict(kind="valetudo", id=i, via="mDNS", profiles=["Eureka E20 Evo Plus"]) for i in reversed(ids)]))
                await expect(page.locator("#vacGuide")).to_be_hidden()
                await page.click("#vacUnlockButton")
                await page.fill("#deviceCode", integration.secret("login"))
                await page.click("#deviceUnlock")
                await expect(page.locator("#vacGuide")).to_be_visible()
                await expect(page.locator("#vacSource")).to_contain_text(ids[1][:8])
                await expect(page.locator("#vacKnown")).to_have_value("")
                hint = page.locator("#vacBindHint")
                await expect(hint).to_be_visible()
                await expect(hint).to_contain_text("Gerätestufe 3 und eine Bestätigung")
                await expect(hint).to_contain_text("Ohne aktiven Adminzugang")
                await expect(hint).to_contain_text("Regeln gibst du separat frei")
                await expect(page.locator("#vacKnown")).to_have_value("")
                await expect(page.locator("#vacBind")).to_be_disabled()
                await expect(page.locator("#vacFoundList")).not_to_contain_text(opaque)
                hidden = page.locator("#vacFoundList li").filter(has_text="manuell eingeben")
                await expect(hidden).to_have_count(1)
                await expect(hidden.locator("button")).to_have_count(0)
                self.assertEqual(await page.locator("#vacChoice option").all_text_contents(),
                                 ["Kennung auswählen", "flur"])
                await page.clock.install()
                await page.fill("#vacKnown", opaque)
                await page.click("#vacCheck")
                await expect(page.locator("#vacBind")).to_be_enabled()
                await page.clock.fast_forward(61000)
                await expect(page.locator("#vacBind")).to_be_disabled()
                await expect(page.locator("#vacCheckResult")).to_contain_text("erneut prüfen")
                self.assertFalse(desk.vacuum.rows() or sim.sent)
                await page.click("#vacCheck")
                await expect(page.locator("#vacBind")).to_be_enabled()
                await page.evaluate("deviceSetup.open=true")
                await page.click("#deviceLock")
                await expect(page.locator("#vacGuide")).to_be_hidden()
                self.assertFalse(await page.input_value("#vacKnown"))
                self.assertFalse(desk.vacuum.rows() or sim.sent)
                await page.fill("#deviceCode", integration.secret("login"))
                await page.click("#deviceUnlock")
                await expect(page.locator("#vacGuide")).to_be_visible()
                await expect(page.locator("#vacBind")).to_be_disabled()
                self.assertTrue(await page.locator("#vacSetup").evaluate("e => e.scrollWidth <= e.clientWidth+1"))
                await page.select_option("#vacChoice", "flur")
                await page.click("#vacCheck")
                await expect(page.locator("#vacBind")).to_be_enabled()
                await page.fill("#vacKnown", "anderer")
                await expect(page.locator("#vacBind")).to_be_disabled()
                await page.click("#vacCheck")
                await expect(page.locator("#vacCheckResult")).to_contain_text("Keine passende")
                await page.fill("#vacKnown", "flur")
                await page.click("#vacCheck")
                await page.click("#vacBind")
                await expect(page.locator("#preview")).to_contain_text(ids[1][:8])
                await page.keyboard.press("Escape")
                await expect(page.locator("#confirm")).to_be_hidden()
                self.assertFalse(desk.vacuum.rows())
                await page.set_viewport_size({"width": 1280, "height": 920})
                await page.click("#vacCheck")
                await page.click("#vacBind")
                await page.fill("#extraCode", integration.secret("login"))
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#vacSelect")).to_have_value("flur")
                await expect(page.locator("#vacSetup")).to_be_hidden()
                await expect(page.locator('[data-vac="start"]')).to_be_disabled()
                row, = desk.vacuum.rows()
                self.assertEqual((row["cap"], row["source"]), (2, ids[1]))
                self.assertFalse(sim.sent or external or errors)
            finally:
                await browser.close()

    async def test_new_access_without_sending_any_command(self):
        desk = self.front.desk
        desk.discovery.enabled = desk.vacuum.enabled = True
        desk.discovery.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "services.json"
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
        source = device_id("valetudo", "new")
        rpc.save(desk.discovery.path, dict(at=time.monotonic(), status="ready", items=[
            dict(kind="valetudo", id=source, via="SSDP", profiles=["Valetudo"])]))
        sim = Sim()
        registrations, commands = [], []
        ca = ssl.DER_cert_to_PEM_cert(bytes(256))

        async def service(kind, op, **args):
            self.assertEqual(kind, "vacuum")
            if op == "setup":
                return dict(host="192.168.65.2", port=8884, ca=ca)
            if op == "register":
                self.assertEqual(args["source"], source)
                self.assertTrue(bool(re.fullmatch("[a-f0-9]{64}", args["robot"])))
                registrations.append(args["device"])
                gate = sim.g
                gate.accounts[args["device"]] = dict(scope=args["scope"], source=source)
                gate.feeds[args["device"]] = v.Feed()
                gate.links[args["device"]] = secrets.token_hex(16)
                return {"added": True}
            if op not in ("pair", "discover", "checkPair", "view", "reservations"):
                commands.append(op)
                raise ValueError()
            return await sim.call(kind, op, **args)

        desk.vacuum.call = service
        await desk.discovery.exclusions()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"])
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors, external = [], []
                origin = str(self.site.make_url("/"))
                page.on("pageerror", lambda _: errors.append(True))
                page.on("request", lambda r: external.append(True)
                        if r.url.startswith("http") and not r.url.startswith(origin) else None)
                page.set_default_timeout(7000)
                await page.goto(origin)
                await page.fill("#code", integration.secret("login"))
                await page.click("#login button")
                await ordinary_browser(page)
                for selector in ("#work", "#nodesNav", "#deviceSetup summary"):
                    await page.click(selector)
                await page.fill("#deviceCode", integration.secret("login"))
                await page.click("#deviceUnlock")
                await expect(page.locator("#deviceLock")).to_be_visible()
                rows = page.locator("#discoveryList .discoveryRow").filter(has_text="SSDP")
                await rows.get_by_role("button", name="Einrichten", exact=True).click()
                await page.click("#vacNew summary")
                await page.fill("#vacNewId", "unten")
                for accept in (False, True):
                    await page.click("#vacGenerate")
                    await expect(page.locator("#vacRegister")).to_be_disabled()
                    self.assertTrue(await page.evaluate("""() => {
                      const p=document.getElementById("vacPassword");
                      return p.type==="password" && p.value.length===64 &&
                        !JSON.stringify([localStorage,sessionStorage]).includes(p.value);
                    }"""))
                    await page.click("#vacReveal")
                    await page.check("#vacSecured")
                    await page.click("#vacRegister")
                    await expect(page.locator("#preview")).to_contain_text("MQTT-Zugang für unten")
                    self.assertTrue(await page.evaluate("""() => {
                      const p=document.getElementById("vacPassword");
                      return p.type==="password" && !document.getElementById("preview").textContent.includes(p.value);
                    }"""))
                    self.assertFalse(registrations)
                    if accept:
                        await page.fill("#extraCode", integration.secret("login"))
                        await page.click('#confirm button[value="yes"]')
                    else:
                        await page.keyboard.press("Escape")
                    await expect(page.locator("#vacDraft")).to_be_hidden()
                    self.assertTrue(await page.evaluate("() => !document.getElementById('vacPassword').value"))
                await expect(page.locator("#vacConfig")).to_be_visible()
                await expect(page.locator("#vacUser")).to_have_text("robot-unten")
                self.assertTrue(await page.locator("#vacSetup").evaluate("e => e.scrollWidth <= e.clientWidth+1"))
                self.assertTrue(await page.input_value("#vacCA") == ca)
                await page.click("#vacCheck")
                await expect(page.locator("#vacCheckResult")).to_contain_text("Keine passende")
                await expect(page.locator("#vacBind")).to_be_disabled()
                self.assertFalse(desk.vacuum.rows())
                feed = sim.g.feeds["unten"]
                feed.ingest("$state", b"ready")
                feed.ingest(v.STATUS, b"docked")
                await desk.discovery.robots()
                await page.click("#vacSetupClose")
                await rows.get_by_role("button", name="Einrichten", exact=True).click()
                await expect(page.locator("#vacKnown")).to_have_value("unten", timeout=11000)
                await expect(page.locator("#vacMatch")).to_contain_text("vorausgewählt")
                await expect(page.locator("#vacBind")).to_be_disabled()
                await page.click("#vacCheck")
                await expect(page.locator("#vacBind")).to_be_enabled()
                # A retained value is not proof of a new report from this connection.
                feed.values["state"] = (time.monotonic() - v.FRESH - 2, "docked", 1)
                feed.ingest(v.STATUS, b"docked", retained=True)
                await desk.discovery.robots()
                await page.evaluate("window.reloadDevicePanels()")
                await expect(page.locator("#vacKnown")).to_have_value("", timeout=11000)
                await expect(page.locator("#vacBind")).to_be_disabled()
                self.assertFalse(desk.vacuum.rows() or sim.sent)
                feed.ingest(v.STATUS, b"docked")
                await desk.discovery.robots()
                await page.evaluate("window.reloadDevicePanels()")
                await expect(page.locator("#vacKnown")).to_have_value("unten", timeout=11000)
                await expect(page.locator("#vacBind")).to_be_disabled()
                self.assertFalse(desk.vacuum.rows() or sim.sent)
                await page.fill("#vacKnown", "eigene-wahl")
                await expect(page.locator("#vacMatch")).to_be_empty()
                await page.select_option("#vacChoice", "unten")
                await page.click("#vacCheck")
                await expect(page.locator("#vacBind")).to_be_enabled()
                await page.click("#vacBind")
                await page.fill("#extraCode", integration.secret("login"))
                await page.click('#confirm button[value="yes"]')
                await expect(page.locator("#vacSelect")).to_have_value("unten")
                await expect(page.locator("#guideTitle")).to_contain_text("Eingerichtet")
                self.assertEqual(registrations, ["unten"])
                self.assertEqual(desk.vacuum.rows()[0]["cap"], 2)
                with desk.db:
                    desk.db.execute("DELETE FROM vacuums WHERE device=?", ("unten",))
                await page.evaluate("window.reloadDevicePanels()")
                await expect(page.locator("#vacSelect option")).to_have_count(0)
                await expect(page.locator("#setupGuide")).to_be_hidden(timeout=2500)
                await expect(page.locator("#guideReceipt")).to_contain_text("erneut auswählen")
                self.assertFalse(sim.sent or commands or external or errors)
                self.assertFalse(await page.input_value("#vacCA"))
            finally:
                await browser.close()

    async def check_vacuum_actions(self, page, sim, confirm):
        async def actions(status, allowed, reason):
            await page.locator("#vacState").filter(has_text=status).wait_for()
            await page.locator("#vacNotice").filter(has_text=reason).wait_for()
            for action in ("start", "pause", "empty", "home", "locate"):
                self.assertEqual(await page.is_enabled(f'[data-vac="{action}"]'), action in allowed)
            for button in ("#vacSim", "#vacClean"):
                self.assertEqual(await page.is_enabled(button), "start" in allowed)
            self.assertTrue(await page.is_enabled("#vacStop"))

        docked = {"start", "empty", "home", "locate"}
        await actions("An der Station", docked, "Pause ist nur")
        await page.click('[data-vac="start"]')
        await page.wait_for_selector("#confirm[open]")
        sim.feed.ingest(v.STATUS, b"cleaning")
        await confirm("Reinigung starten")
        await page.locator("#deskMessage").filter(has_text="kein neuer Start").wait_for()
        await actions("Reinigung läuft", {"pause", "home", "locate"}, "Absaugen ist nur")
        sim.feed.ingest(v.STATUS, b"paused")
        await actions("Pausiert", {"start", "home", "locate"}, "Pause ist nur")
        await page.select_option("#vacMode", "vacuum")
        self.assertTrue(await page.is_disabled("#vacClean"))
        self.assertTrue(await page.is_enabled('[data-vac="start"]'))
        await page.select_option("#vacMode", "")
        sim.feed.values["state"] = (time.monotonic() - v.FRESH - 1, "docked", 1)
        await actions("Fahrstatus veraltet", set(), "Kein aktueller Gerätestatus")
        await expect(page.locator("#vacState")).to_contain_text("letzte Meldung vor")
        await expect(page.locator("#vacNotice")).to_contain_text("Bindung bleibt bestehen")
        sim.feed.ingest(v.STATUS, b"docked")
        await actions("An der Station", docked, "Pause ist nur")
        self.assertFalse(sim.sent)

    async def check_speaker(self, page, sim, confirm, desk):
        def sample(n):
            sim.feed.ingest(v.COMMANDS["volume"], str(n).encode())

        async def tick():
            await desk.vacuum.tick(desk.vacuum.rows("Allgemein")[0])

        sim.feed.ingest(v.STATUS, b"docked")
        await page.click("#vacAudio summary")
        await expect(page.locator("#vacVolumeHint")).to_contain_text("MQTT")
        await expect(page.locator("#vacSlider")).to_be_hidden()
        before = len(sim.sent)
        sim.feed.ingest(v.COMMANDS["volume"] + "/$settable", b"true", True)
        sample(57)
        await expect(page.locator("#vacVolume")).to_have_value("57")
        await page.locator("#vacVolume").press("ArrowLeft")
        await expect(page.locator("#vacPercent")).to_have_text("56 %")
        await page.click("#vacSetVolume")
        await expect(page.locator("#preview")).to_contain_text("57 % → 56 %")
        await page.keyboard.press("Escape")
        await expect(page.locator("#confirm")).to_be_hidden()
        await page.click("#vacMute")
        await expect(page.locator("#preview")).to_contain_text("57 % → 0 %")
        self.assertEqual(len(sim.sent), before)
        await confirm("Lautstärke des Saugers")
        await expect(page.locator("#deskMessage")).to_contain_text("Rückmeldung")
        sample(0)
        await tick()
        await expect(page.locator("#vacRestore")).to_be_enabled()
        await expect(page.locator("#vacRestore")).to_contain_text("57 %")
        await expect(page.locator("#vacMute")).to_be_disabled()
        await page.click("#vacRestore")
        await confirm("0 % → 57 %")
        await expect(page.locator("#deskMessage")).to_contain_text("Rückmeldung")
        sample(57)
        await tick()
        await expect(page.locator("#vacQuietSave")).to_be_disabled()
        desk.automation = True
        allow(desk, "Allgemein", "vacuum", desk.vacuum.rows("Allgemein")[0], auto=True)
        await expect(page.locator("#vacQuietSave")).to_be_enabled()
        await page.fill("#vacQuietFrom", "23:00")
        await page.click("#vacQuietSave")
        await confirm("23:00–07:00")
        await expect(page.locator("#vacQuietHint")).to_contain_text("Aktiv")
        await page.click("#vacQuietEnd")
        await confirm("Nachtruhe beenden")
        await expect(page.locator("#vacQuietHint")).to_contain_text("Aus")
        await page.click("#vacRelay")
        await confirm("Störungen über JARVIS")
        await expect(page.locator("#vacRelayHint")).to_contain_text("Aktiv")
        self.assertTrue(await page.evaluate("() => vacAudio.scrollWidth <= vacAudio.clientWidth+2"))
        await page.click("#deskClose")
        with patch.object(desk.life, "quiet", return_value=False):
            await self.check_fault_audio(page, sim, tick)
        await page.click("#work")
        await page.click("#nodesNav")
        await page.evaluate("() => {vacAudio.open=true;}")
        await page.click("#vacRelay")
        await confirm("Meldungen beenden")
        await expect(page.locator("#vacRelayHint")).to_contain_text("Aus")
        await page.evaluate("() => refresh()")
        await expect(page.locator("#vacFault")).to_be_hidden()
        self.assertEqual([v for _, v in sim.sent[before:]], ["0", "57"])

    async def check_fault_audio(self, page, sim, tick):
        # Mock only synthesis and playback. The real status route rechecks the
        # project, permission and speaker lock even after synthesis has begun.
        wav = io.BytesIO()
        with wave.open(wav, "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            stream.writeframes(bytes(320))
        spoken = []
        locked = False

        async def mock_tts(route):
            nonlocal locked
            spoken.append(route.request.post_data_json["text"])
            if len(spoken) == 1:
                locked = True
            await route.fulfill(status=200, content_type="audio/wav", body=wav.getvalue())

        await page.route("**/api/audio/tts", mock_tts)
        await page.evaluate("""() => {
            window.played=0;
            output.play=async()=>{++window.played;output.onended();};
            $("speak").checked=true;
            $("speak").onchange();
        }""")
        async def announce(expired=False):
            await page.evaluate("""async expired => {
                const state=await (await api("status")).json();
                if(expired)state.vacuumFaults.unshift({kind:"robot",speak:true,id:"already-cleared"});
                vacuumNotice({...state, voice:true});
                await playback;
            }""", expired)

        def browser_mode(sid):
            return ("locked" if locked else "verified", True, "")

        # A remembered browser can read aloud without an active microphone.
        with (patch.object(self.front.speakers, "state", return_value="locked"),
              patch.object(self.front.speakers, "browser_mode", side_effect=browser_mode)):
            sim.feed.ingest(v.STATUS, b"error")
            sim.feed.ingest("StatusStateAttribute/error_description", b"SYNTHETIC IGNORE THIS")
            await tick()
            await announce()
            await expect(page.locator("#vacFault")).to_have_text("Der Saugroboter meldet eine Störung.")
            self.assertEqual(spoken, ["Der Saugroboter meldet eine Störung."])
            self.assertEqual(await page.evaluate("window.played"), 0)
            locked = False
            sim.feed.ingest(v.STATUS, b"idle")
            sim.feed.ingest(v.DOCK, b"error")
            await tick()
            await announce(expired=True)
            await announce()
            self.assertEqual(len(spoken), 2)
            self.assertEqual(spoken[-1], "Die Station des Saugroboters meldet eine Störung.")
            self.assertEqual(await page.evaluate("window.played"), 1)
        await page.unroute("**/api/audio/tts", mock_tts)

    async def test_vacuum(self):
        desk = self.front.desk
        desk.vacuum.enabled = True
        sim = Sim()
        sim.feed.ingest(v.MAP, grid())
        desk.vacuum.call = sim.call
        desk.set_policy("Allgemein", 4, dict.fromkeys(authority.TOOLS, 4))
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

                try:
                    await page.goto(origin)
                    await page.fill("#code", key)
                    await page.click("#login button")
                    await ordinary_browser(page)
                    await page.click("#work")
                    await page.click("#nodesNav")
                    await page.fill("#nodeRoom", "Wohnzimmer")
                    await page.click("#nodeAddObject")
                    await page.fill('#nodeObjects input[data-key="name"]', "Sofa")
                    await page.click("#nodeRoomSave")
                    await confirm("Wohnzimmer")
                    await page.wait_for_selector("#nodeMap .nodeItem")
                    await page.press("#guideStart", "Enter")
                    await page.get_by_role("button", name="Sauger mit MQTT-Zugang").press("Enter")
                    await expect(page.locator("#vacId")).to_be_focused()
                    await page.press("#guideCancel", "Enter")
                    self.assertFalse(desk.vacuum.rows() or sim.sent)
                    await page.click("#guideStart")
                    await page.get_by_role("button", name="Sauger mit MQTT-Zugang").click()
                    for invalid in ("nicht-registriert", "kein/thema"):
                        await page.get_by_label("Vorhandene MQTT-Kennung").fill(invalid)
                        await page.select_option("#vacCap", "2")
                        await page.click("#vacPair")
                        hint = page.locator("#deskMessage").filter(has_text="Bindung nicht möglich")
                        await hint.wait_for()
                        if "/" in invalid:
                            await expect(hint).to_contain_text("1 bis 31")
                        else:
                            await expect(hint).to_contain_text("Verbindung zum B1-Dienst")
                        self.assertIn("kein Fahrbefehl", await hint.text_content())
                        self.assertNotIn("Unbestätigte Befehle", await hint.text_content())
                        self.assertFalse(desk.vacuum.rows())
                        self.assertFalse(sim.sent)
                    await page.fill("#vacId", "flur")
                    await page.select_option("#vacCap", "4")
                    await page.click("#vacPair")
                    await confirm("Roboter binden")
                    await expect(page.locator("#guideTitle")).to_contain_text("Eingerichtet · flur")
                    await page.click("#guideCancel")
                    await page.wait_for_selector('#vacVitals:has-text("90 %")')
                    notice = page.locator("#vacNotice")
                    await expect(notice).to_contain_text("Adminzugang")
                    await expect(notice).to_contain_text("diesen Browser")
                    await expect(notice).to_be_visible()
                    self.assertTrue(await page.is_disabled('[data-vac="start"]'))
                    self.assertTrue(await page.is_enabled("#vacStop"))
                    self.assertFalse(sim.sent)
                    await page.click("#deviceSetup summary")
                    await page.fill("#deviceCode", key)
                    await page.click("#deviceUnlock")
                    await page.click("#deviceList")
                    await page.select_option("#accessDevice", label="Sauger · flur (flur)")
                    await page.select_option("#accessActor", label="Dieser Browser")
                    await page.fill("#accessCode", key)
                    await page.click("#deviceAllow")
                    await page.locator("#preview").filter(has_text="Dieser Browser").wait_for()
                    await page.click('#confirm button[value="yes"]')
                    await page.locator("#deviceGrants").filter(has_text="Dieser Browser").wait_for()
                    await page.click("#deviceLock")
                    await self.check_vacuum_actions(page, sim, confirm)
                    await page.click("#vacMapping summary")
                    await page.click("#vacLink")
                    await confirm("Raum zuordnen")
                    await page.wait_for_selector("#nodeMap .vacMarker")
                    await page.select_option("#vacTarget", "room/Wohnzimmer")
                    await page.click("#vacSim")
                    await page.wait_for_selector('#deskMessage:has-text("Simulation")')
                    self.assertFalse(sim.sent)
                    await page.click("#vacClean")
                    await confirm("Raum reinigen")
                    await page.wait_for_selector('#vacNotice:has-text("Rückmeldung")')
                    self.assertEqual(len(sim.sent), 1)
                    self.assertIn("MapSegmentationCapability", sim.sent[0][0])
                    await page.click("#vacStop")
                    await page.wait_for_selector('#deskMessage:has-text("STOP gesendet")')
                    self.assertEqual(sim.sent[-1][1], "STOP")
                    sent = list(sim.sent)
                    await page.click("#surveyPanel > summary")
                    await page.click("#surveyReport")
                    await page.wait_for_selector('#surveyMeta:has-text("Live-Vorschau")')
                    self.assertTrue(await page.is_disabled("#surveyRows input"))
                    await page.click("#surveyStart")
                    await confirm("Messreihe beginnen")
                    await page.wait_for_selector('#surveyStatus:has-text("Erfassung aktiv")')
                    for _ in range(2):
                        sim.feed.ingest(v.STATUS, b"cleaning")
                        sim.feed.ingest(v.MAP, grid())
                        sim.feed.ingest(v.STATUS, b"docked")
                        sim.feed.ingest(v.MAP, grid())
                        await desk.vacuum.tick(desk.vacuum.rows("Allgemein")[0])
                        await asyncio.gather(*tuple(desk.vacuum.tasks))
                    await page.wait_for_selector('#surveyStatus:has-text("2 Fahrten")')
                    await page.click("#surveySetup summary")
                    for i, (axis, cm) in enumerate([("width", "320"), ("depth", "220")]):
                        await page.select_option(f"#surveyRef{i}", axis + "/Wohnzimmer")
                        await page.fill(f"#surveyCm{i}", cm)
                    await page.click("#surveyReport")
                    await page.wait_for_selector('#surveyMeta:has-text("Restabweichung")')
                    self.assertEqual(await page.locator("#surveyMap rect").count(), 2)
                    self.assertFalse(await page.is_checked("#surveyRows input"))
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(300)
                    self.assertTrue(
                        await page.evaluate(
                            "() => nodeWorkspace.scrollWidth <= nodeWorkspace.clientWidth+2"
                        )
                    )
                    await page.check("#surveyRows input")
                    await page.click("#surveyApply")
                    await confirm("320 × 220")
                    await page.wait_for_selector("#surveyUndo:enabled")
                    await page.click("#surveyPanel > details > summary")
                    async with page.expect_download() as grab:
                        await page.click("#surveyExport")
                        await confirm("Sweet Home 3D")
                    download = await grab.value
                    self.assertEqual(download.suggested_filename, "B1-Grundriss.sh3d")
                    with ZipFile(await download.path()) as archive:
                        self.assertIn(b'x="320"', archive.read("Home.xml"))
                    self.assertEqual(sim.sent, sent)
                    await self.check_speaker(page, sim, confirm, desk)
                    await page.click("#deskClose")
                    self.assertEqual(await page.text_content("#surveyStatus"), "")
                    self.assertEqual(await page.text_content("#vacVitals"), "")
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
