"""Fixed LAN destinations. Discovery is a hint, never a playback grant."""

import asyncio
import base64
import itertools
import json
import re
import secrets
import socket
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.sax.saxutils import escape

from aiohttp import Fingerprint
from defusedxml.ElementTree import fromstring

from ..nodes.catalog import address, digest
from .library import Problem, bounded, clean, number

RENDERER = "urn:schemas-upnp-org:device:MediaRenderer:1"
KEYS = {
    "off": "KEY_POWER",
    "louder": "KEY_VOLUP",
    "quieter": "KEY_VOLDOWN",
    "mute": "KEY_MUTE",
    "pause": "KEY_PAUSE",
    "play": "KEY_PLAY",
    "stop": "KEY_STOP",
    "hdmi": "KEY_HDMI",
}
STATES = {
    "PLAYING": "playing",
    "PAUSED_PLAYBACK": "paused",
    "STOPPED": "stopped",
    "NO_MEDIA_PRESENT": "stopped",
    "PAUSED": "paused",
    "IDLE": "stopped",
}


def local(url, ip):
    v = urlsplit(url)
    if (
        v.scheme != "http"
        or v.hostname != ip
        or v.username is not None
        or v.fragment
        or not 1024 <= (v.port or 80) <= 65535
    ):
        raise ValueError()
    return url


def elapsed(t):
    if not re.fullmatch(r"\d{1,3}:\d\d:\d\d(?:\.\d+)?", t or ""):
        return 0
    h, m, s = t.split(":")
    return number((int(h) * 3600 + int(m) * 60 + float(s)) * 1000)


def clock(ms):
    s = ms // 1000
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"


async def locate(ip):
    # A unicast request to one locally configured host. Never follow a different host.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setblocking(False)
        loop = asyncio.get_running_loop()
        packet = f'M-SEARCH * HTTP/1.1\r\nHOST: {ip}:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: {RENDERER}\r\n\r\n'
        await loop.sock_sendto(sock, packet.encode(), (ip, 1900))
        async with asyncio.timeout(3):
            while True:
                data, (peer, _) = await loop.sock_recvfrom(sock, 8192)
                if peer != ip:
                    continue
                match = re.search(rb"(?im)^location:\s*([^\r\n]+)", data)
                if match:
                    return local(match[1].decode().strip(), ip)


