"""Main-zone IP protocol tests with a simulated receiver."""
import asyncio
import time
import unittest
from unittest.mock import patch

from app.adapters import equipment, receiver
from app.discovery import lan
from app.nodes import catalog as c, rpc
from device_grants import allow
import test_equipment as base

P = base.P
UID = "c435803a-2d46-422e-9053-fb70a0a80681"
KEY = lan.key("media",UID.replace("-",""))
ROW = dict(ip=base.IP,driver="avr")
ROUTE = c.digest([KEY,ROW])


class Wire:
    def __init__(self):
        self.values = dict(ZM="ON", SI="TV", MU="OFF", MV="40")
        self.sent = []
        self.pending = []
        self.closed = 0

    async def open(self, ip, port, limit):
        assert (ip,port,limit)==(base.IP,23,128)
        return self,self

    def write(self, data):
        cmd = data.decode("ascii")
        self.sent.append(cmd)
        if cmd.endswith("?\r"):
            key = cmd[:2]
            if key=="MV":
                self.pending.append(b"MVMAX 90\r")
            self.pending.append((key+self.values[key]+"\r").encode())
        elif cmd=="MVUP\r":
            self.values["MV"] = "405"
        else:
            self.values[cmd[:2]] = cmd[2:-1]

    async def drain(self):
        pass

    async def readuntil(self, end):
        assert end==b"\r"
        return self.pending.pop(0)

    def close(self):
        self.closed+=1


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_ssdp_no_fallback_to_arbitrary_devices(self):
        async def replies(interface, camera, hints):
            if camera:
                return []
            packet = (f"HTTP/1.1 200 OK\r\nST: {lan.RENDERER}\r\nUSN: uuid:{UID}::{lan.RENDERER}\r\n"
                      f"SERVER: {model}\r\nLOCATION: http://example.invalid/ignore\r\n\r\n").encode()
            return [(k,i,base.IP,m) for k,i,m in lan.ssdp_rows(packet,hints)]
        with patch.object(lan,"mdns",base.AsyncMock(return_value=[])), patch.object(lan,"responses",replies):
            for model in ("Denon AVR-X1600H","Marantz NR1609","Denon speaker","Other TV"):
                targets = {}
                state, items = await lan.collect(["fake"],equipment=targets)
                self.assertEqual(state,"ready")
                if model in ("Denon speaker","Other TV"):
                    self.assertFalse(targets)
                    self.assertNotIn("driver",items[0])
                else:
                    self.assertEqual(targets,{KEY:ROW})
                    self.assertEqual(items[0]["visual"],"avr")
                    self.assertEqual(items[0]["route"],ROUTE)

    def test_limit_no_power_or_free_commands(self):
        v = Wire().values
        for action in ("power","tv\rPWON","PWON","MV98","source"):
            with self.assertRaises(ValueError):
                receiver.command(v,action)
        self.assertEqual(receiver.command(dict(v,MV="80"),"quieter"),"MVDOWN")
        for action in ("louder","unmute","cd"):
            with self.assertRaises(ValueError):
                receiver.command(dict(v,MV="75"),action)
        with self.assertRaises(ValueError):
            receiver.command(dict(v,ZM="OFF"),"tv")
        with self.assertRaises(ValueError):
            receiver.volume("999")
        self.assertNotIn("UNTRUSTED",receiver.display(dict(v,SI="UNTRUSTED")))

    async def test_one_time_only_and_verify(self):
        wire = Wire()
        backend = receiver.Receiver()
        self.enterContext(patch.object(asyncio,"open_connection",wire.open))
        self.assertEqual((await backend.read(ROW,ROUTE))["text"],"TV · -40 dB · Ton an")
        for action, expected in (("louder","-39,5 dB"),("mute","Stumm"),("bluray","BD"),("unmute","Ton an")):
            ticket = (await backend.read(ROW,ROUTE,action))["ticket"]
            result = await backend.apply(ticket,lambda:ROW,ROUTE)
            self.assertIn(expected,result["text"])
            with self.assertRaises(KeyError):
                await backend.apply(ticket,lambda:ROW,ROUTE)
        ticket = (await backend.read(ROW,ROUTE,"game"))["ticket"]
        wire.values["MU"]="ON"
        with self.assertRaises(ValueError):
            await backend.apply(ticket,lambda:ROW,ROUTE)
        self.assertEqual([x for x in wire.sent if "?" not in x],["MVUP\r","MUON\r","SIBD\r","MUOFF\r"])
        self.assertEqual(wire.closed,11)


class Permissions(unittest.IsolatedAsyncioTestCase):
    grant = base.Permission.grant
    document = base.Permission.document
    confirm = base.Permission.confirm
    setup_mode = base.Permission.setup_mode
    rights = base.Permission.rights

    async def asyncSetUp(self):
        await base.Permission.asyncSetUp(self)
        rpc.save(self.d.discovery.path, dict(at=time.monotonic(),status="ready",items=[
            dict(id=KEY,kind="media",via="SSDP",driver="avr",route=ROUTE,visual="avr")]))
        with self.db:
            self.db.execute("INSERT INTO discovery_labels VALUES(?,?,?,?,?,?)",
                            (P,KEY,"media","SSDP","Heimkino","Wohnzimmer"))
        self.row = self.d.equipment.get(P,KEY)
        allow(self.d,P,"equipment",self.row,session=self.s)

    async def draft(self):
        return await self.d.dispatch(P,self.s,dict(action="equipment",verb="receiver",
                                                    value=dict(device=KEY,command="mute")))

    async def test_verify_grant_after_preflight(self):
        preview = await self.draft()
        self.assertIn("Stummschalten",preview["preview"])
        self.call.assert_not_awaited()
        with self.assertRaises(ValueError):
            await self.confirm(preview,"bad")
        self.call.assert_not_awaited()
        async def revoke(*args,**kw):
            self.d.rights.forget_equipment(P,KEY)
            return {"ticket":"a"*48}
        self.call.side_effect = revoke
        with self.assertRaises(ValueError):
            await self.confirm(await self.draft())
        self.call.assert_awaited_once()

    async def test_receiver_needs_level_four_to_control(self):
        self.call.side_effect = [dict(ticket="a"*48),dict(text="Stumm")]
        await self.confirm(await self.draft())
        self.assertEqual([call.args[1] for call in self.call.await_args_list],["prepare","apply"])
        self.grant(3)
        with self.assertRaises(ValueError):
            await self.draft()
