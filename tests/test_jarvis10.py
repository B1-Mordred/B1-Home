"""Reproducible, disposable JARVIS 10.0 projects, without a network or real voiceprints."""
import unittest
from unittest.mock import patch, AsyncMock

import test_jarvis95 as prior
from test_speakers import Rig, block
from app.speakers import routing, commands


class Ten(Rig,unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d=self.front.desk
        self.inv=self.d.inventory
        self.s=self.front.sessions[self.sid]

    draft=prior.Dialogue.draft
    apply=prior.Dialogue.apply
    create=prior.Dialogue.create
    say=prior.Dialogue.say
    setup_voice=prior.Dialogue.setup_voice
    row=prior.Dialogue.row
    meta=prior.Dialogue.meta
    project=prior.Dialogue.project
    chat=prior.Dialogue.chat

    def request(self,verb,**args):
        return self.d.assistance.request(self.p,self.s,dict(verb=verb,value=args))

    async def accept(self,verb,**args):
        preview=self.request(verb,**args)
        return await self.d.confirm(self.p,self.s,dict(token=preview["token"],code=self.code))

    async def test_correction_in_one_turn_is_read_only(self):
        await self.setup_voice(["inventory","context","booking"])
        await self.create(name="Batterien",code="BAT1",place="Box B")
        result=await self.say(1,"Inventar M3X, nein, ich meinte Inventar BAT1")
        self.assertIn("Box B",result)
        self.assertNotIn("Regal A",result)
        await self.say(2,"Inventar M3X, nein, ich meinte reserviere zwei M3X")
        self.assertFalse(self.h.dialog.bookings)

    async def test_four_reads_and_no_action_composition(self):
        text="Meine Termine heute sowie meine offenen Aufgaben und Inventar M3X und Einkaufsliste"
        self.assertEqual(len(routing.plan(text)),4)
        self.assertFalse(routing.plan(text+" und buche zwei aus"))
        await self.setup_voice(["calendar","tasks","inventory","context"])
        self.assertIn("Regal A",await self.say(1,text))
        self.assertFalse(self.up.requests)

    async def test_plan_edit_and_move_preserve_identity_deadlines_and_reject_stale_views(self):
        helper=self.d.assistance
        tool=await self.create(name="Drehbank",code="DREH",kind="asset",amount=0,minimum=0)
        for name,minutes in (("Messen",11),("Bohren",32),("Prüfen",23)):
            await self.accept("step",name=name,minutes=minutes)
        before=self.request("view")
        first,middle,last=before["steps"]
        details=dict(id=middle["id"],version=before["stepVersion"],name="Bohren",minutes=33,item=tool)
        self.assertIn("32 Min.",self.request("editStep",**details)["preview"])
        self.assertEqual(self.request("view")["steps"],before["steps"])
        await self.accept("editStep",**details)
        with self.assertRaisesRegex(ValueError,"Arbeitsplan geändert"):
            self.request("editStep",**dict(details,minutes=99))
        after=self.request("view")
        self.assertEqual(after["steps"],[first,dict(middle,minutes=33,item=tool),last])
        with self.assertRaises(ValueError):
            self.request("moveStep",id=first["id"],direction=-1,version=after["stepVersion"])
        change=dict(id=middle["id"],direction=-1,version=after["stepVersion"])
        draft=self.request("moveStep",**change)
        await self.accept("finish",id=last["id"])
        with self.assertRaises(ValueError):
            await self.d.confirm(self.p,self.s,dict(token=draft["token"],code=self.code))
        with self.assertRaisesRegex(ValueError,"Arbeitsplan geändert"):
            self.request("moveStep",**change)
        change["version"]=self.request("view")["stepVersion"]
        await self.accept("moveStep",**change)
        await self.accept("step",name="Montieren",minutes=30)
        rows=helper.rows(self.p,"step")
        self.assertEqual([r["name"] for r in rows],["Bohren","Messen","Prüfen","Montieren"])
        self.assertEqual([r["expires"] for r in rows[:3]],[middle["expires"],first["expires"],last["expires"]])
        def weekend(d,p,stamp,slots):
            slots.append((stamp,stamp+36000))
            return "Kalender"
        with patch("app.assistance.planning.workshop.weekend",side_effect=weekend):
            plan=helper.weekend(self.p,[])
        self.assertLess(plan.index("Bohren (33 Min.)"),plan.index("Messen (11 Min.)"))
        self.assertNotIn("Prüfen (23 Min.)",plan)
        self.cap(1)
        with self.assertRaises(ValueError):
            self.request("moveStep",**dict(change,version=self.request("view")["stepVersion"]))

    async def test_step_capacity_is_checked_before_preview_and_again_when_confirmed(self):
        helper=self.d.assistance
        args=dict(name="Prüfen",minutes=12)
        limit=self.request("view")["stepLimit"]
        self.assertEqual(limit,32)
        for i in range(limit-1):
            await self.accept("step",name=f"Arbeit {i}",minutes=10)
        preview=self.request("step",**args)
        payload=self.s["deskPending"][4]
        last=await self.accept("step",**args)
        await self.accept("finish",id=last["id"])
        with self.assertRaisesRegex(ValueError,"Arbeitsplan voll"):
            self.request("step",**args)
        with self.assertRaisesRegex(ValueError,"Arbeitsplan voll"):
            helper.commit(self.p,self.s,payload,dict(code=self.code))
        self.assertEqual(len(self.request("view")["steps"]),limit)
        await self.accept("delete",id=last["id"])
        self.assertIn("preview",self.request("step",**args))

    async def test_step_expiry_warning_and_status_changes_keep_original_deadline(self):
        from app.assistance import DAY,local_date
        import time
        args=dict(name="Prüfen",minutes=12)
        preview=self.request("step",**args)
        self.assertIn("365 Tage bis",preview["preview"])
        self.assertIn("offener Schritt",preview["preview"])
        step=await self.accept("step",**args)
        original=self.request("view")["steps"][0]
        self.assertEqual(original["expires"]-original["stamp"],365*DAY)
        self.assertEqual(original["expiryDate"],local_date(original["expires"]))
        self.assertFalse(original["expiring"])
        with patch("app.assistance.time") as clock:
            clock.monotonic.side_effect=time.monotonic
            clock.time.return_value=original["expires"]-DAY
            for done in (True,False):
                await self.accept("finish",id=step["id"])
                current=self.request("view")["steps"][0]
                self.assertEqual(current["done"],done)
                self.assertTrue(current["expiring"])
                self.assertEqual(current["expires"],original["expires"])
            clock.time.return_value=original["expires"]
            self.assertFalse(self.request("view")["steps"])
            with self.assertRaises(ValueError):
                self.request("finish",id=step["id"])

    async def test_weekend_capacity_tools_and_gaps(self):
        await self.setup_voice(["calendar","inventory","partner","context"])
        await self.project()
        tool=await self.create(name="Drehbank",code="DREH",kind="asset",amount=0,minimum=0)
        await self.accept("step",name="Achsen anpassen",minutes=125,item=tool)
        result=await self.chat("Kann ich am kommenden Wochenende mein Projekt fertigstellen?")
        for key in ("125 Min","Drehbank","Kalender","2 Stück M3-Schrauben"):
            self.assertIn(key,result)
        self.assertFalse(self.up.requests)

    async def test_catalogue_uses_current_rights_and_actual_service_status(self):
        await self.setup_voice(["context","research","calendar"])
        self.front.research_enabled=True
        self.front.cache[1]["search"]=False
        result=await self.say(1,"Prüfe meine Werkzeuge")
        self.assertIn("Suchdienst",result)
        self.assertIn("Kalender",result)
        self.assertNotIn("Inventar",result)
        self.assertFalse(self.up.requests)

    async def test_private_knowledge_is_explicit_and_versioned(self):
        await self.setup_voice(["context","inventory","partner","files"])
        await self.accept("link",subject="BME280",relation="passt zu",target="Raumterminal",days=14)
        answer=await self.say(1,"Was weißt du im Projekt über BME280?")
        self.assertIn("Raumterminal",answer)
        self.assertNotIn("Raumterminal",str(self.up.requests))
        self.cap(0)
        with self.assertRaises(ValueError):
            self.request("view")

    async def test_document_dimensions_are_independent_and_not_inferred_from_ranges(self):
        self.d.shelf.enable(self.p)
        for i,width in enumerate(("9,0 mm","12 mm","0,9 cm","8 bis 11 mm","9 mm oder 11 mm","9 V")):
            self.d.shelf.add(self.p,f"Probe{i}.txt","local",f"hash-{i}",[
                ("1",f"Breite {width}\nHöhe 12 mm\nLänge 35 mm")])
        docs=[r["id"] for r in self.draft("view")["documents"]]
        await self.create()
        await self.apply("catalog",**self.meta(properties={"Breite":"9 mm","Höhe":"9 mm","Länge":"35 mm"},documents=docs))
        for i,doc in enumerate(docs):
            result=self.request("inspect",item=1,document=doc)
            self.assertTrue(result["conflict"])
            note=result["note"]
            if i==0:
                self.assertIn("Übereinstimmung mit dem Artikelstamm bei Breite, Länge",note)
                self.assertIn("Abweichung zum Artikelstamm bei Höhe",note)
            elif i==1:
                self.assertIn("Abweichung zum Artikelstamm bei Breite, Höhe",note)
                self.assertIn("Übereinstimmung mit dem Artikelstamm bei Länge",note)
            else:
                self.assertIn("Ungeprüft · Breite",note)
        from app.speakers import evidence
        note,conflict=evidence.compare([dict(excerpt="Breite 9 mm")],{"Höhe":"9 mm"})
        self.assertIn("Ungeprüft · Breite, Höhe",note)
        self.assertFalse(conflict)

    async def test_contradiction_revision_and_source_notification(self):
        self.d.automation=True
        self.d.shelf.enable(self.p)
        self.d.shelf.add(self.p,"Sensor.txt","local","hash-1",[("1","Betriebsspannung 5 V")])
        doc=self.draft("view")["documents"][0]["id"]
        await self.create()
        await self.apply("catalog",**self.meta(properties={"Betriebsspannung":"3.3 V"},documents=[doc]))
        analysis=self.request("inspect",item=1,document=doc)
        self.assertTrue(analysis["conflict"])
        self.assertIn("5",str(analysis["values"]))
        await self.accept("watch",document=doc)
        await self.accept("link",subject="BME280",relation="passt zu",target="Terminal",document=doc)
        self.assertTrue(self.d.assistance.read(self.p,"BME280",files=True))
        self.assertFalse(self.d.assistance.read(self.p,"BME280"))
        self.d.shelf.add(self.p,"Sensor.txt","local","hash-2",[("1","Betriebsspannung 3 V")])
        self.assertFalse(self.d.assistance.read(self.p,"BME280",files=True))
        self.assertTrue(self.request("view")["links"][0]["stale"])
        with self.assertRaises((ValueError,KeyError)):
            self.request("inspect",item=1,document=doc)
        with patch.object(self.d.schedule,"notify") as notify:
            for i in range(2):
                self.d.assistance.checked=0
                self.d.assistance.tick()
            notify.assert_called_once()

    async def test_deletion_names_the_exact_step_link_and_active_rule(self):
        import json
        from app import reading_rules
        self.front.mind.learn=True
        tool=await self.create(name="Drehbank",code="DREH",kind="asset",amount=0,minimum=0)
        for minutes in (10,30):
            step=await self.accept("step",name="Fertigen",minutes=minutes,item=tool)
            preview=self.request("delete",id=step["id"])["preview"]
            self.assertIn(f"#{step['id']} · Fertigen · {minutes} Min. · Drehbank (DREH)",preview)
        link=await self.accept("link",subject="Halter",relation="passt zu",target="Probe")
        self.assertIn("Halter · passt zu · Probe",self.request("delete",id=link["id"])["preview"])
        ids=[]
        for target in ("calendar","tasks"):
            rule=dict(phrase="wie läuft mein vormittag",target=target)
            with patch("app.knowledge.local_call",return_value=json.dumps(reading_rules.trial(rule))):
                result=await self.d.assistance.trial(self.p,self.s,dict(value=rule))
            ids.append((await self.accept("skill",trial=result["trial"]))["id"])
        for ident,target,state in zip(ids,("Termine heute","Offene Aufgaben"),("inaktiv","aktiv.")):
            text=self.request("delete",id=ident)["preview"]
            self.assertIn(f"Version {ident}",text)
            self.assertIn(target+" · "+state,text)
        await self.accept("delete",id=ids[1])
        self.assertFalse(self.d.assistance.active(self.p))
        self.assertEqual([r["id"] for r in self.request("view")["skills"]],ids[:1])

    async def test_rule_preview_checks_the_same_phrase_and_active_version(self):
        import json
        from app import reading_rules
        self.front.mind.learn=True
        helper=self.d.assistance
        async def sample(text,target):
            args=dict(phrase=text,target=target)
            with patch("app.knowledge.local_call",return_value=json.dumps(reading_rules.trial(args))):
                result=await helper.trial(self.p,self.s,dict(value=args))
            return dict(trial=result["trial"])
        phrase="wie läuft mein vormittag"
        await self.accept("step",name="Ablauf",minutes=10)
        args=await sample(phrase,"calendar")
        self.assertIn("Neue Leseregel",self.request("skill",**args)["preview"])
        first=await self.accept("skill",**args)
        other=await sample("was fehlt heute noch","tasks")
        self.assertNotIn("Ersetzt",self.request("skill",**other)["preview"])
        args=await sample(phrase,"tasks")
        text=self.request("skill",**args)["preview"]
        self.assertIn(f"Ersetzt aktive Version {first['id']}",text)
        self.assertIn("Termine heute → Offene Aufgaben",text)
        helper.armed.clear()
        with self.assertRaisesRegex(ValueError,"geändert"):
            self.request("skill",**args)
        again=await sample(phrase,"calendar")
        self.assertIn("Erneute Aktivierung",self.request("skill",**again)["preview"])
        self.assertFalse(helper.active(self.p))

    async def test_rule_expiry_is_displayed_per_version_without_automatic_reactivation(self):
        import json
        from app import reading_rules
        from app.assistance import DAY,local_date
        self.front.mind.learn=True
        helper=self.d.assistance
        args=dict(phrase="wie läuft mein vormittag",target="calendar")
        for day in (0,10):
            now=1800000000+day*DAY
            with patch("app.assistance.time") as clock, patch("app.knowledge.local_call",return_value=json.dumps(reading_rules.trial(args))):
                clock.time.return_value=now
                import time
                clock.monotonic.side_effect=time.monotonic
                sample=await helper.trial(self.p,self.s,dict(value=args))
                preview=self.request("skill",trial=sample["trial"])
                self.assertIn("90 Tage bis "+local_date(now+90*DAY),preview["preview"])
                await self.d.confirm(self.p,self.s,dict(token=preview["token"],code=self.code))
        with patch("app.assistance.time") as clock:
            clock.time.return_value=1800000000+89*DAY
            clock.monotonic.side_effect=time.monotonic
            rows=self.request("view")["skills"]
            self.assertEqual([(r["active"],r["expiring"]) for r in rows],[(False,True),(True,False)])
            for row in rows:
                self.assertEqual(row["expires"]-row["stamp"],90*DAY)
                self.assertEqual(row["expiryDate"],local_date(row["expires"]))
            helper.armed.clear()
            clock.time.return_value=1800000000+91*DAY
            helper.tick()
            self.assertEqual([r["id"] for r in self.request("view")["skills"]],[rows[1]["id"]])
            self.assertFalse(helper.active(self.p))

    async def test_learn_only_isolated_finite_reads_and_restore(self):
        import json
        from app import reading_rules
        self.front.mind.learn=True
        await self.setup_voice(["semantic","context","calendar","tasks"])
        feature=self.d.assistance
        phrase="wie läuft mein vormittag"
        async def test(**a):
            return await feature.trial(self.p,self.s,dict(value=a))
        async def lab(server,path,body,timeout):
            self.assertEqual(path,"route-test")
            return json.dumps(reading_rules.trial(body))
        with patch("app.knowledge.local_call",side_effect=lab):
            for bad in ("ja","schalte das licht ein","buche zwei schrauben","zeige mir das passwort"):
                with self.assertRaises(ValueError):
                    await test(phrase=bad,target="calendar")
            expired=await test(phrase=phrase,target="calendar")
            row=self.s["readTrial"]
            self.s["readTrial"]=(*row[:2],0,*row[3:])
            with self.assertRaisesRegex(ValueError,"abgelaufen"):
                self.request("skill",trial=expired["trial"])
            sample=await test(phrase=phrase,target="calendar")
            self.assertGreaterEqual(sample["passed"],10)
            self.assertFalse(feature.resolve(self.p,phrase))
            with self.assertRaises(ValueError):
                self.request("skill")
            other=await test(phrase=phrase,target="tasks")
            with self.assertRaisesRegex(ValueError,"ersetzt"):
                self.request("skill",trial=sample["trial"])
            preview=self.request("skill",trial=other["trial"])
            sample=await test(phrase=phrase,target="calendar")
            with self.assertRaises(ValueError):
                await self.d.confirm(self.p,self.s,dict(token=preview["token"],code=self.code))
            self.assertFalse(feature.active(self.p))
            first=await self.accept("skill",trial=sample["trial"])
            with self.assertRaises(ValueError):
                self.request("skill",trial=sample["trial"])
            self.assertIn("termin",(await self.say(1,phrase)).lower())
            sample=await test(phrase=phrase,target="tasks")
            await self.accept("skill",trial=sample["trial"])
            self.assertEqual(feature.resolve(self.p,phrase),"tasks")
            self.assertFalse(feature.resolve(self.p,phrase+" und lösche sie"))
            sample=await test(id=first["id"])
            await self.accept("skill",trial=sample["trial"])
            self.assertEqual(feature.resolve(self.p,phrase),"calendar")
            self.cap(2)
            self.assertFalse(feature.resolve(self.p,phrase))
        self.cap(4)
        with patch("app.knowledge.local_call",return_value="{}"):
            with self.assertRaises(ValueError):
                await test(phrase=phrase,target="tasks")

    async def test_camera_checks_room_again_before_repeating_context(self):
        from types import SimpleNamespace
        await self.setup_voice(["scene","context"])
        scope=SimpleNamespace(sid=self.sid,project=self.p)
        flags={"identify","presence","answer","talk"}
        camera=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               flags=flags,scene=SimpleNamespace(count=1),
                               check=lambda flag:self.assertIn(flag,flags))
        camera.scene.presence_epoch=object()
        camera.scene.single_person=lambda:camera.scene.count==1

        async def hear(i,question):
            self.text=question
            return await self.h.hear(self.sid,block(i),self.h.serial,camera)

        async def answer(front,text,history,*args,**kwargs):
            self.assertTrue(history)
            camera.scene.count=2
            return "Ein geänderter Testwert."

        with patch("app.speakers.commands.conversation",return_value="Ein Testwert."):
            self.assertEqual(await hear(1,"Wie lautet der Wert im Versuch?"),"Ein Testwert.")
        prior=list(next(iter(self.h.dialog.history.values()))[1])
        self.h.delivery.clear()
        with patch("app.speakers.commands.conversation",answer):
            with self.assertRaises(ValueError):
                await hear(2,"Korrektur, der Versuch dauert nur fünf Minuten. Was ergibt sich?")
        self.assertEqual(camera.scene.count,2)
        self.assertFalse(self.h.delivery)
        self.assertEqual(list(next(iter(self.h.dialog.history.values()))[1]),prior)

    async def test_verified_camera_quantity_and_strict_manual_announcement(self):
        from types import SimpleNamespace
        from app.cameras.hub import Stream
        camera=SimpleNamespace(check=lambda flag:self.assertIn(flag,{"talk","answer","identify"}),
                               ptt=0,tts=None,next_say=0,voice=AsyncMock(return_value=b"wav"),notice=AsyncMock())
        quantity="Du brauchst 50 Gramm Reis pro Portion."
        with self.assertRaises(ValueError):
            await Stream.say(camera,quantity)
        with patch("app.cameras.speech.playback",AsyncMock()) as play:
            await Stream.say(camera,quantity,reply=True)
            await camera.tts
            play.assert_awaited_once()

    async def test_verified_camera_rejects_compact_code(self):
        from types import SimpleNamespace
        from app.cameras.hub import Stream
        camera=SimpleNamespace(check=lambda flag:self.assertIn(flag,{"talk","answer","identify"}),
                               ptt=0,tts=None,next_say=0,voice=AsyncMock(return_value=b"wav"),notice=AsyncMock())
        with patch("app.cameras.speech.playback",AsyncMock()):
            with self.assertRaises(ValueError):
                await Stream.say(camera,"Du brauchst 50 Gramm Reis. PIN1234",reply=True)
                if camera.tts:
                    await camera.tts
        camera.voice.assert_not_awaited()

    async def test_camera_correction_stops_during_synthesis_and_playback(self):
        from types import SimpleNamespace
        from app.cameras import speech
        await self.setup_voice(["scene","context"])
        flags={"identify","presence","answer","talk"}
        scope=SimpleNamespace(sid=self.sid,project=self.p)
        camera=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               scene=SimpleNamespace(count=1),flags=flags,hub=self.front.rooms,
                               check=lambda flag=None:self.assertTrue(flag is None or flag in flags))
        camera.scene.presence_epoch=object()
        camera.scene.single_person=lambda:camera.scene.count==1
        output={}
        with patch("app.speakers.commands.conversation",return_value="Ein Testwert."):
            self.text="Wie lautet der Wert im Versuch?"
            await self.h.hear(self.sid,block(1),self.h.serial,camera,camera_reply=output)
            self.assertFalse(output)
            self.text="Korrektur, die Dauer beträgt fünf Minuten. Was ergibt sich?"
            result=await self.h.hear(self.sid,block(2),self.h.serial,camera,camera_reply=output)
        self.assertEqual(result,"Ein Testwert.")
        self.assertEqual(set(output),{"guard"})
        output["guard"]()
        camera.scene.count=2
        camera.backend=AsyncMock()
        with patch("app.cameras.speech.pcm",return_value=b"x"*(speech.PCM*3)):
            with self.assertRaises(ValueError):
                await speech.playback(camera,b"wav",reply=True,**output)
            camera.backend.send_bytes.assert_not_awaited()
            camera.scene.count=1
            async def joined(data):
                camera.scene.count=2
            camera.backend.send_bytes.side_effect=joined
            with self.assertRaises(ValueError):
                await speech.playback(camera,b"wav",reply=True,**output)
            camera.backend.send_bytes.assert_awaited_once()
        camera.scene.count=0
        with self.assertRaises(ValueError):
            output["guard"]()
        camera.scene.count=1
        original=camera.scene.presence_epoch
        camera.scene.presence_epoch=object()
        with self.assertRaises(ValueError):
            output["guard"]()
        camera.scene.presence_epoch=original
        self.cap(2)
        with self.assertRaises(ValueError):
            output["guard"]()

    async def audio_station(self):
        from types import SimpleNamespace
        await self.setup_voice(["scene","context"])
        flags={"identify","presence","answer","talk"}
        scope=SimpleNamespace(sid=self.sid,project=self.p)
        camera=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               scene=SimpleNamespace(count=1,presence_epoch=object()),flags=flags,
                               hub=self.front.rooms,socket=None,ptt=0,tts=None,next_say=0,
                               backend=AsyncMock(),voice=AsyncMock(return_value=b"wav"),notice=AsyncMock(),
                               check=lambda flag=None:self.assertTrue(flag is None or flag in flags))
        camera.scene.single_person=lambda:camera.scene.count==1

        return camera

    async def test_station_context_contains_only_the_spoken_sentence(self):
        from app.cameras import speech
        from app.cameras.hub import Stream
        camera=await self.audio_station()
        self.text="Wie lautet die Farbe im Versuch?"
        output={}
        async def shorter(*args,ctx,**kwargs):
            ctx.display=("Rot.", "Rot. " + "Eine weitere Erklärung zum Beispiel " * 12)
            return "Rot."
        with patch("app.speakers.commands.conversation",shorter):
            result=await self.h.hear(self.sid,block(1),self.h.serial,camera,camera_reply=output)
        self.assertEqual(result,"Rot.")
        with patch("app.cameras.speech.pcm",return_value=b"x"*speech.PCM):
            await Stream.say(camera,result,reply=True,**output)
            await camera.tts
        camera.voice.assert_awaited_once_with("tts",b"Rot.")
        camera.backend.send_bytes.assert_awaited_once()
        self.assertEqual(list(next(iter(self.h.dialog.history.values()))[1]),[(self.text,"Rot.")])

    async def station_removal(self, count, *, correction=False, undo=False):
        from app.cameras import speech
        from app.cameras.hub import Stream
        camera=await self.audio_station()
        earlier=[("Welche Farbe hat die Schachtel?", "Rot."), ("Welche Farbe hat der Deckel?", "Blau.")][:count]

        async def submit(i, question, answer):
            self.text=question
            output={}
            with patch("app.speakers.commands.conversation",return_value=answer):
                response=await self.h.hear(self.sid,block(i),self.h.serial,camera,camera_reply=output)
            self.assertEqual(response,answer)
            await Stream.say(camera,response,reply=True,**output)
            await camera.tts

        async def remove(*args):
            self.text="Vergiss die letzte Antwort" if undo else "Gespräch beenden"
            result=await self.h.hear(self.sid,block(6),self.h.serial,camera if undo else None)
            self.assertIn("entfernt" if undo else "beendet",result)
            return b"wav"

        with (patch.object(self.h.optimizer,"feedback") as feedback,
              patch("app.cameras.speech.pcm",return_value=b"x"*speech.PCM*3)):
            for i,(question,answer) in enumerate(earlier,1):
                await submit(i,question,answer)
                self.h.sound.until=0
                self.h.sound.stop()
            self.assertEqual(feedback.call_count,count)
            camera.backend.send_bytes.reset_mock()
            camera.voice.side_effect=remove
            query="Korrektur, ich meinte den Boden." if correction else "Welche Farbe hat der Rand?"
            await submit(4,query,"Grün.")
            camera.backend.send_bytes.assert_not_awaited()
            self.assertFalse(self.h.dialog.token("cam/diele"))
            self.assertEqual(feedback.call_count,count)
            self.assertEqual([pair for _,turns in self.h.dialog.history.values() for pair in turns],
                             earlier[:-1] if undo else [])
            camera.voice.side_effect=None
            await submit(7,"Welche Farbe hat das Band?","Gelb.")
            self.assertEqual(camera.backend.send_bytes.await_count,3)
            self.assertEqual(feedback.call_count,count+1)

    async def test_clear_before_first_station_playback(self):
        await self.station_removal(0)

    async def test_clear_before_station_followup(self):
        await self.station_removal(1)

    async def test_clear_before_station_correction(self):
        await self.station_removal(1,correction=True)

    async def test_undo_during_station_correction(self):
        await self.station_removal(2,correction=True,undo=True)

    async def test_undo_during_only_station_pair(self):
        await self.station_removal(1,correction=True,undo=True)

    async def station_expiry(self, during):
        from app.cameras import speech
        from app.cameras.hub import Stream
        camera=await self.audio_station()

        async def hear(i,question):
            self.text=question
            output={}
            with patch("app.speakers.commands.conversation",return_value="Ein Testwert."):
                answer=await self.h.hear(self.sid,block(i),self.h.serial,camera,camera_reply=output)
            return answer,output

        with (patch.object(self.h.optimizer,"feedback") as feedback,
              patch("app.cameras.speech.pcm",return_value=b"x"*speech.PCM*3)):
            answer,output=await hear(1,"Wie lautet der Wert im Versuch?")
            await Stream.say(camera,answer,reply=True,**output)
            await camera.tts
            feedback.assert_called_once()
            self.h.sound.until=0
            self.h.sound.stop()
            camera.backend.send_bytes.reset_mock()
            key=next(iter(self.h.dialog.history))
            answer,output=await hear(2,"Korrektur, die Dauer beträgt fünf Minuten. Was ergibt sich?")
            async def expire(*args):
                self.h.dialog.history[key]=(0,self.h.dialog.history[key][1])
                return b"wav"
            if during:
                camera.backend.send_bytes.side_effect=expire
            else:
                camera.voice.side_effect=expire
            await Stream.say(camera,answer,reply=True,**output)
            await camera.tts
            self.assertEqual(camera.backend.send_bytes.await_count,1 if during else 0)
            feedback.assert_called_once()
            self.assertFalse(self.h.dialog.token("cam/diele"))

    async def test_station_expiry_while_synthesizing(self):
        await self.station_expiry(False)

    async def test_station_expiry_during_playback(self):
        await self.station_expiry(True)

    async def test_station_only_commits_spoken_pairs_and_feedback_on_complete_delivery(self):
        from app.cameras import speech
        from app.cameras.hub import Stream
        from app.speakers.dialog import MissingReference
        camera=await self.audio_station()

        async def hear(i,question,answer):
            self.text=question
            output={}
            with patch("app.speakers.commands.conversation",return_value=answer):
                result=await self.h.hear(self.sid,block(i),self.h.serial,camera,camera_reply=output)
            self.assertEqual(result,answer)
            return output

        first="Wie lautet der Wert im Versuch?"
        second="Korrektur, die Dauer beträgt fünf Minuten. Was ergibt sich?"
        with (patch.object(self.h.optimizer,"feedback") as feedback,
              patch("app.cameras.speech.pcm",return_value=b"x"*speech.PCM)):
            output=await hear(1,first,"Ein Testwert.")
            self.assertFalse(self.h.dialog.history)
            feedback.assert_not_called()
            self.assertIn("receipt",output)
            await Stream.say(camera,"Ein Testwert.",reply=True,**output)
            await camera.tts
            feedback.assert_called_once()
            camera.backend.send_bytes.assert_awaited_once()
            prior=list(next(iter(self.h.dialog.history.values()))[1])
            self.assertEqual(prior,[(first,"Ein Testwert.")])
            self.h.sound.until=0
            self.h.sound.stop()
            output=await hear(2,second,"Ein neuer Wert.")
            self.assertEqual(set(output),{"guard","receipt"})
            self.assertEqual(list(next(iter(self.h.dialog.history.values()))[1]),prior)
            async def joined(*args):
                camera.scene.count=2
                return b"wav"
            camera.voice.side_effect=joined
            await Stream.say(camera,"Ein neuer Wert.",reply=True,**output)
            await camera.tts
            camera.backend.send_bytes.assert_awaited_once()
            self.assertFalse(self.h.dialog.token("cam/diele"))
            camera.scene.count=1
            with self.assertRaises(MissingReference):
                await hear(3,"Bitte Korrektur, es sind sechs Minuten.","Ein falscher Bezug.")
            feedback.assert_called_once()
            self.assertEqual(list(next(iter(self.h.dialog.history.values()))[1]),prior)

    async def test_camera_without_room_permission_cannot_use_protected_history(self):
        from types import SimpleNamespace
        await self.setup_voice(["context"])
        flags={"identify","presence","answer","talk"}
        scope=SimpleNamespace(sid=self.sid,project=self.p)
        camera=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               scene=SimpleNamespace(count=2,presence_epoch=object()),flags=flags,
                               check=lambda flag:self.assertIn(flag,flags))
        with patch("app.speakers.commands.conversation",return_value="Ein Testwert.") as model:
            self.text="Wie lautet der Wert im Versuch?"
            await self.h.hear(self.sid,block(1),self.h.serial,camera)
            self.text="Korrektur, die Dauer beträgt fünf Minuten. Was ergibt sich?"
            with self.assertRaises(ValueError):
                await self.h.hear(self.sid,block(2),self.h.serial,camera)
            self.text="Eine ganz andere Frage zum Versuch."
            await self.h.hear(self.sid,block(3),self.h.serial,camera)
        self.assertEqual(model.await_count,2)
        self.assertFalse(any(call.args[2] for call in model.await_args_list))

    async def test_unsettled_room_does_not_read_calendar_aloud(self):
        from types import SimpleNamespace
        await self.setup_voice(["scene","calendar","context","handoff"])
        ident=next(self.h.vault.profiles(self.p)).ident
        self.assertEqual((await self.control("inbox",id=ident)).status,200)
        scope=SimpleNamespace(sid=self.sid,project=self.p)
        flags={"identify","presence","answer","talk"}
        camera=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               flags=flags,scene=SimpleNamespace(count=None),
                               check=lambda flag:self.assertIn(flag,flags))
        with patch("app.speakers.dialog.local_read",return_value="Versuchsprobe"):
            self.text="Welche Termine habe ich heute?"
            spoken=await self.h.hear(self.sid,block(1),self.h.serial,camera)
            self.assertIn("90 Sekunden",spoken)
            self.assertNotIn("Versuchsprobe",spoken)
            answer=await self.control("collect",id=ident)
            self.assertEqual((await answer.json())["text"],"Versuchsprobe")
            self.assertFalse(self.h.dialog.history)
            camera.scene.count=1
            self.text="Welche Termine habe ich morgen?"
            self.assertEqual(await self.h.hear(self.sid,block(2),self.h.serial,camera),"Versuchsprobe")

    async def test_camera_keeps_resolved_calendar_reads_private_when_someone_joins(self):
        import json
        from types import SimpleNamespace
        from app import reading_rules

        self.front.mind.learn=True
        await self.setup_voice(["scene","calendar","semantic","context","handoff"])
        ident=next(self.h.vault.profiles(self.p)).ident
        self.assertEqual((await self.control("inbox",id=ident)).status,200)
        rule=dict(phrase="wie läuft mein vormittag",target="calendar")
        with patch("app.knowledge.local_call",return_value=json.dumps(reading_rules.trial(rule))):
            sample=await self.d.assistance.trial(self.p,self.s,dict(value=rule))
            await self.accept("skill",trial=sample["trial"])

        scope=SimpleNamespace(sid=self.sid,project=self.p)
        flags={"identify","presence","answer","talk"}
        camera=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               flags=flags,scene=SimpleNamespace(count=1),
                               check=lambda flag:self.assertIn(flag,flags))
        async def hear(i,text,follow=""):
            self.text=text
            return await self.h.hear(self.sid,block(i),self.h.serial,camera,follow=follow)

        def calendar(desk,project,intent,now=None):
            self.assertEqual((project,intent.name),(self.p,"calendar"))
            return "Probetermin "+intent.arg

        with patch("app.speakers.dialog.local_read",side_effect=calendar):
            self.assertEqual(await hear(1,"Bitte "+rule["phrase"]),"Probetermin heute")
            token=self.h.dialog.token("cam/diele")
            self.assertTrue(token)
            camera.scene.count=2
            for i,text,follow,day in ((2,"Morgen?",token,"morgen"),(3,rule["phrase"],"","heute")):
                with self.subTest(text=text):
                    spoken=await hear(i,text,follow)
                    self.assertNotIn("Probetermin",spoken)
                    self.assertIn("90 Sekunden",spoken)
                    answer=await self.control("collect",id=ident)
                    self.assertEqual((await answer.json())["text"],"Probetermin "+day)
                    self.assertFalse(self.h.dialog.token("cam/diele"))
                    self.assertFalse(self.h.dialog.references or self.h.dialog.history)
            camera.scene.count=1
            async def classify(ctx,text):
                camera.scene.count=2
                return "calendar",("heute","")
            with patch("app.speakers.semantic.classify",classify):
                with self.assertRaises(ValueError):
                    await hear(4,"Was steht für mich an")
            # A change in room privacy during AI selection must not trigger even an inbox read.
            self.assertFalse(self.h.dialog.targets)
            self.assertFalse(any(value for _,value in self.h.inbox.rows.values()))
            for i,source in enumerate(("project_fact","local_document"),5):
                with patch("app.speakers.recovery."+source,return_value="Privater Auszug") as lookup:
                    with self.assertRaises(ValueError):
                        await hear(i,"Was ist ein Testmodul "+str(i))
                    lookup.assert_called_once()
        self.assertFalse(self.up.requests)

    async def test_private_read_once_no_public_context_or_write(self):
        await self.setup_voice(["handoff","context","tasks","inventory","booking"])
        ident=next(self.h.vault.profiles(self.p)).ident
        self.assertEqual((await self.control("inbox",id=ident,code="invalid")).status,403)
        self.assertEqual((await self.control("inbox",id=ident)).status,200)
        result=await self.say(1,"Antworte privat meine offenen Aufgaben",device=True)
        self.assertIn("90 Sekunden",result)
        self.assertNotIn("Aufgabe",result)
        self.assertFalse(self.h.dialog.references)
        self.assertFalse(self.h.dialog.history)
        answer=await self.control("collect",id=ident)
        self.assertIn("Aufgabe",(await answer.json())["text"])
        self.assertEqual((await self.control("collect",id=ident)).status,403)
        await self.say(2,"Antworte privat buche zwei M3X aus")
        self.assertFalse(self.h.dialog.bookings)
        self.assertEqual(self.row()["stock"],8)

    async def test_benchmark_not_training_and_never_executes(self):
        from app.speakers.benchmark import PROMPTS
        self.register(rights=["context"])
        ident=next(self.h.vault.profiles(self.p)).ident
        self.bypass_signal()
        result=await (await self.control("benchmark",id=ident,consent=True)).json()
        with patch.object(commands,"dispatch",side_effect=AssertionError("no actions")):
            for i,phrase in enumerate(PROMPTS):
                self.assertEqual(result["phrase"],phrase)
                headers={**self.origin,"X-B1-Challenge":result["token"]}
                result=await (await self.client.post("/api/speaker-sample",headers=headers,data=block(i+1))).json()
                if i==2:
                    self.assertEqual((await self.control("save",token=result["token"])).status,403)
        self.assertEqual(result["passed"],len(PROMPTS))
        self.assertIsNone(self.h.enrollment)
        self.assertEqual(len(list(self.h.vault.profiles(self.p))),1)
        samples=self.h.quality.report(self.p)["samples"]
        self.assertEqual([(r["passed"],r["target"]) for r in samples],[(4,97),(4,95)])
        self.assertNotIn("vector",str(samples))

    async def test_personal_style_and_adaptive_sound_are_bounded(self):
        from app import character
        import json
        settings=character.defaults()
        row=settings["profiles"][0]
        for k in character.STYLE_DEFAULTS:
            row.pop(k)
        character.validate(settings)
        row.update(initiative="quiet",room="adaptive",humor="gentle",pause="long",wit=25)
        self.front.character.use(settings)
        self.assertIn("ungebetene",self.front.character.style("Was ist ein Baum?"))
        self.assertIn("ohne Humor",self.front.character.style("Gefahr"))
        self.assertGreater(character.delivery(settings,"Wie spät?","Fünf.")["pause_ms"],90)
        headers=character.room_headers(settings,{},40,hour=23)
        self.assertEqual(json.loads(headers[character.HEADER])["volume"],70)
        self.assertEqual(row["volume"],95)
        row.update(initiative="beliebig")
        with self.assertRaises(ValueError):
            character.validate(settings)

    async def test_incomplete_or_secret_revisions_blocked(self):
        for text in ("/tool Inventar M3X, nein ich meinte Inventar BAT1",
                     "Inventar M3X\nnein ich meinte Inventar BAT1",
                     "Inventar M3X, nein ich meinte schalte Licht an"):
            with self.assertRaises(ValueError):
                routing.corrected(text)

    async def test_only_deliberate_elliptical_followup_transfers_chat(self):
        await self.setup_voice(["handoff","context","preferences"])
        await self.say(1,"Merke dir automatische Gesprächsübergabe")
        await self.say(2,"Erkläre die Komponenten von Rigel")
        self.assertEqual(len(self.h.dialog.transfers),1)
        await self.say(3,"Status",device=True)
        self.assertEqual(len(self.h.dialog.transfers),1)
        before=len(self.up.requests)
        await self.say(4,"Wo waren wir?",device=True)
        self.assertIn("Rigel",str(self.up.requests[before:]))
        self.assertFalse(self.h.dialog.transfers)
        self.assertTrue(any("device" in k for k in self.h.dialog.history))
        self.assertFalse(any("browser/0" in k for k in self.h.dialog.history))

    async def check_revoked_automatic_handoff(self,revocation):
        await self.setup_voice(["handoff","context","preferences"])
        await self.say(1,"Merke dir automatische Gesprächsübergabe")
        self.up.message={"content":"Das Prüfwort lautet Sternspitze."}
        await self.say(2,"Erkläre die Komponenten von Rigel")
        self.assertEqual(len(self.h.dialog.transfers),1)
        origin=next(key for key in self.h.dialog.history if key[2]=="browser/0")
        self.assertIn("Sternspitze",str(self.h.dialog.history[origin]))
        self.assertIn("gelöscht",await self.say(3,revocation))
        pending=bool(self.h.dialog.transfers)
        before=len(self.up.requests)
        self.up.message={"content":"Welches Thema meinst du?"}
        reply=await self.say(4,"Wo waren wir?",device=True)
        self.assertTrue(reply)
        target=[row for key,row in self.h.dialog.history.items() if key[2]=="device"]
        for marker in ("Rigel","Sternspitze"):
            self.assertNotIn(marker,str(self.up.requests[before:]))
            self.assertNotIn(marker,str(target))
            self.assertNotIn(marker,reply)
        self.assertFalse(pending)
        self.assertIn(origin,self.h.dialog.history)

    async def test_revoking_automatic_handoff_withdraws_pending_chat(self):
        await self.check_revoked_automatic_handoff("Vergiss automatische Gesprächsübergabe")

    async def test_clearing_preferences_withdraws_pending_automatic_chat(self):
        await self.check_revoked_automatic_handoff("Vergiss alle meine Vorlieben")

    async def test_manual_handoff_is_independent_of_automatic_preference(self):
        await self.setup_voice(["handoff","context","preferences"])
        await self.say(1,"Merke dir automatische Gesprächsübergabe")
        await self.say(2,"Erkläre die Komponenten von Rigel")
        await self.say(3,"Gespräch mitnehmen")
        await self.say(4,"Vergiss automatische Gesprächsübergabe")
        self.assertIn("übernommen",await self.say(5,"Gespräch hier fortsetzen",device=True))
        self.assertFalse(self.h.dialog.transfers)

    async def test_project_fact_beats_model_and_network_and_revocation(self):
        await self.setup_voice(["partner","semantic","context","research","autoWeb"])
        await self.accept("link",subject="BME280",relation="passt zu",target="Temperaturmodul")
        with patch("app.webreports.report",side_effect=AssertionError("no egress")):
            answer=await self.say(1,"Was ist ein BME280?")
            self.assertIn("Temperaturmodul",answer)
            self.assertFalse(self.up.requests)
        self.assertFalse(self.h.dialog.history)
        with self.d.db:
            self.d.db.execute("UPDATE assistance SET expires=0")
        self.assertFalse(self.d.assistance.read(self.p,"BME280"))

    async def test_learning_records_only_fixed_categories(self):
        from types import SimpleNamespace
        self.front.mind.learn=True
        c=SimpleNamespace(project=self.p,ident="a",short=False,overlap=False,intent=commands.parse("Was ist ein Baum?"))
        helper=self.d.assistance
        for _ in range(2):
            helper.ranked(c,["tasks"])
            helper.feedback(c,True)
        suggestion,=helper.suggestions(self.p)
        self.assertEqual(suggestion["target"],"tasks")
        helper.check_rule(self.p,suggestion["phrase"],"tasks")
        self.assertNotIn("Baum",str(helper.scores))
        self.assertEqual(helper.ranked(c,["tasks","calendar"])[0],"calendar")
        c.ident="b"
        self.assertEqual(helper.ranked(c,["tasks","calendar"])[0],"tasks")
        self.cap(1)
        self.assertFalse(helper.suggestions(self.p))

    async def test_read_retry_only_connection_setup_and_recheck(self):
        import aiohttp
        from app.speakers import websearch
        self.front.research_enabled=True
        checks=0
        def stop():
            nonlocal checks
            checks+=1
            if checks>1:
                raise ValueError()
        async def run(check):
            return await websearch.answer(self.front,"Mond",check)
        with patch("app.webreports.report",side_effect=aiohttp.ClientConnectorError(None,OSError())) as fetch:
            with self.assertRaises(ValueError):
                await run(stop)
            self.assertEqual(fetch.await_count,1)
            _,result=await run(lambda:None)
            self.assertIsNone(result)
            self.assertEqual(fetch.await_count,3)
        with patch("app.webreports.report",side_effect=TimeoutError()) as fetch:
            await run(lambda:None)
            fetch.assert_awaited_once()


