"""Exercise the browser UI with local endpoints only and a fake microphone."""
import asyncio,sys,tempfile,os,time
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch
from aiohttp.test_utils import TestServer
from aiohttp import web
from playwright.async_api import async_playwright, TimeoutError as BrowserTimeout
sys.path[:0]=['.','tests']
from test_integration import Upstream,secret
from checks.organizer_browser import interrupt_confirmation
from app import router,web as ui,entry,voice,vision,visioncheck,pixels
import base64

async def check_gpu_wait(browser, url):
    page=await browser.new_page(viewport={"width":390,"height":840})
    page.set_default_timeout(7000)
    try:
        with patch.object(ui.resources,"gpu",return_value={"mode":"waiting"}):
            await page.goto(url)
            await page.fill("#code",secret("login"))
            await page.click("#login button")
            await page.click("#prefs")
            await page.wait_for_selector('#engine:has-text("Wartet auf GPU")')
            assert await page.locator("#quality.live").count()==0
            assert await page.locator("#fast.live").count()==1
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.reload()
        await page.wait_for_selector("#quality.live",state="attached")
        assert await page.text_content("#engine")=="Textanalyse ohne Agent"
    finally:
        await page.close()


async def check_note_logout(browser, url):
    from datetime import datetime, timezone

    page = await browser.new_page(timezone_id="Europe/Berlin")
    page.set_default_timeout(7000)

    async def open_notes():
        await page.fill("#code", secret("login"))
        await page.click("#login button")
        await page.click("#prefs")
        if not await page.is_visible("#body"):
            await page.click("#memory summary")

    try:
        await page.goto(url)
        await open_notes()
        for hour, valid in (("01:59", True), ("02:00", False), ("02:30", False),
                            ("03:00", True), ("03:30", True)):
            await page.fill("#due", "2027-03-28T"+hour)
            assert await page.evaluate("Number.isFinite(localMillis($('due')))") == valid
            if not valid:
                await page.fill("#body", "Zeitlücke")
                await page.click("#notes button")
                assert not await page.is_visible("#confirm")
        await page.fill("#due", "2027-10-31T02:30")
        assert await page.evaluate("Number.isFinite(localMillis($('due')))")
        await page.fill("#body", "Doppelte Stunde")
        assert await page.is_visible("#dueChoice")
        await page.click("#notes button")
        assert not await page.is_visible("#confirm")
        for index, hour in ((1, 0), (2, 1)):
            stamp = int(datetime(2027, 10, 31, hour, 30, tzinfo=timezone.utc).timestamp() * 1000)
            await page.select_option("#dueOccurrence", index=index)
            assert await page.evaluate("noteDue()") == stamp
            async with page.expect_response(lambda r: r.url.endswith("/api/notes") and r.request.method == "POST") as action:
                await page.click("#notes button")
            assert (await (await action.value).json())["due"] == stamp
            await page.wait_for_selector("#confirm[open]")
            assert "02:30" in await page.text_content("#preview")
            await page.click('#confirm button[value="no"]')
        await page.fill("#body", "Ungespeicherter Kalenderentwurf")
        await page.fill("#due", "2034-01-08T09:10")
        assert not await page.is_visible("#dueChoice")
        await page.click("#logout")
        await page.wait_for_selector("#login")
        await open_notes()
        assert await page.input_value("#body") == ""
        assert await page.input_value("#due") == ""

        # Berlin is two hours ahead of UTC in July.
        due = int(datetime(2034, 7, 12, 15, 25, tzinfo=timezone.utc).timestamp() * 1000)
        for text, value, stamp in (("Ohne Erinnerung", "", 0), ("Eigener Termin", "2034-07-12T17:25", due)):
            await page.fill("#body", text)
            if value:
                await page.fill("#due", value)
            await page.click("#notes button")
            await page.wait_for_selector("#confirm[open]")
            preview = await page.text_content("#preview")
            if stamp:
                assert preview.startswith(text) and "17:25" in preview
            else:
                assert preview == text
            async with page.expect_response(lambda r: r.url.endswith("/api/notes") and r.request.method == "GET") as result:
                await page.click('#confirm button[value="yes"]')
            rows = await (await result.value).json()
            assert all(r["body"] != "Ungespeicherter Kalenderentwurf" for r in rows)
            assert [r["due"] for r in rows if r["body"] == text] == [stamp]
            row = page.locator("#entries p").filter(has_text=text)
            await row.wait_for()
            assert await row.locator("small").count() == int(bool(stamp))
            if stamp:
                assert "17:25" in await row.locator("small").text_content()
        await page.click("#logout")
        await page.wait_for_selector("#login")
    finally:
        await page.close()

async def check_late_note_preview(page):
    async def login():
        await page.fill("#code", secret("login"))
        await page.click("#login button")
        await page.click("#prefs")
        if not await page.is_visible("#body"):
            await page.click("#memory summary")

    await login()
    for sign_in_again in (False, True):
        ready, release = asyncio.Event(), asyncio.Event()

        async def hold(route):
            response = await route.fetch()
            assert response.ok
            ready.set()
            await release.wait()
            await route.fulfill(response=response)

        await page.wait_for_selector("#entries button")
        await page.route("**/api/notes", hold, times=1)
        await page.evaluate("() => {window.pendingPreview=document.querySelector('#entries button').onclick()}")
        try:
            await asyncio.wait_for(ready.wait(), 5)
            await page.click("#logout")
            await page.wait_for_selector("#login")
            if sign_in_again:
                await login()
        finally:
            release.set()
        await page.evaluate("() => window.pendingPreview")
        assert not await page.is_visible("#confirm"), "Überholte Notizvorschau nach Abmeldung"
        assert not await page.text_content("#preview")
        if not sign_in_again:
            await login()

