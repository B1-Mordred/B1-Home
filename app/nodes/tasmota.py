"""Forward selected measurements from one Tasmota MQTT topic to one B1 publisher."""
import argparse
import re
from pathlib import Path

from . import telemetry, zigbee

FIELDS = {
    "Temperature":"temperature", "Humidity":"humidity", "Pressure":"pressure",
    "CO2":"co2", "eCO2":"eco2", "TVOC":"tvoc", "PM1":"pm1", "PM2.5":"pm25",
    "PM10":"pm10", "Illuminance":"lux", "Power":"power", "Total":"energy",
    "Voltage":"voltage", "Current":"amps", "Battery":"battery",
}


def convert(channel, value, data):
    if channel=="temperature":
        if data.get("TempUnit")=="F" and type(value) in (float,int):
            value = (value-32)*5/9
        elif data.get("TempUnit")!="C":
            raise ValueError()
    if channel=="pressure" and data.get("PressureUnit")!="hPa":
        raise ValueError()
    return zigbee.encode(channel,value)


class Feed:
    def __init__(self, topic, alias, channels, water=None, wet=None):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",topic) or not channels and not water:
            raise ValueError()
        if bool(water)!=bool(wet) or water and (
                not re.fullmatch(r"Switch(?:[1-9]|[12][0-9]|3[0-2])",water) or wet not in ("ON","OFF")):
            raise ValueError()
        self.alias = telemetry.alias(alias)
        self.topic = "tele/"+topic+"/"
        self.subscriptions = [self.topic+k for k in ("SENSOR","STATE","LWT")]
        self.water, self.wet = water, wet
        self.channels = {}
        for path in channels:
            group, _, key = path.partition(".")
            if (not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",group) or key not in FIELDS
                    or FIELDS[key] in self.channels):
                raise ValueError()
            if key in ("Total","Power","Voltage","Current") and group!="ENERGY":
                raise ValueError()
            self.channels[FIELDS[key]] = (group,key)
        self.fields = list(self.channels) + (["water"] if water else []) + ["reachable"]
        self.online = None

    def setup(self):
        return [zigbee.b1(self.alias,k) for k in self.fields]

    def clear(self):
        return [zigbee.b1(self.alias,k,remove=True) for k in self.fields]

    def accept(self, topic, raw, retained=False):
        if topic not in self.subscriptions:
            return []
        send = lambda k,v: zigbee.b1(self.alias,k,v)
        if topic==self.topic+"LWT":
            self.online = raw==b"Online"
            if self.online:
                # A retained birth message is not a fresh sample.
                return [] if retained else [send("reachable","ON")]
            return self.setup()+[send("reachable","OFF")]
        if retained or self.online is False:
            return []
        sensor = topic==self.topic+"SENSOR"
        try:
            row = zigbee.decode(raw,16384)
            if not isinstance(row,dict):
                raise ValueError()
        except zigbee.ERRORS:
            return self.setup()
        values = []
        if sensor:
            for field,(group,key) in self.channels.items():
                try:
                    value = convert(field,row[group][key],row)
                except zigbee.ERRORS:
                    # Re-announce a missing or invalid field to invalidate the previous value.
                    value = None
                values.append(send(field,value))
        if self.water and self.water in row:
            switch = row[self.water]
            value = None
            if switch in ("ON","OFF"):
                value = "ON" if switch==self.wet else "OFF"
            values.append(send("water",value))
        if not values:
            return []
        return [send("reachable","ON"),*values]


def run(args):
    import paho.mqtt.client as mqtt

    feed = Feed(args.topic,args.alias,args.channel,args.water,args.wet)
    source = zigbee.connection(mqtt,args.source,args.ca,args.user,"Tasmota-Lesezugang · Passwort ")
    sink = None
    try:
        sink = zigbee.connection(mqtt,args.b1,args.b1_ca,"mqtt-"+feed.alias,"B1-Sender · Passwort ")
        def publish(rows):
            for topic, body in rows:
                if sink.publish(topic,body,qos=0,retain=False).rc:
                    raise ValueError()

        def receive(client,userdata,message):
            publish(feed.accept(message.topic,message.payload,message.retain))

        source.on_message = receive
        publish(feed.setup())
        if source.subscribe([(topic,0) for topic in feed.subscriptions])[0]:
            raise ValueError()
        while source.is_connected() and sink.is_connected():
            if source.loop(timeout=.2) or sink.loop(timeout=.1):
                raise ValueError()
    finally:
        try:
            if sink and sink.is_connected():
                publish(feed.clear())
        finally:
            if sink:
                sink.disconnect()
            source.disconnect()


def main():
    parser = argparse.ArgumentParser(description="Lokale Tasmota-Messungen für JARVIS lesen")
    for key in ("source","user","topic","b1","alias"):
        parser.add_argument("--"+key,required=True)
    parser.add_argument("--ca",type=Path,required=True)
    parser.add_argument("--b1-ca",type=Path,required=True)
    parser.add_argument("--channel",action="append",default=[],metavar="SENSOR.FELD")
    parser.add_argument("--water",metavar="Switch1")
    parser.add_argument("--wet",choices=["ON","OFF"])
    try:
        run(parser.parse_args())
    except KeyboardInterrupt:
        return
    except Exception:
        raise SystemExit("Empfang beendet. Auswahl, lokale Adressen, TLS, Leserechte und Registrierung prüfen.") from None


if __name__=="__main__":
    main()
