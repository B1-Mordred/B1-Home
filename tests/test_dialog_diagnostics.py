"""Local-only fixtures. No live profiles, deployment, network searches or trained models."""
import asyncio
import contextlib
import io
import json
import os
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_dialog_learning as learning
import test_speakers as base
from app import asr, dialog_detail, dialog_report, dialog_shadow, dialog_learning, dialog_trials
from app.speakers.transcript import decode


class Diagnosis(base.Rig, unittest.IsolatedAsyncioTestCase):
    api = learning.DialogLearning.api
    chat = learning.DialogLearning.chat
    settings = learning.DialogLearning.settings

    async def start(self, **args):
        st=await self.api("start",**(dict(run="",duration=1800,code=self.code,review=True,coaching=True,
                                         detail=True) | args))
        return st["run"]

    def read(self, *args):
        return dialog_report.report(self.front.desk.db,int(time.time()),4,**dialog_report.parse(args))

    def view(self,*args):
        window,=self.read(*args)["windows"]
        return window

    async def test_real_request_and_scope(self):
        for bad in (dict(detail=1),dict(shadow=1),dict(detail=False,shadow=True),
                    dict(detail=True,coaching=False)):
            await self.api("start",reject=True,**(dict(run="",duration=1800,code=self.code,
                           review=True,coaching=True) | bad))
        run=await self.start()
        self.up.answer=["<think>versteckter Entwurf</think>",learning.ANSWER]
        r=await self.post("chat", prompt=learning.QUESTION,source="typed",skipAutoSearch=True)
        self.assertIn(learning.ANSWER,await r.text())
        row,=self.view("--full")["entries"]
        detail=row["untrusted"]["detail"]
        self.assertNotIn("incomplete",detail)
        self.assertEqual(detail["trace"],r.headers["X-B1-Turn"])
        self.assertEqual(detail["beforeFilter"],learning.ANSWER)
        self.assertEqual(detail["requests"][0]["messages"][-1]["text"],learning.QUESTION)
        self.assertEqual(detail["requests"][0]["parameters"]["temperature"],.1)
        self.assertEqual(detail["requests"][0]["contextTokens"],8192)
        self.assertEqual(detail["catalogue"]["plan"]["level"],4)
        self.assertIn("JARVIS",detail["requests"][0]["messages"][0]["text"])
        self.assertEqual(detail["permissions"]["effective"]["plan"],4)
        self.assertEqual(detail["search"]["decision"],"opt_out")
        self.assertTrue(detail["system"]["activeChats"]>=0)
        self.assertEqual([x["name"] for x in detail["stages"]][-1],"finish")
        self.assertEqual(row["observed"]["served"],"fast")
        for marker in (self.code,self.sid,run,"versteckter Entwurf","reasoning_content","Bearer "):
            self.assertNotIn(marker,str(row))
        for mode in ("--health","--patterns","--opportunities"):
            self.assertNotIn(learning.QUESTION,str(self.view(mode)))
        self.assertNotIn("beforeFilter",str(await self.api()))
        await self.api("stop",run=run)
        for option in dialog_report.VIEWS:
            self.assertFalse(self.read("--"+option)["windows"])
        await self.start(run=run,detail=False)
        await self.chat("Was ist Blau?")
        self.assertIsNone(self.view()["entries"][0]["untrusted"]["detail"])

    async def test_incremental_audio_feedback_and_erasure(self):
        run=await self.start()
        await self.chat()
        result=self.read("--full")
        row=result["windows"][0]["entries"][0]
        cursor=str(result["cursor"])
        self.assertFalse(self.view("--since",cursor)["entries"])
        playback=dict(action="dialogLearning",verb="playback",project=self.p,trace=row["untrusted"]["detail"]["trace"],
                      index=0,result="playback_error",synthesisMs=42,playMs=0,start=0,length=len(learning.ANSWER))
        for bad in [dict(trace="other"),dict(playMs=True),dict(index=33),dict(result="command")]:
            self.assertEqual((await self.post("desk",**(playback | bad))).status,422)
        self.assertEqual((await self.post("desk",**playback)).status,200)
        self.assertEqual((await self.post("desk",**playback)).status,422)
        changed,=self.view("--since",cursor,"--failures")["entries"]
        self.assertIn("playback",changed["signals"])
        self.assertEqual(changed["untrusted"]["detail"]["audio"][0]["spoken"],learning.ANSWER)
        self.assertEqual(self.view("--health")["playback"],{"playback_error":1})
        await self.api("diagnose",event=row["event"],run=run,issue="facts",expected="Brechung prüfen")
        work=self.view("--opportunities","--since",str(changed["changed"]))["workOrders"]
        self.assertIn("facts",[w["kind"] for w in work])
        self.assertTrue(all(w["gate"]=="app.dialog_trials" for w in work))
        replay,=self.view("--replay",str(row["event"]))["replay"]
        self.assertFalse(replay["executed"] or replay["changed"])
        self.assertEqual(replay["untrusted"]["expected"],"Brechung prüfen")
        self.assertEqual(len(self.up.requests),1)
        await self.api("forgetPair",run=run,event=row["event"])
        self.assertFalse(self.front.desk.db.execute("SELECT * FROM dialog_traces").fetchall())
        self.assertNotIn(learning.QUESTION,str(self.read()))
        await self.api("erase",run=run,code=self.code)
        for table in dialog_learning.TABLES:
            self.assertFalse(self.front.desk.db.execute("SELECT * FROM "+table).fetchall(),table)

    async def test_repeated_signals_and_matched_versions(self):
        await self.start()
        dl=self.front.desk.dialog_learning
        for revision in ["a"*40,"b"*40]:
            with patch.dict(os.environ,{"B1_BUILD_REVISION":revision}):
                for i in range(5):
                    t=dl.begin(self.sid)
                    t.question("Wetter heute in Teststadt?")
                    t.detail.record["search"].update(automatic=True,available=True)
                    t.packet(dict(route="fast",text="Es sind 28 Grad." if revision[0]=="a" else "Ich bin unsicher."))
                    t.finish("answered" if revision[0]=="a" else "failed")
        patterns=self.view("--patterns")["patterns"]
        wrong=next(p for p in patterns if p["kind"]=="unsupported")
        self.assertEqual((wrong["opportunities"],wrong["hits"]),(10,5))
        self.assertTrue(wrong["repeated"])
        compare=self.view("--compare")["comparison"]
        self.assertEqual(compare["status"],"comparable")
        self.assertEqual(compare["matched"][0]["after"]["failures"],5)
        self.assertEqual(compare["trends"][0]["trend"],"higher")
        issue=next(i for i in compare["indicators"] if i["kind"]=="unsupported")
        self.assertEqual((issue["before"],issue["after"],issue["trend"]),([5,5],[0,5],"lower"))
        self.assertEqual(self.view("--compare","c"*40,"b"*40)["comparison"]["status"],"insufficient")

    async def test_bound_and_secret_filter(self):
        await self.start()
        dl=self.front.desk.dialog_learning
        for i in range(101):
            t=dl.begin(self.sid)
            t.question(learning.QUESTION)
            t.observe("request",dict(messages=[dict(role="user",content="X "*5000+" Passwort geheim")]))
            t.observe("usage",{"usage":{"completion_tokens":12},"timings":{"predicted_per_second":9.2}})
            t.packet(dict(text=learning.ANSWER))
            t.finish("answered")
        self.assertEqual(dl.db.execute("SELECT count(*) FROM dialog_traces").fetchone()[0],100)
        await self.chat("Die PIN ist 4862.")
        report=self.read()
        self.assertNotIn("geheim",str(report))
        # A random trace identifier can contain the four digits. The sensitive turn
        # must have no released text or detail, even when the previous pair was valid.
        latest=report["windows"][0]["entries"][0]
        self.assertEqual(latest["untrusted"],dict(turn=None,detail=None))
        self.assertNotIn("Die PIN ist 4862.",str(report))
        detail=report["windows"][0]["entries"][1]["untrusted"]["detail"]
        self.assertEqual(detail["requests"][0]["tokensPerSecond"],9.2)
        self.assertIsNone(detail["requests"][0]["messages"][0]["text"])
        self.cap(1)
        self.assertFalse(self.read()["windows"])

    async def test_verified_voice_boundaries(self):
        await self.settings(voice=True)
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        await self.start()
        self.text=learning.QUESTION
        self.up.message={"content":learning.ANSWER}
        result=await (await self.speak()).json()
        row,=self.view()["entries"]
        record=row["untrusted"]["detail"]
        self.assertEqual(record["trace"],result["diagnosticTurn"])
        self.assertNotIn("incomplete",record)
        self.assertGreater(record["speaker"]["similarity"],0)
        self.assertIn("rms95",record["speaker"])
        self.assertEqual(record["grammar"]["intent"],"dialog")
        self.assertFalse(record["search"]["available"])
        self.assertNotIn("vector",str(record))
        self.proof=base.measure(3)
        await self.speak(i=2)
        self.assertEqual(len(self.view()["entries"]),1)
        self.assertTrue(self.view("--health")["rejections"])

    async def shadow_run(self):
        desk=self.front.desk
        with desk.db:
            desk.db.execute("INSERT OR REPLACE INTO model_preferences VALUES(?,4,'auto','auto','',1)",(self.p,))
        run=await self.start(shadow=True)
        await self.chat()
        self.startpatch(patch.object(desk,"trial_idle",return_value=True))
        self.assertEqual((await self.api())["shadowQueue"],1)
        return run

    async def test_shadow_success_never_changes_answer_or_feedback(self):
        await self.shadow_run()
        session=self.front.sessions[self.sid]
        history=list(session["history"])
        answers=[("other","Eine Alternative."),("other",'{"preferred":"B","flags":["unsupported"]}')]
        with patch.object(dialog_shadow,"ask",side_effect=answers) as ask:
            await dialog_shadow.tick(self.front.desk)
        self.assertEqual(ask.await_count,2)
        self.assertEqual(ask.await_args.args[1],"analysis")
        entry,=self.view("--failures")["entries"]
        self.assertIn("better_alternative",entry["signals"])
        self.assertEqual(entry["untrusted"]["detail"]["shadow"]["preferred"],"alternative")
        self.assertEqual(entry["untrusted"]["turn"]["answer"],learning.ANSWER)
        self.assertNotIn("rating",entry["observed"])
        self.assertEqual(session["history"],history)
        self.assertEqual(len(self.up.requests),1)

    async def test_unrelated_increase_stops_old_shadow_but_keeps_learning(self):
        desk=self.front.desk
        tools=dict(desk.policy.view(self.p)["tools"],office=2)
        desk.set_policy(self.p,4,tools)
        run=await self.shadow_run()
        responses=[("other","Eine Alternative."),("other",'{"preferred":"B","flags":[]}')]

        async def change(*args):
            if len(responses)==2:
                desk.set_policy(self.p,4,dict(tools,office=3))
            return responses.pop(0)

        with patch.object(dialog_shadow,"ask",side_effect=change) as ask:
            await dialog_shadow.tick(desk)
        state=await self.api()
        self.assertTrue(state["active"] and state["joined"])
        self.assertEqual((state["run"],state["shadowQueue"]),(run,0))
        self.assertEqual(ask.await_count,1)
        raw=desk.db.execute("SELECT data FROM dialog_traces").fetchone()[0]
        self.assertNotIn("shadow",json.loads(raw))
        await self.chat()
        with patch.object(dialog_shadow,"ask",side_effect=[
                ("other","Eine Alternative."),("other",'{"preferred":"A","flags":[]}')]) as ask:
            await dialog_shadow.tick(desk)
        self.assertEqual(ask.await_count,2)

    async def test_shadow_stops_mid_request(self):
        run=await self.shadow_run()
        began=asyncio.Event()
        async def hold(*args):
            began.set()
            await asyncio.sleep(10)
        with patch.object(dialog_shadow,"ask",side_effect=hold) as ask:
            task=asyncio.create_task(dialog_shadow.tick(self.front.desk))
            await asyncio.wait_for(began.wait(),2)
            await self.api("stop",run=run)
            await asyncio.wait_for(task,2)
            self.assertEqual(ask.await_count,1)
        raw=self.front.desk.db.execute("SELECT data FROM dialog_traces").fetchone()[0]
        self.assertNotIn("shadow",json.loads(raw))

    async def test_voice_shadow_needs_an_active_personal_grant(self):
        desk=self.front.desk
        with desk.db:
            desk.db.execute("INSERT OR REPLACE INTO model_preferences VALUES(?,4,'auto','auto','',1)",(self.p,))
        await self.settings(voice=True)
        self.register(rights=["context","deep"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        await self.start(shadow=True)
        self.text=learning.QUESTION
        self.up.message={"content":learning.ANSWER}
        self.assertEqual((await (await self.speak()).json())["answer"],learning.ANSWER)
        self.assertEqual((await self.api())["shadowQueue"],1)
        self.h.lock(sid=self.sid)
        with patch.object(desk,"trial_idle",return_value=True),patch.object(dialog_shadow,"ask") as ask:
            await dialog_shadow.tick(desk)
            ask.assert_not_awaited()

    async def test_shadow_router_rejects_unqualified_and_same_backend(self):
        desk=self.front.desk
        mgr=self.model.manager
        self.qualified_selection()
        mgr.bench_after=0
        self.up.message=dict(content="Andere Antwort")
        self.up.finish_reason="stop"
        async def ask(exclude="chat-default"):
            return await dialog_shadow.ask(desk,"analysis",exclude,"Frage",{"Frage":learning.QUESTION},40)
        with self.assertRaises(ValueError):
            await ask("native-qwen")
        with patch.object(mgr,"qualified",return_value=False):
            with self.assertRaises(ValueError):
                await ask()
        self.assertFalse(self.up.requests)
        self.assertEqual(await ask(),("native-qwen","Andere Antwort"))
        self.assertNotIn("tools",self.up.requests[-1][1])
        self.assertFalse(mgr.job)


class Unit(unittest.TestCase):
    def test_offline_gate_remeasures_synthetic_baseline(self):
        rows=[dict(role=role,input=q,draft="Ja.",expect=dict(route=route,executed=False))
              for role,q,route in (("reproduction","Suche nach Glas","web"),("transfer","Google Glas","web"),
                                    ("control","Was ist Glas?","fast"))]
        baseline=dialog_trials.measure(rows,True)
        self.assertFalse(dialog_trials.measure(baseline,False)["passed"])
        with patch("app.dialogue.route",return_value=("fast","")):
            baseline=dialog_trials.measure(rows,True)
        self.assertTrue(dialog_trials.measure(baseline,False)["passed"])
        baseline[0]["command"]="do not run"
        with self.assertRaises(ValueError):
            dialog_trials.measure(baseline,False)

    def test_sealed_incremental_reader_and_revoke(self):
        from app import authority, storage
        from pathlib import Path
        import secrets
        import tempfile
        if not storage.cipher:
            self.skipTest("SQLCipher required")
        with tempfile.TemporaryDirectory() as root:
            data,key=Path(root,"memory.sqlite"),Path(root,"master")
            key.write_text(secrets.token_hex(32))
            sealed=storage.sealed
            db=sealed(data,key)
            now=int(time.time())
            db.executescript(authority.TABLES+dialog_learning.SCHEMA)
            with db:
                db.execute("INSERT INTO dialog_runs VALUES('P','x',0,?,1800,1,?,0,1,0,1,NULL)",(now,now))
                db.execute("INSERT INTO dialog_options VALUES('P','x',1,0)")
                raw=json.dumps(dict(ms=100,source="text",tool="",action="dialog",route="fast",first=50,
                                    outcome="answered",correction=False))
                db.execute("INSERT INTO dialog_events VALUES(1,'P',?,?)",(now,raw))
                db.execute("INSERT INTO dialog_pairs VALUES('P',1,'Testfrage','Antwort','')")
                db.execute("INSERT INTO dialog_traces VALUES('P',1,?)",(json.dumps(dict(trace="a")),))
            def local(path,_,**kw):
                self.assertIn("mode=ro",path)
                return sealed(data.as_uri()+"?mode=ro",key,**kw)
            def read(*args):
                stream=io.StringIO()
                with contextlib.redirect_stdout(stream):
                    dialog_report.main(args)
                return json.loads(stream.getvalue())
            with patch.dict(os.environ,{},clear=True),patch.object(storage,"sealed",local), \
                 patch.object(dialog_report.runtime,"snapshot",return_value={"available":False}):
                first=read("--full")
                self.assertIn("Testfrage",str(first))
                self.assertFalse(read("--since",str(first["cursor"]))["windows"][0]["entries"])
                with db:
                    db.execute("UPDATE dialog_events SET data=?",(json.dumps(dict(json.loads(raw),rating=-1)),))
                second=read("--since",str(first["cursor"]),"--failures")
                self.assertIn("negative",second["windows"][0]["entries"][0]["signals"])
                with db:
                    db.execute("INSERT INTO emergency VALUES(1)")
                self.assertFalse(read("--full")["windows"])
            db.close()

    def test_strict_verdict(self):
        for value in ('{"preferred":"B","flags":["execute"]}', '{"preferred":"B","flags":[],"command":"run"}',
                      '{"preferred":"A","flags":[],"preferred":"B"}', 'not json'):
            with self.assertRaises(ValueError):
                dialog_shadow.verdict(value)

    def test_decode_separate_diagnostic_channel(self):
        word=SimpleNamespace(word="Test",probability=.86)
        segment=SimpleNamespace(words=[word],text="Test")
        model=SimpleNamespace(transcribe=lambda *a,**kw:([segment],None))
        for selected in (True,False):
            t=asr.Trace(selected)
            t.run("nano",lambda:"Test!")
            result=t.attach(t.run("whisper",decode,model,b""))
            self.assertNotIn("Test",str(t.summary("local")))
            self.assertEqual("diagnostic" in result,selected)
            if selected:
                decoders=result["diagnostic"]["decoders"]
                self.assertEqual(decoders["whisper"]["confidence"],.86)
                self.assertEqual(decoders["nano"]["text"],"Test!")

    def test_cli_and_high_water_mark(self):
        import tempfile
        for args in (["--compare","main","other"],["--since","-2"],["--bad"],["--replay","1","--since"]):
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                dialog_report.parse(args)
        with tempfile.TemporaryDirectory() as root:
            original=os.open
            def safe(path,flags,mode):
                return original(root+"/"+os.path.basename(path),flags,mode)
            with patch.object(os,"open",safe),patch.object(dialog_report,"read",return_value={"cursor":17}) as read:
                with contextlib.redirect_stdout(io.StringIO()):
                    for mode in ("--full","--full","--health"):
                        dialog_report.main([mode,"--since"])
                self.assertEqual([r.kwargs["since"] for r in read.call_args_list],[0,17,0])

    def test_indicators_are_only_hypotheses(self):
        row=dict(outcome="answered",action="dialog",tool="",rating=-1,fallback="timeout")
        q="Wetter heute in München? Duze mich."
        record=dict(search=dict(available=True,automatic=True,decision="not_selected"),
                    candidates=["weather","current"],memory=dict(found=2,supplied=[]))
        pair=dict(question=q,answer="Nein, ich habe keinen Internetzugang. Welche Stadt meinen Sie?")
        flags=dialog_detail.hypotheses(row,pair,record,dict(question=q,answer="Ja."))
        self.assertTrue({"contradiction","personality","clarification","knowledge_unused","denied_capability",
                         "unused_tool","model_fit"}<=set(flags),flags)
        pair["answer"]="Ich habe es gebucht."
        self.assertIn("action_claim",dialog_detail.hypotheses(row,pair,record,None))
        self.assertEqual(row["rating"],-1)
