"""Closed appearance hints. These do not identify a device or authorize control."""

import re

OPTIONS = {
    "camera": {"ptz": "ONVIF · PTZ", "dualptz": "ONVIF · Dualkamera mit PTZ und Gegensprechen"},
    "shelly": {"plugm": "Shelly Plug M Gen3"},
    "media": {"ks7090": "Samsung UE49KS7090", "avr": "AV-Receiver · Denon / Marantz"},
    "audio": {"avr": "AV-Receiver · Denon / Marantz"},
    "tv": {"ks7090": "Samsung UE49KS7090"},
    "printer": {"m140w": "HP LaserJet MFP M140w"},
    "print3d": {"k2": "Creality K2"},
    "storage": {"stellarmate": "StellarMate"},
    "vnc": {"stellarmate": "StellarMate"},
    "terminal": {"b1": "B1-Terminal"},
    "jarvis": {"b1": "B1-Terminal"},
}
PATTERNS = {
    "plugm": re.compile(r"\bshelly\s*plug\s*m\s*(?:g|gen)3\b"),
    "m140w": re.compile(r"\bm140w\b"),
    "ks7090": re.compile(r"\b(?:ue49)?ks7090[a-z]{0,4}\b"),
    "stellarmate": re.compile(r"\bstellar\s*mate(?:\d+)?\b"),
    "k2": re.compile(r"\bcreality\s*k2\b(?!\s*(?:plus|pro|se)\b)"),
}


def match(kind, *values):
    if kind in {"media", "audio"}:
        from ..adapters.receiver import eligible
        if any(eligible(str(v or "")) for v in values):
            return "avr"
    if kind in {"jarvis", "terminal"}:
        return "b1"
    for model in OPTIONS.get(kind, {}):
        if model in PATTERNS and any(
            PATTERNS[model].search(re.sub(r"[^a-z0-9]+", " ", str(v or "")[:255].lower()))
            for v in values
        ):
            return model
    return ""


def announced(kind, info):
    if kind not in {"shelly", "printer", "storage", "vnc", "media", "tv"}:
        return ""
    fields = [info.name, info.server]
    for key in (b"ty", b"product", b"model", b"md", b"usb_MDL", b"usb_mdl"):
        value = info.properties.get(key)
        if isinstance(value, bytes):
            fields.append(value[:255].decode("utf-8", "ignore"))
    return match(kind, *fields)