async def check_memory_dialog(browser, url):
    page = await browser.new_page()
    page.set_default_timeout(7000)
    try:
        await page.goto(url)
        await page.fill("#code", secret("login"))
        await page.click("#login button")
        await page.click("#prefs")
        await page.click("#knowledge")
        await page.wait_for_function('()=>$("scope").value==="Allgemein"&&!$("results").hasAttribute("aria-busy")')
        for change in ("close", "reopen", "project"):
            ready, release = asyncio.Event(), asyncio.Event()

            async def delay(route):
                response = await route.fetch()
                assert response.ok
                ready.set()
                await release.wait()
                await route.fulfill(response=response)

            await page.route("**/api/knowledge", delay, times=1)
            await page.evaluate("""()=>{
                window.lateMemory=changeMemory({action:"add",kind:"fact",body:"Probe aus dem alten Projekt"});
            }""")
            try:
                await asyncio.wait_for(ready.wait(), 5)
                if change == "project":
                    await page.fill("#scope", "Werkstattprobe")
                    await page.click("#settings button")
                    await page.wait_for_function('()=>settingsProject==="Werkstattprobe"&&!$("results").hasAttribute("aria-busy")')
                else:
                    await page.click('#library form[method=dialog] button')
                    if change == "reopen":
                        await page.click("#knowledge")
            finally:
                release.set()
            await page.evaluate("()=>window.lateMemory")
            assert not await page.is_visible("#confirm"), change
            assert "Probe aus dem alten Projekt" not in await page.text_content("#preview")
            if change == "close":
                await page.click("#knowledge")
            await page.wait_for_function('()=>!$("results").hasAttribute("aria-busy")')
        await check_fact_draft(page)
        await page.click('#library form[method=dialog] button')
        await check_stream_search(page)
        await check_note_acknowledgement(page)
    finally:
        await page.close()


async def check_fact_draft(page):
    await page.click('#mindcontents summary:has-text("Angabe hinzufügen")')
    await page.fill("#fact", "Grundplatte aus Ahorn")
    await page.click("#factform button")
    await page.click('#confirm button[value="yes"]')
    first = page.locator("#results section").filter(has_text="Grundplatte aus Ahorn")
    await first.wait_for()
    assert await page.input_value("#fact") == ""

    await page.fill("#fact", "Querstrebe aus Birke")
    await first.get_by_text("Vergessen", exact=True).click()
    await page.click('#confirm button[value="yes"]')
    await first.wait_for(state="detached")
    assert not await page.evaluate("deviceAccess.active()")
    assert await page.input_value("#fact") == "Querstrebe aus Birke"

    ready, release = asyncio.Event(), asyncio.Event()

    async def hold_confirmation(route):
        response = await route.fetch()
        ready.set()
        await release.wait()
        await route.fulfill(response=response)

    await page.click("#factform button")
    await page.wait_for_selector("#confirm[open]")
    # Observe just this confirmation and its reload. Never log URLs, bodies or tokens.
    counts = {"POST": 0, "GET": 0}
    codes = {"POST": [], "GET": []}

    def request_started(request):
        if request.method in counts and request.url.partition("?")[0].endswith("/api/knowledge"):
            counts[request.method] += 1

    def response_received(response):
        method = response.request.method
        if method in codes and response.url.partition("?")[0].endswith("/api/knowledge"):
            codes[method].append(response.status)

    page.on("request", request_started)
    page.on("response", response_received)
    result = page.locator("#results section").filter(has_text="Querstrebe aus Birke")
    try:
        await page.route("**/api/knowledge", hold_confirmation, times=1)
        try:
            await page.click('#confirm button[value="yes"]')
            await asyncio.wait_for(ready.wait(), 5)
            await page.fill("#fact", "Seitenteil aus Buche")
        finally:
            release.set()
        await result.first.wait_for()
        assert counts == {"POST": 1, "GET": 1}, counts
        assert codes == {"POST": [200], "GET": [200]}, codes
        assert await result.count() == 1
        assert await page.input_value("#fact") == "Seitenteil aus Buche"
    except (BrowserTimeout, asyncio.TimeoutError):
        mismatch = await result.count() != 1 or not await result.first.is_visible()
        raise AssertionError(
            f"Zeitlimit Faktenbestätigung POST {counts['POST']} {codes['POST']}, "
            f"Folgeladung GET {counts['GET']} {codes['GET']}, "
            f"Anzeige abweichend: {mismatch}") from None
    finally:
        page.remove_listener("request", request_started)
        page.remove_listener("response", response_received)
    await page.click("#wipe")
    await page.wait_for_selector("#confirm[open]")

    async def reject_wipe(route):
        await route.fulfill(status=409,json={"error":{"message":"Löschumfang erneut prüfen."}})

    await page.route("**/api/knowledge",reject_wipe,times=1)
    await page.click('#confirm button[value="yes"]')
    await page.wait_for_selector("#minderror:focus")
    assert "Löschumfang" in await page.text_content("#minderror")
    assert await page.evaluate("""()=>{
        const box=$("minderror").getBoundingClientRect(), panel=$("library");
        return box.top>=panel.querySelector(".bar").getBoundingClientRect().bottom
          && box.bottom<=panel.getBoundingClientRect().bottom;
    }""")
    assert await page.input_value("#fact")=="Seitenteil aus Buche"
    await check_uncertain_fact(page)


