"""One-way, per-device Zigbee2MQTT companion. Runs beside the source broker.

The source is read-only. Only validated numeric or binary observations are
translated to an enrolled publisher's B1 telemetry topics, never commands.
"""
import argparse
import getpass
import json
import re
import ssl
import time
from pathlib import Path

from . import catalog as c, telemetry as t


# Zigbee2MQTT property → local channel. Exclude writable-only attributes.
FIELDS = {"occupancy": "motion", "contact": "opened", "water_leak": "water",
          "illuminance": "lux", "illuminance_lux": "lux", "temperature": "temperature",
          "local_temperature": "temperature", "humidity": "humidity", "co2": "co2",
          "pm1":"pm1", "pm25":"pm25", "pm10":"pm10", "pressure":"pressure",
          "voc":"tvoc", "voc_ppb":"tvoc", "eco2":"eco2",
          "battery": "battery", "linkquality": "link", "power": "power", "energy": "energy",
          "position": "position", "occupied_heating_setpoint": "setpoint",
          "current_heating_setpoint": "setpoint", "action": "button"}
BUTTONS = {"single", "double", "hold", "press", "toggle", "on", "off", "release"}
ERRORS = (ValueError, KeyError, TypeError, RecursionError, OverflowError, AttributeError)


def decode(raw, limit):
    def unique(pairs):
        row = dict(pairs)
        if len(row) != len(pairs):
            raise ValueError()
        return row
    if not raw or len(raw)>limit:
        raise ValueError()
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def features(definition):
    def walk(items, depth=0):
        if not isinstance(items, list) or len(items)>128 or depth>3:
            raise ValueError()
        for item in items:
            if "features" in item and item.get("type") in ("climate","cover","light","switch"):
                yield from walk(item["features"], depth+1)
            key = item.get("property")
            if key not in FIELDS or not c.integer(item.get("access",0),0,7) & 1:
                continue
            field = FIELDS[key]
            unit = t.SIGNALS[field][1]
            if field == "button":
                if item.get("type") == "enum":
                    yield key, field
            elif not unit:
                if item.get("type") == "binary" and item.get("value_on") is True and item.get("value_off") is False:
                    yield key, field
            elif item.get("type") == "numeric":
                reported = item.get("unit")
                if reported==unit or unit=="µg/m³" and reported in ("μg/m³","µg/m3","μg/m3","ug/m3"):
                    yield key, field
    result = {}
    for prop, field in walk(definition["exposes"]):
        if field not in result.values():
            result[prop] = field
    return result


def inventory(raw):
    rows = decode(raw, 1024*1024)
    if not isinstance(rows, list) or len(rows)>512:
        raise ValueError()
    devices, names = {}, set()
    for row in rows:
        if row.get("type") not in ("Router","EndDevice") or row.get("disabled") or not row.get("supported"):
            continue
        ieee, name = row["ieee_address"], row["friendly_name"]
        if not re.fullmatch("0x[0-9a-f]{16}", ieee) or not re.fullmatch(r"[\w .()-]{1,80}", name):
            continue
        if name in {"bridge","set","get"} or name in names or ieee in devices:
            raise ValueError()
        names.add(name)
        devices[ieee] = (name, features(row["definition"]))
    return devices


def encode(channel, raw):
    if channel == "button":
        if raw not in BUTTONS:
            raise ValueError()
        return "OFF" if raw=="release" else "ON"
    value = t.reading(channel, raw)
    if channel == "opened":
        value = not value  # contact=true is closed in Zigbee2MQTT.
    if type(value) is bool:
        return "ON" if value else "OFF"
    text = f"{value:.5f}".rstrip("0").rstrip(".")
    t.value(channel,text)
    return text


def b1(alias, channel, value=None, *, remove=False):
    t.alias(alias)
    device, unit, _, _ = t.SIGNALS[channel]
    topic = f"b1/sensors/{alias}/{channel}/state"
    if value is not None:
        t.value(channel, value)
        return topic, value
    family = "sensor" if unit else "binary_sensor"
    config = dict(state_topic=topic, device_class=device, unit_of_measurement=unit)
    return f"homeassistant/{family}/{alias}/{channel}/config", "" if remove else json.dumps(config)


