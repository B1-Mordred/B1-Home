"""10.5 acceptance on isolated profiles, synthetic observations and loopback services."""
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace
import json
import time

import test_jarvis80 as voice
from test_jarvis85 import check_target_confirmation, confirmation_phrase
from test_location import HOME, weather
from app import authority
from app.places import assistant, feeds, outlook, queries
from app.service_health import Health
from app.speakers import preferences, recovery, routing, semantic, websearch

ZONE=ZoneInfo("Europe/Berlin")


class Language(unittest.TestCase):
    def test_everyday_weather_routes(self):
        for text,kind in (("Wie wird das Wetter morgen?","weather"),
                          ("Regnet es morgen?","weather"),
                          ("Brauche ich morgen einen Regenschirm?","umbrella"),
                          ("Kann ich die Wäsche heute draußen trocknen?","laundry"),
                          ("Wie wird das Wetter morgen früh?","forecast"),
                          ("Wann sollte ich heute lüften?","vent"),
                          ("Sollte ich morgen früher losfahren?","departure")):
            with self.subTest(question=text):
                self.assertEqual(queries.intent(text,HOME),kind)

    def test_fixed_spoken_preferences(self):
        for phrase in ("Merke dir einen Puffer von 15 Minuten","Merke dir fünfzehn Minuten Zeitpuffer"):
            self.assertEqual(preferences.parse(phrase),"save:einen puffer von 15 minuten")
        self.assertFalse(preferences.parse("Merke dir fünf Minuten"))
        self.assertFalse(preferences.parse("Merke dir einen Puffer von 123 Minuten"))

    def test_news_is_a_public_current_question_only_when_standalone(self):
        self.assertEqual(recovery.fresh("Gibt es etwas Neues zu FreeCAD?","Test"),"Nachrichten FreeCAD")
        for text in ("Gibt es etwas Neues zu Test?", "Gibt es etwas Neues zu meinem Konto?",
                     "Gibt es etwas Neues zu meiner Familie?", "Gibt es etwas Neues zu meinem Kalender?"):
            self.assertFalse(recovery.fresh(text,"Test"))