async def check_uncertain_fact(page):
    for saved in (False,True):
        body="Spant aus Esche" if saved else "Stütze aus Buche"
        await page.fill("#fact",body)
        await page.click("#factform button")
        await page.wait_for_selector("#confirm[open]")

        # A periodic status update must not close this new, ordinary preview
        # on account of the previous deletion having ended administration.
        await page.evaluate("refresh()")
        assert await page.is_visible("#confirm[open]")
        await interrupt_confirmation(page,"knowledge",saved)
        expected="vorhanden" if saved else "Speicherstatus unklar"
        await page.wait_for_selector(f'#minderror:focus:has-text("{expected}")')
        assert await page.input_value("#fact")==body
        assert (body in await page.text_content("#results"))==saved


async def check_stream_search(page):
    await page.click("#history")
    await page.evaluate("""()=>{
        const original=window.fetch;
        const response=new ReadableStream({start(controller){
            const encoder=new TextEncoder();
            window.sendChunk=text=>controller.enqueue(encoder.encode("data: "+JSON.stringify({text})+"\\n\\n"));
            window.endChat=()=>{controller.enqueue(encoder.encode("data: [DONE]\\n\\n"));controller.close();};
        }});
        window.fetch=(url,options)=>url==="/api/chat"?Promise.resolve(new Response(response)):original(url,options);
        window.chatDone=submit("Welche Himmelserscheinung?").finally(()=>{window.fetch=original;});
        sendChunk("Ein Nord");
    }""")
    answer = page.locator("#feed article:not(.user)").last
    await answer.get_by_text("Ein Nord", exact=True).wait_for()
    await page.click("#searchChat")
    await page.fill("#chatTerm", "NORDLICHT")
    assert await page.text_content("#chatHits") == "0 Treffer"
    assert not await answer.is_visible()
    await page.evaluate('()=>sendChunk("licht ist sichtbar.")')
    await answer.wait_for()
    assert await page.text_content("#chatHits") == "1 Treffer"
    assert await page.evaluate("busy")
    await page.evaluate("()=>{endChat();return window.chatDone;}")
    await page.evaluate('()=>{bubble(false,"Hinweis","Weiteres Nordlicht");}')
    assert await page.text_content("#chatHits") == "2 Treffer"
    await page.press("#chatTerm", "Escape")
    assert await page.is_hidden("#chatSearch")
    assert not await page.locator("#feed article[hidden]").count()


async def check_note_acknowledgement(page):
    await page.click("#prefs")
    if not await page.is_visible("#body"):
        await page.click("#memory summary")
    text = "Pflanzplan im Innenhof"
    await page.fill("#body", text)
    await page.fill("#due", "2020-04-06T09:00")
    await page.click("#notes button")
    await page.click('#confirm button[value="yes"]')
    row = page.locator("#entries p").filter(has_text=text)
    ack = row.get_by_role("button", name="Quittieren")
    await ack.wait_for()
    assert await page.locator("#feed article").filter(has_text=text).count() == 1
    await page.fill("#body", "Neuer Entwurf")
    await row.get_by_role("button", name="In 15 Minuten").click()
    await page.wait_for_selector('#preview:has-text("Neuer Termin")')
    await page.click('#confirm button[value="no"]')
    await ack.click()
    await page.wait_for_selector("#confirm[open]")
    assert "Notiz behalten" in await page.text_content("#confirmTitle")
    assert text in await page.text_content("#preview")
    await page.click('#confirm button[value="no"]')
    await ack.click()
    await page.click('#confirm button[value="yes"]')
    await row.locator("small").wait_for(state="detached")
    assert await page.input_value("#body") == "Neuer Entwurf"
    await page.reload()
    await row.wait_for(state="attached")
    await page.evaluate("()=>tick()")
    assert not await row.locator("small").count()
    assert not await row.get_by_text("Quittieren", exact=True).count()
    assert not await page.locator("#feed article").filter(has_text=text).count()


async def check_inactive_learning_options(page):
    states="""()=>Array.from($("learnOptions").querySelectorAll('input'),i=>[i.checked,i.disabled])"""
    defaults=[[True,False]]*3+[[False,False],[False,True]]
    metrics=[[False,False]]*2+[[False,True]]*3
    async def reopen():
        await page.click("#deskClose")
        await page.click("#work")
        await page.wait_for_selector('#deskProject:has-text("Allgemein")')
        await page.click('[data-panel="power"]')
        async with page.expect_response(lambda r:r.url.endswith("/api/desk") and
                r.request.method=="POST" and r.request.post_data_json.get("action")=="dialogLearning"):
            await page.click("#dialogLearning summary")
        await page.wait_for_selector('#learnSummary:has-text("Bei Start")')
        await page.wait_for_selector('#learnState:has-text("Aus")')
        assert await page.input_value("#learnCode")==""
    assert await page.evaluate(states)==defaults
    await reopen()
    assert await page.evaluate(states)==defaults
    await page.select_option("#learnDuration","7200")
    await page.uncheck("#learnText")
    await page.uncheck("#learnReview")
    await page.fill("#learnCode","Nur Probe")
    await reopen()
    await page.wait_for_selector('#learnSummary:has-text("nur Messwerte")')
    assert await page.evaluate(states)==metrics
    assert await page.input_value("#learnDuration")=="7200"
    await page.check("#learnText")
    await page.check("#learnReview")
    await page.check("#learnCoaching")
    assert await page.evaluate(states)==defaults


