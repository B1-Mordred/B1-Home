"""An optional LAN listener for paired displays. It has no access to the owner socket."""

import asyncio
import hashlib
import json
import re
import os
import ssl
import time
from pathlib import Path

import aiohttp
from aiohttp import web

from .nodes import catalog
from . import terminal_downloads

PUBLIC = {"/player.js":"player.js", "/cinema.css":"cinema.css","/": "terminal.html", "/terminal.css": "terminal.css", "/terminal.js": "terminal.js", "/mic.js": "mic.js",
          "/ring.js": "ring.js", "/model_view.js": "model_view.js", "/surfaces.css": "surfaces.css", "/model.js": "model.js",
          "/terminal.downloads.js": "terminal.downloads.js",
          "/terminal.svg": "terminal.svg", "/terminal.sw.js": "terminal.sw.js",
          "/terminal.start.js": "terminal.start.js", "/terminal.webmanifest": "terminal.webmanifest"}
OPS = {"login", "personal", "devices", "media", "request", "claim", "wake", "cue", "pair", "poll", "close", "voice", "picture", "roomStop"}


def app(host, socket="/stations70/view.sock", *, ca="", downloads=terminal_downloads.PUBLISHED, name="",
        ca_path=terminal_downloads.PUBLIC_CA):
    allowed = {catalog.address(host) + ":8843"}
    if name:
        allowed.add(name + ":8843")
    slots = asyncio.Semaphore(6)

    @web.middleware
    async def guard(req, handler):
        if (
            req.host not in allowed
            or req.method == "POST"
            and req.headers.get("Origin") != "https://" + req.host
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
        body = await req.read()
        if op == "personal" and (
                not req.secure or len(body) > 4096 or req.headers.get("X-View") != "@paired"
                or not req.cookies.get("__Host-b1view")):
            return web.Response(status=403)
        if op == "login":
            # Never collect the B1 credential on an IP fallback or an unbound host.
            if (not req.secure or not re.fullmatch("[0-9a-f]{64}", ca)
                    or name != f"jarvis-{ca[:16]}.local" or req.host != name + ":8843"
                    or len(body) > 2048 or req.headers.get("X-View")):
                return web.Response(status=403)
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict) or payload.pop("target", None) != req.host:
                    return web.Response(status=403)
                body = json.dumps(payload).encode()
            except (ValueError, RecursionError):
                return web.Response(status=403)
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
                    data=body,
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
    terminal_downloads.install(service, host, ca, downloads, ca_path=ca_path)
    for path in PUBLIC:
        service.router.add_get(path, serve)
    async def watch(req):
        import re
        from .cinema.stream import proxy
        bearer=req.cookies.get("__Host-b1view","")
        ident=req.match_info["id"]
        if not bearer or not re.fullmatch(r"[a-zA-Z0-9_-]{32}",ident):raise web.HTTPForbidden()
        async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=socket),trust_env=False) as client:
            return await proxy(req,client,"http://local/watch/"+ident,lambda:True,{"X-View":bearer})
    service.router.add_get("/view/watch/{id}",watch)
    service.router.add_post("/view/{op}", send)
    async def identify(req):
        return web.json_response({"service": "b1-jarvis", "version": 1, "name": name})

    if name:
        service.router.add_get("/.well-known/b1-terminal", identify)
    service.on_response_prepare.append(secure)
    return service


def identity(root, host, *, publish=None):
    """Keep the original IP listener for already installed terminals.

    Old installations intentionally discarded their CA key. Their DNS identity
    is issued separately, selected by SNI, without replacing an existing key.
    """
    from .nodes import gate
    from cryptography import x509

    def load(folder):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(folder / "server.crt", folder / "server.key")
        return ctx

    current = root
    if (root / "server.crt").exists():
        cert = x509.load_pem_x509_certificate((root / "server.crt").read_bytes())
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        if not any(n.endswith(".local") for n in names.get_values_for_type(x509.DNSName)):
            current = root / "discovery"
            if current.is_symlink():
                raise ValueError("Terminal-CA")
            current.mkdir(mode=0o700, exist_ok=True)
    gate.certificates(current, host, terminal=True)
    pem = terminal_downloads.read_ca(current / "ca.crt")
    fingerprint = hashlib.sha256(pem).hexdigest()
    name = "jarvis-" + fingerprint[:16] + ".local"
    stable = load(current)
    if publish is not None:
        # Only the canonical public certificate crosses into the web container.
        from .nodes import rpc
        rpc.save(publish, pem)
    if current == root:
        return stable, name, fingerprint
    old = load(root)

    def choose(sock, sni, context):
        if sni == name:
            sock.context = stable

    old.sni_callback = choose
    return old, name, fingerprint


if __name__ == "__main__":
    from .nodes import rpc

    os.umask(0o077)
    link = Path("/terminal-link")
    endpoint = link / "https.sock"
    endpoint.unlink(missing_ok=True)
    while not (link / "address").is_file():
        time.sleep(0.5)
    host = catalog.address((link / "address").read_text())
    context, name, fingerprint = identity(Path("/terminal-tls"), host, publish=terminal_downloads.PUBLIC_CA)
    rpc.save(link / "name", name.encode())
    web.run_app(app(host, ca=fingerprint, name=name), path=str(endpoint), access_log=None, ssl_context=context)
