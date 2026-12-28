"""Isolated room display with synthetic status replies and no physical device."""


async def check_room(tab, url):
    state = dict(stop=503, polls=0, hints=False, serial=1, lux=20, sample=1)

    async def reply(route):
        op = route.request.url.rsplit("/", 1)[-1]
        if op == "roomStop":
            if state["stop"] == 0:
                return await route.abort()
            return await route.fulfill(status=state["stop"], json={"closed": state["stop"] == 200})
        if op == "poll":
            state["polls"] += 1
            if state.get("failure"):
                return await route.fulfill(status=state["failure"], json={})
            reading = dict(metric="lux", channel="light", sample=state["sample"],
                           label="Licht", unit="lx", value=state["lux"], age=0)
            feed = dict(room="Beispiel", name="Test", values=[reading], serial=state["serial"],
                        hints=state["hints"])
            return await route.fulfill(json=dict(feed=feed, operatingMode=state.get("mode", "normal")))
        await route.abort()

    await tab.add_init_script("""
        const realTime = Date.now.bind(Date);
        // Nur den Uhr-Tick vorspulen. Die Statusüberwachung läuft in Echtzeit.
        const interval = window.setInterval;
        window.setInterval = (fn, delay, ...args) => {
            if (delay === 1000 && fn.name === "clock") {
                window.timerTick = fn;
                return 0;
            }
            return interval(fn, delay, ...args);
        };
        window.advance = 0;
        Date.now = () => realTime() + window.advance;
    """)
    await tab.route("**/view/*", reply)
    await tab.goto(url)

    async def connect():
        await tab.evaluate('localStorage.setItem("b1.paired","1")')
        await tab.reload()
        await tab.wait_for_selector('#readings:has-text("lx")')

    async def poll():
        async with tab.expect_response("**/view/poll"):
            await tab.evaluate('dispatchEvent(new Event("online"))')
        await tab.evaluate('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))')

    await connect()
    state["hints"] = True
    await tab.evaluate("advance += 25000")
    await poll()
    assert await tab.get_attribute("body", "data-dim") == "dark"
    for sample in (2, 3):
        state["sample"] = sample
        await poll()
    assert "Wenig Licht" in await tab.text_content("#comfort")
    assert await tab.get_attribute("body", "data-dim") == "off"
    await tab.evaluate("advance += 25000")
    await poll()
    assert await tab.get_attribute("body", "data-dim") == "dark"
    state["hints"] = False
    state["mode"] = "alarm"
    await poll()
    await tab.evaluate("advance += 25000")
    await poll()
    assert await tab.get_attribute("body", "data-dim") == "off"
    state["mode"] = "normal"

    await poll()
    assert "Verbindungsverlust" in await tab.inner_text("#timerScope")
    await tab.click("#countdown")
    state["lux"] = 46
    await poll()
    assert "abbrechen" in await tab.text_content("#countdown")
    await tab.click("#countdown")
    assert await tab.text_content("#timerNotice") == ""
    await tab.click("#countdown")
    state["failure"] = 503
    await poll()
    await tab.wait_for_selector('#timerNotice:has-text("beendet")')
    assert await tab.text_content("#readings") == ""
    state["failure"] = 0
    await poll()
    await tab.click("#countdown")
    state["serial"] += 1
    await poll()
    assert "beendet" in await tab.text_content("#timerNotice")
    await tab.click("#countdown")
    await tab.reload()
    await tab.wait_for_selector("#countdown")
    assert "beendet" in await tab.text_content("#timerNotice")
    assert "5 min" in await tab.text_content("#countdown")

    state["mode"] = "quiet"
    await poll()
    await tab.click("#countdown")
    await tab.evaluate("advance += 30000")
    await poll()
    assert await tab.get_attribute("body", "data-dim") == "dark"
    await tab.evaluate("""() => {
        const original = performance.now.bind(performance);
        try {
            performance.now = () => original() + 301000;
            timerTick();
            timerTick();
        } finally { delete performance.now; }
    }""")
    assert "abgelaufen" in await tab.inner_text("#timerAlarm")
    await tab.evaluate("advance += 35000")
    await poll()
    assert await tab.get_attribute("body", "data-dim") == "off"
    await tab.click("#countdown")
    assert await tab.text_content("#timerAlarm") == ""
    await tab.evaluate("advance += 35000")
    await poll()
    assert await tab.get_attribute("body", "data-dim") == "dark"

    for status in (503, 0, 200):
        state["stop"] = status
        await connect()
        await tab.click("#roomStop")
        await tab.wait_for_selector("#join")
        message = "Raumfreigabe beendet" if status == 200 else "Stopp nicht bestätigt"
        await tab.wait_for_selector(f'#status:has-text("{message}")')
        assert await tab.text_content("#readings") == ""
        before = state["polls"]
        await tab.reload()
        await tab.wait_for_selector("#join")
        assert state["polls"] == before
        assert ("Stopp nicht bestätigt" in await tab.text_content("#status")) == (status != 200)

    await connect()
    state["failure"] = 403
    await tab.evaluate('dispatchEvent(new Event("online"))')
    await tab.wait_for_selector('#status:has-text("Neu koppeln")')
    assert await tab.evaluate('localStorage.getItem("b1.paired")') is None
    await tab.close()
