"""Exercise the browser UI with local endpoints only and a fake microphone."""
import asyncio,sys,tempfile,os
from pathlib import Path
from unittest.mock import patch
from aiohttp.test_utils import TestServer
from aiohttp import web
from playwright.async_api import async_playwright
sys.path[:0]=['.','tests']
from test_integration import Upstream,secret
from app import router,web as ui,entry,voice,vision,visioncheck,pixels
import base64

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
            async with TestServer(engine.app()) as chain:
                ui.ROUTER=str(chain.make_url('/v1'))
                ui.HERMES=str(up.make_url('/hermes'))
                ui.VOICE=str(speak.make_url('/')).rstrip('/')
                front=ui.Front(Path(d))
                runner=web.AppRunner(front.app(),handler_cancellation=True)
                await runner.setup()
                location=d+'/b1.sock'
                await web.UnixSite(runner,location).start()
                old=asyncio.open_unix_connection
                with patch('asyncio.open_unix_connection',lambda path:old(location)):
                    async with await asyncio.start_server(entry.proxy,'127.0.0.1',0) as proxy:
                        front.port=proxy.sockets[0].getsockname()[1]
                        async with async_playwright() as pw:
                            browser=await pw.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM'),
                                    args=['--disable-dev-shm-usage','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--disable-background-networking'])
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
                            await page.wait_for_selector('#main[data-view=voice] #wave')
                            assert await page.title() == "JARVIS · B1 Home"
                            from checks.project_messages import check_project_messages
                            await check_project_messages(browser, page.url, secret("login"))
                            await page.screenshot(path=d+'/desktop.png')
                            await page.click('#work')
                            await page.wait_for_selector('#deskProject:has-text("Allgemein")')
                            await page.fill('#localTerm','Atlas')
                            await page.click('#findLocal')
                            await page.wait_for_selector('#evidence:has-text("Keine Fundstelle")')
                            for tab in ("personal","flows","apps","activity","tasks","tools","scripts","rules","investigate","control","power","sources"):
                                await page.click('[data-panel="'+tab+'"]')
                                await page.wait_for_selector('#'+tab)
                            from checks.form_target_browser import check_form_target
                            await check_form_target(page)
                            await page.click('[data-panel="control"]')
                            assert await page.input_value("#projectLevel")=="2"
                            assert await page.locator("#caps select").count()==len(ui.desk.authority.TOOLS)
                            await page.click('[data-panel="personal"]')
                            await page.click("#newCard")
                            await page.fill("#entryTitle","Montageplan Orion")
                            await page.click("#storeCard")
                            await page.wait_for_selector('#preview:has-text("Montageplan Orion")')
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_selector('#agendaList:has-text("Montageplan Orion")')
                            await page.click('#today')
                            await page.wait_for_selector('#agendaText:has-text("Montageplan Orion")')
                            await page.click('[data-panel="activity"]')
                            await page.click("#actions button")
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_selector('#actions:has-text("Rücknahme")')
                            await page.click('[data-panel="personal"]')
                            await page.wait_for_selector('#agendaList:has-text("Keine passenden")')
                            await page.click("#newCard")
                            await page.select_option("#entryType","event")
                            await page.fill("#entryTitle","Serientermin Atlas")
                            await page.fill("#entryDue","2027-01-04T10:00")
                            await page.fill("#entryEnd","2027-01-04T11:00")
                            await page.select_option("#repeatMenu","WEEKLY")
                            await page.fill("#repeatCount","3")
                            await page.fill("#repeatSkip","2027-01-11")
                            await page.click("#storeCard")
                            await page.wait_for_selector('#preview:has-text("FREQ=WEEKLY")')
                            await page.click('#confirm button[value="yes"]')
                            await page.wait_for_selector('#agendaList:has-text("Serientermin Atlas")')
                            await page.click("#schedulePanel summary")
                            await page.fill("#calStart","2027-01-01")
                            await page.click("#showCalendar")
                            await page.wait_for_selector('#calendarRows:has-text("Serientermin Atlas")')
                            assert await page.locator("#calendarRows .card").count()==2
                            await page.click("#captureTitle")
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
                                await page.click("#eyeStop")
                                assert not await page.is_visible("#eyeReady")
                            print("Phase 13 · browser mask preview, local result and stop OK",flush=True)
                            from checks.desktop_transfer import check_desktop_transfer
                            await check_desktop_transfer(page)
                            await page.click('[data-panel="tasks"]')
                            await page.fill("#goal","Berechne 17 * 6")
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
                            await page.select_option('#mode','analysis')
                            await page.fill('#question','Prüfe die Konfiguration')
                            await page.press('#question','Enter')
                            await page.get_by_text('JARVIS · Hermes').wait_for()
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
                            await page.fill('#body','Lokale Notiz')
                            await page.click('#notes button')
                            await page.click('#confirm button.primary')
                            await page.wait_for_selector('#entries button')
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
                            print("browser checks",errors)
                            assert not errors
                            await browser.close()
                await runner.cleanup()
asyncio.run(main())
