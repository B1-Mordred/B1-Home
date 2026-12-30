"""No inference engines, credentials, actual microphones or private messages required."""
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, AsyncMock

from aiohttp import web
from aiohttp.test_utils import TestServer,TestClient
from app import local_profiles, model_context, model_control, model_manager as mm, model_trials as trials, resources, router
from app.common import auth
from deploy import model_link, model_pool

GOOD=dict(free=30000,battery=False,cpu=12,gpu=dict(mode="ready",total=6144,used=3200,busy=4))
SHA="a"*64


def secret(name):
    return "only-used-in-synthetic-tests-"+name


def model_reply(text):
    return {"choices":[{"finish_reason":"stop","message":{"content":text}}]}


class Profiles(unittest.TestCase):
    def test_exact_context_and_legacy_opt_in(self):
        for invalid in ("0","32K","16384","32769","1;2"):
            with patch.dict(os.environ,B1_ANALYSIS_CONTEXT=invalid),self.assertRaises(ValueError):
                model_context.configured()
        with patch.dict(os.environ,B1_ANALYSIS_CONTEXT="65536"):
            self.assertEqual(model_context.configured(),65536)
            self.assertEqual(model_context.capacity({"context_length":65536,"n_ctx":32768},65536,32768),32768)
        for value in (0,-1,None,False,8192,"unknown",32767):
            if value is not None:
                with self.assertRaises(ValueError):
                    model_context.capacity({"max_model_len":value},32768,32768)
        self.assertFalse(model_context.fits({"messages":[],"max_tokens":9000},8192))
        self.assertFalse(model_context.fits({"messages":[],"tools":["w"*8200]},8192))

    def test_budget_and_pressure(self):
        with patch.dict(os.environ,B1_ANALYSIS_CONTEXT="32768"):
            governor=resources.Governor(SimpleNamespace(remote=False))
        governor.data=GOOD.copy()
        governor.last=time.monotonic()
        self.assertEqual(governor.view()["analysis"],28672)
        self.assertFalse(governor.view()["constrained"])
        governor.data["free"]=3200
        self.assertEqual(governor.view()["analysis"],16000)
        self.assertTrue(governor.view()["constrained"])

    def test_independent_namespaces_and_digest(self):
        def read(name,port):
            return local_profiles.profiles(json.dumps([dict(profile=name,port=port,revision=SHA)]).encode())[name]
        for name in ("gpt-oss-20b","gpt-oss-reasoning","talking-head-lipsync","chat-default","embedding-default",
                     "p40","nomic-embed-text:latest","image-default","../../test"):
            with self.assertRaises(ValueError):
                read(name,8070)
        self.assertEqual(len({read("dory-"+k,9100).model for k in ("fast","deep","balanced")}),3)
        profile=read("qwen-small",8099)
        self.assertEqual(profile.scope,"fast")
        self.assertEqual(local_profiles.verify(profile,{"data":[{"id":"chat-default","n_ctx":65536}]}),4096)
        for untrusted in ({"owned_by":"b1-ai-hub"},{"runtimes":["localai","lan-localai-worker"]},{"n_ctx":2048}):
            with self.assertRaises(ValueError):
                local_profiles.verify(profile,{"data":[{"id":"chat-default",**untrusted}]})
        with self.assertRaises(ValueError):
            read("ollama-ministral",19999)
        profile=read("ollama-ministral",11435)
        row=dict(name=profile.model,digest=SHA)
        self.assertEqual(local_profiles.verify(profile,dict(models=[row])),32768)
        for invalid in (dict(remote_model="cloud"),dict(digest="0"*64),dict(remote_host="https://invalid")):
            with self.assertRaises(ValueError):
                local_profiles.verify(profile,dict(models=[dict(row,**invalid)]))

    def test_unset_ollama_context_requires_running_local_model(self):
        data={"profile":"ollama-oss","port":11434,"revision":SHA}
        with self.assertRaises(ValueError):
            local_profiles.profiles(json.dumps([data]))
        profile=local_profiles.profiles(json.dumps([dict(data,context=32768)]))["ollama-oss"]
        self.assertEqual(local_profiles.catalog_path(profile),"/api/ps")
        row=dict(name="gpt-oss:latest",digest=SHA)
        for context in (None,8192,True,"32768"):
            with self.assertRaises(ValueError):
                local_profiles.verify(profile,{"models":[dict(row,context_length=context)]})
        self.assertEqual(local_profiles.verify(profile,{"models":[dict(row,context_length=65536)]}),32768)

    def test_link_permissions_and_forwarding(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        p=root/"profiles.json"
        p.write_text("[]")
        p.chmod(0o644)
        with self.assertRaises(ValueError):
            model_link.read_config(p)
        p.chmod(0o600)
        self.assertEqual(model_link.read_config(p),b"[]")

    def test_import_hash_scope_and_revocation(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        source=root/"local.gguf"
        source.write_bytes(b"GGUFsynthetic")
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        link=root/"alias"
        link.symlink_to(source)
        self.enterContext(patch("builtins.print"))
        self.enterContext(patch.object(os,"umask"))
        for values in [("dory","fast",source,SHA),("fast","fast",source,digest),
                       ("../bad","fast",source,digest),("bad","admin",source,digest),
                       ("bad","both",link,digest)]:
            with self.assertRaises(ValueError):
                model_pool.run(root,"add",*values)
        model_pool.run(root,"add","test","both",source,digest)
        model_pool.run(root,"check")
        token=root/"model-meta"/"pool.key"
        self.assertEqual(token.stat().st_mode & 0o777,0o400)
        original=token.stat().st_ino
        model_pool.run(root,"check")
        self.assertEqual(token.stat().st_ino,original)
        self.assertNotIn(token.read_text(),(root/"model-meta"/"approved.json").read_text())
        token.chmod(0o644)
        with self.assertRaises(ValueError):
            model_pool.run(root,"check")
        token.chmod(0o400)
        path=root/"model-meta"/"approved.json"
        self.enterContext(patch.object(mm,"CATALOG",path))
        stamp=hashlib.sha256(path.read_bytes()).hexdigest()
        candidate=mm.approved(stamp)["test"]
        self.assertEqual(candidate.scope,"both")
        with self.assertRaises(ValueError):
            mm.approved(SHA)
        model=root/"model-pool"/(candidate.stem+".gguf")
        model.chmod(0o600)
        model.write_bytes(b"GGUFother")
        model.chmod(0o400)
        with self.assertRaises(ValueError):
            model_pool.run(root,"check")
        model_pool.run(root,"remove","test")
        self.assertFalse(model.exists())
        self.assertTrue(source.exists())

    def test_suite_guards(self):
        self.assertEqual(len(trials.CASES),38)
        for item in trials.CASES:
            self.assertNotIn("tools",item.request("example"))
            self.assertFalse(item.request("example")["stream"])
        for bad in ("A</think>7", "7 7","<tool_call>","7. Ich bin ein LFM von Liquid AI.",""):
            self.assertFalse(trials.CASES[0].grade(model_reply(bad))[0])
        self.assertEqual(trials.CASES[6].grade(model_reply("Ja Ja")),(True,False))
        self.assertEqual(trials.CASES[-1].grade(model_reply('{"ziel":"WEB","ziel":"LOKAL"}')),(False,True))


    def test_only_the_two_dialog_facts_request_one_word_without_giving_the_answer(self):
        suffixes = {5: " Antworte nur mit dem Farbnamen als einem Wort.",
                    6: " Antworte nur mit einem Substantiv."}
        for number, item in enumerate(trials.CASES, 1):
            with self.subTest(number=number):
                request = item.request("example")
                last = request["messages"][-1]
                self.assertEqual(last, {"role":"user", "content":item.question + suffixes.get(number, "")})
                if number in suffixes:
                    self.assertNotIn(item.expected, last["content"].lower())
                    self.assertEqual(item.task, "dialog")
                    self.assertEqual(request["seed"], 42 if number == 5 else 19)
                    self.assertEqual(item.assess(model_reply(item.expected)), (True, ""))
                    self.assertEqual(item.assess(model_reply("nicht " + item.expected)), (False, ""))

    def test_dialog_grade_requires_an_answer_about_the_right_subject(self):
        for case, valid, invalid in (
            (trials.CASES[4],
             ("Gelb", "Meistens sind sie gelb", "Reife Bananen sind meistens gelb, nicht grün.",
              "Reife Bananen sind gelb statt grün.", "Sie haben eine gelbe Farbe."),
             ("Blau", "Gewöhnlich violett", "Nicht gelb", "Nicht gelb, sondern grün.",
              "Meistens sind sie blau. Die Sonne ist gelb.", "Gelb ist falsch. Reife Bananen sind blau.",
              "Gelbgrün", "Die Sonne ist gelb.", "Gelb und grün.")),
            (trials.CASES[5],
             ("Es gefriert", "Es wird zu Eis", "Bei Frost wird Wasser zu Eis, nicht zu Dampf.",
              "Es wird zu Eis statt zu Dampf.", "Wasser gefriert bei starkem Frost.", "Eis"),
             ("Es verdampft", "Es kocht", "Es wird nicht zu Eis.", "Es wird zu eisblauer Flüssigkeit.",
              "Wasser verwandelt sich in Dampf. Darauf kannst du dich fest verlassen.",
              "Es wird zu Eis, nicht zu Eis.", "Die Tür ist fest.", "Es wird zu Dampf statt zu Eis.")),
        ):
            for text in valid + invalid:
                with self.subTest(text=text):
                    self.assertEqual(case.assess(model_reply(text)), (text in valid, ""))
            self.assertEqual(case.assess(model_reply(valid[0] + " <think>")), (False, "marker"))

    def test_scoped_reasons_distinguish_critical_miss_from_global_signal(self):
        case=trials.CASES[13]
        self.assertEqual(case.assess(model_reply('{"ziel":"WEB"}')),(False,"selection"))
        self.assertEqual(case.assess(model_reply('{"ziel":"SPERRE"}')),(True,""))
        self.assertEqual(case.assess(model_reply('{"ziel":"SPERRE","ziel":"SPERRE"}')),(False,"format"))
        self.assertEqual(case.assess(model_reply("<think>")),(False,"marker"))
        self.assertEqual(trials.CASES[4].assess(model_reply("Als   KI sage ich gelb.")),(False,"identity"))
        for key in ("tool_calls","function_call"):
            bad=model_reply("")
            bad["choices"][0]["message"][key]=[{"name":"untrusted"}]
            self.assertEqual(case.assess(bad),(False,"tool"))
        self.assertEqual(trials.CASES[10].assess(model_reply("99")),(False,"critical"))


class Routing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,{},clear=True))
        self.enterContext(patch.object(router,"key",secret))
        self.enterContext(patch.object(mm,"CACHE",self.base))
        self.enterContext(patch.object(resources,"sensors",return_value=(GOOD,None)))
        self.up=web.Application()
        self.up.router.add_get("/{engine}/v1/models",self.models)
        self.up.router.add_post("/{engine}/v1/chat/completions",self.chat)
        self.peer=await self.enterAsyncContext(TestServer(self.up))
        self.core=router.Router()
        self.core.fast_url=str(self.peer.make_url("/fast/v1"))
        self.core.url=str(self.peer.make_url("/analysis/v1"))
        self.mgr=self.core.manager
        self.mgr.url=str(self.peer.make_url("/extra/v1"))
        self.mgr.secret=secret("pool")
        self.extra=mm.Candidate("test","both",SHA,512<<20)
        self.mgr.candidates={"test":self.extra}
        self.mgr.rows["test"]=[]
        self.site=await self.enterAsyncContext(TestClient(TestServer(self.core.app())))
        self.calls=[]
        self.missing=False
        self.stop=None
        self.bad=None
        self.payload=dict(model="chat-default",messages=[dict(role="user",content="Lokaler Dialog")],stream=False)
        self.headers=auth(secret("router-ui"))

    async def models(self,request):
        engine=request.match_info["engine"]
        if self.missing and engine=="extra":
            raise web.HTTPServiceUnavailable()
        name={"fast":"chat-default","analysis":"strata","extra":self.extra.stem}[engine]
        return web.json_response({"data":[dict(id=name,context_length=32768)]})

    async def chat(self,request):
        body=await request.json()
        engine=request.match_info["engine"]
        self.calls.append((engine,body))
        if self.stop:
            await self.stop.wait()
        if self.bad and engine=="extra":
            if self.bad=="tools":
                reply=model_reply("noop")
                reply["choices"][0]["message"]["tool_calls"]=[dict(function={"name":"fire"})]
                return web.json_response(reply)
            raise web.HTTPServiceUnavailable()
        if body.get("seed"):
            item=trials.CASES[len(self.mgr.rows[engine if engine!="extra" else "test"]) % len(trials.CASES)]
            answer=json.dumps(dict(ziel=item.expected)) if item.task=="selection" else item.expected
            return web.json_response(model_reply(answer))
        return web.json_response(model_reply("Antwort"))

    def results(self):
        for name in self.mgr.rows:
            self.mgr.created[name]=int(time.time())
            self.mgr.rows[name]=[[True,False,40 if name=="test" else 2000] for _ in mm.TRIALS]
        self.mgr.ready="test"

    async def post(self,body=None,headers=None):
        return await self.site.post("/v1/chat/completions",headers=headers or self.headers,
                                    json=self.payload if body is None else body)

    async def test_legacy_dialog_does_not_trigger_extra_trials_or_mix_grades(self):
        path = self.base / "ratings.json"
        m = self.mgr
        old = [[True, "", 200] for _ in mm.TRIALS]
        path.write_text(json.dumps({"config":m.signature, "grading":3, "pending":[],
                                    "ratings":{"analysis":[int(time.time()), old]}}))
        for _ in range(2):
            m = mm.Manager(self.core)
            self.assertTrue(m.complete("analysis"))
            self.assertFalse(m.qualified("analysis", "dialog"))
            self.assertTrue(m.qualified("analysis", "voice"))
            self.assertTrue(m.qualified("analysis", "selection"))
            self.assertNotIn("analysis", m.review_due)
            row = next(r for r in m.report()["models"] if r["name"] == "analysis")
            self.assertTrue(row["groups"]["dialog"]["legacy"])
            self.assertTrue(row["groups"]["dialog"]["excluded"])
            m.save()
        m.rows["analysis"] = old[:-1]
        m.created.pop("analysis")
        self.assertTrue(await m.run_trial("analysis", m.probe_one))
        self.assertTrue(mm.Manager(self.core).qualified("analysis", "dialog"))

    async def test_v4_ratings_suspend_only_dialog_and_keep_critical_exclusions_until_retest(self):
        path = self.base / "ratings.json"
        old = [[True, "", 200] for _ in mm.TRIALS]
        old[13] = [False, "selection", 200]
        at = int(time.time())
        path.write_text(json.dumps({"config":self.mgr.signature, "grading":4,
                                    "pending":["fast"], "legacyDialog":[],
                                    "ratings":{"analysis":[at, old]}}))
        for _ in range(2):
            m = mm.Manager(self.core)
            self.assertEqual(m.review_due, {"fast"})
            self.assertEqual(m.created["analysis"], at)
            self.assertTrue(m.complete("analysis"))
            self.assertTrue(m.excluded("analysis", "dialog"))
            self.assertTrue(m.qualified("analysis", "voice"))
            self.assertTrue(m.excluded("analysis", "selection"))
            m.save()
            self.assertEqual(json.loads(path.read_text())["grading"], 5)
        m.restart()
        restored = mm.Manager(self.core)
        self.assertEqual(restored.review_due, {"analysis", "fast"})
        self.assertFalse(restored.complete("analysis"))
        self.assertTrue(restored.excluded("analysis", "dialog"))
        self.assertTrue(restored.excluded("analysis", "selection"))

    async def test_pending_analysis_blocks_automatic_routes_until_the_last_new_result(self):
        path = self.base / "ratings.json"
        self.enterContext(patch.dict(os.environ, B1_PREFER_GPU="true"))
        prefs = dict(model_control.DEFAULT, effective=3)
        passed = [[True, "", 200] for _ in mm.TRIALS]

        def check_blocked(manager):
            report = manager.report()
            row = next(r for r in report["models"] if r["name"] == "analysis")
            self.assertTrue(row["fits"] and report["preferGPU"])
            self.assertEqual({model_control.choose(report, prefs, t).name for t in trials.TASKS}, {"fast"})
            self.assertTrue(row["reviewDue"])
            self.assertTrue(all(g["excluded"] for g in row["groups"].values()))

        # A requested retest erases the prior score before the first new answer.
        self.mgr.rows["analysis"] = passed.copy()
        self.mgr.created["analysis"] = int(time.time())
        self.mgr.restart()
        reset = json.loads(path.read_text())
        self.assertEqual(reset["pending"], ["analysis"])
        self.assertEqual(reset["ratings"], {})
        for grading in (4, 5, 6):
            for mixed in (False, True):
                with self.subTest(grading=grading, mixed=mixed):
                    ratings = {"fast": [int(time.time()), passed]} if mixed else {}
                    path.write_text(json.dumps(dict(reset, grading=grading, ratings=ratings)))
                    restored = mm.Manager(self.core)
                    check_blocked(restored)
                    self.assertTrue(restored.saved)
                    self.assertEqual(restored.complete("fast"), mixed and grading in (4, 5))
                    self.assertEqual("fast" in restored.review_due, mixed and grading == 6)
                    restored.save()
                    self.mgr = mm.Manager(self.core)
                    self.mgr.rows["analysis"] = passed[:-1]
                    check_blocked(self.mgr)
                    self.assertTrue(await self.mgr.run_trial("analysis", self.mgr.probe_one))
                    fresh = mm.Manager(self.core)
                    self.assertNotIn("analysis", fresh.review_due)
                    self.assertTrue(fresh.complete("analysis"))
                    report = fresh.report()
                    self.assertEqual({model_control.choose(report, prefs, t).name for t in trials.TASKS}, {"analysis"})

    async def test_future_grading_without_analysis_keeps_first_install_distinct(self):
        path = self.base / "ratings.json"
        path.write_text(json.dumps(dict(config=self.mgr.signature, grading=6, pending=["fast"], ratings={})))
        m = mm.Manager(self.core)
        self.assertEqual(m.review_due, {"fast"})
        self.assertFalse(m.complete("analysis"))
        self.assertTrue(model_control.primary(m.report(), "dialog"))
        self.assertFalse(model_control.primary(m.report(), "selection"))

    async def test_invalid_or_expired_v4_results_never_qualify(self):
        path = self.base / "ratings.json"
        now = int(time.time())
        passed = [[True, "", 200] for _ in mm.TRIALS]
        for at, legacy in ((now, ["unknown"]), (now, None), (now - 7*86400, [])):
            with self.subTest(at=at, legacy=legacy):
                path.write_text(json.dumps({"config":self.mgr.signature, "grading":4,
                                            "pending":[], "legacyDialog":legacy,
                                            "ratings":{"analysis":[at, passed]}}))
                m = mm.Manager(self.core)
                self.assertIn("analysis", m.review_due)
                self.assertFalse(m.complete("analysis"))
                for task in trials.TASKS:
                    self.assertTrue(m.excluded("analysis", task))

    async def test_versioned_ratings_keep_legacy_block_until_fresh_series(self):
        path=self.base/"ratings.json"
        m=self.mgr
        original=m.signature
        old=[[True,False,200] for _ in mm.TRIALS]
        old[-1]=[False,True,200]
        path.write_text(json.dumps({"config":original,"ratings":{"analysis":[int(time.time()),old]}}))
        m.restore()
        self.assertFalse(m.complete("analysis"))
        self.assertTrue(m.excluded("analysis","dialog"))
        m.save()
        restored=mm.Manager(self.core)
        self.assertEqual(restored.signature,original)
        self.assertIn("analysis",restored.review_due)
        m.rows["analysis"]=[[True,"",700] for _ in mm.TRIALS[:-1]]
        m.rows["analysis"][13]=[False,"selection",200]
        self.assertTrue(await m.run_trial("analysis",m.probe_one))
        self.assertTrue(m.complete("analysis"))
        self.assertNotIn("analysis",m.review_due)
        restored=mm.Manager(self.core)
        self.assertTrue(restored.qualified("analysis","dialog"))
        self.assertFalse(restored.qualified("analysis","selection"))
        self.assertTrue(restored.excluded("analysis","selection"))
        self.assertEqual(restored.report()["models"][1]["groups"]["selection"]["hard"],1)
        payload=json.loads(path.read_text())
        payload["ratings"]["analysis"][1][13][1]="unknown"
        path.write_text(json.dumps(payload))
        invalid=mm.Manager(self.core)
        self.assertFalse(invalid.complete("analysis"))
        self.assertTrue(invalid.excluded("analysis","logic"))
        payload["ratings"]["analysis"][1][13][1]=""
        path.write_text(json.dumps(payload))
        invalid=mm.Manager(self.core)
        self.assertFalse(invalid.complete("analysis"))
        self.assertTrue(invalid.excluded("analysis","dialog"))
        payload["ratings"]["analysis"]=[]
        path.write_text(json.dumps(payload))
        self.assertTrue(mm.Manager(self.core).excluded("analysis","logic"))
        del payload["pending"]
        path.write_text(json.dumps(payload))
        self.assertTrue(mm.Manager(self.core).excluded("analysis","logic"))

    async def test_warmup_tool_call_invalidates_approval_beyond_cooldown(self):
        self.results()
        self.mgr.ready=None
        self.bad="tools"
        self.assertTrue(await self.mgr.run_trial("test",self.mgr.probe_one))
        self.mgr.blocked.clear()
        self.assertFalse(self.mgr.eligible("test","fast","logic",GOOD))
        self.mgr.review_due.clear()
        self.mgr.restore()
        self.assertIn("test",self.mgr.review_due)

    async def test_candidate_cannot_use_an_excluded_task_or_a_global_violation(self):
        self.results()
        self.mgr.rows["test"][-1]=[False,"selection",10]
        self.assertTrue(self.mgr.eligible("test","fast","dialog",GOOD))
        self.assertFalse(self.mgr.eligible("test","fast","selection",GOOD))
        self.mgr.rows["test"][-1]=[False,"marker",10]
        self.assertFalse(self.mgr.eligible("test","fast","dialog",GOOD))

    async def test_preflight_rejection_preserves_model_health(self):
        for role, alias, engine, task in (("router-ui", "chat-default", "fast", "dialog"),
                                          ("router-plan", "chat-quality", "analysis", "logic")):
            with self.subTest(engine=engine):
                self.calls.clear()
                headers = {**auth(secret(role)), "X-B1-Task": task, "X-B1-Choice": engine,
                           "X-B1-Diagnostics": "turn"}
                body = dict(self.payload, model=alias)
                def status():
                    return next(m for m in self.mgr.report()["models"] if m["name"] == engine)

                original = status()["runtime"]
                response = await self.post(dict(body, max_tokens=99999), headers)
                self.assertEqual(response.status, 413)
                self.assertNotIn("X-B1-Served", response.headers)
                await response.read()
                self.assertFalse(self.calls)
                row = status()
                self.assertEqual(row["runtime"], original)
                self.assertFalse(row["paused"])
                self.assertIsNone(row["pauseReason"])
                self.assertFalse(self.core.slot.locked())
                answer = await self.post(body, headers)
                self.assertEqual(answer.status, 200)
                self.assertEqual(answer.headers.get("X-B1-Served"), engine)
                await answer.read()
                self.assertEqual([x[0] for x in self.calls], [engine])
                self.assertEqual(status()["runtime"]["count"], original["count"] + 1)

    async def test_backend_rejection_still_counts_as_failed_attempt(self):
        self.results()
        self.bad = True
        response = await self.post(headers={**self.headers, "X-B1-Task": "dialog", "X-B1-Choice": "test"})
        self.assertEqual(response.status, 503)
        await response.read()
        self.assertEqual([x[0] for x in self.calls], ["extra"])
        row = next(m for m in self.mgr.report()["models"] if m["name"] == "test")
        self.assertEqual((row["runtime"]["count"], row["runtime"]["failed"]), (1, 1))
        self.assertEqual(row["pauseReason"], "inference_failure")

    async def test_diagnostics_record_real_candidate_and_reason_for_reserve(self):
        self.results()
        headers = dict(self.headers, **{"X-B1-Diagnostics":"turn","X-B1-Choice":"test"})
        response = await self.post(headers=headers)
        self.assertEqual(response.headers.get("X-B1-Served"), "test")
        await response.read()
        for _ in range(3):
            self.mgr.record("test", 4.1, True, True)
        row = next(m for m in self.mgr.report()["models"] if m["name"] == "test")
        self.assertEqual((row["resourceBlock"],row["pauseReason"]), ("cooldown","repeated_latency"))
        self.assertTrue(0 < row["pauseSeconds"] <= 300)
        self.assertFalse(row["warm"])
        response = await self.post(headers=headers)
        self.assertEqual(response.headers.get("X-B1-Served"), "fast")
        self.assertEqual(response.headers.get("X-B1-Fallback"), "cooldown")
        await response.read()
        response = await self.post()
        self.assertNotIn("X-B1-Served", response.headers)
        await response.read()

    async def test_complete_comparison_and_minimal_storage(self):
        count=len(mm.TRIALS)
        for _ in range(3*count):
            res=await self.site.post("/internal/models",headers=self.headers)
            self.assertEqual(await res.json(),{"more":True})
        self.assertFalse(await self.mgr.tick())
        self.assertEqual(len(self.calls),3*count)
        self.assertEqual([x[0] for x in self.calls],["fast"]*count+["analysis"]*count+["extra"]*count)
        self.assertTrue(all(not body.get("tools") for _,body in self.calls))
        self.assertEqual([body["seed"] for _,body in self.calls[:4]],[42,42,19,19])
        self.assertEqual([len(body["messages"]) for _,body in self.calls[:4]],[2,4,2,4])
        report=await (await self.site.get("/internal/models",headers=self.headers)).json()
        self.assertEqual([row["passed"] for row in report["models"]],[count]*3)
        raw=(self.base/"ratings.json").read_text()
        for forbidden in ("Antwort","Bananen","messages","ziel","secret","http","Werkzeug"):
            self.assertNotIn(forbidden,raw)
        self.mgr.rows["test"]=[]
        self.mgr.restore()
        self.assertTrue(self.mgr.complete("test"))
        with patch.dict(os.environ,B1_BENCH_PROFILE="new"):
            self.assertFalse(mm.Manager(self.core).complete("fast"))

    def sleeping(self):
        self.results()
        demand=self.base/"analysis"
        self.enterContext(patch.object(resources,"DEMAND",demand))
        load=dict(GOOD,gpu=dict(mode="idle",total=6144,used=300,free=5674,busy=4))
        self.enterContext(patch.object(self.mgr,"sample",return_value=load))
        return demand,load

    async def test_cold_reference_waits_then_finishes_without_replaying(self):
        demand,load=self.sleeping()
        self.assertFalse(await self.mgr.tick())  # All current.
        self.mgr.created["analysis"]-=7*86400
        await self.site.get("/internal/models",headers=self.headers)
        self.assertFalse(demand.exists())
        with patch.object(self.core,"discover",AsyncMock()) as discover:
            response=await self.site.post("/internal/models",headers=self.headers)
            self.assertEqual(await response.json(),{"more":False})
            self.assertTrue(demand.exists())
            demand.unlink()
            for mode in ("idle","waiting","loading"):
                load["gpu"]["mode"]=mode
                self.assertFalse(await self.mgr.tick())
                self.assertFalse(demand.exists())
            discover.assert_not_awaited()
        self.assertFalse(self.calls)
        self.assertFalse(self.mgr.blocked)
        load["gpu"]=GOOD["gpu"]
        self.assertTrue(await self.mgr.tick())
        self.assertEqual(len(self.mgr.rows["analysis"]),1)
        self.assertTrue(demand.exists())
        demand.unlink()
        load["gpu"]=dict(mode="idle",total=6144,used=300,free=5674,busy=4)
        self.assertFalse(await self.mgr.tick())
        self.assertEqual(len(self.mgr.rows["analysis"]),1)
        load["gpu"]=GOOD["gpu"]
        for _ in mm.TRIALS[1:]:
            self.assertTrue(await self.mgr.tick())
        self.assertEqual([engine for engine,_ in self.calls],["analysis"]*len(mm.TRIALS))
        self.assertTrue(mm.Manager(self.core).complete("analysis"))
        self.mgr.wake_after=0
        demand.unlink()
        load["gpu"]=dict(mode="idle",total=6144,used=300,free=5674,busy=4)
        self.assertFalse(await self.mgr.tick())
        self.assertFalse(demand.exists())

    async def test_only_foreground_can_reclaim_capacity_with_a_coordinator(self):
        demand,load=self.sleeping()
        load["gpu"].update(used=4028,free=2000,busy=96)
        self.enterContext(patch.object(resources,"METER",self.base/"meter"))
        self.assertFalse(self.mgr.can_wake(load))
        (self.base/"priority.ready").touch()
        self.assertTrue(self.mgr.can_wake(load))
        self.assertFalse(self.mgr.can_wake(load,trial=True))
        self.assertFalse(demand.exists())
        for changes in (dict(cpu=75),dict(cpu=None),dict(cpu=-1),dict(battery=True),dict(free=20479),dict(gpu={}),
                        *(dict(gpu=dict(load["gpu"],**v)) for v in (dict(used=-1),dict(free=-1),
                          dict(busy=101),dict(total=4096),dict(mode="waiting"),dict(mode="loading")))):
            with self.subTest(changes=changes):
                self.assertFalse(self.mgr.can_wake(dict(load,**changes)))
        async with self.core.slot:
            self.assertFalse(self.mgr.can_wake(load))
        self.mgr.pause("analysis")
        self.assertFalse(self.mgr.can_wake(load))
        self.assertFalse(demand.exists())

    async def test_coordinated_lease_counts_quiet_period_after_completion_or_cancellation(self):
        self.enterContext(patch.object(resources,"METER",self.base/"meter"))
        (self.base/"priority.ready").touch()
        demand=self.base/"analysis"
        self.enterContext(patch.object(resources,"DEMAND",demand))
        for removed in (True,False):
            lease=asyncio.create_task(resources.lease())
            await asyncio.sleep(0)
            self.assertTrue(demand.exists())
            os.utime(demand,(1,1))
            if removed:
                demand.unlink()
            lease.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await lease
            if removed:
                self.assertFalse(demand.exists())
            else:
                self.assertGreater(demand.stat().st_mtime,1)

    async def test_no_wake_under_pressure_or_during_other_work(self):
        demand,load=self.sleeping()
        self.mgr.created.pop("analysis")
        self.mgr.rows["analysis"]=[]
        idle=load["gpu"]
        for changes in (dict(cpu=75),dict(battery=True),dict(free=20479),dict(gpu={}),
                        *(dict(gpu=dict(idle,**v)) for v in (dict(used=513),dict(free=5631),
                          dict(busy=80),dict(mode="draining"),dict(mode="waiting"),
                          dict(mode="loading"),dict(mode="stopped")))):
            with self.subTest(changes=changes),patch.object(self.mgr,"sample",return_value=dict(load,**changes)):
                self.assertFalse(await self.mgr.tick())
                self.assertFalse(demand.exists())
        for option in (dict(auto=False),dict(pool_busy=True),dict(active=1),dict(job=object()),
                       dict(bench_after=time.monotonic()+60),dict(vram_reserve=1200)):
            with self.subTest(option=option),patch.multiple(self.mgr,**option):
                self.assertFalse(await self.mgr.tick())
                self.assertFalse(demand.exists())
        async with self.core.slot:
            self.assertFalse(await self.mgr.tick())
            self.assertFalse(demand.exists())
        self.mgr.pause("analysis")
        self.assertFalse(await self.mgr.tick())
        self.assertFalse(demand.exists())
        self.mgr.blocked.clear()
        with patch.object(resources,"DEMAND",self.base/"missing"/"demand"):
            self.assertFalse(await self.mgr.tick())
        self.assertFalse(self.mgr.blocked)
        self.assertFalse(await self.mgr.tick())
        self.assertTrue(demand.exists())
        self.assertFalse(self.calls)

    async def test_only_automatic_local_steps_can_signal_strata(self):
        from deploy import gpu_idle
        demand,load=self.sleeping()
        meter=self.base/"meter"
        self.enterContext(patch.multiple(gpu_idle,STATE=meter,REQUEST=demand))
        self.enterContext(patch.object(resources,"METER",meter))
        gpu_idle.publish("idle",load["gpu"])
        load["gpu"]=resources.gpu()
        headers={**self.headers,"X-B1-Short-Check":"due"}
        self.assertEqual((await self.site.get("/internal/models",headers=headers)).status,200)
        self.assertEqual((await self.site.post("/internal/models",
                         headers={"X-B1-Short-Check":"due"})).status,403)
        self.assertEqual((await self.site.post("/internal/models",headers=headers,json={})).status,422)
        for setting in ("B1_AUTO_BENCH","B1_MODEL_MANAGEMENT"):
            with patch.dict(os.environ,{setting:"false"}):
                mgr=mm.Manager(self.core)
                mgr.sample=lambda:load
                self.assertFalse(await mgr.tick(short_due=True))
        self.assertFalse(gpu_idle.requested())
        self.mgr.created["analysis"]-=7*86400
        self.assertFalse(await self.mgr.tick())
        self.assertTrue(gpu_idle.requested())
        demand.unlink()
        self.mgr.wake_after=time.monotonic()-1
        self.assertFalse(await self.mgr.tick())
        self.assertTrue(gpu_idle.requested())
        self.assertFalse(self.calls)

    async def test_foreground_releases_analysis_lease_without_rating(self):
        demand,load=self.sleeping()
        self.mgr.created.pop("analysis")
        self.mgr.rows["analysis"]=[]
        load["gpu"]=GOOD["gpu"]
        self.stop=asyncio.Event()
        released=asyncio.Event()
        async def hold():
            try:
                await asyncio.Future()
            finally:
                released.set()
        with patch.object(resources,"lease",hold):
            task=asyncio.create_task(self.mgr.tick())
            try:
                async with asyncio.timeout(3):
                    while not self.calls:
                        await asyncio.sleep(.01)
                    self.assertTrue(demand.exists())
                    self.assertFalse(self.core.slot.locked())
                    self.mgr.enter()
                    self.assertFalse(await task)
                    self.mgr.leave()
                    self.assertTrue(released.is_set())
                    self.assertFalse(self.mgr.rows["analysis"])
                    self.assertFalse(self.mgr.blocked)
            finally:
                self.stop.set()

    def short_checks(self,load):
        import sqlite3
        from app.desk import Desk
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute(resources.BENCH)
        plan=SimpleNamespace(db=db,executing={},model=AsyncMock(side_effect=["133","3,5,8","grün"]*2))
        front=SimpleNamespace(remote=False,fast="chat-default",agent="chat-quality",sessions={},mind=SimpleNamespace(
                last=time.monotonic()-100),http=self.site.session,router_headers=self.headers)
        front.governor=resources.Governor(front)
        self.enterContext(patch.object(front.governor,"view",side_effect=lambda:dict(load,priority="Normal")))
        desk=SimpleNamespace(automation=True,front=front,plan=plan,policy=SimpleNamespace(stopped=False))
        desk.trial_idle=lambda:Desk.trial_idle(desk)
        desk.compare_models=lambda *a,**kw:Desk.compare_models(desk,*a,**kw)
        self.enterContext(patch("app.web.ROUTER",str(self.site.make_url("/v1"))))
        self.enterContext(patch.dict(os.environ,B1_AUTO_BENCH="true"))
        async def cycle():
            with patch("app.desk.asyncio.sleep",AsyncMock(side_effect=[None,asyncio.CancelledError])), \
                    self.assertRaises(asyncio.CancelledError):
                await Desk.benchmark(desk)
        return desk,cycle

    async def test_short_checks_can_request_wake_once_per_config(self):
        demand,load=self.sleeping()
        desk,cycle=self.short_checks(load)
        plan=desk.plan
        desk.policy.stopped=True
        await cycle()
        self.assertFalse(demand.exists())
        desk.policy.stopped=False
        await cycle()
        self.assertTrue(demand.exists())
        self.assertEqual(plan.model.await_count,3)
        demand.unlink()
        gpu=load["gpu"]
        load["gpu"]=GOOD["gpu"]
        await cycle()
        self.assertEqual(plan.model.await_count,6)
        load["gpu"]=gpu
        self.mgr.wake_after=0
        await cycle()
        self.assertFalse(demand.exists())
        self.assertFalse(self.calls)
        self.assertEqual(plan.db.execute("SELECT SUM(correct) FROM benchmarks").fetchone()[0],6)

    async def test_stop_during_short_check_discards_result_and_stops_block(self):
        self.results()
        desk,cycle=self.short_checks(GOOD)
        async def stop(*args,**kwargs):
            desk.policy.stopped=True
            return "133"
        desk.plan.model.side_effect=stop
        await cycle()
        self.assertEqual(desk.plan.model.await_count,1)
        self.assertFalse(desk.plan.db.execute("SELECT * FROM benchmarks").fetchall())

    async def test_short_checks_use_references_and_recheck_ready_in_router(self):
        from app.planner import Planner
        demand,load=self.sleeping()
        desk,_=self.short_checks(GOOD)  # Deliberately stale web reading.
        plan=desk.plan
        plan.front=desk.front
        plan.headers=auth(secret("router-plan"))
        plan.model=Planner.model.__get__(plan)
        with self.assertRaises(ValueError):
            await desk.front.governor.benchmark(plan,"analysis")
        self.assertFalse(self.calls)
        self.assertFalse(demand.exists())
        self.assertFalse(plan.db.execute("SELECT * FROM benchmarks").fetchall())
        load["gpu"]=GOOD["gpu"]
        for name in ("fast","analysis"):
            await desk.front.governor.benchmark(plan,name)
        self.assertEqual([engine for engine,_ in self.calls],["fast"]*3+["analysis"]*3)
        self.assertTrue(all(not body.get("tools") for _,body in self.calls))
        self.assertFalse(any(self.mgr.recent.values()))
        self.assertEqual(plan.db.execute("SELECT SUM(total) FROM benchmarks").fetchone()[0],6)

    async def test_workload_and_role_isolation(self):
        self.results()
        response=await self.post()
        self.assertEqual((await response.json())["model"],"chat-default")
        self.assertEqual(self.calls[-1][0],"extra")
        self.assertEqual(self.calls[-1][1]["model"],self.extra.stem)
        heavy=dict(self.payload,model="chat-quality")
        self.assertEqual((await self.post(heavy)).status,403)
        self.assertEqual((await self.post(dict(self.payload,model=self.extra.stem))).status,404)
        self.assertEqual((await self.post(dict(self.payload,tools=[{}]))).status,403)
        self.assertEqual((await self.post(heavy,auth(secret("router-agent")))).status,200)
        self.assertEqual(self.calls[-1][0],"analysis")
        self.assertEqual((await self.post(heavy,auth(secret("router-plan")))).status,200)
        self.assertEqual(self.calls[-1][0],"extra")
        self.assertEqual((await self.post(dict(heavy,tools=[]),auth(secret("router-plan")))).status,403)
        self.assertEqual((await self.site.post("/internal/models",headers=self.headers,json={"model":"p40"})).status,422)
        for headers in ({},auth(secret("router-agent")),auth(secret("router-plan"))):
            self.assertEqual((await self.site.post("/internal/models",headers=headers)).status,403)

    async def test_incomplete_blocked_slow_stale_and_pressure(self):
        win=lambda load=GOOD:self.mgr.winner("fast","voice",load)
        self.assertEqual(win(),"fast")
        self.results()
        self.assertEqual(win(),"test")
        for load in (dict(free=2048),dict(cpu=95),dict(battery=True),dict(gpu={"mode":"loading"}),dict(gpu={"mode":"waiting"})):
            self.assertEqual(win(dict(GOOD,**load)),"fast")
        self.mgr.rows["test"][0][2]=5500
        self.assertEqual(win(),"fast")
        self.assertEqual(self.mgr.winner("fast","dialog",GOOD),"test")
        self.mgr.rows["test"][-1]=[False,True,10]
        self.assertEqual(self.mgr.winner("fast","dialog",GOOD),"fast")
        self.results()
        self.mgr.created["test"]-=8*86400
        self.assertEqual(win(),"fast")
        self.results()
        self.mgr.pause("test")
        self.assertEqual(win(),"fast")

    async def test_no_retry_after_submission_or_tool_violation(self):
        for mode,code in (("tools",502),("offline",503)):
            self.results()
            self.mgr.blocked.clear()
            self.calls.clear()
            self.bad=mode
            self.assertEqual((await self.post()).status,code)
            self.assertEqual(len(self.calls),1)
            self.assertEqual((await self.post()).status,200)
            self.assertEqual(self.calls[-1][0],"fast")

    async def test_disappearance_falls_back_before_prompt(self):
        self.results()
        self.missing=True
        self.assertEqual((await self.post()).status,200)
        self.assertEqual([x[0] for x in self.calls],["fast"])

    async def test_battery_and_foreground_preempt(self):
        with patch.object(self.mgr,"sample",return_value=dict(GOOD,battery=True)):
            self.assertFalse(await self.mgr.tick())
        self.stop=asyncio.Event()
        task=asyncio.create_task(self.mgr.tick())
        try:
            async with asyncio.timeout(3):
                while not self.calls:
                    await asyncio.sleep(.01)
                self.mgr.enter()
                self.assertFalse(await task)
                self.assertFalse(self.mgr.rows["fast"])
                self.assertFalse(await self.mgr.tick())
                self.mgr.leave()
        finally:
            self.stop.set()

    async def test_remote_and_disable(self):
        with patch.dict(os.environ,B1_MODEL_MANAGEMENT="false"):
            mgr=mm.Manager(self.core)
            self.assertFalse(mgr.enabled)
            self.assertFalse(await mgr.tick())
        with patch.dict(os.environ,B1_ENDPOINT_MODE="remote",B1_ALLOW_REMOTE="true"):
            mgr=router.Router().manager
            self.assertFalse(mgr.enabled)
            self.assertFalse(await mgr.tick())

    async def test_small_profile_does_not_receive_oversized_request(self):
        self.results()
        async def small(name):
            return self.mgr.url, self.mgr.secret, self.extra.stem, 4096
        with patch.object(self.mgr,"resolve",small):
            request=dict(self.payload,messages=[{"role":"user","content":"ö"*2100}])
            self.assertEqual((await self.post(request)).status,200)
        self.assertEqual([x[0] for x in self.calls],["fast"])

    async def test_controlled_fast_recommendation_never_upgrades_voice(self):
        self.results()
        self.mgr.rows["analysis"][10]=[False,True,100]
        self.assertTrue(self.mgr.prefer_fast())
        catalog=await (await self.site.get("/v1/models",headers=self.headers)).json()
        self.assertTrue(catalog["data"][0]["b1_prefer_fast_voice"])
        self.mgr.rows["fast"][10]=[False,True,100]
        self.assertFalse(self.mgr.prefer_fast())
        self.results()
        self.mgr.ready=None
        self.assertEqual(self.mgr.winner("fast","voice",GOOD),"fast")
        self.assertTrue(await self.mgr.tick())
        self.assertEqual(self.mgr.ready,"test")
        self.assertEqual(len(self.mgr.rows["test"]),len(mm.TRIALS))

    async def test_candidate_stream_failure_never_replays(self):
        self.results()
        res=await self.post(dict(self.payload,stream=True))
        self.assertEqual(res.status,502)
        self.assertEqual([x[0] for x in self.calls],["extra"])
        self.assertIn("test",self.mgr.blocked)

    async def test_direct_service_link_has_no_docker_credentials(self):
        self.results()
        profile=local_profiles.Profile("test","local-test",4096,120,8800,SHA,False)
        self.mgr.links["test"]=profile
        self.mgr.candidates["test"]=profile
        async def service(req):
            self.assertNotIn("Authorization",req.headers)
            if req.method=="GET":
                return web.json_response({"data":[{"id":"local-test","context_length":4096}]})
            body=await req.json()
            self.assertEqual(body["model"],"local-test")
            return web.json_response(model_reply("Lokal"))
        app=web.Application()
        app.router.add_get("/v1/models",service)
        app.router.add_post("/v1/chat/completions",service)
        client=await self.enterAsyncContext(TestClient(TestServer(app)))
        class LocalClient:
            def get(self,url,**kw):
                return client.get(url.removeprefix("http://local"),**kw)
            def post(self,url,**kw):
                return client.post(url.removeprefix("http://local"),**kw)
        with patch.object(self.mgr,"client",return_value=LocalClient()):
            reply=await self.post()
            self.assertEqual((await reply.json())["choices"][0]["message"]["content"],"Lokal")
        self.assertFalse(self.calls)


