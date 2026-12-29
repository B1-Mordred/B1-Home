"""Inventory and delivery through the actual restricted B1 telemetry parser."""
import json
import unittest
from unittest.mock import patch

from app.automation import catalog
from app.nodes import telemetry, zigbee


IEEE="0x0011223344556677"
NAME="Flur"
BASE="zigbee2mqtt"
ALIAS="flur-tuer"
TOPIC=BASE+"/"+NAME


def numeric(prop, unit):
    return {"property":prop,"type":"numeric","access":5,"unit":unit}


def binary(prop):
    return {"property":prop,"type":"binary","access":1,"value_on":True,"value_off":False}


def device(**overrides):
    items=[binary("contact"),binary("water_leak"),binary("occupancy"),numeric("temperature","°C"),
           numeric("battery","%"),numeric("linkquality","lqi"),
           {"type":"enum","property":"action","access":1},
           {"type":"climate","features":[numeric("occupied_heating_setpoint","°C")]},
           {"type":"cover","features":[numeric("position","%")]},
           {"type":"numeric","property":"power","unit":"W","access":2}]
    return dict(ieee_address=IEEE, friendly_name=NAME,type="EndDevice",supported=True,
                definition={"exposes":items}) | overrides


class Bridge(unittest.TestCase):
    def setUp(self):
        self.feed=zigbee.Feed(BASE,IEEE,ALIAS)
        self.bus=telemetry.Receivers(None)
        self.bus.accounts[ALIAS]={}
        self.send(self.feed.directory,[device()],True)

    def transfer(self, frames):
        for topic, data in frames:
            self.assertTrue(topic.startswith(("homeassistant/sensor/","homeassistant/binary_sensor/","b1/sensors/")))
            self.assertNotIn(IEEE,data)
            self.assertNotIn("command_topic",data)
            self.bus.receive(topic.split("/"),data.encode(),False)

    def send(self, topic, row, retained=False):
        self.transfer(self.feed.accept(topic,json.dumps(row).encode(),retained))

    def fields(self):
        return {k:v[1] for (name,k),v in self.bus.samples.items()}

    def test_inventory_states_and_safety(self):
        self.assertFalse(self.fields())
        self.assertTrue(set(telemetry.SIGNALS)<=catalog.METRICS.keys())
        self.assertTrue(all(bool(data[1])==(key not in catalog.BINARY) for key,data in telemetry.SIGNALS.items()))
        self.send(TOPIC,{"contact":False,"temperature":21.4,"battery":68,"water_leak":True,
                         "occupancy":False,"position":77,"occupied_heating_setpoint":20.5,
                         "power":200,"action":"single","unknown":"open the door"})
        self.assertEqual(self.fields(),{"opened":True,"temperature":21.4,"battery":68,"water":True,
            "motion":False,"position":77,"setpoint":20.5,"button":True,"reachable":True})
        with patch.object(zigbee.time,"monotonic",return_value=self.feed.button_end+1):
            self.transfer(self.feed.tick())
        self.assertFalse(self.fields()["button"])
        self.assertEqual(self.feed.tick(),[])
        self.send(TOPIC,{"contact":True,"water_leak":"true","battery":True,"action":"strange","position":101})
        self.assertFalse(self.fields()["opened"])
        self.assertFalse({"water","battery","button","position"} & self.fields().keys())

    def test_availability_removal_and_no_cached_measurement(self):
        self.send(TOPIC,{"temperature":21},True)
        self.send(TOPIC+"/set",{"temperature":21})
        self.send("elsewhere",{"temperature":21})
        self.assertFalse(self.fields())
        self.send(TOPIC,{"temperature":21})
        self.send(TOPIC+"/availability",{"state":"offline"})
        self.send(TOPIC,{"temperature":22})
        self.assertEqual(self.fields(),{"reachable":False})
        self.send(TOPIC+"/availability",{"state":"online"})
        self.assertEqual(self.fields(),{"reachable":True})
        self.send(TOPIC,{"temperature":23})
        self.send(self.feed.directory,[device(ieee_address="0x0011223344556678")])
        self.assertFalse(self.fields())
        self.assertFalse(self.bus.claims)

    def test_ambiguous_names_addresses_and_malicious_topics(self):
        for items in ([device(),device()], [device(),device(ieee_address="0x0011223344556699")],
                      [device(friendly_name="other/#")], [device(friendly_name="bridge")],
                      [device(disabled=True)], [device(supported=False)]):
            self.send(self.feed.directory,items)
            self.assertFalse(self.feed.topic)
            self.assertFalse(self.bus.claims)
        with self.assertRaises(ValueError):
            zigbee.Feed("home/#",IEEE,ALIAS)
        with self.assertRaises(ValueError):
            zigbee.Feed(BASE,IEEE,"someone/else")
        with self.assertRaises(ValueError):
            zigbee.decode(b'{"contact":false,"contact":true}',100)

    def test_feature_limits_and_no_writable_only(self):
        self.assertNotIn("power",self.feed.fields)
        self.assertFalse(zigbee.features({"exposes":[numeric("temperature","°F")]}))
        for bad in (True,100.1,-1,"42",float("inf")):
            with self.assertRaises(ValueError):
                zigbee.encode("battery",bad)
        self.assertEqual(zigbee.encode("energy",1.002),"1.002")
        self.assertEqual(zigbee.encode("battery",0),"0")
        self.assertTrue(all("set" not in path.split("/") and "get" not in path.split("/")
                            for path,_ in self.feed.clear()))
