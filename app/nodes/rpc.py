"""Small single-operation HTTP services. Only the local web container mounts client sockets."""

import asyncio
from contextlib import nullcontext
import json
import os
import signal
from pathlib import Path
import tempfile
import aiohttp
from aiohttp import web

SOCKETS = {"tuya": "/tuya/gateway.sock", "equipment": "/sensor/equipment.sock", "shelly": "/sensor/shelly.sock", "sensor": "/sensor/gateway.sock", "wled": "/wled/gateway.sock", "vacuum": "/vacuum/gateway.sock", "bus": "/iot/bus.sock", "build": "/forge65/build.sock", "usb": "/usb65/usb.sock"}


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
    if service == "tuya":
        timeout = 3 if op in ("discover", "verify") else 19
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
        if req.content_type != "application/json" or (service not in ("bus", "vacuum", "wled") and lock.locked()):
            raise web.HTTPConflict()
        # WLED serializes per controller so an OFF can invalidate an in-flight check.
        async with (nullcontext() if service == "wled" else lock):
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
    # Allow a gateway to stop active leases while its MQTT connection still exists.
    runner = web.AppRunner(app, access_log=None, handle_signals=service != "vacuum")
    await runner.setup()
    stop = asyncio.Event()
    signals = (signal.SIGTERM, signal.SIGINT) if service == "vacuum" else ()
    loop = asyncio.get_running_loop()
    for sig in signals:
        loop.add_signal_handler(sig, stop.set)
    try:
        path = Path(SOCKETS[service])
        path.unlink(missing_ok=True)
        await web.UnixSite(runner, str(path)).start()
        await stop.wait()
    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)
        await runner.cleanup()
