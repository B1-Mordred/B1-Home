"""Synthetic WS-Discovery replies and explicitly configured ONVIF video profiles."""

import asyncio
import ipaddress
import json
import unittest
import uuid
from unittest.mock import AsyncMock, patch

import test_jarvis55 as base
from test_discovery import IP, P, UID, announce, item

from app.cameras import config, onvif
from app.discovery import lan

PROBE = "90f83730-318c-49f4-a343-bb3a5db25946"
SECOND = "c435803a-2d46-422e-9053-fb70a0a80682"
OTHER = "c435803a-2d46-422e-9053-fb70a0a80683"
OTHER_IP = "192.168.65.41"


def reply(ip, *endpoints):
    matches = "".join(
        f"""<d:ProbeMatch>
        <a:EndpointReference><a:Address>urn:uuid:{ident}</a:Address></a:EndpointReference>
        <d:Types>dn:NetworkVideoTransmitter</d:Types>
        <d:XAddrs>http://{ip}/onvif/device_service
        http://{ip}:8080/onvif/device_service http://example.invalid/ignore</d:XAddrs>
        </d:ProbeMatch>"""
        for ident in endpoints
    )
    return f"""<s:Envelope xmlns:s="{lan.SOAP}" xmlns:a="{lan.ADDRESSING}" xmlns:d="{lan.WS}"
             xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
        <s:Header><a:RelatesTo>urn:uuid:{PROBE}</a:RelatesTo>
        <a:Action>{lan.WS}/ProbeMatches</a:Action></s:Header>
        <s:Body><d:ProbeMatches>{matches}</d:ProbeMatches></s:Body></s:Envelope>""".encode()


class Discovery(unittest.IsolatedAsyncioTestCase):
    grant = base.Orders.grant
    document = base.Orders.document

    def setUp(self):
        base.Orders.setUp(self)
        self.directory = self.d.discovery
        self.directory.path = self.root / "services.json"

    async def responses(self, *packets):
        loop = asyncio.get_running_loop()
        replies = [(data, (host, 3702)) for host, data in packets]
        with (
            patch.object(lan, "socket"),
            patch.object(lan.uuid, "uuid4", return_value=uuid.UUID(PROBE)),
            patch.object(loop, "sock_sendto", AsyncMock()) as send,
            patch.object(loop, "sock_recvfrom", AsyncMock(side_effect=[*replies, TimeoutError])),
        ):
            rows = await lan.responses(ipaddress.IPv4Interface("192.168.65.2/24"), True)
        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[1:], (lan.probe("urn:uuid:" + PROBE), (lan.GROUP, 3702)))
        return rows

    async def test_addresses_and_replies_do_not_multiply_channels_or_authorize_commands(self):
        packet = reply(IP, UID)
        with patch.object(onvif.Camera, "call", AsyncMock()) as command:
            rows = await self.responses((IP, packet), (IP, packet))
            expected = item("camera", uuid.UUID(UID).hex, "WS-Discovery")
            self.assertEqual(lan.summarize(rows), [expected])
            announce(self.directory, expected)
            state = self.directory.state(P)
            (camera,) = state["devices"]
            self.assertTrue(camera["online"])
            self.assertFalse(camera["managed"] or camera["level"])
            for private in (IP, UID, "device_service", "example.invalid"):
                self.assertNotIn(private, json.dumps(state))
            self.grant(4, cameras=0)
            self.assertFalse(self.directory.state(P)["devices"])
            self.grant(4)
            self.assertEqual(len(self.directory.state(P)["devices"]), 1)
            self.directory.enabled = False
            self.assertFalse(self.directory.state(P)["devices"])
        command.assert_not_awaited()

    async def test_service_disabled_missing_right_and_empty_round_are_distinct(self):
        from types import SimpleNamespace
        self.f.rooms = SimpleNamespace(enabled=False, revoke=lambda project: None)
        announce(self.directory)
        self.assertEqual(self.directory.state(P)["cameraStatus"], "disabled")
        self.f.rooms.enabled = True
        self.assertEqual(self.directory.state(P)["cameraStatus"], "empty")
        announce(self.directory, item("camera", uuid.UUID(UID).hex, "WS-Discovery"))
        self.assertEqual(self.directory.state(P)["cameraStatus"], "found")
        self.grant(4, cameras=0)
        self.assertEqual(self.directory.state(P)["cameraStatus"], "locked")
        self.directory.enabled = False
        self.assertNotIn("cameraStatus", self.directory.state(P))

    async def test_separate_endpoints_on_one_host_and_another_camera(self):
        rows = await self.responses(
            (IP, reply(IP, UID, SECOND)), (IP, reply(IP, SECOND)),
            (OTHER_IP, reply(OTHER_IP, OTHER)),
        )
        expected = [item("camera", uuid.UUID(x).hex, "WS-Discovery") for x in (UID, SECOND, OTHER)]
        devices = lan.summarize(rows)
        self.assertCountEqual(devices, expected)
        announce(self.directory, *devices)
        self.assertCountEqual(
            [x["id"] for x in self.directory.state(P)["devices"]],
            [x["id"] for x in expected],
        )
        # An endpoint claimed by a second sender remains ambiguous.
        conflict = await self.responses((OTHER_IP, reply(OTHER_IP, UID)))
        self.assertCountEqual(lan.summarize(rows + conflict), expected[1:])


class DualProfiles(unittest.IsolatedAsyncioTestCase):
    async def test_two_explicit_ptz_profiles_share_one_host_without_motion(self):
        common = dict(
            host=IP, project=P, room="Werkstatt", allow=["video", "ptz"],
            user="demo", password="synthetic",
        )
        devices = config.parse(json.dumps([
            dict(common, id="links", profile="ch1"), dict(common, id="rechts", profile="ch2"),
        ]))
        self.assertEqual({row["id"] for row in config.inventory(devices, P)}, {"links", "rechts"})
        self.assertFalse(config.inventory(devices, "Anderes"))
        profiles = onvif.xml(
            b'<r><Profiles token="ch1"><VideoEncoderConfiguration/><PTZConfiguration/></Profiles>'
            b'<Profiles token="ch2"><VideoEncoderConfiguration/><PTZConfiguration/></Profiles></r>'
        )
        for ident, channel in (("links", "ch1"), ("rechts", "ch2")):
            with self.subTest(channel=channel):
                cam = onvif.Camera(devices[ident])
                stream = onvif.xml(f"<r><Uri>rtsp://{IP}/{channel}</Uri></r>".encode())
                cam.call = AsyncMock(side_effect=[profiles, stream])
                await cam.media("media")
                self.assertEqual((cam.profile, cam.stream, cam.ptz), (channel, "/" + channel, True))
                self.assertEqual([x.args[1] for x in cam.call.await_args_list], ["GetProfiles", "GetStreamUri"])
                self.assertIn(f"<m:ProfileToken>{channel}</m:ProfileToken>", cam.call.await_args.args[2])

        missing = onvif.Camera(dict(devices["rechts"], profile="ch3"))
        missing.call = AsyncMock(return_value=profiles)
        with self.assertRaises(ValueError):
            await missing.media("media")
        missing.call.assert_awaited_once_with("media", "GetProfiles", "")
