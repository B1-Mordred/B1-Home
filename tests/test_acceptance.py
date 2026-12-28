"""Synthetic acceptance probes. No voice hardware, model or external service."""
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from aiohttp import web
from aiohttp.test_utils import TestServer

from app import checks
from app import web as ui
from app.speakers.model import MODEL


class Acceptance(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.reports = Path(folder.name)
        self.calls = []
        self.waits = []
        self.clock = 10.0
        self.hermes = False
        self.ready_after_wait = True
        self.remote_after_wait = False

        async def service(front, name, *args):
            if name == "router":
                return ["fast", "quality"]
            return self.hermes if name == "hermes" else True

        # Use the actual Web cache and simulate only its underlying services.
        self.front = SimpleNamespace(
            cache=(0, {}), health=ui.Health(), fast="fast", agent="quality",
            step=self.reports / "progress.json", remote=False, research_enabled=False,
            governor=SimpleNamespace(context=65536), router_headers={}, voice_headers={},
            hermes_headers={}, research_headers={},
        )
        self.front.health.check = service
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self.respond)
        self.server = TestServer(app)
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)

    async def respond(self, request):
        path = request.path
        self.calls.append(path)
        if path == "/api/status":
            return web.json_response(await ui.Front.state(self.front))
        if path == "/api/chat":
            probe = (await request.json())["probe"]
            self.calls[-1] = probe
            if probe == "blocked":
                raise web.HTTPForbidden()
            route = "analysis" if probe.startswith("analysis") else "fast"
            packet = json.dumps({"route": route, "text": "OK"})
            return web.Response(text=f"data: {packet}\n\ndata: [DONE]\n\n")
        if path == "/tts":
            self.phrase = await request.text()
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                wav.writeframes(bytes(320))
            return web.Response(body=buf.getvalue())
        return web.json_response({
            "/room-reset": {}, "/room-wake": {"awake": False}, "/room-drop": {},
            "/stt": {"text": getattr(self, "phrase", "")}, "/speaker-ready": {"model": MODEL},
            "/v1/toolsets": {"toolsets": []}, "/health": {"tool_returns": self.calls.count("analysis")},
            "/v1/chat/completions": {"usage": {"completion_tokens": 1}},
        }[path])

    async def advance(self, seconds):
        self.waits.append(seconds)
        self.hermes = self.ready_after_wait
        self.front.remote = self.remote_after_wait
        self.clock += seconds

    async def run_checks(self, context="65536"):
        url = str(self.server.make_url("/")).rstrip("/")
        with (
            patch.multiple(checks, UI=url + "/api/", VOICE=url, HERMES=url, ROUTER=url + "/v1",
                           key=lambda name: "synthetic", Path=lambda path: self.reports,
                           asyncio=SimpleNamespace(sleep=self.advance)),
            patch.dict(os.environ, B1_ANALYSIS_CONTEXT=context),
            patch.object(ui, "time", SimpleNamespace(monotonic=lambda: self.clock)),
            patch.object(ui.resources, "gpu", return_value={}),
        ):
            return await checks.run()

    async def test_transient_hermes_miss_rechecks_only_status_after_cache_expires(self):
        self.assertEqual(await self.run_checks(), 0)
        self.assertEqual(len(self.waits), 1)
        self.assertLessEqual(self.waits[0], 5)
        self.assertEqual(self.calls[:2], ["/api/status"] * 2)
        for action in ("/api/status", "/health"):
            self.assertEqual(self.calls.count(action), 2)
        for action in ("fast", "blocked", "warm", "/tts", "/stt", "/v1/toolsets",
                       "/v1/chat/completions", "analysis"):
            self.assertEqual(self.calls.count(action), 1, action)

    async def test_unavailable_stays_a_failure(self):
        self.ready_after_wait = False
        self.assertEqual(await self.run_checks(), 2)
        self.assertEqual(len(self.waits), 1)
        self.assertEqual(self.calls.count("/api/status"), 2)
        self.assertNotIn("/v1/toolsets", self.calls)
        self.assertNotIn("analysis", self.calls)
        report, = self.reports.glob("check-*.json")
        self.assertIs(json.loads(report.read_text())["hermes"], False)

    async def test_ready_text_only_profile_does_not_wait_or_invoke_tools(self):
        self.hermes = True
        self.assertEqual(await self.run_checks("32768"), 0)
        self.assertEqual(self.waits, [])
        self.assertEqual(self.calls.count("/api/status"), 1)
        self.assertEqual(self.calls.count("analysis_text"), 1)
        self.assertNotIn("analysis", self.calls)
        self.assertNotIn("/health", self.calls)

    async def test_malformed_status_is_not_a_startup_miss(self):
        self.hermes = "false"
        with self.assertRaisesRegex(ValueError, "Dienststatus"):
            await self.run_checks()
        self.assertEqual(self.calls, ["/api/status"])
        self.assertFalse(self.waits)

    async def test_status_redirect_stops_before_any_action(self):
        with patch.object(ui.Front, "state", side_effect=web.HTTPFound("/other")):
            with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
                await self.run_checks()
        self.assertEqual(self.calls, ["/api/status"])
        self.assertFalse(self.waits)

    async def test_remote_on_second_status_stops_before_any_action(self):
        self.remote_after_wait = True
        with self.assertRaisesRegex(RuntimeError, "nur lokal"):
            await self.run_checks()
        self.assertEqual(self.calls, ["/api/status"] * 2)