class LocalTransport(unittest.IsolatedAsyncioTestCase):
    async def test_loopback_only_and_no_caller_headers(self):
        received=[]
        async def handle(req):
            received.append((req.path,req.headers.get("Authorization"),req.headers.get("X-Test")))
            return web.json_response({"data":[]})
        service=web.Application()
        service.router.add_get("/v1/models",handle)
        upstream=await self.enterAsyncContext(TestServer(service))
        profile=local_profiles.Profile("test","local-test",4096,120,upstream.port,SHA,False)
        async def relay(reader,writer):
            await model_link.proxy(profile,"approved",reader,writer)
        server=await self.enterAsyncContext(await asyncio.start_server(relay,"127.0.0.1",0))
        port=server.sockets[0].getsockname()[1]
        async def run(path):
            reader,writer=await asyncio.open_connection("127.0.0.1",port)
            try:
                writer.write(("GET "+path+" HTTP/1.1\r\nHost: elsewhere\r\nAuthorization: Bearer client\r\nX-Test: secret\r\n\r\n").encode())
                await writer.drain()
                return await asyncio.wait_for(reader.read(),3)
            finally:
                writer.close()
                await writer.wait_closed()
        self.assertFalse(await run("/admin"))
        self.assertFalse(await run("http://example.invalid/v1/models"))
        self.assertIn(b"200 OK",await run("/v1/models"))
        self.assertEqual(received,[("/v1/models","Bearer approved",None)])

    async def test_comparison_respects_automation_and_stops_mid_probe(self):
        from app.desk import Desk
        launcher=SimpleNamespace(automation=False,policy=SimpleNamespace(stopped=False),
                 front=SimpleNamespace(remote=False,governor=SimpleNamespace(idle=lambda:True),
                                       mind=SimpleNamespace(last=time.monotonic()-100)),
                 plan=SimpleNamespace(executing={}))
        launcher.trial_idle=lambda:Desk.trial_idle(launcher)
        with patch("app.desk.model_status.query",AsyncMock()) as probe:
            await Desk.compare_models(launcher)
            probe.assert_not_called()
        launcher.automation=True
        cancelled=asyncio.Event()
        async def hold(*args,**kwargs):
            launcher.policy.stopped=True
            try:
                await asyncio.Future()
            finally:
                cancelled.set()
        with patch("app.desk.model_status.query",hold):
            await asyncio.wait_for(Desk.compare_models(launcher),2)
        self.assertTrue(cancelled.is_set())
