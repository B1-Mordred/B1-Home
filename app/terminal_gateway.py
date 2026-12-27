"""An optional LAN listener for paired displays. It has no access to the owner socket."""

import asyncio
import hashlib
import os
import ssl
from pathlib import Path

import aiohttp
from aiohttp import web

from .nodes import catalog
from . import terminal_downloads

PUBLIC = {"/": "terminal.html", "/terminal.css": "terminal.css", "/terminal.js": "terminal.js", "/mic.js": "mic.js",
          "/ring.js": "ring.js", "/model_view.js": "model_view.js", "/surfaces.css": "surfaces.css", "/model.js": "model.js",
          "/terminal.downloads.js": "terminal.downloads.js",
          "/terminal.svg": "terminal.svg", "/terminal.sw.js": "terminal.sw.js",
          "/terminal.start.js": "terminal.start.js", "/terminal.webmanifest": "terminal.webmanifest"}
OPS = {"request", "claim", "wake", "cue", "pair", "poll", "close", "voice", "picture", "roomStop"}


def app(host, socket="/stations70/view.sock", *, ca="", downloads=terminal_downloads.PUBLISHED):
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
        path = Path(__file__).parent / "static" / PUBLIC[req.path]
        if path.suffix == ".webmanifest":
            return web.FileResponse(path, headers={"Content-Type": "application/manifest+json"})
        return web.FileResponse(path)

    async def send(req):
        if req.content_type != "application/json" or req.match_info["op"] not in OPS:
            return web.Response(status=403)
        if slots.locked():
            raise web.HTTPTooManyRequests()
        async with slots:
            return await forward(req)

    async def forward(req):
        op = req.match_info["op"]
        bearer = req.headers.get("X-View", "")[:64]
        if bearer == "@paired":
            bearer = req.cookies.get("__Host-b1view", "")
        if bearer == "@pending":
            bearer = req.cookies.get("__Host-b1request", "")
        try:
            async with aiohttp.ClientSession(
                connector=aiohttp.UnixConnector(path=socket),
                trust_env=False,
                timeout=aiohttp.ClientTimeout(total=90),
            ) as client:
                async with client.post(
                    "http://local/" + req.match_info["op"],
                    data=await req.read(),
                    headers={
                        "Content-Type": "application/json",
                        "X-View": bearer,
                    },
                    allow_redirects=False,
                ) as res:
                    if res.status == 200:
                        result = await res.json()
                        token = result.pop("token", None)
                        if token:
                            result["token"] = "@pending" if op == "request" else "@paired"
                        response = web.json_response(result)
                        if token:
                            pending = op == "request"
                            response.set_cookie("__Host-b1request" if pending else "__Host-b1view",
                                                token, httponly=True, secure=True, samesite="Strict",
                                                max_age=120 if pending else 31536000 if result.get("fixed") else 3600, path="/")
                        if op == "poll" and result.get("fixed") and req.cookies.get("__Host-b1view") == bearer:
                            # Renew a registered device's cookie at most once per month.
                            if req.cookies.get("__Host-b1renew") != "1":
                                response.set_cookie("__Host-b1view", bearer, httponly=True, secure=True,
                                                    samesite="Strict", max_age=31536000, path="/")
                                response.set_cookie("__Host-b1renew", "1", httponly=True, secure=True,
                                                    samesite="Strict", max_age=2592000, path="/")
                        if op in ("roomStop", "close"):
                            response.set_cookie("__Host-b1view", "", secure=True, httponly=True,
                                                samesite="Strict", max_age=0, path="/")
                        return response
                    if res.status == 403:
                        return web.json_response({}, status=403)
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError, ValueError):
            pass
        return web.json_response({}, status=503)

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
    terminal_downloads.install(service, host, ca, downloads)
    for name in PUBLIC:
        service.router.add_get(name, serve)
    service.router.add_post("/view/{op}", send)
    service.on_response_prepare.append(secure)
    return service


if __name__ == "__main__":
    from .nodes import gate

    os.umask(0o077)
    host = catalog.address(os.environ["B1_IOT_ADDRESS"])
    root = Path("/terminal-tls")
    gate.certificates(root, host)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(root / "server.crt", root / "server.key")
    fingerprint = hashlib.sha256((root / "ca.crt").read_bytes()).hexdigest()
    web.run_app(app(host, ca=fingerprint), host="0.0.0.0", port=8843, access_log=None, ssl_context=context)
