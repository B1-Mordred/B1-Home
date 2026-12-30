"""Closed DNS-SD catalogue for inventory only. No endpoint or discovery text is exported."""

import re
from dataclasses import dataclass

from . import registry, upnp


@dataclass(frozen=True)
class Group:
    title: str
    services: dict[str, str]
    tools: tuple[str, ...] = ()
    voice_right: str = ""
    admin_voice: bool = False


# A host can advertise several protocols for the same function. The labels below
# are also the only service details permitted in the directory snapshot.
GROUPS = {
    "vnc": Group("VNC-Server", {"_rfb._tcp": "RFB", "_vnc._tcp": "VNC"}, admin_voice=True),
    "rdp": Group("Remotedesktop", {"_rdp._tcp": "RDP"}, admin_voice=True),
    "ssh": Group("SSH-Server", {"_ssh._tcp": "SSH", "_sftp-ssh._tcp": "SFTP"}, admin_voice=True),
    "workstation": Group("Netzwerkrechner", {"_workstation._tcp": "Workstation"}),
    "storage": Group(
        "Dateidienst",
        {
            "_smb._tcp": "SMB",
            "_nfs._tcp": "NFS",
            "_afpovertcp._tcp": "AFP",
            "_webdav._tcp": "WebDAV",
            "_webdavs._tcp": "WebDAV über TLS",
            "_ftp._tcp": "FTP",
        },
        admin_voice=True,
    ),
    "printer": Group(
        "Drucker oder Scanner",
        {
            "_ipp._tcp": "IPP",
            "_ipps._tcp": "IPPS",
            "_printer._tcp": "LPD",
            "_pdl-datastream._tcp": "Direktdruck",
            "_print-caps._tcp": "Druckfunktionen",
            "_uscan._tcp": "eSCL",
            "_uscans._tcp": "eSCL über TLS",
            "_scanner._tcp": "Scanner",
            "_sane-port._tcp": "SANE",
        },
    ),
    "print3d": Group(
        "3D-Druckdienst",
        {
            "_octoprint._tcp": "OctoPrint",
            "_moonraker._tcp": "Moonraker",
            "_prusalink._tcp": "PrusaLink",
            "_prusa-link._tcp": "PrusaLink",
            "_creality._udp": "Creality",
            "_creality._tcp": "Creality",
        },
    ),
    "plex": Group("Plex-Medienserver", {"_plexmediasvr._tcp": "Plex"}, ("cinema",), "cinema"),
    "audio": Group(
        "Netzwerkaudio",
        {
            "_raop._tcp": "AirPlay-Audio",
            "_spotify-connect._tcp": "Spotify Connect",
            "_sonos._tcp": "Sonos",
        },
        ("cinema",),
        "cinema",
    ),
    "rtsp": Group(
        "Videostream",
        {"_rtsp._tcp": "RTSP", "_rtsps._tcp": "RTSPS"},
        ("cameras", "vision"),
        "scene",
    ),
    "ha": Group("Home Assistant", {"_home-assistant._tcp": "Home Assistant"}),
    "homekit": Group(
        "HomeKit-Gerät",
        {
            "_hap._tcp": "HAP",
            "_hap._udp": "HAP über UDP",
            "_homekit._tcp": "HomeKit",
        },
    ),
    "matter": Group(
        "Matter-Gerät",
        {
            "_matter._tcp": "Matter",
            "_matterc._udp": "Matter-Einrichtung",
        },
    ),
    "thread": Group("Thread-Router", {"_meshcop._udp": "MeshCoP"}),
    "hue": Group("Hue-Bridge", {"_hue._tcp": "Philips Hue"}),
    "shelly": Group("Shelly-Gerät", {"_shelly._tcp": "Shelly"}),
    "valetudo": Group(
        "Valetudo-Saugroboter", {"_valetudo._tcp": "Valetudo"}, ("vacuum",), "vacuum"
    ),
    "mqtt": Group(
        "MQTT-Broker",
        {
            "_mqtt._tcp": "MQTT",
            "_mqtts._tcp": "MQTT über TLS",
            "_secure-mqtt._tcp": "MQTT über TLS",
        },
        admin_voice=True,
    ),
}

