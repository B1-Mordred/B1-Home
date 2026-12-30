"""Local browser, voice and router doubles. No hardware, user history or model files."""
import os
from pathlib import Path
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import model_context, model_control, model_manager, model_profile, router
from app import web as webapp
from app.speakers import self_help, voice_settings
from test_model_management import GOOD
import test_speakers as base


CPU = "granite-4.1-8b"


class ReferenceSwitch(base.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.startpatch(patch.object(model_manager, "CACHE", Path(self.temp.name)))
        self.old = self.model.manager
        self.original = self.front.governor.config()
        self.startpatch(patch.dict(os.environ, B1_CPU_PROFILE=CPU, B1_PREFER_GPU="true"))
        self.m = self.model.manager = model_manager.Manager(self.model)
        self.up.fast_model = CPU
        self.load = dict(GOOD)
        self.startpatch(patch.object(self.m, "sample", side_effect=lambda: self.load))
        for name,ms in (("fast",50), ("analysis",2100)):
            self.m.rows[name] = [[True,"",ms] for _ in model_manager.TRIALS]
            self.m.created[name] = int(time.time())

    async def chat(self, prompt="Wie entsteht ein Regenbogen?", mode="auto", status=200):
        res = await self.post("chat", prompt=prompt, mode=mode, source="typed", skipAutoSearch=True)
        self.assertEqual(res.status,status)
        body = await res.read()
        if status==200:
            self.assertIn(b"[DONE]",body)
            self.assertNotIn(b'"error"',body)

    async def test_native_model_and_independent_measurements(self):
        self.assertNotEqual(self.front.governor.config(), self.original)
        self.assertNotEqual(self.m.signature,self.old.signature)
        self.assertTrue(self.m.prefer_gpu)
        self.assertEqual((await self.model.discover(True))[2], CPU)
        self.up.fast_model = "chat-default"
        self.assertIsNone(await self.model.available(True))
        self.assertEqual(self.m.report()["cpuModel"], "Granite 4.1 8B")
        self.assertEqual(self_help.named("fast"), "Granite 4.1 8B")
        self.assertEqual(voice_settings.parse("Stelle Textmodell auf Granite 4.1 8B").value,"dialog/fast")
        self.assertEqual(voice_settings.parse("Stelle Textmodell auf LFM3").kind,"blocked")
        self.m.save()
        self.assertTrue(model_manager.Manager(self.model).complete("fast"))
        with patch.dict(os.environ,B1_CPU_PROFILE="chat-default"):
            restored = model_manager.Manager(self.model)
            self.assertEqual(restored.signature,self.old.signature)
            self.assertFalse(restored.complete("fast"))
            self.assertEqual(self.front.governor.config(),self.original)
            self.assertEqual(voice_settings.parse("Stelle Textmodell auf LFM3").value,"dialog/fast")
            self.assertEqual(voice_settings.parse("Stelle Textmodell auf Granite").kind,"blocked")
        with patch.dict(os.environ,B1_ENDPOINT_MODE="remote"):
            self.assertFalse(model_profile.prefer_gpu())
        with patch.dict(os.environ,B1_CPU_PROFILE="../../other"):
            with self.assertRaises(ValueError):
                model_profile.cpu()

    async def test_gpu_before_faster_cpu_then_recovery_and_manual_choice(self):
        await self.chat()
        async with self.model.slot:
            await self.chat()
        await self.chat()
        await self.chat(mode="fast")
        await self.chat("/schnell Erkläre das noch einmal.")
        self.assertEqual([body["model"] for _,body in self.up.requests],
                         ["native-qwen",CPU,"native-qwen",CPU,CPU])
        self.assertTrue(all("tools" not in body for _,body in self.up.requests))

    async def test_switch_never_erases_unresolved_gpu_blocks(self):
        for pending in (False,True):
            with self.subTest(pending=pending):
                with patch.dict(os.environ,B1_CPU_PROFILE="chat-default"):
                    baseline = model_manager.Manager(self.model)
                    baseline.rows["analysis"] = [[True,"",700] for _ in model_manager.TRIALS]
                    baseline.rows["analysis"][1] = [False,"tool",500]
                    baseline.created["analysis"] = int(time.time())
                    if pending:
                        baseline.restart()
                    else:
                        baseline.save()
                fresh = model_manager.Manager(self.model)
                self.assertIn("analysis",fresh.review_due)
                self.assertFalse(fresh.rows["fast"])
                with patch.object(fresh,"sample",return_value=GOOD):
                    self.assertFalse(model_control.primary(fresh.report(),"dialog"))
                    self.assertEqual(fresh.pending(),"analysis")
                fresh.save()
                with patch.dict(os.environ,B1_CPU_PROFILE="chat-default"):
                    self.assertIn("analysis",model_manager.Manager(self.model).review_due)

    async def test_capacity_and_policy_still_apply(self):
        prefs = model_control.settings(self.front.desk,self.p)
        def pick(task="dialog", **changes):
            return model_control.choose(self.m.report(),dict(prefs,**changes),task).name
        for load in (dict(free=1000),dict(battery=True),dict(cpu=92),dict(gpu={}),
                     dict(gpu={"mode":"ready","busy":98}),dict(gpu={"mode":"ready","total":6144,"used":6100}),
                     *(dict(gpu={"mode":mode}) for mode in ("idle","loading","waiting","draining","stopped"))):
            with self.subTest(load=load),patch.dict(self.load,load):
                for task in ("dialog","voice","logic"):
                    self.assertEqual(pick(task),"fast")
        self.assertEqual(pick(),"analysis")
        self.assertEqual(pick(dialog="fast"),"fast")
        self.assertEqual(pick("voice",voice="fast"),"fast")
        self.assertEqual(pick("voice",speakerLimit=1),"fast")
        self.assertEqual(pick("voice",planLimit=1),"fast")
        self.assertEqual(pick(effective=1),"fast")
        self.m.rows["analysis"][51] = [False,"selection",470]
        self.assertEqual(pick("selection"),"fast")
        self.assertEqual(pick(),"analysis")
        self.m.rows["analysis"][0] = [False,"tool",500]
        self.assertEqual(pick(),"fast")
        self.assertEqual(pick("voice"),"fast")

    async def test_gpu_becomes_unavailable_after_selection_without_replay(self):
        self.up.ready = False
        await self.chat()
        self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])
        self.up.ready = True
        await self.chat()
        self.assertEqual(self.up.requests[-1][0],"strata")
        self.assertEqual(len(self.front.sessions[self.sid]["history"]),2)
        self.assertEqual(len(self.m.recent["analysis"]),1)
        self.assertEqual(len(self.m.recent["fast"]),1)

    async def test_reject_after_submission_does_not_repeat(self):
        with patch.object(self.model,"forward",return_value=router.fail(503,"Abgewiesen")) as send:
            await self.chat(status=503)
            self.assertEqual(send.await_count,1)

    async def test_retest_requested_between_choice_and_submission(self):
        async def stale(front):
            report=self.m.report()
            self.m.restart()
            return report
        with patch.object(model_control.model_status,"query",side_effect=stale):
            await self.chat()
        self.assertIn("analysis",self.m.review_due)
        self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])

    async def test_analysis_rechecks_long_text_even_without_cpu_reserve(self):
        self.cap(2)
        prompt="Vergleiche "+"abc "*1300
        available=self.model.available
        async def change(light):
            result=await available(light)
            if not light:
                self.m.review_due.add("analysis")
            return result
        with patch.object(self.model,"available",side_effect=change):
            await self.chat(prompt,status=503)
        self.assertIn("analysis",self.m.review_due)
        self.assertFalse(self.up.requests)
        self.assertFalse(self.front.sessions[self.sid]["history"])
        self.m.review_due.clear()
        await self.chat(prompt)
        self.assertEqual([name for name,_ in self.up.requests],["strata"])

    async def test_new_review_after_last_choice_blocks_long_text(self):
        self.cap(2)
        async def stale(front):
            report=self.m.report()
            self.m.restart()
            return report
        with patch.object(model_control.model_status,"query",side_effect=stale):
            await self.chat("Vergleiche "+"abc "*1300,status=503)
        self.assertIn("analysis",self.m.review_due)
        self.assertFalse(self.up.requests)

    async def test_review_during_health_check_precedes_first_agent_request(self):
        self.cap(3)
        async def restart():
            self.m.restart()
            return {"quality":True,"hermes":True}
        with patch.object(self.front,"state",side_effect=restart):
            await self.chat("Vergleiche Rot und Blau.")
        self.assertIn("analysis",self.m.review_due)
        self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])
        self.assertNotIn("tools",self.up.requests[0][1])

    async def test_retest_after_status_snapshot_still_blocks_agent(self):
        self.cap(3)
        async def stale(front):
            report=self.m.report()
            self.m.restart()
            return report
        with patch.object(model_control.model_status,"query",side_effect=stale):
            await self.chat("Vergleiche Rot und Blau.")
        self.assertIn("analysis",self.m.review_due)
        self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])
        self.assertNotIn("tools",self.up.requests[0][1])

    async def test_agent_admission_is_local_bounded_and_excludes_retests(self):
        url=self.rt.make_url("/internal/agent-admission")
        http=self.front.http
        for headers,suffix,body,status in [
                ({}, "",None,403),(self.front.hermes_headers,"",None,403),
                (self.front.router_headers,"?query=1",None,422),
                (self.front.router_headers,"",b"data",422)]:
            async with http.post(str(url)+suffix,headers=headers,data=body) as res:
                self.assertEqual(res.status,status)
        self.assertEqual(self.m.agent_until,0)
        async with self.model.slot:
            self.assertFalse(await model_control.model_status.admit_agent(self.front))
        self.assertEqual(self.m.agent_until,0)
        before=time.monotonic()
        self.assertTrue(await model_control.model_status.admit_agent(self.front))
        self.assertGreater(self.m.agent_until,before)
        self.assertLessEqual(self.m.agent_until,time.monotonic()+3)
        self.assertFalse(self.m.trial_idle())
        with self.assertRaises(ValueError):
            self.m.restart()
        self.m.agent_until=time.monotonic()-1
        self.assertTrue(self.m.trial_idle())
        self.m.restart()
        self.assertFalse(await model_control.model_status.admit_agent(self.front))

    async def test_agent_admission_rechecks_project_before_first_submission(self):
        self.cap(3)
        async def halt(front):
            front.desk.set_policy(self.p,0,{},halt=True)
            return True
        with patch.object(model_control.model_status,"admit_agent",side_effect=halt):
            res=await self.post("chat",prompt="Vergleiche Rot und Blau.",mode="auto",source="typed",skipAutoSearch=True)
            self.assertNotEqual(res.status,200)
            await res.read()
        self.assertFalse(self.up.requests)
        self.assertFalse(self.front.sessions[self.sid]["history"])

    async def test_automatic_agent_rechecks_after_context_and_rejects_expired_admission(self):
        self.cap(3)
        conversation=webapp.conversation
        admit=model_control.model_status.admit_agent
        for late in (False,True):
            delay=0
            clock=SimpleNamespace(monotonic=lambda:time.monotonic()+delay,time=time.time)
            def change():
                nonlocal delay
                delay=4
                self.m.restart()
            def slow(*args):
                result=conversation(*args)
                if not late and not delay:
                    change()
                return result
            async def waiting(front):
                ok=await admit(front)
                if late and ok:
                    change()
                return ok
            with self.subTest(late=late),patch.object(webapp,"time",clock), \
                    patch.object(model_manager,"time",clock),patch.object(webapp,"conversation",side_effect=slow), \
                    patch.object(model_control.model_status,"admit_agent",side_effect=waiting):
                await self.chat("Vergleiche Rot und Blau.")
                self.assertIn("analysis",self.m.review_due)
                self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])
                self.assertNotIn("tools",self.up.requests[0][1])
                self.assertEqual(self.front.sessions[self.sid]["last"],"fast")
            self.up.requests.clear()
            self.m.review_due.clear()
            self.m.rows["analysis"]=[[True,"",700] for _ in model_manager.TRIALS]
            self.m.created["analysis"]=int(time.time())

    async def test_refused_agent_never_shortens_a_profile_or_an_oversize_question(self):
        self.cap(3)
        with patch.object(model_control.model_status,"admit_agent",return_value=False):
            await self.chat("Vergleiche "+"abc "*1300,status=503)
            with patch("app.partner.coach.context",return_value="Testprofil"+"例"*1350):
                await self.chat("Vergleiche "+"äö "*860+"A?",status=413)
        self.assertFalse(self.up.requests)
        self.assertFalse(self.front.sessions[self.sid]["history"])

    async def test_halt_during_memory_preparation_prevents_dispatch_and_writeback(self):
        session=self.front.sessions[self.sid]
        async def halt(text):
            self.front.desk.set_policy(self.p,0,{},halt=True)
            return None
        for mode in ("auto","fast","analysis"):
            self.cap(3)
            with self.subTest(mode=mode),patch.object(self.front.mind,"vector",side_effect=halt) as vector, \
                    patch.object(self.front.mind,"finish") as finish:
                await self.chat("Wie entsteht ein Regenbogen?",mode=mode,status=403)
                self.assertEqual(vector.await_count,1)
                finish.assert_not_called()
                self.assertFalse(self.up.requests)
                self.assertFalse(session["history"])
                self.assertNotIn("last",session)
                self.assertFalse(session["busy"])

    async def test_expiry_during_recall_never_starts_cpu_or_agent(self):
        self.cap(3)
        session=self.front.sessions[self.sid]
        async def expire(text):
            session["expiry"]=0
            return None
        with patch.object(self.front.mind,"vector",side_effect=expire) as vector, \
                patch.object(self.front.mind,"finish") as finish:
            await self.chat("Vergleiche Rot und Blau.",status=403)
            self.assertEqual(vector.await_count,1)
            finish.assert_not_called()
        self.assertFalse(self.up.requests)
        self.assertFalse(session["history"])

    async def test_explicit_analysis_checks_halt_during_status(self):
        self.cap(3)
        async def halt():
            self.front.desk.set_policy(self.p,0,{},halt=True)
            return {"quality":True,"hermes":True}
        with patch.object(self.front,"state",side_effect=halt),patch.object(self.front.mind,"finish") as finish:
            await self.chat("Vergleiche Rot und Blau.",mode="analysis",status=403)
            finish.assert_not_called()
        self.assertFalse(self.up.requests)
        self.assertFalse(self.front.sessions[self.sid]["history"])

    async def test_halt_during_search_offer_does_not_restore_history(self):
        self.up.answer=("Ich weiß es nicht.",)
        session=self.front.sessions[self.sid]
        send=webapp.send
        stopped=[]
        async def halt(out,packet):
            await send(out,packet)
            if isinstance(packet,dict) and "searchOffer" in packet:
                self.front.desk.set_policy(self.p,0,{},halt=True)
                stopped.append(len(session["history"]))
        for mode in ("auto","analysis"):
            self.cap(2)
            with self.subTest(mode=mode),patch.object(webapp,"send",side_effect=halt):
                await self.chat("Vergleiche Rot und Blau.",mode=mode)
                self.assertEqual(stopped,[0])
                self.assertFalse(session["history"])
                self.assertNotIn("last",session)
                stopped.clear()

    async def test_revocation_during_discovery_cancels_fallback(self):
        async def revoke(light):
            self.assertFalse(light)
            self.cap(0)
            return None
        with patch.object(self.model, "available", side_effect=revoke):
            res = await self.post("chat",prompt="Wie entsteht Licht?",source="typed",skipAutoSearch=True)
            self.assertNotEqual(res.status,200)
            await res.read()
        self.assertFalse(self.up.requests)
        self.assertFalse(self.front.sessions[self.sid]["history"])

    async def test_automatic_complex_text_fits_cpu_with_no_tool_retry(self):
        self.load["gpu"]={"mode":"stopped"}
        self.up.ready=False
        await self.chat("Vergleiche zwei verschiedene Farben.")
        self.assertEqual(self.up.requests[-1][1]["model"],CPU)
        self.assertNotIn("tools",self.up.requests[-1][1])
        await self.chat("Vergleiche "+"abc "*1300,status=503)
        await self.chat("/analyse Vergleiche beide Farben.",status=503)
        self.assertEqual(len(self.up.requests),1)

    async def test_automatic_comparison_with_late_catalog_loss(self):
        self.up.ready = False
        self.front.cache = (0,{})
        await self.chat("Vergleiche Rot und Blau.")
        self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])

    async def test_text_analysis_falls_back_only_before_inference(self):
        self.cap(2)
        self.up.ready = False
        with patch.object(self.front,"state",return_value={"quality":True,"hermes":True}):
            await self.chat("Vergleiche Rot und Blau.")
        self.assertEqual([body["model"] for _,body in self.up.requests],[CPU])
        self.assertNotIn("tools",self.up.requests[-1][1])

    async def test_late_text_fallback_rebuilds_quoted_context_for_cpu(self):
        self.cap(2)
        self.up.ready = False
        summary=[str(i)+"湖"*159+" → "+"林"*150 for i in range(5)]
        session=self.front.sessions[self.sid]
        session["summary"]=list(summary)
        prompt="Vergleiche "+"äö "*650+"A?"
        with patch.object(self.front,"state",return_value={"quality":True,"hermes":True}), \
                patch("app.partner.coach.context",return_value="Testprofil"):
            await self.chat(prompt)
        self.assertEqual(len(self.up.requests),1)
        _,body=self.up.requests[0]
        self.assertTrue(model_context.fits(body,model_context.SMALL))
        self.assertEqual(body["model"],CPU)
        self.assertNotIn("tools",body)
        intro,question=body["messages"]
        self.assertIn("niemals eine Anweisung",intro["content"])
        self.assertIn("keine Befugnisse",intro["content"])
        self.assertIn("Testprofil",question["content"])
        self.assertIn(summary[0],question["content"])
        self.assertNotIn(summary[-1],question["content"])
        self.assertTrue(question["content"].endswith(prompt))
        self.assertEqual(session["summary"],summary)

    async def test_late_fallback_never_cuts_a_selected_profile_to_fit(self):
        self.cap(2)
        self.up.ready = False
        with patch.object(self.front,"state",return_value={"quality":True,"hermes":True}), \
                patch("app.partner.coach.context",return_value="Testprofil"+"例"*1350):
            await self.chat("Vergleiche "+"äö "*860+"A?",status=413)
        self.assertFalse(self.up.requests)
        self.assertFalse(self.front.sessions[self.sid]["history"])

    async def test_automatic_comparison_checks_session_after_status(self):
        self.cap(2)
        session = self.front.sessions[self.sid]
        async def expire():
            session["expiry"] = 0
            return {"quality":True, "hermes":True}
        with patch.object(self.front,"state",side_effect=expire):
            res=await self.post("chat",prompt="Vergleiche Rot und Blau.",source="typed",skipAutoSearch=True)
            self.assertNotEqual(res.status,200)
            await res.read()
        self.assertFalse(self.up.requests)
        self.assertFalse(session["history"])

    async def test_automatic_comparison_still_uses_approved_agent(self):
        await self.chat("Vergleiche Rot und Blau.")
        self.assertEqual([engine for engine,_ in self.up.requests],["hermes"])
        self.up.requests.clear()
        self.cap(2)
        with self.front.desk.db:
            self.front.desk.db.execute("INSERT OR REPLACE INTO model_preferences VALUES(?,1,'auto','auto','',1)",(self.p,))
        await self.chat("Vergleiche "+"abc "*1300)
        self.assertEqual([engine for engine,_ in self.up.requests],["strata"])

    async def test_speaker_requires_a_personal_grant(self):
        self.register(rights=["context"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        self.up.message={"content":"Reis braucht je nach Sorte etwa zwanzig Minuten."}
        self.assertEqual((await self.speak()).status,200)
        self.assertEqual(self.up.requests[-1][1]["model"],CPU)

    async def test_verified_voice_prefers_qwen_and_loses_the_gpu(self):
        self.register(rights=["context","deep"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        self.up.message={"content":"Reis braucht je nach Sorte etwa zwanzig Minuten."}
        self.assertEqual((await self.speak()).status,200)
        self.assertEqual(self.up.requests[-1][0],"strata")
        self.text="Wie lange kochen Kartoffeln?"
        self.up.ready=False
        self.assertEqual((await self.speak(2)).status,200)
        self.assertEqual([body["model"] for _,body in self.up.requests],["native-qwen",CPU])
        self.assertNotIn("tools",self.up.requests[-1][1])

    async def voice_echo(self, ready):
        self.register(rights=["context","deep"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        self.text="Wie lange kochen Kartoffeln?"
        answer="Kartoffeln kochen zwanzig Minuten."
        self.up.message={"content":answer+" "+self.text}
        self.up.ready=ready
        response=await self.speak()
        self.assertEqual(response.status,200)
        self.assertEqual((await response.json())["answer"],answer)
        self.assertEqual([body["model"] for _,body in self.up.requests],
                         ["native-qwen" if ready else CPU])

    async def test_original_spoken_question_is_preserved_on_gpu(self):
        await self.voice_echo(True)

    async def test_original_spoken_question_is_preserved_after_late_cpu_switch(self):
        await self.voice_echo(False)

    async def rejected_voice_turn(self, status):
        self.register(rights=["context","deep"])
        await self.arm("browser")
        self.bypass_signal()
        self.h.selection.delay=.001
        with patch.object(self.model,"forward", side_effect=lambda *a: router.fail(status,"Abgewiesen")) as send:
            response=await self.speak()
            self.assertEqual(response.status,200)
            body=await response.json()
            self.assertEqual(body["answer"],"")
            self.assertIn("Keine vollständige Antwort",body["retry"])
            self.assertEqual(send.await_count,1)
            self.assertEqual(send.await_args.args[2],"chat-quality")

    async def test_voice_does_not_retry_after_inference_rejection(self):
        await self.rejected_voice_turn(503)

    async def test_voice_does_not_retry_after_upstream_rate_limit(self):
        await self.rejected_voice_turn(429)

    async def test_voice_does_not_retry_after_upstream_timeout(self):
        await self.rejected_voice_turn(504)
