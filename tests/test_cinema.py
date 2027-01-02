"""Synthetic files and disposable network doubles. No credentials or real devices."""

import asyncio
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp
import test_speakers as speakers
from device_grants import allow
from aiohttp import web
from aiohttp.test_utils import TestServer
from defusedxml.ElementTree import fromstring

from app.cinema import gateway, language, library, stream, targets, voice
from app.nodes import catalog
from app.speakers import commands

P = "Allgemein"
SOURCE = {"id": "films", "name": "Heimkino", "type": "nas", "project": P, "voices": ["person"]}
TV = {
    "id": "salon",
    "name": "Samsung",
    "room": "Wohnzimmer",
    "type": "samsung",
    "ip": "192.168.10.77",
    "project": P,
}
VIDEO = {
    "type": "movie",
    "ratingKey": "371",
    "title": "Nebel",
    "duration": 65000,
    "thumb": "/library/metadata/371/thumb/12",
    "Role": [{"tag": "Eva Stern"}],
    "Genre": [{"tag": "Science Fiction"}],
    "rating": 8.5,
    "Media": [
        {
            "container": "mkv",
            "Part": [
                {
                    "key": "/library/parts/121/789/file.mkv",
                    "Stream": [{"streamType": 2, "languageCode": "deu", "codec": "aac"}],
                }
            ],
        }
    ],
}


