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
from app import local_profiles, model_context, model_manager as mm, model_trials as trials, resources, router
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
