"""Small ONVIF client. HTTP Digest and WS-Security UsernameToken, no redirects or discovery broadcasts."""

import asyncio
import base64
import hashlib
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import aiohttp
from defusedxml import ElementTree as ET

from . import config

SCHEMA = "http://www.onvif.org/ver10/schema"
NS = {
    "dev": "http://www.onvif.org/ver10/device/wsdl",
    "media": "http://www.onvif.org/ver10/media/wsdl",
    "media2": "http://www.onvif.org/ver20/media/wsdl",
    "ptz": "http://www.onvif.org/ver20/ptz/wsdl",
}
WSS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-"
MOVES = {"left": (-0.35, 0), "right": (0.35, 0), "up": (0, 0.35), "down": (0, -0.35), "in": 0.3, "out": -0.3}
UNAVAILABLE = (ValueError, KeyError, OSError, aiohttp.ClientError, ET.ParseError)


def envelope(d, kind, op, args):
    nonce = os.urandom(20)
    when = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    # UsernameToken PasswordDigest is fixed by the WS-Security camera protocol.
    sha = hashlib.sha1(nonce + when.encode() + d["password"].encode()).digest()
    return f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:t="{SCHEMA}"
        xmlns:m="{NS[kind]}" xmlns:w="{WSS}wssecurity-secext-1.0.xsd"
        xmlns:u="{WSS}wssecurity-utility-1.0.xsd">
        <s:Header><w:Security s:mustUnderstand="1"><w:UsernameToken>
        <w:Username>{escape(d["user"])}</w:Username>
        <w:Password Type="{WSS}username-token-profile-1.0#PasswordDigest">{base64.b64encode(sha).decode()}</w:Password>
        <w:Nonce EncodingType="{WSS}soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</w:Nonce>
        <u:Created>{when}</u:Created></w:UsernameToken></w:Security></s:Header>
        <s:Body><m:{op}>{args}</m:{op}></s:Body></s:Envelope>""".encode()


def endpoint(d, uri, kind):
    url = urlsplit(uri)
    scheme, default = ("http", 80) if kind == "http" else ("rtsp", 554)
    if (
        url.scheme != scheme
        or url.hostname != d["host"]
        or (url.port or default) != d[kind]
        or url.username is not None
        or url.fragment
    ):
        raise ValueError()
    return config.path(url.path + ("?" + url.query if url.query else ""))


def xml(raw):
    if len(raw) > 262144 or b"\x00" in raw:
        raise ValueError()
    node = ET.fromstring(raw.decode("utf-8-sig"), forbid_dtd=True)
    if node.find(".//{*}Fault") is not None:
        raise ValueError()
    return node


class Camera:
    def __init__(self, d, root=config.LINK):
        self.d = d
        self.sock = str(root / (d["id"] + ".http"))
        self.routes = {"dev": d["devicePath"], "media": "/onvif/media_service", "ptz": "/onvif/ptz_service"}
        self.profile = d.get("profile")
        self.stream = d.get("path")
        self.presets = {}
        self.profiles = []
        self.channels = []
        self.ptz = False
        self.version = ""
        self.busy = asyncio.Lock()
        self.moving = False

    async def call(self, kind, op, args="", timeout=3):
        d = self.d
        url = f"http://{d['host']}:{d['http']}{self.routes[kind]}"
        headers = {
            "Content-Type": f'application/soap+xml; charset=utf-8; action="{NS[kind]}/{op}"',
            "Accept-Encoding": "identity",
        }
        digest = aiohttp.DigestAuthMiddleware(d["user"], d["password"])
        async with aiohttp.ClientSession(
            connector=aiohttp.UnixConnector(path=self.sock),
            trust_env=False,
            auto_decompress=False,
            middlewares=(digest,),
        ) as client:
            async with client.post(
                url, data=envelope(d, kind, op, args), headers=headers, timeout=timeout, allow_redirects=False
            ) as response:
                if response.status != 200:
                    raise ValueError()
                raw = bytearray()
                async for part in response.content.iter_chunked(16384):
                    raw.extend(part)
                    if len(raw) > 262144:
                        raise ValueError()
        reply = xml(bytes(raw))
        result = reply.find(".//{*}" + op + "Response")
        if result is None:
            raise ValueError()
        return result

    @property
    def ref(self):
        return "<m:ProfileToken>" + config.token(self.profile) + "</m:ProfileToken>"

    async def discover(self):
        try:
            caps = await self.call("dev", "GetCapabilities", "<m:Category>All</m:Category>")
            for kind, tag in (("media", "Media"), ("ptz", "PTZ")):
                address = caps.findtext(".//{*}" + tag + "/{*}XAddr")
                if address:
                    self.routes[kind] = endpoint(self.d, address, "http")
        except UNAVAILABLE:
            pass  # Some inexpensive devices only answer at the conventional paths.
        try:
            await self.media("media")
        except UNAVAILABLE:
            services = await self.call(
                "dev", "GetServices", "<m:IncludeCapability>false</m:IncludeCapability>"
            )
            for service in services.findall("{*}Service"):
                for kind in ("ptz", "media2"):
                    if service.findtext("{*}Namespace") == NS[kind]:
                        self.routes[kind] = endpoint(self.d, service.findtext("{*}XAddr") or "", "http")
            if "media2" not in self.routes:
                raise ValueError() from None
            await self.media("media2")
        if "ptz" in self.d["allow"]:
            try:
                reply = await self.call("ptz", "GetPresets", self.ref)
                self.ptz = True
                for item in reply.findall("{*}Preset")[:32]:
                    try:
                        name = config.token(item.get("token"))
                    except ValueError:
                        continue
                    label = item.findtext("{*}Name") or name
                    self.presets[name] = label[:60] if label.isprintable() else name
            except UNAVAILABLE:
                pass

    async def media(self, kind):
        modern = kind == "media2"
        profiles = await self.call(kind, "GetProfiles", "<m:Type>All</m:Type>" if modern else "")
        self.profiles = []
        self.channels = []
        sources = {}
        self.profile = self.d.get("profile")
        self.ptz = False
        for item in profiles.findall("{*}Profiles")[:32]:
            try:
                ident = config.token(item.get("token"))
            except ValueError:
                continue
            if ident in self.profiles:
                self.ptz = False
                raise ValueError()
            self.profiles.append(ident)
            def config_part(name):
                return item.find("{*}Configurations/{*}"+name if modern else "{*}"+name+"Configuration")
            video = config_part("VideoEncoder") is not None
            if self.profile is None and video:
                self.profile = ident
            source = config_part("VideoSource")
            raw = source.findtext("{*}SourceToken", "").strip() if source is not None else ""
            # Profile tokens can identify two streams of the same lens.
            # Only a shared VideoSource token proves a shared video source.
            number = sources.setdefault(raw, len(sources)+1) if video and raw and len(raw)<=128 else None
            motor = config_part("PTZ") is not None
            if self.profile == ident:
                self.ptz = motor
            self.channels.append(dict(profile=ident, source=number, video=video, ptz=motor,
                                      mic=config_part("AudioEncoder") is not None,
                                      output=config_part("AudioOutput") is not None,
                                      selected=self.profile == ident))
        if self.profile not in self.profiles:
            raise ValueError()
        if not self.stream:
            setup = (
                "<m:Protocol>RTSP</m:Protocol>"
                if modern
                else "<m:StreamSetup><t:Stream>RTP-Unicast</t:Stream><t:Transport>"
                "<t:Protocol>RTSP</t:Protocol></t:Transport></m:StreamSetup>"
            )
            reply = await self.call(kind, "GetStreamUri", setup + self.ref)
            self.stream = endpoint(self.d, reply.findtext(".//{*}Uri") or "", "rtsp")
        self.version = "Media2" if modern else "Media"

    async def prepare(self):
        try:
            async with asyncio.timeout(14):
                await self.discover()
        except UNAVAILABLE:
            if not self.stream:
                raise
            if self.profile not in self.profiles:
                self.ptz = False

    async def stop(self):
        if self.moving:
            await self.call("ptz", "Stop", self.ref + "<m:PanTilt>true</m:PanTilt><m:Zoom>true</m:Zoom>", 1.5)
            self.moving = False

    async def move(self, direction, preset=None):
        if not self.ptz or "ptz" not in self.d["allow"] or self.busy.locked():
            raise ValueError()
        async with self.busy:
            if preset is not None:
                if preset not in self.presets:
                    raise ValueError()
                self.moving = True
                await self.call(
                    "ptz", "GotoPreset", self.ref + "<m:PresetToken>" + preset + "</m:PresetToken>"
                )
                return
            speed = MOVES[direction]
            velocity = (
                f'<t:PanTilt x="{speed[0]}" y="{speed[1]}"/>'
                if isinstance(speed, tuple)
                else f'<t:Zoom x="{speed}"/>'
            )
            self.moving = True
            try:
                await self.call(
                    "ptz",
                    "ContinuousMove",
                    self.ref + f"<m:Velocity>{velocity}</m:Velocity><m:Timeout>PT0.4S</m:Timeout>",
                    1.5,
                )
                await asyncio.sleep(0.2)
            finally:
                await self.stop()
