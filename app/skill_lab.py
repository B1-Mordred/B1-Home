"""Networkless process. The only interface is a private Unix-domain socket."""
import os
from aiohttp import web
from .common import errors
from .skills import evaluate


async def assess(req):
    return web.json_response(evaluate(await req.json()))


def lab():
    app=web.Application(client_max_size=16384,middlewares=[errors])
    app.router.add_post("/assess",assess)
    return app


if __name__=="__main__":
    os.umask(0o077)
    web.run_app(lab(),path="/lab/check.sock",access_log=None,handler_cancellation=True)
