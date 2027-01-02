"""Closed component catalogue shared by the desk, firmware studio and local gateway."""

import hashlib
import json
import math
import re
import ipaddress

BOARDS = {
    "esp32dev": dict(
        chip="esp32",
        name="ESP32 DevKit · klassisch",
        pins=dict(tx=25, rx=27, sda=21, scl=22, motion=27, guard=32, led=25, fan=26, signal=33),
    ),
    "nodemcuv2": dict(
        chip="esp8266",
        name="NodeMCU v2 · ESP8266",
        pins=dict(sda=4, scl=5, motion=16, guard=14, led=12, fan=13, signal=13),
    ),
}
XIAO = "seeed_xiao_esp32c3"
HARDWARE = {
    **BOARDS,
    XIAO: dict(chip="esp32", name="XIAO IR Mate · ESP32-C3 (Board prüfen)", pins=dict(tx=3, rx=4)),
}
PARTS = {
    "ir": "IR-Hub · Sender und Lernempfänger (einzeln wählen)",
    "bme": "BME280 · Temperatur, Feuchte, Druck",
    "lux": "BH1750 · Helligkeit",
    "power": "INA219 · Strom und Leistung",
    "motion": "Bewegungsmelder · digital",
    "led": "LED-Treiber · PWM",
    "fan": "Kleinlüfter · PWM",
    "signal": "Anzeige · digital",
}
MEASURES = {
    "temperature": (-40, 85, "°C"),
    "humidity": (0, 100, "%"),
    "pressure": (300, 1100, "hPa"),
    "lux": (0, 150000, "lx"),
    "power": (0, 100, "W"),
    "current": (0, 3.2, "A"),
    "motion": (0, 1, ""),
}
READS = {
    "bme": ["temperature", "humidity", "pressure"],
    "lux": ["lux"],
    "power": ["power", "current"],
    "motion": ["motion"],
}
OUTPUTS = ("led", "fan", "signal")
OPT = {"bme": [118, 119], "lux": [35, 92], "power": [64, 65]}
FRESH = 14


def dump(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(v):
    return hashlib.sha256(v if isinstance(v, bytes) else dump(v).encode()).hexdigest()


def fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) - set(keys):
        raise ValueError("Unbekanntes Feld")
    return obj


def integer(x, low=0, high=100):
    if type(x) != int or not low <= x <= high:
        raise ValueError("Bereich prüfen")
    return x


def flag(x):
    if type(x) != bool:
        raise ValueError()
    return x


def label(x):
    if (
        not isinstance(x, str)
        or not re.fullmatch(r"[\wÄÖÜäöüß][\wÄÖÜäöüß .()-]{0,43}", x)
        or x.strip() != x
    ):
        raise ValueError("Bezeichnung prüfen")
    return x


# Plain, user-entered display labels. Network announcements require a closed
# model list instead. Never use these strings as keys or as authorization.
_UNSAFE_LABEL = re.compile(
    r"\w\.\w|(?:\d{1,3}\s*\.\s*){3}\d{1,3}|(?:[0-9a-f]{2}[-. ]){5}[0-9a-f]{2}|"
    r"[0-9a-f]{12,}|\d{7,}|\b(?:sk-|ghp_|github_pat_|AKIA[0-9A-Z]{16})|"
    r"\b(?:pass(?:word|wort)?|kennwort|zugangsdaten|login|benutzername|secret|token|"
    r"pin|bearer|auth|api[ _-]?key|schlüssel|wlan[ _-]?key|ssh|https?|rtsp)(?:\b|[_\d])",
    re.IGNORECASE,
)


def device_text(value, size=120):
    """Return no text for unsuitable old labels, keeping stored data intact."""
    if (isinstance(value, str) and 0 < len(value) <= size and value == value.strip()
            and re.fullmatch(r"[\w][\w .,+&()'’·-]*", value)
            and not _UNSAFE_LABEL.search(value)):
        return value
    return ""


def checked_text(value, size=120):
    if value != device_text(value, size):
        raise ValueError("Bitte eine Bezeichnung ohne Adresse oder Zugangsdaten eintragen.")
    return value


def device_titles(rows):
    """Disambiguate identical visible choices, without changing their values."""
    groups = {}
    for row in rows:
        title = row["name"] or row["title"]
        row["display"] = title
        groups.setdefault((title.casefold(), row.get("room", "").casefold()), []).append(row)
    for group in groups.values():
        if len(group) > 1:
            for number, row in enumerate(sorted(group, key=lambda x: x.get("ref") or x["id"]), 1):
                row["display"] += f" · Nr. {number}"


def ident(x):
    if not isinstance(x, str) or not re.fullmatch(r"esp-[0-9a-f]{12}", x):
        raise ValueError("Geräte-ID")
    return x


def token(x, n=32):
    if not isinstance(x, str) or not re.fullmatch("[a-f0-9]{" + str(n) + "}", x):
        raise ValueError("Kennung")
    return x


def address(x):
    ip = ipaddress.IPv4Address(x)
    if not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Lokale Adresse erforderlich")
    return str(ip)


def outputs(spec):
    return [k for k in OUTPUTS if k in spec["parts"]]


def measures(spec):
    return [key for part in spec["parts"] for key in READS.get(part, ())]


GATEWAYS = {"wifi": "WLAN", "w5500": "Ethernet · W5500"}
ZNP_PORT = 6638


