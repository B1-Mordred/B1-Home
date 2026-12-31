"""Synthetic-only tests for automatic local speech comparison and revocation."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import test_speakers as base
from app import asr, storage, voice, web
from app.speakers import adaptive, optimizer, profiles
from app.speakers.transcript import REPEAT

REV = "a"*64
MIC = "b"*64
SCOPE = "c"*64


def sample(ms=150,ok=True,critical=False,version=REV):
    return dict(revision=version,critical=critical,
                models={"whisper":dict(group=1,ms=500),"nano":dict(group=1 if ok else 2,ms=ms)})


def add(state, **kwargs):
    state.observe(adaptive.validate(sample(**kwargs)),"","",250,False)


class Scoring(unittest.TestCase):
    def test_tied_leaders_never_install_a_default_or_remove_a_qualified_choice(self):
        from app.speakers import experiment
        rows=[{name:dict(ok=True,ms=300) for name in experiment.MODELS} for _ in experiment.BROWSER]
        self.assertEqual(experiment.score(rows)[1],"")
        state=adaptive.Evidence()
        for i in range(24):
            payload=sample(ms=500)
            payload["models"]["2b"]=dict(group=1,ms=100 if i<12 else 950)
            state.observe(adaptive.validate(payload),"","",250,False)
            if i>=11:
                self.assertEqual((state.winner,state.pending),("2b",""))

    def test_quality_margin_critical_veto_and_hysteresis(self):
        for speed,expected in [(125,"nano"),(470,""),(4001,"whisper")]:
            state=adaptive.Evidence()
            for _ in range(11):
                add(state,ms=speed)
            self.assertFalse(state.winner)
            add(state,ms=speed)
            self.assertEqual(state.winner,expected)
            self.assertEqual(adaptive.Evidence.load(state.dump()),state)
        state=adaptive.Evidence()
        add(state,ok=False,critical=True)
        for _ in range(11):
            add(state)
        self.assertFalse(state.winner)
        add(state)
        self.assertEqual(state.winner,"nano")
        for _ in range(6):
            add(state,ms=950)
        self.assertEqual(state.winner,"nano")
        add(state,ms=950)
        # The seventh slow clip changes the median paired speed. Wait for
        # a second window pointing to the same replacement.
        self.assertEqual((state.winner,state.pending),("nano","whisper"))
        add(state,ms=950)
        self.assertEqual(state.winner,"whisper")
        add(state,version="f"*64)
        self.assertFalse(state.winner)
        self.assertEqual(state.summary()["nano"]["count"],1)

    def test_invalid_or_injected_stats_never_qualify(self):
        for row in [dict(sample(),text="private"),dict(sample(),critical=1),
                    dict(sample(),revision="name"),sample(ms=-1),sample(ms=True)]:
            with self.assertRaises(ValueError):
                adaptive.validate(row)
        for data in [[REV,{},"nano",0,"",[]],[REV,{"bogus":[]},"",1,"",[]],
                     [REV,{"whisper":[[True,False,-1,50]]},"",0,"",[]]]:
            with self.assertRaises(ValueError):
                adaptive.Evidence.load(json.dumps(data))

    def test_symmetric_evidence_uses_no_fixed_decoder_as_truth(self):
        def score(texts, uncertain=False):
            trace=asr.Trace()
            trace.rows={"whisper":(dict(text=texts[0],uncertain=uncertain),520),
                        "nano":(texts[1],150)}
            if len(texts)==3:
                trace.rows["2b"]=(texts[2],310)
            sample=adaptive.validate(trace.summary(REV))
            state=adaptive.Evidence()
            for _ in range(12):
                state.observe(sample,"","",800,False)
            self.assertNotIn("bitte",state.dump())
            return adaptive.Evidence.load(state.dump())
        split=score(["Regen","Nebel"])
        self.assertFalse(split.winner)
        self.assertEqual({v["passed"] for v in split.summary().values()},{0})
        majority=score(["Regen","Nebel","Nebel"])
        self.assertEqual(majority.winner,"nano")
        self.assertFalse(majority.summary()["whisper"]["ready"])
        self.assertEqual(score(["Regen","Nebel","Regen"]).winner,"2b")
        self.assertEqual(score(["Regen","Nebel","Nebel"],True).winner,"nano")
        for case in (["Stopp","Bitte","Bitte"],["Notstopp","Bitte","Bitte"],
                     ["Öffne","Öffne nicht","Öffne nicht"],
                     ["Nur zwei","Nur zwei","Nur drei"],["Ja","Ja","Nein"]):
            conflict=score(case)
            self.assertFalse(conflict.winner)
            self.assertTrue(all(v["missed"]==12 for v in conflict.summary().values()))

    def test_legacy_and_invalid_votes_cannot_promote(self):
        old=json.dumps([REV,{"nano":[[True,False,250,600]]*12},"nano",0,"",[]])
        row=adaptive.Evidence.load(old)
        self.assertTrue(row.legacy)
        self.assertFalse(row.winner)
        self.assertFalse(row.summary()["nano"]["ready"])
        add(row)
        self.assertEqual(row.summary()["nano"]["count"],1)
        for bad in [True,3,{},-1,1.0]:
            payload=sample()
            payload["models"]["nano"]["group"]=bad
            with self.assertRaises(ValueError):
                adaptive.validate(payload)

    def test_weighted_signals_need_safety_and_known_evidence(self):
        from app.speakers import experiment
        self.assertEqual(experiment.rating(known=100,understood=100,feedback=0,speed=100,stable=100),85)
        self.assertEqual(experiment.rating(speed=100,stable=100),100)
        row=optimizer.Record(time.monotonic(),1)
        row.stats={"nano":{"count":12,"passed":11}}
        row.revision=REV
        row.learning=("current",)
        row.outcomes.append(dict(engines=("nano",),answered=True,correction=True))
        signal=row.signals(REV,row.learning)["nano"]
        self.assertEqual(signal["feedback"],0)
        self.assertEqual(signal["understood"],100)
        self.assertAlmostEqual(signal["known"],100*11/12)
        self.assertEqual(row.signals("b"*64,())["nano"],{})
        state=adaptive.Evidence()
        for _ in range(12):
            state.observe(adaptive.validate(sample(critical=True,ok=False)),"","",400,False,
                          {"nano":{"known":100,"feedback":100}})
        self.assertFalse(state.winner)

    def test_rolling_window_is_bounded_and_relearns_after_fallback(self):
        state=adaptive.Evidence()
        for _ in range(50):
            add(state)
        self.assertEqual(state.summary()["nano"]["count"],12)
        for _ in range(3):
            state.observe(adaptive.validate(sample()),"nano","",4500,False)
            state=adaptive.Evidence.load(state.dump())
        self.assertFalse(state.winner)
        self.assertEqual(state.reason,"Drei langsame Erkennungen")
        for _ in range(12):
            add(state)
        self.assertEqual(state.winner,"nano")
        self.assertFalse(state.reason)

    def test_model_fingerprints_and_generation_mismatch(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"model.bin"
            p.write_bytes(b"version 1")
            recognizer=asr.Local(p.parent)
            p.write_bytes(b"version 2")
            self.assertNotEqual(asr.Local(p.parent).revision(),recognizer.revision())
        recognizer.mode="nano"
        with patch("app.asr.exchange",return_value={"nano":REV}):
            recognizer.last=-10
            recognizer.status()
        version=recognizer.revision()
        with patch("app.asr.exchange",return_value={"text":"Ja","revision":"d"*64}):
            self.assertIsNone(recognizer.read("nano",b"clip"))
        with patch("app.asr.exchange",return_value={"nano":"d"*64}):
            recognizer.status()
        self.assertNotEqual(version,recognizer.revision())
        with patch.object(recognizer,"tuned",side_effect=AssertionError), \
                patch.object(recognizer,"transcribe",return_value=dict(text="Basis")) as standard:
            result=recognizer.compare(None,b"",None,"nano",version)
            self.assertTrue(result["fallback"])
            standard.assert_called_once_with(None,b"",None,verify=True,trace=unittest.mock.ANY)

    def test_encrypted_reopen_and_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            master=root/"key"
            master.write_text("1"*64)
            vault=profiles.Vault(root,master)
            ident=vault.enroll("P",profiles.details(base.fields()),base.references())
            policy=SimpleNamespace(view=lambda p:dict(epoch=1))
            h=SimpleNamespace(vault=vault,front=SimpleNamespace(desk=SimpleNamespace(policy=policy)))
            archive=adaptive.Archive(h)
            key=("P",ident,"browser/0",MIC)
            scope=archive.scope(key,SCOPE)
            state=adaptive.Evidence()
            for _ in range(12):
                add(state)
            archive.save("P",scope,state)
            vault.db.close()
            self.assertFalse(storage.plain(root/"speakers.sqlite"))
            self.assertNotIn(REV.encode(),(root/"speakers.sqlite").read_bytes())
            h.vault=profiles.Vault(root,master)
            self.addCleanup(h.vault.db.close)
            self.assertEqual(archive.read("P",archive.scope(key,SCOPE)).winner,"nano")
            self.assertFalse(archive.read("P",archive.scope(key,"1"*64)).winner)
            self.assertNotEqual(scope,archive.scope(("Q",ident,"browser/0",MIC),SCOPE))
            h.vault.change("P",ident)
            self.assertFalse(h.vault.db.execute("SELECT * FROM voice_evidence").fetchall())


class Automatic(base.Rig,unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay=.001
        self.bypass_signal()
        self.ident=self.register(rights=["context","preferences"])
        self.person=next(self.h.vault.profiles(self.p))
        self.key=(self.p,self.ident,"browser/0",MIC)
        self.data=sample()
        self.ops=[]
        self.number=0

    async def worker(self,op,body):
        if op.startswith("stt"):
            self.ops.append((op,adaptive.REQUEST.get()))
            result=dict(text=self.text)
            if op!="stt":
                result["engine"]=op[4:]
            if adaptive.REQUEST.get():
                result["comparison"]=self.data
            if self.data["models"]["nano"]["group"]!=self.data["models"]["whisper"]["group"]:
                result.update(text="",uncertain=True,conflict=True)
            return result
        return await super().worker(op,body)

    async def talk(self,scope=SCOPE):
        self.number+=1
        self.text=f"Wie funktioniert das Teleskop Nummer {self.number}?"
        return await self.h.hear(self.sid,base.block(self.number),self.h.serial,mic=MIC,ui={"_acoustic":scope})

    def live(self):
        return self.h.optimizer.report(self.p,self.person)["automatic"]

    async def level(self,level):
        r=await self.control("speechLevel",id=self.ident,level=level,consent=True)
        self.assertEqual(r.status,200)

    async def test_no_guided_test_required_persistence_isolation_and_recovery(self):
        await self.arm("browser")
        for _ in range(12):
            self.assertEqual(await self.talk(),"OK")
        self.assertEqual(self.live()[0]["selected"],"nano")
        self.assertEqual([x[0] for x in self.ops],["stt"]*12)
        self.assertFalse(self.h.enrollment)
        self.h.optimizer=optimizer.Optimizer(self.h)
        await self.talk()
        self.assertEqual(self.ops[-1],("stt-nano",REV))
        await self.talk("d"*64)
        self.assertEqual(self.ops[-1][0],"stt")
        self.data=sample(ok=False,critical=True)
        self.assertEqual(await self.talk(),REPEAT)
        self.assertEqual(self.ops[-1][0],"stt-nano")
        self.assertEqual(len(self.ops),15)
        self.h.optimizer=optimizer.Optimizer(self.h)
        self.assertTrue(any(r["pause"] for r in self.live()))
        self.data=sample()
        # The next series starts in a later rate-limit window.
        self.h.limits.clear()
        for _ in range(12):
            await self.talk()
            self.assertEqual(self.ops[-1][0],"stt")
        await self.talk()
        self.assertEqual(self.ops[-1][0],"stt-nano")
        self.assertNotIn("Teleskop",str(self.live()))
        self.assertNotIn(SCOPE,str(self.live()))

    async def test_no_automatic_use_below_three_no_replay_and_reset(self):
        await self.level(2)
        await self.arm("browser")
        for _ in range(13):
            await self.talk()
        self.assertEqual(self.live()[0]["recommended"],"nano")
        self.assertFalse(self.live()[0]["selected"])
        self.assertTrue(all(op=="stt" for op,_ in self.ops))
        self.assertFalse(await self.h.hear(self.sid,base.block(13),self.h.serial,mic=MIC,ui={"_acoustic":SCOPE}))
        self.assertEqual(len(self.ops),13)
        await self.level(3)
        await self.talk()
        self.assertEqual(self.ops[-1][0],"stt-nano")
        await self.level(0)
        await self.talk()
        self.assertEqual(self.ops[-1],("stt",None))
        self.assertFalse(self.h.vault.db.execute("SELECT * FROM voice_evidence").fetchall())
        await self.level(1)
        await self.talk()
        self.assertFalse(self.live()[0]["recommended"])
        self.cap(2)
        self.assertFalse(self.live())

    async def test_global_switches_and_sensitive_dialog_excluded(self):
        opt=self.h.optimizer
        for switch in ("auto_bench","manage_models"):
            with patch.object(opt,switch,False):
                await opt.hear(self.key,self.person,b"x",lambda:None,browser=SCOPE)
                self.assertEqual(self.ops[-1],("stt",None))
                self.assertFalse(opt.report(self.p,self.person)["collecting"])
        for text in ("Antworte privat auf diese Frage","Mein Anmeldecode lautet geheim"):
            self.text=text
            await opt.hear(self.key,self.person,b"x",lambda:None,browser=SCOPE)
        self.assertFalse(self.h.vault.db.execute("SELECT * FROM voice_evidence").fetchall())

    async def test_no_late_write_after_revocation_or_for_short_proof(self):
        opt=self.h.optimizer
        await opt.hear(self.key,self.person,b"x",lambda:None,browser=SCOPE,full=False)
        self.assertEqual(self.ops[-1],("stt",None))
        self.assertFalse(self.live())
        gate=asyncio.Event()
        async def late(op,raw):
            gate.set()
            await asyncio.sleep(.01)
            return dict(text="Test",comparison=sample())
        self.h.worker.side_effect=late
        task=asyncio.create_task(opt.hear(self.key,self.person,b"x",lambda:None,browser=SCOPE))
        await gate.wait()
        opt.manage(self.p,"speechReset",dict(id=self.ident))
        with self.assertRaises(ValueError):
            await task
        self.assertFalse(self.live())
        self.assertIsNone(adaptive.REQUEST.get())

    async def test_stopped_learning_cannot_supply_or_receive_signals(self):
        await self.level(4)
        opt=self.h.optimizer
        row=opt.record(self.key)
        s=self.front.sessions[self.sid]
        s.update(voiceMemory=True,dialogConsent="run")
        ctx=SimpleNamespace(sid=self.sid,project=self.p,serial=1,short=False,overlap=False,edit="")
        trace=SimpleNamespace(session=s,detail=True,coaching=True,p=self.p,run="run",
                              generation=s.get("dialogGeneration",0))
        flags=dict(active=True,joined=True,voice=True,review=True,coaching=True,detail=True,run="run")
        async def late(op,raw):
            flags["active"]=False
            return dict(text="Test",comparison=sample())
        with patch.object(opt,"learned",return_value=row), \
                patch.object(self.front.desk.dialog_learning,"state",return_value=flags):
            await opt.hear(self.key,self.person,b"x",lambda:None,ctx=ctx,trace=trace)
            self.assertTrue(row.learning)
            opt.outcome(ctx,trace,"answered")
            self.assertEqual(len(row.outcomes),1)
            flags["active"]=False
            opt.outcome(ctx,trace,"answered")
            self.assertEqual(len(row.outcomes),1)
            flags["active"]=True
            self.h.worker.side_effect=late
            await opt.hear(self.key,self.person,b"x",lambda:None,ctx=ctx,trace=trace)
            self.assertFalse(row.learning or row.outcomes)

    async def test_separate_room_keys_limits_and_retention(self):
        opt=self.h.optimizer
        for i in range(20):
            key=(self.p,self.ident,"term/raum"+str(i)+"/endpoint","")
            await opt.hear(key,self.person,b"x",lambda:None)
        self.assertEqual(len(self.live()),16)
        with self.h.vault.db:
            self.h.vault.db.execute("UPDATE voice_evidence SET updated=?",(int(time.time())-adaptive.RETENTION-1,))
        self.assertFalse(self.live())
        await opt.hear(self.key,self.person,b"x",lambda:None,browser="")
        self.assertFalse(self.live()[0]["persistent"])
        self.h.optimizer=optimizer.Optimizer(self.h)
        self.assertFalse(self.live())

    async def test_internal_voice_worker_pairs_without_replaying_and_keeps_veto(self):
        speech=voice.Speech.__new__(voice.Speech)
        speech.stt=None
        speech.np=np
        speech.asr=asr.Local()
        speech.asr.mode="nano"
        speech.asr.whisper="d"*64
        speech.asr.available=["nano"]
        speech.asr.versions={"nano":REV}
        speech.asr.last=time.monotonic()+500
        with patch.object(voice,"key",base.integration.secret):
            service=voice.Worker(speech)
        self.addCleanup(service.pool.shutdown)
        self.addCleanup(service.verifier.shutdown)
        target=await self.listen(service.app())
        self.startpatch(patch.object(web,"VOICE",str(target.make_url("/")).rstrip("/")))
        del self.h.worker
        opt=self.h.optimizer
        with patch("app.asr.speech"),patch("app.asr.decode",return_value=dict(text="Nur drei")) as decode, \
                patch.object(speech.asr,"read",side_effect=["Nur drei","Nein"]) as read:
            reply=await opt.hear(self.key,self.person,base.block(),lambda:None,browser=SCOPE)
            self.assertEqual(reply["text"],"Nur drei")
            self.assertNotIn("comparison",reply)
            reply=await opt.hear(self.key,self.person,base.block(2),lambda:None,browser=SCOPE)
            self.assertTrue(reply["conflict"])
            self.assertEqual((decode.call_count,read.call_count),(2,2))
            row=self.live()[0]["models"]["nano"]
            self.assertEqual((row["count"],row["passed"],row["missed"]),(2,1,1))
            payload=self.h.vault.db.execute("SELECT data FROM voice_evidence").fetchone()[0]
            self.assertNotIn("drei",payload)
            self.assertNotIn("Nein",payload)
            self.assertNotIn(SCOPE,payload)


class Advisory(unittest.IsolatedAsyncioTestCase):
    async def test_only_two_public_questions_and_never_a_command(self):
        from app.speakers import plausibility
        session=dict(project="P",dialogConsent="run",voiceMemory=True)
        front=SimpleNamespace(login_key="synthetic-key",sessions={"sid":session},session_valid=lambda s:True)
        state=dict.fromkeys(("active","joined","detail","coaching","voice","shadow","review"),True)
        state["run"]="run"
        desk=front.desk=SimpleNamespace(front=front,trial_idle=lambda:True,
                    dialog_learning=SimpleNamespace(capture_state=lambda p,s:state))
        hub=front.speakers=SimpleNamespace(front=front,vault=SimpleNamespace(
            profiles=lambda p:[SimpleNamespace(ident="id")]))
        hub.optimizer=optimizer.Optimizer(hub)
        hub.optimizer.automatic=lambda:True
        level=4
        hub.optimizer.levels=lambda p,person:(level,level)
        ctx=SimpleNamespace(hub=hub,sid="sid",project="P",source="browser",
                            cap=4,short=False,overlap=False,rights=("context","deep"),ident="id",serial=1)
        trace=SimpleNamespace(session=session,shadow=True,detail=True,coaching=True,p="P",run="run",generation=0)
        def case(text):
            return dict(conflict=True,diagnostic=dict(decoders={
                "nano":dict(text=text),"whisper":dict(text="Wie entsteht der Regen")}))
        with patch.object(plausibility.dialog_shadow,"blocked",return_value=""), \
                patch.object(plausibility.dialog_shadow,"verified",return_value=True), \
                patch.object(plausibility.dialog_shadow,"ask",return_value=("local","A")) as ask:
            for phrase in ("Nein","Wie ist mein Code","Wie ist das Wetter in 2 Tagen",
                           "Wie ist das Passwort","Wie ist synthetic-key","Wie entsteht der Regen"):
                plausibility.offer(ctx,trace,case(phrase))
                self.assertIsNone(getattr(desk,"speech_probe",None))
            example=case("Wie entsteht der Schnee")
            trace.shadow=False
            plausibility.offer(ctx,trace,example)
            self.assertIsNone(getattr(desk,"speech_probe",None))
            trace.shadow=True
            plausibility.offer(ctx,trace,example)
            session["dialogGeneration"]=1
            await plausibility.tick(desk)
            ask.assert_not_awaited()
            trace.generation=1
            level=0
            plausibility.offer(ctx,trace,example)
            self.assertIsNone(desk.speech_probe)
            level=4
            plausibility.offer(ctx,trace,example)
            fields=desk.speech_probe.fields
            level=3
            await plausibility.tick(desk)
            self.assertFalse(fields)
            ask.assert_not_awaited()
            level=4
            plausibility.offer(ctx,trace,example)
            fields=desk.speech_probe.fields
            hub.optimizer.invalidate()
            self.assertFalse(fields)
            await plausibility.tick(desk)
            ask.assert_not_awaited()
            plausibility.offer(ctx,trace,example)
            await plausibility.tick(desk)
            ask.assert_awaited_once()
            self.assertEqual(session["speechHint"][:3],("run",1,["whisper"]))
            hub.optimizer.invalidate()
            self.assertNotIn("speechHint",session)
            self.assertNotIn("Regen",str(session))
            self.assertIsNone(desk.speech_probe)
            self.assertTrue(example["conflict"])

    async def test_verified_disagreement_triggers_one_third_vote_but_no_action(self):
        decoder=asr.Local()
        decoder.mode="auto"
        decoder.available=["nano","2b"]
        decoder.last=time.monotonic()+500
        data=np.zeros(64000)
        data[16000:32000]=.5
        a="Wie entsteht der Regen im Sommer"
        b="Wie entsteht der Schnee im Sommer"
        with patch("app.asr.speech"),patch("app.asr.decode",return_value=dict(text=b)), \
                patch.object(decoder,"read",side_effect=[a,a]) as read:
            result=decoder.transcribe(None,base.block(),data,verify=True)
            self.assertTrue(result["conflict"])
            self.assertEqual(result["text"],"")
            self.assertEqual([x.args[0] for x in read.call_args_list],["nano","2b"])