class CameraFree(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.share = self.root / "films"
        self.share.mkdir()
        (self.share / "Sonne.mp4").write_bytes(b"0123456789")
        self.nas = library.NAS(SOURCE, self.root)

    async def test_no_escape_or_swapped_paths(self):
        outside = self.root / "private.mp4"
        outside.write_bytes(b"private")
        (self.share / "link.mp4").symlink_to(outside)
        (self.share / "link").symlink_to(self.root)
        (self.share / ".hidden.mp4").write_bytes(b"secret")
        (row,) = await self.nas.scan()
        self.assertEqual(row["title"], "Sonne")
        self.assertNotIn("private", json.dumps(library.public(row)))
        (self.share / "Sonne.mp4").unlink()
        (self.share / "Sonne.mp4").symlink_to(outside)
        with self.assertRaises(OSError):
            self.nas.open(row)
        for value in (("../", "foo"), ("..", "file"), ("/path",)):
            with self.assertRaises(ValueError):
                library.open_file(self.root, value)

    async def test_music_copy_reports_actual_conversion(self):
        async with aiohttp.ClientSession() as http:
            service = gateway.Gateway({"sources": [SOURCE]}, http, self.root)
            provider = service.library.providers["films"]
            provider.details = AsyncMock(return_value={"audio": ["PCM"]})
            row = dict(id="demo", source="films", title="Probe", kind="track", duration=14000,
                       genres="", mime="audio/wav")
            for mode, expected, mime in (("original", "original", "audio/wav"),
                                         ("copy", "convert", "audio/mpeg"),
                                         ("convert", "convert", "audio/mpeg")):
                session = await service.start(P, "", provider, row, None, {"mode": mode})
                self.assertEqual((session["mode"], session["mime"]), (expected, mime))
                await service.close(service.sessions[session["key"]], False)

    async def test_local_nfo_no_external_entities(self):
        sidecar = self.share / "Sonne.nfo"
        sidecar.write_text(
            "<movie><title>Wintersonne</title><genre>Drama</genre><actor><name>Testperson</name></actor><rating>8.3</rating></movie>"
        )
        (row,) = await self.nas.scan()
        self.assertEqual(
            (row["title"], row["cast"], row["genres"], row["rating"]),
            ("Wintersonne", "Testperson", "Drama", 8.3),
        )
        sidecar.write_text(
            '<!DOCTYPE movie [<!ENTITY x SYSTEM "file:///unavailable">]><movie><title>&x;</title></movie>'
        )
        (row,) = await self.nas.scan()
        self.assertEqual(row["title"], "Sonne")

    async def test_acl_and_resume(self):
        library_ = library.Library({"films": self.nas})
        for project, person in ((P, "other"), ("Anderes Projekt", ""), (P, "name")):
            self.assertEqual((await library_.browse(project, person, {}))["total"], 0)
        data = await library_.browse(P, "person", {"query": "sonne"})
        key = data["items"][0]["id"]
        self.assertEqual((await library_.browse(P, "", {"order": "resume"}))["total"], 0)
        self.assertEqual(
            (await library_.browse(P, "", {"order": "resume", "progress": [key]}))["total"], 1
        )
        self.assertNotIn("Sonne.mp4", str(data))

    async def test_user_order_beats_exact_title_but_voice_resolution_keeps_it(self):
        shelf = library.Library({"films": self.nas})
        (row,) = await self.nas.scan()
        rows = [dict(row, id=str(i), title=f"Alpha {i:02} Test", rating=i%10, added=i)
                for i in range(37)]
        rows.append(dict(row, id="37", title="Test", rating=4, added=12))
        with patch.object(self.nas, "scan", return_value=rows):
            for query in ("Test", "Tes", ""):
                for order, expected in (
                    ("new", sorted(rows, key=lambda r: (-r["added"],r["title"]))),
                    ("rating", sorted(rows, key=lambda r: (-r["rating"],r["title"]))),
                    ("title", rows),
                ):
                    args = dict(query=query, order=order)
                    first = await shelf.browse(P, "", args)
                    second = await shelf.browse(P, "", dict(args, start=36))
                    self.assertEqual([r["title"] for r in first["items"] + second["items"]],
                                     [r["title"] for r in expected])
            spoken = await shelf.browse(P, "person", dict(query="Test"))
            self.assertEqual(spoken["items"][0]["title"], "Test")

    async def test_source_specific_spoken_search(self):
        shelf = library.Library({"films": self.nas})
        for phrase, count in (
            ("Suche in Plex nach Sonne", 0),
            ("Suche auf dem NAS nach Sonne", 1),
            ("Suche in der Mediathek nach Sonne", 1),
        ):
            args = json.loads(voice.parse(phrase)[1])
            self.assertEqual((await shelf.browse(P, "person", args))["total"], count)

    def test_ranges_and_lan_boundary(self):
        self.assertEqual(stream.select_range("bytes=1-3", 5), (206, 1, 4))
        self.assertEqual(stream.select_range("bytes=-2", 5), (206, 3, 5))
        self.assertEqual(stream.select_range("bytes=3-", 5), (206, 3, 5))
        for val in ("bytes=4-2", "bytes=1-2,3-4", "bytes=-0", "bytes=6-", "bytes=-"):
            with self.assertRaises(ValueError):
                stream.select_range(val, 5)
        for url in (
            "http://127.0.0.1:8000/u",
            "http://user@192.168.10.77:9197/u",
            "https://other.invalid:9197/",
        ):
            with self.assertRaises(ValueError):
                targets.local(url, TV["ip"])
        with self.assertRaises(ValueError):
            targets.Target(TV | {"ip": "8.8.8.8"}, None)
        self.assertEqual(targets.elapsed("01:02:03.4"), 3723400)

    async def test_plex_diagnostics_hide_connection_and_response_data(self):
        import socket
        import ssl

        src = SOURCE | {"type": "plex", "url": "https://plex.invalid"}
        (self.root / "films.token").write_text("only-a-test")
        plex = library.Plex(src, self.root, None)
        catalog = library.Library({"films": plex, "disk": self.nas})
        for failure, expected in (
            (TimeoutError("private"), "15 Sekunden"),
            (aiohttp.ClientConnectorDNSError(None, socket.gaierror("private")), "Servernamen"),
            (aiohttp.ClientConnectorCertificateError(None, ssl.CertificateError("private")), "Zertifikat"),
            (aiohttp.ClientConnectorError(None, ConnectionRefusedError("private")), "HTTPS-Verbindung"),
            (json.JSONDecodeError("private", "private", 0), "Antwortformat"),
            (KeyError("private"), "Antwortformat"),
            (library.Problem("Plex verweigert den Zugriff."), "verweigert"),
        ):
            with self.subTest(expected):
                plex.api = AsyncMock(side_effect=failure)
                result = await catalog.browse(P, "", {"refresh": True})
                self.assertEqual(len(result["errors"]), 1)
                self.assertIn(expected, result["errors"][0])
                self.assertEqual(result["total"], 1)
                self.assertNotIn("films", catalog.cache)
                for secret in ("private", "plex.invalid", "only-a-test"):
                    self.assertNotIn(secret, str(result))
                plex.api.assert_awaited_once()
        plex.api = AsyncMock(return_value={"Directory": []})
        self.assertFalse((await catalog.browse(P, "", {}))["errors"])
        plex.api.assert_awaited_once()
        self.assertFalse((await catalog.browse("Anderes Projekt", "", {"refresh": True}))["errors"])
        plex.api.assert_awaited_once()

    async def test_plex_distinguishes_complete_index_timeout_and_cancellation(self):
        src = SOURCE | {"type": "plex", "url": "https://plex.invalid"}
        (self.root / "films.token").write_text("only-a-test")
        plex = library.Plex(src, self.root, None)
        catalog = library.Library({"films": plex})
        plex.scan = AsyncMock(side_effect=TimeoutError())
        result = await catalog.browse(P, "", {})
        self.assertIn("90 Sekunden", result["errors"][0])
        plex.scan = AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await catalog.browse(P, "", {})

    def plex_catalog(self, replies, pages=1):
        (self.root / "films.token").write_text("only-a-test")
        plex = library.Plex(SOURCE | {"type": "plex", "url": "https://plex.invalid"}, self.root, None)
        plex.SLICE_PAGES = pages
        plex.api = AsyncMock(side_effect=replies)
        return library.Library({"films": plex}), plex

    async def test_plex_resumes_between_sections_and_counts_unsupported_items(self):
        sections = {"Directory": [{"key": "1", "type": "movie"}, {"key": "2", "type": "movie"}]}
        catalog, plex = self.plex_catalog([
            sections,
            {"Metadata": [VIDEO, {}], "totalSize": 3},
            {"Metadata": [VIDEO | {"ratingKey": "372"}], "totalSize": 3},
            {"Metadata": [VIDEO | {"ratingKey": "373", "title": "Ende"}]},
        ])
        first = await catalog.browse(P, "", {"refresh": True})
        self.assertEqual((first["total"], first["indexed"], first["pending"]), (1, 1, True))
        self.assertEqual(first["errors"], [])
        item = first["items"][0]
        self.assertNotIn("_part", item)
        await catalog.get(P, "", "films", item["id"])
        for project, voice in [("Anderes Projekt", ""), (P, "andere")]:
            hidden = await catalog.browse(project, voice, {"extend": True})
            self.assertEqual((hidden["total"], hidden["pending"], hidden["indexed"]), (0, False, 0))
        self.assertEqual(plex.api.await_count, 2)
        second = await catalog.browse(P, "", {"extend": True, "query": "Ende"})
        self.assertEqual((second["total"], second["indexed"], second["pending"]), (0, 2, True))
        last = await catalog.browse(P, "", {"extend": True})
        self.assertEqual((last["total"], last["pending"], last["limited"]), (3, False, False))
        self.assertEqual([c.args[1]["X-Plex-Container-Start"] for c in plex.api.await_args_list[1:]], [0, 2, 0])
        self.assertEqual(plex.api.await_args.args[0], "/library/sections/2/all")
        self.assertEqual((await catalog.browse(P, "", {"extend": True}))["total"], 3)
        self.assertEqual(plex.api.await_count, 4)

    async def test_plex_keeps_complete_pages_until_retry_or_denial(self):
        sections = {"Directory": [{"key": "1", "type": "movie"}]}
        for failure in (TimeoutError(), {"Metadata": [], "totalSize": 2}):
            with self.subTest(failure=type(failure).__name__):
                catalog, plex = self.plex_catalog([
                    sections, {"Metadata": [VIDEO], "totalSize": 2}, failure,
                    {"Metadata": [VIDEO | {"ratingKey": "372"}], "totalSize": 2},
                ], pages=2)
                partial = await catalog.browse(P, "", {})
                self.assertEqual((partial["total"], partial["pending"]), (1, True))
                self.assertTrue(partial["errors"])
                old_expiry = catalog.cache["films"].expires
                complete = await catalog.browse(P, "", {"extend": True})
                self.assertEqual(plex.api.await_args.args[1]["X-Plex-Container-Start"], 1)
                self.assertEqual((complete["total"], complete["pending"], complete["errors"]), (2, False, []))
                self.assertGreaterEqual(catalog.cache["films"].expires, old_expiry)

        catalog, plex = self.plex_catalog([
            sections, {"Metadata": [VIDEO], "totalSize": 2}, TimeoutError(),
            library.Problem("Plex verweigert den Zugriff."),
        ])
        await catalog.browse(P, "", {})
        expiry = catalog.cache["films"].expires
        await catalog.browse(P, "", {"extend": True})
        self.assertEqual(catalog.cache["films"].expires, expiry)
        denied = await catalog.browse(P, "", {"extend": True})
        self.assertEqual((denied["total"], denied["pending"]), (0, False))
        self.assertIn("verweigert", denied["errors"][0])
        self.assertNotIn("films", catalog.cache)
        await catalog.browse(P, "", {"extend": True})
        self.assertEqual(plex.api.await_count, 4)

    async def test_plex_time_slice_refresh_expiry_and_limit(self):
        sections = {"Directory": [{"key": "1", "type": "movie"}]}
        page = {"Metadata": [VIDEO], "totalSize": 2}
        catalog, plex = self.plex_catalog([sections, page] * 3, pages=32)
        plex.SLICE_SECONDS = 0
        self.assertTrue((await catalog.browse(P, "", {}))["pending"])
        self.assertTrue((await catalog.browse(P, "", {"refresh": True}))["pending"])
        catalog.cache["films"].expires = 0
        with patch.object(library, "LIMIT", 1):
            last = await catalog.browse(P, "", {})
        self.assertEqual((last["total"], last["pending"], last["limited"]), (1, False, True))
        self.assertEqual([c.args[1]["X-Plex-Container-Start"] for c in plex.api.await_args_list[1::2]], [0, 0, 0])

    async def test_plex_outer_timeout_after_first_page_preserves_results(self):
        catalog, plex = self.plex_catalog([], pages=32)
        async def api(path, params=None):
            if params is None:
                return {"Directory": [{"key": "1", "type": "movie"}]}
            if not params["X-Plex-Container-Start"]:
                return {"Metadata": [VIDEO], "totalSize": 2}
            timeout.reschedule(asyncio.get_running_loop().time())
            await asyncio.sleep(0)
        plex.api = api
        timeout = asyncio.timeout(None)
        with patch.object(library.asyncio, "timeout", return_value=timeout):
            data = await catalog.browse(P, "", {})
        self.assertEqual((data["total"], data["pending"]), (1, True))
        self.assertIn("90 Sekunden", data["errors"][0])

    async def test_cancelled_extension_keeps_only_completed_pages_until_expiry(self):
        sections = {"Directory": [{"key": "1", "type": "movie"}]}
        catalog, plex = self.plex_catalog([
            sections, {"Metadata": [VIDEO], "totalSize": 3}, asyncio.CancelledError(),
            {"Metadata": [VIDEO | {"ratingKey": "372"}]},
            {"offset": 0, "Metadata": [VIDEO], "totalSize": 3},
        ])
        await catalog.browse(P, "", {})
        with self.assertRaises(asyncio.CancelledError):
            await catalog.browse(P, "", {"extend": True})
        partial = await catalog.browse(P, "", {"extend": True})
        self.assertEqual((partial["total"], partial["pending"]), (2, True))
        bad_page = await catalog.browse(P, "", {"extend": True})
        self.assertTrue(bad_page["interrupted"])
        self.assertEqual((bad_page["total"], bad_page["pending"]), (2, True))
        starts = [c.args[1]["X-Plex-Container-Start"] for c in plex.api.await_args_list[1:]]
        self.assertEqual(starts, [0, 1, 1, 2])
        catalog.cache["films"].expires = 0
        catalog.expire()
        self.assertNotIn("films", catalog.cache)
        expired = await catalog.browse(P, "", {"extend": True})
        self.assertEqual((expired["total"], expired["pending"]), (0, False))
        self.assertTrue(expired["errors"])
        self.assertEqual(plex.api.await_count, 5)

    async def test_plex_deferred_sources_do_not_restart_the_others(self):
        sections = {"Directory": [{"key": "1", "type": "movie"}]}
        catalog, plex = self.plex_catalog([sections, {"Metadata": [VIDEO]}])
        with patch.object(library.Plex, "SLICE_SECONDS", 0):
            deferred = await catalog.browse(P, "", {})
        self.assertTrue(deferred["pending"])
        plex.api.assert_not_awaited()
        result = await catalog.browse(P, "", {"extend": True})
        self.assertEqual((result["total"], result["pending"]), (1, False))
        catalog.cache["films"].expires = 0
        self.assertFalse((await catalog.browse(P, "", {"extend": True}))["pending"])
        self.assertEqual(plex.api.await_count, 2)

    async def test_cross_source_read_rechecks_grants_and_cached_results(self):
        for changed in ("first", "last", "cache"):
            with self.subTest(changed=changed):
                first = SimpleNamespace(src=dict(SOURCE), scan=AsyncMock(return_value=await self.nas.scan()))
                last = SimpleNamespace(src=SOURCE | {"id": "last"}, scan=AsyncMock(return_value=[]))

                async def waiting():
                    if changed == "cache":
                        catalog.cache.pop("first")
                    else:
                        catalog.providers[changed].src["voices"] = []
                    return []

                middle = SimpleNamespace(src=SOURCE | {"id": "middle"}, scan=waiting)
                catalog = library.Library({"first": first, "middle": middle, "last": last})
                with self.assertRaises(library.Problem):
                    await catalog.browse(P, "person", {})
                last.scan.assert_not_awaited()

    async def test_waiting_plex_continuation_does_not_restart_a_denied_source(self):
        sections = {"Directory": [{"key": "1", "type": "movie"}]}
        catalog, plex = self.plex_catalog([sections, {"Metadata": [VIDEO], "totalSize": 2}])
        await catalog.browse(P, "", {})
        started, release = asyncio.Event(), asyncio.Event()

        async def denied(path, params=None):
            started.set()
            await release.wait()
            raise library.Problem("Plex verweigert den Zugriff.")

        plex.api = AsyncMock(side_effect=denied)
        first = asyncio.create_task(catalog.browse(P, "", {"extend": True}))
        await asyncio.wait_for(started.wait(), 2)
        second = asyncio.create_task(catalog.browse(P, "", {"extend": True}))
        await asyncio.sleep(0)
        release.set()
        refused, waiting = await asyncio.gather(first, second)
        self.assertIn("verweigert", refused["errors"][0])
        self.assertIn("Zwischenstand fehlt", waiting["errors"][0])
        self.assertFalse(catalog.cache)
        plex.api.assert_awaited_once()

    async def test_plex_decision_keeps_server_text_private_and_never_starts_on_refusal(self):
        src = SOURCE | {"type": "plex", "url": "https://plex.example.org:32400"}
        (self.root / "films.token").write_text("only-a-test")
        g = gateway.Gateway({"sources": [src]}, None, self.root, self.root, True)
        api = g.library.providers["films"]
        row = api.convert(VIDEO)
        api.details = AsyncMock(return_value={})
        g.stream_host = AsyncMock(return_value="local.invalid")
        g.play = AsyncMock()
        remember = self.enterContext(patch.object(g.setup, "remember"))
        tv = SimpleNamespace(mode="samsung")
        for result, expected in (
            ({"generalDecisionCode": "1000", "directPlayDecisionCode": 3001}, "Original 3001"),
            ({"generalDecisionCode": 1001, "directPlayDecisionCode": 3000,
              "transcodeDecisionCode": "1000"}, "Serverumwandlung"),
            ({"generalDecisionCode": 1001, "directPlayDecisionCode": 3000,
              "transcodeDecisionCode": 1001}, "Serverumwandlung"),
            ({"generalDecisionCode": 1001, "directPlayDecisionCode": 3000,
              "transcodeDecisionCode": 4005}, "gibt das Original"),
            ({"generalDecisionCode": 2000}, "Gesamt 2000"),
            ({"generalDecisionCode": "1001", "directPlayDecisionCode": "3000"}, "Gesamt 1001"),
            ({"mdeDecisionCode": 1000}, "keine eindeutige"),
            ({"mdeDecisionCode": 1000, "generalDecisionCode": 2000}, "Gesamt 2000"),
            ({}, "keine eindeutige"),
            ({"generalDecisionCode": 1000, "directPlayDecisionCode": None}, "keine eindeutige"),
            ({"generalDecisionCode": "privat"}, "keine eindeutige"),
        ):
            for mode in ("original", "copy", "convert"):
                with self.subTest(expected=expected, mode=mode):
                    api.api = AsyncMock(return_value=dict(result, generalDecisionText="privat"))
                    with self.assertRaisesRegex(library.Problem, expected) as caught:
                        await g.start(P, "", api, row, tv, {"mode": mode})
                    remember.assert_not_called()
                    g.play.assert_not_awaited()
                    self.assertNotIn("privat", str(caught.exception))
                    self.assertNotIn("Pass", str(caught.exception))
                    api.api.assert_awaited_once()
                    self.assertFalse(g.sessions)
        for response in ({"generalDecisionCode": 1000},
                         {"generalDecisionCode": "1000", "directPlayDecisionCode": 1000}):
            for mode in ("original", "copy", "convert"):
                with self.subTest(response=response, mode=mode):
                    api.api = AsyncMock(return_value=response)
                    session = await g.prepare(P, "", api, row, tv, {"mode": mode})
                    self.assertEqual(session.mode, mode)
                    api.api.assert_awaited_once()
                    self.assertEqual(api.api.await_args.args[1]["hasMDE"], 0)

    async def test_plex_pages_detail_decision_timeline(self):
        src = SOURCE | {"type": "plex", "url": "https://plex.example.org:32400"}
        (self.root / "films.token").write_text("only-a-test")
        g = gateway.Gateway({"sources": [src]}, None, self.root, self.root)
        self.assertEqual(g.library.allowed(P, ""), [])
        g = gateway.Gateway({"sources": [src]}, None, self.root, self.root, True)
        api = g.library.providers["films"]
        api.api = AsyncMock(
            side_effect=[
                {"Directory": [{"key": "1", "type": "movie"}]},
                {"Metadata": [VIDEO], "totalSize": 2},
                {"Metadata": [VIDEO | {"ratingKey": "372"}], "totalSize": 2},
                {"Metadata": [VIDEO]},
                {"generalDecisionCode": 2000},
                {"generalDecisionCode": 1000},
                {},
            ]
        )
        data = await g.library.browse(P, "", {"query": "stern", "rating": 8})
        self.assertEqual(data["total"], 2)
        for val in ("only-a-test", "example.org", "library/parts", "ratingKey"):
            self.assertNotIn(val, str(data))
        args = {"source": "films", "id": data["items"][0]["id"]}
        detail = await g.run(dict(op="details", project=P, voice="", **args))
        self.assertIn("deu", detail["audio"][0])
        row = api.convert(VIDEO)
        with self.assertRaises(library.Problem):
            await api.permit(row, "session")
        await api.permit(row, "session")
        await api.report(row, "session", "playing", 5000)
        self.assertEqual(api.api.await_args.args[1]["time"], 5000)
        with self.assertRaises(ValueError):
            api.convert(
                VIDEO
                | {"Media": [{"container": "mkv", "Part": [{"key": "https://other.invalid/stream"}]}]}
            )

    async def test_tv_transport(self):
        player = targets.Target(TV, None)
        player.soap = AsyncMock(return_value=fromstring("<ok/>"))
        await player.start(
            "http://192.168.10.5:8896/watch/t", "video/mp4", {"title": "A & B"}, 4000, None
        )
        self.assertEqual(
            [c.args[0] for c in player.soap.await_args_list], ["SetAVTransportURI", "Play", "Seek"]
        )
        self.assertIn("A &amp; B", player.soap.await_args_list[0].kwargs["CurrentURIMetaData"])
        player.soap.side_effect = [
            fromstring("<a><CurrentTransportState>PLAYING</CurrentTransportState></a>"),
            fromstring("<a><RelTime>00:00:11</RelTime></a>"),
        ]
        self.assertEqual(await player.status(), ("playing", 11000))
        with self.assertRaises(library.Problem):
            await player.command("louder")

    async def test_cast_playback_status_and_url_ownership(self):
        from unittest.mock import MagicMock

        player = targets.Target(TV | {"type": "cast", "uuid": "ac" * 16}, None)
        cast = MagicMock()
        library_stub = MagicMock()
        library_stub.get_chromecast_from_host.return_value = cast
        url = "http://192.168.10.5:8896/watch/one"
        with patch.dict("sys.modules", {"pychromecast": library_stub}):
            await player.start(url, "video/mp4", {"title": "Film"}, 6200, None)
            self.assertEqual(
                library_stub.get_chromecast_from_host.call_args.args[0][:2], (TV["ip"], 8009)
            )
            controller = cast.media_controller
            self.assertEqual(controller.play_media.call_args.kwargs["current_time"], 6.2)
            self.assertEqual(controller.play_media.call_args.kwargs["url"], url)
            controller.status = SimpleNamespace(
                content_id=url, player_state="PLAYING", adjusted_current_time=9
            )
            self.assertEqual(await player.status(), ("playing", 9000))
            await player.command("seek", 5200)
            controller.seek.assert_called_once_with(5.2)
            controller.status.content_id = "other"
            self.assertEqual(await player.status(), ("stopped", 0))

    async def test_device_lease_and_peer(self):
        g = gateway.Gateway(
            {"sources": [SOURCE], "targets": [TV], "bind": "192.168.10.5"}, None, self.root
        )
        player = g.targets["salon"]
        player.start = AsyncMock()
        player.status = AsyncMock(return_value=("playing", 1500))
        player.command = AsyncMock()
        g.library.providers["films"].details = AsyncMock(return_value={"audio": []})
        (row,) = await self.nas.scan()
        args = {
            "project": P,
            "voice": "",
            "source": "films",
            "id": row["id"],
            "device": "salon",
            "binding": player.info()["binding"],
            "op": "start",
        }
        async def play():
            ticket = (await g.run(args))["ticket"]
            return await g.run({"op": "playPrepared", "project": P, "voice": "", "ticket": ticket})
        result = await play()
        with self.assertRaises(library.Problem):
            await play()
        req = SimpleNamespace(match_info={"key": result["key"]}, remote="192.168.10.50")
        with self.assertRaises(web.HTTPForbidden):
            await g.stream(req, "lan")
        with self.assertRaises(web.HTTPForbidden):
            await g.stream(req, "web")
        with self.assertRaises(ValueError):
            await g.run({"project": P, "voice": "person", "key": result["key"], "op": "beat"})
        s = g.sessions[result["key"]]
        self.assertEqual(
            (await g.run({"project": P, "voice": "", "key": s.key, "op": "beat"}))["position"], 1500
        )
        s.deadline = 0
        with self.assertRaises(web.HTTPForbidden):
            await g.stream(req, "lan")
        await g.close(s)
        player.command.assert_awaited_once_with("stop")

    def test_voice_commands(self):
        for phrase in (
            "Spiele Interstellar im Wohnzimmer ab",
            "Zeig mir neue Filme",
            "Spule 30 Sekunden zurück",
            "Schalte den Samsung ein",
            "Spiele den zweiten Film auf Deutsch und aktiviere den Kinomodus",
        ):
            self.assertEqual(commands.parse(phrase).name, "cinema")
        self.assertEqual(
            json.loads(voice.parse("Spiele Interstellar im Wohnzimmer ab")[1])[:2],
            ["interstellar", "wohnzimmer"],
        )
        self.assertIsNone(voice.parse("Spiele Musik und lösche danach alle Filme ab"))
        with self.assertRaises(library.Problem):
            voice.select([TV, TV], "wohnzimmer")

    def test_display_aliases_match_only_authorized_receivers(self):
        terminal = TV | {"id": "term.one", "type": "terminal", "name": "Wanddisplay"}
        kitchen = TV | {"id": "kitchen", "room": "Küche"}
        philips = TV | {"id": "other", "name": "Philips OLED", "type": "dlna"}
        for noun in ("TV", "T V", "Te Vau", "Fernseher", "Smart-TV", "Samsung", "Fernsehgerät"):
            cmd = voice.parse(f"Spiele Interstellar auf dem {noun} im Wohnzimmer ab.")
            self.assertEqual(cmd[0], "start")
            title, where, *_ = json.loads(cmd[1])
            self.assertEqual(title, "interstellar")
            self.assertIs(voice.select([terminal, TV, kitchen], where), TV)
        self.assertIs(voice.select([TV, kitchen], "Smart TV in der Küche"), kitchen)
        self.assertIs(voice.select([TV, philips], "Philips im Wohnzimmer"), philips)
        self.assertIs(voice.select([TV, kitchen], "Wohnzimmer-TV"), TV)
        for devices, name in (
            ([terminal], "TV im Wohnzimmer"),
            ([TV, philips], "TV"),
            ([TV, philips], "TV im Wohnzimmer"),
            ([TV], "TV im Bad"),
        ):
            with self.assertRaises(library.Problem):
                voice.select(devices, name, "salon")

    def test_media_scope_and_argument_derivation(self):
        for phrase in (
            "Wer spielt im Film Interstellar?",
            "Wie funktioniert Plex?",
            "Erkläre mir, wie ich einen Film auf dem TV abspielen kann.",
            "Stelle das Licht im Wohnzimmer auf 50 Prozent.",
            "Spiele Polarlicht nicht auf dem TV ab",
            "Schalte den TV aus und starte Plex",
            "Finde im Internet Filme mit Sandra Bullock",
        ):
            self.assertIsNone(voice.parse(phrase), phrase)
        for phrase, label, expected in (
            ("Könntest du am TV im Wohnzimmer etwas leiser machen?", "mediaQuieter", "quieter"),
            ("Würdest du bitte Plex auf dem Fernseher im Wohnzimmer öffnen?", "mediaPlex", "plex"),
            ("Kannst du den TV im Wohnzimmer bitte einschalten?", "mediaWake", "wake"),
            ("Mach die Glotze im Wohnzimmer aus.", "mediaOff", "off"),
        ):
            t = language.normalized(phrase)
            self.assertEqual(voice.parse(phrase)[0], "interpret")
            self.assertIn(label, language.choices(t))
            verb, arg, *_ = language.resolve(t, label, [TV])
            self.assertEqual(verb, "tv")
            op, where = json.loads(arg)
            self.assertEqual(op, expected)
            self.assertIs(voice.select([TV], where), TV)
        for phrase, expected in (
            ("Spule bitte zwei Minuten vor", "120000"),
            ("Spring im Film bitte dreissig Sekunden zurück", "-30000"),
        ):
            t = language.normalized(phrase)
            self.assertEqual(language.choices(t), ["mediaSeek"])
            self.assertEqual(language.resolve(t, "mediaSeek", [TV])[:2], ("seek", expected))
        t = "ich hätte lust auf interstellar auf dem wohnzimmer-tv"
        self.assertNotIn("mediaWake", language.choices(t))
        _, arg, _, filters = language.resolve(t, "mediaPlay", [TV])
        self.assertIs(voice.select([TV], json.loads(arg)[1]), TV)
        self.assertIn("interstellar", filters["spoken"])

    async def test_complete_spoken_title_and_collisions(self):
        (self.share / "Sonne Mond.mp4").write_bytes(b"synthetic")
        shelf = library.Library({"films": self.nas})
        for phrase, count in (
            ("ich hätte heute lust auf sonnenlicht", 0),
            ("lass mal sonne laufen", 1),
            ("lass mal sonne mond laufen", 2),
        ):
            data = await shelf.browse(P, "person", {"spoken": phrase})
            self.assertEqual(data["total"], count)
        self.assertEqual((await shelf.browse(P, "other", {"spoken": "sonne"}))["total"], 0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Optionaler FFmpeg-Dienst")
    async def test_real_ffmpeg_conversion(self):
        file = self.share / "Sonne.mp4"
        await asyncio.to_thread(
            subprocess.run,
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=size=320x240:duration=1",
                "-f", "lavfi", "-i", "anullsrc=r=48000:d=1",
                "-map", "0:v", "-map", "1:a", "-map", "1:a", "-c:a", "aac",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(file),
            ],
            check=True,
        )
        async with aiohttp.ClientSession() as http:
            g = gateway.Gateway({"sources": [SOURCE]}, http, self.root)
            (row,) = await self.nas.scan()
            async with TestServer(g.app("loop")) as raw, TestServer(g.app("web")) as server:
                g.loopback = str(raw.make_url("/watch/"))
                for audio, mode in ((0, "original"), (1, "original"), (0, "copy"),
                                    (1, "copy"), (0, "convert"), (1, "convert")):
                    obj = await g.run(
                        {
                            "op": "start",
                            "project": P,
                            "voice": "",
                            "source": "films",
                            "id": row["id"],
                            "mode": mode,
                            "audio": audio,
                        }
                    )
                    expected = "convert" if audio and mode == "original" else mode
                    self.assertEqual(obj["mode"], expected)
                    self.assertEqual(g.sessions[obj["key"]].audio, audio)
                    async with http.get(server.make_url("/watch/" + obj["key"])) as res:
                        data = await res.read()
                        self.assertEqual(res.status, 200)
                        self.assertEqual(b"moof" in data, expected != "original")
                        self.assertGreater(len(data), 512)
                    await g.close(g.sessions[obj["key"]])


class CinemaWeb(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.s = self.front.sessions[self.sid]
        self.media = self.front.desk.cinema
        self.media.enabled = True
        root = Path(self.temp.name)
        (root / "films").mkdir()
        (root / "films/Polarlicht.mp4").write_bytes(b"abcdefghij")
        self.gw = gateway.Gateway({"sources": [SOURCE | {"voices": ["*"]}]}, None, root)
        self.gw.library.providers["films"].details = AsyncMock(
            return_value={"audio": [], "duration": 60000}
        )
        runner = web.AppRunner(self.gw.app("web"))
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        self.media.socket = str(root / "gateway.sock")
        await web.UnixSite(runner, self.media.socket).start()
        await self.media.open()
        self.addAsyncCleanup(self.media.shutdown)

    async def api(self, op, **args):
        r = await self.post("cinema", project=P, op=op, **args)
        data = await r.json()
        self.assertEqual(r.status, 200, str(data))
        return data

    async def play(self, target="browser"):
        (item,) = (await self.api("list"))["items"]
        return await self.api("start", target=target, source=item["source"], id=item["id"])

    async def test_browser_and_revocation(self):
        play = await self.play()
        self.assertNotIn("key", play)
        url = "/api/cinema/watch/" + play["id"]
        res = await self.client.get(url, headers={"Range": "bytes=2-5"})
        self.assertEqual(res.status, 206)
        self.assertEqual(await res.read(), b"cdef")
        self.assertEqual((await self.client.head(url)).headers["Content-Length"], "10")
        self.assertEqual((await self.client.get(url, headers={"Range": "bytes=20-"})).status, 416)
        await self.api("event", id=play["id"], state="playing", position=14000)
        v = self.media.local(self.s)
        v.seen = True
        await self.api("control", id=v.id, command="stop")
        self.assertEqual((await self.api("list", order="resume"))["items"][0]["offset"], 14000)
        self.assertFalse(self.gw.sessions)
        play = await self.play()
        self.s["private"] = True
        self.assertEqual((await self.client.get("/api/cinema/watch/" + play["id"])).status, 403)
        self.assertEqual((await self.post("cinema", project=P, op="list")).status, 403)
        self.s["private"] = False
        self.cap(1)
        self.assertEqual((await self.post("cinema", project=P, op="list")).status, 403)

    async def test_resume_and_details_share_progress_including_completed_zero(self):
        for pos, offset in ((12000, 12000), (57000, 57000), (57600, 0), (60000, 0)):
            play = await self.play()
            item = play["item"]
            await self.api("event", id=play["id"], state="playing", position=100)
            await self.api("event", id=play["id"], state="stopped", position=pos)
            detail = await self.api("details", source=item["source"], id=item["id"])
            self.assertEqual(detail["offset"], offset)
            self.assertEqual((await self.api("list"))["items"][0]["offset"], offset)
            self.assertEqual((await self.api("list", order="resume"))["total"], int(bool(offset)))

    async def test_browser_tab_ownership_and_stale_events(self):
        a, b = "a" * 32, "b" * 32
        (row,) = (await self.api("list"))["items"]
        started = await self.api("start", target="browser", tab=a, source=row["source"], id=row["id"])
        old = started["id"]
        await self.api("event", tab=a, id=old, state="playing", position=16000)
        other = (await self.api("current", tab=b))["players"][0]
        self.assertFalse(other["owner"])
        self.assertNotIn("lane", other)
        for tab in (b, "", None):
            stale = await self.post("cinema", project=P, op="event", tab=tab, id=old,
                                    state="stopped", position=9000)
            self.assertEqual(stale.status, 403)
        await self.api("takeover", id=old, tab=b)
        current = (await self.api("current", tab=b))["players"][0]
        self.assertTrue(current["owner"])
        self.assertEqual(current["position"], 16000)
        self.assertNotEqual(current["id"], old)
        self.assertEqual((await self.client.get("/api/cinema/watch/"+old)).status, 403)
        stale = await self.post("cinema", project=P, op="event", tab=a, id=old,
                                state="stopped", position=9000)
        self.assertEqual(stale.status, 403)
        await self.api("control", tab=a, id=current["id"], command="stop")
        self.assertEqual((await self.api("list", order="resume"))["items"][0]["offset"], 16000)

    async def test_wipe_revokes_pending_media_without_changing_policy(self):
        self.cap(2)
        desk = self.front.desk
        with desk.db:
            desk.db.execute("INSERT INTO cinema_history VALUES('Andere','','a','b',5000,0,'')")
        for active in (False, True):
            play = await self.play()
            v = self.media.local(self.s)
            await self.api("event", id=play["id"], state="playing", position=14000)
            v.seen = True
            if not active:
                await self.api("control", id=v.id, command="stop")
                self.assertEqual(len(self.media.history(v.access)), 1)
            epoch = desk.policy.view(P)["epoch"]
            with desk.db:
                desk.wipe(P)
            await asyncio.gather(v.task, return_exceptions=True)
            self.assertEqual(desk.policy.view(P)["epoch"], epoch)
            with self.assertRaises(ValueError):
                v.access.check()
            self.assertEqual(self.media.history(self.media.access(self.s)), {})
            self.assertIsNone(self.media.local(self.s))
            self.assertEqual(desk.db.execute(
                "SELECT position FROM cinema_history WHERE project='Andere'"
            ).fetchone()[0], 5000)

        real = self.media.call

        async def erase_during_start(access, op, **args):
            result = await real(access, op, **args)
            if op == "start":
                with desk.db:
                    desk.wipe(P)
            return result

        with patch.object(self.media, "call", side_effect=erase_during_start):
            (item,) = (await self.api("list"))["items"]
            response = await self.post("cinema", project=P, op="start", target="browser",
                                       source=item["source"], id=item["id"])
            self.assertEqual(response.status, 403)
        self.assertFalse(self.media.active)
        self.assertFalse(self.gw.sessions)
        play = await self.play()
        await self.api("event", id=play["id"], state="playing", position=7000)
        await self.api("event", id=play["id"], state="stopped", position=7000)
        self.assertEqual((await self.api("list", order="resume"))["items"][0]["offset"], 7000)

    async def test_manual_remote_does_not_inherit_setup_or_tool_access(self):
        desk = self.front.desk
        screen = self.living_room()
        self.assertNotIn("salon", [t["id"] for t in (await self.api("state"))["targets"]])
        self.assertEqual((await self.post("cinema", project=P, op="device",
                                          target="salon", command="louder")).status, 403)
        desk.set_policy(P, 4, dict(cinema=0, home=0))
        await self.api("setup", action="unlock", code=self.code)
        self.assertEqual((await self.post("cinema", project=P, op="device",
                                          target="salon", command="louder")).status, 403)
        screen.command.assert_not_awaited()
        allow(desk, P, "cinema", screen.info(), session=self.s)
        items = (await self.api("state"))["targets"]
        self.assertIn("salon", [t["id"] for t in items])
        self.assertNotIn("binding", str(items))
        self.assertNotIn("browser", [t["id"] for t in items])
        await self.api("device", target="salon", command="louder")
        screen.command.assert_awaited_once_with("louder")
        self.assertEqual((await self.post("cinema", project=P, op="device",
                                          target="salon", command="pair")).status, 403)
        screen.row["ip"] = "192.168.10.70"
        self.assertEqual((await self.post("cinema", project=P, op="device",
                                          target="salon", command="louder")).status, 403)
        self.assertEqual(screen.command.await_count, 1)
        self.gw.targets.clear()
        for op in ("state", "list", "start"):
            self.assertEqual((await self.post("cinema", project=P, op=op, target="browser")).status, 403)

    async def test_revoke_after_wake_prevents_start(self):
        desk = self.front.desk
        screen = self.living_room()
        screen.row.update(autoWake=True, mac="02:00:00:00:00:10", wakeSeconds=0)
        allow(desk, P, "cinema", screen.info(), session=self.s)
        (item,) = (await self.api("list"))["items"]

        async def revoke(op):
            self.assertEqual(op, "wake")
            desk.rights.forget(P, "cinema", screen.info())
            allow(desk, P, "cinema", screen.info(), session=self.s)

        screen.command.side_effect = revoke
        response = await self.post("cinema", project=P, op="start", target="salon",
                                   source=item["source"], id=item["id"])
        self.assertNotEqual(response.status, 200)
        screen.command.assert_awaited_once_with("wake")
        screen.start.assert_not_awaited()
        self.assertFalse(self.gw.sessions)

    async def test_test_media_needs_current_permission_after_generation(self):
        desk = self.front.desk
        screen = self.living_room()
        self.cap(4)
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]

        async def can_test():
            view = await self.api("setup", action="overview", grant=grant)
            return next(t["canTest"] for t in view["entries"] if t["id"] == "salon")

        self.assertFalse(await can_test())
        desk.set_policy(P, 4, dict(cinema=0, home=0))
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        allow(desk, P, "cinema", screen.info(), session=self.s)
        self.assertTrue(await can_test())
        for change in ("revoke", "pair", "none"):
            async def generate():
                if change == "revoke":
                    desk.rights.forget(P, "cinema", screen.info())
                elif change == "pair":
                    screen.pairing = "c" * 32
                return b"clip", None

            allow(desk, P, "cinema", screen.info(), session=self.s)
            process = SimpleNamespace(communicate=generate, returncode=0)
            with patch("app.cinema.provision.asyncio.create_subprocess_exec", AsyncMock(return_value=process)):
                res = await self.post("cinema", project=P, op="setup", action="test",
                                      grant=grant, args={"id": "salon"})
            self.assertEqual(res.status == 200, change == "none")
            self.assertEqual(screen.start.await_count, int(change == "none"))

    async def test_auto_wake_requires_device_control(self):
        self.cap(2)
        receiver = targets.Target(
            {
                "id": "fernseher",
                "type": "samsung",
                "name": "TV",
                "room": "Wohnzimmer",
                "project": P,
                "ip": "192.168.10.11",
                "mac": "02:00:00:00:00:10",
                "autoWake": True,
            },
            None,
        )
        receiver.command = AsyncMock()
        self.gw.targets["fernseher"] = receiver
        allow(self.front.desk, P, "cinema", receiver.info(), session=self.s)
        self.gw.bind = "192.168.10.15"
        (item,) = (await self.api("list"))["items"]
        self.assertIn("fernseher", [t["id"] for t in (await self.api("state"))["targets"]])
        res = await self.post(
            "cinema", project=P, op="start", target="fernseher", source=item["source"], id=item["id"]
        )
        self.assertEqual(res.status, 403)
        receiver.command.assert_not_awaited()

    def living_station(self):
        displays = self.front.desk.world.displays
        displays.enabled = True
        displays.w.enabled = True
        r = {
            "name": "labor",
            "p": P,
            "room": "Labor",
            "fixed": True,
            "client": "linux",
            "profile": "full",
            "s": self.s,
            "identity": "one",
            "epoch": displays.w.epoch(P),
            "expires": float("inf"),
            "last": time.monotonic(),
            "talk": False,
            "camera": False,
        }
        displays.clients[catalog.digest(b"token")] = r
        return r

    async def test_browser_command_revoked_before_terminal_poll(self):
        desk = self.front.desk
        self.living_station()
        who = await self.media_speaker()
        target = {"id": "term.labor", "binding": catalog.digest(b"token")}
        allow(desk, P, "screen", target, session=self.s, voice=who)
        (item,) = (await self.api("list"))["items"]
        player = await self.media.start(self.media.access(self.s, who, self.h.serial),
                                        dict(target=target["id"], source=item["source"], id=item["id"]))
        await self.api("control", id=player.id, command="pause")
        await self.api("control", id=player.id, command="seek", position=10000)
        self.assertEqual(player.pending_position, 10000)
        # Replacing just the controller grant does not authorize an old command.
        allow(desk, P, "screen", target, session=self.s)
        current = (await desk.world.displays.exchange("poll", "token", {"client": "linux"}))["media"]
        self.assertEqual(current["pending"], 0)
        self.assertFalse(current["command"])
        self.assertIsNone(current["pendingPosition"])
        await self.api("control", id=player.id, command="seek", delta=30000)
        self.assertEqual(player.pending_position, 30000)
        desk.rights.forget_browser(self.s["deviceBrowser"])
        current = await desk.world.displays.exchange(
            "media", "token", dict(id=player.id, state="playing", position=5))
        self.assertFalse(current["command"])
        self.assertIsNone(current["pendingPosition"])
        await self.media.control(player, "seek", 50, relative=True)
        self.assertEqual(player.pending_position, 55)
        self.assertEqual(set(player.command), {"serial", "sequence", "cmd", "position"})

    async def test_terminal_binding(self):
        r = self.living_station()
        displays = self.front.desk.world.displays
        allow(self.front.desk, P, "screen", {"id": "term.labor", "binding": catalog.digest(b"token")}, session=self.s)
        v = await self.play("term.labor")
        self.assertIsNone(self.media.local(self.s))
        self.assertEqual(self.media.station(r).id, v["id"])
        res = await displays.exchange(
            "media", "token", {"id": v["id"], "state": "playing", "position": 5}
        )
        self.assertEqual(res["state"], "playing")
        from app import terminal_gateway
        from app.world import terminal

        sock = str(Path(self.temp.name) / "screen.sock")
        self.enterContext(patch.object(terminal, "SOCKET", sock))
        await displays.start()
        self.addAsyncCleanup(displays.close)
        headers = {"Host": "192.168.10.7:8843", "Range": "bytes=3-5"}
        async with (
            TestServer(terminal_gateway.app("192.168.10.7", sock)) as srv,
            aiohttp.ClientSession() as client,
        ):
            url = srv.make_url("/view/watch/" + v["id"])
            self.assertEqual((await client.get(url, headers=headers)).status, 403)
            for cookie, status in (("bad", 403), ("token", 206)):
                async with client.get(url, headers=headers, cookies={"__Host-b1view": cookie}) as result:
                    self.assertEqual(result.status, status)
                    if status == 206:
                        self.assertEqual(await result.read(), b"def")
        r["identity"] = "two"
        with self.assertRaises(ValueError):
            self.media.station(r)
        r["shared"] = True
        self.assertFalse(self.media.stations(P))

    def living_room(self, voices=None):
        device = targets.Target(TV | {"voices": ["*"] if voices is None else voices}, None)
        device.start = AsyncMock()
        device.command = AsyncMock(return_value="OK")
        device.status = AsyncMock(return_value=("playing", 0))
        self.gw.targets["salon"] = device
        self.gw.bind = "192.168.10.15"
        return device

    async def media_speaker(self, rights=("cinema", "semantic")):
        self.qualified_selection()
        profile = self.register(rights=list(rights))
        for device in self.gw.targets.values():
            allow(self.front.desk, P, "cinema", device.info(), voice=profile)
        await self.arm()
        self.bypass_signal()
        return profile

    async def request_media(self, text, label, i=1, **extra):
        self.text = text
        self.up.message = {"content": json.dumps({"intent": label, **extra})}
        return (await (await self.speak(i)).json())["answer"]

    def setup_device(self):
        from app.discovery.lan import key

        root = Path(self.temp.name)
        store = root / ".private"
        store.mkdir()
        self.gw.setup.store = store
        self.gw.setup.path = store / "media.json"
        self.gw.setup.hints = root / "players.json"
        self.gw.bind = "192.168.10.15"
        ident = "ac" * 16
        ref = key("media", ident)
        now = time.monotonic()
        hint = {"ip": TV["ip"], "uuid": ident, "via": "SSDP"}
        self.gw.setup.hints.write_text(json.dumps({"at": now, "players": {ref: hint}}))
        directory = self.front.desk.discovery
        directory.path = root / "directory.json"
        row = {"id": ref, "kind": "media", "via": "SSDP"}
        directory.path.write_text(json.dumps({"at": now, "status": "ready", "items": [row]}))
        directory.clear(P)

        async def inspect(player):
            player.identity = ("Samsung", "S90", "Salon")

        self.startpatch(patch.object(targets.Target, "discover", inspect))
        return ref

    async def test_owner_setup_does_not_raise_media_permissions(self):
        ref = self.setup_device()
        desk = self.front.desk
        desk.set_policy(P, 4, dict(cinema=0, home=1, nodes=0))
        policy = desk.policy.view(P)
        self.assertEqual((await (await self.client.get("/api/status")).json())["cinema"],
                         {"project": P, "setupOnly": True})
        self.assertFalse(desk.discovery.state(P)["devices"])
        wrong = await self.post("cinema", project=P, op="setup", action="unlock", code="wrong")
        self.assertEqual(wrong.status, 422)
        self.assertNotIn("mediaGrant", self.s)
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        overview = await self.api("setup", action="overview", grant=grant)
        self.assertFalse(overview["plexLogin"])
        (found,) = (await self.api("setup", action="discover", grant=grant))["devices"]
        self.assertEqual(found["ref"], ref)
        row = dict(group="targets", ticket=found["ticket"], type="samsung", name="TV", room="Salon")
        saved = await self.api("setup", action="register", grant=grant, args=row)
        target = self.gw.targets[saved["id"]]
        target.command = AsyncMock(return_value="OK")
        await self.api("setup", grant=grant, action="probe", args={"id": saved["id"]})
        target.command.assert_awaited_once_with("probe")
        target.samsung = AsyncMock(return_value="{}")
        response = await self.api("setup", grant=grant, action="pair", args={"id": saved["id"]})
        target.samsung.assert_awaited_once_with("pair", defer=True)
        self.assertEqual(set(response), {"text"})
        first_pair = target.file.read_text()
        first_binding = target.info()["binding"]
        allow(desk, P, "cinema", target.info(), session=self.s)
        await self.api("setup", grant=grant, action="pair", args={"id": saved["id"]})
        self.assertNotEqual(first_pair, target.file.read_text())
        self.assertNotEqual(first_binding, target.info()["binding"])
        self.assertFalse(desk.rights.allowed(P, self.s, "cinema", target.info()))
        last_pair = target.file.read_text()
        for action, extra in (("probe", {"command": "off"}), ("off", {}), ("test", {})):
            result = await self.post("cinema", project=P, op="setup", action=action,
                                     grant=grant, args={"id": saved["id"], **extra})
            self.assertEqual(result.status, 403)
        for op in ("device", "current", "list", "state", "start"):
            result = await self.post("cinema", project=P, op=op, target=saved["id"],
                                     command="off", owner=True, grant=grant)
            self.assertEqual(result.status, 403)
        self.assertEqual(target.command.await_count, 1)
        self.assertEqual(desk.policy.view(P), policy)
        with self.assertRaises(ValueError):
            self.media.access(self.s, voice="synthetic").setup()
        async def late_pair(*args, **kwargs):
            self.s.pop("mediaGrant")
            return "changed"

        target.samsung.side_effect = late_pair
        result = await self.post("cinema", project=P, op="setup", action="pair",
                                 grant=grant, args={"id": saved["id"]})
        self.assertEqual(result.status, 403)
        self.assertEqual(target.file.read_text(), last_pair)
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        await self.api("setup", action="lock", grant=grant)
        result = await self.post("cinema", project=P, op="setup", action="overview", grant=grant)
        self.assertNotEqual(result.status, 200)

    async def test_owner_media_setup_and_ordinary_limits(self):
        desk = self.front.desk
        for cinema, home, label in ((2, 3, "Mediathek"), (3, 2, "Smart Home")):
            levels = dict(cinema=cinema, home=home, nodes=3)
            desk.set_policy(P, 4, levels)
            grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
            await self.api("setup", action="overview", grant=grant)
            with self.assertRaises(ValueError):
                await self.media.device(self.media.access(self.s), "example", "probe")
            desk.set_policy(P, 3, levels)
            status = await (await self.client.get("/api/status")).json()
            self.assertIn(label, status["cinema"]["setupBlock"])
            denied = await self.post("cinema", project=P, op="setup", action="unlock",
                                     code=self.code, owner=True)
            self.assertEqual(denied.status, 403)
            self.assertIn(label, (await denied.json())["error"]["message"])
        desk.set_policy(P, 3, dict(cinema=3, home=3, nodes=3))
        await self.api("setup", action="unlock", code=self.code)
        desk.set_policy(P, 4, dict(cinema=2, home=3))
        with patch.object(desk.policy, "maximum", 3):
            denied = await self.post("cinema", project=P, op="setup", action="unlock", code=self.code)
            self.assertEqual(denied.status, 403)

    async def test_media_grant_ends_on_round_trip(self):
        for other, hidden in ((P, True), ("Anderes", False)):
            grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
            for name, mode in ((other, hidden), (P, False)):
                response = await self.post("knowledge", action="settings", project=name,
                                           private=mode, voiceMemory=False)
                self.assertEqual(response.status, 200)
            result = await self.post("cinema", project=P, op="setup", action="overview", grant=grant)
            with self.subTest(private=hidden):
                self.assertNotEqual(result.status, 200)

    async def test_owner_media_setup_revocation(self):
        desk = self.front.desk
        desk.set_policy(P, 4, dict(cinema=2, home=3))
        for project, private in (("Anderes", False), (P, True)):
            grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
            for name, mode in ((project, private), (P, False)):
                response = await self.post("knowledge", action="settings", project=name,
                                           private=mode, voiceMemory=False)
                self.assertEqual(response.status, 200)
                result = await self.post("cinema", project=P, op="setup", action="overview", grant=grant)
                self.assertNotEqual(result.status, 200)
        for field in ("stopped", "remote"):
            with patch.object(desk.policy if field == "stopped" else self.front, field, True):
                with self.assertRaises(ValueError):
                    await self.media.request(self.s, dict(op="setup", project=P, action="unlock", code=self.code))
        with patch.dict(self.s, expiry=0):
            with self.assertRaises(ValueError):
                self.media.access(self.s).setup()
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]

        async def revoke(*args, **kwargs):
            self.s.pop("mediaGrant")
            return {}

        with patch.object(self.media, "_rpc", side_effect=revoke):
            result = await self.post("cinema", project=P, op="setup", action="overview", grant=grant)
            self.assertEqual(result.status, 403)

    async def test_project_alerts_and_approved_setup(self):
        ref = self.setup_device()
        status = await (await self.client.get("/api/status")).json()
        notice = status["newDevices"]
        self.assertEqual(notice["count"], 1)
        for private in (ref, TV["ip"], "Salon"):
            self.assertNotIn(private, str(notice))
        self.assertEqual((await self.post("discovery/seen", project=P, batch="old")).status, 409)
        self.assertEqual((await self.post("discovery/seen", **notice)).status, 200)
        self.assertNotIn("newDevices", await (await self.client.get("/api/status")).json())
        denied = await self.post("cinema", project=P, op="setup", action="unlock", code="wrong")
        self.assertNotEqual(denied.status, 200)
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        (found,) = (await self.api("setup", action="discover", grant=grant))["devices"]
        self.assertEqual((found["ref"], found["model"], found["type"]), (ref, "S90", "samsung"))
        self.assertNotIn(TV["ip"], str(found))
        row = {
            "group": "targets",
            "ticket": found["ticket"],
            "type": "samsung",
            "room": "Wohnzimmer",
            "name": "Samsung",
            "autoWake": True,
            "mac": "01:02:03:04:05:06",
        }
        for token, changes in (("bad", {}), (grant, {"voices": ["*"]})):
            result = await self.post(
                "cinema", project=P, op="setup", action="register", grant=token, args=row | changes
            )
            self.assertNotEqual(result.status, 200)
        self.assertFalse(self.gw.targets)
        path = self.gw.setup.hints
        old = path.read_text()
        path.write_text(old.replace(TV["ip"], "192.168.10.76"))
        changed = await self.post(
            "cinema", project=P, op="setup", action="register", grant=grant, args=row
        )
        self.assertNotEqual(changed.status, 200)
        path.write_text(old)
        saved = await self.api("setup", action="register", grant=grant, args=row)
        restored = gateway.Gateway(
            {"sources": []}, None, Path(self.temp.name), store=self.gw.setup.store
        )
        target = restored.targets[saved["id"]]
        self.assertEqual(target.row["discovery"], ref)
        self.assertEqual(target.row["voices"], [])
        self.assertTrue(target.row["autoWake"])
        self.assertEqual(self.media.registered, {ref: P})
        self.assertEqual(self.gw.setup.registered(), {ref: P})
        self.assertNotIn(TV["ip"], json.dumps(self.gw.setup.registered(labels=True)))
        directory = self.front.desk.discovery
        directory.erase(P)
        self.assertIsNone(directory.notice(P))
        (registered,) = directory.state(P)["devices"]
        self.assertTrue(registered["managed"])
        self.assertEqual((registered["name"], registered["room"]), ("Samsung", "Wohnzimmer"))
        self.front.desk.set_policy("Anderes", 4, dict(nodes=4, home=4, cinema=4))
        other = directory.state("Anderes")
        self.assertGreaterEqual(other["level"], 2)
        self.assertFalse(other["devices"])
        self.assertFalse((await self.api("setup", action="discover", grant=grant))["devices"])
        self.cap(2)
        result = await self.post(
            "cinema",
            project=P,
            op="setup",
            action="remove",
            grant=grant,
            args={"group": "targets", "id": saved["id"]},
        )
        self.assertNotEqual(result.status, 200)
        self.assertIn(saved["id"], self.gw.targets)

    async def test_address_match_alone_never_transfers_the_receiver_label(self):
        ref = self.setup_device()
        self.living_room().row.update(name="Privater Name", note="Über dem Regal")
        await self.media.refresh_registered()
        self.assertEqual(self.media.registered, {ref: P})
        (row,) = self.front.desk.discovery.state(P)["devices"]
        self.assertTrue(row["managed"])
        self.assertFalse(row["name"] or row.get("note"))

    async def test_media_label_and_note_survive_updates_without_granting_control(self):
        ref = self.setup_device()
        desk = self.front.desk
        with desk.db:
            desk.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                            (P, ref, "media", "SSDP", "Fernseher", "Salon"))
            desk.db.execute("INSERT INTO discovery_notes VALUES(?,?,?)", (P, ref, "Am Fenster"))
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        (found,) = (await self.api("setup", action="discover", grant=grant))["devices"]
        self.assertEqual((found["name"], found["room"], found["note"]), ("Fernseher", "Salon", "Am Fenster"))
        row = dict(group="targets", ticket=found["ticket"], name="Fernseher", room="Salon",
                   type="samsung", note="Am Fenster", mac="02:00:00:00:00:AA", autoWake=True)
        saved = await self.api("setup", action="register", grant=grant, args=row)
        ident = saved["id"]
        target = self.gw.targets[ident]
        before = target.info()["binding"]
        self.assertEqual(target.info()["discovery"], ref)
        self.assertNotIn(ident, [v["id"] for v in (await self.api("state"))["targets"]])
        entries = (await self.api("setup", action="overview", grant=grant))["entries"]
        (entry,) = [v for v in entries if v["id"] == ident]
        self.assertNotIn("mac", entry)
        self.assertTrue(entry["hasMac"])
        self.assertEqual(entry["note"], "Am Fenster")
        await self.api("setup", action="rights", grant=grant,
                       args=dict(group="targets", id=ident, name="Fernseher", room="Salon"))
        restored = gateway.Gateway({"sources": []}, None, Path(self.temp.name), store=self.gw.setup.store)
        self.assertEqual(restored.targets[ident].info()["binding"], before)
        self.assertEqual(restored.targets[ident].info()["note"], "Am Fenster")
        allow(desk, P, "cinema", target.info(), session=self.s)
        (visible,) = [r for r in (await self.api("state"))["targets"] if r["id"] == ident]
        self.assertEqual((visible["display"], visible["room"], visible["note"]),
                         ("Fernseher", "Salon", "Am Fenster"))
        desk.rights.forget(P, "cinema", target.info())
        self.assertNotIn(ident, [v["id"] for v in (await self.api("state"))["targets"]])
        desk.discovery.erase(P)
        (registered,) = desk.discovery.state(P)["devices"]
        self.assertEqual(registered["note"], "Am Fenster")
        await self.api("setup", action="rights", grant=grant,
                       args=dict(group="targets", id=ident, name="Nord", room="Salon", note="Links"))
        (renamed,) = desk.discovery.state(P)["devices"]
        self.assertEqual((renamed["name"], renamed["note"]), ("Nord", "Links"))
        self.assertFalse(renamed["editable"] or renamed["level"])

    async def test_effective_device_binding_survives_first_edit_without_wake(self):
        def info(**changes):
            return targets.Target(TV | changes, None).info()
        desk = self.front.desk
        allow(desk, P, "cinema", info(), session=self.s)
        changed = info(name="Fernseher", room="Salon", autoWake=False, voices=[])
        self.assertTrue(desk.rights.allowed(P, self.s, "cinema", changed))
        self.assertFalse(desk.rights.allowed(P, self.s, "cinema", info(ip="192.168.10.78")))
        mac = "02:00:00:00:00:AF"
        allow(desk, P, "cinema", info(mac=mac), session=self.s)
        self.assertTrue(desk.rights.allowed(P, self.s, "cinema", info(mac="0200000000af", autoWake=False)))
        self.assertFalse(desk.rights.allowed(P, self.s, "cinema", info(mac=mac, autoWake=True)))

    async def test_rename_keeps_hidden_profile_until_explicit_revocation(self):
        self.setup_device()
        person = self.register(rights=["cinema"])
        (Path(self.temp.name) / "serien").mkdir()
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        row = dict(group="sources", type="nas", folder="serien", name="Serie", voices=[person])
        await self.api("setup", action="register", grant=grant, args=row)
        self.front.desk.set_policy(P, 4, dict(cinema=3, home=3, speakers=2))
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        view = await self.api("setup", action="overview", grant=grant)
        self.assertFalse(view["profiles"])
        args = dict(row, id="serien", name="Archiv", voices=[])
        await self.api("setup", action="rights", grant=grant, args=args)
        self.assertEqual(self.gw.library.providers["serien"].src["voices"], [person])
        self.assertNotIn(person, str(view["entries"]))
        with patch("app.cinema.onboarding.profiles", return_value=[dict(id=person, name="Test")]):
            response = await self.post("cinema", project=P, op="setup", action="rights", grant=grant, args=args)
            self.assertEqual(response.status, 422)
        self.assertEqual(self.gw.library.providers["serien"].src["voices"], [person])
        await self.api("setup", action="rights", grant=grant, args=dict(args, clearVoices=True))
        self.assertEqual(self.gw.library.providers["serien"].src["voices"], [])

    async def test_owner_setup_plex_without_tool_or_playback_grants(self):
        self.setup_device()
        desk = self.front.desk
        desk.set_policy(P, 4, dict(cinema=0, home=0, plan=0))
        policy = desk.policy.view(P)
        self.gw.setup.plex_api = AsyncMock(side_effect=[
            {"code": "TEST", "id": 42}, {"authToken": "synthetic"}, [{
                "name": "Archiv", "provides": "server", "accessToken": "test-only",
                "connections": [{"uri": "https://plex.invalid"}]}]])
        self.gw.setup.online = True
        req = dict(project=P, op="setup", action="plexLogin")
        self.assertNotEqual((await self.post("cinema", **req)).status, 200)
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        overview = await self.api("setup", action="overview", grant=grant)
        self.assertTrue(overview["plexLogin"])
        self.gw.setup.plex_api.assert_not_awaited()
        ticket = (await self.api("setup", action="plexLogin", grant=grant))["ticket"]
        servers = await self.api("setup", action="plexServers", grant=grant, args={"ticket":ticket})
        self.assertNotIn("test-only", str(servers))
        (choice,) = servers["servers"]
        saved = await self.api("setup", action="register", grant=grant, args=dict(
            ticket=choice, name="Archiv", group="sources", type="plex"))
        self.assertTrue(saved["id"])
        self.assertEqual(desk.policy.view(P), policy)
        self.assertFalse(desk.rights.media(P, self.s))
        self.assertNotEqual((await self.post("cinema", project=P, op="state")).status, 200)
        self.assertEqual(self.gw.setup.plex_api.await_count, 3)
        await self.api("setup", action="lock", grant=grant)
        self.assertNotEqual((await self.post("cinema", grant=grant, **req)).status, 200)
        self.assertEqual(self.gw.setup.plex_api.await_count, 3)

    async def configured_catalog(self, *, nights=True):
        self.setup_device()
        self.gw.setup.online = True
        self.front.desk.automation = True
        root = self.gw.setup.store
        for sid in ("one", "two"):
            (root / (sid + ".token")).write_text("only-a-test")
            row = dict(SOURCE, id=sid, type="plex", url="https://plex.invalid")
            self.gw.setup.data["sources"][sid] = row
            self.gw.setup.add("sources", self.gw.setup.make("sources", row))
        self.gw.setup.save(self.gw.setup.data)
        first = self.gw.library.providers["one"]
        other = self.gw.library.providers["two"]
        other.api = AsyncMock(side_effect=AssertionError("not selected"))
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        overview = await self.api("setup", grant=grant, action="overview")
        self.assertNotIn(first.binding, json.dumps(overview))
        self.assertNotIn("catalogBinding", json.dumps(overview))
        self.assertFalse(any(row.get("catalog", {}).get("enabled") for row in overview["entries"]))
        args = dict(id="one", enabled=True, night=nights)
        denied = await self.post("cinema", project=P, op="setup", action="catalog", args=args)
        self.assertNotEqual(denied.status, 200)
        await self.api("setup", grant=grant, action="catalog", args=args)
        overview = await self.api("setup", grant=grant, action="overview")
        saved = {r["id"]: r["catalog"] for r in overview["entries"] if "catalog" in r}
        self.assertTrue(saved["one"]["enabled"])
        self.assertFalse(saved["two"]["enabled"])
        self.assertNotIn(self.media.catalogs.permits(P)["one"][1], json.dumps(overview))
        self.assertNotIn("catalog", (root / "media.json").read_text())
        self.sections = {"Directory": [{"key": "1", "type": "movie"}]}
        self.film = {"Metadata": [VIDEO | {"viewOffset": 12000}], "totalSize": 1}
        first.api = AsyncMock(side_effect=[self.sections, self.film])
        return first, other, grant

    async def test_project_catalog_encrypted_local_restart_and_wipe(self):
        first, other, grant = await self.configured_catalog()
        result = await self.api("list", source="one")
        self.assertEqual(result["errors"], [])
        self.assertGreater(result["catalogs"][0]["stamp"], 0)
        self.assertFalse(result["items"][0]["art"])
        self.assertEqual(first.api.await_count, 2)
        snapshot = self.gw.library.snapshots["one"]
        self.assertEqual(snapshot.path.stat().st_mode & 0o777, 0o600)
        raw = snapshot.path.read_bytes()
        for content in (b"SQLite format", b"Nebel", b"Eva Stern", b"only-a-test", snapshot.key.encode()):
            self.assertNotIn(content, raw)
        from app.cinema.catalog import database
        with database(snapshot.path, snapshot.key) as db:
            entries = db.execute("SELECT entry FROM titles").fetchone()[0]
            self.assertIn("Nebel", entries)
            for excluded in ("only-a-test", "12000", "thumb", "https:", snapshot.key):
                self.assertNotIn(excluded, entries)
        root = self.gw.setup.store
        restored = gateway.Gateway({"sources": []}, None, root, root, True, store=root)
        local = restored.library.providers["one"]
        local.api = AsyncMock(side_effect=AssertionError("local only"))
        args = dict(project=P, op="list", source="one", voice="", catalogPermits=self.media.catalogs.permits(P))
        for query in ("Nebel", "Eva Stern", "Science Fiction"):
            found = await restored.run(dict(args, query=query))
            self.assertEqual(found["total"], 1)
            self.assertEqual(found["items"][0]["offset"], 0)
            restored.library.cache["one"].expires = 0
            restored.library.expire()
        for deny in [dict(project="Anderes"), dict(voice="unbekannt")]:
            self.assertFalse((await restored.run(args | deny))["items"])
        local.api.assert_not_awaited()
        other.api.assert_not_awaited()
        self.media.erase(P)
        self.assertFalse(self.media.catalogs.permits(P))
        await asyncio.gather(*self.media.catalogs.cleanup)
        self.assertFalse(snapshot.path.exists())

    async def test_project_catalog_last_verified_copy_and_denial(self):
        first, _, grant = await self.configured_catalog()
        (old,) = (await self.api("list", source="one"))["catalogs"]
        saved = self.gw.library.snapshots["one"]
        original = saved.path.read_bytes()
        first.SLICE_PAGES = 1
        first.api = AsyncMock(side_effect=[
            self.sections, {"Metadata": [VIDEO | {"title": "Neu"}], "totalSize": 2},
            TimeoutError(), {"Metadata": [VIDEO | {"ratingKey": "23", "title": "Ende"}], "totalSize": 2},
        ])
        reading = await self.api("list", source="one", refresh=True)
        self.assertTrue(reading["pending"])
        self.assertEqual(reading["items"][0]["title"], "Nebel")
        failed = await self.api("list", source="one", extend=True)
        self.assertTrue(failed["errors"] and failed["interrupted"])
        self.assertEqual(failed["catalogs"], [old | {"stale": True, "resumable": True}])
        self.assertEqual(original, saved.path.read_bytes())
        finished = await self.api("list", source="one", extend=True)
        self.assertFalse(finished["pending"])
        self.assertEqual(finished["total"], 2)
        self.assertFalse(finished["catalogs"][0]["stale"])
        first.api = AsyncMock(side_effect=[TimeoutError(), {"Directory": []}])
        delayed = await self.api("list", source="one", refresh=True)
        self.assertEqual(delayed["total"], 2)
        self.assertTrue(delayed["catalogs"][0]["stale"])
        denied = await self.api("list", source="one", refresh=True)
        self.assertIn("verweigert", denied["errors"][0])
        self.assertFalse(denied["items"])
        self.gw.library.snapshots.clear()
        self.assertFalse((await self.api("list", source="one"))["items"])
        self.assertFalse(saved.enabled.exists() or saved.path.exists())
        await self.api("setup", grant=grant, action="catalog", args=dict(id="one", enabled=False, night=False))
        self.assertFalse(saved.path.exists())
        self.assertFalse(self.media.catalogs.permits(P))

    async def test_project_catalog_night_only_once_when_authorized(self):
        from datetime import datetime
        from app.cinema import nightly

        first, other, _ = await self.configured_catalog()
        clock = datetime(2026, 12, 31, 3, 0)
        with patch.object(nightly, "now", return_value=clock.replace(hour=2)):
            await self.media.catalogs.tick()
        with patch.object(nightly, "now", return_value=clock):
            for obj, attr, value in ((self.front.desk, "automation", False),
                                      (self.front.desk.policy, "stopped", True),
                                      (self.front, "remote", True),
                                      (self.front.desk.initiative, "private", lambda p: True)):
                with patch.object(obj, attr, value):
                    await self.media.catalogs.tick()
            self.cap(2)
            await self.media.catalogs.tick()
            first.api.assert_not_awaited()
            self.cap(4)
            await self.media.catalogs.tick()
            self.assertEqual(first.api.await_count, 2)
            await nightly.Catalogs(self.media).tick()
            self.assertEqual(first.api.await_count, 2)
            self.assertTrue(self.gw.library.snapshots["one"].path.exists())
            self.assertEqual((await self.api("list", source="one"))["total"], 1)
        other.api.assert_not_awaited()

    async def test_project_catalog_rejects_bad_pages_and_accepts_real_empty(self):
        first, _, _ = await self.configured_catalog()
        good = await self.api("list", source="one")
        self.assertEqual(good["total"], 1)
        snapshot = self.gw.library.snapshots["one"]
        data = snapshot.path.read_bytes()
        for bad in ({"size": 1, "Metadata": [{}], "totalSize": 1},
                    {"Metadata": [VIDEO, VIDEO], "totalSize": 2},
                    {"Metadata": [VIDEO], "size": 0}, {}, {"Metadata": [], "totalSize": 1}):
            first.api = AsyncMock(side_effect=[self.sections, bad])
            result = await self.api("list", source="one", refresh=True)
            self.assertTrue(result["errors"])
            self.assertTrue(result["catalogs"][0]["stale"])
            self.assertEqual(result["total"], 1)
            self.assertEqual(snapshot.path.read_bytes(), data)
        first.api = AsyncMock(side_effect=[self.sections, {"size": 0, "totalSize": 0}])
        empty = await self.api("list", source="one", refresh=True)
        self.assertFalse(empty["errors"])
        self.assertEqual(empty["total"], 0)
        self.assertFalse(empty["catalogs"][0]["stale"])

    async def test_project_catalog_no_reactivation_by_old_rpc_or_form(self):
        import sqlite3
        from app.knowledge import wipe_revision

        first, _, grant = await self.configured_catalog()
        self.assertEqual((await self.api("list", source="one"))["total"], 1)
        preview = wipe_revision(self.media.d.db, P)
        permits = self.media.catalogs.permits(P)
        snapshot = self.gw.library.snapshots["one"]
        stale = dict(self.s["mediaCatalogs"])
        old = dict(project=P, op="list", source="one", voice="", catalogPermits=permits)
        disable = dict(id="one", enabled=False, night=False)
        enable = dict(id="one", enabled=True, night=True)

        def saved():
            import contextlib
            with contextlib.closing(sqlite3.connect(self.front.mind.store.path)) as db:
                return db.execute("SELECT COUNT(*) FROM cinema_catalogs").fetchone()[0]

        self.assertEqual(saved(), 1)
        await self.api("setup", grant=grant, action="catalog", args=disable)
        self.assertEqual(saved(), 0)
        self.assertFalse(snapshot.path.exists())
        late = await self.gw.run(old)
        self.assertTrue(late["errors"])
        self.assertFalse(late["items"])
        self.assertFalse(snapshot.path.exists())
        self.s["mediaCatalogs"] = stale
        invalid = await self.post("cinema", project=P, op="setup", grant=grant,
                                  action="catalog", args=enable)
        self.assertNotEqual(invalid.status, 200)
        self.assertEqual(saved(), 0)
        await self.api("setup", action="overview", grant=grant)
        await self.api("setup", grant=grant, action="catalog", args=enable)
        self.assertNotEqual(preview, wipe_revision(self.media.d.db, P))
        first.api = AsyncMock(side_effect=[self.sections, self.film])
        self.assertEqual((await self.api("list", source="one"))["total"], 1)
        current = self.gw.library.snapshots["one"]
        late = await self.gw.run(old | {"catalogPermits": {}})
        self.assertTrue(late["errors"])
        self.assertFalse(late["items"])
        self.assertTrue(current.path.exists())
        await self.api("setup", grant=grant, action="remove", args=dict(group="sources", id="one"))
        self.assertEqual(saved(), 0)
        self.assertFalse(current.path.exists())

    async def test_project_catalog_night_rechecks_after_writing_and_offline(self):
        from datetime import datetime
        from app.cinema import nightly

        first, other, grant = await self.configured_catalog()
        await self.api("list", source="one")
        snapshot = self.gw.library.snapshots["one"]
        saved = snapshot.path.read_bytes()
        original = self.media._rpc
        clock = datetime(2026, 12, 31, 3, 10)
        first.api = AsyncMock(side_effect=[self.sections, self.film])
        seen = []

        async def change(a, op, **args):
            response = await original(a, op, **args)
            if op == "catalogNight" and not response["pending"]:
                self.assertIsNotNone(snapshot.ready)
                seen.append(True)
                self.front.desk.policy.stopped = True
            return response

        try:
            with patch.object(nightly, "now", return_value=clock), patch.object(self.media, "_rpc", change):
                await self.media.catalogs.tick()
        finally:
            self.front.desk.policy.stopped = False
        self.assertEqual(seen, [True])
        self.assertEqual(snapshot.path.read_bytes(), saved)
        self.assertTrue((await self.api("list", source="one"))["catalogs"][0]["stale"])
        other.api.assert_not_awaited()
        await self.api("setup", grant=grant, action="catalog",
                       args=dict(id="one", enabled=False, night=False))
        self.assertFalse(snapshot.path.exists())
        self.assertIsNone(snapshot.ready)

    async def test_project_catalog_night_failure_before_gateway(self):
        from datetime import datetime
        from app.cinema import nightly

        first, other, _ = await self.configured_catalog()
        (catalog,) = (await self.api("list", source="one"))["catalogs"]
        clock = datetime(2026, 12, 31, 3, 0)
        with (patch.object(nightly, "now", return_value=clock),
              patch.object(nightly, "time", SimpleNamespace(time=lambda: catalog["stamp"] + 100)),
              patch.object(self.media, "_rpc", AsyncMock(side_effect=OSError()))):
            await self.media.catalogs.tick()
        result = await self.api("list", source="one")
        self.assertTrue(result["catalogs"][0]["stale"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(first.api.await_count, 2)
        other.api.assert_not_awaited()

    async def test_project_catalog_access_denied_discards_snapshot_permanently(self):
        first, _, _ = await self.configured_catalog()
        await self.api("list", source="one")
        snapshot = self.gw.library.snapshots["one"]

        async def rejected(*args, **kwargs):
            first.denied()

        first.api = rejected
        with patch("tempfile.NamedTemporaryFile", side_effect=OSError("test capacity")):
            result = await self.api("list", source="one", refresh=True)
        self.assertEqual(result["total"], 0)
        self.assertIn("verweigert", result["errors"][0])
        self.assertFalse(result["catalogs"])
        self.assertFalse(snapshot.enabled.exists() or snapshot.path.exists())
        self.assertNotIn("one", self.gw.library.cache)
        self.gw.library.snapshots.clear()
        self.assertFalse((await self.api("list", source="one"))["items"])

    async def test_missing_activation_never_serves_old_titles_after_failure(self):
        first, _, _ = await self.configured_catalog()
        await self.api("list", source="one")
        snapshot = self.gw.library.snapshots["one"]
        first.api = AsyncMock(side_effect=TimeoutError())
        previous = await self.api("list", source="one", refresh=True)
        self.assertTrue(previous["catalogs"][0]["stale"])
        snapshot.enabled.unlink()
        for restart in (False, True):
            if restart:
                self.gw.library.snapshots.clear()
            unavailable = await self.api("list", source="one")
            self.assertTrue(unavailable["errors"])
            self.assertFalse(unavailable["items"])
            self.assertEqual((await self.api("list", source="films"))["total"], 1)
        first.api.assert_awaited_once()

    async def test_incomplete_catalog_cannot_outlive_revocation_on_timeout(self):
        first, _, _ = await self.configured_catalog()
        first.SLICE_PAGES = 1

        async def interrupted(path, params=None):
            if not params:
                return self.sections
            if not params["X-Plex-Container-Start"]:
                return self.film | {"totalSize": 2}
            self.gw.library.snapshots["one"].enabled.unlink()
            raise TimeoutError()

        first.api = interrupted
        partial = await self.api("list", source="one")
        self.assertTrue(partial["pending"])
        self.assertEqual(partial["total"], 1)
        result = await self.api("list", source="one", extend=True)
        self.assertTrue(result["errors"])
        self.assertFalse(result["items"])
        self.assertNotIn("one", self.gw.library.cache)

    async def test_unconfirmed_cleanup_does_not_block_independent_sources(self):
        first, _, grant = await self.configured_catalog()
        await self.api("list", source="one")
        snapshot = self.gw.library.snapshots["one"]
        original = self.media._rpc

        async def offline(a, op, **args):
            if op == "catalogForget":
                raise OSError()
            return await original(a, op, **args)

        with patch.object(self.media, "_rpc", offline):
            result = await self.api("setup", grant=grant, action="catalog",
                                    args=dict(id="one", enabled=False, night=False))
        self.assertFalse(result["removed"])
        self.assertFalse(self.media.catalogs.permits(P))
        self.assertEqual((await self.api("list", source="films"))["total"], 1)
        self.assertFalse((await self.api("list", source="one"))["items"])
        await self.api("setup", action="overview", grant=grant)
        await self.api("setup", grant=grant, action="catalog", args=dict(id="one", enabled=True, night=False))
        self.assertFalse(snapshot.path.exists())
        first.api = AsyncMock(side_effect=[self.sections, self.film])
        self.assertEqual((await self.api("list", source="one"))["total"], 1)
        first.api.assert_awaited()
        self.assertNotEqual(snapshot.path, self.gw.library.snapshots["one"].path)

    async def test_complete_limit_vs_truncation_and_empty_section_list(self):
        first, _, _ = await self.configured_catalog()
        with patch.object(library, "LIMIT", 1):
            complete = await self.api("list", source="one")
            self.assertEqual(complete["total"], 1)
            self.assertFalse(complete["limited"] or complete["errors"])
            first.api = AsyncMock(side_effect=[
                self.sections, {"Metadata": [VIDEO | {"title": "Neu"}, VIDEO | {"ratingKey": "100"}],
                                "totalSize": 2}, {"size": 0}])
            incomplete = await self.api("list", source="one", refresh=True)
            self.assertTrue(incomplete["errors"])
            self.assertEqual(incomplete["items"][0]["title"], "Nebel")
            self.assertTrue(incomplete["catalogs"][0]["stale"])
            removed = await self.api("list", source="one", refresh=True)
            self.assertIn("verweigert", removed["errors"][0])
            self.assertFalse(removed["items"])

    async def test_catalog_stop_during_page_prevents_next_page_and_publish(self):
        first, _, grant = await self.configured_catalog()
        await self.api("list", source="one")
        snapshot = self.gw.library.snapshots["one"]
        pages = []

        async def change(path, params=None):
            if params is None:
                return self.sections
            pages.append(params["X-Plex-Container-Start"])
            await self.api("setup", grant=grant, action="catalog",
                           args=dict(id="one", enabled=False, night=False))
            return {"Metadata": [VIDEO], "totalSize": 2}

        first.api = change
        stopped = await self.api("list", source="one", refresh=True)
        self.assertTrue(stopped["errors"])
        self.assertFalse(stopped["items"])
        self.assertEqual(pages, [0])
        self.assertFalse(snapshot.path.exists() or snapshot.enabled.exists())

    async def test_new_account_never_inherits_a_catalog_or_automatic_access(self):
        first, _, _ = await self.configured_catalog()
        await self.api("list", source="one")
        root = self.gw.setup.store
        (root / "one.token").write_text("another-test")
        gateway2 = gateway.Gateway({"sources": []}, None, root, root, True, store=root)
        other = gateway2.library.providers["one"]
        other.api = AsyncMock(side_effect=AssertionError("automatic contact"))
        args = dict(project=P, source="one", voice="", catalogPermits=self.media.catalogs.permits(P))
        self.assertNotEqual(first.binding, other.binding)
        self.assertFalse((await gateway2.run(dict(args, op="list")))["items"])
        with self.assertRaises(library.Problem):
            await gateway2.run(dict(args, op="catalogNight", first=True, run="example", commit=False))
        other.api.assert_not_awaited()

    async def test_night_readers_keep_old_copy_until_authorized_publication(self):
        first, _, _ = await self.configured_catalog()
        await self.api("list", source="one")
        first.api = AsyncMock(side_effect=[self.sections, {"Metadata": [VIDEO | {"title": "Neu"}]}])
        args = dict(project=P, voice="", source="one", op="catalogNight", run="example",
                    catalogPermits=self.media.catalogs.permits(P))
        for initial in (True, False):
            progress = await self.gw.run(dict(args, first=initial, commit=False))
            self.assertEqual(progress["pending"], initial)
            self.assertEqual((await self.api("list", source="one"))["items"][0]["title"], "Nebel")
        await self.gw.run(dict(args, first=False, commit=True))
        self.assertEqual((await self.api("list", source="one"))["items"][0]["title"], "Neu")
        self.assertEqual(first.api.await_count, 2)

    async def test_nas_and_plex_source_setup(self):
        self.setup_device()
        person = self.register(rights=["cinema"])
        root = Path(self.temp.name)
        (root / "serien").mkdir()
        (root / "link").symlink_to(root / "films")
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]

        async def setup(action, **args):
            return await self.api("setup", action=action, grant=grant, args=args)

        overview = await setup("overview")
        self.assertIn(person, [r["id"] for r in overview["profiles"]])
        self.assertIn("serien", overview["folders"])
        self.assertNotIn("link", overview["folders"])
        self.assertFalse(overview["online"])
        args = {"group": "sources", "type": "nas", "folder": "serien", "name": "Serie"}
        await setup("register", **args)
        await setup("rights", id="serien", voices=[person], **args)
        self.assertEqual(self.gw.library.providers["serien"].src["voices"], [person])
        await setup("remove", id="serien", group="sources")
        self.assertTrue((root / "serien").exists())
        self.assertNotIn("serien", self.gw.library.providers)
        offline = await self.post("cinema", project=P, op="setup", grant=grant, action="plexLogin")
        self.assertNotEqual(offline.status, 200)
        self.gw.setup.online = True
        server = {
            "name": "Archiv",
            "provides": "server",
            "accessToken": "token-for-test",
            "connections": [{"uri": "https://plex.invalid"}],
        }
        self.gw.setup.plex_api = AsyncMock(
            side_effect=[{"code": "TEST", "id": 42}, {"authToken": "account-test"}, [server]]
        )
        login = await setup("plexLogin")
        choices = await setup("plexServers", ticket=login["ticket"])
        self.assertNotIn("token-for-test", str(choices))
        (ticket,) = choices["servers"]
        saved = await setup("register", name="Archiv", group="sources", type="plex", ticket=ticket)
        token = self.gw.setup.store / (saved["id"] + ".token")
        self.assertEqual(token.read_text(), "token-for-test")
        self.assertEqual(token.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("token-for-test", self.gw.setup.path.read_text())
        await setup("remove", id=saved["id"], group="sources")
        self.assertFalse(token.exists())

    async def test_voice_setup_confirm_pair_and_probe(self):
        self.setup_device()
        await self.media_speaker(["cinema", "nodes", "settings", "partner", "semantic"])
        answer = await self.request_media("Verbinde meinen Fernseher.", "mediaConnect")
        self.assertIn("Samsung", answer)
        question = await self.request_media("Im Wohnzimmer.", "chat", 2)
        self.assertIn("Wohnzimmer", question)
        self.assertFalse(self.gw.targets)
        phrase = next(iter(self.media.setup_turns.values()))["phrase"]
        with (patch.object(targets.Target, "command", AsyncMock(return_value="OK")) as command,
              patch.object(targets.Target, "samsung", AsyncMock(return_value="{}")) as pair):
            answer = await self.request_media(phrase, "chat", 3)
        self.assertIn("Testbild", answer)
        pair.assert_awaited_once_with("pair", defer=True)
        command.assert_awaited_once_with("probe")
        (target,) = self.gw.targets.values()
        self.assertEqual(target.row["room"], "Wohnzimmer")
        self.assertEqual(target.row["voices"], [next(self.h.vault.profiles(P)).ident])
        self.assertFalse(self.front.desk.discovery.notice(P))
        if shutil.which("ffmpeg"):
            allow(self.front.desk, P, "cinema", target.info(), voice=next(self.h.vault.profiles(P)).ident)
            with patch.object(targets.Target, "start", AsyncMock()) as start:
                self.assertIn("Testbild", await self.request_media("Test starten", "chat", 4))
            start.assert_awaited_once()
            (key,) = self.gw.setup.clips
            req = SimpleNamespace(remote="192.168.10.1", headers={"Range": "bytes=0-9"})
            with self.assertRaises(web.HTTPForbidden):
                self.gw.setup.stream(req, key)
            req.remote = target.ip
            self.assertEqual(len(self.gw.setup.stream(req, key).body), 10)

    async def test_voice_setup_does_not_save_on_wrong_confirmation(self):
        self.setup_device()
        await self.media_speaker(["cinema", "nodes", "settings", "partner"])
        self.assertIn("Raum", await self.request_media("Kopple den TV", "chat"))
        await self.request_media("Im Wohnzimmer", "chat", 2)
        await self.request_media("Ja gerne", "chat", 3)
        self.assertFalse(self.gw.targets)
        self.assertFalse(self.media.setup_turns)

    async def test_voice_setup_using_local_classifier_and_expiry(self):
        self.setup_device()
        await self.media_speaker(["cinema", "nodes", "settings", "partner", "semantic"])
        answer = await self.request_media(
            "Könntest du bitte meinen Samsung einrichten?", "mediaConnect"
        )
        self.assertIn("Raum", answer)
        await self.request_media("Im Wohnzimmer.", "chat", 2)
        turn = next(iter(self.media.setup_turns.values()))
        turn["expires"] = time.monotonic() - 1
        await self.request_media(turn["phrase"], "chat", 3)
        self.assertFalse(self.gw.targets)
        self.assertFalse(self.media.setup_turns)
        answer = await self.request_media("Bitte verbinde mein NAS", "mediaAddSource", 4)
        self.assertIn("Browser", answer)
        self.assertEqual(
            (await (await self.client.get("/api/status")).json())["cinema"]["setup"], "nas"
        )
        self.assertNotIn("setup", (await (await self.client.get("/api/status")).json())["cinema"])

    async def test_playback_rechecks_source_after_setup_change(self):
        self.setup_device()
        grant = (await self.api("setup", action="unlock", code=self.code))["grant"]
        person = self.register(rights=["cinema"])
        provider = self.gw.library.providers["films"]
        (row,) = await provider.scan()

        async def change(item):
            await self.api(
                "setup",
                grant=grant,
                action="rights",
                args={"id": "films", "group": "sources", "voices": []},
            )
            return {"audio": [], "duration": 60000}

        provider.details = change
        with self.assertRaises(library.Problem):
            await self.gw.start(P, person, provider, row, None, {})
        self.assertFalse(self.gw.sessions)
        restored = gateway.Gateway(
            {"sources": [SOURCE | {"voices": ["*"]}]},
            None,
            Path(self.temp.name),
            store=self.gw.setup.store,
        )
        self.assertFalse(restored.library.allowed(P, person))

    async def test_voice_setup_private_room_only(self):
        from app.speakers import terminal

        self.setup_device()
        await self.media_speaker(["cinema", "nodes", "settings", "partner"])
        person = next(self.h.vault.profiles(P))
        world = self.front.desk.world
        room = self.living_station()
        args = (person, "Verbinde meinen Fernseher", lambda: None, self.h.sound.epoch)
        with self.assertRaises(ValueError):
            await terminal.answer(world, self.h, dict(room, shared=True), *args, workspace=False)
        self.assertFalse(self.media.setup_turns)
        answer, _, _ = await terminal.answer(world, self.h, room, *args, workspace=False)
        self.assertIn("Raum", answer)
        self.assertFalse(self.gw.targets)

    async def test_free_media_from_private_room_terminal(self):
        from app.speakers import terminal

        device = self.living_room()
        await self.media_speaker()
        person = next(self.h.vault.profiles(P))
        world = self.front.desk.world
        room = self.living_station()
        self.up.message = {"content": '{"intent":"mediaPlay"}'}
        args = (
            person,
            "Ich würde im Wohnzimmer auf dem Smart-TV gern Polarlicht vom NAS anschauen.",
            lambda: None,
            self.h.sound.epoch,
        )
        with self.assertRaises(ValueError):
            await terminal.answer(world, self.h, dict(room, shared=True), *args, workspace=False)
        self.assertFalse(self.up.requests)
        answer, _, _ = await terminal.answer(world, self.h, room, *args, workspace=False)
        self.assertIn("Start angefordert auf Samsung", answer)
        device.start.assert_awaited_once()

    async def test_no_model_or_no_media_access_never_executes(self):
        self.register(rights=["semantic"])
        await self.arm()
        self.bypass_signal()
        self.text = "Könntest du bitte Polarlicht vom NAS abspielen?"
        await self.speak()
        self.assertFalse(self.media.active or self.up.requests)

    async def test_free_media_with_unqualified_model(self):
        self.register(rights=["cinema", "semantic"])
        await self.arm()
        self.bypass_signal()
        answer = await self.request_media("Ich würde gerne Polarlicht vom NAS anschauen.", "mediaPlay")
        self.assertIn("eindeutig", answer)
        self.assertFalse(self.media.active or self.up.requests)

    async def test_free_media_ambiguous_or_unknown_target_does_not_start(self):
        device = self.living_room()
        await self.media_speaker()
        (Path(self.temp.name) / "films/Polarlicht Nord.mp4").write_bytes(b"synthetic")
        self.assertIn(
            "Kein eindeutiger",
            await self.request_media(
                "Würdest du Polarlicht Nord vom NAS auf dem TV starten?", "mediaPlay"
            ),
        )
        self.assertIn(
            "eindeutig",
            await self.request_media(
                "Ich hätte Lust auf Polarlicht auf dem Fernseher im Bad.", "mediaPlay", 2
            ),
        )
        device.start.assert_not_awaited()
        self.assertFalse(self.media.active)

    async def test_tv_direct_without_model(self):
        (Path(self.temp.name) / "films/Interstellar.mp4").write_bytes(b"synthetic")
        device = self.living_room()
        await self.media_speaker(["cinema"])
        answer = await self.request_media("Spiele Interstellar auf dem TV im Wohnzimmer ab.", "chat")
        self.assertIn("Start angefordert auf Samsung", answer)
        self.assertEqual(device.start.await_args.args[2]["title"], "Interstellar")
        self.assertFalse(self.up.requests)

    async def test_local_media_classification_and_same_speaker_control(self):
        device = self.living_room()
        await self.media_speaker()
        text = "Könntest du mir bitte Polarlicht vom NAS auf dem TV im Wohnzimmer abspielen?"
        answer = await self.request_media(text, "mediaPlay")
        self.assertIn("Start angefordert auf Samsung", answer)
        device.start.assert_awaited_once()
        (request,) = self.up.requests
        payload = request[1]
        self.assertEqual(payload["messages"][-1]["content"], text)
        self.assertNotIn("salon", str(payload))
        self.assertNotIn("Heimkino", str(payload))
        self.assertEqual(
            payload["response_format"]["schema"]["properties"]["intent"]["enum"],
            ["chat", "mediaSearch", "mediaSuggest", "mediaPlay"],
        )
        self.assertNotIn("tools", payload)
        await self.request_media(
            "Kannst du die Wiedergabe am TV im Schlafzimmer pausieren?", "mediaPause", 2
        )
        device.command.assert_not_awaited()
        await self.request_media(
            "Halte den Film im Wohnzimmer auf der Glotze bitte kurz an.", "mediaPause", 3
        )
        device.command.assert_awaited_once_with("pause", 0)

    async def test_partial_plex_catalog_cannot_trigger_voice_playback(self):
        await self.media_speaker()
        root = Path(self.temp.name)
        (root / "remote.token").write_text("only-a-test")
        source = SOURCE | {"id": "remote", "type": "plex", "url": "https://plex.invalid", "voices": ["*"]}
        provider = library.Plex(source, root, None)
        provider.SLICE_PAGES = 1
        provider.api = AsyncMock(side_effect=[
            {"Directory": [{"key": "1", "type": "movie"}]},
            {"Metadata": [VIDEO | {"title": "Polarlicht"}], "totalSize": 2},
            {"Metadata": [VIDEO | {"title": "Polarlicht", "ratingKey": "372"}], "totalSize": 2},
        ])
        self.gw.setup.add("sources", provider)
        answer = await self.request_media("Lass Polarlicht von Plex laufen.", "mediaPlay")
        self.assertIn("unvollständig", answer)
        self.assertFalse(self.media.active)
        self.assertFalse(self.gw.sessions)
        self.assertEqual(provider.api.await_count, 2)
        result = await self.api("list", source="remote", extend=True)
        self.assertEqual((result["total"], result["pending"]), (2, False))

    async def test_free_media_search_never_plays_or_changes_provider(self):
        await self.media_speaker()
        text = "Könntest du bitte auf dem NAS nach Polarlicht suchen?"
        self.assertIn("Polarlicht", await self.request_media(text, "mediaSearch"))
        self.assertIn(
            "Keine passenden",
            await self.request_media("Haben wir Polarlicht in Plex?", "mediaSearch", 2),
        )
        self.assertIn(
            "eindeutig", await self.request_media("Findest du Polarlicht auf dem NAS?", "mediaPlay", 3)
        )
        self.assertIn(
            "Kein eindeutiger",
            await self.request_media("Lass Polarlicht von Plex laufen.", "mediaPlay", 4),
        )
        self.assertFalse(self.media.active)

    async def test_model_cannot_supply_arguments_or_bypass_voice_permissions(self):
        device = self.living_room(voices=[])
        await self.media_speaker()
        self.assertIn(
            "eindeutig",
            await self.request_media(
                "Lass mal Polarlicht auf dem TV im Wohnzimmer laufen.", "mediaPlay", target="browser"
            ),
        )
        self.assertIn(
            "eindeutig",
            await self.request_media(
                "Könntest du Polarlicht im Wohnzimmer auf dem TV abspielen?", "mediaPlay", 2
            ),
        )
        self.assertIn(
            "eindeutig",
            await self.request_media("Würdest du bitte Polarlicht vom NAS abspielen?", "chat", 3),
        )
        self.assertIn(
            "eindeutig",
            await self.request_media("Ich würde gern Polarlicht auf dem TV sehen.", "mediaOff", 4),
        )
        device.start.assert_not_awaited()
        device.command.assert_not_awaited()
        self.assertFalse(self.media.active)

    async def test_free_media_requires_both_voice_rights(self):
        await self.media_speaker(["cinema"])
        answer = await self.request_media("Ich würde gerne Polarlicht vom NAS anschauen.", "mediaPlay")
        self.assertIn("KI-Freigabe", answer)
        self.assertFalse(self.media.active or self.up.requests)

    async def test_recheck_after_inference(self):
        await self.media_speaker()

        async def change(ctx, text, choices):
            self.h.sound.output(2)
            return "mediaPlay"

        with patch("app.speakers.semantic.select", side_effect=change) as classify:
            self.text = "Ich würde mir gerne Polarlicht vom NAS ansehen."
            await self.speak()
            classify.assert_awaited_once()
        self.assertFalse(self.media.active)

    async def test_incomplete_search_discards_the_earlier_ordinal(self):
        self.register(rights=["cinema"])
        await self.arm()
        self.bypass_signal()
        self.text = "Zeig mir neue Filme"
        self.assertIn("Polarlicht", (await (await self.speak()).json())["answer"])
        self.assertTrue(self.media.choices)
        with patch.object(self.media, "browse", AsyncMock(side_effect=library.Problem("Einlesen unterbrochen."))):
            self.text = "Suche in Plex nach Sonne"
            self.assertIn("unterbrochen", (await (await self.speak(2)).json())["answer"])
        self.assertFalse(self.media.choices)
        self.text = "Spiele den ersten Film ab"
        self.assertIn("erneut", (await (await self.speak(3)).json())["answer"])
        self.assertFalse(self.media.active)

    async def test_voice_does_not_infer_uniqueness_from_limited_or_failed_sources(self):
        self.register(rights=["cinema"])
        await self.arm()
        self.bypass_signal()
        item = (await self.api("list"))["items"][0]
        for attempt, error in enumerate(([], ["Testquelle · Zeitlimit"]), 1):
            self.text = "Spiele Polarlicht ab" if attempt == 1 else "Setze meinen letzten Film fort"
            partial = dict(items=[item], total=1, limited=not error, errors=error)
            with patch.object(self.media, "browse", AsyncMock(return_value=partial)):
                self.assertIn("unvollständig", (await (await self.speak(attempt)).json())["answer"])
        self.assertFalse(self.media.active)

    async def test_personal_voice_permission(self):
        self.register(rights=["cinema"])
        await self.arm()
        self.bypass_signal()
        self.text = "Zeig mir neue Filme"
        self.assertIn("Polarlicht", (await (await self.speak()).json())["answer"])
        self.text = "Spiele den ersten Film ab"
        result = await (await self.speak(2)).json()
        self.assertIn("Start angefordert", result["answer"])
        self.assertTrue(self.media.local(self.s))

    async def test_two_voice_seeks_before_player_reply(self):
        self.register(rights=["cinema"])
        await self.arm()
        self.bypass_signal()
        self.text = "Spiele Polarlicht ab"
        self.assertIn("Start angefordert", (await (await self.speak()).json())["answer"])
        (player,) = self.media.active.values()
        await self.api("event", id=player.id, state="playing", position=10000)
        for i, step, expected in ((2, 20, 30000), (3, 15, 45000)):
            self.text = f"Spule {step} Sekunden vor"
            self.assertIn("Befehl gesendet", (await (await self.speak(i)).json())["answer"], i)
            self.assertEqual(player.view()["pendingPosition"], expected)

    async def test_no_inherited_voice(self):
        self.register(rights=["wled"])
        await self.arm()
        self.bypass_signal()
        self.text = "Spiele Polarlicht ab"
        await self.speak()
        self.assertFalse(self.media.active)

    async def test_light_restore_only_without_intervention(self):
        await self.play()
        v = self.media.local(self.s)
        v.target["room"] = "Wohnzimmer"
        v.cinema = True
        r = {"room": "Wohnzimmer", "device": "ring", "maximum": 70, "name": "Ring",
             "project": P, "board": {"mac": "0123456789ab"}, "cap": 4}
        self.startpatch(patch("app.automation.catalog.inventory", return_value=({}, {})))
        light = self.front.desk.wled
        light.enabled = self.front.desk.automation = True
        allow(self.front.desk, P, "wled", r, auto=True)
        light.level = lambda *args, **kwargs: 4
        light.rows = lambda p: [r]
        current = {"on": True, "bri": 102, "stamp": "A"}
        light.inspect = AsyncMock(return_value={"view": current, "busy": False})
        changes = []

        async def issue(p, s, r, plan, *, permit):
            permit.check(r)
            changes.append(plan["brightness"])
            self.assertEqual(s["expected"], current["stamp"])
            current["stamp"] += "1"
            s.update(confirmed=True, appliedStamp=current["stamp"])

        light.issue = issue
        await self.media.light(v, "playing")
        await self.media.light(v, "paused")
        await self.media.light(v, "stopped")
        self.assertEqual(changes, [6, 30, 40])
        current["stamp"] = "user"
        await self.media.light(v, "playing")
        self.assertEqual(changes, [6, 30, 40])


class Connections(unittest.IsolatedAsyncioTestCase):
    async def test_login_shared_plex_only_authorized_https(self):
        from deploy import cinema

        resources = [
            {
                "provides": "server",
                "owned": False,
                "name": "Familie",
                "accessToken": "example-access",
                "connections": [
                    {"uri": "http://not-secure.invalid:32400"},
                    {"uri": "https://invalid.invalid/a"},
                    {"uri": "https://remote.example.org:32400", "local": False},
                ],
            }
        ]
        with (
            patch.object(
                cinema,
                "request",
                side_effect=[{"id": 34, "code": "local-test"}, {"authToken": "login"}, resources],
            ) as req,
            patch("builtins.print"),
            patch("builtins.input", return_value="1"),
            patch.object(cinema.time, "sleep"),
        ):
            row, credential = cinema.plex()
        self.assertEqual(row["url"], "https://remote.example.org:32400")
        self.assertEqual(credential, "example-access")
        self.assertNotIn(credential, str(row))
        self.assertEqual(req.call_args.args[2]["X-Plex-Token"], "login")

    async def test_samsung_pair_then_commands(self):
        from unittest.mock import MagicMock

        with tempfile.TemporaryDirectory() as d:
            ws = SimpleNamespace(
                receive_json=AsyncMock(
                    return_value={"event": "ms.channel.connect", "data": {"token": "tv-test"}}
                ),
                send_json=AsyncMock(),
            )
            http = MagicMock()
            http.ws_connect.return_value.__aenter__.return_value = ws
            tv = targets.Target(TV | {"sha256": "ad" * 32}, http, Path(d))
            await tv.command("pair")
            await tv.command("louder")
            self.assertEqual(http.ws_connect.call_args.kwargs["params"]["token"], "tv-test")
            self.assertEqual(ws.send_json.await_args.args[0]["params"]["DataOfCmd"], "KEY_VOLUP")
            await tv.command("plex")
            self.assertEqual(ws.send_json.await_args.args[0]["params"]["event"], "ed.apps.launch")
            self.assertNotIn("tv-test", json.dumps(tv.info()))

    async def test_authentication_headers_and_progress(self):
        calls = []

        async def handler(req):
            calls.append((req.path, dict(req.query), req.headers.get("X-Plex-Token")))
            if req.path == "/library/sections":
                data = {"Directory": [{"key": "1", "type": "movie"}]}
            elif req.path == "/library/sections/1/all":
                data = {"Metadata": [VIDEO]}
            elif req.path == "/video/:/transcode/universal/decision":
                if req.query.get("hasMDE") == "1":
                    data = {"mdeDecisionCode": 1000}
                else:
                    data = {"generalDecisionCode": 1000, "directPlayDecisionCode": 1000}
            elif req.path == "/:/timeline":
                return web.Response()
            else:
                raise web.HTTPNotFound()
            return web.json_response({"MediaContainer": data})

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "films.token").write_text("only-a-test")
            async with TestServer(app) as pms, aiohttp.ClientSession() as client:
                api = library.Plex(
                    SOURCE | {"type": "plex", "url": "https://example.invalid"}, folder, client
                )
                api.url = str(pms.make_url("/")).rstrip("/")
                (row,) = await api.scan()
                await api.permit(row, "session")
                await api.report(row, "session", "paused", 18000)
        self.assertTrue(all(token == "only-a-test" and "X-Plex-Token" not in q for _, q, token in calls))
        (decision,) = [q for path, q, _ in calls if path == "/video/:/transcode/universal/decision"]
        self.assertEqual(decision["hasMDE"], "0")
        self.assertEqual(decision["directPlay"], "1")
        self.assertEqual(decision["path"], "/library/metadata/" + VIDEO["ratingKey"])
        self.assertEqual(decision["X-Plex-Client-Profile-Name"], "Generic")
        self.assertEqual(calls[-1][1]["state"], "paused")
        self.assertEqual(calls[-1][1]["time"], "18000")

    async def test_verified_cast_and_dlna_discovery_snapshot(self):
        from app.discovery import lan

        a, b = "a" * 32, "b" * 32
        cast = [("media", a, "192.168.10.2", "mDNS")]
        tv = [("media", b, "192.168.10.3", "SSDP")]
        with (
            patch.object(lan, "mdns", AsyncMock(return_value=cast)),
            patch.object(lan, "responses", AsyncMock(side_effect=[tv, []])),
        ):
            players = {}
            _, items = await lan.collect([object()], players=players)
            self.assertNotIn("192.168", str(items))
            self.assertEqual(players[lan.key("media", a)]["via"], "mDNS")
            self.assertEqual(players[lan.key("media", b)]["via"], "SSDP")

    async def test_companion_never_passes_plex_token_to_lan(self):
        tv = targets.Target(TV | {"type": "plex", "client": "screen-id"}, None)
        tv.companion = AsyncMock()
        provider = SimpleNamespace(
            url="https://plex.example.org",
            api=AsyncMock(return_value={"machineIdentifier": "serverid"}),
            headers={"X-Plex-Token": "private"},
        )
        await tv.start("unused", "video/mp4", {"kind": "movie", "_key": "15"}, 2200, provider)
        args = tv.companion.await_args.kwargs
        self.assertEqual(args["key"], "/library/metadata/15")
        self.assertNotIn("private", str(args))
        self.assertEqual(args["offset"], 2200)

    async def test_automatic_title_selection_uses_only_model_indices(self):
        from app.cinema.control import Cinema

        instance = object.__new__(Cinema)

        answer = "[1,0]"

        async def model(req):
            return web.json_response({"choices": [{"message": {"content": answer}}]})

        app = web.Application()
        app.router.add_post("/v1/chat/completions", model)
        async with TestServer(app) as httpd, aiohttp.ClientSession() as http:
            router = SimpleNamespace(
                post=lambda url, **opts: http.post(httpd.make_url("/v1/chat/completions"), **opts)
            )
            instance.d = SimpleNamespace(
                policy=SimpleNamespace(limit=lambda *a: 3),
                front=SimpleNamespace(fast="chat", http=router, router_headers={}),
            )
            result = {"items": [{"title": t, "genres": "Action", "rating": 8} for t in ("Eins", "Zwei")]}
            await instance.suggest(SimpleNamespace(project=P, check=lambda: None), result, {})
            self.assertEqual([x["title"] for x in result["items"]], ["Zwei", "Eins"])
            answer = "[999]"

            def revoked():
                raise ValueError("Keine Freigabe")

            with self.assertRaisesRegex(ValueError, "Keine Freigabe"):
                await instance.suggest(SimpleNamespace(project=P, check=revoked), result, {})
