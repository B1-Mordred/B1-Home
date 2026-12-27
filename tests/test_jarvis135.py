"""Local synthetic PCM, mocked transcripts and test embeddings only."""
import asyncio
import time
import unittest
from unittest.mock import patch

import numpy as np
import test_speakers as base
import test_voice_dialog as voice_dialog
from app import asr, voice
from app.speakers import acoustics, commands, dialog, experiment, model, optimizer
from app.speakers.transcript import REPEAT


def sample():
    return {"whisper":dict(ok=True,ms=800),"nano":dict(ok=True,ms=250)}


class Decisions(unittest.TestCase):
    def test_paired_coverage_accuracy_safety_and_latency(self):
        rows=[sample() for _ in experiment.BROWSER]
        stats,winner=experiment.score(rows)
        self.assertEqual((stats["nano"]["short"],winner),(6,"nano"))
        for index in experiment.CRITICAL:
            rows[index]["nano"]["ok"]=False
            self.assertEqual(experiment.score(rows)[1],"whisper")
            rows[index]=sample()
        rows[0]["nano"]["ms"]=4001
        self.assertEqual(experiment.score(rows)[1],"whisper")
        del rows[0]["nano"]
        rows[2]["whisper"]["ok"]=False
        self.assertEqual(experiment.score(rows)[1],"whisper")
        rows[4]["whisper"]["ok"]=rows[8]["whisper"]["ok"]=False
        self.assertEqual(experiment.score(rows)[1],"")
        self.assertTrue(experiment.same("Nur 3.","nur drei"))
        self.assertFalse(experiment.same("Nicht 50!","fünfzig"))
        with self.assertRaises(ValueError):
            experiment.score(rows[:-1])
        for bad in [dict(sample(),text="xyz"),{},{"whisper":dict(ok=True,ms=-1)},
                    {"whisper":dict(ok=1,ms=10)},{"whisper":dict(ok=True,ms=True)}]:
            with self.assertRaises(ValueError):
                experiment.validate(bad)

    def test_identical_audio_internal_worker_no_transcript_and_unavailable_model(self):
        s=voice.Speech.__new__(voice.Speech)
        s.np=np
        s.stt=None
        s.asr=asr.Local()
        s.asr.last=time.monotonic()
        s.asr.mode="auto"
        s.asr.available=["nano","2b"]
        raw=base.block()
        with patch("app.asr.decode",return_value=dict(text="Ja.")) as decode, \
                patch.object(s.asr,"read",side_effect=["ja","Nein"]) as read:
            result=experiment.validate(s.execute("stt-trial",b"\x01"+raw))
            self.assertTrue(result["nano"]["ok"] and result["whisper"]["ok"])
            self.assertFalse(result["2b"]["ok"])
            self.assertTrue(all(call.args[1] is read.call_args.args[1] for call in read.call_args_list))
            np.testing.assert_array_equal(decode.call_args.args[1]*32768,np.frombuffer(raw,"<i2"))
        for malformed in (b"\xff"+raw,b"\0",b"\0x",b"\0"+raw*5):
            with self.assertRaises(ValueError):
                s.execute("stt-trial",malformed)
        with patch("app.asr.speech"),patch("app.asr.decode",return_value=dict(text="Ja")):
            for outputs,choice in ((["Nein","Ja"],"nano"),(["Ja","Nein"],"2b"),
                                   (["Ja","Nein"],"whisper"),([None,"Nein"],"2b")):
                with patch.object(s.asr,"read",side_effect=outputs):
                    result=s.execute("stt-"+choice,raw)
                    self.assertTrue(result["conflict"])
                    self.assertFalse(result["text"])
            with patch.object(s.asr,"read",side_effect=["Stopp","Ja"]):
                self.assertEqual(s.execute("stt-nano",raw)["text"],"Stopp")
            with patch.object(s.asr,"read",side_effect=["JA","ja."]):
                self.assertEqual(s.execute("stt-nano",raw)["text"],"JA")
            s.asr.mode="whisper"
            self.assertTrue(s.execute("stt-2b",raw)["fallback"])

    def test_calibration_expires_and_tones_do_not_interrupt(self):
        rng=np.random.default_rng(42)
        quiet=np.concatenate((rng.normal(0,20,16000),rng.normal(0,2000,32000))).astype("<i2")
        noisy=rng.normal(0,1500,48000).astype("<i2")
        c=acoustics.Calibration()
        for _ in range(3):
            c.observe("A",quiet.tobytes())
            c.observe("B",noisy.tobytes())
        self.assertEqual(c.thresholds("A"),(320,520))
        self.assertEqual(c.thresholds("B"),(900,1400))
        c.expire(time.monotonic()+901)
        self.assertEqual(c.thresholds("A"),(420,520))
        track=acoustics.Playback("A",bytes(96000))
        tone=(5000*np.sin(np.arange(3840)*2*np.pi*1000/16000)).astype("<i2")
        self.assertFalse(track.interrupt(tone.tobytes()))
        self.assertTrue(track.interrupt(noisy[:3840].tobytes()))

    def test_short_filter_limits_mains_and_preserves_length(self):
        t=np.arange(6400)/16000
        voice=.08*np.sin(2*np.pi*280*t)
        clean=model.follow_signal(voice+.18*np.sin(2*np.pi*50*t))
        self.assertEqual(len(clean),len(t))
        spec=np.abs(np.fft.rfft(clean))
        self.assertLess(spec[20],.2*spec[112])
        with self.assertRaises(model.ShortSpeech):
            model.follow_signal(np.zeros_like(clean))

    def test_regression_window_and_temporary_habits(self):
        for result,ms in [(dict(text="",uncertain=True,engine="nano"),30),
                          (dict(text="Ja",engine="nano"),4001)]:
            row=optimizer.Record(time.monotonic(),1)
            for _ in range(3):
                row.observe(result,ms,"nano")
            self.assertTrue(row.paused)
        row=optimizer.Record(time.monotonic(),1)
        for tag in ("shorter","example","shorter"):
            row.feedback(tag)
        self.assertEqual(row.preference(),"shorter")
        row.feedback("correct")
        row.feedback("correct")
        self.assertTrue(row.paused)


