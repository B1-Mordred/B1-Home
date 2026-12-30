"""UPnP device types and vendor announcements. Never follow LOCATION or fetch descriptions."""

# Public device URNs from OCF and Home Assistant. Keys are compared case-insensitively.
PROFILES = {
    "urn:samsung.com:device:remotecontrolreceiver:1": ("tv", "Samsung TV"),
    "urn:samsung.com:service:maintvagent2:1": ("tv", "Samsung TV"),
    "urn:lge-com:service:webos-second-screen:1": ("tv", "LG webOS"),
    "urn:roku-com:device:player:1-0": ("tv", "Roku"),
    "urn:schemas-denon-com:device:act-denon:1": ("speakers", "Denon"),
    "urn:schemas-denon-com:device:aiosdevice:1": ("speakers", "HEOS"),
    "urn:schemas-upnp-org:device:zoneplayer:1": ("speakers", "Sonos"),
    "urn:schemas-upnp-org:device:fritzbox:1": ("gateway", "FRITZ!Box"),
    "urn:myharmony-com:device:harmony:1": ("bridge", "Harmony"),
    "urn:udi-com:device:x_insteon_lighting_device:1": ("lighting", "Insteon"),
    "urn:hyperion-project.org:device:basic:1": ("lighting", "Hyperion"),
    "urn:schemas-sony-com:service:scalarwebapi:1": ("network_video", "Sony Scalar"),
    "urn:schemas-upnp-org:device:lametric:1": ("display", "LaMetric"),
    "urn:schemas-frontier-silicon-com:undok:fsapi:1": ("speakers", "UNDOK"),
    "urn:schemas-frontier-silicon-com:invalid:fsapi:1": ("speakers", "Frontier Silicon"),
    **{f"urn:av-openhome-org:service:product:{v}": ("speakers", "OpenHome") for v in range(1, 5)},
}

# Keep MediaRenderer:1 on the existing, separately validated setup path.
for device, versions, kind, label in (
    ("MediaServer", (1, 2, 3, 4), "media_library", "UPnP-Medienserver"),
    ("MediaRenderer", (2, 3), "tv", "UPnP-Medienempfänger"),
    ("InternetGatewayDevice", (1, 2), "gateway", "Internet-Gateway"),
    ("WLANAccessPointDevice", (1,), "gateway", "WLAN-Zugangspunkt"),
    ("Printer", (1,), "printer", "UPnP-Druck"),
    ("PrinterEnhanced", (1,), "printer", "UPnP-Druck"),
    ("Scanner", (1,), "printer", "UPnP-Scan"),
    ("DigitalSecurityCamera", (1,), "network_video", "UPnP-Kamera"),
    ("BinaryLight", (1,), "lighting", "Leuchte"),
    ("DimmableLight", (1,), "lighting", "Dimmbare Leuchte"),
    ("HVAC_System", (1,), "climate", "Klimasystem"),
    ("HVAC_ZoneThermostat", (1,), "climate", "Thermostat"),
    ("SolarProtectionBlind", (1,), "bridge", "Sonnenschutz"),
    ("TelephonyServer", (1, 2), "telephone", "Telefonie"),
    ("TelephonyClient", (1, 2), "telephone", "Telefon"),
    ("Basic", (1,), "other", "UPnP"),
    ("ManageableDevice", (1, 2), "other", "UPnP"),
):
    for version in versions:
        PROFILES[f"urn:schemas-upnp-org:device:{device.lower()}:{version}"] = (kind, label)

LABELS = {"valetudo": {"Valetudo"}}
for kind, label in PROFILES.values():
    LABELS.setdefault(kind, set()).add(label)
