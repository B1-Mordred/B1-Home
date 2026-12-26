"""Signal tests for the real entry point, with only private test sockets."""
import asyncio
from pathlib import Path
import signal
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app import entry


# Redirect only the two socket addresses in the child. Keep the module's actual
# signal handlers and audit hook out of the unittest process.
ENTRY = """
import asyncio, runpy, sys

listen = asyncio.start_server
connect = asyncio.open_unix_connection

async def start(callback, host, port, **kwargs):
    assert (host, port) == ("0.0.0.0", 8787)
    server = await listen(callback, "127.0.0.1", 0, **kwargs)
    async def announce():
        while not server.is_serving():
            await asyncio.sleep(0)
        print(server.sockets[0].getsockname()[1], flush=True)
    asyncio.create_task(announce())
    return server

async def open_local(path):
    assert path == "/socket/b1.sock"
    return await connect(sys.argv[1])

asyncio.start_server = start
asyncio.open_unix_connection = open_local
runpy.run_module("app.entry", run_name="__main__")
"""


class Entry(unittest.IsolatedAsyncioTestCase):
    async def exercise_signal(self, sig, path):
        incoming = asyncio.Queue()
        server = await asyncio.start_unix_server(lambda r, w: incoming.put_nowait((r, w)), path)
        peers = []
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-B", "-W", "always::ResourceWarning", "-c", ENTRY, str(path),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            cwd=Path(__file__).resolve().parents[1],
        )
        try:
            async with asyncio.timeout(8):
                line = await child.stdout.readline()
                if not line:
                    self.fail((await child.stderr.read()).decode())
                for _ in range(2):
                    browser, client = await asyncio.open_connection("127.0.0.1", int(line))
                    peers.append((browser, client))
                    web, upstream = await incoming.get()
                    peers.append((web, upstream))
                client.write(b"ping")
                self.assertEqual(await web.readexactly(4), b"ping")
                upstream.write(b"pong")
                self.assertEqual(await browser.readexactly(4), b"pong")
                child.send_signal(sig)
                _, errors = await child.communicate()
                self.assertEqual(child.returncode, 0, errors.decode())
                self.assertEqual(errors, b"")
                for reader, _ in peers:
                    self.assertEqual(await reader.read(), b"")
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
            server.close()
            for _, writer in peers:
                writer.close()
                await writer.wait_closed()
            await server.wait_closed()

    async def test_stops_with_idle_and_active_connections(self):
        with tempfile.TemporaryDirectory() as tmp:
            for sig in (signal.SIGTERM, signal.SIGINT):
                with self.subTest(signal=sig):
                    await self.exercise_signal(sig, Path(tmp) / sig.name)

    async def test_cancel_during_unix_connect_closes_client(self):
        started = asyncio.Event()
        client = Mock(wait_closed=AsyncMock())

        async def connecting(path):
            started.set()
            await asyncio.Future()

        with patch("asyncio.open_unix_connection", connecting):
            task = asyncio.create_task(entry.proxy(None, client))
            await asyncio.wait_for(started.wait(), 3)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 3)
        client.close.assert_called_once()
        client.wait_closed.assert_awaited_once()

    def test_outgoing_connections_remain_unix_only(self):
        for family in (socket.AF_INET, socket.AF_INET6):
            with self.assertRaises(PermissionError):
                entry.only_local("socket.connect", (SimpleNamespace(family=family),))
        entry.only_local("socket.connect", (SimpleNamespace(family=socket.AF_UNIX),))
