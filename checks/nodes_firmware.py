"""Exercise the actual signing and local flash path with a simulated serial transport."""

import inspect
import json
import secrets
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from cryptography.exceptions import InvalidSignature, InvalidTag
import esptool
from app.nodes import agent as a, vault, catalog as c, offline, rpc


class Offline(unittest.TestCase):
    def test_isolated_version_and_modified_or_missing_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = root / "data/sample/Example"
            lib.mkdir(parents=True)
            src = lib / "example.h"
            src.write_bytes(b"synthetic")
            row = ("sample", "data/sample/Example", "1.2.3", 42, offline.tree_digest(lib))
            with patch.object(offline, "LIBRARIES", [row]):
                cache = Path(offline.prepare(root / "one", root))
                entry = json.loads((cache / "http/sample").read_text())
                self.assertEqual([v["name"] for v in entry["versions"]], ["1.2.3"])
                self.assertFalse((cache / "http/db.data").exists())
                src.write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    offline.prepare(root / "two", root)
                src.unlink()
                with self.assertRaises(ValueError):
                    offline.prepare(root / "three", root)
                src.symlink_to(cache / "http/sample")
                with self.assertRaises(ValueError):
                    offline.prepare(root / "four", root)


class Firmware(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.multiple(a, ARCHIVE=root, KEY=root / "private", PUB=root / "public"))
        stack.enter_context(patch.object(vault, "KEYS", root))
        for kind in ("archive", "signer"):
            rpc.save(root / kind, secrets.token_bytes(32))
        self.raw = secrets.token_bytes(9000)
        self.m = a.signed(
            a.make_key(),
            "esp-000102030405",
            dict(board="esp32dev", parts=["led"]),
            "b" * 32,
            "a" * 32,
            self.raw,
        )
        self.file = root / ("b" * 32 + ".bin")
        vault.put(self.file, "archive", self.raw)
        rpc.save(self.file.with_suffix(".json"), self.m)

    def test_signed_and_encrypted(self):
        self.assertNotIn(self.raw, self.file.read_bytes())
        pub = a.PUB.read_bytes()
        a.verify(pub, self.m, self.raw)
        with self.assertRaises(InvalidSignature):
            a.verify(pub, dict(self.m, binding="c" * 32), self.raw)
        with self.assertRaises(ValueError):
            a.verify(pub, self.m, self.raw + b"x")
        with self.assertRaises(ValueError):
            a.serial("flash", dict(self.m, version="../bad"))
        with self.assertRaises(ValueError):
            a.serial("flash", dict(self.m, device="esp-000102030406"))
        self.file.write_bytes(self.file.read_bytes()[:-1])
        with self.assertRaises(InvalidTag):
            a.serial("flash", self.m)

    def test_terminal_package(self):
        from app.nodes import portable
        with patch.object(portable, "ROOT", self.file.parent), patch.object(a,"credential",return_value=self.m):
            res=portable.issue(self.m)
        raw=(self.file.parent/res["file"]).read_bytes()
        self.assertNotIn(self.raw,raw)
        m,blob,receipt=portable.unpack(raw,res["code"])
        self.assertEqual((m["sha"],blob,c.digest(receipt.encode())),(self.m["sha"],self.raw,res["receipt"]))
        with self.assertRaises(InvalidTag):
            portable.unpack(raw[:-1],res["code"])
        with self.assertRaises(ValueError):
            portable.unpack(raw,res["code"][:32]+"0"*32)
        with patch("time.time",return_value=res["expires"]),self.assertRaises(ValueError):
            portable.unpack(raw,res["code"])

    def test_matching_board_only(self):
        for name in ("write_flash", "verify_flash"):
            inspect.signature(getattr(esptool, name)).bind(None, [(0, self.raw)])
        chip = MagicMock()
        chip.CHIP_NAME = "ESP32"
        chip.read_mac.return_value = tuple(range(6))
        chip.run_stub.return_value = chip
        with (
            patch("esptool.detect_chip", autospec=True, return_value=chip),
            patch("esptool.attach_flash", autospec=True),
            patch("esptool.detect_flash_size", autospec=True, return_value="4MB"),
            patch("esptool.write_flash", autospec=True) as write,
            patch("esptool.verify_flash", autospec=True) as verify,
        ):
            self.assertEqual(a.serial("probe", {})["device"], self.m["device"])
            chip.CHIP_NAME = "ESP8266"
            with self.assertRaises(ValueError):
                a.serial("flash", self.m)
            chip.CHIP_NAME = "ESP32"
            chip.read_mac.return_value = (1, 2, 3, 4, 5, 6)
            with self.assertRaises(ValueError):
                a.serial("flash", self.m)
            write.assert_not_called()
            chip.read_mac.return_value = tuple(range(6))
            result = a.serial("flash", self.m)
            self.assertEqual(result["verified"], self.m["sha"])
            write.assert_called_once_with(chip, [(0, self.raw)])
            verify.assert_called_once_with(chip, [(0, self.raw)])
            self.assertEqual(c.digest(self.raw), result["verified"])


if __name__ == "__main__":
    unittest.main()