async def main():
    with patch.dict(os.environ, {'B1_PORT':'8787', 'B1_ENDPOINT_MODE':'local', 'B1_ALLOW_REMOTE':'false'}), tempfile.TemporaryDirectory() as d,patch.object(ui,'key',secret),patch.object(router,'key',secret),patch.object(voice,'key',secret):
        class Fake:
            def execute(self,op,b):
                return {"text":"Hallo aus dem Mikrofon"} if op=="stt" else {"ok":True,"awake":False}
        async def find(req):
            return web.json_response({"provider":"Wikipedia DE","sources":[{"url":"https://example.org/news",
                  "title":"Testseite","excerpt":"<img src=x onerror=alert()>: nicht vertrauenswürdig"}]})
        search=web.Application()
        search.router.add_post("/search",find)
        v=voice.Worker(Fake())
        async with TestServer(Upstream().app()) as up,TestServer(v.app()) as speak,TestServer(search) as lookup:
            ui.SEARCH=str(lookup.make_url("/")).rstrip("/")
            engine=router.Router()
            engine.fast_url=str(up.make_url('/fast/v1'))
            engine.url=str(up.make_url('/strata/v1'))
            async with TestServer(engine.app()) as chain, AsyncExitStack() as server_cleanup:
                ui.ROUTER=str(chain.make_url('/v1'))
                ui.HERMES=str(up.make_url('/hermes'))
                ui.VOICE=str(speak.make_url('/')).rstrip('/')
                front=ui.Front(Path(d),step=Path(d)/"status.json")
                supply=Path(d)/"models.json"
                supply.write_text('{"checked":123,"access":"local","models":{"nano":"missing","2b":"missing","whisper":"ready","cohere":"unavailable"}}')
                # The server has saved the grant but the browser cannot send its cookie yet.
                saved, deliver = asyncio.Event(), asyncio.Event()
                work = front.work
                async def delay_grant(request):
                    response = await work(request)
                    if ui.browser_access.LEARNING_COOKIE in response.cookies:
                        saved.set()
                        await deliver.wait()
                    return response
                with patch.object(front, "work", delay_grant):
                    runner=web.AppRunner(front.app(),handler_cancellation=True)
                await runner.setup()
                # Close Desk before its database, even when a browser assertion fails.
                server_cleanup.push_async_callback(runner.cleanup)
                location=d+'/b1.sock'
                await web.UnixSite(runner,location).start()
                old=asyncio.open_unix_connection
                with patch('asyncio.open_unix_connection',lambda path:old(location)):
                    async with await asyncio.start_server(entry.proxy,'127.0.0.1',0) as proxy:
                        front.port=proxy.sockets[0].getsockname()[1]
                        async with async_playwright() as pw, AsyncExitStack() as browser_cleanup:
                            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM'),
                                    args=['--disable-dev-shm-usage','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--disable-background-networking'])
                            browser_cleanup.push_async_callback(browser.close)
                            page=await browser.new_page(viewport={'width':1360,'height':865})
                            page.set_default_timeout(5000)
                            errors=[]
                            page.on('pageerror',lambda e: errors.append(str(e)))
                            page.on('console',lambda msg:print(msg.type,msg.text[:150]) if msg.type=='error' else None)
                            await page.goto(f'http://127.0.0.1:{front.port}/')
                            assert await page.title() == "JARVIS · B1 Home"
                            await page.wait_for_timeout(300)
                            await page.fill('#code',secret("login"))
                            await page.click('#login button')
                            await page.wait_for_selector('#fast.live',state='attached')
                            assert await page.text_content("#cpuModel")=="LFM3 · CPU"
                            with patch.object(ui.model_profile, "cpu_label", return_value="Granite 4.1 8B"):
                                await page.evaluate("refresh()")
                                assert await page.text_content("#cpuModel")=="Granite 4.1 8B · CPU"
                                assert await page.text_content('#mode option[value="fast"]')=="Kurz · Granite 4.1 8B"
                                assert await page.input_value("#mode")=="auto"
                            await page.evaluate("refresh()")
                            assert await page.text_content("#cpuModel")=="LFM3 · CPU"
                            await page.wait_for_selector('#main[data-view=voice] #wave')
                            await page.wait_for_function("document.getElementById('modelWarning').textContent.includes('Cohere Nano fehlt')")
                            warning=await page.text_content("#aiSupply")
                            assert "Cohere 2B fehlt" in warning and "Whisper" in warning and "model-sources allow" in warning
                            supply.write_text('{"checked":124,"access":"local","models":{"nano":"ready","2b":"ready"}}')
                            await page.evaluate("refresh()")
                            assert await page.get_attribute("#modelWarning","hidden") is not None
                            assert await page.title() == "JARVIS · B1 Home"
                            from checks.project_messages import check_project_messages
                            await check_project_messages(browser, page.url, secret("login"))
                            from checks.editor_checks import check_editor
                            await check_editor(browser, page.url, secret("login"), front, Path(d))
                            await page.screenshot(path=d+'/desktop.png')
                            await page.click('#work')
                            await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                            await page.click('[data-panel="sources"]')
                            await page.fill('#localTerm','Atlas')
                            await page.click('#findLocal')
                            await page.wait_for_selector('#evidence:has-text("Keine Fundstelle")')
                            for tab in ("personal","flows","apps","activity","tasks","tools","scripts","rules","investigate","control","power","sources"):
                                await page.click('[data-panel="'+tab+'"]')
                                await page.wait_for_selector('#'+tab)
                            await page.click('[data-panel="power"]')
                            await page.wait_for_selector('#aiRoutes:has-text("Zielauswahl")')
                            await page.click("#dialogLearning summary")
                            await page.wait_for_selector('#learnState:has-text("Aus")')
                            assert await page.get_attribute("#main","data-operating-mode") in ("normal","quiet")
                            await check_inactive_learning_options(page)
                            await page.select_option("#learnDuration","0")
                            assert not await page.is_checked("#learnDetail")
                            assert await page.is_disabled("#learnShadow")
                            await page.check("#learnDetail")
                            await page.check("#learnShadow")
                            await page.uncheck("#learnReview")
                            assert not await page.is_checked("#learnDetail")
                            assert not await page.is_checked("#learnShadow")
                            assert await page.is_disabled("#learnCoaching")
                            assert not await page.is_checked("#learnCoaching")
                            await page.check("#learnReview")
                            await page.check("#learnCoaching")
                            await page.check("#learnDetail")
                            await page.fill("#learnCode",secret("login"))
                            await page.click("#learnStart")
                            await page.wait_for_selector('#learnState:has-text("Hier aktiv")')
                            assert await page.get_attribute("#main","data-operating-mode")=="learning"
                            assert await page.input_value("#learnCode")==""
                            assert await page.is_visible("#learningBanner")
                            await page.wait_for_selector('#learnState:has-text("lokalen Codex")')
                            assert "Detaildiagnose" in await page.inner_text("#learnState")
                            assert await page.is_disabled("#learnDetail") and await page.is_checked("#learnDetail")
                            assert not await page.is_checked("#learnShadow")
                            assert await page.inner_text("#learningIndicator")=="Lernmodus aktiv"
                            await page.click("#learningIndicator")
                            await page.wait_for_selector('#learningInfo:has-text("Sprachgedächtnis aus")')
                            await page.keyboard.press("Escape")
                            await page.wait_for_selector("#learningDetails",state="hidden")
                            assert not await page.is_visible("#learnRemember")
                            assert await page.is_visible("#learnIncompatible")
                            await page.evaluate("""async () => (await api('chat', {prompt:'Was ist ein Prisma?',
                                source:'typed', skipAutoSearch:true})).text()""")
                            await page.click("#learnRefresh")
                            await page.click("#learnPairs > summary")
                            await page.click("#learnPairs details summary")
                            await page.select_option("#learnPairs select","facts")
                            await page.fill("#learnPairs textarea","Lichtbrechung erklären")
                            await page.click('#learnPairs button:has-text("Lernziel speichern")')
                            await page.wait_for_selector('#learnPairs summary:has-text("Fakten oder Quellen falsch")',
                                                         state="attached")
                            await page.click("#learnStop")
                            await page.wait_for_selector("#learningBanner",state="hidden")
                            assert await page.get_attribute("#main","data-operating-mode") in ("normal","quiet")
                            await page.fill("#learnCode",secret("login"))
                            await page.click("#learnErase")
                            await page.click('#consent button[value="yes"]')
                            await page.wait_for_selector("#learnErase",state="hidden")
                            await page.fill("#learnCode", secret("login"))
                            await page.click("#learnRemember")
                            await page.wait_for_selector('#consent button[value="no"]:focus')
                            await page.keyboard.press("Escape")
                            await page.wait_for_selector('#consent', state="hidden")
                            await page.wait_for_function("() => !$('learnCode').value")
                            assert not await page.is_visible("#learningBanner")
                            await page.fill("#learnCode", secret("login"))
                            await page.click("#learnRemember")
                            await page.click('#consent button[value="no"]')
                            await page.wait_for_function("() => !$('learnCode').value")
                            assert not await page.is_visible("#learningBanner")
                            await page.fill("#learnCode", secret("login"))
                            try:
                                await page.click("#learnRemember")
                                await page.click('#consent button[value="yes"]')
                                await asyncio.wait_for(saved.wait(), 5)
                                await page.evaluate("refresh()")
                            finally:
                                deliver.set()
                            await page.wait_for_selector('#learnState:has-text("Dauerhaft freigegeben")')
                            await page.evaluate("refresh()")
                            assert "Dauerhaft freigegeben" in await page.inner_text("#learnState")
                            await page.wait_for_selector('#learnState:has-text("0 Beiträge")')
                            for choice in ("learnText","learnReview","learnCoaching","learnDetail","learnShadow"):
                                assert await page.is_checked("#"+choice) and await page.is_disabled("#"+choice)
                            assert await page.input_value("#learnDuration")=="0"
                            await page.evaluate("""() => {
                                for(const el of document.querySelectorAll('#learnOptions input'))el.checked=false;
                                return refresh();
                            }""")
                            assert await page.is_checked("#learnShadow")
                            assert "davon 0 per Sprache" in await page.inner_text("#learnState")
                            assert "Diktat zählt hier nicht" in await page.inner_text("#learnState")
                            assert await page.get_attribute("#main","data-operating-mode")=="learning"
                            assert "Sprachgedächtnis aus" not in await page.text_content("#learningInfo")
                            assert await page.input_value("#learnCode") == ""
                            await page.click("#learnDisconnect")
                            await page.wait_for_selector('#learningIndicator:has-text("Lernmodus pausiert")')
                            assert await page.get_attribute("#main","data-operating-mode") in ("normal","quiet")
                            await page.click("#learnStop")
                            await page.wait_for_selector("#learningBanner",state="hidden")
                            await page.fill("#learnCode",secret("login"))
                            await page.click("#learnErase")
                            await page.click('#consent button[value="yes"]')
                            await page.wait_for_selector("#learnErase",state="hidden")
                            await page.click("#dialogLearning summary")
                            await page.click("#aiPanel summary")
                            assert await page.input_value("#aiLevel")=="3"
                            assert "Modellwahl wirksam bis Stufe 2 · Aufträge bis Stufe 2" in await page.inner_text("#aiLimit")
                            assert await page.is_disabled("#aiRetest")
                            assert "aiRetestReason" in await page.get_attribute("#aiRetest","aria-describedby")
                            reason=await page.inner_text("#aiRetestReason")
                            assert "Aufträge auf 2" in reason and "mindestens Stufe 3" in reason
                            assert "Projektstufe auf 2" in reason and "Arbeit → Autonomie" in reason
                            assert not await page.is_disabled("#aiSave")
                            assert "keine Werkzeugrechte" in await page.inner_text("#aiSaveReason")
                            with patch.object(front.desk.policy,"stopped",True):
                                await page.click("#refreshLoad")
                                await page.wait_for_selector('#aiRetestReason:has-text("Notstopp")')
                                assert await page.is_disabled("#aiRetest")
                                assert await page.is_disabled("#applyCaps")
                                assert await page.is_disabled("#aiSave")
                                assert "Notstopp" in await page.inner_text("#aiSaveReason")
                                assert "Arbeit → Autonomie" not in await page.inner_text("#aiRetestReason")
                            await page.click("#refreshLoad")
                            await page.wait_for_selector('#aiRetestReason:has-text("Aufträge auf 2")')
                            assert "Notstopp" not in await page.inner_text("#aiRetestReason")
                            ratings=engine.manager.rows["analysis"]
                            ratings.extend([[True,"",100] for _ in range(13)]+[[False,"selection",110]])
                            await page.click("#refreshLoad")
                            await page.wait_for_selector('#benches:has-text("für diese Aufgabe gesperrt")')
                            benches=await page.inner_text("#benches")
                            assert "Von der automatischen Wertung ausgeschlossen" not in benches
                            assert "+250 ms im Median" in benches and "+500 ms bei p95" in benches
                            assert "Treffer · Median" in benches and " · Qualität " not in benches
                            ratings.extend([[True,"",100] for _ in range(len(router.model_manager.TRIALS)-len(ratings))])
                            engine.manager.created["analysis"]=int(time.time())
                            await page.click("#refreshLoad")
                            await page.wait_for_selector('#benches:has-text(" · Qualität 99.69")')
                            assert "über 95 % Treffer und alle Schutzfälle richtig" in await page.inner_text("#benches")
                            assert "97,78 % richtig · für diese Aufgabe gesperrt" in await page.inner_text("#benches")
                            assert "Zielauswahl · Nur Regeln" in await page.inner_text("#aiRoutes")
                            ratings[51]=ratings[71]=[False,"selection",110]
                            await page.click("#refreshLoad")
                            await page.wait_for_selector('#benches:has-text("93,33 % richtig · für diese Aufgabe gesperrt")')
                            ratings[-1]=[False,"tool",110]
                            await page.click("#refreshLoad")
                            await page.wait_for_selector('#benches:has-text("Von der automatischen Wertung ausgeschlossen")')
                            ratings.clear()
                            engine.manager.created.pop("analysis")
                            await page.select_option("#aiLevel","2")
                            await page.fill("#aiCode",secret("login"))
                            await page.click("#aiSave")
                            await page.wait_for_selector('#preview:has-text("Modellwahl bis Stufe 2")')
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_function("document.querySelector('#aiLevel').value==='2' && !document.querySelector('#aiCode').value")
                            await page.click('[data-panel="sources"]')
                            from checks.form_target_browser import check_form_target
                            await check_form_target(page)
                            await page.click('[data-panel="control"]')
                            assert await page.input_value("#projectLevel")=="2"
                            assert await page.locator("#caps select").count()==len(ui.desk.authority.TOOLS)
                            cap=page.locator('#caps select[data-tool="office"]')
                            hint=page.locator('#caps select[data-tool="office"] + small')
                            assert await hint.inner_text()=="Wirksam 2"
                            await cap.select_option("3")
                            assert "Wirksam 2 · Entwurf 2" in await hint.inner_text()
                            assert "durch Projekt begrenzt" in await hint.inner_text()
                            await page.select_option("#projectLevel","3")
                            assert "Wirksam 2 · Entwurf 3" in await hint.inner_text()
                            await cap.select_option("2")
                            await page.select_option("#projectLevel","2")
                            await page.click('[data-panel="personal"]')
                            await page.click("#newCard")
                            await page.fill("#entryTitle","Montageplan Orion")
                            await page.click("#storeCard")
                            await page.wait_for_selector('#preview:has-text("Montageplan Orion")')
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_selector('#agendaList:has-text("Montageplan Orion")')
                            await page.click('#today')
                            await page.wait_for_selector('#agendaText:has-text("Montageplan Orion")')
                            await page.click("#newCard")
                            await page.fill("#entryTitle","Schablone")
                            await page.fill("#entryBody","Abmessungen prüfen")
                            await page.click('[data-panel="activity"]')
                            await page.click('[data-panel="personal"]')
                            assert await page.input_value("#entryTitle")=="Schablone"
                            assert await page.input_value("#entryBody")=="Abmessungen prüfen"
                            await page.click('[data-panel="activity"]')
                            await page.click("#actions button")
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_selector('#actions:has-text("Rücknahme")')
                            await page.click('[data-panel="personal"]')
                            await page.wait_for_selector('#agendaList:has-text("Keine passenden")')
                            assert await page.input_value("#entryTitle")=="Schablone"
                            assert await page.input_value("#entryBody")=="Abmessungen prüfen"
                            await page.click("#clearCard")
                            from checks.organizer_browser import check_card_conflicts, check_occupied_days
                            await check_card_conflicts(page)
                            from checks.organizer_browser import check_late_card
                            await check_late_card(page)
                            from checks.organizer_browser import check_uncertain_card
                            await check_uncertain_card(page)
                            await check_occupied_days(page)
                            await check_occupied_days(page,series=True)
                            await page.click("#newCard")
                            await page.select_option("#entryType","event")
                            await page.fill("#entryTitle","Serientermin Atlas")
                            await page.fill("#entryContact","Kontaktprobe")
                            await page.select_option("#entryPriority","3")
                            await page.fill("#entryLead","45")
                            await page.fill("#entryDue","2027-01-04T10:00")
                            await page.fill("#entryEnd","2027-01-04T11:00")
                            await page.select_option("#repeatMenu","WEEKLY")
                            await page.fill("#repeatCount","3")
                            await page.fill("#repeatSkip","2027-01-11")
                            await page.click("#storeCard")
                            await page.wait_for_selector('#preview:has-text("FREQ=WEEKLY")')
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_selector('#agendaList:has-text("Serientermin Atlas")')
                            await page.click('#agendaList button:text-is("ICS")')
                            await page.wait_for_selector('#preview:has-text("Kontaktfeld, Priorität, Erinnerung")')
                            await page.click('#confirm button[value="no"]')
                            await page.click('#agendaList button:text-is("Als Vorlage")')
                            await page.wait_for_selector("#entryContact")
                            await page.wait_for_selector('#entryLabel:has-text("Neuer Eintrag")')
                            assert await page.input_value("#entryContact")=="Kontaktprobe"
                            assert await page.input_value("#entryPriority")=="3"
                            assert await page.input_value("#entryLead")=="45"
                            assert await page.input_value("#repeatSkip")=="2027-01-11"
                            await page.click("#storeCard")
                            await page.wait_for_selector('#preview:has-text("Anlegen")')
                            await page.click('#confirm button[value="no"]')
                            assert await page.locator("#agendaList [data-entry]").count()==1
                            await page.click("#clearCard")
                            await page.click("#schedulePanel summary")
                            await page.fill("#calStart","2027-01-01")
                            await page.click("#showCalendar")
                            await page.wait_for_selector('#calendarRows:has-text("Serientermin Atlas")')
                            assert await page.locator("#calendarRows .card").count()==2
                            await page.click("#captureTitle")
                            from checks.organizer_browser import check_capture_source
                            await check_capture_source(page)
                            await page.fill("#captureBody","Bitte das Angebot morgen prüfen.")
                            await page.click("#extractTasks")
                            await page.wait_for_selector('#leadRows:has-text("Angebot")')
                            await page.click("#leadRows button")
                            assert "Angebot" in await page.input_value("#entryTitle")
                            await page.click("#clearCard")
                            await page.click("#planPanel summary")
                            await page.click("#planDay")
                            await page.wait_for_selector('#daySummary:has-text("Regelbasiert")')
                            print("Phase 12 · browser recurrence, exclusions, drafts and day planner OK",flush=True)
                            await page.click("#eyeNav")
                            assert not await page.is_visible("#eyeCamera")
                            with patch.object(pixels,"words",return_value=[]):
                                synthetic=pixels.process(dict(image=visioncheck.tile((240,10,10))))
                            with patch.object(vision,"sanitize",return_value=synthetic),patch.object(
                                    vision.optics,"infer",return_value=("Rote Testfläche","CPU")):
                                await page.set_input_files("#eyeFile",{"name":"Bild.png","mimeType":"image/png",
                                    "buffer":base64.b64decode(visioncheck.tile((240,10,10)))})
                                await page.wait_for_selector("#eyeRaw:visible")
                                await page.click("#eyePreview")
                                await page.wait_for_selector("#eyeReady:visible")
                                await page.click("#eyeAnalyze")
                                await page.wait_for_selector('#eyeAnswer:has-text("Rote Testfläche")')
                                from checks.pdf_selection import check_pdf_selection
                                await check_pdf_selection(page)
                                await page.click("#eyeStop")
                                assert not await page.is_visible("#eyeReady")
                            print("Phase 13 · browser mask preview, local result and stop OK",flush=True)
                            from checks.desktop_transfer import check_desktop_transfer
                            await check_desktop_transfer(page)
                            await page.click('[data-panel="tasks"]')
                            await page.fill("#goal","Berechne 17 * 6")
                            await page.click("#deskClose")
                            await page.click('#consent button[value="no"]')
                            assert await page.input_value("#goal")=="Berechne 17 * 6"
                            await page.click("#runGoal")
                            await page.wait_for_selector('#planDetail:has-text("102")',timeout=12000)
                            await page.click('#deskClose')
                            await page.click('#keys')
                            await page.fill('#question','/ablauf Sortiere die Dateien nach Typ')
                            await page.click('#send')
                            await page.get_by_text('Ablauf prüfen',exact=True).click()
                            await page.wait_for_selector('#flowRows:has-text("Sortieren")')
                            assert not await page.is_checked("#flowAuto")
                            from checks.flow_draft_browser import check_flow_draft
                            await check_flow_draft(page, front)
                            await page.click("#clearFlow")
                            await page.locator('#partsPanel summary').click()
                            await page.click('#addAssembly')
                            await page.wait_for_selector('#flowRows:has-text("Konstruktion")')
                            await page.click('#executeFlow')
                            await page.wait_for_selector('#preview:has-text("Ergebnisse/Baugruppe.step")')
                            await page.click('#confirm button[value="no"]')
                            await page.wait_for_selector('#flowOutput:has-text("Verworfen")')
                            await page.click('#deskClose')
                            await page.fill('#question','Hallo Welt')
                            await page.click('#send')
                            await page.get_by_text('Hallo B1',exact=True).first.wait_for()
                            await page.get_by_text('JARVIS · Kurzantwort',exact=True).last.wait_for()
                            await page.select_option('#mode','analysis')
                            await page.fill('#question','Prüfe die Konfiguration')
                            await page.press('#question','Enter')
                            await page.get_by_text('JARVIS · Analyse',exact=True).last.wait_for()
                            await page.select_option('#mode','web')
                            await page.fill('#question','Polarlichter')
                            await page.click('#send')
                            await page.wait_for_selector('.sources a')
                            assert await page.locator('.sources a').get_attribute('rel')=='noopener noreferrer'
                            assert not await page.locator('.sources img').count()
                            assert '<img' in await page.locator('.sources p').text_content()
                            await page.select_option('#mode','auto')
                            await page.click('#prefs')
                            await page.click('#knowledge')
                            await page.locator('#results').get_by_text('Hallo Welt',exact=True).wait_for()
                            assert 'Polarlichter' not in await page.locator('#results').inner_text()
                            await page.fill('#scope','Lernprojekt')
                            await page.click('#settings button')
                            await page.locator('#results').get_by_text('Keine passenden Erinnerungen.').wait_for()
                            await page.check('#private')
                            await page.click('#settings button')
                            await page.locator('#mindcontents').wait_for(state='hidden')
                            await page.click('#library form[method=dialog] button')
                            await page.get_by_text('Privat · nur diese Sitzung').wait_for()
                            await page.click('#memory summary')
                            assert await page.is_visible('#noteScope')
                            assert "Privatgespräch" in await page.text_content('#noteScope')
                            await page.fill('#body','Lokale Notiz')
                            await page.click('#notes button')
                            await page.wait_for_selector('#confirm[open]')
                            assert 'gemeinsamen Notizliste' in await page.text_content('#confirmTitle')
                            await page.click('#confirm button.primary')
                            await page.wait_for_selector('#entries button')
                            await check_note_draft(page)
                            await check_note_disconnect(page)
                            await page.click('#history')
                            await page.click('#reset')
                            assert await page.title() == "JARVIS · B1 Home"
                            await page.click('#core')
                            await page.click('#mic')
                            await page.wait_for_selector('#mic[aria-pressed=true]')
                            await page.wait_for_selector('#main[data-phase=hear] #labPhase:has-text("Ich höre zu")')
                            await asyncio.sleep(.8)
                            await page.click('#mic')
                            await page.wait_for_selector('#feed .user:has-text("Hallo aus dem Mikrofon")',state='attached')
                            await page.wait_for_selector('#transcript:has-text("Hallo B1")')
                            await page.set_viewport_size({'width':390,'height':840})
                            await page.screenshot(path=d+'/mobile.png',full_page=True)
                            assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                            await page.click('#prefs')
                            await page.click('#logout')
                            await page.wait_for_selector('#login')
                            await check_gpu_wait(browser, page.url)
                            await check_note_logout(browser, page.url)
                            await check_late_note_preview(page)
                            await check_memory_dialog(browser, page.url)
                            print("browser checks",errors)
                            assert not errors

