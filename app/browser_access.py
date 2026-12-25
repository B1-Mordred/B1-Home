"""Local owner browser pairing. Only the B1 console can approve a pending browser."""
import hmac
from pathlib import Path
import re
import secrets
import sys
import time

from . import storage
from .common import key

COOKIE = "b1browser"
TTL = 30 * 24 * 3600


class Browsers:
    def __init__(self, base, secret):
        self.secret = secret.encode()
        self.db = storage.connect(base / "browsers.sqlite")
        self.db.execute("""CREATE TABLE IF NOT EXISTS browsers(
            digest TEXT PRIMARY KEY, label TEXT UNIQUE, host TEXT, expires INTEGER, approved INTEGER)""")

    def digest(self, host, token):
        if not re.fullmatch("[a-f0-9]{64}", token):
            return ""
        return hmac.digest(self.secret, (host + "/" + token).encode(), "sha256").hex()

    def request(self, host):
        token = secrets.token_hex(32)
        # This label is displayed on both screens. It is never a credential.
        label = secrets.token_hex(5).upper()
        with self.db:
            self.db.execute("DELETE FROM browsers WHERE expires<=?", (time.time(),))
            if self.db.execute("SELECT COUNT(*) FROM browsers WHERE approved=0").fetchone()[0] >= 8:
                raise ValueError()
            self.db.execute("INSERT INTO browsers VALUES(?,?,?,?,0)",
                            (self.digest(host, token), label, host, int(time.time()) + 120))
        return token, label

    def pending(self):
        return list(self.db.execute("SELECT label,host FROM browsers WHERE approved=0 AND expires>?",
                                    (time.time(),)))

    def approve(self, label):
        with self.db:
            if self.db.execute("""UPDATE browsers SET approved=1,expires=?
                    WHERE label=? AND approved=0 AND expires>?""",
                    (int(time.time()) + TTL, label, time.time())).rowcount != 1:
                raise ValueError()

    def state(self, digest):
        return self.db.execute("SELECT approved FROM browsers WHERE digest=? AND expires>?",
                               (digest, time.time())).fetchone()

    def valid(self, digest):
        return self.state(digest) == (1,)

    def revoke(self, digest):
        with self.db:
            self.db.execute("DELETE FROM browsers WHERE digest=?", (digest,))

    def forget(self):
        with self.db:
            self.db.execute("DELETE FROM browsers")


def main():
    browsers = Browsers(Path("/state"), key("login"))
    try:
        if sys.argv[1:] == ["forget"]:
            browsers.forget()
            print("Alle Browserfreigaben widerrufen.")
            return
        if sys.argv[1:] != ["trust"] or not sys.stdin.isatty():
            raise SystemExit("Freigabe direkt am lokalen Terminal erforderlich.")
        for label, host in browsers.pending():
            print(f"Lokalen Browser für 30 Tage als Eigentümer freigeben? {host} · {label}")
            if input("Nur bei identischer Anzeige im eigenen Browser mit ja bestätigen. ").strip() == "ja":
                try:
                    browsers.approve(label)
                except ValueError:
                    raise SystemExit("Anfrage abgelaufen.")
                print("Browser freigegeben.")
                return
        print("Keine Anfrage bestätigt. Zuerst im Browser „Ohne Code verbinden“ öffnen.")
    finally:
        browsers.db.close()


if __name__ == "__main__":
    main()
