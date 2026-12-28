"""Confirmed project writes against a disposable workspace."""
from pathlib import Path
import unittest

import test_integration as integration


class Editor(unittest.IsolatedAsyncioTestCase):
    startpatch = integration.Integration.startpatch
    listen = integration.Integration.listen
    post = integration.Integration.post
    login = integration.Integration.login

    async def asyncSetUp(self):
        await integration.Integration.asyncSetUp(self)
        self.front.desk.files.root = Path(self.temp.name)
        self.project = Path(self.temp.name) / "Allgemein"
        self.project.mkdir()
        await self.login()

    async def request(self, action, **data):
        return await self.post("desk", project="Allgemein", action=action, **data)

    async def confirm(self, proposal):
        self.assertEqual(proposal.status, 200)
        return await self.request("confirm", token=(await proposal.json())["token"])

    async def test_byte_limits_at_preview_and_commit(self):
        target = self.project / "Grenze.txt"
        for char, limit in [("a",128000), ("Ä",64000), ("🌿",32000)]:
            for n in (limit-1, limit):
                proposal = await self.request("write", path=target.name, body=char*n)
                self.assertEqual((await self.confirm(proposal)).status, 200)
                self.assertEqual(target.read_bytes(), (char*n).encode())
            denied = await self.request("write", path=target.name, body=char*(limit+1))
            self.assertEqual(denied.status, 422)
            self.assertIn("128.000", await denied.text())
            self.assertEqual(target.read_bytes(), (char*limit).encode())
        target.write_bytes(("Ä"*64001).encode())
        loaded = await (await self.request("tool", path=target.name)).json()
        self.assertEqual((loaded["bytes"], loaded["text"]), (128002, "Ä"*64001))
        self.assertEqual((await self.request("write", path=target.name, body="Kurz")).status, 422)
        self.assertEqual(target.stat().st_size, 128002)

    async def test_one_edit_keeps_bom_line_endings_and_patch_context(self):
        target = self.project / "Zeilen.txt"
        for bom in ("","\ufeff"):
            for endings in (("\n",)*3, ("\r\n",)*3, ("\r\n","\n","\r\n"), ("\r\n","\r\n","")):
                before = bom+"".join(a+b for a,b in zip(("A","B","C"),endings))
                target.write_bytes(before.encode())
                current = await (await self.request("tool", path=target.name)).json()
                body = "A\nX\nC"+("\n" if endings[-1] else "")
                proposal = await self.request("patch", path=target.name, body=body, sourceHash=current["hash"])
                preview = (await proposal.json())["preview"]
                self.assertIn("-B"+endings[1]+"+X"+endings[1],preview)
                self.assertNotIn("-C",preview)
                self.assertNotIn("-"+bom+"A",preview)
                self.assertEqual((await self.confirm(proposal)).status,200)
                self.assertIn(("-B"+endings[1]+"+X"+endings[1]).encode(), (self.project/"Zeilen.txt.patch").read_bytes())
                proposal = await self.request("write", path=target.name, body=body, expected=current["hash"])
                self.assertEqual((await self.confirm(proposal)).status,200)
                self.assertEqual(target.read_bytes(),before.replace("B","X").encode())

    async def test_ambiguous_mixed_endings_and_hidden_bytes_protect_original(self):
        target = self.project / "Zeilen.txt"
        for source,body in [(b"A\r\nB\n", "A\nB\nC\n"), (b"\xef\xbb\xbfA\r\n","B"*127999+"\n")]:
            target.write_bytes(source)
            current = await (await self.request("tool",path=target.name)).json()
            proposal = await self.request("write",path=target.name,body=body,expected=current["hash"])
            self.assertEqual(proposal.status,422)
            self.assertEqual(target.read_bytes(),source)
