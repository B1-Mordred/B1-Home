"""Small single-operation HTTP services. Only the local web container mounts client sockets."""

import asyncio
import json
import os
from pathlib import Path
import tempfile
import aiohttp
from aiohttp import web

SOCKETS = {"bus": "/iot/bus.sock", "build": "/forge65/build.sock", "usb": "/usb65/usb.sock"}


def save(path, data):
    if not isinstance(data, bytes):
        data = json.dumps(data, sort_keys=True, allow_nan=False).encode()
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


async def call(service, op, **params):
    timeout = {"build": 1800, "flash": 240, "probe": 35, "remove": 20, "enroll": 20}.get(op, 5)
    async with aiohttp.ClientSession(
        connector=aiohttp.UnixConnector(path=SOCKETS[service]),
        timeout=aiohttp.ClientTimeout(total=timeout),
        trust_env=False,
    ) as http:
        async with http.post(
            "http://local/run", json=dict(op=op, **params), allow_redirects=False
        ) as res:
            if res.status != 200:
                raise ValueError("Gerätedienst nicht bereit oder Freigabe überholt")
            return await res.json()


async def serve(service, worker, start=None):
    lock = asyncio.Lock()

    async def request(req):
        if req.content_type != "application/json" or service != "bus" and lock.locked():
            raise web.HTTPConflict()
        async with lock:
            try:
                payload = await req.json()
                if not isinstance(payload, dict):
                    raise ValueError()
                result = await worker(payload.pop("op"), payload)
                return web.json_response(result)
            except Exception:
                # The toolchain may include credentials in its exceptions.
                raise web.HTTPUnprocessableEntity(text="Vorgang abgelehnt") from None

    os.umask(0o077)
    app = web.Application(client_max_size=49152)
    if start:
        app.cleanup_ctx.append(start)
    app.router.add_post("/run", request)
    runner = web.AppRunner(app, access_log=None, handle_signals=True)
    await runner.setup()
    path = Path(SOCKETS[service])
    path.unlink(missing_ok=True)
    await web.UnixSite(runner, str(path)).start()
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