class Feed:
    def __init__(self, base, ieee, alias):
        if not re.fullmatch("[a-zA-Z0-9_-]{1,48}",base) or not re.fullmatch("0x[0-9a-f]{16}",ieee):
            raise ValueError()
        self.base, self.ieee, self.alias = base, ieee, t.alias(alias)
        self.directory = base+"/bridge/devices"
        self.topic = ""
        self.fields = {}
        self.live = False
        self.button_end = None

    def clear(self):
        messages = [b1(self.alias, ch, remove=True) for ch in self.fields.values()]
        if self.fields:
            messages.append(b1(self.alias, "reachable", remove=True))
        self.topic, self.fields, self.live, self.button_end = "", {}, False, None
        return messages

    def setup(self):
        self.live = True
        return [b1(self.alias, ch) for ch in (*self.fields.values(), "reachable")]

    def accept(self, topic, raw, retained=False):
        if topic == self.directory:
            msgs = self.clear()
            try:
                name, fields = inventory(raw)[self.ieee]
            except ERRORS:
                return msgs
            if fields:
                self.fields, self.topic = fields, self.base+"/"+name
                msgs += self.setup()
            return msgs
        if not self.topic:
            return []
        if topic == self.topic+"/availability":
            try:
                state = decode(raw,1024)["state"]
            except ERRORS:
                state = "offline"
            if state=="online":
                return ([] if self.live else self.setup()) + [b1(self.alias,"reachable","ON")]
            self.live, self.button_end = False, None
            return [b1(self.alias, ch) for ch in self.fields.values()] + [b1(self.alias,"reachable","OFF")]
        if retained or not self.live or topic != self.topic:
            return []
        try:
            row = decode(raw,8192)
            if not isinstance(row,dict):
                return []
        except ERRORS:
            return []
        messages = [b1(self.alias,"reachable","ON")]
        for prop, field in self.fields.items():
            if prop not in row:
                continue
            try:
                value = encode(field,row[prop])
                if field=="button":
                    self.button_end = time.monotonic()+12 if value=="ON" else None
                messages.append(b1(self.alias,field,value))
            except ERRORS:
                # A missing or malformed value is not the previous value.
                messages.append(b1(self.alias,field))
        return messages

    def tick(self):
        if self.button_end is not None and time.monotonic() >= self.button_end:
            self.button_end = None
            return [b1(self.alias,"button","OFF")]
        return []


def connection(mqtt, address, ca, username, prompt):
    # Only manually specified private IPs. Advertisements never choose a target.
    host = c.address(address)
    if not ca.is_file():
        raise ValueError()
    password = getpass.getpass(prompt)
    if not password or not username:
        raise ValueError()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.max_queued_messages_set(64)
    client.username_pw_set(username,password)
    client.tls_set_context(ssl.create_default_context(cafile=str(ca)))
    client.connect(host,8883,keepalive=30)
    until = time.monotonic()+10
    while not client.is_connected():
        if time.monotonic()>until or client.loop(timeout=.2):
            raise ValueError()
    return client


def run(args):
    import paho.mqtt.client as mqtt
    source = connection(mqtt,args.source,args.ca,args.user,"Zigbee2MQTT-Lesezugang · Passwort ")
    sink = None
    try:
        if args.inventory:
            def show(_, __, msg):
                for ident, (name, fields) in inventory(msg.payload).items():
                    print(ident, name, ", ".join(sorted(fields.values())) or "keine unterstützten Werte")
                source.disconnect()
            source.on_message = show
            source.subscribe(args.base+"/bridge/devices")
            deadline = time.monotonic()+20
            while source.is_connected():
                if time.monotonic()>deadline or source.loop(timeout=.5):
                    raise ValueError()
            return
        feed = Feed(args.base, args.ieee, args.alias)
        sink = connection(mqtt,args.b1,args.b1_ca,"mqtt-"+feed.alias,"B1-Sender · Passwort ")
        def send(frames):
            for topic, raw in frames:
                if sink.publish(topic, raw, qos=0, retain=False).rc:
                    raise ValueError()
        def receive(client, _, msg):
            previous = feed.topic
            send(feed.accept(msg.topic,msg.payload,msg.retain))
            if previous != feed.topic:
                if previous:
                    client.unsubscribe([previous,previous+"/availability"])
                if feed.topic:
                    client.subscribe([(feed.topic,0),(feed.topic+"/availability",0)])
        source.on_message = receive
        source.subscribe(feed.directory)
        while source.is_connected() and sink.is_connected():
            if source.loop(timeout=.2) or sink.loop(timeout=.1):
                raise ValueError()
            send(feed.tick())
    finally:
        if sink:
            if sink.is_connected():
                send(feed.clear())
            sink.disconnect()
        source.disconnect()


def main():
    parser = argparse.ArgumentParser(description="Lokale Zigbee2MQTT-Meldungen lesen und für JARVIS eingrenzen")
    parser.add_argument("--source",required=True)
    parser.add_argument("--ca",type=Path,required=True)
    parser.add_argument("--user",required=True)
    parser.add_argument("--base",default="zigbee2mqtt")
    parser.add_argument("--inventory",action="store_true")
    parser.add_argument("--ieee")
    parser.add_argument("--alias")
    parser.add_argument("--b1")
    parser.add_argument("--b1-ca",type=Path)
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]{1,48}",args.base) or not args.inventory and not all(
            (args.ieee,args.alias,args.b1,args.b1_ca)):
        parser.error("Basisthema oder Zielangaben prüfen.")
    try:
        run(args)
    except KeyboardInterrupt:
        return
    except Exception:
        raise SystemExit("Keine Verbindung. Lokale Adressen, TLS, Leserechte und Registrierung prüfen.") from None


if __name__ == "__main__":
    main()
