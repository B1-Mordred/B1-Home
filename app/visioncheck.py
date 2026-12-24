"""Synthetic image only. No user database or capture devices are used."""
import asyncio
import base64
import json
import struct
import time
import zlib
from . import optics, shelf


def tile(rgb):
    def part(key,data):
        return struct.pack(">I",len(data))+key+data+struct.pack(">I",zlib.crc32(key+data))
    buf=b"\x89PNG\r\n\x1a\n"+part(b"IHDR",struct.pack(">IIBBBBB",384,384,8,2,0,0,0))
    buf+=part(b"IDAT",zlib.compress((b"\0"+bytes(rgb)*384)*384))+part(b"IEND",b"")
    return base64.b64encode(buf).decode()


async def main():
    start=time.monotonic()
    for color,expected in [((240,10,10),("rot","red")),((0,0,245),("blau","blue"))]:
        raw=await shelf.application("pixels",json.dumps(dict(image=tile(color))).encode())
        answer,engine=await optics.infer([raw["image"]],"What is the dominant color of this image? Answer with one color word.",24)
        if not any(word in answer.casefold() for word in expected):
            raise RuntimeError("Lokaler Bildtest fehlgeschlagen · Farbe nicht erkannt")
        print(f"JARVIS 3.5 · {engine} · {expected[0]} erkannt · {time.monotonic()-start:.1f} s gesamt",flush=True)
    print("Phase 13 · local Qwen3-VL image inference OK",flush=True)


if __name__=="__main__":
    asyncio.run(main())
