"""Read-only IPP, Moonraker and Creality reports. No job names or free text."""
import math
import re
import secrets
import struct
import time

import aiohttp

from .protocol import strict_json

IPP_PATHS = {"ipp": "/ipp/print", "ipp-root": "/ipp", "ipp-queue": "/ipp/printer"}
STATES = {3: "Bereit", 4: "Druck läuft", 5: "Angehalten"}
REASONS = {"media-empty": "Papier leer", "media-low": "Papier knapp", "media-needed": "Papier fehlt",
           "media-jam": "Papierstau", "toner-empty": "Toner leer", "toner-low": "Toner knapp",
           "marker-supply-empty": "Verbrauchsmaterial leer", "marker-supply-low": "Vorrat knapp",
           "door-open": "Klappe offen", "cover-open": "Abdeckung offen", "paused": "Pausiert",
           "offline": "Offline", "output-area-full": "Ausgabe voll"}
TAGS = {"printer-state": 0x23, "printer-state-reasons": 0x44, "queued-job-count": 0x21,
        "marker-levels": 0x21, "marker-types": 0x44, "printer-is-accepting-jobs": 0x22}
SUPPLY = {"toner": "Toner", "ink": "Tinte", "ink-cartridge": "Patrone",
          "toner-cartridge": "Toner", "opc": "Bildtrommel", "drum": "Trommel"}


def ipp_request(ip, path, nonce):
    def field(text):
        data = text.encode("ascii")
        return struct.pack(">H", len(data)) + data
    # IPP/1.1 Get-Printer-Attributes. No job operation or caller-supplied path.
    result = struct.pack(">HHIB", 0x101, 0x0B, nonce, 1)
    result += b"\x47"+field("attributes-charset")+field("utf-8")
    result += b"\x48"+field("attributes-natural-language")+field("en")
    result += b"\x45"+field("printer-uri")+field(f"ipp://{ip}:631{path}")
    for i, key in enumerate(TAGS):
        result += b"\x44"+field("requested-attributes" if not i else "")+field(key)
    return result + b"\x03"


def ipp_report(packet, nonce):
    if len(packet) < 10 or len(packet)>65536 or packet[0] not in (1, 2):
        raise ValueError()
    status, seq = struct.unpack_from(">HI", packet, 2)
    if status > 0xff or seq != nonce or packet[8] != 1:
        raise ValueError()
    pos, group, name, values = 9, 1, None, {}

    def field():
        nonlocal pos
        if pos+2>len(packet):
            raise ValueError()
        size = int.from_bytes(packet[pos:pos+2], "big")
        pos += 2
        if pos+size>len(packet):
            raise ValueError()
        pos += size
        return packet[pos-size:pos]

    for _ in range(512):
        if pos>=len(packet):
            raise ValueError()
        tag = packet[pos]
        pos += 1
        if tag == 3:
            if pos != len(packet) or group != 4:
                raise ValueError()
            break
        if tag<16:
            if tag not in (4, 5) or group == 4:
                raise ValueError()
            group, name = tag, None
            continue
        key, value = field(), field()
        if key:
            name = key.decode("ascii")
        if not name:
            raise ValueError()
        if group != 4 or TAGS.get(name) != tag:
            continue
        if tag in (0x21, 0x22, 0x23):
            if len(value) != (1 if tag==0x22 else 4):
                raise ValueError()
            value = int.from_bytes(value, "big", signed=True)
        else:
            value = value.decode("ascii")
        values.setdefault(name, []).append(value)
    else:
        raise ValueError()
    state, = values.get("printer-state", [])
    if state not in STATES:
        raise ValueError()
    lines = [STATES[state]]
    if values.get("printer-is-accepting-jobs") == [0]:
        lines.append("Keine Auftragsannahme")
    for reason in values.get("printer-state-reasons", []):
        key = reason.removesuffix("-warning").removesuffix("-report").removesuffix("-error")
        warning = REASONS.get(key)
        if warning and warning not in lines:
            lines.append(warning)
        elif not warning and reason.endswith("-error") and "Gerätefehler" not in lines:
            lines.append("Gerätefehler")
    if "queued-job-count" in values:
        jobs, = values["queued-job-count"]
        if 0 <= jobs <= 99999:
            lines.append(f"Aufträge {jobs}")
    types = values.get("marker-types", [])
    levels = values.get("marker-levels", [])
    for i, pct in enumerate(levels[:12]):
        if 0 <= pct <= 100:
            label = SUPPLY.get(types[i]) if len(types)==len(levels) else None
            number = f" {i+1}" if len(levels)>1 else ""
            lines.append(f"{label or 'Vorrat'}{number} {pct} %")
    return " · ".join(lines)


def valid(n, low, high):
    return type(n) in (float, int) and low <= n <= high and math.isfinite(n)


