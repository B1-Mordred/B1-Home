"""Installation learning uses synthetic data and the ordinary local authorization paths."""
import json
from pathlib import Path
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient

from app import dialog_insights, dialog_learning, dialog_report
import test_dialog_learning as local
import test_speakers as speakers


class SystemLearning(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    chat = local.DialogLearning.chat
    settings = local.DialogLearning.settings

    async def status(self):
        response = await self.post("desk", action="dialogLearning", project=self.p, verb="status")
        self.assertEqual(response.status, 200)
        return await response.json()

    async def change(self, verb="systemStart", reject=False, **actions):
        current = await self.status()
        if verb in ("systemReport","systemErase"):
            actions.setdefault("systemVersion",current.get("systemVersion",""))
        body = dict(action="dialogLearning", project=self.p, verb=verb, code=self.code,
                    revision=current["master"]["revision"], confirm=True) | actions
        response = await self.post("desk", **body)
        if reject:
            self.assertEqual(response.status, 422)
            self.assertEqual((await self.status())["master"], current["master"])
            return
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return await response.json()

    def windows(self):
        return list(dialog_insights.eligible(self.front.desk.db, int(time.time()), 4))

    async def test_admin_only_switch_no_implicit_update_or_ordinary_stop(self):
        old = await self.status()
        self.assertFalse(old.get("system"))
        for bad in (dict(confirm=False), dict(confirm=1), dict(code="wrong"), dict(revision="old"),
                    dict(project="Elsewhere"), dict(run=""), dict(shadow=False)):
            await self.change(reject=True, **bad)
        self.cap(3)
        await self.change(reject=True)
        self.cap(4)
        enabled = await self.change()
        self.assertTrue(all(enabled[k] for k in ("active", "system", "detail", "autoText", "coaching",
                                                 "voice", "review", "shadow")))
        self.assertFalse(enabled["joined"])
        self.assertEqual(enabled["duration"], 0)
        await self.change("systemStop", reject=True, revision=old["master"]["revision"])
        await self.change("master", reject=True, enabled=False)
        for verb in ("stop", "erase", "join", "disconnect", "remember", "start"):
            result = await self.post("desk", action="dialogLearning", project=self.p, verb=verb,
                                     run="", code=self.code, confirm=True)
            self.assertEqual(result.status, 422)
        self.cap(3)
        for verb in ("systemStop", "systemReport", "systemErase"):
            await self.change(verb, reject=True)
        self.assertTrue((await self.status())["system"])
        self.cap(4)
        stopped = await self.change("systemStop")
        self.assertFalse(stopped.get("system") or stopped["active"] or stopped["master"]["enabled"])

    async def test_independent_of_login_restart_and_project_with_no_cross_project_read(self):
        self.assertFalse(self.front.sessions[self.sid]["voiceMemory"])
        enabled = await self.change()
        await self.chat()
        self.assertFalse(self.front.sessions[self.sid]["voiceMemory"])
        self.assertNotIn("dialogConsent",self.front.sessions[self.sid])
        self.assertEqual((await self.post("logout")).status, 200)
        self.assertTrue(self.windows())
        self.front.desk.dialog_learning = dialog_learning.DialogLearning(self.front.desk)
        self.client.session.cookie_jar.clear()
        await self.login()
        await self.chat(prompt="Erkläre einen Winkel.")
        state = await self.status()
        self.assertEqual(state["master"], enabled["master"])
        self.assertEqual(state["currentCount"], 2)
        self.assertNotIn("pairs", state)
        self.assertNotIn("events", state)
        await self.change("systemReport", reject=True, code="wrong")
        report = await self.change("systemReport")
        self.assertEqual(len(report["pairs"]), 2)
        data = dialog_report.report(self.front.desk.db,int(time.time()),4,view="opportunities",
                                    since=0,versions=None,event=None)
        self.assertTrue(data["windows"])
        await self.settings(project="Testlabor")
        self.p = "Testlabor"
        self.assertTrue((await self.status())["system"])
        await self.chat(prompt="Wie entsteht Schnee?")
        self.assertEqual({r["project"]:len(events) for r,events in self.windows()},
                         {"Allgemein":2,"Testlabor":1})
        await self.change("systemReport",reject=True)
        await self.settings(project="Allgemein")
        self.p = "Allgemein"
        self.assertNotIn("Schnee",str(await self.change("systemReport")))

    async def test_reopen_after_update_preserves_global_switch_and_explicit_stop(self):
        state=await self.change()
        await self.chat()
        self.origin["Host"]=self.site.make_url("/").host_port_subcomponent
        for expected in (True,False):
            await self.client.close()
            port=self.front.port
            self.front=type(self.front)(Path(self.temp.name),Path(self.temp.name,"progress.json"))
            self.front.port=port
            self.site=await self.listen(self.front.app())
            self.client=TestClient(self.site)
            self.addAsyncCleanup(self.client.close)
            await self.login()
            actual=await self.status()
            self.assertEqual(actual["master"],state["master"])
            self.assertEqual(bool(actual.get("system")),expected)
            self.assertEqual(actual["active"],expected)
            if expected:
                self.assertEqual(actual["currentCount"],1)
                state=await self.change("systemStop")

    async def test_independent_tool_limits_keep_statistics_but_discard_pending_work(self):
        d=self.front.desk
        s=self.front.sessions[self.sid]
        await self.change()
        await self.chat()
        before=await self.status()
        delayed=d.dialog_learning.begin_input(self.p,"station",lambda:None)
        tools=dict(d.policy.view(self.p)["tools"],office=2)
        preview=await d.dispatch(self.p,s,dict(action="policy",level=4,tools=tools))
        self.assertIn("systemweite Lernmodus bleibt eingeschaltet",preview["preview"])
        await d.dispatch(self.p,s,dict(action="confirm",token=preview["token"],code=self.code))
        delayed.finish("failed")
        await self.chat()
        result=await self.status()
        self.assertEqual(result["master"],before["master"])
        self.assertNotEqual(result["systemVersion"],before["systemVersion"])
        self.assertEqual(result["currentCount"],2)
        self.assertEqual(len(self.windows()[0][1]),2)
        for verb in ("systemReport","systemErase"):
            await self.change(verb,reject=True,systemVersion=before["systemVersion"])
        self.assertEqual((await self.status())["currentCount"],2)

    async def test_activate_with_blocked_project_without_raising_limits(self):
        d=self.front.desk
        tools=dict(d.policy.view(self.p)["tools"],memory=1)
        d.set_policy(self.p,4,tools)
        state=await self.change()
        self.assertTrue(state["system"])
        self.assertFalse(state["active"])
        self.assertEqual(d.policy.limit(self.p,"memory"),1)
        self.assertIsNone(d.dialog_learning.begin(self.sid))
        self.cap(4)
        await self.chat()
        self.assertEqual((await self.status())["currentCount"],1)

    async def test_project_change_in_second_login_does_not_interrupt_first(self):
        await self.change()
        owner=self.front.desk.dialog_learning
        pending=owner.begin(self.sid)
        pending.question("Warum liegt Schnee?")
        other=TestClient(self.site)
        self.addAsyncCleanup(other.close)
        with patch.object(self,"client",other):
            await self.login()
            await self.settings(project="Testlabor")
        pending.finish("empty")
        self.assertEqual((await self.status())["currentCount"],1)

    async def test_camera_requires_uninterrupted_single_person_presence(self):
        self.register(rights=["scene","context"])
        await self.arm()
        self.bypass_signal()
        self.h.selection.delay=.001
        await self.change()
        flags={"identify","presence","answer","talk"}
        scope=SimpleNamespace(sid=self.sid,project=self.p)
        scene=SimpleNamespace(count=1,presence_epoch=object(),single_person=lambda:scene.count==1)
        stream=SimpleNamespace(grant=SimpleNamespace(device="diele",scope=scope,cap=4),
                               flags=flags,scene=scene,check=lambda flag:self.assertIn(flag,flags))
        async def change_room(*args,**kwargs):
            # A second person entered and left before the response was ready.
            scene.presence_epoch=object()
            return "Ein Testwert."
        self.text="Wie lautet der Wert im Versuch?"
        with patch("app.speakers.commands.conversation",return_value="Ein Testwert."):
            await self.h.hear(self.sid,speakers.block(1),self.h.serial,stream)
        self.assertEqual((await self.status())["currentCount"],1)
        self.h.delivery.clear()
        # A fresh public question, without a private reply from conversation history.
        self.h.dialog.history.clear()
        self.text="Wie entsteht ein Regenbogen?"
        with patch("app.speakers.commands.conversation",change_room):
            await self.h.hear(self.sid,speakers.block(2),self.h.serial,stream)
        self.assertEqual((await self.status())["currentCount"],1)

    async def test_filter_checks_whole_text_on_both_sides_before_saving_any_example(self):
        await self.change()
        owner=self.front.desk.dialog_learning
        for value in ("Meine Geheimzahl lautet 1234","Korrektur, Kopplungscode Mondlicht",
                      "Korrektur, Geheimwort Papiermond","Kontonummer Sonnenprobe"):
            for prompt,reply in ((value,local.ANSWER),(local.QUESTION,value)):
                turn=owner.begin(self.sid)
                turn.question(prompt)
                turn.typed(prompt,reply,True)
                turn.packet({"text":reply,"route":"fast"})
                turn.finish("partial")
        for table in ("dialog_examples","dialog_pairs","dialog_traces"):
            with self.subTest(table=table):
                self.assertEqual(owner.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0],0)
        self.assertEqual((await self.status())["currentCount"],8)

    async def test_privacy_lower_limits_and_emergency_suspend_without_switching_off(self):
        original = await self.change()
        owner = self.front.desk.dialog_learning
        await self.chat()
        turn = owner.begin(self.sid)
        await self.settings(private=True)
        self.assertFalse(self.windows())
        self.assertIsNone(owner.begin(self.sid))
        await self.settings()
        turn.finish("failed")
        self.assertTrue((await self.status())["system"])
        self.assertFalse(self.windows())
        await self.chat()
        self.cap(1)
        self.assertFalse(owner.system_active(self.p) or self.windows())
        self.cap(4)
        await self.chat()
        self.assertEqual((await self.status())["master"],original["master"])
        self.front.desk.initiative.emergency(self.p)
        self.assertFalse(self.windows())
        self.assertFalse(owner.system_active(self.p))
        self.assertIsNotNone(dialog_insights.system_grant(owner.db))

    async def test_late_events_erase_and_separation_from_personal_learning(self):
        personal = await self.post("desk", action="dialogLearning", project=self.p, verb="start",
                                   code=self.code, run="", duration=0, autoText=True, coaching=True, review=True)
        self.assertEqual(personal.status,200)
        await self.chat(prompt="Persönlicher Altbestand")
        await self.change()
        owner = self.front.desk.dialog_learning
        await self.chat(prompt="Erkläre Eisblumen")
        turn = owner.begin(self.sid)
        turn.question("Warum Schnee?")
        report = await self.change("systemReport")
        self.assertEqual(report["count"],1)
        self.assertNotIn("Altbestand",str(report))
        self.assertNotIn("Altbestand",str([r[0] for r in owner.db.execute("SELECT data FROM dialog_traces")]))
        await self.change("systemErase")
        turn.finish("empty")
        self.assertFalse(self.windows())
        await self.chat(prompt="Wie entstehen Regentropfen?")
        late = owner.begin(self.sid)
        state = await self.change("systemStop")
        self.assertFalse(self.windows())
        await self.change("master",enabled=True)
        late.finish("failed")
        normal = await self.status()
        self.assertNotIn("Regentropfen",str(normal))
        self.assertEqual(normal["count"],1)
        self.assertIn("Altbestand",str(normal["pairs"]))
        self.assertNotIn("Regentropfen",str(self.windows()))
        self.assertTrue(state["hasSystemData"])

    async def test_verified_voice_and_device_without_browser_grant(self):
        self.register(rights=["context"])
        await self.arm("browser","device")
        self.bypass_signal()
        self.h.selection.delay=.001
        await self.change()
        self.up.message={"content":local.ANSWER}
        for i,device in enumerate((True,False),1):
            self.text=local.QUESTION if device else "Erkläre den Regenbogen"
            response=await self.speak(i,device=device)
            self.assertEqual(response.status,200,await response.text())
        data=await self.change("systemReport")
        self.assertEqual(data["currentVoiceCount"],2)
        self.assertEqual([v["entry"] for v in data["events"]],["browser","station"])
        self.assertEqual(len(data["pairs"]),2)
        self.assertFalse(self.front.sessions[self.sid]["voiceMemory"])
        rows=[json.loads(r[0]) for r in self.front.desk.db.execute("SELECT data FROM dialog_traces")]
        self.assertEqual(len(rows),2)
        for trace in rows:
            self.assertIn("asr",trace)
            self.assertNotIn("vector",str(trace))
            self.assertNotIn(self.sid,str(trace))

    async def test_no_classic_paste_or_credentials_and_no_stale_audio(self):
        await self.change()
        for source in ("paste","voice"):
            await self.chat(source=source)
        self.assertEqual((await self.status())["currentCount"],0)
        await self.chat(prompt="Mein Kennwort ist Sonnenprobe")
        await self.chat(answer="Dein Anmeldecode lautet Baumprobe")
        state=await self.change("systemReport")
        self.assertFalse(state["pairs"])
        await self.chat()
        s=self.front.sessions[self.sid]
        trace=next(iter(s["dialogAudio"]))
        payload=dict(action="dialogLearning",project=self.p,verb="playback",trace=trace,index=0,
                     synthesisMs=7,playMs=11,result="played")
        self.assertEqual((await self.post("desk",**payload)).status,200)
        await self.change("systemStop")
        await self.change()
        self.assertEqual((await self.post("desk",**dict(payload,index=1))).status,422)
        for table in ("dialog_events","dialog_pairs","dialog_examples","dialog_traces"):
            dump=str([tuple(r) for r in self.front.desk.db.execute(f"SELECT * FROM {table}")])
            for value in ("Sonnenprobe","Baumprobe",self.code,self.sid):
                self.assertNotIn(value,dump)