async def check_note_disconnect(page):
    for saved in (False,True):
        text="Notizprobe A" if saved else "Notizprobe B"
        await page.fill("#body",text)
        await page.fill("#due","2034-05-04T11:35")
        await page.click("#notes button")
        await page.wait_for_selector("#confirm[open]")

        await interrupt_confirmation(page,"notes",saved)
        expected="bereits gespeichert" if saved else "nicht vorhanden"
        await page.wait_for_selector(f'#noteStatus:has-text("{expected}")')
        assert await page.evaluate("() => noteRecovery?.checked && noteRecovery.saved") is saved
        assert await page.evaluate("() => noteRecovery.checked")
        assert await page.is_visible("#noteStatus")
        assert expected in await page.text_content("#noteStatus")
        assert await page.input_value("#body")==text
        assert await page.input_value("#due")=="2034-05-04T11:35"
        rows=page.locator("#entries p").filter(has_text=text)
        assert await rows.count()==int(saved)
        if saved:
            assert await page.is_disabled("#notes button")
            await page.click("#noteCopy")
            await page.wait_for_selector('#confirmTitle:has-text("Weitere Kopie")')
            await page.click('#confirm button[value="no"]')
        else:
            await page.click("#notes button")
            await page.click('#confirm button[value="yes"]')
            await rows.wait_for()
        assert await rows.count()==1