class Target:
    def __init__(self, row, http, store=Path("/pairs")):
        self.row = row
        self.ip = address(row["ip"])
        self.mode = row["type"]
        self.http = http
        self.file = store / (row["id"] + ".pair")
        self.pairing = (json.loads(self.file.read_text()).get("incarnation", "")
                        if self.mode == "samsung" and self.file.is_file() else "")
        self.services = {}
        self.identity = ("", "", "")
        self.cast = None
        self.counter = itertools.count(1)
        self.media_key = None
        self.machine = ""
        self.url = None
        if self.mode not in {"samsung", "dlna", "cast", "plex"}:
            raise ValueError()
        if self.mode == "cast":
            uuid.UUID(row["uuid"])
        if self.mode == "plex" and not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", row["client"]):
            raise ValueError()
        if row.get("description"):
            local(row["description"], self.ip)
        if row.get("sha256") and not re.fullmatch("[a-fA-F0-9]{64}", row["sha256"]):
            raise ValueError()
        if row.get("autoWake") and not row.get("mac"):
            raise ValueError()
        if row.get("mac") and not re.fullmatch(r"[0-9a-fA-F]{12}", row["mac"].replace(":", "")):
            raise ValueError()

    def info(self):
        actions = ["probe"]
        if self.row.get("mac"):
            actions += ["wake"]
        if self.mode == "samsung":
            actions += ["pair", "plex", "off", "louder", "quieter", "mute", "hdmi"]
        if self.mode == "cast":
            actions += ["louder", "quieter", "mute"]
        mac = (self.row.get("mac") or "").replace(":", "").lower()
        wake = self.row.get("autoWake") is True
        return {
            "id": self.row["id"],
            "binding": digest([self.pairing, mac, wake] + [self.row.get(k) for k in (
                "project", "id", "type", "ip", "client", "uuid", "sha256", "description")]),
            **({"discovery": self.row["discovery"]}
               if re.fullmatch("[a-f0-9]{64}", self.row.get("discovery", "")) else {}),
            "note": self.row.get("note", ""),
            "name": self.row["name"],
            "room": self.row["room"],
            "type": self.mode,
            "autoWake": wake,
            "actions": actions,
        }

    async def samsung(self, op, *, defer=False):
        pin = self.row.get("sha256")
        secure = bool(pin)
        conn = "wss://" + self.ip + ":8002" if secure else "ws://" + self.ip + ":8001"
        path = "/api/v2/channels/samsung.remote.control"
        params = {"name": base64.b64encode(b"JARVIS B1").decode()}
        paired = False
        if self.file.is_file():
            prev = json.loads(self.file.read_text())
            paired = prev.get("host") == self.ip and prev.get("pin") == pin
            if secure and paired:
                params["token"] = prev["token"]
        if op != "pair" and not paired:
            raise Problem("Samsung zuerst am Fernseher koppeln.")
        async with asyncio.timeout(35 if op == "pair" else 7):
            async with self.http.ws_connect(
                conn + path,
                params=params,
                ssl=Fingerprint(bytes.fromhex(pin)) if secure else True,
                max_msg_size=65536,
            ) as ws:
                event = await ws.receive_json()
                if event.get("event") != "ms.channel.connect":
                    raise Problem("Samsung hat die Kopplung abgelehnt.")
                token = str(event.get("data", {}).get("token") or params.get("token", ""))
                if op == "pair":
                    result = json.dumps({"pin": pin, "token": token, "host": self.ip,
                                         "incarnation": secrets.token_hex(16)})
                    if defer:
                        return result
                    self.file.write_text(result)
                    self.file.chmod(0o600)
                    self.pairing = json.loads(result)["incarnation"]
                    return
                if op == "plex":
                    payload = {
                        "method": "ms.channel.emit",
                        "params": {
                            "event": "ed.apps.launch",
                            "to": "host",
                            "data": {
                                "action_type": "DEEP_LINK",
                                "appId": self.row.get("plexApp", "3201512006963"),
                                "metaTag": "",
                            },
                        },
                    }
                else:
                    payload = {
                        "method": "ms.remote.control",
                        "params": {
                            "Cmd": "Click",
                            "DataOfCmd": KEYS[op],
                            "Option": "false",
                            "TypeOfRemote": "SendRemoteKey",
                        },
                    }
                await ws.send_json(payload)
                await asyncio.sleep(0.2)

    async def discover(self):
        if self.services:
            return
        cfg = self.row
        url = local(cfg["description"], self.ip) if cfg.get("description") else await locate(self.ip)
        async with self.http.get(url, allow_redirects=False, timeout=4) as res:
            if res.status != 200:
                raise Problem("DLNA-Gerätebeschreibung fehlt.")
            root = fromstring(await bounded(res, 262144))
        self.identity = tuple(
            clean(root.findtext(".//{*}device/{*}" + k, ""), 48)
            for k in ("manufacturer", "modelName", "friendlyName")
        )
        services = {}
        for node in root.findall(".//{*}service"):
            kind = node.findtext("{*}serviceType", "")
            match = re.fullmatch(
                r"urn:schemas-upnp-org:service:(AVTransport|ConnectionManager):[1-3]", kind
            )
            if match:
                control = node.findtext("{*}controlURL", "")
                services[match[1]] = (kind, local(urljoin(url, control), self.ip))
        if "AVTransport" not in services:
            raise Problem("TV meldet kein DLNA AVTransport.")
        self.services = services

    async def soap(self, op, service="AVTransport", **args):
        await self.discover()
        kind, url = self.services[service]
        args = ({"InstanceID": "0"} if service == "AVTransport" else {}) | args
        fields = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in args.items())
        data = (
            f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f'<s:Body><u:{op} xmlns:u="{kind}">{fields}</u:{op}></s:Body></s:Envelope>'
        )
        async with self.http.post(
            url,
            headers={"SOAPACTION": f'"{kind}#{op}"', "Content-Type": 'text/xml; charset="utf-8"'},
            data=data.encode(),
            timeout=5,
            allow_redirects=False,
        ) as res:
            if res.status != 200:
                self.services.clear()
                raise Problem("DLNA-Befehl abgelehnt. Format und Gerätefreigabe prüfen.")
            return fromstring(await bounded(res, 262144))

    async def companion(self, path, **args):
        headers = {
            "X-Plex-Target-Client-Identifier": self.row["client"],
            "X-Plex-Client-Identifier": "B1-JARVIS",
        }
        url = f"http://{self.ip}:{int(self.row.get('port', 32500))}/player/" + path
        async with self.http.get(
            local(url, self.ip),
            headers=headers,
            params=dict(commandID=next(self.counter), **args),
            allow_redirects=False,
            timeout=5,
        ) as res:
            if res.status != 200:
                raise Problem("Plex Companion nicht erreichbar. App und Freigabe prüfen.")
            raw = await bounded(res, 65536)
            root = fromstring(raw) if raw.strip().startswith(b"<") else None
            if root is not None and root.get("code", "200") != "200":
                raise Problem("Plex-Player hat den Befehl abgelehnt.")
            return root

    def google(self, op, **args):
        from pychromecast import get_chromecast_from_host

        if not self.cast:
            cast = get_chromecast_from_host(
                (self.ip, 8009, uuid.UUID(self.row["uuid"]), None, self.row["name"]), tries=1, timeout=4
            )
            try:
                cast.wait(7)
            except Exception:
                cast.disconnect(timeout=3)
                raise
            self.cast = cast
        player = self.cast.media_controller
        if op == "start":
            player.play_media(**args)
        elif op == "status":
            state = player.status
            if state.content_id and state.content_id != self.url:
                return "stopped", 0
            return STATES.get(state.player_state, "loading"), number(
                (state.adjusted_current_time or 0) * 1000
            )
        elif op == "seek":
            player.seek(args["position"] / 1000)
        elif op == "mute":
            self.cast.set_volume_muted(not self.cast.status.volume_muted)
        elif op == "louder":
            self.cast.volume_up()
        elif op == "quieter":
            self.cast.volume_down()
        elif op in {"play", "pause", "stop"}:
            getattr(player, op)()
        elif op != "probe":
            raise ValueError()

    async def start(self, url, mime, row, position, provider):
        self.url = url
        if self.mode == "cast":
            await asyncio.to_thread(
                self.google,
                "start",
                url=url,
                content_type=mime,
                title=row["title"],
                current_time=position / 1000,
                stream_type="BUFFERED",
            )
        elif self.mode == "plex":
            if not hasattr(provider, "url"):
                raise Problem("Plex Companion benötigt einen Plex-Titel.")
            host = urlsplit(provider.url)
            server = await provider.api("/")
            self.media_key = "/library/metadata/" + row["_key"]
            self.machine = server["machineIdentifier"]
            # The signed-in client must have its own access. Never send the server token over LAN.
            await self.companion(
                "playback/playMedia",
                type={"track": "music", "photo": "photo"}.get(row["kind"], "video"),
                providerIdentifier="com.plexapp.plugins.library",
                machineIdentifier=self.machine,
                protocol="https",
                address=host.hostname,
                port=host.port or 443,
                key=self.media_key,
                offset=position,
            )
        else:
            cls = {
                "audio": "audioItem.musicTrack",
                "image": "imageItem.photo",
                "video": "videoItem.movie",
            }[mime.split("/")[0]]
            meta = (
                '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
                f'<item id="1" parentID="0" restricted="1"><dc:title>{escape(row["title"])}</dc:title><upnp:class>object.item.{cls}</upnp:class>'
                f'<res protocolInfo="http-get:*:{mime}:*">{escape(url)}</res></item></DIDL-Lite>'
            )
            await self.soap("SetAVTransportURI", CurrentURI=url, CurrentURIMetaData=meta)
            await self.soap("Play", Speed="1")
            if position:
                await self.command("seek", position)

    async def status(self):
        if self.mode == "cast":
            return await asyncio.to_thread(self.google, "status")
        if self.mode == "plex":
            root = await self.companion("timeline/poll", wait=0)
            for el in root.findall(".//Timeline"):
                if (
                    el.get("key") == self.media_key
                    and el.get("machineIdentifier", self.machine) == self.machine
                ):
                    return el.get("state", "loading"), number(el.get("time"))
            return "stopped", 0
        info = await self.soap("GetTransportInfo")
        state = STATES.get(info.findtext(".//{*}CurrentTransportState"), "loading")
        if state == "stopped":
            return state, 0
        pos = await self.soap("GetPositionInfo")
        uri = pos.findtext(".//{*}TrackURI")
        if uri and uri not in {"NOT_IMPLEMENTED", self.url}:
            return "stopped", 0
        return state, elapsed(pos.findtext(".//{*}RelTime"))

    async def command(self, op, position=0):
        if op == "wake":
            mac = bytes.fromhex(self.row["mac"].replace(":", ""))
            if len(mac) != 6:
                raise ValueError()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(b"\xff" * 6 + mac * 16, ("255.255.255.255", 9))
        elif op == "probe":
            if self.mode == "cast":
                await asyncio.to_thread(self.google, "probe")
            elif self.mode == "plex":
                await self.companion("timeline/poll", wait=0)
            else:
                await self.discover()
                if "ConnectionManager" in self.services:
                    sink = (await self.soap("GetProtocolInfo", "ConnectionManager")).findtext(
                        ".//{*}Sink", ""
                    )
                    formats = sorted(
                        set(re.findall(r"http-get:[^:]*:((?:audio|video|image)/[a-zA-Z0-9.+-]+):", sink))
                    )
                    if formats:
                        return "DLNA · " + ", ".join(formats[:28])
            return "Empfänger erreichbar."
        elif self.mode == "samsung" and op in self.info()["actions"]:
            await self.samsung(op)
        elif self.mode == "cast":
            await asyncio.to_thread(self.google, op, position=position)
        elif self.mode == "plex":
            if op == "seek":
                await self.companion("playback/seekTo", offset=position)
            else:
                await self.companion(
                    "playback/" + {"play": "play", "pause": "pause", "stop": "stop"}[op]
                )
        elif op == "seek":
            await self.soap("Seek", Unit="REL_TIME", Target=clock(position))
        elif op == "play":
            await self.soap("Play", Speed="1")
        else:
            await self.soap({"pause": "Pause", "stop": "Stop"}[op])
        return "Kopplung bestätigt." if op == "pair" else "Befehl gesendet."
