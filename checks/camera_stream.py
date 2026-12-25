"""Local integration test with real media processes. Synthetic pixels and silence, no devices."""

import asyncio
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cameras import onvif, relay

SDP = """v=0
o=- 1 1 IN IP4 127.0.0.1
s=B1
c=IN IP4 127.0.0.1
t=0 0
m=video 0 RTP/AVP 96
a=rtpmap:96 H264/90000
a=control:trackID=0
a=recvonly
m=audio 0 RTP/AVP 0
a=rtpmap:0 PCMU/8000
a=control:trackID=1
a=recvonly
m=audio 0 RTP/AVP 8
a=rtpmap:8 PCMA/8000
a=control:trackID=2
a=sendonly
""".replace("\n", "\r\n").encode()


def packet(channel, pt, seq, ts, body):
    hdr = struct.pack(">BBHII", 128, pt, seq % 65536, ts, 42 + channel)
    return struct.pack(">BBH", 36, channel, len(hdr) + len(body)) + hdr + body


class Fixture(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reply = asyncio.Event()
        self.actions = []
        self.tracks = set()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        frame = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=red:s=320x180",
                "-frames:v",
                "1",
                "-c:v",
                "libx264",
                "-threads",
                "1",
                "-tune",
                "zerolatency",
                "-f",
                "h264",
                "-",
            ]
        )
        self.nals = [s for s in re.split(b"\0\0\0?\1", frame) if s and s[0] & 31 != 6]
        self.device = onvif.Camera(
            dict(
                id="test",
                room="Prüfstand",
                user="test",
                password="film#@",
                devicePath="/onvif/device_service",
                path="/live",
            )
        )
        try:
            self.server = await asyncio.start_unix_server(self.rtsp, self.root / "test.rtsp")
        except PermissionError:
            # Restricted test hosts can exercise the same RTSP protocol over loopback.
            self.server = await asyncio.start_server(self.rtsp, "127.0.0.1", 0)
            port = self.server.sockets[0].getsockname()[1]
            dial = patch(
                "asyncio.open_unix_connection",
                lambda path, **kw: asyncio.open_connection("127.0.0.1", port, **kw),
            )
            dial.start()
            self.addCleanup(dial.stop)
        self.addAsyncCleanup(self.server.wait_closed)
        self.addCleanup(self.server.close)

    async def feed(self, writer, tracks):
        seq = 0
        for i in range(600):
            if 0 in tracks and i % 5 == 0:
                for j, nal in enumerate(self.nals):
                    seq += 1
                    pt = 224 if j == len(self.nals) - 1 else 96
                    writer.write(packet(tracks[0], pt, seq, i * 1800, nal))
            if 1 in tracks:
                writer.write(packet(tracks[1], 0, i, i * 160, b"\xff" * 160))
            await writer.drain()
            await asyncio.sleep(0.02)

    async def rtsp(self, reader, writer):
        feed = None
        tracks = {}
        try:
            while True:
                byte = await reader.readexactly(1)
                if byte == b"$":
                    channel, size = struct.unpack(">BH", await reader.readexactly(3))
                    raw = await reader.readexactly(size)
                    if channel == tracks.get(2) and len(raw) > 12 and raw[1] & 127 == 8:
                        self.reply.set()
                    continue
                request = byte + await reader.readuntil(b"\r\n\r\n")
                cseq = re.search(rb"(?i)CSeq: (\d+)", request)[1]
                op = request.split()[0]
                self.actions.append(op)
                response = b"RTSP/1.0 200 OK\r\nCSeq: " + cseq + b"\r\nSession: ok\r\n"
                body = b""
                if op == b"DESCRIBE":
                    body = SDP
                    response += b"Content-Type: application/sdp\r\nContent-Length: %d\r\n" % len(body)
                if op == b"SETUP":
                    track = int(re.search(rb"trackID=(\d+)", request)[1])
                    a = track * 2
                    self.tracks.add(track)
                    tracks[track] = a
                    response += b"Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\n" % (a, a + 1)
                writer.write(response + b"\r\n" + body)
                await writer.drain()
                if op == b"PLAY" and not feed:
                    feed = asyncio.create_task(self.feed(writer, tracks))
                if op == b"TEARDOWN":
                    break
        except (asyncio.IncompleteReadError, OSError):
            pass
        finally:
            if feed:
                feed.cancel()
                await asyncio.gather(feed, return_exceptions=True)
            writer.close()

    async def test_describe_only(self):
        pipe = relay.Relay(self.device, {"video", "listen", "talk"}, probe=True, root=self.root)
        async with pipe.open(asyncio.subprocess.DEVNULL) as tracks:
            self.assertTrue(all(tracks.values()))
        self.assertNotIn(b"PLAY", self.actions)
        self.assertNotIn(b"SETUP", self.actions)

    async def test_media(self):
        pipe = relay.Relay(self.device, {"video", "listen", "talk"}, root=self.root)
        async with asyncio.timeout(16):
            async with pipe.decode() as (video, audio):
                data = await video.readexactly(800 * 450 * 3)
                self.assertGreater(data[(800 * 225 + 400) * 3], 200)
                self.assertEqual(len(await audio.readexactly(relay.PCM)), relay.PCM)
                for _ in range(6):
                    await pipe.speak(bytes(relay.PCM))
                    await asyncio.sleep(0.08)
                self.assertTrue(await asyncio.wait_for(self.reply.wait(), 4))

    async def test_talk_without_listening(self):
        pipe = relay.Relay(self.device, {"video", "talk"}, root=self.root)
        async with asyncio.timeout(16):
            async with pipe.decode() as (video, audio):
                self.assertIsNone(audio)
                self.assertTrue(await video.readexactly(800 * 450 * 3))
                for _ in range(6):
                    await pipe.speak(bytes(relay.PCM))
                    await asyncio.sleep(0.08)
                self.assertTrue(await asyncio.wait_for(self.reply.wait(), 4))
                self.assertNotIn(1, self.tracks)

    async def test_audio_only(self):
        pipe = relay.Relay(self.device, {"listen"}, root=self.root)
        async with asyncio.timeout(12):
            async with pipe.decode() as (video, audio):
                self.assertIsNone(video)
                self.assertTrue(await audio.readexactly(relay.PCM))
                self.assertEqual(self.tracks, {1})

    async def test_speaker_only(self):
        pipe = relay.Relay(self.device, {"talk"}, root=self.root)
        async with asyncio.timeout(12):
            async with pipe.decode() as (video, audio):
                self.assertIsNone(video)
                self.assertIsNone(audio)
                for _ in range(6):
                    await pipe.speak(bytes(relay.PCM))
                    await asyncio.sleep(0.08)
                self.assertTrue(await asyncio.wait_for(self.reply.wait(), 4))
                self.assertEqual(self.tracks, {2})

    async def test_video_only(self):
        pipe = relay.Relay(self.device, {"video"}, root=self.root)
        async with asyncio.timeout(12):
            async with pipe.decode() as (video, audio):
                self.assertIsNone(audio)
                self.assertTrue(await video.readexactly(800 * 450 * 3))
                self.assertEqual(self.tracks, {0})
                with self.assertRaises(ValueError):
                    await pipe.speak(bytes(relay.PCM))


if __name__ == "__main__":
    unittest.main()