async def check_note_draft(page):
    async def reject(route):
        await route.fulfill(status=status, json={"error": {"message": message}})

    for existing, draft, due, status, message in (
        ("Lokale Notiz", "Entwurf mit Termin", "2034-05-04T11:35", 409, "Bestätigung abgelaufen."),
        ("Entwurf mit Termin", "Entwurf ohne Termin", "", 403, "Notizen sind schreibgeschützt."),
    ):
        target = page.locator("#entries p").filter(has_text=existing)
        await page.fill("#body", draft)
        await page.fill("#due", due)
        for choice in ("escape", "no", "reject", "yes"):
            await target.locator("button").click()
            await page.wait_for_selector("#confirm[open]")
            assert await page.text_content("#confirmTitle") == "Eintrag löschen?"
            assert existing in await page.text_content("#preview")
            if choice == "escape":
                await page.keyboard.press("Escape")
            elif choice == "no":
                await page.click('#confirm button[value="no"]')
            else:
                if choice == "reject":
                    await page.route("**/api/notes", reject, times=1)
                await page.click('#confirm button[value="yes"]')
            await page.wait_for_selector("#confirm", state="hidden")
            if choice == "reject":
                await page.wait_for_selector(f'#alerts:has-text("{message}")', state="attached")
            await target.wait_for(state="detached" if choice == "yes" else "visible")
            assert await page.input_value("#body") == draft
            assert await page.input_value("#due") == due
        await page.click("#notes button")
        await page.click('#confirm button[value="yes"]')
        saved = page.locator("#entries p").filter(has_text=draft)
        await saved.wait_for()
        assert await saved.locator("small").count() == int(bool(due))
        assert await page.input_value("#body") == ""
        assert await page.input_value("#due") == ""

asyncio.run(main())
