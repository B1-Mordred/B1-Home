"""Tasmota SENSOR, STATE and availability through the real B1 receiver."""
import json
import unittest

from app.automation import catalog
from app.nodes import telemetry, tasmota, zigbee


class Feed(unittest.TestCase):
    def setUp(self):
        self.feed = tasmota.Feed("messung","bad-sensor",["SCD40.CO2","SCD40.Temperature","SCD40.Humidity",
                             "PMS5003.PM2.5","PMS5003.PM10","SGP30.TVOC","SGP30.eCO2"],"Switch1","OFF")
        self.bus = telemetry.Receivers(None)
        self.bus.accounts["bad-sensor"] = {}
        self.transfer(self.feed.setup())

    def transfer(self, frames):
        for topic, body in frames:
            self.assertTrue(topic.startswith(("homeassistant/","b1/sensors/bad-sensor/")))
            self.assertNotIn("command_topic",body)
            self.bus.receive(topic.split("/"),body.encode(),False)

    def send(self,row,topic="SENSOR",retained=False):
        data = row if isinstance(row,bytes) else json.dumps(row).encode()
        self.transfer(self.feed.accept("tele/messung/"+topic,data,retained))

    def values(self):
        return {key:v[1] for (_,key),v in self.bus.samples.items()}

    def test_scoped_channels_and_units(self):
        self.send({"SCD40":{"CO2":730,"Humidity":45,"Temperature":68}, "TempUnit":"F",
                   "PMS5003":{"PM2.5":8.4,"PM10":21,"PM1":3}, "SGP30":{"TVOC":32,"eCO2":512},
                   "ENERGY":{"Power":430},"POWER":"ON","secret":"not for the user"})
        self.assertEqual(self.values(),dict(reachable=True,co2=730,humidity=45,temperature=20,
                                             pm25=8.4,pm10=21,tvoc=32,eco2=512))
        self.send({"SCD40":{"CO2":100000,"Humidity":True,"Temperature":22}, "TempUnit":"unknown"})
        self.assertEqual(self.values(),{"reachable":True})
        self.assertNotEqual(catalog.METRICS["co2"][3],catalog.METRICS["eco2"][3])
        self.assertTrue(set(telemetry.SIGNALS)<=catalog.METRICS.keys())

    def test_water_requires_an_actual_sample(self):
        self.send({"Switch1":"OFF"},retained=True)
        self.send({"Switch1":"OFF"},"RESULT")
        self.assertFalse(self.values())
        self.send({"Switch1":"OFF"},"STATE")
        self.assertIs(self.values()["water"],True)
        self.send({"Switch1":"bad"},"STATE")
        self.assertNotIn("water",self.values())
        self.send({"Switch1":"ON"})
        self.assertIs(self.values()["water"],False)
        self.send(b"Offline","LWT",True)
        self.send({"Switch1":"ON"})
        self.assertEqual(self.values(),{"reachable":False})
        self.send(b"Online","LWT",True)
        self.assertNotIn("water",self.values())
        self.send({"Switch1":"OFF"})
        self.assertIs(self.values()["water"],True)
        self.send(b'{"Switch1":"ON","Switch1":"OFF"}')
        self.assertNotIn("water",self.values())
        self.transfer(self.feed.clear())
        self.assertFalse(self.bus.claims)

    def test_no_wildcards_duplicates_or_relay_as_water(self):
        for topic, fields, water, wet in [
            ("#",["SCD40.CO2"],None,None),("test/+",["BME.Temperature"],None,None),
            ("test",["A.CO2","B.CO2"],None,None),("test",["UNKNOWN.POWER"],None,None),
            ("test",[],None,None),("test",[],"Switch1",None),("test",[],"POWER","ON"),
            ("test",[],"Switch1","1"),("test",["sensor.Total"],None,None),
        ]:
            with self.assertRaises(ValueError):
                tasmota.Feed(topic,"bad-sensor",fields,water,wet)
        self.assertFalse(self.feed.accept("tele/nebenraum/SENSOR",b'{"Switch1":"ON"}'))

    def test_zigbee_air_quality_units(self):
        def numeric(prop,unit):
            return dict(type="numeric",property=prop,access=1,unit=unit)
        fields = zigbee.features(dict(exposes=[numeric("pm25","µg/m³"),numeric("pm10","µg/m3"),
                                              numeric("voc","index"),numeric("eco2","ppm"),
                                              numeric("pm1","mg/m³"),numeric("voc_ppb","ppb")]))
        self.assertEqual(fields,dict(pm25="pm25",pm10="pm10",eco2="eco2",voc_ppb="tvoc"))

    def test_energy_and_pressure(self):
        feed = tasmota.Feed("energy","bad-sensor",["ENERGY.Total","ENERGY.Power","ENERGY.Voltage",
                                                  "ENERGY.Current","BME280.Pressure"])
        self.transfer(feed.setup())
        row = dict(ENERGY=dict(Total=15.3,Power=61,Voltage=230.1,Current=.28),
                   BME280=dict(Pressure=996),PressureUnit="hPa")
        self.transfer(feed.accept("tele/energy/SENSOR",json.dumps(row).encode()))
        self.assertEqual(self.values(),dict(reachable=True,voltage=230.1,amps=.28,energy=15.3,power=61,pressure=996))
