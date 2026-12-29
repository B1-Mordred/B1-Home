"""Synthetic speech and text commands with a counting loopback reader."""
import base64
import time
import unittest
from unittest.mock import patch

from aiohttp import web

import test_speakers as base
from app import authority
from app.dialogue import route
from app.speakers import commands


class SearchCommands(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.bypass_signal()
        self.h.selection.delay = .001
        self.number = 0
        self.calls = []

        async def reader(req):
            self.calls.append((req.path, await req.json()))
            return web.json_response(dict(provider="Brave", sources=[
                dict(title="Polarlicht", url=f"https://{host}.example/",
                     excerpt="Das Polarlicht leuchtet am Himmel.") for host in ("a", "b")]))

        service = web.Application()
        service.router.add_post("/search", reader)
        service.router.add_post("/report", reader)
        target = await self.listen(service)
        self.startpatch(patch("app.web.SEARCH", str(target.make_url("/")).rstrip("/")))

    async def voice(self, text):
        self.number += 1
        self.text = text
        res = await self.speak(self.number)
        self.assertEqual(res.status, 200, text)
        return await res.json()

    async def test_no_outgoing_request_for_retraction_or_local_destination(self):
        self.register(rights=["research", "autoWeb", "semantic", "context"])
        await self.arm("browser")
        for text in ("Suche nicht im Internet nach Polarlicht.",
                     "Suche im Internet nicht nach Polarlicht.",
                     "Suche im Internet nach Polarlicht, nein, doch nicht.",
                     "Suche im Internet nach Polarlicht. Stopp.",
                     "Suche im Internet nach Polarlicht. Brich die Suche ab!",
                     "Suche im Internet nach Polarlicht. Ich nehme das zurück.",
                     "Suche im Internet nach Polarlicht, abbrechen.",
                     "Keine Websuche nach Polarlicht.", "Suche lokal nach Polarlicht.",
                     "Suche nach Polarlicht nur offline.", "Suche in Plex nach Polarlicht.",
                     "Suche im Gedächtnis nach Polarlicht.", "Suche auf dem NAS nach Polarlicht.",
                     "Suche auf der Festplatte nach Polarlicht.", "Suche in der Mediathek nach Polarlicht.",
                     "Suche im lokalen Archiv nach Polarlicht.",
                     "Suche in der lokalen Mediathek nach Polarlicht.",
                     "Suche auf unserer privaten Festplatte nach Polarlicht.",
                     "Suche in meinem eigenen Archiv nach Polarlicht."):
            with self.subTest(text=text):
                for source in ("typed", "voice"):
                    response = await self.post("chat", prompt=text, source=source)
                    await response.read()
                    self.assertFalse(self.calls)
                reply = await self.voice(text)
                self.assertNotIn("sources", reply)
                self.assertFalse(self.calls)
        for text in ("/web Polarlicht, doch nicht", "/recherche Polarlicht nur offline"):
            self.assertEqual((await self.post("chat", prompt=text)).status, 422)
        self.assertFalse(self.calls)
        for topic in ("Polarlicht", "„Nicht jetzt“"):
            prompt = "Suche im Internet nach " + topic
            self.assertEqual((await self.post("chat", prompt=prompt)).status, 200)
            await self.voice(prompt)
            self.assertEqual(self.calls, [("/search", {"query": topic}), ("/report", {"query": topic})])
            self.calls.clear()

    async def test_only_the_topic_reaches_each_reader_once(self):
        self.register(rights=["research"])
        await self.arm("browser")
        for text in ("Suche, bitte, im Internet nach Polarlicht.",
                     "Suche bitte, im Netz nach Polarlicht!", "BITTE, suche im Web nach Polarlicht.",
                     "Suche online nach Polarlicht.", "Suche bitte im Web nach Polarlicht."):
            with self.subTest(text=text):
                response = await self.post("chat", prompt=text)
                await response.read()
                self.assertEqual(response.status, 200)
                self.assertEqual(len((await self.voice(text))["sources"]), 2)
                self.assertEqual(self.calls, [("/search", {"query": "Polarlicht"}),
                                              ("/report", {"query": "Polarlicht"})])
                self.calls.clear()
        self.assertFalse(self.up.requests)

    async def test_close_heard_topics_never_reach_a_reader_or_become_a_confirmation(self):
        for topic in ("Bullerlicht", "Polarlich", "Bolarlicht", "Regenbogn"):
            reply=await self.post("chat", prompt="Suche im Internet nach "+topic,source="voice")
            self.assertEqual(reply.status,422)
            self.assertIn("Suchbegriff",await reply.text())
        self.assertFalse(self.calls)
        self.register(rights=["research", "context","autoWeb"])
        await self.arm("browser")
        for topic in ("Bullerlicht","Polarlich", "Bolarlicht in Island", "Regenbogn"):
            result=await self.voice("Meine Anfrage lautet, suche im Internet nach "+topic+".")
            self.assertIn("nichts gesendet",result["answer"])
            self.assertNotIn("sources",result)
            self.assertNotIn(topic,result["answer"])
        self.assertFalse(self.calls or self.up.requests)
        result=await self.voice("Suche im Internet nach Polarlicht.")
        self.assertEqual(len(result["sources"]),2)
        self.assertEqual(self.calls,[("/report",{"query":"Polarlicht"})])
        self.calls.clear()
        explicit=await self.post("chat",prompt="Suche im Internet nach Bullerlicht.")
        await explicit.read()
        self.assertEqual(self.calls,[("/search",{"query":"Bullerlicht"})])

    async def test_no_voice_fallthrough_to_typed_reader(self):
        for mode in ("fast","analysis"):
            reply=await self.post("chat", prompt="/web Bullerlicht",source="voice",mode=mode)
            self.assertEqual(reply.status,403)
        with patch.object(self.front,"remote",True):
            reply=await self.post("chat",prompt="Suche im Internet nach Bullerlicht",source="voice")
            self.assertEqual(reply.status,403)
        self.assertFalse(self.calls or self.up.requests)
        reply=await self.post("chat",prompt="/web Polarlicht",mode="fast")
        await reply.read()
        self.assertEqual(self.calls,[("/search",{"query":"Polarlicht"})])

    async def test_spoken_veto_before_search_and_no_implicit_recovery(self):
        self.register(rights=["research","context","autoWeb","semantic"])
        await self.arm("browser")
        for suffix in ("Notstopp","Halt!","Nein, nichts senden","Niemals","Auf keinen Fall"):
            reply=await self.voice("Suche im Internet nach Polarlicht. "+suffix)
            self.assertNotIn("sources",reply)
        self.assertFalse(self.calls or self.up.requests)
        await self.voice("Suche im Internet nach Haltestelle.")
        self.assertEqual(self.calls,[("/report",{"query":"Haltestelle"})])

    async def test_fragments_prompt_locally_even_with_auto_permission(self):
        self.register(rights=["research", "autoWeb"])
        await self.arm("browser")
        for text in ("Suche im Internet nach.", "Suche bitte im Internet nach.",
                     "Suche mal im Web nach.", "Suche im Netz nach.", "Suche online nach.",
                     "Schau im Internet nach.", "Könntest du bitte im Web nachsehen?",
                     "Im Internet nach Polarlicht.", "Uche im Web nach Wetter heute.",
                     "Suche, bitte, im Netz nach …"):
            with self.subTest(text=text):
                response = await self.post("chat", prompt=text)
                self.assertEqual(response.status, 422)
                self.assertIn("suchen", await response.text())
                reply = await self.voice(text)
                self.assertIn("vollständigen Suchauftrag", reply["answer"])
                self.assertNotIn("sources", reply)
        self.assertFalse(self.calls or self.up.requests or self.h.dialog.history)

    async def test_private_and_local_requests_do_not_reach_the_reader(self):
        self.register(rights=["research"])
        await self.arm("browser")
        for text in ("Suche im Projekt nach Orion.", "Suche, bitte, im Projektwissen nach Orion.",
                     "Suche in meinem Projekt nach Orion."):
            reply = await self.post("chat", prompt=text)
            self.assertEqual(reply.status, 422)
            self.assertIn("/wissen", await reply.text())
        self.assertEqual((await self.post("chat", prompt="Suche bitte, im Web nach test@example.org.")).status, 422)
        self.assertEqual(commands.parse("Suche im Projekt nach Orion.").name, "files")
        self.text = "Suche, bitte, im Internet nach meinem Kalender."
        self.assertEqual((await self.speak(99)).status, 403)
        self.assertIn("öffentliche Quellen", (await self.voice("Hast du Internetzugriff?"))["answer"])
        self.assertFalse(self.calls or self.up.requests)

    async def test_classic_voice_does_not_send_a_fragment_as_a_literal_web_query(self):
        response = await self.post("chat", prompt="Jarvis, suche bitte im Web nach.", source="voice", mode="web")
        self.assertEqual(response.status, 422)
        self.assertIn("Suchauftrag", await response.text())
        self.assertFalse(self.calls or self.up.requests)

    async def test_room_fragment_does_not_reuse_previous_sources(self):
        self.register(rights=["research", "context", "semantic", "autoWeb"])
        await self.arm("browser", "term/labor")
        display = self.front.desk.world.displays
        room = dict(p=self.p, name="labor", talk=True, identity="first", last=time.monotonic())
        view = dict(activity="Projekt", title="Nur Anzeige", steps=[], note="")

        async def speak(index, text):
            self.text = text
            return await display.speak(room, base64.b64encode(base.block(index)).decode(), output=False)

        with patch.object(display, "access", return_value=(view, None)):
            self.assertEqual(len((await speak(1, "Suche nach Polarlicht."))["sources"]), 2)
            reply = await speak(2, "Suche im Netz nach.")
        self.assertIn("vollständigen Suchauftrag", reply["text"])
        self.assertFalse(reply["sources"] or self.up.requests)
        self.assertEqual(self.calls, [("/report", {"query": "Polarlicht"})])

    async def test_disabled_reader_with_missing_right_and_unknown_voice(self):
        self.register(rights=[])
        await self.arm("browser")
        denied = await self.voice("Suche, bitte, im Internet nach Polarlicht.")
        self.assertEqual(denied["voiceRoute"], "blocked")
        self.assertIn("Stimmprofil", denied["answer"])
        self.front.research_enabled = False
        offline = await self.voice("Suche im Internet nach Polarlicht.")
        self.assertEqual(offline["voiceRoute"], "blocked")
        self.assertIn("ausgeschaltet", offline["answer"])
        self.proof = base.measure(1)
        unknown = await self.voice("Suche im Web nach Polarlicht.")
        self.assertFalse(unknown["answer"])
        self.assertNotIn("voiceRoute", unknown)
        self.assertNotIn("Stimmprofil", str(unknown))
        self.assertFalse(self.calls or self.up.requests)

    async def test_disabled_reader_and_low_tool_limits(self):
        self.register(rights=["research"])
        self.front.research_enabled = False
        for tool in ("speakers", "research"):
            self.front.desk.set_policy(self.p, 4, {**dict.fromkeys(authority.TOOLS, 4), tool: 2})
            await self.arm("browser")
            reply = await self.voice("Suche nach " + tool)
            self.assertEqual(reply["voiceRoute"], "blocked")
            self.assertIn("ausgeschaltet", reply["answer"])
        self.assertFalse(self.calls or self.up.requests)


class SearchGrammar(unittest.TestCase):
    def test_phrase_punctuation_and_deliberate_quotes(self):
        for topic in ("Polarlicht", "C++, Version 3.2", "„nach“", '"bitte"', "Bitte, bitte",
                      "Online Banking", "Im Netz der Spinne"):
            text = f"Suche bitte, im Internet nach {topic}."
            with self.subTest(topic=topic):
                self.assertEqual(route(text), ("web", topic))
                self.assertEqual(route(text, "web"), ("web", topic))
                self.assertEqual(commands.parse(text).arg, topic)
        self.assertEqual(commands.parse("Kannst du im Internet nach Polarlicht suchen?").arg, "Polarlicht")
        self.assertEqual(route("/web C++?"), ("web", "C++?"))
        self.assertEqual(route("Suche im Netz nach Polarlicht.", "fast")[0], "fast")
        self.assertEqual(route("Suche im Netz nach Polarlicht.", "analysis")[0], "analysis")
