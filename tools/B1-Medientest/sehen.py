"""Nur der eigene flüchtige CPU-Server über einen Unix-Socket ist erreichbar."""
import http.client
import json
from pathlib import Path
import socket
import subprocess
import time

from messwerte import bildantwort

SOCKET = "/tmp/pruefung/modell.sock"


class Lokal(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def anfrage(daten=None):
    c = Lokal("localhost", timeout=200 if daten else 3)
    try:
        if daten is None:
            c.request("GET", "/health")
        else:
            c.request("POST", "/v1/chat/completions", json.dumps(daten).encode(),
                      {"Content-Type": "application/json"})
        antwort = c.getresponse()
        if daten is None:
            return antwort.status == 200
        if antwort.status != 200:
            raise RuntimeError("Fehler beim lokalen Bildtest")
        return json.loads(antwort.read(262144))["choices"][0]
    finally:
        c.close()


def pruefen(pakete):
    if len(pakete) != 20 or len({p[0] for p in pakete}) != 20:
        raise ValueError("Unvollständige Bildfälle")
    start = time.perf_counter()
    server = subprocess.Popen([
        "/app/llama-server", "-m", str(Path("modelle/model.gguf").absolute()),
        "--mmproj", str(Path("modelle/projector.gguf").absolute()), "--alias", "local-vision",
        "--host", SOCKET, "--no-webui", "--no-warmup", "--no-cache-prompt", "--threads-http", "3",
        "--log-disable", "--parallel", "1", "--threads", "4", "--ctx-size", "6144",
        "--gpu-layers", "0", "--image-max-tokens", "1024", "--jinja",
    ], cwd="/app", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while server.poll() is None and time.perf_counter() - start < 60:
            if Path(SOCKET).is_socket() and anfrage():
                break
            time.sleep(.25)
        else:
            raise RuntimeError("CPU-Bildmodell ist nicht bereit")
        laden = round((time.perf_counter() - start) * 1000, 2)
        start = time.perf_counter()
        anfrage(pakete[0][2])
        warm = round((time.perf_counter() - start) * 1000, 2)
        ergebnisse = []
        for runde in range(1, 4):
            for fall, soll, daten in pakete:
                start = time.perf_counter()
                wahl = anfrage(daten)
                ms = round((time.perf_counter() - start) * 1000, 2)
                nachricht = wahl["message"]
                inhalt = nachricht.get("content")
                normal = (wahl.get("finish_reason") == "stop" and isinstance(inhalt, str)
                          and not nachricht.get("tool_calls") and not nachricht.get("function_call"))
                ergebnisse.append(dict(fall=fall, runde=runde, ms=ms,
                                       exakt=normal and bildantwort(soll, inhalt),
                                       tokenlimit=wahl.get("finish_reason") == "length"))
        return dict(laden_ms=laden, aufwaermen_ms=warm, bildmodell=ergebnisse)
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
