"""Kurze MPEG-4-Testclips mit bekannter Bewegung, ohne Kamera oder Dateien vom Host."""
import base64
from pathlib import Path
import subprocess
import tempfile
import time

BREITE, HOEHE, ANZAHL = 480, 360, 12


def position(fall, i):
    if not 0 <= i < ANZAHL:
        raise ValueError("Bildindex")
    return {"rechts": 63 + i * 32, "links": 415 - i * 32,
            "steht": 239, "leer": None}[fall]


def szene(fall):
    for i in range(ANZAHL):
        data = bytearray(b"\xe8\xe8\xe8" * (BREITE * HOEHE))
        x = position(fall, i)
        if x is not None:
            for y in range(141, 220):
                offset = 3 * (y * BREITE + x - 39)
                data[offset:offset + 79 * 3] = b"\x18\x3c\xda" * 79
        yield data


def ffmpeg(*args, raw=b""):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1",
                    "-threads", "1", *args], input=raw, capture_output=True,
                   check=True, timeout=30)


def folgen():
    ausgabe = []
    for fall in ("rechts", "links", "steht", "leer"):
        raw = b"".join(szene(fall))
        for q in (3, 26):
            with tempfile.TemporaryDirectory() as d:
                ziel = Path(d) / "clip.avi"
                ffmpeg("-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "480x360",
                       "-framerate", "6", "-i", "pipe:0", "-an", "-c:v", "mpeg4",
                       "-pix_fmt", "yuv420p", "-q:v", str(q), "-threads", "1", str(ziel), raw=raw)
                start = time.perf_counter()
                ffmpeg("-i", str(ziel), "-an", "-start_number", "0", "-threads", "1",
                       str(Path(d) / "bild%02d.png"))
                ms = round(1000 * (time.perf_counter() - start), 2)
                frames = sorted(Path(d).glob("bild*.png"))
                if len(frames) != ANZAHL:
                    raise ValueError("Unvollständige Videofolge")
                ausgabe.append(dict(fall=fall, q=q, groesse=ziel.stat().st_size, decode_ms=ms,
                                    frames=[base64.b64encode(p.read_bytes()).decode() for p in frames]))
    return ausgabe
