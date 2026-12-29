"""Synthetic printer replies, no LAN or physical actions."""
import json
import struct
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_device_rights as base
from device_grants import allow
from app.adapters import printers, equipment
from app.discovery import lan
from app.nodes import catalog as c, rpc

P = base.P
KEY = lan.key("print3d", "fake")
IP = "192.168.3.15"
ROW = dict(ip=IP,driver="creality")
ROUTE = c.digest([KEY,ROW])


def snapshot(path, route=ROUTE):
    rpc.save(path,dict(at=time.monotonic(),status="ready",items=[
        dict(kind="print3d",id=KEY,via="mDNS",profiles=["Creality K2"],driver="creality",route=route)]))


class Protocol(unittest.IsolatedAsyncioTestCase):
    def test_ipp_status_only(self):
        def attr(tag,key,v):
            val = struct.pack(">i",v) if isinstance(v,int) else v
            return bytes([tag])+struct.pack(">H",len(key))+key+struct.pack(">H",len(val))+val
        query = printers.ipp_request(IP,"/ipp/print",123)
        self.assertEqual(struct.unpack_from(">HHIB",query),(257,11,123,1))
        self.assertNotIn(b"job-name",query)
        res = (struct.pack(">HHIB",257,0,123,1)+b"\x04"+attr(35,b"printer-state",4)
               +attr(68,b"printer-state-reasons",b"media-empty-warning")+attr(68,b"",b"toner-low-warning")
               +attr(33,b"queued-job-count",2)+attr(68,b"marker-types",b"toner")
               +attr(33,b"marker-levels",27)+attr(65,b"printer-info",b"private")+b"\x03")
        self.assertEqual(printers.ipp_report(res,123),
                         "Druck läuft · Papier leer · Toner knapp · Aufträge 2 · Toner 27 %")
        for raw in (res[:-1],res[:-5],res+b"xx",res[:2]+b"\x04\x01"+res[4:],res.replace(b"\x00{",b"\x00!")):
            with self.assertRaises(ValueError):
                printers.ipp_report(raw,123)

    def test_multiple_k2_formats_no_filename(self):
        text = printers.creality(dict(state=1,printProgress=24,layer=3,TotalLayer=12,printLeftTime=3900,
            nozzleTemp="210.400000",bedTemp0="65.500000",usedMaterialLength=1230,err={"key":508},
            printFileName="secret",boxTemp=31))
        for part in ("Druck läuft","24 %","3/12","1 h 05 min","1,23 m","210,4 °C","65,5 °C","31,0 °C","Speicher"):
            self.assertIn(part,text)
        self.assertNotIn("secret",text)
        self.assertEqual(printers.creality(dict(state=0,nozzleTemp="NaN",printProgress=100)), "Bereit")
        with self.assertRaises(ValueError):
            printers.creality(dict(state=True))
        text = printers.moonraker({"result":{"status":{"print_stats":{"state":"paused","filename":"x"},
                                  "virtual_sdcard":{"progress":0.331}}}})
        self.assertEqual(text,"Pausiert · 33,1 %")

    async def test_advertisement_filters_and_privacy(self):
        async def browse(services, local, observe, **kwargs):
            kind = "_creality-test._tcp.local."
            info = SimpleNamespace(type=kind,server="private.local.",name="Creality K2."+kind,port=9999)
            observe(kind,info,"fake",IP)
            return {kind:{"fake":IP}}
        targets = {}
        with patch.object(lan.dns,"browse_many",browse), patch.object(lan,"responses",AsyncMock(return_value=[])):
            status, items = await lan.collect(["test"],equipment=targets)
        self.assertEqual(status,"ready")
        self.assertEqual(targets,{KEY:ROW})
        self.assertNotIn(IP,json.dumps(items))
        self.assertEqual(items[0]["route"],ROUTE)
        self.assertNotIn("private",json.dumps(items))
        info = SimpleNamespace(port=631,properties={b"rp":b"ipp/print"})
        self.assertEqual(equipment.advertised("_ipp._tcp.local.",info,None),"ipp")
        info.properties[b"rp"] = b"../admin"
        self.assertIsNone(equipment.advertised("_ipp._tcp.local.",info,None))
        conflict = {KEY:[ROW,dict(ROW,ip="10.0.0.1")]}
        equipment.project([{"id":KEY,"kind":"print3d"}],conflict,True)
        self.assertFalse(conflict)

    async def test_gateway_only_allows_fresh_private_destination(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))/"equipment.json"
        gw = equipment.Gateway(path)
        read = self.enterContext(patch.object(printers,"read", AsyncMock(return_value="Bereit")))
        def save(row,age=0):
            rpc.save(path,dict(at=time.monotonic()-age,targets={KEY:row}))
            return dict(id=KEY,route=c.digest([KEY,row]))
        for req in (save(ROW,50),save(dict(ROW,ip="1.1.1.1")),save(dict(ROW,driver="other"))):
            with self.assertRaises(ValueError):
                await gw.request("status",req)
        data = save(ROW)
        for op, args in (("print",data),("status",dict(data,ip=IP)),("status",dict(data,route="e"*64))):
            with self.assertRaises(ValueError):
                await gw.request(op,args)
        read.assert_not_awaited()
        self.assertEqual(await gw.request("status",data),{"text":"Bereit"})
        with self.assertRaises(ValueError):
            await gw.request("status",data)
        read.assert_awaited_once()


class Permission(unittest.IsolatedAsyncioTestCase):
    grant = base.DeviceRights.grant
    document = base.DeviceRights.document
    confirm = base.DeviceRights.confirm
    setup_mode = base.DeviceRights.setup_mode
    rights = base.DeviceRights.rights

    async def asyncSetUp(self):
        base.DeviceRights.setUp(self)
        self.grant(4)
        self.d.discovery.enabled = self.d.adapters.enabled = True
        self.d.discovery.path = self.root/"services.json"
        snapshot(self.d.discovery.path)
        self.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                        (P,KEY,"print3d","mDNS","Drucker","Büro"))
        self.db.commit()
        self.call = self.enterContext(patch.object(rpc,"call",AsyncMock(return_value={"text":"Bereit"})))
        await self.setup_mode()

    async def status(self,verb="status",**kw):
        return await self.d.dispatch(P,self.s,dict(action="equipment",verb=verb,value=dict(device=KEY,**kw)))

    async def test_owner_grant_and_route(self):
        with self.assertRaises(ValueError):
            await self.status()
        device, = [r for r in (await self.rights())["devices"] if r["kind"]=="equipment"]
        self.assertEqual(device["channels"],["browser"])
        row = self.d.equipment.get(P,KEY)
        allow(self.d,P,"equipment",row,session=self.s)
        self.assertEqual(await self.status(),{"text":"Bereit"})
        for verb,fields in (("print",{}),("status",{"url":IP})):
            with self.assertRaises(ValueError):
                await self.status(verb,**fields)
        snapshot(self.d.discovery.path,"a"*64)
        with self.assertRaises(ValueError):
            await self.status()
        snapshot(self.d.discovery.path)
        self.d.rights.forget_equipment(P,KEY)
        with self.assertRaises(ValueError):
            await self.status()
        self.call.assert_awaited_once()

    async def test_revoke_during_read(self):
        row = self.d.equipment.get(P,KEY)
        allow(self.d,P,"equipment",row,session=self.s)
        async def revoke(*args,**kwargs):
            self.d.rights.forget_equipment(P,KEY)
            return {"text":"Bereit"}
        self.call.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.status()
