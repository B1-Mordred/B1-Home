"""Synthetic cases in the isolated owner browser."""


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
    for kind in ("task","decision"):
        await page.select_option("#agendaFilter",kind)
        await page.click('#agendaList button:text-is("Löschen")')
        await confirm()
    await page.select_option("#agendaFilter","")
    await page.wait_for_selector('#agendaList:has-text("Keine passenden")')
