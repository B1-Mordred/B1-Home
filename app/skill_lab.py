"""Networkless process. The only interface is a private Unix-domain socket."""
import os
from aiohttp import web
from .common import errors
from .skills import evaluate
from . import programs
import asyncio


async def assess(req):
    return web.json_response(evaluate(await req.json()))


async def route_test(req):
    from .reading_rules import trial
    return web.json_response(trial(await req.json()))


def lab():
    lock=asyncio.Lock()
    async def run(req):
        data=await req.json()
        if set(data)!={"steps","text"}:
            raise ValueError()
        async with lock:
            return web.json_response({"result":await programs.execute(data["steps"],data["text"])})
    app=web.Application(client_max_size=330000,middlewares=[errors])
    async def adapter_test(req):
        from .adapters.lab import simulate
        async with lock:
            return web.json_response(simulate(await req.json()))
    app.router.add_post("/adapter-test",adapter_test)
    app.router.add_post("/run",run)
    app.router.add_post("/assess",assess)
    app.router.add_post("/route-test",route_test)
    return app


if __name__=="__main__":
    os.umask(0o077)
    web.run_app(lab(),path="/lab/check.sock",access_log=None,handler_cancellation=True)