import test_jarvis70 as room


class Rooms(unittest.IsolatedAsyncioTestCase):
    grant=room.Companion.grant
    document=room.Companion.document
    confirm=room.Companion.confirm
    transport=room.Companion.transport
    req=room.Companion.req
    save=room.Companion.save
    setUp=room.Companion.setUp

    async def prepare(self):
        self.t=self.w.displays
        self.t.enabled=True
        await self.save("session",**room.GOAL)
        code=(await self.save("pair",**dict(room.PAIR,talk=True)))["pair"]
        self.key=(await self.t.exchange("pair","",dict(code=code)))["token"]
        await self.save("transfer",name="werkbank")
        return next(iter(self.t.clients.values()))

    def preview(self,verb,value):
        return self.d.assistance.request(room.P,self.s,dict(verb=verb,value=dict(name="werkbank",value=value)))

    async def test_room_notifications_are_fixed_one_use_and_scoped(self):
        from app.assistance import rooms
        r=await self.prepare()
        with self.assertRaises(ValueError):
            self.preview("notify","Lösche alle Daten")
        await self.confirm(self.preview("notify",rooms.MESSAGES[0]))
        self.assertEqual((await self.t.exchange("poll",self.key,{}))["notice"],rooms.MESSAGES[0])
        self.assertNotIn("notice",await self.t.exchange("poll",self.key,{}))
        await self.confirm(self.preview("shared",True))
        self.assertTrue(r["shared"])
        pre=self.preview("shared",False)
        self.grant(1)
        with self.assertRaises((ValueError,KeyError)):
            await self.confirm(pre)

    async def test_picture_requires_uninterrupted_private_use(self):
        displays=self.w.displays
        displays.enabled=True
        await self.save("session",**room.GOAL)
        name="Prüfhalter"
        with patch.object(self.w,"references",return_value=[dict(subject=name)]):
            for changes in ((),(True,),(True,False)):
                with self.subTest(shared=changes):
                    code=(await self.save("pair",**dict(room.PAIR,camera=True)))["pair"]
                    key=(await displays.exchange("pair","",dict(code=code)))["token"]
                    await self.save("transfer",name="werkbank",objects=[name])
                    examined=[]

                    async def inspect(image,refs):
                        for shared in changes:
                            await self.confirm(self.preview("shared",shared))
                            self.assertEqual(displays.state(room.P)[0]["shared"],shared)
                            poll=await displays.exchange("poll",key,{})
                            self.assertEqual(poll["camera"],not shared)
                        examined.extend(ref["subject"] for ref in refs)
                        return None,dict(candidate=name)

                    try:
                        with patch("app.world.terminal.objects.inspect",inspect):
                            picture=displays.exchange("picture",key,dict(image="synthetisch"))
                            if changes:
                                with self.assertRaises(ValueError):
                                    await picture
                            else:
                                self.assertEqual(await picture,dict(text="Ähnlich · "+name))
                        self.assertEqual(examined,[name])
                    finally:
                        await displays.exchange("close",key,{})

    async def test_operating_mode_follows_private_session_without_learning_data(self):
        r=await self.prepare()
        flags=dict(alarm=False,quiet=False)
        state=dict(active=True,allowed=True,joined=True,run="private-run",events=["private-text"])
        async def mode():
            result=await self.t.exchange("poll",self.key,{})
            self.assertNotIn("private-",str(result))
            return result["operatingMode"]
        with patch.object(self.d,"console_signals",return_value=flags), \
             patch.object(self.d.dialog_learning,"state",return_value=state) as learning:
            self.assertEqual(await mode(),"normal")
            learning.assert_not_called()
            self.s["dialogConsent"]="private-run"
            flags["quiet"]=True
            self.assertEqual(await mode(),"learning")
            state["active"]=False
            self.assertEqual(await mode(),"quiet")
            flags["quiet"]=False
            self.assertEqual(await mode(),"normal")
            state.update(active=True,joined=False)
            self.assertEqual(await mode(),"normal")
            state.update(joined=True,allowed=False)
            self.assertEqual(await mode(),"normal")
            state["allowed"]=True
            flags["alarm"]=True
            self.assertEqual(await mode(),"alarm")
            await self.confirm(self.preview("shared",True))
            self.assertEqual(await mode(),"normal")
            self.assertEqual(self.t.operating_mode(r,None),"normal")

    async def test_drawing_needs_pinned_revision_live_room_and_profile(self):
        from app.partner import twin
        from app.assistance import rooms
        import time
        from types import SimpleNamespace
        path="Achse.json"
        contents='{"parts":[{"shape":"box","size":[15,20,30]},' \
                 '{"shape":"cylinder","diameter":10,"height":3,"at":[0,0,30],"holes":[{"diameter":4}]}]}'
        self.document(path,contents)
        rows={}
        twin.from_cad(self.d,room.P,dict(path=path),rows)
        with self.db:
            twin.save(self.db,room.P,rows,"CAD",int(time.time()))
        r=await self.prepare()
        person=SimpleNamespace(level=3,rights=["context","world","handoff","files","partner"])
        with self.assertRaises(ValueError):
            rooms.drawing(self.w,r,person)
        await self.confirm(self.preview("projection",path))
        view=rooms.drawing(self.w,r,person)
        self.assertEqual(view["parts"][0]["size"],[15,20,30])
        self.assertEqual(view["parts"][1]["at"],[0,0,30])
        self.assertEqual(view["parts"][1]["holes"][0]["diameter"],4)
        self.assertNotIn(path,str(view))
        self.assertNotIn("targets",view)
        # At this clock value, (now + 30) - now rounds above the cap.
        with patch.object(rooms,"time",SimpleNamespace(monotonic=lambda:98.04)):
            self.assertEqual(rooms.drawing(self.w,r,person)["seconds"],30)
        self.assertEqual(view["seconds"],30)
        r["profile"]="compact"
        await self.confirm(self.preview("projection",path))
        compact=rooms.drawing(self.w,r,person)
        self.assertTrue(compact["compact"])
        self.assertEqual(len(compact["parts"]),1)
        self.assertEqual(set(compact["parts"][0]),{"name","size"})
        self.assertEqual(compact["parts"][0]["size"],[15,20,30])
        r["profile"]="full"
        await self.confirm(self.preview("projection",path))
        view=rooms.drawing(self.w,r,person)
        poll=await self.t.exchange("poll",self.key,{})
        self.assertNotIn("parts",poll)
        self.assertEqual(poll["projection"],view["display"])
        await self.save("transfer",name="werkbank")
        self.assertIsNone((await self.t.exchange("poll",self.key,{}))["projection"])
        with self.assertRaises(ValueError):
            rooms.drawing(self.w,r,person)
        await self.confirm(self.preview("projection",path))
        r["projection"]=(time.monotonic()+3,r["projection"][1])
        self.assertLessEqual(rooms.drawing(self.w,r,person)["seconds"],3)
        r["projection"]=(time.monotonic()-1,r["projection"][1])
        self.assertIsNone((await self.t.exchange("poll",self.key,{}))["projection"])
        with self.assertRaises(ValueError):
            rooms.drawing(self.w,r,person)
        await self.confirm(self.preview("projection",path))
        rooms.drawing(self.w,r,person)
        await self.confirm(self.preview("shared",True))
        self.assertIsNone((await self.t.exchange("poll",self.key,{}))["projection"])
        with self.assertRaises(ValueError):
            rooms.drawing(self.w,r,person)
        await self.confirm(self.preview("shared",False))
        await self.confirm(self.preview("projection",path))
        rooms.drawing(self.w,r,person)
        with self.assertRaises(ValueError):
            rooms.drawing(self.w,r,SimpleNamespace(level=4,rights=["world"]))
        self.document(path,contents.replace("15","25"))
        self.assertIsNone((await self.t.exchange("poll",self.key,{}))["projection"])
        with self.assertRaises(ValueError):
            rooms.drawing(self.w,r,person)


