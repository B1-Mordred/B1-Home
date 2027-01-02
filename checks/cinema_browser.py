"""Real console, gateway and headless browser, temporary NAS and synthetic Plex fixtures."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from PIL import Image
from playwright.async_api import async_playwright

from browser_roles import ordinary_browser

sys.path[:0] = [".", "tests"]
from test_integration import secret

from app import authority
from app import web as ui
from app.cinema.gateway import Gateway
from app.discovery.lan import key


async def device_views(page, creality):
    await creality.locator(".dvLaunch").click()
    ready = '#deviceView[open][data-model="k2"] #dvCanvas[aria-busy=false]'
    await page.wait_for_selector(ready)
    assert await page.inner_text("#dvModel") == "Creality K2"
    assert await page.inner_text("#dvState") == "Online"
    assert await page.locator("#dvPart option").count() > 5
    await page.evaluate("window.initialFrame=dvCanvas.toDataURL()")
    await page.press("#dvCanvas", "ArrowRight")
    await page.click('#deviceView [aria-label="Vergrößern"]')
    await page.wait_for_selector(ready)
    assert await page.evaluate("dvCanvas.toDataURL()!==window.initialFrame")
    await page.evaluate("delete window.initialFrame")
    await page.click('#deviceView [aria-label="Zerlegt"]')
    await page.select_option('#deviceView [aria-label="Explosionsachse"]', "0")
    await page.select_option("#dvPart", label="Druckkopf")
    await page.click('#deviceView [aria-label="Schnitt"]')
    await page.wait_for_selector('#deviceView [aria-label="Schnitttiefe"]')
    await page.wait_for_selector(ready)
    await page.set_viewport_size({"width": 390, "height": 844})
    assert await page.evaluate("deviceView.scrollWidth<=deviceView.clientWidth+1")
    await page.click("#dvClose")
    assert await page.inner_text("#dvTitle") == ""
    await creality.scroll_into_view_if_needed()
    assert await page.evaluate("discoveryList.scrollWidth<=discoveryList.clientWidth+1")
    await page.set_viewport_size({"width": 1280, "height": 800})


async def until(page, expression):
    async with asyncio.timeout(12):
        while not await page.evaluate(expression):
            await asyncio.sleep(0.1)


async def photo_tabs(page, server):
    second = await page.context.new_page()
    try:
        second.set_default_timeout(10000)
        await second.goto(str(server.make_url("/")))
        await second.click("#dockToggle")
        await second.click("#dockCinema")
        await until(second, "cinemaNow.textContent.includes('Wird angezeigt')")
        assert await second.inner_text("#cinemaNow .cinemaPosition") == "Wird angezeigt"
        assert await second.locator("#cinemaNow button").all_text_contents() == ["Hier übernehmen", "Stopp"]
        assert await page.is_hidden(".b1Player .mediaTime")
        await second.get_by_role("button", name="Hier übernehmen").click()
        await until(second, "document.querySelector('.b1Player img')?.naturalWidth===120")
        await page.wait_for_selector(".b1Player", state="hidden")
        await page.click('#cinemaNow button:has-text("Stopp")')
        await second.wait_for_selector(".b1Player", state="hidden")
    finally:
        await second.close()


async def delayed_controls(page, remote):
    # Hold only the owner's regular status traffic until both commands are accepted.
    release = asyncio.Event()

    async def delay(route):
        if route.request.post_data_json.get("op") in ("current", "event"):
            await asyncio.wait_for(release.wait(), 10)
        await route.continue_()

    async def pair(first, second):
        release.clear()
        for name in (first, second):
            async with remote.expect_response(lambda r: (
                r.url.endswith("/api/cinema") and r.request.post_data_json.get("op") == "control"
            )) as reply:
                await remote.locator("#cinemaNow").get_by_role("button", name=name, exact=True).click()
            assert (await reply.value).status == 200
        await until(remote, "cinemaNow.textContent.includes('ausstehend (2)')")
        release.set()

    await page.route("**/api/cinema", delay)
    try:
        await pair("+30 s", "Weiter")
        await until(page, """(() => {
            const a=document.querySelector('.b1Player audio');
            return a && !a.paused && a.currentTime>=46;
        })()""")
        await until(remote, "cinemaNow.textContent.includes('Läuft')&&!cinemaNow.textContent.includes('ausstehend')")
        await pair("Pause", "−30 s")
        await until(page, """(() => {
            const a=document.querySelector('.b1Player audio');
            return a && a.paused && a.currentTime>=16 && a.currentTime<30;
        })()""")
        await until(remote, "cinemaNow.textContent.includes('Pausiert')&&!cinemaNow.textContent.includes('ausstehend')")
    finally:
        release.set()
        await page.unroute("**/api/cinema", delay)
    await page.eval_on_selector(".b1Player audio", "a=>a.currentTime=16")
    await until(remote, "cinemaNow.textContent.includes('Pausiert · 0∶16')")


async def tabs(page, browser, server, media, share):
    second = await page.context.new_page()
    independent = await browser.new_page()
    try:
        for other in (second, independent):
            other.set_default_timeout(10000)
            await other.goto(str(server.make_url("/")))
            if other == independent:
                await other.fill("#code", secret("login"))
                await other.click("#login button")
            await other.wait_for_selector("#dockCinema:not([hidden])", state="attached")
        await page.click("#cinemaPlay")
        await until(page, "document.querySelector('.b1Player audio')?.currentTime>6")
        for other in (second, independent):
            assert not await other.locator(".b1Player audio").count()
            await other.click("#dockToggle")
            await other.click("#dockCinema")
            await other.wait_for_selector(".cinemaTile")
        assert not await independent.locator("#cinemaNow button").count()
        await page.eval_on_selector(".b1Player audio", "a=>{a.pause();a.currentTime=16}")
        await until(second, "cinemaNow.textContent.includes('Pausiert · 0∶16')")
        await delayed_controls(page, second)
        await second.click(".cinemaTile:has-text('Testfilm')")
        await until(second, "!cinemaPlay.disabled")
        await second.check("#cinemaLight")
        async with second.expect_response(lambda r: (
            r.url.endswith("/api/cinema") and r.request.post_data_json.get("op") == "start"
        )) as rejected:
            await second.press("#cinemaPlay", "Enter")
        assert (await rejected.value).status == 422
        await until(second, "cinemaNotice.textContent.includes('Kinolicht')")
        assert await page.eval_on_selector(".b1Player audio", "a=>a.paused && a.currentTime===16")
        error = await second.inner_text("#cinemaNotice")
        assert "Ohne Kinolicht abspielen" in error
        for revision in ("abgleich-1", "abgleich-2"):
            async with second.expect_response(lambda r: (
                r.url.endswith("/api/cinema") and r.request.post_data_json.get("op") == "list"
            )) as listed:
                media.revisions["Allgemein"] = revision
            assert (await (await listed.value).json())["revision"] == revision
            await second.wait_for_selector("#cinemaNotice + output[hidden]", state="attached")
            assert await second.inner_text("#cinemaNotice") == error
        await second.press("#cinemaLight", "Space")
        assert not await second.inner_text("#cinemaNotice")
        file = share / "Testfilm.webm"
        held = file.rename(share / "vorübergehend-fehlend")
        try:
            async with second.expect_response(lambda r: (
                r.url.endswith("/api/cinema") and r.request.post_data_json.get("op") == "start"
            )) as missing:
                await second.press("#cinemaPlay", "Enter")
            assert (await missing.value).status == 422
            await until(second, "cinemaNotice.textContent.includes('Quelle')")
        finally:
            held.rename(file)
        takeover = second.get_by_role("button", name="Hier übernehmen")
        original = await takeover.element_handle()
        await second.wait_for_event("response", predicate=lambda r: (
            r.url.endswith("/api/cinema") and r.request.post_data_json.get("op") == "current"
        ))
        await second.evaluate("() => new Promise(resolve => requestAnimationFrame(() => resolve()))")
        assert await original.evaluate("el => el.isConnected")
        assert "Quelle" in await second.inner_text("#cinemaNotice")
        await takeover.click()
        assert not await second.inner_text("#cinemaNotice")
        await until(second, "document.querySelector('.b1Player audio')?.currentTime===16")
        assert await second.eval_on_selector(".b1Player audio", "a=>a.paused")
        assert not await page.locator(".b1Player audio").count()
        await second.close()
        await page.get_by_role("button", name="Hier übernehmen").click()
        await until(page, "document.querySelector('.b1Player audio')?.currentTime===16")
        await page.click(".b1Player button")
        await until(page, "!cinemaResume.hidden&&cinemaResume.textContent.endsWith('0∶16')")
        await until(independent, "!!document.querySelector('.cinemaTile [data-progress]')")
        assert not await independent.locator(".b1Player audio").count()
    finally:
        if not second.is_closed():
            await second.close()
        await independent.close()


async def pagination(page, share, library):
    sizes = (0, 1, 35, 36, 37, 40, 72)
    paths = []
    for i in range(72):
        groups = " ".join(f"gruppe{n:03}" for n in sizes if i < n)
        path = share / f"Foto {i:03} {groups}.png"
        Image.new("RGB", (4, 4), (i, 0, 0)).save(path)
        paths.append(path)
    library.cache.clear()
    await page.select_option("#cinemaKind", "photo")
    await page.select_option("#cinemaOrder", "title")
    prev, nxt = page.locator("#cinemaPrev"), page.locator("#cinemaNext")

    async def check(start, total):
        end = min(start + 36, total)
        label = f"{start + 1}–{end} / {total}" if total else "Keine Treffer"
        await page.wait_for_function("s=>cinemaCount.textContent===s", arg=label)
        assert await prev.is_disabled() == (start == 0)
        assert await nxt.is_disabled() == (end == total)
        assert await page.locator(".cinemaTile").count() == end - start

    for n in sizes:
        await page.fill("#cinemaSearch", f"gruppe{n:03}")
        await page.press("#cinemaSearch", "Enter")
        await check(0, n)
        if n > 36:
            first = set(await page.locator(".cinemaTile strong").all_text_contents())
            await nxt.press("Enter")
            await check(36, n)
            assert first.isdisjoint(await page.locator(".cinemaTile strong").all_text_contents())
            await nxt.evaluate("b=>b.click()")
            await check(36, n)
            await prev.press("Space")
            await check(0, n)
    for path in paths[1:]:
        path.unlink()
    library.cache.clear()
    await nxt.press("Enter")
    await check(0, 1)


async def plex_progress(browser):
    """Use a real web session and gateway with a completely synthetic Plex catalog."""
    with (
        tempfile.TemporaryDirectory() as d,
        patch.object(ui, "key", secret),
        patch.dict(os.environ, {"B1_CINEMA_READY": "true", "B1_ENDPOINT_MODE": "local"}),
    ):
        root = Path(d)
        (root / "remote.token").write_text("only-a-test")
        source = dict(id="remote", name="Testquelle", project="Allgemein",
                      type="plex", url="https://plex.invalid")
        (root / "zweite").mkdir()
        second = dict(id="zweite", name="Weitere Quelle", project="Allgemein", type="nas")
        tv = dict(id="salon", name="Testschirm", room="Salon", type="samsung",
                  ip="192.168.10.77", project="Allgemein")
        gateway = Gateway({"sources": [source, second], "targets":[tv]}, None, root, root, True, store=root)
        plex = gateway.library.providers["remote"]
        plex.SLICE_PAGES = 1
        offsets = []
        waiting, release = asyncio.Event(), asyncio.Event()

        async def api(path, params=None):
            if params is None:
                return {"Directory": [{"key": "1", "type": "movie"}]}
            start = params["X-Plex-Container-Start"]
            offsets.append(start)
            if start == 1:
                waiting.set()
                await asyncio.wait_for(release.wait(), 12)
            return {"totalSize": 3, "Metadata": [{
                "type": "movie", "ratingKey": str(start + 1), "title": f"Film {start + 1}",
                "Media": [{"container": "mp4", "Part": [{"key": "/library/parts/1/1/test.mp4"}]}],
            }]}

        plex.api = api
        runner = web.AppRunner(gateway.app("web"))
        await runner.setup()
        sock = d + "/media.sock"
        try:
            await web.UnixSite(runner, sock).start()
            front = ui.Front(root, root / "step.json")
            front.desk.cinema.socket = sock
            front.desk.set_policy("Allgemein", 4, {key: 4 for key in authority.TOOLS})
            front.cache = (float("inf"), dict(fast=False, quality=False, hermes=False, voice=False,
                                              search=False, services={}, webEnabled=False))
            async with TestServer(front.app()) as server:
                front.port = server.port
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.set_default_timeout(10000)
                try:
                    await page.goto(str(server.make_url("/")))
                    await page.fill("#code", secret("login"))
                    await page.click("#login button")
                    await ordinary_browser(page)
                    await page.wait_for_selector("#dockCinema:not([hidden])", state="attached")
                    await page.click("#dockToggle")
                    await page.click("#dockCinema")
                    await asyncio.wait_for(waiting.wait(), 10)
                    assert await page.locator(".cinemaTile").count() == 1
                    assert await page.inner_text("#cinemaExtend") == "Einlesen pausieren"
                    assert await page.eval_on_selector("#cinemaPanel", "p=>p.scrollWidth<=p.clientWidth+1")
                    await page.click("#cinemaExtend")
                    release.set()
                    await until(page, "!dockCinema.hasAttribute('aria-busy')")
                    assert await page.inner_text("#cinemaExtend") == "Weiter einlesen"
                    assert await page.locator(".cinemaTile").count() == 1
                    assert offsets == [0, 1]
                    await page.click("#cinemaExtend")
                    await until(page, "cinemaExtend.hidden && document.querySelectorAll('.cinemaTile').length===3")
                    assert offsets == [0, 1, 2]
                    await page.click("#cinemaRefresh")
                    await until(page, "cinemaExtend.hidden && cinemaCount.textContent==='1–3 / 3'")
                    await until(page, "document.querySelector('#cinemaRefresh').getAttribute('aria-busy')===null")
                    assert offsets == [0, 1, 2] * 2
                    # The permission UI never fetches titles or needs real credentials.
                    await page.click("#cinemaSetup")
                    await page.fill("#mwCode", secret("login"))
                    await page.press("#mwCode", "Enter")
                    for active in (False, True):
                        await page.click("#mwBody [data-kind=remote]")
                        await page.click("#mwBody [data-kind=catalog]")
                        assert await page.is_checked("#mwCatalogEnabled") == active
                        assert await page.is_checked("#mwCatalogNight") == active
                        assert await page.is_disabled("#mwCatalogNight") != active
                        await page.click("#mwCatalogEnabled")
                        if not active:
                            await page.check("#mwCatalogNight")
                        else:
                            assert not await page.is_checked("#mwCatalogNight")
                        assert await page.eval_on_selector("#mediaWizard", "e=>e.scrollWidth<=e.clientWidth+1")
                        await page.click("#mwCatalogSave")
                        await page.wait_for_selector("#mwBody [data-kind=remote]")
                        assert await page.text_content("#mwClose") == "Schließen"
                        assert bool(front.desk.cinema.catalogs.permits("Allgemein")) != active
                    await page.click("#mwClose")
                    assert offsets == [0, 1, 2] * 2
                    # Enabling a snapshot invalidates the old RAM view. With storage
                    # switched off again, the next explicit selection must read anew.
                    assert "remote" not in gateway.library.cache
                    assert "remote" not in gateway.library.snapshots
                    # Inject only status metadata to exercise formatting in Chromium.
                    browse = gateway.library.browse

                    async def stale(*args):
                        return (await browse(*args)) | {"catalogs": [
                            {"name": "Testquelle", "stamp": 1767225600, "stale": True}
                        ]}

                    with patch.object(gateway.library, "browse", stale):
                        await page.select_option("#cinemaSource", "remote")
                        await until(page, "cinemaPanel.textContent.includes('kann veraltet sein') && "
                                          "cinemaExtend.hidden && cinemaCount.textContent==='1–3 / 3'")
                        assert "2026" in await page.inner_text("#cinemaPanel")
                        assert offsets == [0, 1, 2] * 3
                    assert await page.locator("#cinemaSource option").count() == 3
                    await page.click("#cinemaClose")
                    with patch.object(gateway.library,"browse",wraps=browse) as read:
                        await page.click("#dockToggle")
                        await page.click("#dockCinema")
                        await until(page, "!dockCinema.hasAttribute('aria-busy')")
                        assert await page.input_value("#cinemaSource") == "remote"
                        assert read.await_args_list[0].args[2]["source"] == "remote"
                    assert "Testschirm" not in await page.inner_text("#cinemaPanel")
                    assert await page.is_visible("#cinemaAccessHint")
                    await page.click("#cinemaAccess")
                    await page.fill("#deviceCode",secret("login"))
                    await page.click("#deviceUnlock")
                    await page.wait_for_selector("#deviceChoices")
                    label = await page.locator("#accessDevice option", has_text="Testschirm").inner_text()
                    await page.select_option("#accessDevice",label=label)
                    assert await page.inner_text("#accessActor option:checked") == "Dieser Browser"
                    for decision in ("no","yes"):
                        await page.fill("#accessCode", secret("login"))
                        await page.click("#deviceAllow")
                        await page.wait_for_selector('#preview:has-text("Testschirm")')
                        await page.click(f'#confirm button[value="{decision}"]')
                        await until(page, "desk.getAttribute('aria-busy')==='false'")
                        if decision=="no":
                            assert await page.locator("#deviceGrants button").count()==0
                    await page.select_option("#accessPurpose","auto")
                    await page.select_option("#accessPurpose","manual")
                    await page.click("#accessMedia")
                    await until(page, "cinemaPanel.open && cinemaTarget.options.length===2 && cinemaExtend.hidden")
                    assert await page.input_value("#cinemaTarget")=="browser"
                    assert await page.input_value("#cinemaSource")=="remote"
                    assert not gateway.sessions
                    await page.click("#cinemaAccess")
                    await page.click("#deviceGrants button")
                    await until(page, "desk.getAttribute('aria-busy')==='false'")
                    await page.click("#accessMedia")
                    await until(page, "cinemaPanel.open && cinemaTarget.options.length===1 && cinemaExtend.hidden")
                    assert "Testschirm" not in await page.inner_text("#cinemaPanel")
                    assert not gateway.sessions
                    # Closing during a pending page must not start a third page.
                    waiting.clear()
                    release.clear()
                    await page.click("#cinemaRefresh")
                    await asyncio.wait_for(waiting.wait(), 10)
                    await page.click("#cinemaClose")
                    release.set()
                    await until(page, "!cinemaRefresh.hasAttribute('aria-busy')")
                    assert offsets[-2:] == [0, 1]
                    # Return before the first list page launched through the same
                    # management button completes. Only that original request is delayed.
                    hold, resume = asyncio.Event(), asyncio.Event()
                    async def delayed_list(route):
                        if route.request.post_data_json["op"]=="list" and not hold.is_set():
                            hold.set()
                            await asyncio.wait_for(resume.wait(),12)
                        await route.continue_()
                    await page.route("**/api/cinema",delayed_list)
                    try:
                        await page.evaluate("openCinema.click()")
                        await asyncio.wait_for(hold.wait(),8)
                        await page.click("#cinemaAccess")
                        await page.wait_for_selector("#accessMedia")
                        await page.click("#accessMedia")
                        await until(page, "desk.getAttribute('aria-busy')==='false'")
                        assert await page.evaluate("cinemaPanel.open && openCinema.hasAttribute('aria-busy')")
                    finally:
                        resume.set()
                        await until(page, "!openCinema.hasAttribute('aria-busy')")
                        await page.unroute("**/api/cinema",delayed_list)
                    await page.click("#cinemaClose")
                    # A second tab changed the project before the next status update.
                    # No old selection or draft may reach the new project's list.
                    await page.evaluate("""() => {
                        cinemaSearch.value='Testfilter'; cinemaKind.value='movie';
                        cinemaRating.value='6'; cinemaOrder.value='title';
                        cinemaRoom.value='Testraum'; cinemaLight.checked=true;
                    }""")
                    queried=[]
                    async def switch_project(route):
                        payload=route.request.post_data_json
                        if payload["op"]=="state":
                            response=await route.fetch()
                            result=await response.json()
                            await route.fulfill(json=dict(result,project="Anderes Testprojekt"))
                        else:
                            if payload["op"]=="list":
                                queried.append(payload["project"])
                            await route.continue_()
                    await page.route("**/api/cinema",switch_project)
                    try:
                        await page.evaluate("openCinema.click()")
                        await until(page, "!openCinema.hasAttribute('aria-busy')")
                        assert not queried, "Bibliotheksabruf nach einem Projektwechsel"
                        assert await page.evaluate("""!cinemaPanel.open && !cinemaSearch.value &&
                            !cinemaKind.value && cinemaRating.value==='0' && cinemaOrder.value==='new' &&
                            !cinemaSource.value && !cinemaRoom.value && !cinemaLight.checked""")
                    finally:
                        await page.unroute("**/api/cinema",switch_project)
                    # Without tool access only a personal grant enables the player.
                    # Switch both ways without waiting for the six-second status poll.
                    front.desk.set_policy("Allgemein",4,dict(dict.fromkeys(authority.TOOLS,4),cinema=0))
                    status=await page.evaluate("refresh()")
                    assert status["setupOnly"]
                    assert await page.evaluate("management.media('Allgemein','salon')")
                    await until(page, "desk.getAttribute('aria-busy')==='false' && deviceSetup.open")
                    if await page.is_visible("#deviceUnlock"):
                        await page.fill("#deviceCode",secret("login"))
                        await page.click("#deviceUnlock")
                    await page.wait_for_selector("#deviceChoices")
                    assert "Testschirm" in await page.inner_text("#accessDevice option:checked")
                    await page.fill("#accessCode",secret("login"))
                    await page.click("#deviceAllow")
                    await page.click('#confirm button[value="yes"]')
                    await until(page, "desk.getAttribute('aria-busy')==='false'")
                    await page.click("#accessMedia")
                    await until(page, "cinemaPanel.open && !mediaWizard.open && cinemaTarget.options.length>0")
                    assert "Testschirm" in await page.inner_text("#cinemaTarget")
                    await page.click("#cinemaAccess")
                    await page.click("#deviceGrants button")
                    await until(page, "desk.getAttribute('aria-busy')==='false'")
                    await page.click("#accessMedia")
                    await until(page, "mediaWizard.open && !cinemaPanel.open")
                    assert await page.locator("#cinemaTarget option").count()==0
                    assert not gateway.sessions
                    assert not errors, errors
                    print("Plex · Zwischenstand, Pause, Fortsetzung, Neueinlesen und schmale Ansicht OK")
                finally:
                    release.set()
                    await page.close()
        finally:
            await runner.cleanup()


async def plex_only():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"),
                                           args=["--disable-dev-shm-usage", "--disable-background-networking"])
        try:
            await plex_progress(browser)
        finally:
            await browser.close()


async def run():
    with (
        tempfile.TemporaryDirectory() as d,
        patch.object(ui, "key", secret),
        patch.dict(
            os.environ,
            {
                "B1_CINEMA_READY": "true",
                "B1_ENDPOINT_MODE": "local",
                "B1_DISCOVERY_ENABLED": "true",
            },
        ),
    ):
        root = Path(d)
        share = root / "alben"
        share.mkdir()
        Image.new("RGB", (120, 180), "#235380").save(share / "Abend.png")
        with wave.open(str(share / "Testton.wav"), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", ""))
            file.writeframes(bytes(32000 * 60))
        await asyncio.to_thread(
            subprocess.run,
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=8:duration=14",
                "-f", "lavfi", "-i", "anullsrc=r=48000:d=14",
                "-map","0:v","-map","1:a","-map","1:a","-c:a","libopus",
                "-threads",
                "1",
                "-c:v",
                "libvpx",
                "-deadline",
                "realtime",
                str(share / "Testfilm.webm"),
            ],
            check=True,
        )
        config = {
            "sources": [{"id": "alben", "name": "NAS · Archiv", "type": "nas", "project": "Allgemein"}]
        }
        async with ClientSession() as http:
            store = root / ".private"
            store.mkdir()
            (root / "serien").mkdir()
            service = Gateway(config, http, root, store=store)
            runner = web.AppRunner(service.app("web"))
            await runner.setup()
            sock = d + "/c.sock"
            await web.UnixSite(runner, sock).start()
            try:
                front = ui.Front(root, root / "step.json")
                front.desk.cinema.socket = sock
                directory = front.desk.discovery
                directory.path = root / "directory.json"
                ident = "ab" * 16
                ref = key("media", ident)
                snapshot = {
                    "at": time.monotonic(),
                    "status": "ready",
                    "items": [
                        {"kind": "media", "via": "mDNS", "id": ref},
                        {
                            "kind": "vnc",
                            "via": "mDNS",
                            "id": key("vnc", "mock-screen"),
                            "profiles": ["RFB"],
                        },
                        {
                            "kind": "print3d",
                            "via": "mDNS",
                            "id": key("print3d", "mock-3d"),
                            "profiles": ["Creality K2"],
                        },
                        {
                            "kind": "printer",
                            "via": "mDNS",
                            "id": key("printer", "mock-printer"),
                            "profiles": ["IPP", "IPPS", "eSCL"],
                        },
                    ],
                }
                # Previously named Cast receivers with the same name in different rooms.
                twins = {}
                with front.desk.db:
                    for idx, (room, note) in enumerate((("Wohnzimmer", "Am Fenster"), ("Küche", "Über dem Tisch"))):
                        uid = ("cd" if idx else "ef") * 16
                        ident_tv = key("media", uid)
                        snapshot["items"].append(dict(id=ident_tv, kind="media", via="mDNS"))
                        twins[ident_tv] = dict(ip=f"192.168.10.{81+idx}", uuid=uid, via="mDNS",
                                              model="Token Muster" if idx else "", name="Gerät 192.168.10.81")
                        front.desk.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                                              ("Allgemein", ident_tv, "media", "mDNS", "Fernseher", room))
                        front.desk.db.execute("INSERT INTO discovery_notes VALUES(?,?,?)",
                                              ("Allgemein", ident_tv, note))
                directory.path.write_text(json.dumps(snapshot))
                service.setup.hints = root / "players.json"
                service.setup.hints.write_text(
                    json.dumps(
                        {
                            "at": snapshot["at"],
                            "players": {
                                **twins,
                                ref: {
                                    "ip": "192.168.10.77",
                                    "uuid": ident,
                                    "via": "mDNS",
                                    "model": "Testgerät",
                                    "name": "Wohnzimmer <b>TV</b>",
                                }
                            },
                        }
                    )
                )
                front.desk.set_policy("Allgemein", 4, {k: 4 for k in authority.TOOLS})
                front.cache = (
                    float("inf"),
                    {
                        "fast": False,
                        "quality": False,
                        "hermes": False,
                        "voice": False,
                        "search": False,
                        "services": {},
                        "webEnabled": False,
                    },
                )
                async with TestServer(service.app("loop")) as raw, TestServer(front.app()) as server, async_playwright() as pw:
                    service.loopback = str(raw.make_url("/watch/"))
                    front.port = server.port
                    browser = await pw.chromium.launch(
                        headless=True,
                        executable_path=os.getenv("CHROMIUM"),
                        args=[
                            "--disable-background-networking",
                            "--disable-dev-shm-usage",
                            "--autoplay-policy=no-user-gesture-required",
                        ],
                    )
                    try:
                        await plex_progress(browser)
                        errors = []
                        context = await browser.new_context(viewport={"width": 1280, "height": 800})
                        page = await context.new_page()
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.set_default_timeout(10000)
                        await page.goto(str(server.make_url("/")))
                        await page.fill("#code", secret("login"))
                        await page.click("#login button")
                        await ordinary_browser(page)
                        await page.wait_for_selector("#dockCinema:not([hidden])", state="attached")
                        await page.wait_for_selector("#deviceNoticeShow")
                        assert "VNC-Server" in await page.inner_text("#deviceNoticeText")
                        assert "Creality K2" in await page.inner_text("#deviceNoticeText")
                        await page.click("#deviceNoticeShow")
                        await page.wait_for_selector("#discoveryList .discoveryRow")
                        await page.wait_for_selector("#deviceNotice[hidden]", state="attached")
                        assert await page.input_value("#discoveryFilter") == "new"
                        rows = page.locator("#discoveryList .discoveryRow")
                        assert await rows.count() == 4
                        creality = rows.filter(has_text="Creality K2")
                        assert "3D-Drucker" in await creality.inner_text()
                        assert await creality.locator(".dvActions button").all_text_contents() == [
                            "Benennen"
                        ]
                        await device_views(page, creality)
                        screen = rows.filter(has_text="VNC-Server")
                        assert "mDNS · RFB" in await screen.inner_text()
                        assert await screen.locator(".dvActions button").all_text_contents() == [
                            "Benennen"
                        ]
                        printer = rows.filter(has_text="Drucker und Scanner")
                        assert "IPP · IPPS · eSCL" in await printer.inner_text()
                        assert await rows.locator('button:has-text("Einrichten")').count() == 1
                        await page.click('#discoveryList button:has-text("Einrichten")')
                        await page.fill("#mwCode", secret("login"))
                        await page.press("#mwCode", "Enter")
                        await page.wait_for_selector("#mwRoom")
                        assert await page.input_value("#mwName") == "Chromecast"
                        assert await page.input_value("#mwType") == "cast"
                        for width, room, note in ((1280, "Wohnzimmer", "Am Fenster"), (390, "Küche", "Über dem Tisch")):
                            await page.set_viewport_size({"width": width, "height": 844})
                            await page.click('#mwBody button:has-text("Zur Übersicht")')
                            await page.click('#mwBody button[data-kind="devices"]')
                            options = page.locator('#mwBody [data-kind="receiver"]')
                            choice = options.filter(has_text=note)
                            await choice.wait_for()
                            assert await options.filter(has_text="Fernseher").count() == 2
                            assert room in await choice.inner_text()
                            for text in ("192.168", "Token Muster", "<b>", "Testgerät"):
                                assert text not in await page.inner_text("#mwBody")
                            assert await page.locator("#mediaWizard").evaluate("e => e.scrollWidth<=e.clientWidth+1")
                            await choice.click()
                            assert await page.input_value("#mwName") == "Fernseher"
                            assert await page.input_value("#mwRoom") == room
                            assert await page.input_value("#mwNote") == note
                        await page.set_viewport_size({"width": 1280, "height": 800})
                        await page.click("#mwClose")
                        assert not service.targets
                        await page.click("#deskClose")
                        await page.click("#dockToggle")
                        await page.click("#dockCinema")
                        await page.wait_for_selector(".cinemaTile")
                        assert await page.locator(".cinemaTile").count() == 3
                        await page.click(".cinemaTile:has-text('Abend')")
                        assert await page.is_hidden("#cinemaMode") and await page.is_hidden("#cinemaTrack")
                        await page.click("#cinemaPlay")
                        await until(page, "document.querySelector('.b1Player img')?.naturalWidth===120")
                        await photo_tabs(page, server)
                        await page.wait_for_selector(".b1Player", state="hidden")
                        await page.fill("#cinemaSearch", "Testton")
                        await page.press("#cinemaSearch", "Enter")
                        await until(page, "document.querySelectorAll('.cinemaTile').length===1")
                        await page.click(".cinemaTile")
                        await until(page, "!cinemaPlay.disabled")
                        assert await page.locator("#cinemaMode option").all_text_contents() == [
                            "Original", "Kompatibel · MP3"
                        ]
                        await page.select_option("#cinemaMode","convert")
                        assert "MP3" in await page.inner_text("#cinemaFormat")
                        async with page.expect_response("**/api/cinema/watch/*") as audio_reply:
                            await page.click("#cinemaPlay")
                        assert (await audio_reply.value).headers["content-type"].startswith("audio/mpeg")
                        assert "MP3" in await page.inner_text(".b1Player .mediaFormat")
                        assert not await page.eval_on_selector(".b1Player audio","a=>a.controls")
                        await until(page, "document.querySelector('.mediaTime').textContent.endsWith('von 1∶00')")
                        await page.click(".streamControls button:has-text('Pause')")
                        assert await page.eval_on_selector(".b1Player audio", "a=>a.paused")
                        await page.click(".streamControls button:has-text('Wiedergabe')")
                        await until(page, "document.querySelector('.b1Player audio')?.currentTime>0.1")
                        await page.click(".b1Player header button")
                        await page.wait_for_selector(".b1Player", state="hidden")
                        await page.select_option("#cinemaMode","original")
                        await tabs(page, browser, server, front.desk.cinema, share)
                        await page.click("#cinemaPlay")
                        await until(page, "document.querySelector('.b1Player audio')?.currentTime>0.1")
                        await page.eval_on_selector(".b1Player audio", "a=>{a.pause();a.currentTime=12}")
                        await page.click(".b1Player button")
                        await page.wait_for_selector(".b1Player", state="hidden")
                        await until(page, "!cinemaResume.hidden&&cinemaResume.textContent.endsWith('0∶12')")
                        await until(page, "document.querySelector('.cinemaTile progress')?.value===12000")
                        await page.click(".cinemaTile")
                        await page.select_option("#cinemaMode","convert")
                        await page.click("#cinemaResume")
                        await until(page, "document.querySelector('.b1Player audio')?.currentTime>0.1")
                        await until(page, "document.querySelector('.mediaTime').textContent.startsWith('0∶12 von 1∶00')")
                        await page.click(".b1Player header button")
                        await page.wait_for_selector(".b1Player", state="hidden")
                        await page.select_option("#cinemaMode","original")
                        await page.click("#cinemaResume")
                        await until(page, "document.querySelector('.b1Player audio')?.currentTime>=12")
                        await page.eval_on_selector(".b1Player audio", "a=>{a.pause();a.currentTime=59.3}")
                        await page.click(".b1Player button")
                        await page.wait_for_selector(".b1Player", state="hidden")
                        await until(page, "cinemaResume.hidden&&!document.querySelector('.cinemaTile [data-progress]')")
                        await page.select_option("#cinemaOrder", "resume")
                        await until(page, "cinemaCount.textContent==='Keine Treffer'")
                        await page.select_option("#cinemaOrder", "title")
                        await page.fill("#cinemaSearch", "Testfilm")
                        await page.press("#cinemaSearch", "Enter")
                        await page.click(".cinemaTile:has-text('Testfilm')")
                        await until(page, "!cinemaPlay.disabled && cinemaTrack.options.length===2")
                        assert await page.input_value("#cinemaMode") == "original"
                        await page.select_option("#cinemaTrack","1")
                        assert await page.input_value("#cinemaMode") == "convert"
                        assert "umgewandelt" in await page.inner_text("#cinemaFormat")
                        assert not await page.locator('#cinemaMode option[value="original"]').count()
                        await page.select_option("#cinemaMode","copy")
                        assert "Bild unverändert" in await page.inner_text("#cinemaFormat")
                        await page.select_option("#cinemaTrack","0")
                        assert await page.input_value("#cinemaMode") == "original"
                        assert await page.locator("#cinemaMode option").count() == 3
                        await page.click("#cinemaPlay")
                        await until(page, "document.querySelector('.b1Player video')?.currentTime>0.1")
                        await page.eval_on_selector(
                            ".b1Player video", "el=>{el.pause(); el.currentTime=7;}"
                        )
                        await until(page, "document.querySelector('.b1Player video')?.currentTime>=6.9")
                        assert await page.eval_on_selector(".b1Player video", "v=>v.controls")
                        await until(page, "document.querySelector('.mediaTime').textContent.endsWith('von 0∶14')")
                        await page.click(".b1Player button")
                        await page.wait_for_selector(".b1Player", state="hidden")
                        await pagination(page, share, service.library)
                        await page.set_viewport_size({"width": 390, "height": 844})
                        assert await page.locator("#cinemaPanel").evaluate(
                            "el=>el.scrollWidth<=el.clientWidth+1"
                        )
                        await page.click("#cinemaSetup")
                        await page.fill("#mwCode", secret("login"))
                        await page.press("#mwCode", "Enter")
                        await page.click("#mwBody [data-kind=nas]")
                        await page.click('#mwBody .mwOption:has-text("serien")')
                        await page.fill("#mwName", "Serien")
                        await page.click("#mwSave")
                        await page.wait_for_selector("#mwBody [data-kind=serien]")
                        assert await page.locator("#mediaWizard").evaluate(
                            "el=>el.scrollWidth<=el.clientWidth+1"
                        )
                        assert "serien" in service.library.providers
                        await page.click("#mwBody [data-kind=serien]")
                        await page.click('#mwBody button:has-text("Entfernen")')
                        await page.click('#mwBody button:has-text("Jetzt entfernen")')
                        await page.wait_for_selector("#mwBody [data-kind=nas]")
                        assert "serien" not in service.library.providers
                        assert (root / "serien").is_dir()
                        await page.click("#mwClose")
                        assert not errors, errors
                        print(
                            "Mediathek · Fundmeldung, Geräteauswahl, NAS, Suche, Wiedergabe und Smartphone-Layout OK"
                        )
                    finally:
                        await browser.close()
            finally:
                await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(plex_only() if sys.argv[1:] == ["--plex"] else run())
