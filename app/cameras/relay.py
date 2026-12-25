"""A short-lived go2rtc pipe per lease. No go2rtc API, published ports, ICE or file recording."""

import asyncio
import io
import json
import os
import re
import struct
from contextlib import asynccontextmanager, suppress
from urllib.parse import quote

from PIL import Image

from . import config, link

SIZE = (800, 450)
PCM = 2560  # 80 ms, mono signed 16-bit, 16 kHz


def tracks(sdp):
    result = {"video": False, "listen": False, "talk": False}
    for track in re.split(rb"(?m)^m=", sdp)[1:]:
        lines = track.lower().splitlines()
        if not lines or b"a=inactive" in lines:
            continue
        if lines[0].startswith(b"video "):
            result["video"] = True
        if lines[0].startswith(b"audio "):
            # ONVIF RTSP SDP directions are from the client's perspective.
            result["talk" if b"a=sendonly" in lines else "listen"] = True
    return result


def wav_header():
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        0xFFFFFFFF,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        16000,
        32000,
        2,
        16,
        b"data",
        0xFFFFFFFF,
    )


def jpeg(rgb):
    buffer = io.BytesIO()
    Image.frombytes("RGB", SIZE, rgb).save(buffer, "JPEG", quality=78)
    return buffer.getvalue()


@asynccontextmanager
async def child(*args, **kwargs):
    proc = await asyncio.create_subprocess_exec(
        *args,
        stderr=asyncio.subprocess.DEVNULL,
        env={"PATH": os.environ.get("PATH", os.defpath), "GOMAXPROCS": "2"},
        **kwargs,
    )
    try:
        yield proc
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
        if proc.stdin:
            proc.stdin.close()
        if proc.stdout:
            with suppress(OSError):
                await proc.stdout.read()
        await proc.wait()


