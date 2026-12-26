"""Cancellation without real devices, camera destinations or credentials."""
import asyncio
import os
from pathlib import Path
import signal
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app import listener, shutdown
from app.cameras import link


class Shutdown(unittest.IsolatedAsyncioTestCase):
    async def test_second_signal_does_not_interrupt_cleanup(self):
        started, closing, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        handlers = {}

        async def service():
            started.set()
            try:
                await asyncio.Future()
            finally:
                closing.set()
                await finish.wait()

        loop = asyncio.get_running_loop()
        with patch.object(loop, "add_signal_handler", handlers.__setitem__), \
             patch.object(loop, "remove_signal_handler", handlers.pop):
            async with asyncio.timeout(3):
                task = asyncio.create_task(shutdown.until_signal(service()))
                await started.wait()
                handlers[signal.SIGTERM]()
                await closing.wait()
                handlers[signal.SIGINT]()
                finish.set()
                await task
        self.assertFalse(handlers)

    async def test_stalled_peer_does_not_hold_shutdown_open(self):
        blocked = Mock(wait_closed=AsyncMock(side_effect=asyncio.Event().wait))
        await asyncio.wait_for(shutdown.close_streams(blocked), 3)
        blocked.close.assert_called_once()
        blocked.transport.abort.assert_called_once()

    async def test_camera_stop_closes_both_links_and_removes_readiness(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        devices = {"demo": dict(host="127.0.0.1", http=80, rtsp=554)}
        connected = asyncio.Queue()
        streams = []

        async def connect(host, port):
            peer = Mock(wait_closed=AsyncMock())
            connected.put_nowait((host, port, peer))
            return asyncio.StreamReader(), peer

        with patch("asyncio.open_connection", connect):
            task = asyncio.create_task(link.serve(devices, root))
            try:
                async with asyncio.timeout(4):
                    while not (root / "ready").exists():
                        if task.done():
                            await task
                        await asyncio.sleep(.01)
                    for kind in ("http", "rtsp"):
                        streams.append(await asyncio.open_unix_connection(root / ("demo." + kind)))
                        host, port, peer = await connected.get()
                        self.assertEqual((host, port), ("127.0.0.1", devices["demo"][kind]))
                        self.addCleanup(peer.wait_closed.assert_awaited_once)
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                    self.assertFalse((root / "ready").exists())
                    for reader, _ in streams:
                        self.assertEqual(await reader.read(), b"")
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                for _, writer in streams:
                    writer.close()
                    await writer.wait_closed()

    async def test_cancelled_playback_still_terminates_and_reaps_player(self):
        started = asyncio.Event()

        async def play(data):
            started.set()
            await asyncio.Future()

        player = Mock(returncode=None, communicate=AsyncMock(side_effect=play), wait=AsyncMock())
        with patch.dict(os.environ, B1_AUDIO_OUTPUT="demo"), \
             patch("asyncio.create_subprocess_exec", AsyncMock(return_value=player)):
            async with asyncio.timeout(3):
                task = asyncio.create_task(listener.output(None, b"wave", None, None))
                await started.wait()
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
        player.terminate.assert_called_once()
        player.wait.assert_awaited_once()

    async def test_unresponsive_recorder_is_killed_and_reaped(self):
        recorder = Mock(returncode=None, communicate=AsyncMock(side_effect=TimeoutError), wait=AsyncMock())
        await listener.close_process(recorder)
        recorder.terminate.assert_called_once()
        recorder.kill.assert_called_once()
        recorder.wait.assert_awaited_once()
