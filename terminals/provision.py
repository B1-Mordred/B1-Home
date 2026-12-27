"""Generate local build inputs only. Never copy a key, browser login or device cookie."""
import ipaddress
import hashlib
import pathlib
import ssl
import sys


def provision(host, cert, out, platform):
    ip = ipaddress.IPv4Address(host)
    if not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8",
                                                        "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Private IPv4-Adresse von B1 erforderlich")
    ca = pathlib.Path(cert).read_text(encoding="ascii").strip()
    if ca.count("-----BEGIN") != 1 or not ca.startswith("-----BEGIN CERTIFICATE-----") or not ca.endswith("-----END CERTIFICATE-----"):
        raise ValueError("Nur das öffentliche CA-Zertifikat verwenden")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(cadata=ca)
    if ctx.cert_store_stats()["x509_ca"] != 1:
        raise ValueError("CA-Zertifikat fehlt")
    station = "jarvis-" + hashlib.sha256((ca+"\n").encode("ascii")).hexdigest()[:16] + ".local"
    path = pathlib.Path(out)
    if platform == "android":
        (path/"res/raw/b1ca.crt").write_text(ca+"\n")
        (path/"Station.java").write_text(
            'package de.b1home.terminal; final class Station {\n'
            f'  static final String HOST="{station}", FALLBACK="{ip}";\n'
            '  static final String AUTHORITY=HOST+":8843", ORIGIN="https://"+AUTHORITY;\n}\n')
    elif platform == "esp32":
        (path/"station.local.h").write_text(
            f'#pragma once\n#define B1_HOST "{station}"\n#define B1_INITIAL_IP "{ip}"\n'
            f'static const char B1_CA[] = R"cert({ca}\n)cert";\n')
    else:
        raise ValueError("Unbekanntes Terminal")


if __name__ == "__main__":
    provision(*sys.argv[1:])
