"""Authenticated profile, enrollment, voice command review and hard stop in Chromium. Silent test inputs."""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / folder) for folder in (".", "tests")]
import test_speakers as fixture
import test_cameras


class Browser(fixture.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = os.environ.copy()
        await super().asyncSetUp()
        os.environ.update(env)
        self.bypass_signal()
        self.h.stations.device = "local-test"
        self.h.stations.binding = "a" * 64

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
                        '#voiceChannels [data-channel="browser"] [data-permission="pair"]'
                    ).count(),
                    0,
                )
                await page.check('#voiceChannels [data-channel="cam/diele"] [data-permission="pair"]')
                await page.check('#voiceChannels [data-channel="cam/diele"] [data-permission="scene"]')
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
                await page.select_option('#voiceChannels [data-source="browser"]', "3")
                await page.check('#voiceChannels [data-channel="browser"] [data-permission="context"]')
                await page.select_option('#voiceChannels [data-source="device"]', "3")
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
                self.assertEqual(next(iter(self.h.vault.profiles(self.p))).rights, {"browser": ["context"]})
                await page.fill("#voiceCode", self.code)
                await page.click("#voiceArm")
                await page.wait_for_selector("#voiceState:has-text('Stimmprüfung aktiv')")
                await page.click("#voiceClose")
                # All four browser inputs must acquire separate wake states and release their tracks.
                await page.evaluate("""() => {
                    output.setSinkId=async () => {};
                    const devices=[1,2,3].map(i=>({kind:"audioinput", deviceId:"mic"+i}));
                    devices.push({kind:"audiooutput",deviceId:"room-a",label:"Diele"});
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
                page.once("dialog", lambda dialog: asyncio.create_task(dialog.accept()))
                await page.click("#stationStart")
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