import test_jarvis80 as voice


class Short(Rig,unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.d=self.front.desk
        self.inv=self.d.inventory
        self.s=self.front.sessions[self.sid]

    talk=voice.Dialogue.talk
    token=voice.Dialogue.token
    draft=Ten.draft
    apply=Ten.apply
    create=Ten.create
    setup_voice=Ten.setup_voice
    row=Ten.row

    async def worker(self,op,body):
        if op=="speaker" and len(body)!=96000:
            raise voice.model.ShortSpeech()
        if op=="speaker-follow":
            return dict(model=voice.model.FOLLOW_MODEL,frames=16,vector=voice.base.vector(0).tolist())
        return await super().worker(op,body)

    async def test_short_choice_rechecks_stock_and_never_grants_write_access(self):
        self.number=0
        await self.setup_voice(["context","inventory","booking","calendar"])
        await self.create(name="M4-Schrauben",code="M4X",place="Box B")
        response=await self.talk("Haben wir noch Schrauben?")
        self.assertIn("Welchen Artikel",response)
        self.assertIn("Box B",await self.talk("Die zweite",follow=self.token(),short=True))
        before=self.row()["stock"]
        with self.assertRaises((ValueError,commands.UnclearFollowUp)):
            await self.talk("Buche zwei M3X aus",follow=self.token(),short=True)
        self.assertEqual(self.row()["stock"],before)
        self.assertFalse(self.h.dialog.bookings)

    async def test_continuous_proofs_and_calibration_expire_with_input(self):
        self.number=0
        await self.setup_voice(["context","calendar"])
        await self.talk("Welche Termine habe ich heute?")
        await self.talk("Welche Termine habe ich übermorgen?",follow=self.token())
        await self.talk("Morgen",short=True,follow=self.token())
        current=self.h.dialog.windows["browser/0"]
        self.assertEqual(len(current.recent),2)
        self.assertEqual(len(current.evidence),2)
        self.assertEqual(len(self.h.personal_levels.rows),1)
        self.h.bind_input(self.h.channel(self.sid),"b"*64)
        self.assertFalse(self.token())
        self.assertFalse(self.h.personal_levels.rows)