# Keep the established queries even for responders that do not enumerate types.
DIRECT = {service + ".local." for group in GROUPS.values() for service in group.services}

GROUPS.update(
    {
        "tv": Group(
            "Smart-TV oder Streaminggerät",
            {
                "_airplay._udp": "AirPlay über UDP",
                "_smartview._tcp": "Samsung Smart View",
                "_androidtvremote2._tcp": "Android TV",
                "_philipstv_rpc._tcp": "Philips TV",
                "_philipstv_s_rpc._tcp": "Philips TV",
                "_viziocast._tcp": "Vizio",
                "_appletv-v2._tcp": "Apple TV",
                "_mediaremotetv._tcp": "Apple TV",
                "_hbbtv-ait._tcp": "HbbTV",
            },
            ("cinema",),
            "cinema",
        ),
        "media_library": Group(
            "Mediendienst",
            {
                "_daap._tcp": "DAAP",
                "_dpap._tcp": "DPAP",
                "_home-sharing._tcp": "Privatfreigabe",
                "_xbmc-jsonrpc-h._tcp": "Kodi",
                "_vlc-http._tcp": "VLC",
                "_mass._tcp": "Music Assistant",
                "_mpd._tcp": "MPD",
                "_volumio._tcp": "Volumio",
            },
            ("cinema",),
            "cinema",
        ),
        "speakers": Group(
            "Netzwerklautsprecher",
            {
                "_heos-audio._tcp": "HEOS",
                "_soundtouch._tcp": "Bose SoundTouch",
                "_bangolufsen._tcp": "Bang & Olufsen",
                "_devialet-http._tcp": "Devialet",
                "_linkplay._tcp": "LinkPlay",
                "_musc._tcp": "BluOS",
                "_rio._tcp": "Russound",
                "_stream-magic._tcp": "StreamMagic",
                "_smoip._tcp": "StreamMagic",
            },
            ("cinema",),
            "cinema",
        ),
        "network_video": Group(
            "Kamera oder Rekorder",
            {
                "_axis-video._tcp": "Axis",
                "_vapix-http._tcp": "VAPIX",
                "_vapix-https._tcp": "VAPIX",
                "_axis-nvr._tcp": "Axis NVR",
                "_axis-nvr._udp": "Axis NVR",
                "_indi-allsky._tcp": "INDI Allsky",
                "_flir-ircam._tcp": "FLIR",
                "_gopro-web._udp": "GoPro",
                "_netvu-video._tcp": "NetVu",
            },
            ("cameras", "vision"),
            "scene",
        ),
        "lighting": Group(
            "Lichtsystem",
            {
                "_lifx._udp": "LIFX",
                "_nanoleafapi._tcp": "Nanoleaf",
                "_nanoleafms._tcp": "Nanoleaf",
                "_elg._tcp": "Elgato",
                "_lutron._tcp": "Lutron",
                "_deako._tcp": "Deako",
                "_huesync._tcp": "Hue Sync",
                "_tlight._tcp": "Trimlight",
            },
        ),
        "bridge": Group(
            "Smart-Home-Zentrale",
            {
                "_kizbox._tcp": "Overkiz",
                "_kizboxdev._tcp": "Overkiz",
                "_bond._tcp": "Bond",
                "_powerview._tcp": "PowerView",
                "_powerview-g3._tcp": "PowerView Gen 3",
                "_bbxsrv._tcp": "BleBox",
                "_miio._udp": "Xiaomi MiIO",
                "_ewelink._tcp": "eWeLink",
                "_knx._tcp": "KNX",
                "_knx._udp": "KNX",
                "_dvl-deviceapi._tcp": "devolo",
            },
        ),
        "zigbee": Group(
            "Zigbee-Gateway",
            {
                "_zigbee-bridge._tcp": "Zigbee",
                "_zigbee-bridge._udp": "Zigbee",
                "_zigbee-gateway._tcp": "Zigbee",
                "_zigbee-gateway._udp": "Zigbee",
                "_zigate-zigbee-gateway._tcp": "ZiGate",
                "_zigstar_gw._tcp": "ZigStar",
                "_zigbee-coordinator._tcp": "Zigbee",
                "_slzb-06._tcp": "SMLIGHT",
                "_uzg-01._tcp": "UZG-01",
                "_xzg._tcp": "XZG",
                "_czc._tcp": "CZC",
            },
        ),
        "zwave": Group(
            "Z-Wave-Gateway",
            {
                "_zwave-js-server._tcp": "Z-Wave JS",
                "_z-wave._tcp": "Z-Wave",
                "_z-wave._udp": "Z-Wave",
            },
        ),
        "appliance": Group(
            "Haushaltsgerät",
            {
                "_homeconnect._tcp": "Home Connect",
                "_mieleathome._tcp": "Miele@home",
                "_mieleacs._tcp": "Miele",
                "_mieleprof._tcp": "Miele Professional",
            },
        ),
        "climate": Group(
            "Raumklima",
            {
                "_dkapi._tcp": "Daikin",
                "_ecobee._tcp": "ecobee",
                "_airgradient._tcp": "AirGradient",
                "_altruist._tcp": "Altruist",
                "_haven._tcp": "HAVEN",
                "_prana._tcp": "PRANA",
                "_rabbitair._udp": "Rabbit Air",
                "_tbk_vmc._tcp": "Lüftung",
            },
        ),
        "meter": Group(
            "Verbrauchszähler",
            {
                "_stromleser._tcp": "Strom",
                "_waermeleser._tcp": "Wärme",
                "_wasserleser._tcp": "Wasser",
                "_gasleser._tcp": "Gas",
                "_gaspulse._tcp": "Gas",
                "_iometer._tcp": "iometer",
                "_p1dongle._udp": "P1",
                "_powersensor._udp": "PowerSensor",
                "_wattwaechter._tcp": "Wattwächter",
            },
        ),
        "energy": Group(
            "Energiesystem",
            {
                "_enphase-envoy._tcp": "Enphase",
                "_solaredge-modbus._tcp": "SolarEdge",
                "_solarman._tcp": "Solarman",
                "_homewizard._tcp": "HomeWizard",
                "_hwenergy._tcp": "HomeWizard",
                "_plugwise._tcp": "Plugwise",
                "_mypv._tcp": "my-PV",
                "_ship._tcp": "EEBUS",
            },
        ),
        "charging": Group(
            "Ladestation",
            {
                "_openevse._tcp": "OpenEVSE",
                "_nrgkick._tcp": "NRGkick",
                "_technove-stations._tcp": "TechnoVE",
            },
        ),
        "ups": Group("USV", {"_nut._tcp": "Network UPS Tools"}, admin_voice=True),
        "voice": Group(
            "Sprachdienst",
            {"_wyoming._tcp": "Wyoming", "_voice-support._tcp": "Sprachassistent"},
            ("speakers",),
            "duplex",
        ),
        "jarvis": Group(
            "JARVIS-Terminaldienst",
            {"_b1-jarvis._tcp": "B1"},
            ("terminals", "world"),
            "world",
            admin_voice=True,
        ),
        "backup": Group(
            "Netzwerkspeicher",
            {
                "_adisk._tcp": "Time Machine",
                "_odisk._tcp": "Optisches Laufwerk",
                "_qdiscover._tcp": "QNAP",
                "_wd-2go._tcp": "WD",
                "_nfs-domainroot._tcp": "NFS",
            },
            admin_voice=True,
        ),
        "infrastructure": Group(
            "Netzwerkdienst",
            {
                "_airport._tcp": "AirPort",
                "_fbx-api._tcp": "Freebox",
                "_ntp._udp": "NTP",
                "_domain._udp": "DNS",
                "_system-bridge._tcp": "System Bridge",
                "_kdeconnect._udp": "KDE Connect",
                "_libvirt._tcp": "libvirt",
            },
            admin_voice=True,
        ),
        "sync": Group(
            "Kalender oder Kontakte",
            {
                "_caldav._tcp": "CalDAV",
                "_caldavs._tcp": "CalDAV über TLS",
                "_carddav._tcp": "CardDAV",
                "_carddavs._tcp": "CardDAV über TLS",
            },
            admin_voice=True,
        ),
    }
)

