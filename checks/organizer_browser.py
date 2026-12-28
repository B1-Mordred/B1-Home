"""Synthetic cases in the isolated owner browser."""

import asyncio
from datetime import date, timedelta


async def interrupt_confirmation(page,path,saved):
    """Drop exactly the confirmation, before sending or after the real browser POST."""
    await page.evaluate("""({path,saved})=>{
        const original=window.fetch;
        window.confirmationResult=null;
        window.fetch=async (url,args)=>{
            if(url==="/api/"+path&&args?.method==="POST"){
                const body=JSON.parse(args.body);
                if(path==="notes"?body.confirm:body.action==="confirm"){
                    window.fetch=original;
                    if(saved){
                        const reply=await original(url,args);
                        window.confirmationResult=reply.status;
                        if(!reply.ok)return reply;
                        await reply.arrayBuffer();
                    }else window.confirmationResult=0;
                    throw new TypeError("synthetic disconnect");
                }
            }
            return original(url,args);
        };
    }""",dict(path=path,saved=saved))
    await page.click('#confirm button[value="yes"]')
    async with asyncio.timeout(5):
        while (status:=await page.evaluate("() => window.confirmationResult")) is None:
            await asyncio.sleep(.03)
    assert status==(200 if saved else 0),(path,saved,status)


async def check_uncertain_card(page):
    for saved in (False,True):
        await page.click("#newCard")
        await page.fill("#entryTitle","Werkstück")
        await page.click("#storeCard")
        await page.wait_for_selector("#confirm[open]")

        await interrupt_confirmation(page,"desk",saved)
        expected="bereits gespeichert" if saved else "fehlt diese Karte"
        await page.wait_for_selector(f'#deskMessage:has-text("{expected}")')
        assert await page.input_value("#entryTitle")=="Werkstück"
        if saved:
            await page.fill("#entryBody","Zusatz")
            await page.click("#compareCard")
            await page.click('#confirm button[value="yes"]')
            await page.wait_for_selector('#desk[aria-busy="false"]')
        await page.click("#storeCard")
        action="Ändern" if saved else "Anlegen"
        await page.wait_for_selector(f'#preview:has-text("{action}")')
        await page.click('#confirm button[value="yes"]')
        await page.wait_for_selector('#desk[aria-busy="false"]')
        assert await page.locator("#agendaList [data-entry]").count()==1
        await page.click('#agendaList button:text-is("Löschen")')
        await page.click('#confirm button[value="yes"]')
        await page.wait_for_selector('#desk[aria-busy="false"]')


async def check_late_card(page):
    ready,release=asyncio.Event(),asyncio.Event()

    async def hold(route):
        response=await route.fetch()
        assert response.ok
        ready.set()
        await release.wait()
        await route.fulfill(response=response)

    await page.click("#newCard")
    await page.fill("#entryTitle","Erste Zeichnung")
    await page.click("#storeCard")
    await page.wait_for_selector("#confirm[open]")
    await page.route("**/api/desk",hold,times=1)
    await page.click('#confirm button[value="yes"]')
    try:
        await asyncio.wait_for(ready.wait(),5)
        await page.fill("#entryTitle","Zweite Zeichnung")
        await page.fill("#entryBody","Skizze prüfen")
    finally:
        release.set()
    await page.wait_for_selector('#deskMessage:has-text("Neuere Eingaben")')
    assert await page.input_value("#entryTitle")=="Zweite Zeichnung"
    assert await page.input_value("#entryBody")=="Skizze prüfen"
    assert "Zweite Zeichnung" not in await page.text_content("#agendaList")
    await page.click("#storeCard")
    await page.click('#confirm button[value="yes"]')
    await page.wait_for_selector('#agendaList:has-text("Zweite Zeichnung")')
    for title in ("Erste Zeichnung","Zweite Zeichnung"):
        await page.locator("#agendaList [data-entry]").filter(has_text=title).get_by_text("Löschen",exact=True).click()
        await page.click('#confirm button[value="yes"]')
        await page.wait_for_selector('#desk[aria-busy="false"]')


