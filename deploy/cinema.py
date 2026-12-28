"""Interactive owner setup. No listener, device actions, password handling or shell calls."""

import ipaddress
import json
import os
import re
import secrets
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

HOME = Path(".local/cinema")
CONFIG = HOME / "connections/config.json"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def write_private(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def label(text):
    if not isinstance(text, str) or not text.isprintable() or not text.strip() or len(text) > 64:
        raise ValueError()
    return text.strip()


def lan(text):
    ip = ipaddress.IPv4Address(text)
    if not any(ip in ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")):
        raise ValueError()
    return str(ip)


def request(host, path, headers, post=False):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    req = Request(
        "https://" + host + "/api/v2/" + path, headers=headers, method="POST" if post else "GET"
    )
    with opener.open(req, timeout=12) as res:
        return json.loads(res.read(2 * 1024 * 1024))


def choices(resources):
    for server in resources:
        if "server" not in server.get("provides", "").split(",") or not server.get("accessToken"):
            continue
        for connection in server.get("connections", []):
            uri = connection.get("uri", "").rstrip("/")
            u = urlsplit(uri)
            if (
                not uri.isprintable()
                or u.scheme != "https"
                or not u.hostname
                or u.username is not None
                or u.path
                or u.fragment
                or u.query
                or not re.fullmatch(r"https://[a-zA-Z0-9._-]+(?::[0-9]+)?", uri)
            ):
                continue
            yield (
                label(server["name"]),
                uri,
                server["accessToken"],
                ("Relay" if connection.get("relay") else "LAN" if connection.get("local") else "Remote"),
                "eigen" if server.get("owned") else "geteilt",
            )


def plex():
    client = secrets.token_hex(16)
    headers = {
        "X-Plex-Client-Identifier": client,
        "X-Plex-Product": "JARVIS B1",
        "Accept": "application/json",
    }
    pin = request("plex.tv", "pins?strong=true", headers, True)
    url = "https://app.plex.tv/auth#!?" + urlencode(
        {"clientID": client, "code": pin["code"], "context[device][product]": "JARVIS B1"}
    )
    print("Im eigenen Browser bei Plex anmelden. Diesen temporären Link privat halten.\n" + url)
    for _ in range(90):
        time.sleep(2)
        result = request("plex.tv", "pins/" + str(int(pin["id"])), headers)
        if result.get("authToken"):
            break
    else:
        raise SystemExit("Keine Bestätigung von Plex.")
    resources = request(
        "clients.plex.tv",
        "resources?includeHttps=1&includeRelay=1",
        headers | {"X-Plex-Token": result["authToken"]},
    )
    options = list(choices(resources))
    if not options:
        raise SystemExit("Keine verfügbare HTTPS-Verbindung zum Server.")
    for i, (name, uri, _, kind, ownership) in enumerate(options, 1):
        print(f"{i}. {name} · {ownership} · {kind} · {uri}")
    print("Nur die vertraute Adresse des gewünschten Servers auswählen.")
    idx = int(input("Nummer der Verbindung: "))
    if not 1 <= idx <= len(options):
        raise ValueError()
    name, url, token, _, _ = options[idx - 1]
    if not re.fullmatch(r"[a-zA-Z0-9._~=-]{8,4096}", token):
        raise ValueError()
    return {"type": "plex", "url": url, "client": client, "name": name}, token


def players():
    path = HOME / "hints/players.json"
    if not path.is_file() or path.is_symlink():
        return {}
    table = json.loads(path.read_text())
    if not 0 <= time.monotonic() - table["at"] <= 85:
        return {}
    return {
        k: {"ip": lan(v["ip"]), "uuid": v["uuid"], "via": v["via"]}
        for k, v in table["players"].items()
        if re.fullmatch("[a-f0-9]{64}", k)
        and re.fullmatch("[a-f0-9]{32}", v["uuid"])
        and v["via"] in {"SSDP", "mDNS"}
    }


def receiver(data, found):
    target = input("Kennung aus der Suche oder fest zugewiesene private IPv4-Adresse: ").strip()
    if "." in target:
        info = {"ip": lan(target)}
    else:
        if len(target) < 8:
            raise ValueError()
        (key,) = [k for k in found if k.startswith(target)]
        info = {"ip": found[key]["ip"], "discovery": key}
    kind = input("Typ (samsung, dlna, cast, plex): ").strip()
    if kind not in {"samsung", "dlna", "cast", "plex"}:
        raise ValueError()
    if kind == "cast":
        import uuid

        value = found.get(info.get("discovery"), {}).get("uuid") or input("Cast-UUID: ")
        info["uuid"] = uuid.UUID(value).hex
    if kind == "plex":
        info["client"] = label(input("Plex-Client-ID: "))
    if not data.get("bind") and kind != "plex":
        data["bind"] = lan(input("Lokale IPv4-Adresse von B1 für TV-Streams: "))
    if kind == "samsung":
        pin = (
            input("Geprüfter SHA-256-Fingerabdruck für WSS oder leer für lokales WS auf Port 8001: ")
            .replace(":", "")
            .strip()
        )
        if pin:
            if not re.fullmatch("[a-fA-F0-9]{64}", pin):
                raise ValueError()
            info["sha256"] = pin.lower()
    return dict(type=kind, room=label(input("Raum: ")), name=label(input("Gerätename: ")), **info)


def main(action, key=""):
    os.umask(0o077)
    if not CONFIG.is_file() or CONFIG.is_symlink():
        raise SystemExit("Bitte zuerst ./b1 cinema-install ausführen.")
    data = json.loads(CONFIG.read_text())
    if action in {"cinema-tv", "cinema-discover"}:
        found = players()
        for k, r in found.items():
            print(k[:10], r["ip"], "Cast" if r["via"] == "mDNS" else "DLNA")
        if action == "cinema-discover":
            if not found:
                print("Keine aktuelle Ankündigung. Geräteverzeichnis und TV prüfen.")
            return
    if not sys.stdin.isatty() or not re.fullmatch("[a-z][a-z0-9_-]{0,30}", key) or key == "browser":
        raise SystemExit("Lokales Terminal und kurze Kennung in Kleinbuchstaben erforderlich.")
    field = "targets" if action == "cinema-tv" else "sources"
    if any(v["id"] == key for v in data[field]):
        raise SystemExit("Kennung bereits vergeben. Bestehende Zuordnung bleibt erhalten.")
    project = label(input("Projekt [Allgemein]: ") or "Allgemein")
    token = None
    if action == "cinema-plex":
        row, token = plex()
    elif action == "cinema-nas":
        row = {"type": "nas", "name": label(input("Name der Freigabe: "))}
    elif action == "cinema-tv":
        row = receiver(data, found)
    else:
        raise ValueError()
    data[field].append(dict(id=key, project=project, voices=[], **row))
    if token:
        write_private(CONFIG.parent / (key + ".token"), token)
    write_private(CONFIG, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(
        "Eintrag gespeichert. Individuelle Sprachrechte ergänzen und das bisherige Startprofil neu starten."
    )


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, TypeError, KeyError, EOFError, IndexError):
        raise SystemExit("Eingaben, Verbindung und lokale Konfiguration prüfen.") from None