# Adapter-owned services never fall through to a less restrictive category.
RESERVED = {
    "_http._tcp",
    "_https._tcp",
    "_airplay._tcp",
    "_googlecast._tcp",
    "_esphomelib._tcp",
    "_wled._tcp",
    "_b1-terminal._tcp",
    "_b1-mic._tcp",
    "_microphone._tcp",
}
assigned = RESERVED | {s for group in GROUPS.values() for s in group.services}
GROUPS["registered"] = Group(
    "Registrierter Netzwerkdienst",
    {
        f"_{name}._{proto}": f"{name} ({proto.upper()})"
        for proto, names in (("tcp", registry.TCP), ("udp", registry.UDP))
        for name in names
        if f"_{name}._{proto}" not in assigned
    },
    admin_voice=True,
)
GROUPS["other"] = Group("Weiterer Netzwerkdienst", {}, admin_voice=True)
GROUPS["gateway"] = Group("Router oder Access Point", {}, admin_voice=True)
GROUPS["telephone"] = Group("Telefonie", {}, admin_voice=True)
GROUPS["display"] = Group("Netzwerkdisplay", {})

SERVICES = {
    service + ".local.": (kind, label)
    for kind, group in GROUPS.items()
    for service, label in group.services.items()
}

CREALITY = re.compile(r"_creality(?:[-_][a-z0-9_-]{1,53})?\._(?:tcp|udp)\.local\.")
MODELS = {
    "k2 plus": "Creality K2 Plus",
    "k2 pro": "Creality K2 Pro",
    "k2 se": "Creality K2 SE",
    "k2": "Creality K2",
    "k1 max": "Creality K1 Max",
    "k1c": "Creality K1C",
    "k1 se": "Creality K1 SE",
    "k1": "Creality K1",
}


