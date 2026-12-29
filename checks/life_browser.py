"""Owner and two isolated room clients, loopback only, synthetic sensors."""

import os
import sys
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / f) for f in (".", "tests", "checks")]
import initiative_browser as baseline
from terminal_room import check_room
import test_integration as integration

from app import authority
from app.life import journal, model
from app.nodes import catalog as c
from app.nodes import twin


class Browser(baseline.Browser):
    test_initiative = None

    async def goal_drafts(self, owner, desk, project, confirm):
        card = owner.locator("#lifeGoals .card").filter(has_text="Motor testen")
        other = owner.locator("#lifeGoals .card").filter(has_text="Halter montieren")
        evidence = card.get_by_label("Nachweis für den nächsten Schritt")
        budget = card.get_by_label("Minuten pro Woche")
        await evidence.fill("Motor vermessen")
        await other.get_by_label("Nachweis für den nächsten Schritt").fill("Anderer Entwurf")
        await card.get_by_text("Zeitbudget ändern").click()
        await budget.fill("180")

        async def unchanged():
            await owner.wait_for_selector('#desk[aria-busy="false"]')
            self.assertEqual(await evidence.input_value(), "Motor vermessen")
            self.assertEqual(await budget.input_value(), "180")
            self.assertTrue(await budget.is_visible())
            self.assertEqual(await other.get_by_label("Nachweis für den nächsten Schritt").input_value(),
                             "Anderer Entwurf")

        await owner.click("#lifeRefresh")
        await unchanged()
        await owner.click('#lifeProfile button:has-text("Kürzer")')
        await owner.click('#confirm button[value="no"]')
        await unchanged()
        await owner.click('#lifeProfile button:has-text("Kürzer")')
        await confirm("Rückmeldung")
        await unchanged()
        goal = next(g for g in journal.records(desk.db, project, "goal")
                    if g["body"]["steps"][0] == "Motor testen")
        with desk.db:
            journal.put(desk.db, project, "goal", dict(goal["body"], weekly=120),
                        goal["expires"], goal["ref"])
        await owner.click("#lifeRefresh")
        await card.get_by_role("alert").wait_for()
        self.assertIn("Motor vermessen", await card.inner_text())
        self.assertFalse(await evidence.count())
        await card.get_by_text("Entwurf in neue Version übernehmen").click()
        await unchanged()
        self.assertEqual(journal.get(desk.db, project, "goal", goal["ref"])["body"]["weekly"], 120)
        await card.get_by_text("Schritt abschließen").click()
        await confirm("Motor vermessen")
        self.assertEqual(await evidence.input_value(), "")
        self.assertEqual(await budget.input_value(), "180")
        await card.get_by_text("Neu planen").click()
        await confirm("180 min/Woche")
        self.assertEqual(journal.get(desk.db, project, "goal", goal["ref"])["body"]["weekly"], 180)
        await owner.click("#lifePower")
        await owner.click("#lifeNav")
        self.assertEqual(await other.get_by_label("Nachweis für den nächsten Schritt").input_value(), "")

    async def test_life(self):
        desk = self.front.desk
        p = "Allgemein"
        desk.set_policy(p, 4, dict.fromkeys(authority.TOOLS, 4))
        h = desk.nodes
        h.enabled = True
        t = desk.world.displays
        t.enabled = True
        station = web.Application()

        async def asset(req):
            return web.FileResponse(
                Path(__file__).resolve().parents[1]
                / "app"
                / "static"
                / ("terminal." + req.match_info["ext"])
            )

        station.router.add_get("/terminal.{ext:html|css|js|start.js|downloads.js|webmanifest|svg}", asset)

        async def shared(req):
            return web.FileResponse(Path(__file__).resolve().parents[1] / "app" / "static" / req.path[1:])

        for asset_name in ("ring.js", "model_view.js", "surfaces.css", "model.js", "player.js", "cinema.css"):
            station.router.add_get("/" + asset_name, shared)
        station.router.add_post("/view/{op}", t.handle)
        site = await self.listen(station)
        rooms = [("flur", 120), ("werkbank", 486)]
        for i, (name, lux) in enumerate(rooms):
            room = twin.room(dict(name=name, x=500 * i, width=420, depth=350))
            desk.db.execute("INSERT INTO node_rooms VALUES(?,?,?)", (p, name, c.dump(room)))
            dev = f"esp-{i + 1:012x}"
            spec = c.profile(dict(board="esp32dev", parts=["lux"]))
            r = dict(
                device=dev,
                project=p,
                name="Licht " + name,
                binding="b" * 32,
                generation="d" * 32,
                room=name,
                x=11,
                y=10,
                spec=spec,
                cap=4,
                state="Bereit",
                note="",
                active="a" * 32,
                target="",
                manual={},
                rule=None,
                stats=twin.new_stats(twin.clock()),
            )
            h.save(r)
            h.live[dev] = dict(
                stamp=time.monotonic(),
                sample=dict(
                    version=r["active"], n=1, guard=True, levels={}, values=dict(lux=lux), ack=0
                ),
                faults=[],
            )
        # The clock advances while Chromium fills the controls. Simulate fresh sensor arrivals.
        original = h.ready

        def ready(r):
            h.live[r["device"]]["stamp"] = time.monotonic()
            return original(r)

        h.ready = ready
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("CHROMIUM"),
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-background-networking"],
            )
            errors = []

            async def page(w):
                tab = await browser.new_page(viewport=dict(width=w, height=880))
                tab.set_default_timeout(10000)
                tab.on("pageerror", lambda e: errors.append(str(e)))
                tab.on(
                    "request",
                    lambda r: (
                        errors.append(r.url)
                        if r.url.startswith("http")
                        and not r.url.startswith((str(site.make_url("/")), str(self.site.make_url("/"))))
                        else None
                    ),
                )
                return tab

            await check_room(await page(390), str(site.make_url("/terminal.html")))
            owner = await page(1250)
            key = integration.secret("login")

            async def confirm(text):
                await owner.locator("#preview").filter(has_text=text).wait_for()
                await owner.fill("#extraCode", key)
                await owner.click('#confirm button[value="yes"]')
                await owner.wait_for_selector("#confirm", state="hidden")
                await owner.wait_for_selector('#deskMessage:has-text("bestätigt")')

            try:
                await owner.goto(str(self.site.make_url("/")))
                await owner.fill("#code", key)
                await owner.click("#login button")
                await owner.click("#work")
                graph = model.graph
                for places in ([], ["werkbank"]):
                    with patch.object(model, "graph", lambda d, project: dict(graph(d, project), rooms=places)):
                        await owner.click("#lifeNav")
                        await owner.click("#lifeFusion > summary")
                        self.assertEqual(await owner.is_visible("#lifeRoomHint"), not places)
                        self.assertEqual(await owner.is_disabled("#lifeCompare"), not places)
                        await owner.click("#deskClose")
                        await owner.click("#work")
                await owner.click("#lifeNav")
                await owner.wait_for_selector("#lifePlace option:nth-child(2)", state="attached")
                self.assertFalse(await owner.is_disabled("#lifeCompare"))
                before = desk.policy.view(p), desk.policy.stopped
                for keyboard in (False, True):
                    link = owner.locator("#lifePower")
                    await link.wait_for()
                    if keyboard:
                        await link.press("Enter")
                    else:
                        await link.click()
                    await owner.wait_for_selector('#desk[data-section="control"] #projectLevel:focus')
                    assert await owner.inner_text("#deskTitle") == "Autonomie"
                    assert await owner.is_visible('#deskNav [data-panel="control"][aria-current="true"]')
                    assert await owner.input_value("#projectLevel") == str(before[0]["level"])
                    assert await owner.locator("#caps select:visible").count() == len(authority.TOOLS)
                    assert await owner.is_visible("#panic") and await owner.is_visible("#allStop")
                    assert not await owner.is_visible("#power") and not await owner.is_visible("#confirm")
                    assert (desk.policy.view(p), desk.policy.stopped) == before
                    await owner.click("#lifeNav")
                await owner.click("#lifeNew > summary")
                await owner.fill("#lifeGoal", "Montierung")
                await owner.fill("#lifeSteps", "Ring prüfen\nHalter montieren")
                await owner.click("#lifeCreate")
                await confirm("Ring prüfen")
                await owner.fill("#lifeGoals input:first-of-type >> nth=0", "Messung abgeschlossen")
                await owner.click('#lifeGoals button:has-text("Schritt abschließen")')
                await confirm("Messung abgeschlossen")
                await owner.wait_for_selector('#lifeGoals:has-text("1 / 2")')
                await owner.click("#lifeMemory > summary")
                await owner.fill("#lifeTitle", "Distanzring")
                await owner.fill("#lifeDetail", "Nur am B1 sichtbar")
                await owner.click("#lifeRemember")
                await confirm("Distanzring")
                await owner.wait_for_selector('#lifeEpisodes:has-text("Nur am B1 sichtbar")')
                await owner.click("#lifePerson > summary")
                await owner.check("#lifeLearn")
                await owner.click("#lifeConfigure")
                await confirm("Lernen an")
                await owner.check("#lifeCapture")
                await owner.click("#lifeFollow")
                await confirm("Arbeitsbeginn und Abschluss")
                await owner.wait_for_selector('#lifeProfile:has-text("Eine Rückmeldung beendet")')
                await owner.click('#lifeProfile button:has-text("Kürzer")')
                await owner.locator("#preview").filter(has_text="Begleitung endet").wait_for()
                self.assertIn("nicht mehr automatisch erfasst", await owner.inner_text("#preview"))
                await owner.click('#confirm button[value="no"]')
                await owner.wait_for_selector('#deskMessage:has-text("Verworfen")')
                self.assertTrue(await owner.is_disabled("#lifeFollow"))
                await owner.click('#lifeProfile button:has-text("Kürzer")')
                await confirm("Begleitung freigeben")
                self.assertFalse(await owner.is_disabled("#lifeFollow"))
                await owner.wait_for_selector('#lifeProfile:has-text("Stilwert 1")')
                await owner.click('#lifeGoals button:has-text("Täglich prüfen")')
                await confirm("auch nach Neustart")
                await owner.wait_for_selector('#lifeGoals:has-text("Tägliche Prüfung")')
                await owner.click("#lifeConfigure")
                preview = owner.locator("#preview")
                await preview.filter(has_text="unveränderten Einstellungen").wait_for()
                self.assertIn("Tägliche Prüfungen, die enden · 1", await preview.inner_text())
                self.assertIn("Montierung", await preview.inner_text())
                await confirm("neu bestätigen")
                await owner.wait_for_selector('#lifeGoals button:has-text("Täglich prüfen")')
                (goal,) = journal.records(desk.db, p, "goal")
                with desk.db:
                    journal.put(desk.db, p, "goal", dict(goal["body"], due=int(time.time()) - 60),
                                goal["expires"], goal["ref"])
                await owner.click("#lifeRefresh")
                await owner.wait_for_selector('#lifeGoals:has-text("Frist verstrichen")')
                self.assertIn("30 min fehlen", await owner.inner_text("#lifeGoals"))
                self.assertNotIn("min/Woche nötig", await owner.inner_text("#lifeGoals"))
                await owner.fill("#lifeGoal", "Montierung")
                await owner.fill("#lifeSteps", "Motor testen\nStecker prüfen")
                await owner.click("#lifeCreate")
                await confirm("Motor testen")
                labels = await owner.locator("#lifeLink option").all_text_contents()
                self.assertEqual(len(set(labels)), 3)
                for step in ("Motor testen", "Halter montieren"):
                    label, = (text for text in labels if step in text)
                    await owner.select_option("#lifeLink", label=label)
                    await owner.fill("#lifeTitle", "Messung")
                    await owner.fill("#lifeDetail", "Geprüft")
                    await owner.click("#lifeRemember")
                    await owner.locator("#preview").filter(has_text=label).wait_for()
                    await owner.click('#confirm button[value="no"]')
                    await owner.wait_for_selector('#deskMessage:has-text("Verworfen")')
                await self.goal_drafts(owner, desk, p, confirm)
                await owner.set_viewport_size({"width": 390, "height": 844})
                await owner.wait_for_timeout(350)
                self.assertTrue(await owner.evaluate("() => life.scrollWidth<=life.clientWidth+2"))
                await owner.set_viewport_size({"width": 1250, "height": 880})
                session = self.front.sessions[
                    next(x["value"] for x in await owner.context.cookies() if x["name"] == "b1home")
                ]
                panels = []
                for name, _ in rooms:
                    pre = await desk.world.request(
                        p,
                        session,
                        dict(
                            verb="pair",
                            value=dict(name=name, room=name, minutes=20, talk=False, camera=False),
                        ),
                    )
                    code = (await desk.confirm(p, session, dict(token=pre["token"], code=key)))["pair"]
                    tab = await page(390)
                    await tab.goto(str(site.make_url("/terminal.html")))
                    await tab.wait_for_selector("#wave")
                    # An unpaired terminal can animate, but must never start audio.
                    frame = await tab.locator("#wave").evaluate("canvas=>canvas.toDataURL()")
                    await tab.wait_for_function("frame=>document.getElementById('wave').toDataURL()!==frame", arg=frame)
                    self.assertFalse(await tab.is_visible("#talk"))
                    await tab.fill("#code", code)
                    await tab.click("#pair")
                    await tab.wait_for_selector('#status:has-text("Warte")')
                    panels.append(tab)
                await owner.click("#lifeTerminals > summary")
                await owner.click("#lifeRefresh")
                for name, _ in rooms:
                    card = owner.locator("#lifeClients .card").filter(has_text="Licht " + name)
                    await card.locator("input").first.check()
                    await card.locator('button:has-text("Raumansicht")').click()
                    await confirm("Messwerte im Raum")
                for i, tab in enumerate(panels):
                    await tab.wait_for_selector('#readings:has-text("' + str(rooms[i][1]) + ' lx")')
                    self.assertNotIn(str(rooms[1 - i][1]), await tab.text_content("#readings"))
                    self.assertNotIn("Distanzring", await tab.text_content("body"))
                    self.assertEqual(await tab.context.cookies(), [])
                self.assertFalse(await panels[0].is_visible("#talk"))
                self.assertEqual(await panels[0].text_content("#phase"), "Bereit")
                self.assertEqual(await panels[0].locator("#readings svg").count(), 0)
                h.live["esp-000000000001"]["sample"].update(n=2, values=dict(lux=160))
                await panels[0].wait_for_selector("#readings svg polyline")
                self.assertEqual(await panels[1].locator("#readings svg").count(), 0)
                await panels[0].set_viewport_size(dict(width=800, height=480))
                self.assertTrue(await panels[0].evaluate("()=>document.body.scrollWidth<=innerWidth"))
                await panels[0].click("#countdown")
                await panels[0].wait_for_selector('#countdown:has-text("abbrechen")')
                await panels[0].click("#roomStop")
                await panels[0].wait_for_selector("#join")
                self.assertEqual(await panels[0].text_content("#phase"), "Raumterminal")
                self.assertEqual(await panels[0].locator("#readings svg").count(), 0)
                self.assertTrue(await panels[1].is_visible("#roomFeed"))
                await owner.click("#lifeStop")
                await panels[1].wait_for_selector("#roomFeed", state="hidden")
                self.assertEqual(await panels[1].text_content("#readings"), "")
                await owner.click("#deskClose")
                self.assertEqual(await owner.text_content("#lifeEpisodes"), "")
                await owner.click("#keys")
                await owner.fill("#question", "Wo waren wir stehen geblieben?")
                await owner.click("#send")
                await owner.wait_for_selector('#feed:has-text("Nur am B1 sichtbar")')
                await owner.click('#feed button:has-text("Persönliche Autonomie öffnen")')
                await owner.wait_for_selector('#lifeGoals:has-text("Halter montieren")')
                self.assertFalse(errors, errors)
            except Exception:
                print(
                    errors,
                    await owner.text_content("#deskMessage"),
                    await owner.text_content("#lifeStatus"),
                )
                raise
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