class Flow(base.Rig,unittest.IsolatedAsyncioTestCase):
    talk=voice_dialog.ShortWindow.talk
    token=voice_dialog.ShortWindow.token

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay=.001
        self.bypass_signal()
        self.number=20
        self.ident=self.register(rights=["context","preferences"])
        self.person=next(self.h.vault.profiles(self.p))
        self.opt=self.h.optimizer
        self.key=(self.p,self.ident,"browser/0","a"*64)
        self.indices=[]
        self.tuned=None

    async def worker(self,op,body):
        if op=="stt-trial":
            self.indices.append(body[0])
            return sample()
        if op=="speaker-follow":
            return dict(model=model.FOLLOW_MODEL,frames=16,vector=base.vector().tolist())
        if op=="stt-nano":
            self.started.append(op)
            return self.tuned or dict(text=self.text,engine="nano")
        return await super().worker(op,body)

    async def level(self,n):
        r=await self.control("speechLevel",id=self.ident,level=n,consent=True)
        self.assertEqual(r.status,200)
        self.assertEqual(self.opt.levels(self.p,self.person),(n,n))

    async def post_sample(self,test,raw,mic="a"*64):
        headers={**self.origin,"X-B1-Challenge":test["token"],"X-B1-Input":mic}
        return await self.client.post("/api/speaker-sample",data=raw,headers=headers)

    async def test_paired_browser_never_dispatches_and_only_changes_one_input(self):
        self.assertEqual(self.opt.levels(self.p,self.person),(3,3))
        await self.level(2)
        test=await (await self.control("speechCompare",id=self.ident,consent=True)).json()
        with patch.object(commands,"dispatch",side_effect=AssertionError):
            for i,phrase in enumerate(experiment.BROWSER):
                self.assertEqual(test["phrase"],phrase)
                raw=base.block(i+1)[:16000 if i%2 else 96000]
                response=await self.post_sample(test,raw)
                self.assertEqual(response.status,200)
                test=await response.json()
        self.assertEqual(self.indices,list(range(12)))
        self.assertEqual(test["passed"],12)
        self.assertIsNone(self.h.enrollment)
        report=self.opt.report(self.p,self.person)["series"][0]
        self.assertEqual((report["recommended"],report["selected"]),("nano",""))
        self.assertNotIn(self.key[3],str(report))
        self.assertNotIn("Regenbogen",str(self.opt.records))
        await self.level(3)
        await self.arm("browser")
        self.assertEqual(await self.talk("Wie entsteht ein Regenbogen?"),"OK")
        self.assertEqual(self.started.count("stt-nano"),1)
        await self.talk("Wie entsteht ein Polarlicht?",mic="b"*64)
        self.assertEqual(self.started.count("stt-nano"),1)
        self.tuned=dict(text="",uncertain=True,conflict=True,engine="nano")
        self.assertEqual(await self.talk("Bestätige Ziel"),REPEAT)
        self.assertTrue(self.opt.records[self.key].paused)
        await self.talk("Welcher Berg ist am höchsten?")
        self.assertEqual(self.started.count("stt-nano"),2)
        self.assertEqual(self.started[-1],"stt")

    async def test_consent_clear_mid_trial_and_no_silent_promotion(self):
        for action,args in [("speechLevel",dict(level=4)),("speechLevel",dict(level=True,consent=True)),
                            ("speechCompare",{}),("speechCompare",dict(consent=True,code=""))]:
            self.assertEqual((await self.control(action,id=self.ident,**args)).status,403)
        await self.level(1)
        self.opt.finish(self.key,[sample() for _ in range(12)])
        self.assertFalse(self.opt.report(self.p,self.person)["series"][0]["recommended"])
        test=await (await self.control("speechCompare",id=self.ident,consent=True)).json()
        self.assertEqual((await self.post_sample(test,base.block(),"invalid")).status,422)
        await self.level(0)
        self.assertIsNone(self.h.enrollment)
        self.assertFalse(self.opt.records)
        self.assertEqual((await self.control("speechCompare",id=self.ident,consent=True)).status,403)
        await self.level(3)
        with patch.object(self.front.desk,"automation",False):
            self.assertEqual(self.opt.levels(self.p,self.person),(3,2))
        self.opt.finish(self.key,[sample() for _ in range(12)])
        self.opt.records[self.key].created-=optimizer.TTL
        self.assertFalse(self.opt.report(self.p,self.person)["series"])
        self.opt.record(self.key)
        self.assertEqual((await self.control("remove",id=self.ident)).status,200)
        self.assertFalse(self.opt.records)
        self.assertFalse(self.h.vault.db.execute("SELECT * FROM voice_optimization").fetchall())

    async def test_active_station_test_has_no_command_side_effects(self):
        await self.arm("device")
        async def start(source):
            return await self.control("speechRoom",source=source,id=self.ident,consent=True)
        self.assertEqual((await start("cam/diele")).status,403)
        self.assertEqual((await start("device")).status,200)
        with patch.object(commands,"dispatch",side_effect=AssertionError):
            for i in range(1,14):
                self.assertFalse(await self.h.hear("device",base.block(i),self.h.serial))
        status=await (await self.control("speechProgress")).json()
        self.assertEqual((status["count"],status["phrase"]),(12,""))
        self.assertEqual(self.indices,list(range(12,24)))
        self.assertIsNone(self.opt.records[(self.p,self.ident,"device","")].stats["nano"]["short"])
        self.assertEqual((await self.control("speechEnd")).status,200)
        self.assertIsNone(self.opt.room)

    async def test_late_result_cannot_revive_after_reset(self):
        await self.level(3)
        self.opt.finish(self.key,[sample() for _ in range(12)])
        event=asyncio.Event()
        async def pending(op,raw):
            event.set()
            await asyncio.sleep(.02)
            return dict(text="Ja",engine="nano")
        with patch.object(self.h,"worker",side_effect=pending):
            task=asyncio.create_task(self.opt.hear(self.key,self.person,b"x",lambda:None))
            await event.wait()
            self.opt.manage(self.p,"speechReset",dict(id=self.ident))
            with self.assertRaises(ValueError):
                await task
        self.assertFalse(self.opt.records)

    async def test_refinements_stay_local_require_history_and_obey_profile_limit(self):
        await self.level(4)
        await self.arm("browser")
        self.assertIn("Welchen Punkt",await self.talk("Ein konkretes Beispiel"))
        self.assertFalse(self.up.requests)
        await self.talk("Wie entsteht ein Stern?")
        await self.talk("Noch einfacher",follow=self.token())
        await self.talk("Mit einfachen Worten",follow=self.token())
        self.assertEqual(self.opt.records[self.key].preference(),"simpler")
        await self.talk("Wie funktioniert eine Uhr?")
        self.assertIn(dialog.GUIDANCE["simpler"],str(self.up.requests[-1]))
        await self.level(2)
        self.assertFalse(self.opt.records[self.key].corrections)
        await self.talk("Wie funktioniert ein Dynamo?")
        self.assertNotIn(dialog.GUIDANCE["simpler"],str(self.up.requests[-1]))