def profile(a):
    fields(a, ("board", "parts", "addresses", "maximum", "amps", "thermal", "gateway"))
    board = a["board"]
    pins = HARDWARE[board]["pins"]
    parts = a["parts"]
    if (
        not isinstance(parts, list)
        or not parts
        or len(set(parts)) != len(parts)
        or not set(parts) <= set(PARTS)
    ):
        raise ValueError("Komponenten")
    if ("ir" in parts or board == XIAO) and (parts != ["ir"] or "tx" not in pins):
        raise ValueError("IR benötigt ein eigenes ESP32-Profil")
    addr = fields(a.get("addresses", {}), set(OPT) & set(parts))
    result = dict(
        board=board,
        parts=sorted(parts),
        addresses={},
        maximum=integer(a.get("maximum", 70), 1, 100),
        amps=integer(a.get("amps", 1000), 50, 3000),
        thermal=integer(a.get("thermal", 45), 20, 60),
    )
    if "gateway" in a:
        if (board != "esp32dev" or parts != ["ir"] or not isinstance(a["gateway"], str)
                or a["gateway"] not in GATEWAYS):
            raise ValueError("Gateway benötigt das IR-Profil auf einem klassischen ESP32")
        result["gateway"] = a["gateway"]
    for k in set(parts) & set(OPT):
        num = addr.get(k, OPT[k][0])
        if type(num) != int or num not in OPT[k]:
            raise ValueError("Adresse prüfen")
        result["addresses"][k] = num
    occupied = [pins[k] for k in outputs(result)]
    if len(occupied) != len(set(occupied)):
        raise ValueError("Doppelte Pinbelegung")
    return result


def wiring(s):
    board = HARDWARE[s["board"]]
    pins = board["pins"]
    rows = [board["name"] + " · GPIO-Nummern · Logik 3,3 V"]
    for part in s["parts"]:
        if part == "ir":
            port = f"TX GPIO {pins['tx']} · RX GPIO {pins['rx']} · 38 kHz Standard"
            rows.append("Nur optisch. Eigenbau mit MOSFET-Treiber und 3,3-V-Empfänger." if s["board"] != XIAO
                        else "Nur XIAO IR Mate mit D1 als Sender und D2 als Empfänger. Chiptyp allein genügt nicht.")
        elif part in OPT:
            port = f"SDA {pins['sda']} / SCL {pins['scl']} · 0x{s['addresses'][part]:02X}"
        else:
            port = f"GPIO {pins[part]}"
        rows.append(PARTS[part] + " → " + port)
    if "gateway" in s:
        rows += [
            "JARVIS-Gateway · ESP32-WROOM ohne PSRAM · " + GATEWAYS[s["gateway"]],
            "CC2652P7 mit Z-Stack-Koordinator · TXD → GPIO 16 (RX2) · RXD ← GPIO 17 (TX2) · GND verbinden",
            f"115200 8N1 · TCP {ZNP_PORT} nur für B1 · unverschlüsselt, eigenes vertrauenswürdiges Netz verwenden",
        ]
        if s["gateway"] == "w5500":
            rows.append("W5500 · SCK 18 · MISO 19 · MOSI 23 · CS 21 · INT 22 · RST 26 · kein WLAN")
    if outputs(s):
        rows += [
            f"Freigabekontakt an GPIO {pins['guard']} · geschlossen gegen GND. Offen bedeutet Stopp.",
            "Nur geprüfte, separat geschützte Kleinspannungs-Treiber mit Pulldown und unabhängigem Lastabschalter.",
            f"PWM höchstens {s['maximum']} % · Befehle verfallen nach 15 s · Startzustand AUS",
        ]
        if "power" in s["parts"]:
            rows.append(f"Stromgrenze {s['amps']} mA")
        if "bme" in s["parts"]:
            rows.append(f"Temperaturgrenze {s['thermal']} °C")
    return "\n".join(rows)


def levels(s, values):
    if not isinstance(values, dict) or set(values) != set(outputs(s)):
        raise ValueError()
    out = {k: integer(v, 0, s["maximum"] if k != "signal" else 100) for k, v in values.items()}
    if out.get("signal", 0) not in (0, 100):
        raise ValueError()
    return out


def zero(s):
    return dict.fromkeys(outputs(s), 0)


def sample(s, raw):
    fields(raw, ("version", "n", "ack", "values", "levels", "guard") + (("znp",) if "gateway" in s else ()))
    extra = {}
    if "gateway" in s:
        status = fields(raw["znp"], ("mode", "rx", "tx", "errors"))
        extra["znp"] = {k: integer(status[k], 0, 3 if k == "mode" else 0xffffffff)
                        for k in ("mode", "rx", "tx", "errors")}
    values = raw["values"]
    if not isinstance(values, dict) or set(values) != set(measures(s)):
        raise ValueError()
    for k, v in values.items():
        low, high, _ = MEASURES[k]
        if v is not None and (
            type(v) not in (float, int)
            or not low <= v <= high
            or not math.isfinite(v)
            or k == "motion"
            and v not in (0, 1)
        ):
            raise ValueError("Sensorwert")
    return dict(
        version=token(raw["version"]),
        n=integer(raw["n"], 1, 4294967295),
        ack=integer(raw["ack"], 0, 4294967295),
        values=values,
        levels=levels(s, raw["levels"]),
        guard=flag(raw["guard"]),
        **extra,
    )


def faults(s, r):
    problems = []
    if not r["guard"]:
        problems.append("Freigabekontakt offen oder Schutzgrenze erreicht")
    for k, v in r["values"].items():
        if v is None:
            problems.append("Messwert fehlt · " + k)
        elif k == "temperature" and v >= s["thermal"]:
            problems.append("Temperaturgrenze erreicht")
        elif k == "current" and v * 1000 >= s["amps"]:
            problems.append("Stromgrenze erreicht")
    return problems
