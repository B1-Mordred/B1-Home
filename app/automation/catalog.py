"""Join project-specific capabilities. A room match never confers authority."""

import re
import time

from ..adapters import protocol as sensor
from ..discovery import lan
from ..nodes import catalog as c
from ..nodes import telemetry as mqtt

BINARY = {"motion", "playing", "presence", "contact", "opened", "water", "button", "reachable"}
CHANNEL_METRICS = {"watts": "power", "amps": "current", "volts": "voltage", "wh": "energy"}
METRICS = {
    **sensor.OUTPUTS,
    "eco2": ("ppm", 0, 50000, "CO₂-Äquivalent"),
    "tvoc": ("ppb", 0, 65000, "Flüchtige organische Stoffe"),
    "pm1": ("µg/m³", 0, 3000, "Feinstaub PM1"),
    "pm10": ("µg/m³", 0, 3000, "Feinstaub PM10"),
    "voltage": ("V", 0, 500, "Spannung"),
    "amps": ("A", 0, 1000, "Stromstärke"),
    "motion": ("", 0, 1, "Bewegung"),
    "playing": ("", 0, 1, "Wiedergabe"),
    "presence": ("", 0, 1, "Anwesenheit"),
    "power": ("W", 0, 100000, "Leistung"),
    "current": ("A", -1000, 1000, "Strom"),
    "contact": ("", 0, 1, "Eingang aktiv"),
    "position": ("%", 0, 100, "Öffnung"),
    "battery": ("%", 0, 100, "Batterie"),
    "reachable": ("", 0, 1, "Erreichbar"),
    "opened": ("", 0, 1, "Kontakt offen"),
    "water": ("", 0, 1, "Wasser erkannt"),
    "button": ("", 0, 1, "Tastendruck"),
    "energy": ("kWh", 0, 999999, "Zählerstand"),
    "setpoint": ("°C", 4, 35, "Solltemperatur"),
    "link": ("lqi", 0, 255, "Funkqualität"),
    "brightness": ("%", 0, 100, "Helligkeitsstufe"),
}


def inferred(label, rooms):
    def tokens(x):
        return " " + " ".join(re.findall(r"[^\W_]+", x.casefold())) + " "

    matches = [
        name for name in rooms if tokens(name).strip() and tokens(name) in tokens(label)
    ]
    return matches[0] if len(matches) == 1 else ""


def room_match(room, name, rooms):
    if not room:
        return inferred(name, rooms)
    matches = [r for r in rooms if r.casefold() == room.casefold()]
    return matches[0] if len(matches) == 1 else room


def parse_bus(payload):
    if not isinstance(payload, dict) or len(payload) > 32:
        raise ValueError()
    result = {}
    for name, row in payload.items():
        mqtt.alias(name)
        c.fields(row, ("identity", "fields"))
        keys = row["fields"]
        if (
            not isinstance(keys, dict)
            or not keys
            or not keys.keys() <= mqtt.SIGNALS.keys()
        ):
            raise ValueError()
        samples = {}
        for channel, item in keys.items():
            if item is not None:
                c.fields(item, ("age", "value"))
                age = item["age"]
                if type(age) not in (int, float) or not 0 <= age <= mqtt.FRESH:
                    raise ValueError()
                samples[channel] = (
                    time.monotonic() - age,
                    mqtt.reading(channel, item["value"]),
                )
        result[name] = (c.token(row["identity"], 64), sorted(keys), samples)
    return result


