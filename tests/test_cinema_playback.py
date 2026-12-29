"""Playback handover with a temporary library and a simulated TV."""

import shutil
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

from device_grants import allow
import test_cinema as base
import test_speakers as speakers
from aiohttp import web

from app.cinema import gateway, library


class Playback(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    api = base.CinemaWeb.api

    async def asyncSetUp(self):
        await super().asyncSetUp()
        root = Path(self.temp.name)
        self.share = root / "films"
        self.share.mkdir()
        for title in ("Nord", "Sued"):
            with wave.open(str(self.share / (title + ".wav")), "wb") as file:
                file.setparams((1, 1, 8000, 0, "NONE", ""))
                file.writeframes(bytes([128]) * 8000 * 90)
        (self.share / "Bild.png").write_bytes(b"synthetic-photo")
        self.gw = gateway.Gateway(
            dict(sources=[base.SOURCE], targets=[base.TV], bind="192.168.10.5"), None, root
        )
        if not shutil.which("ffprobe"):
            # The web-only image has no media tools. Keep real file and signature checks.
            provider = self.gw.library.providers["films"]
            original_details = provider.details

            async def fixture_details(row):
                if row["kind"] != "track":
                    return await original_details(row)
                with provider.open(row) as source, wave.open(source, "rb") as audio:
                    duration = audio.getnframes() * 1000 // audio.getframerate()
                return {"audio": ["und · pcm_u8"], "duration": duration}

            provider.details = fixture_details
        self.tv = self.gw.targets["salon"]
        self.tv.start = AsyncMock()
        self.tv.status = AsyncMock(return_value=("playing", 12000))
        self.tv.command = AsyncMock()
        runner = web.AppRunner(self.gw.app("web"))
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        self.media = self.front.desk.cinema
        self.media.enabled = True
        self.media.socket = str(root / "cinema.sock")
        await web.UnixSite(runner, self.media.socket).start()
        await self.media.open()
        self.addAsyncCleanup(self.media.shutdown)
        items = (await self.api("list"))["items"]
        self.rows = {r["title"]: dict(id=r["id"], source=r["source"]) for r in items}

    async def rejected(self, title="Sued", target="browser", status=422, **args):
        reply = await self.post(
            "cinema", project=self.p, op="start", target=target, **self.rows[title], **args
        )
        self.assertEqual(reply.status, status)
        return (await reply.json())["error"]["message"]

    async def test_declined_browser_switch_preserves_player_and_explicit_switch_replaces_it(self):
        play = await self.api("start", target="browser", tab="a"*32, **self.rows["Nord"])
        await self.api("event", id=play["id"], tab="a"*32, state="playing", position=22000)
        with patch.object(self.front.desk.wled, "level", return_value=0):
            self.assertIn("Kinolicht", await self.rejected(cinema=True, room="Saal"))
        with patch.object(self.front.desk.wled, "level", return_value=3):
            self.assertIn("Raum", await self.rejected(cinema=True))
        await self.rejected(audio=9)
        await self.rejected(mode="unbekannt")
        (self.share / "Bild.png").unlink()
        await self.rejected("Bild")
        (player,) = (await self.api("current", tab="a"*32))["players"]
        self.assertEqual((player["id"], player["position"], player["owner"]), (play["id"], 22000, True))
        self.assertEqual(len(self.gw.sessions), 1)
        new = await self.api("start", target="browser", tab="b"*32, **self.rows["Sued"])
        self.assertEqual(list(self.media.active), [new["id"]])
        self.assertEqual(len(self.gw.sessions), 1)
        details = await self.api("details", **self.rows["Nord"])
        self.assertEqual((details["offset"], details["duration"], len(details["audio"])), (22000, 90000, 1))
        (self.share / "Nord.wav").unlink()
        await self.rejected("Nord")
        self.assertEqual(list(self.media.active), [new["id"]])

    async def test_stop_or_policy_change_during_preparation_discards_new_session(self):
        rpc = self.media.call
        for stop in (True, False):
            play = await self.api("start", target="browser", **self.rows["Nord"])
            old = self.media.active[play["id"]]

            async def interrupt(access, op, **args):
                result = await rpc(access, op, **args)
                if op == "start":
                    if stop:
                        await self.media.control(old, "stop", 0)
                    else:
                        self.cap(1)
                return result

            with patch.object(self.media, "call", side_effect=interrupt):
                await self.rejected(status=422 if stop else 403)
            await self.media.finish(old)
            self.assertFalse(self.media.active or self.media.pending or self.gw.sessions)

    def authorize_tv(self):
        allow(self.front.desk, self.p, "cinema", self.tv.info(), session=self.front.sessions[self.sid])

    async def test_tv_preflight_and_failure_after_exclusive_switch(self):
        await self.rejected(target="salon", status=403)
        self.tv.start.assert_not_awaited()
        self.authorize_tv()
        play = await self.api("start", target="salon", **self.rows["Nord"])
        await self.rejected(target="salon", audio=7)
        self.assertEqual(list(self.media.active), [play["id"]])
        self.tv.start.assert_awaited_once()
        self.tv.command.assert_not_awaited()
        self.tv.start.side_effect = library.Problem("Empfänger lehnt ab.")
        self.assertIn("bisherigen Titel", await self.rejected(target="salon"))
        self.tv.command.assert_awaited_once_with("stop")
        self.assertFalse(self.gw.sessions or self.media.active)

    async def test_photo_rejects_time_commands_but_allows_takeover_and_stop(self):
        photo = await self.api("start", target="browser", tab="a"*32, **self.rows["Bild"])
        for command in ("play", "pause", "seek"):
            reply = await self.post("cinema", project=self.p, op="control", id=photo["id"],
                                    command=command, position=30000)
            self.assertEqual(reply.status, 422)
            self.assertIn("Foto", (await reply.json())["error"]["message"])
            self.assertFalse(self.media.active[photo["id"]].command)
        await self.api("takeover", id=photo["id"], tab="b"*32)
        (current,) = (await self.api("current", tab="b"*32))["players"]
        self.assertTrue(current["owner"])
        await self.api("control", id=current["id"], command="stop")
        self.assertFalse(self.media.active or self.gw.sessions)

    async def test_photo_tv_has_no_time_position_even_for_direct_rpc(self):
        self.authorize_tv()
        photo = await self.api("start", target="salon", position=30000, **self.rows["Bild"])
        self.assertEqual(self.tv.start.await_args.args[3], 0)
        player = self.media.active[photo["id"]]
        for cmd in ("play", "pause", "seek"):
            with self.assertRaises(library.Problem):
                await self.media.call(player.access, "control", key=player.result["key"],
                                      command=cmd, position=30000)
        self.tv.command.assert_not_awaited()

    async def test_tv_uses_accepted_destination_until_next_heartbeat(self):
        self.authorize_tv()
        # No heartbeat between the two commands.
        with patch.object(self.media, "watch", new=AsyncMock()):
            play = await self.api("start", target="salon", **self.rows["Nord"])
        player = self.media.active[play["id"]]
        player.result["position"] = 10000
        for delta, expected in ((20000, 30000), (15000, 45000)):
            await self.media.control(player, "seek", delta, relative=True)
            self.tv.command.assert_awaited_with("seek", expected)
        self.tv.command.side_effect = library.Problem("Empfänger lehnt ab.")
        with self.assertRaises(library.Problem):
            await self.media.control(player, "seek", 2000)
        self.assertEqual(player.seek_from, 45000)
        self.assertEqual(player.result["position"], 10000)
        self.tv.command.side_effect = None

    async def test_two_controls_without_status_refresh_use_relative_delta(self):
        play = await self.api("start", target="browser", **self.rows["Nord"])
        ref = play["id"]
        await self.api("event", id=ref, state="playing", position=5000)
        for expected in (35000, 65000):
            await self.api("control", id=ref, command="seek", position=35000, delta=30000)
            self.assertEqual(self.media.active[ref].pending_position, expected)
        with self.assertRaises(ValueError):
            await self.media.control(self.media.active[ref], "pause", 30000, relative=True)

    async def test_relative_seeks_follow_pending_destination_even_at_zero(self):
        play = await self.api("start", target="browser", **self.rows["Nord"])
        ref = play["id"]
        await self.api("event", id=ref, state="playing", position=10000)
        player = self.media.active[ref]
        for delta, expected in ((30000, 40000), (15000, 55000), (-60000, 0), (5000, 5000)):
            await self.media.control(player, "seek", player.seek_from + delta)
            self.assertEqual(player.view()["pendingPosition"], expected)

    async def test_delayed_duplicate_ack_does_not_skip_seek_or_state_change(self):
        for first, second, before, after in (
            ("seek", "play", "paused", "playing"),
            ("pause", "seek", "playing", "paused"),
        ):
            play = await self.api("start", target="browser", **self.rows["Nord"])
            ref = play["id"]
            await self.api("event", id=ref, state=before, position=10000)
            await self.api("control", id=ref, command=first, position=40000)
            (issued,) = (await self.api("current"))["players"]
            ack = issued["command"]["serial"]
            await self.api("control", id=ref, command=second, position=40000)
            stale = await self.api("event", id=ref, state=before, position=10000, ack="stale")
            self.assertEqual(stale["pending"], 2)
            self.assertEqual(stale["pendingPosition"], 40000)
            self.assertEqual(stale["command"], issued["command"])
            pos = 40000 if first == "seek" else 10000
            for _ in range(2):
                progress = await self.api("event", id=ref, state="paused", position=pos, ack=ack)
                self.assertEqual(progress["pending"], 1)
                self.assertEqual(progress["command"]["cmd"], second)
                self.assertGreater(progress["command"]["sequence"], issued["command"]["sequence"])
            done = await self.api("event", id=ref, state=after, position=40000,
                                  ack=progress["command"]["serial"])
            self.assertFalse(done["command"])
            self.assertEqual((done["state"], done["position"]), (after, 40000))
            await self.api("control", id=ref, command="stop")

    async def test_pending_commands_discarded_on_stop_takeover_or_revocation(self):
        from app.cinema.control import MAX_COMMANDS

        play = await self.api("start", tab="a"*32, target="browser", **self.rows["Nord"])
        ref = play["id"]
        player = self.media.active[ref]
        for _ in range(MAX_COMMANDS):
            await self.media.control(player, "seek", 20000)
        with self.assertRaises(library.Problem):
            await self.media.control(player, "pause", 0)
        await self.api("takeover", id=ref, tab="b"*32)
        self.assertFalse(player.commands)
        await self.api("control", id=player.id, command="pause")
        await self.api("control", id=player.id, command="stop")
        self.assertFalse(player.commands)
        play = await self.api("start", target="browser", **self.rows["Nord"])
        player = self.media.active[play["id"]]
        await self.media.control(player, "seek", 30000)
        self.cap(1)
        with self.assertRaises(ValueError):
            self.media.event(player, dict(id=player.id, position=0, state="playing"))
        await self.media.finish(player)
        self.assertFalse(player.commands)
