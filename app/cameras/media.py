"""Networkless camera worker. Only the authenticated web coordinator sees this Unix socket."""

import asyncio
import os
import time
from contextlib import suppress
from pathlib import Path

import aiohttp
from aiohttp import WSMsgType, web

from . import config, detect, face, link, onvif, relay


class Channel:
    def __init__(self, camera, selected, socket, metadata=False):
        self.camera, self.selected, self.socket = camera, selected, socket
        self.pipe = relay.Relay(camera, selected)
        self.latest = None
        self.tracker = detect.Tracker()
        self.ready = False
        self.steering = None
        self.last = 0
        self.metadata = metadata
        self.sample = None
        self.last_face = 0

    async def video(self, reader):
        while True:
            frame = await asyncio.wait_for(reader.readexactly(800 * 450 * 3), 15)
            if "detect" in self.selected:
                self.latest = frame
            if "face" in self.selected:
                self.sample = (time.monotonic(), frame)
            if not self.metadata:
                await self.socket.send_bytes(b"V" + await asyncio.to_thread(relay.jpeg, frame))

    async def analysis(self):
        while True:
            if self.latest:
                frame, self.latest = self.latest, None
                started = time.monotonic()
                hits = self.tracker.track(await asyncio.to_thread(detect.infer, frame))
                took = (time.monotonic() - started) * 1000
                if took < 3000:
                    await self.socket.send_json({"type": "objects", "items": hits, "ms": round(took)})
                else:
                    self.tracker = detect.Tracker()
            await asyncio.sleep(0.35)

    async def audio(self, reader):
        while True:
            raw = await asyncio.wait_for(reader.readexactly(relay.PCM), 15)
            await self.socket.send_bytes(b"A" + raw)

    async def steer(self, data):
        try:
            await self.camera.move(data.get("direction"), data.get("preset"))
        except onvif.UNAVAILABLE:
            await self.socket.send_json({"type": "moveFailed"})

    async def commands(self):
        async for message in self.socket:
            if not self.ready:
                raise ValueError()
            if message.type == WSMsgType.BINARY and "talk" in self.selected:
                await self.pipe.speak(message.data)
            elif message.type == WSMsgType.TEXT:
                data = message.json()
                if data.get("type") == "face" and "face" in self.selected:
                    now = time.monotonic()
                    result = None
                    if self.sample and now - self.sample[0] < 0.8 and now - self.last_face > 1:
                        self.last_face = now
                        result = await asyncio.to_thread(face.extract, self.sample[1])
                    await self.socket.send_json(
                        dict(type="face", nonce=data["nonce"], vector=result, model=face.MODEL)
                    )
                elif "ptz" not in self.selected:
                    raise ValueError()
                elif data == {"type": "stop"}:
                    if self.steering and not self.steering.done():
                        self.steering.cancel()
                        await asyncio.gather(self.steering, return_exceptions=True)
                    await self.camera.stop()
                elif data.get("type") == "move":
                    if (not self.steering or self.steering.done()) and time.monotonic() - self.last >= 0.45:
                        self.last = time.monotonic()
                        self.steering = asyncio.create_task(self.steer(data))
                else:
                    raise ValueError()
            else:
                raise ValueError()

    async def capture(self):
        await self.camera.prepare()
        if "ptz" in self.selected and not self.camera.ptz:
            raise ValueError()
        async with self.pipe.decode() as (frames, samples):
            self.ready = True
            await self.socket.send_json(
                {"type": "ready", "presets": self.camera.presets, "ptz": self.camera.ptz}
            )
            if not frames and not samples:
                await self.pipe.proc.wait()
                raise ValueError()
            jobs = []
            if frames:
                jobs.append(self.video(frames))
            if samples:
                jobs.append(self.audio(samples))
            if "detect" in self.selected:
                jobs.append(self.analysis())
            await link.race(*jobs)

    async def run(self):
        try:
            # Notice a disconnect even while ONVIF discovery is still in flight.
            await link.race(self.commands(), self.capture())
        finally:
            if self.steering:
                self.steering.cancel()
                await asyncio.gather(self.steering, return_exceptions=True)
            with suppress(*onvif.UNAVAILABLE):
                await self.camera.stop()
            self.latest = self.sample = None


def shared_busy(devices, active, d, flags):
    # Independent video is fine. Never drive the same motor or speak to
    # the same speaker twice via different profiles on the same host.
    return any(devices[key]["host"] == d["host"] and {"talk", "ptz"}.intersection(flags, other)
               for key, other in active.items())


def service(devices):
    app = web.Application(client_max_size=4096)
    busy = {}

    async def inventory(request):
        payload = await request.json()
        return web.json_response(config.inventory(devices, payload["project"]))

    async def inspect(request):
        payload = await request.json()
        d = devices[payload["id"]]
        if d["project"] != payload["project"] or d["id"] in busy:
            raise web.HTTPForbidden()
        camera = onvif.Camera(d)
        busy[d["id"]] = set()
        try:
            with suppress(*onvif.UNAVAILABLE):
                await camera.prepare()
            result = dict(
                version=camera.version,
                profiles=camera.profiles,
                channels=camera.channels,
                ptz=camera.ptz,
                presets=len(camera.presets),
                tracks=None,
            )
            if camera.stream:
                # Advertise the ONVIF extension for DESCRIBE even on a video-only grant.
                # The relay disconnects before the SDP can reach a consumer.
                pipe = relay.Relay(camera, {"video", "listen", "talk"}, probe=True)
                with suppress(*onvif.UNAVAILABLE):
                    async with pipe.open(asyncio.subprocess.DEVNULL) as offered:
                        result["tracks"] = offered
            return web.json_response(result)
        finally:
            busy.pop(d["id"], None)

    async def live(request):
        socket = web.WebSocketResponse(max_msg_size=4096, heartbeat=5, compress=False)
        await socket.prepare(request)
        ident = None
        try:
            args = await socket.receive_json(timeout=5)
            d = devices[args["id"]]
            selected = config.flags(args["flags"], d["allow"])
            if d["project"] != args["project"] or d["id"] in busy or len(busy) >= 4:
                raise ValueError()
            if shared_busy(devices, busy, d, selected):
                raise ValueError()
            ident = d["id"]
            busy[ident] = selected
            camera = onvif.Camera(d)
            async with asyncio.timeout(910):
                await Channel(camera, selected, socket, args.get("metadata") is True).run()
        except (
            *onvif.UNAVAILABLE,
            asyncio.IncompleteReadError,
            TypeError,
            RuntimeError,
            aiohttp.WebSocketError,
        ):
            with suppress(OSError):
                await socket.send_json({"type": "unavailable"})
        finally:
            if ident:
                busy.pop(ident, None)
            await socket.close()
        return socket

    app.router.add_post("/inventory", inventory)
    app.router.add_post("/probe", inspect)
    app.router.add_get("/live", live)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    Path(config.SOCKET).unlink(missing_ok=True)
    try:
        app = service(config.load())
        detect.model()
    except (ValueError, KeyError, TypeError, OSError):
        raise SystemExit("Kamerakonfiguration prüfen.") from None
    web.run_app(app, path=config.SOCKET, access_log=None, handler_cancellation=True)