def inventory(h, p, *, manual=False, session=None):
    d = h.d
    now = time.monotonic()
    stage = h.manual_level(p, session) if manual else h.level(p)
    if not manual:
        from .. import manual as controls
        session = controls.session(d, p)
    admin = d.device_admin(p, session) if session else None
    if not stage:
        return {}, {}
    rooms = d.nodes.rooms(p)
    devices = {}
    directory = d.discovery.state(p, setup=session if admin else None)["devices"]
    areas = list(rooms)
    for record in directory:
        label = record["room"]
        if label and not any(label.casefold() == r.casefold() for r in areas):
            areas.append(label)
    links = h.items(p, "link")

    def add(
        key,
        kind,
        title,
        where,
        via,
        level,
        online,
        description,
        fields=(),
        values=None,
        binding=None,
        **extra,
    ):
        if not level:
            return
        room = room_match(where, title, areas)
        if not where and links.get(key) in rooms:
            room = links[key]
        devices[key] = dict(
            id=key,
            kind=kind,
            name=title,
            room=room,
            via=via,
            level=min(level, stage),
            online=online,
            detail=description,
            fields=list(fields),
            values=values if values and min(level, stage) >= 3 else {},
            linkable=not where and kind in ("wled", "mqtt"),
            inferred=bool(room and not where and key not in links),
            proof=c.digest([key, room, binding]),
            **extra,
        )

    for r in ([] if manual else directory):
        if r["kind"] not in ("esp", "wled") or not r["managed"]:
            add(
                r["id"],
                r["kind"],
                r["name"] or r["title"],
                r["room"],
                r["via"],
                stage,
                r["online"],
                r["features"] or r["rule"],
            )
    for r in d.wled.rows(p):
        key = lan.key("wled", r["board"]["mac"])
        cap = d.rights.level(p, "wled", r, admin=admin) if manual else d.wled.level(p, r, session=session)
        seen = d.wled.discovery.seen.get(r["board"]["mac"])
        status = (
            bool(seen.get("available") and seen["board"] == r["board"])
            if seen
            else None
        )
        check = h.checks.get((p, key))
        detail = (
            "RGBW" if r["board"]["white"] else "RGB"
        ) + f" · {r['board']['pixels']} Pixel"
        if check and 0 <= now - check[0] < 90:
            status = check[1]
            detail += " · " + check[2]
        add(
            key,
            "wled",
            r["name"],
            r.get("room", ""),
            "WLED",
            cap,
            status,
            detail,
            binding=[r["name"], r["board"], r["maximum"], r["cap"], r["device"]]
                    + ([r["incarnation"]] if "incarnation" in r else []),
            maximum=r["maximum"],
            white=r["board"]["white"],
            rgb=r["board"]["rgb"],
            scenes=sorted(r["scenes"]),
            auto=d.wled.level(p, r, True),
            hold=max(0, int(h.holds.get((p, key), 0) - now)),
            timer=r["device"] in d.wled.jobs,
        )
    if manual:
        return rooms, devices
    if d.nodes.available(p):
        for r in d.nodes.devices(p):
            level = d.nodes.level(p, r)
            frame = d.nodes.live.get(r["device"])
            ok = bool(
                frame
                and 0 <= now - frame["stamp"] <= c.FRESH
                and not frame["faults"]
                and r["state"] == "Bereit"
            )
            fields = c.measures(r["spec"])
            values = {k: frame["sample"]["values"][k] for k in fields} if ok else {}
            if "motion" in values:
                values["motion"] = bool(values["motion"])
            add(
                lan.key("esp", r["device"][4:]),
                "esp",
                r["name"],
                r["room"],
                "MQTT",
                level,
                ok,
                r["state"] if ok else "Sensorprüfung oder aktuelle Meldung fehlt",
                fields,
                values,
                [r["binding"], r["active"], r["generation"]],
            )
        if stage >= 3 and d.nodes.level(p) >= 3:
            for name, room in rooms.items():
                occupancy = d.nodes.occupancy(p, room)
                motion = [
                    (r["id"], r["proof"])
                    for r in devices.values()
                    if r["kind"] == "esp"
                    and r["room"] == name
                    and "motion" in r["fields"]
                    and r["level"] >= 3
                ]
                if not motion and not room["camera"] and not room["voice"]:
                    continue
                present = occupancy["value"]
                add(
                    lan.key("presence", name),
                    "presence",
                    "Anwesenheit",
                    name,
                    "Raumsignale",
                    d.nodes.level(p),
                    present is not None,
                    occupancy["reason"],
                    ["presence"],
                    {} if present is None else {"presence": present},
                    [room, sorted(motion)],
                )
        stamp, bus = h.mqtt.get(p, (0, {}))
        for name, (identity, fields, readings) in bus.items():
            values = {
                k: v
                for k, (t, v) in readings.items()
                if 0 <= now - t <= mqtt.FRESH and 0 <= now - stamp <= 18
            }
            add(
                lan.key("mqtt", [name, identity]),
                "mqtt",
                name,
                "",
                "MQTT",
                d.nodes.level(p),
                values.get("reachable",bool(values)),
                "Gerät offline" if values.get("reachable") is False else "Sensorprofil"
                if len(values) == len(fields)
                else "Messung fehlt oder ist veraltet",
                fields,
                values,
                [identity, fields],
            )
    for driver in (d.shelly, d.tuya):
        if manual or stage < 3 or not driver.available(p):
            continue
        monitored = h.items(p, driver.rule_kind)
        for r in driver.rows(p):
            # A manual read is not consent to use a value for other automations.
            dev = r["device"]
            rule = monitored.get(dev)
            if not rule or rule["mode"] != "monitor":
                continue
            try:
                access = driver.check_rule(p, dev, rule)
            except ValueError:
                continue
            if not driver.unlocked(p, r):
                continue
            value = driver.sample(p, r)
            if not value or value["fault"]:
                continue
            fields = {}
            for raw, reading in value.items():
                name = CHANNEL_METRICS.get(raw, raw)
                if name in METRICS:
                    fields[name] = reading / 1000 if raw == "wh" else reading
            if fields:
                add(dev, driver.kind, r["name"], r["room"], driver.title, 3, True,
                    "Überwachung aktiv", sorted(fields), fields, [r["incarnation"], access.serial, rule["ref"]],
                    measurementChannel=True)
    for r in d.adapters.state(p, setup=session)["devices"]:
        if not r["saved"]:
            continue
        key = r["id"]
        lease = d.adapters.leases.get((p, key))
        note = d.adapters.notes.get((p, key))
        if not lease or not r["active"]:
            add(
                key,
                "http",
                r["name"],
                r["room"],
                "HTTP",
                d.adapters.level(p),
                None,
                r["status"] + " · Messung inaktiv",
            )
            continue
        version = lease["version"]
        fields = [m["output"] for m in version["plan"]["mapping"]]
        values = (
            note["values"]
            if (
                note
                and note["binding"] == lease["target"]
                and note["rev"] == version["rev"]
                and 0 <= now - note["at"] <= 90
                and r["values"]
            )
            else {}
        )
        add(
            key,
            "http",
            r["name"],
            r["room"],
            "HTTP",
            d.adapters.level(p),
            bool(values),
            "Dauerbetrieb" if r["permanent"] else "Sitzungsmessung",
            fields,
            values,
            [lease["target"], version["digest"]],
        )
    return rooms, devices