async def check_capture_source(page):
    await page.click("#extractTasks")
    await page.wait_for_selector('#deskMessage:has-text("eigenen Text eingeben")')
    await page.evaluate('()=>$("captureDoc").add(new Option("Testquelle.md","37201"))')
    body="Bitte Musterkarte prüfen."
    seen=[]

    async def intercept(route):
        data=route.request.post_data_json if route.request.method=="POST" else {}
        if data.get("kind")!="extract":
            await route.fallback()
            return
        seen.append({k:data[k] for k in ("body","doc") if k in data})
        phrase="Bitte Zeichnung prüfen." if data.get("doc") else data["body"]
        await route.fulfill(json=dict(origin="Test",suggestions=[dict(kind="task",phrase=phrase,due=0)]))

    await page.route("**/api/desk",intercept)
    try:
        await page.fill("#captureBody",body)
        for doc in ("37201","","37201",""):
            await page.select_option("#captureDoc",doc)
            assert await page.is_disabled("#captureBody")==bool(doc)
            assert await page.input_value("#captureBody")==body
            assert not await page.text_content("#leadRows")
            assert ("Dokument" if doc else "eigene Text") in await page.text_content("#captureSource")
            await page.click("#extractTasks")
            expected="Zeichnung" if doc else "Musterkarte"
            await page.wait_for_selector(f'#leadRows:has-text("{expected}")')
            assert seen[-1]==({"doc":int(doc)} if doc else {"body":body})
    finally:
        await page.unroute("**/api/desk",intercept)
        await page.evaluate('()=>$("captureDoc").querySelector("option[value=\'37201\']").remove()')


async def check_occupied_days(page,series=False):
    today=date.fromisoformat(await page.evaluate('new Date().toLocaleDateString("sv-SE",{timeZone:"Europe/Berlin"})'))

    def at(offset,hour=0):
        return f"{today+timedelta(days=offset)}T{hour:02d}:00"

    items=[dict(kind="event",title="Tagung",due=at(0),end=at(3),allDay=True),
           dict(kind="event",title="Schicht",due=at(0,22),end=at(1,11)),
           dict(kind="event",title="Vorbereitung",due=at(0,20),end=at(1)),
           dict(kind="task",title="Protokoll",due=at(1,16))]
    if series:
        items.append(dict(kind="event",title="Daily",due=at(0,9),end=at(0,10),
                          repeat="FREQ=DAILY;COUNT=5",skipDates=[at(2)[:10]]))
    await page.evaluate("""async items=>{
      const {project}=await (await api("desk")).json();
      const post=async data=>(await api("desk",{project,...data})).json();
      for(const item of items){
        const {token}=await post({action:"operate",kind:"card",item});
        await post({action:"confirm",token});
      }
    }""",items)
    await page.click("#deskReload")
    await page.wait_for_selector('#dayTrack:has-text("Vorbereitung")')
    extra=["Daily"] if series else []
    assert await page.locator("#dayTrack .dayTitle").all_text_contents()==["Tagung",*extra,"Vorbereitung","Schicht"]
    await page.click("#dayNext")
    await page.wait_for_selector('#dayTrack:has-text("Schicht")')
    assert await page.locator("#dayTrack .dayTitle").all_text_contents()==["Tagung","Schicht",*extra,"Protokoll"]
    extra_time=["09:00"] if series else []
    assert await page.locator("#dayTrack time").all_text_contents()==["Ganztägig","Fortsetzung",*extra_time,"16:00"]
    await page.click("#dayNext")
    await page.wait_for_selector('#dayTrack:has-text("Tagung")')
    assert await page.locator("#dayTrack .dayTitle").all_text_contents()==["Tagung"]
    await page.click("#dayNext")
    if series:
        await page.wait_for_selector('#dayTrack:has-text("Daily")')
        assert await page.locator("#dayTrack .dayTitle").all_text_contents()==["Daily"]
        await page.evaluate('() => {$("dayNext").click();$("dayNext").click();}')
    await page.wait_for_selector('#dayTrack:has-text("Keine offenen")')
    if series:
        await page.route("**/api/desk?day=*",lambda route:route.fulfill(status=422,json={}),times=1)
        await page.click("#dayPrev")
        await page.wait_for_selector('#dayTrack:has-text("Kalender nicht verfügbar")')
        assert "Keine offenen" not in await page.text_content("#dayTrack")
        await page.click("#deskReload")
        await page.wait_for_selector('#dayTrack:has-text("Daily")')
    await page.click("#dayNow")
    await page.evaluate("""async titles=>{
      const {project,organizer}=await (await api("desk")).json();
      const post=async data=>(await api("desk",{project,...data})).json();
      for(const {id,rev,title} of organizer.cards.filter(c=>titles.includes(c.title))){
        const {token}=await post({action:"operate",kind:"purge",id,rev});
        await post({action:"confirm",token});
      }
    }""",[item["title"] for item in items])
    await page.click("#deskReload")
    await page.wait_for_selector('#agendaList:has-text("Keine passenden")')


