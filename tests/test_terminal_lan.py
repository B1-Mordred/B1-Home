"""Exercise the LAN relay with synthetic streams and no network or device access."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app import terminal_lan as lan


class Relay(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sessions = set()
        self.client, self.gateway = asyncio.StreamReader(), asyncio.StreamReader()
        self.to_client = Mock(drain=AsyncMock())
        self.to_gateway = Mock(drain=AsyncMock())
        self.connect = self.enterContext(patch.object(
            lan.asyncio, "open_unix_connection", return_value=(self.gateway, self.to_gateway)))

    async def relay(self):
        await lan.relay(self.client, self.to_client, self.sessions, "test.sock")
        self.to_client.close.assert_called_once_with()
        self.to_gateway.close.assert_called_once_with()
        self.assertFalse(self.sessions)

    async def test_one_way_download_outlives_idle_interval(self):
        self.client.feed_data(b"request")
        chunks = [bytes([i]) * 32768 for i in range(8)]
        with patch.object(lan, "IDLE_TIMEOUT", 0.4):
            task = asyncio.create_task(self.relay())
            for chunk in chunks:
                await asyncio.sleep(0.08)
                self.gateway.feed_data(chunk)
            self.gateway.feed_eof()
            await asyncio.wait_for(task, 2)
        self.to_gateway.write.assert_called_once_with(b"request")
        data = b"".join(call.args[0] for call in self.to_client.write.call_args_list)
        self.assertEqual(data, b"".join(chunks))

    async def test_idle_without_eof_releases_slot(self):
        with patch.object(lan, "IDLE_TIMEOUT", 0.05):
            await asyncio.wait_for(self.relay(), 1)
        self.to_client.write.assert_not_called()
        self.to_gateway.write.assert_not_called()

    async def test_stalled_write_times_out_before_idle(self):
        self.to_client.drain.side_effect = asyncio.Event().wait
        self.gateway.feed_data(b"response")
        with patch.object(lan, "WRITE_TIMEOUT", 0.05):
            await asyncio.wait_for(self.relay(), 1)
        self.to_client.drain.assert_awaited_once()

    async def test_full_relay_rejects_before_opening_gateway(self):
        self.sessions.update(range(48))
        await lan.relay(self.client, self.to_client, self.sessions, "test.sock")
        self.connect.assert_not_awaited()
        self.to_client.close.assert_called_once_with()
        self.assertEqual(len(self.sessions), 48)
