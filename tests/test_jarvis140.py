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
                models={"whisper":dict(ok=True,ms=500),"nano":dict(ok=ok,ms=ms)})


def add(state, **kwargs):
    state.observe(adaptive.validate(sample(**kwargs)),"","",250,False)


class Scoring(unittest.TestCase):
    def test_quality_margin_critical_veto_and_hysteresis(self):
        for speed,expected in [(125,"nano"),(470,"whisper"),(4001,"")]:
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
            if not self.data["models"]["nano"]["ok"]:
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
