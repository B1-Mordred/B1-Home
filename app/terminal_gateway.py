"""An optional LAN listener for paired displays. It has no access to the owner socket."""

import asyncio
import os
import ssl
from pathlib import Path

import aiohttp
from aiohttp import web

from .nodes import catalog, gate

PUBLIC = {"/": "terminal.html", "/terminal.css": "terminal.css", "/terminal.js": "terminal.js"}
OPS = {"pair", "poll", "close", "voice", "picture", "roomStop"}


def app(host, socket="/stations70/view.sock"):
    expected = host + ":8843"
    slots = asyncio.Semaphore(6)

    @web.middleware
    async def guard(req, handler):
        if (
            req.host != expected
            or req.method == "POST"
            and req.headers.get("Origin") != "https://" + expected
        ):
            return web.Response(status=403)
        return await handler(req)

    async def serve(req):
        return web.FileResponse(Path(__file__).parent / "static" / PUBLIC[req.path])

    async def send(req):
        if req.content_type != "application/json" or req.match_info["op"] not in OPS:
            return web.Response(status=403)
        if slots.locked():
            raise web.HTTPTooManyRequests()
        async with slots:
            return await forward(req)

    async def forward(req):
        try:
            async with aiohttp.ClientSession(
                connector=aiohttp.UnixConnector(path=socket),
                trust_env=False,
                timeout=aiohttp.ClientTimeout(total=70),
            ) as client:
                async with client.post(
                    "http://local/" + req.match_info["op"],
                    data=await req.read(),
                    headers={
                        "Content-Type": "application/json",
                        "X-View": req.headers.get("X-View", "")[:64],
                    },
                    allow_redirects=False,
                ) as res:
                    if res.status == 200:
                        return web.Response(body=await res.read(), content_type="application/json")
        except Exception:
            pass
        return web.json_response({}, status=403)

    async def secure(_, res):
        res.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; form-action 'none'; object-src 'none'; base-uri 'none'; media-src 'self' blob:",
                "Permissions-Policy": "microphone=(self), camera=(self), display-capture=()",
            }
        )

    service = web.Application(client_max_size=3000000, middlewares=[guard])
    for name in PUBLIC:
        service.router.add_get(name, serve)
    service.router.add_post("/view/{op}", send)
    service.on_response_prepare.append(secure)
    return service


if __name__ == "__main__":
    os.umask(0o077)
    host = catalog.address(os.environ["B1_IOT_ADDRESS"])
    root = Path("/terminal-tls")
    gate.certificates(root, host)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(root / "server.crt", root / "server.key")
    web.run_app(app(host), host="0.0.0.0", port=8843, access_log=None, ssl_context=context)