async def check_card_conflicts(page):
    async def confirm():
        await page.click('#confirm button[value="yes"]')
        await page.wait_for_selector('#desk[aria-busy="false"]')

    await page.click("#newCard")
    await page.fill("#entryTitle","Planentwurf")
    await page.click("#storeCard")
    await confirm()
    parent=await page.locator("#agendaList [data-entry]").get_attribute("data-entry")
    await page.click("#newCard")
    await page.select_option("#entryType","decision")
    await page.fill("#entryTitle","Materialwahl")
    await page.fill("#entryBody","Entwurf behalten")
    for target in ("#newCard","#dayAdd",'#agendaList button:text-is("Bearbeiten")'):
        await page.click(target)
        await page.wait_for_selector('#preview:has-text("Kartenentwurf verwerfen")')
        await page.click('#confirm button[value="no"]')
        await page.wait_for_selector('#desk[aria-busy="false"]')
        assert await page.input_value("#entryTitle")=="Materialwahl"
        assert await page.input_value("#entryBody")=="Entwurf behalten"
        assert await page.input_value("#entryType")=="decision"
        assert await page.input_value("#entryDue")==""
    await page.select_option("#entryParent",parent)
    await page.click("#storeCard")
    await confirm()
    await page.select_option("#agendaFilter","task")
    assert "Materialwahl" not in await page.text_content("#agendaList")
    await page.click('#agendaList button:text-is("Löschen")')
    await page.wait_for_selector('#deskMessage:has-text("Verknüpfungen zuerst lösen")')
    await page.click('#entryLinks button:has-text("Materialwahl")')
    await page.wait_for_selector("#entryParent:focus")
    assert await page.input_value("#entryParent")==parent
    await page.select_option("#entryParent","0")
    await page.click("#storeCard")
    await confirm()
    await page.click('#agendaList button:text-is("Bearbeiten")')
    await page.wait_for_selector("#entryTitle:focus")
    await page.fill("#entryTitle","Entwurf B")
    await page.click("#newCard")
    await page.click('#confirm button[value="no"]')
    await page.wait_for_selector('#desk[aria-busy="false"]')
    assert await page.input_value("#entryTitle")=="Entwurf B"
    # Simulate another editor updating the stored row while this form stays open.
    await page.evaluate("""async id=>{
      const {project}=await (await api("desk")).json();
      const post=async data=>(await api("desk",{project,...data})).json();
      const {item}=await post({action:"operate",kind:"detail",id});
      const {token}=await post({action:"operate",kind:"card",id,rev:item.rev,item:{...item,title:"Fassung A"}});
      await post({action:"confirm",token});
    }""",int(parent))
    await page.click("#storeCard")
    await page.wait_for_selector('#deskMessage:has-text("Stand hat sich geändert")')
    await page.click("#compareCard")
    await page.wait_for_selector('#preview:has-text("Fassung A")')
    await page.click('#confirm button[value="no"]')
    assert await page.input_value("#entryTitle")=="Entwurf B"
    await page.click("#compareCard")
    await confirm()
    await page.click("#storeCard")
    await page.wait_for_selector('#preview:has-text("Entwurf B")')
    await confirm()
    await page.wait_for_selector('#agendaList:has-text("Entwurf B")')
    await page.click('#agendaList button:text-is("Bearbeiten")')
    await page.wait_for_selector("#entryTitle:focus")
    await page.fill("#entryBody","Zusatz nach Löschung")
    await page.evaluate("""async id=>{
      const {project}=await (await api("desk")).json();
      const post=async data=>(await api("desk",{project,...data})).json();
      const {item}=await post({action:"operate",kind:"detail",id});
      const {token}=await post({action:"operate",kind:"purge",id,rev:item.rev});
      await post({action:"confirm",token});
    }""",int(parent))
    await page.click("#storeCard")
    await page.wait_for_selector('#deskMessage:has-text("gelöscht")')
    await page.click("#copyMissingCard")
    assert await page.input_value("#entryBody")=="Zusatz nach Löschung"
    assert await page.input_value("#entryParent")=="0"
    await page.click("#storeCard")
    await page.wait_for_selector('#preview:has-text("Anlegen")')
    await confirm()
    assert await page.locator("#agendaList [data-entry]").get_attribute("data-entry")!=parent
    for kind in ("task","decision"):
        await page.select_option("#agendaFilter",kind)
        await page.click('#agendaList button:text-is("Löschen")')
        await confirm()
    await page.select_option("#agendaFilter","")
    await page.wait_for_selector('#agendaList:has-text("Keine passenden")')
    await page.click("#newCard")
    await page.fill("#entryTitle","Entwurf zum Verwerfen")
    await page.click("#dayAdd")
    await confirm()
    assert await page.input_value("#entryTitle")==""
    assert await page.input_value("#entryType")=="event"
    assert (await page.input_value("#entryDue")).endswith("T09:00")
    await page.click("#clearCard")