def report(now):
    tomorrow=(now+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    data=weather()
    data.update(at=int(now.timestamp()),days=[
        dict(day=now.date().isoformat(),rain=10,low=11,high=24,uv=4),
        dict(day=tomorrow.date().isoformat(),rain=80,low=8,high=20,uv=4)])
    data["hours"]=[dict(at=int(tomorrow.timestamp())+3600*i,temp=17,humidity=45,wind=14,
                        rain=80 if i in (6,7) else 5) for i in range(24)]
    return data


class Decisions(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,5,11,15,12,tzinfo=ZONE)
        self.day=self.now.date()+timedelta(days=1)
        self.data=report(self.now)

    def test_hours_and_gaps(self):
        def answer(kind,span=(6,10),inside=None):
            return outlook.forecast(kind,self.data,self.day,span,self.now,inside)
        self.assertIn("80 %",answer("umbrella"))
        self.assertIn("zu Hause",answer("umbrella",(14,16)))
        self.assertIn("08:00 bis 11:00",answer("laundry",None))
        self.assertIn("eindeutig",answer("vent"))
        self.assertIn("08:00",answer("vent",inside=(23,70)))
        self.assertIn("kein deutlich",answer("vent",inside=(20,30)))
        del self.data["hours"][6]
        self.assertIn("unvollständig",answer("umbrella"))
        self.data["days"][1]["low"]=40
        self.assertIn("widersprüchlich",answer("umbrella"))
        self.assertIn("widersprüchlich",queries.display("weather",self.data,self.now))

    def test_epoch_hours_at_both_dst_transitions_and_missing_values(self):
        for month,day,n in ((3,29,1),(10,25,3)):
            start=datetime(2026,month,day,1,tzinfo=ZONE)
            ts=int(start.timestamp())
            times=[ts+3600*i for i in range(n+1)]
            body=dict(timezone="Europe/Berlin",
                      current=dict(time=ts,temperature_2m=13,apparent_temperature=11,wind_speed_10m=2,
                                   relative_humidity_2m=45,precipitation=0,weather_code=1),
                      daily=dict(time=[ts],temperature_2m_min=[10],temperature_2m_max=[18],
                                 precipitation_probability_max=[65],uv_index_max=[1]),
                      hourly=dict(time=times,temperature_2m=[13]+[14]*n,relative_humidity_2m=[50]*(n+1),
                                  wind_speed_10m=[4]*(n+1),precipitation_probability=[None]+[65]*n))
            data=feeds.weather(body)
            self.assertEqual(len(data["hours"]),n)
            self.assertEqual(data["hours"][0],dict(at=ts,temp=13,humidity=50,wind=4,rain=65))
            answer=outlook.forecast("umbrella",data,start.date(),(1,3),start)
            self.assertIn("65 %",answer)
            body["daily"]["temperature_2m_min"]=[21]
            with self.assertRaises(ValueError):
                feeds.weather(body)

    def test_departure_is_only_a_local_estimate(self):
        due=int(self.now.replace(hour=17,minute=0).timestamp())
        events=[dict(due=due,place="Praxis, Ziel",title="Privater Termin")]
        cfg=dict(HOME,target="Ziel",feeds=["route","weather","traffic"])
        live=dict(route=dict(minutes=35),traffic=dict(items=["x"]))
        def decide():
            return assistant.journey(cfg,events,self.now.date(),self.now,live.get,15)
        self.assertIn("16:10",decide())
        self.assertIn("ohne Live-Verkehr",decide())
        self.assertNotIn("Praxis",decide())
        live["route"]["minutes"]=False
        self.assertIn("veraltet",decide())
        events.append(events[0])
        self.assertIn("gleichzeitig",decide())
        events[0]["place"]="Zielhausen"
        self.assertIn("nicht eindeutig",decide())

    def test_warning_priority_and_rain_preference(self):
        now=datetime(2026,5,12,5,tzinfo=ZONE)
        cfg=dict(HOME,alerts=["warning","frost"])
        live=dict(weather=self.data,warnings=dict(items=[dict(expires=now.timestamp()+60)]))
        self.assertEqual([x for x,_ in assistant.ranked(cfg,now,live.get,{"regenhinweise"})],[100,80])
        live["warnings"]["items"][0]["expires"]-=61
        self.assertFalse(assistant.ranked(cfg,now,live.get,set()))
        self.data["hours"][6]["temp"]=-1
        self.assertEqual(assistant.ranked(cfg,now,live.get,{"regenhinweise"})[0][0],85)

    def test_followups_scoped_to_site_and_version(self):
        ref=("site","home","v1","umbrella",self.day)
        self.assertEqual(outlook.follow("und am sonntag",ref,"home","v1"),"umbrella")
        self.assertEqual(outlook.follow("und wie sieht es am sonntag aus",ref,"home","v1"),"umbrella")
        self.assertEqual(outlook.window("und am abend",self.now,self.day),(self.day,(18,22)))
        self.assertEqual(outlook.window("und am sonntag",self.now)[0].weekday(),6)
        for word,slot,v in (("und morgen","term/a","v1"),("und morgen","home","v2"),
                           ("und morgen schalte ein","home","v1")):
            self.assertIsNone(outlook.follow(word,ref,slot,v))
        self.assertFalse(outlook.candidates("Wie ist das Wetter in Paris"))
        self.assertFalse(outlook.candidates("Soll ich lüften und schalte das Licht ein"))
        self.assertFalse(routing.plan("Wie wird das Wetter und starte den Sauger"))


class Connections(unittest.IsolatedAsyncioTestCase):
    async def test_only_bounded_local_probes_retry(self):
        health=Health()
        connector=Mock()
        front=SimpleNamespace(http=SimpleNamespace(connector=connector),remote=False,research_enabled=True,
                              desk=SimpleNamespace(policy=SimpleNamespace(stopped=False)),
                              probe=AsyncMock(side_effect=[False,False,False,False,True]))
        async def read():
            return await health.check(front,"voice","http://voice:8090/health",{})
        self.assertFalse(await read())
        connector.clear_dns_cache.assert_not_called()
        self.assertFalse(await read())
        self.assertEqual(health.state["voice"],"retry")
        self.assertFalse(await read())
        self.assertTrue(await read())
        self.assertEqual(health.state["voice"],"restored")
        connector.clear_dns_cache.assert_called_once_with("voice",8090)
        front.probe=AsyncMock(return_value=False)
        front.research_enabled=False
        self.assertFalse(await health.check(front,"search","http://research:8095/health",{}))
        front.probe.assert_not_called()
        front.desk.policy.stopped=True
        await read()
        await read()
        self.assertEqual(front.probe.await_count,2)
        connector.clear_dns_cache.assert_called_once()

    async def test_catalogue_recovered_on_second_probe(self):
        h=Health()
        f=SimpleNamespace(remote=False,desk=None,http=None,probe=AsyncMock(side_effect=[[],[],["local"]]))
        args=f,"router","http://router:8080/v1/models",{},True
        self.assertEqual(await h.check(*args),[])
        self.assertEqual(await h.check(*args),["local"])
        self.assertEqual(h.state,{"router":"restored"})


class Everyday(voice.base.Rig,unittest.IsolatedAsyncioTestCase):
    talk=voice.Dialogue.talk
    token=voice.Dialogue.token
    enable=voice.Dialogue.enable

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay=.001
        self.bypass_signal()
        self.index=self.number=0
        self.d=self.front.desk
        self.front.research_enabled=True
        self.sites=self.d.locations
        self.cfg=dict(HOME,mode="manual",alerts=[],feeds=["weather","route","traffic"],target="Ziel",road="A96")
        self.sites.store(self.p,"home",self.cfg)
        self.now=datetime.now(ZONE)
        self.cache("weather",report(self.now))
        self.cache("route",dict(minutes=25,km=18))

    def cache(self,k,data,age=0):
        self.d.db.execute("INSERT OR REPLACE INTO location_cache VALUES(?,?,?,?,?,?,?,?)",
                          (self.p,"home",k,int(time.time())-age,int(time.time())+600,0,"",json.dumps(data)))

    async def ask(self,text):
        r=await self.post("chat",prompt=text)
        body=await r.text()
        self.assertEqual(r.status,200,body[:180])
        return body

    async def test_voice_and_text_followups_and_no_model_call(self):
        await self.enable(["location","research","context"])
        for question,needle in (("Brauche ich morgen einen Regenschirm?","80 %"),
                                ("Und am Nachmittag?","5 %"),("Und heute?","10 %")):
            self.assertIn(needle,await self.talk(question,follow=self.token()))
            self.assertIn(needle,await self.ask(question))
        self.assertFalse(self.up.requests)

    async def test_combined_read_rechecks_before_disclosure(self):
        await self.enable(["location","research","context","calendar"])
        text="Welche Termine habe ich morgen und wie wird das Wetter morgen?"
        self.assertEqual([s.name for s in routing.plan(text)],["calendar","location"])
        for answer in (await self.talk(text),await self.ask(text)):
            self.assertIn("Termin",answer)
            self.assertIn("80 %",answer)
        with patch("app.speakers.dialog.local_read") as read:
            reply=await self.talk(text.replace("Termine habe ich morgen","Aufgaben habe ich noch"))
            self.assertIn("Leserechte",reply)
            read.assert_not_called()

    async def test_semantic_classification_can_only_select_existing_read(self):
        self.qualified_selection()
        await self.enable(["semantic","location","research","context","calendar"])
        text="Werde ich morgen nass?"
        with patch.object(semantic,"choose",AsyncMock(return_value="umbrella")) as choose:
            self.assertIn("80 %",await self.ask(text))
            self.assertIn("80 %",await self.talk(text))
            self.assertEqual(choose.await_count,2)
            self.assertEqual(tuple(choose.await_args.args[2]),("umbrella",))
        with patch.object(semantic,"choose",AsyncMock(return_value="calendar")) as choose:
            for send in (self.ask,self.talk):
                answer=await send("Wie voll ist mein Tag morgen?")
                phrase=confirmation_phrase(self,answer,"Kalender")
                self.assertIn("Kein Termin",await send(phrase))
            self.assertEqual(choose.await_count,2)
        with patch.object(semantic,"choose",AsyncMock(return_value="booking")):
            self.assertEqual(await self.sites.resolve(self.p,text),("home",None))
            self.assertIsNone(await semantic.typed(self.d,self.p,"Wie voll ist mein Tag morgen?"))

    async def test_typed_target_rejection_expiry_and_single_use(self):
        self.qualified_selection()
        session=self.front.sessions[self.sid]
        await check_target_confirmation(self,self.ask,lambda: session.get("targetChoice"))

    async def test_typed_target_cannot_be_confirmed_in_another_session(self):
        self.qualified_selection()
        with patch.object(semantic,"choose",return_value="tasks"),patch("app.speakers.dialog.local_read") as read:
            answer=await self.ask("Weißt du, was muss ich noch erledigen?")
            phrase=confirmation_phrase(self,answer,"Aufgaben")
            await self.login()
            await self.ask(phrase)
            read.assert_not_called()
            self.assertFalse(self.up.requests)

    async def test_plan_level_two_only_suggests_personal_reads(self):
        self.d.set_policy(self.p,4,{**dict.fromkeys(authority.TOOLS,4),"plan":2})
        self.qualified_selection()
        await self.enable(["semantic","calendar","context"])
        with patch.object(semantic,"choose",return_value="calendar") as choose, \
                patch("app.speakers.dialog.local_read") as read:
            for send in (self.ask,self.talk):
                reply=await send("Wie voll ist mein Tag morgen?")
                for expected in ("Vorschlag","Kalender","Stufe 3"):
                    self.assertIn(expected,reply)
                self.assertNotIn("Bestätige Ziel",reply)
            self.assertEqual(choose.await_count,2)
            self.assertTrue(all(call.kwargs["proposal"] for call in choose.await_args_list))
            read.assert_not_called()
        self.assertNotIn("targetChoice",self.front.sessions[self.sid])
        self.assertFalse(self.h.dialog.targets or self.up.requests)

    async def test_typed_location_selection_is_bound_to_the_actual_project(self):
        await self.enable(["location","research"])
        with patch("app.speakers.semantic.model_control.select",return_value=SimpleNamespace(name="fast")) as route:
            self.assertEqual(await self.sites.resolve(self.p,"Werde ich morgen nass?"),("home",None))
        route.assert_awaited_once_with(self.d,self.p,"selection",cap=4)
        self.assertFalse(self.up.requests)

    async def test_profile_change_while_classifying_and_stale_cache(self):
        async def revoke(*args, **kwargs):
            self.sites.store(self.p,"home",self.cfg)
            return "umbrella"
        with patch.object(semantic,"choose",revoke):
            with self.assertRaises(ValueError):
                await self.sites.resolve(self.p,"Werde ich morgen nass?")
        self.cache("weather",report(self.now),7200)
        self.assertIn("veraltet",await self.ask("Sollte ich morgen den Schirm mitnehmen?"))

    async def test_departure_and_preference_do_not_publish_calendar_fields(self):
        await self.enable(["location","research","context","calendar","preferences"])
        due=(self.now+timedelta(days=1)).replace(hour=10,minute=0).timestamp()
        with patch.object(assistant,"appointments",return_value=[dict(due=due,title="Privat",place="Ziel")]):
            await self.talk("Merke dir einen Puffer von 15 Minuten")
            answer=await self.talk("Wann muss ich morgen losfahren?")
            self.assertIn("09:20",answer)
            self.assertIn("15 Minuten Puffer",answer)
            self.assertNotIn("Privat",answer)
        self.assertFalse(self.up.requests)

    async def test_missing_rights_no_calendar_or_research(self):
        await self.enable(["location","research","context"])
        with patch.object(assistant,"appointments") as read:
            self.assertIn("Kalenderfreigabe",await self.talk("Wann muss ich morgen losfahren?"))
            self.assertIn("Draußen",await self.talk("Mein Tagesüberblick"))
            read.assert_not_called()
        self.assertFalse(self.up.requests)

    async def test_real_calendar_and_sensor_pair(self):
        start=int((self.now+timedelta(days=1)).replace(hour=10,minute=0,second=0).timestamp())
        event=dict(due=start,end=start+3600,kind="event",done=False,place="Ziel",allDay=False,title="Geheim")
        with patch.object(assistant.personal,"items",return_value=[event,dict(event,done=True),dict(event,allDay=True)]):
            answer=await self.ask("Wann sollte ich morgen losfahren?")
            self.assertIn("09:25",answer)
            self.assertIn("Zeitraum",await self.ask("Und am Abend?"))
            self.assertNotIn("Geheim",answer)
        nodes=self.d.nodes
        with patch.object(nodes,"available",return_value=True),patch.object(nodes,"require"), \
             patch.object(nodes,"ready",return_value=dict(values=dict(temperature=22,humidity=65))), \
             patch.object(nodes,"devices",return_value=[{}]) as devices:
            self.assertIn("08:00",await self.ask("Wann sollte ich morgen lüften?"))
            devices.return_value.append({})
            self.assertIn("eindeutig",await self.ask("Wann sollte ich morgen lüften?"))

    async def test_opt_in_and_silence_limit_actual_hints(self):
        from app.initiative.settings import DEFAULT
        fixed=self.now.replace(hour=9,minute=0,second=0,microsecond=0)
        data=report(fixed)
        data["hours"]=[dict(at=int(fixed.timestamp())+3600,temp=14,humidity=55,wind=14,rain=70)]
        self.cache("weather",data)
        self.d.db.execute("UPDATE location_cache SET at=? WHERE kind='weather'",(int(fixed.timestamp()),))
        self.d.automation=True
        self.sites.store(self.p,"home",dict(self.cfg,mode="auto",alerts=["rain"]))
        rights=["preferences","initiative","research","context","location"]
        await self.enable(rights)
        cfg=dict(DEFAULT,cap=4,simulate=False)
        self.d.db.execute("INSERT OR REPLACE INTO initiative VALUES(?,1,?,?,0)",
                           (self.p,self.d.policy.view(self.p)["epoch"],json.dumps(cfg)))
        self.d.db.execute("INSERT INTO initiative_voice VALUES(?,?,?)",
                           (self.p,self.person,json.dumps(dict(cap=4,hints=True))))
        ctx=SimpleNamespace(hub=self.h,ident=self.person,project=self.p,source="browser",cap=4,rights=rights,
                            short=False,overlap=False,stream=None,check=Mock())
        with patch.object(assistant,"datetime",wraps=datetime) as local, \
             patch.object(self.d.life,"quiet",return_value=False) as quiet:
            local.now.return_value=fixed
            self.assertFalse(assistant.hint(ctx))
            self.h.vault.db.execute("INSERT INTO voice_preferences VALUES(?,?,?,?)",
                                    (self.person,"browser","everydayHints","alltagshinweise"))
            quiet.return_value=True
            self.assertFalse(assistant.hint(ctx))
            quiet.return_value=False
            self.assertIn("70 %",assistant.hint(ctx))
            self.assertFalse(assistant.hint(ctx))
            with patch.object(self.d.initiative,"throttled",return_value=""):
                self.assertFalse(assistant.hint(ctx))
        rows=list(self.d.db.execute("SELECT payload FROM initiative_log WHERE project=?",(self.p,)))
        self.assertEqual(len(rows),1)
        self.assertNotIn("Beispielstadt",rows[0][0])
        self.assertNotIn(str(self.person),rows[0][0])

    async def test_terminal_uses_its_own_site_and_blocks_shared_outputs(self):
        from app.speakers import terminal
        self.qualified_selection()
        rights=["location","research","context","semantic","tasks"]
        person=SimpleNamespace(rights=rights,ident="synthetic",level=4)
        self.sites.store(self.p,"term/buero",dict(self.cfg,city="Musterort"))
        r=dict(p=self.p,name="buero",identity="one")
        async def run(question,target=None):
            return await terminal.answer(self.d.world,self.h,r,person,question,Mock(),self.h.sound.epoch,
                                         workspace=True,target=target)
        with patch.object(self.d.world,"level",return_value=4),patch.object(self.d.world,"require"):
            answer,_,_=await run("Brauche ich morgen einen Schirm?")
            self.assertIn("Musterort",answer)
            self.assertNotIn("80 %",answer)
            with patch.object(semantic,"choose",AsyncMock(return_value="tasks")):
                answer,_,ctx=await run("Was ist auf meiner To-do-Liste?")
                phrase=confirmation_phrase(self,answer,"Aufgaben")
                pending=self.h.dialog.targets.pop(self.h.dialog.key(ctx))
                answer,_,_=await run(phrase,pending)
                self.assertIn("Keine offenen Aufgaben",answer)
            r["shared"]=True
            with self.assertRaises(ValueError):
                await run("Brauche ich morgen einen Schirm?")


class Evidence(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def sources(*excerpts):
        return dict(sources=[dict(url=f"https://quelle{i}.example/info",title="FreeCAD",excerpt=excerpt)
                             for i,excerpt in enumerate(excerpts)])

    def test_version_conflict_and_invalid_dates(self):
        result=websearch.evaluate("aktuelle Version FreeCAD",self.sources(
            "FreeCAD ist in Version 1.0.1 verfügbar.","FreeCAD erscheint in Version 1.0.2."))
        for follow in ("","summary","version"):
            self.assertIn("nicht eindeutig",websearch.spoken(result,follow))
        self.assertIn("quelle0",websearch.spoken(result,"sources"))
        same=websearch.evaluate("aktuelle Version FreeCAD",self.sources(
            "FreeCAD Version 1.0.1. Stand 11.03.2022.","FreeCAD Version 1.0.1. Stand 12.04.2022."))
        self.assertNotIn("Version",same["conflicts"])
        for day in ("2001-01-02","2099-12-10","2026-02-31"):
            result=websearch.evaluate("Nachrichten FreeCAD",self.sources("FreeCAD erhält neue Werkzeuge. Stand "+day+"."))
            self.assertIn("offen",websearch.spoken(result))

    async def test_unrelated_results_and_retries_never_build_queries_from_pages(self):
        from app import research, webreports
        with self.assertRaises(webreports.NoEvidence):
            websearch.evaluate("Nachrichten FreeCAD",self.sources("Nachrichten über Autos gibt es heute."))
        with patch.object(research,"discover",AsyncMock(return_value=("Test",[]))) as search:
            result=await research.explore(None,"Wie funktioniert ein Teleskop","")
            self.assertTrue(result["refined"])
            self.assertEqual(search.await_count,3)
            self.assertEqual(result["queries"][-1],"Teleskop Funktionsweise")
        self.assertTrue(research.enough("Wie funktioniert ein Teleskop",self.sources(
            "Ein Teleskop bündelt Licht.","Ein Teleskop sammelt Licht mit einem Spiegel.")["sources"]))
        self.assertFalse(research.enough("Wie funktioniert ein Teleskop",self.sources(
            "Ein Teleskop bündelt Licht.","Ein Teleskop bündelt Licht.")["sources"]))
