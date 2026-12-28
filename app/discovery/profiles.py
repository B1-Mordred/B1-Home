"""Closed DNS-SD catalogue for inventory only. No endpoint or discovery text is exported."""

from dataclasses import dataclass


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
            "_uscan._tcp": "eSCL",
            "_uscans._tcp": "eSCL über TLS",
            "_scanner._tcp": "Scanner",
            "_sane-port._tcp": "SANE",
        },
    ),
    "print3d": Group(
        "3D-Druckdienst", {"_octoprint._tcp": "OctoPrint", "_moonraker._tcp": "Moonraker"}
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

SERVICES = {
    service + ".local.": (kind, label)
    for kind, group in GROUPS.items()
    for service, label in group.services.items()
}


def validate(kind, labels):
    if (
        kind not in GROUPS
        or not isinstance(labels, list)
        or not labels
        or len(labels) > len(GROUPS[kind].services)
        or any(label not in GROUPS[kind].services.values() for label in labels)
        or sorted(set(labels)) != labels
    ):
        raise ValueError("Unbekanntes Dienstprofil")


def title(kind, labels):
    if kind == "printer" and labels:
        printing = {"IPP", "IPPS", "LPD", "Direktdruck"}
        if not printing.intersection(labels):
            return "Scanner"
        return "Drucker und Scanner" if set(labels) - printing else "Drucker"
    return GROUPS[kind].title