def filament(state, pct, nozzle, bed, layer=None, total=None, remaining=None, used=None):
    if not state:
        raise ValueError()
    parts = [state]
    if state != "Bereit":
        if valid(pct,0,100):
            parts.append(f"{pct:g} %")
        if type(layer)==int and type(total)==int and 0<layer<=total<=100000:
            parts.append(f"Schicht {layer}/{total}")
        if valid(remaining,1,7*86400) and state not in ("Fertig", "Fehler"):
            hours, minutes = divmod(math.ceil(remaining/60), 60)
            duration = f"{hours} h {minutes:02} min" if hours else f"{minutes} min"
            parts.append("noch ca. "+duration)
        if valid(used,1,10000000):
            parts.append(f"Filament {used/1000:.2f} m")
    for label, temp, high in (("Düse",nozzle,500),("Bett",bed,200)):
        if valid(temp,-30,high):
            parts.append(f"{label} {temp:.1f} °C")
    return re.sub(r"(?<=\d)\.(?=\d)", ",", " · ".join(parts))


def moonraker(data):
    s = data["result"]["status"]
    stats = s["print_stats"]
    state = {"standby":"Bereit", "printing":"Druck läuft", "paused":"Pausiert",
             "complete":"Fertig", "error":"Fehler", "cancelled":"Abgebrochen"}.get(stats["state"])
    pct = s.get("virtual_sdcard",{}).get("progress")
    info = stats.get("info") or {}
    return filament(state, round(100*pct,1) if valid(pct,0,1) else None,
                    s.get("extruder",{}).get("temperature"), s.get("heater_bed",{}).get("temperature"),
                    info.get("current_layer"), info.get("total_layer"), used=stats.get("filament_used"))


CREALITY = ("state", "printProgress", "layer", "TotalLayer", "printLeftTime",
            "nozzleTemp", "bedTemp0", "bedTemp", "boxTemp", "usedMaterialLength", "err")


def temperature(value):
    # K2 firmware also reports decimal temperatures as strings.
    if isinstance(value,str) and re.fullmatch(r"-?\d{1,3}(?:\.\d{1,8})?",value):
        return float(value)
    return value


def creality(data):
    state = data.get("state")
    if type(state)!=int or not 0<=state<=255:
        raise ValueError()
    label = {0:"Bereit", 1:"Druck läuft", 2:"Fertig", 9:"Vorbereitung"}.get(state, "Status unbekannt")
    text = filament(label, data.get("printProgress"), temperature(data.get("nozzleTemp")),
                    temperature(data.get("bedTemp0", data.get("bedTemp"))), data.get("layer"),
                    data.get("TotalLayer"), data.get("printLeftTime"), data.get("usedMaterialLength"))
    chamber = temperature(data.get("boxTemp"))
    if valid(chamber,-30,150):
        text += f" · Bauraum {chamber:.1f} °C".replace(".",",")
    error = data.get("err")
    key = error.get("key") if isinstance(error,dict) else None
    if type(key)==int and 0<key<100000 and key!=30000:
        text += " · Speicher knapp (508)" if key==508 else f" · Gerätehinweis {key}"
    return text


async def read_creality(http, ip):
    values = {}
    async with http.ws_connect("ws://"+ip+":9999/", max_msg_size=65536, compress=0,
                               timeout=aiohttp.ClientWSTimeout(ws_close=0.25)) as ws:
        await ws.send_json({"method":"get", "params":dict.fromkeys(CREALITY,1)})
        deadline = time.monotonic()+2
        for _ in range(18):
            try:
                msg = await ws.receive(timeout=max(0.01, deadline-time.monotonic()))
            except TimeoutError:
                break
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            fields = strict_json(msg.data)
            if not isinstance(fields,dict):
                raise ValueError()
            values.update({k:fields[k] for k in CREALITY if k in fields})
            if ("state" in values and "nozzleTemp" in values and
                    (values["state"]==0 or "printProgress" in values)):
                break
            if time.monotonic()>=deadline:
                break
    return creality(values)


async def limited(response, mime):
    if (response.status!=200 or response.content_type!=mime
            or response.headers.get("Content-Encoding","identity")!="identity"):
        raise ValueError()
    buf = bytearray()
    async for part in response.content.iter_chunked(4096):
        buf.extend(part)
        if len(buf)>65536:
            raise ValueError()
    return bytes(buf)


async def read(http, ip, driver):
    if driver == "creality":
        return await read_creality(http, ip)
    if driver == "moonraker":
        query = "/printer/objects/query?print_stats=state,info,filament_used&virtual_sdcard=progress"
        async with http.get("http://"+ip+":7125"+query+"&extruder=temperature&heater_bed=temperature",
                            allow_redirects=False) as res:
            return moonraker(strict_json(await limited(res, "application/json")))
    path = IPP_PATHS[driver]
    nonce = secrets.randbelow(2**31-1)+1
    async with http.post("http://"+ip+":631"+path, headers={"Content-Type":"application/ipp"},
                         data=ipp_request(ip,path,nonce), allow_redirects=False) as res:
        return ipp_report(await limited(res,"application/ipp"), nonce)