def creality_model(info):
    # Match only known model tokens. Never copy a LAN name or a device identifier.
    for value in (info.name.removesuffix("." + info.type), info.server.removesuffix(".local.")):
        words = re.sub(r"[^a-z0-9]+", " ", value.lower())
        for token, label in MODELS.items():
            if re.search(r"\b" + token.replace(" ", " ?") + r"\b", words):
                return label
    return "Creality"


EUREKA = "Eureka E20 Evo Plus"


def valetudo_model(info):
    # Only emit labels from the catalogue. A friendly name is never a model.
    props = getattr(info, "properties", {})
    if props.get(b"manufacturer") == b"Eureka" and props.get(b"model") == b"E20 Evo Plus":
        return EUREKA
    return "Valetudo"


def valetudo_web(info):
    # The companion HTTP record uses the same system ID as the dedicated service.
    value = getattr(info, "properties", {}).get(b"id")
    if not isinstance(value, bytes) or not re.fullmatch(rb"[A-Za-z0-9_-]{1,54}", value):
        return False
    name = value.decode().lower()
    return (
        info.server.lower() == f"valetudo-{name}.local."
        and info.name.lower() == f"valetudo {name} web._http._tcp.local."
    )


LABELS = {kind: set(group.services.values()) for kind, group in GROUPS.items()}
LABELS["print3d"].update(MODELS.values())
LABELS["valetudo"].add(EUREKA)
LABELS["other"].add("DNS-SD")
MAX_LABELS = 8


def validate(kind, labels, via="mDNS"):
    allowed = upnp.LABELS if via == "SSDP" else LABELS
    if (
        kind not in allowed
        or not isinstance(labels, list)
        or not labels
        or len(labels) > MAX_LABELS
        or any(not isinstance(label, str) or label not in allowed[kind] for label in labels)
        or sorted(set(labels)) != labels
    ):
        raise ValueError("Unbekanntes Dienstprofil")


def title(kind, labels):
    if kind == "valetudo" and EUREKA in labels:
        return EUREKA
    if kind == "print3d":
        models = set(labels).intersection(MODELS.values())
        if len(models) == 1:
            return next(iter(models))
    if kind == "printer" and labels:
        printing = {"IPP", "IPPS", "LPD", "Direktdruck", "Druckfunktionen", "UPnP-Druck"}
        if not printing.intersection(labels):
            return "Scanner"
        return "Drucker und Scanner" if set(labels) - printing else "Drucker"
    return GROUPS[kind].title