class Relay:
    def __init__(self, camera, selected, probe=False, root=config.LINK):
        self.camera, self.selected, self.probe = camera, selected, probe
        self.sock = str(root / (camera.d["id"] + ".rtsp"))
        self.described = asyncio.Event()
        self.offered = {}
        self.connections = set()
        self.started = False

    async def responses(self, reader, writer):
        while True:
            first = await reader.readexactly(1)
            if first == b"$":  # interleaved RTP/RTCP
                head = await reader.readexactly(3)
                writer.write(first + head + await reader.readexactly(int.from_bytes(head[1:], "big")))
            else:
                head = first + await reader.readuntil(b"\r\n\r\n")
                if not re.match(rb"RTSP/1\.0 [1245]\d\d ", head) or b"\nlocation:" in head.lower():
                    raise ValueError()
                lengths = re.findall(rb"(?im)^content-length:\s*(\d+)\s*$", head)
                size = int(lengths[0]) if lengths else 0
                if len(lengths) > 1 or size > 65536:
                    raise ValueError()
                body = await reader.readexactly(size)
                if head.startswith(b"RTSP/1.0 200 ") and b"m=" in body:
                    self.offered = tracks(body)
                    self.described.set()
                    if self.probe:
                        return  # DESCRIBE only. No SETUP, playback or test tone.
                writer.write(head + body)
            await asyncio.wait_for(writer.drain(), 5)

    async def forward(self, incoming, local):
        task = asyncio.current_task()
        self.connections.add(task)
        upstream = None
        try:
            source, upstream = await asyncio.open_unix_connection(self.sock, limit=65536)
            await link.race(link.copy(incoming, upstream), self.responses(source, local))
        except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            local.close()
            if upstream:
                upstream.close()
            self.connections.discard(task)

    @asynccontextmanager
    async def open(self, output):
        d = self.camera.d
        server = await asyncio.start_server(self.forward, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            auth = quote(d["user"], safe="") + ":" + quote(d["password"], safe="")
            url = f"rtsp://{auth}@127.0.0.1:{port}" + config.path(self.camera.stream)
            filters = [
                item
                for item, flag in (("video", "video"), ("audio", "listen"), ("speaker", "talk"))
                if flag in self.selected
            ]
            if "talk" not in self.selected:
                url += "#backchannel=0"
            conf = dict(
                modules=["rtsp", "exec"],
                streams={"room": url},
                api={"listen": ""},
                rtsp={"listen": ""},
                log={"level": "disabled"},
            )
            try:
                # Credentials live in an anonymous RAM file, never argv, environment or logs.
                with os.fdopen(os.memfd_create("source"), "w+b") as f:
                    f.write(json.dumps(conf).encode())
                    f.seek(0)
                    async with child(
                        "go2rtc",
                        "-c",
                        f"/proc/self/fd/{f.fileno()}",
                        "-o",
                        "room?" + "&".join(filters),
                        pass_fds=(f.fileno(),),
                        stdin=asyncio.subprocess.PIPE,
                        stdout=output,
                    ) as proc:
                        self.proc = proc
                        self.input = proc.stdin
                        if filters == ["speaker"]:
                            # An input header is sufficient to negotiate the speaker without
                            # playing samples or subscribing to the microphone or video.
                            self.input.write(wav_header())
                            self.started = True
                        await asyncio.wait_for(self.described.wait(), 9)
                        yield self.offered
            finally:
                server.close()
                for task in tuple(self.connections):
                    task.cancel()
                await asyncio.gather(*self.connections, return_exceptions=True)

    async def speak(self, data):
        if "talk" not in self.selected or not self.offered.get("talk") or len(data) != PCM:
            raise ValueError()
        if not self.started:
            self.input.write(wav_header())
            self.started = True
        self.input.write(data)
        await asyncio.wait_for(self.input.drain(), 1)

    @asynccontextmanager
    async def decode(self):
        if not self.selected.intersection(("video", "listen")):
            async with self.open(asyncio.subprocess.DEVNULL) as offered:
                if not offered.get("talk"):
                    raise ValueError()
                yield None, None
            return
        # NUT input and two independent output pipes. FFmpeg never receives a URL.
        with os.fdopen((pair := os.pipe())[0], "rb", 0) as nut, os.fdopen(pair[1], "wb", 0) as out:
            async with self.open(out) as offered:
                out.close()
                if any(not offered[k] for k in self.selected.intersection(("video", "listen", "talk"))):
                    raise ValueError()
                args = [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "pipe",
                    "-threads",
                    "2",
                    "-filter_threads",
                    "1",
                    "-probesize",
                    "32768",
                    "-analyzeduration",
                    "300000",
                    "-f",
                    "nut",
                    "-i",
                    "pipe:0",
                ]
                video, sound = ("video" in self.selected), ("listen" in self.selected)
                if video:
                    args += [
                        "-map",
                        "0:v:0",
                        "-vf",
                        "fps=8,scale=800:450:force_original_aspect_ratio=decrease,"
                        "pad=800:450:(ow-iw)/2:(oh-ih)/2,setsar=1",
                        "-pix_fmt",
                        "rgb24",
                        "-threads",
                        "1",
                        "-f",
                        "rawvideo",
                        "pipe:1",
                    ]
                with os.fdopen((fds := os.pipe())[0], "rb", 0) as rd, os.fdopen(fds[1], "wb", 0) as wr:
                    if sound:
                        args += [
                            "-map",
                            "0:a:0",
                            "-ar",
                            "16000",
                            "-ac",
                            "1",
                            "-f",
                            "s16le",
                            f"pipe:{wr.fileno()}",
                        ]
                    async with child(
                        *args, stdin=nut, stdout=asyncio.subprocess.PIPE, pass_fds=(wr.fileno(),)
                    ) as proc:
                        nut.close()
                        wr.close()
                        audio = asyncio.StreamReader()
                        transport, _ = await asyncio.get_running_loop().connect_read_pipe(
                            lambda: asyncio.StreamReaderProtocol(audio), rd
                        )
                        try:
                            yield proc.stdout if video else None, audio if sound else None
                        finally:
                            transport.close()
