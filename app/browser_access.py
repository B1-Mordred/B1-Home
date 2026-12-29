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
DEVICE_COOKIE = "b1control"
LEARNING_COOKIE = "b1learning"
LEARNING_TTL = 365 * 24 * 3600


class Browsers:
    def __init__(self, base, secret):
        self.secret = secret.encode()
        self.db = storage.connect(base / "browsers.sqlite")
        self.db.execute("""CREATE TABLE IF NOT EXISTS browsers(
            digest TEXT PRIMARY KEY, label TEXT UNIQUE, host TEXT, expires INTEGER, approved INTEGER)""")
        # Like browser pairing, these grants must stay out of memory backups.
        # No project names, dialogue contents, raw cookies or login privileges.
        self.db.execute("""CREATE TABLE IF NOT EXISTS learning(
            browser TEXT, scope TEXT, grant TEXT, PRIMARY KEY(browser,scope))""")

        # No login right. Keep operations, users and projects out of exported memories.
        # SQLCipher under /state. Only opaque project/instance bindings, never
        # part of the exportable project database or a memory restore.
        self.db.execute("""CREATE TABLE IF NOT EXISTS shelly_credentials(
            scope TEXT NOT NULL, binding TEXT NOT NULL, password TEXT NOT NULL,
            PRIMARY KEY(scope,binding))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS device_permissions(
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, binding TEXT NOT NULL,
            channel TEXT NOT NULL, subject TEXT NOT NULL, expires INTEGER NOT NULL,
            UNIQUE(scope, binding, channel, subject))""")

    def controller(self, host, token):
        if not re.fullmatch("[a-f0-9]{64}", token):
            return ""
        return hmac.digest(self.secret, ("control/" + host + "/" + token).encode(), "sha256").hex()

    def _learning_key(self, domain, value):
        return hmac.digest(self.secret, ("learning/" + domain + "/" + value).encode(), "sha256").hex()

    def learning_id(self, host, token):
        if not re.fullmatch("[a-f0-9]{64}", token):
            return ""
        return self._learning_key("browser", host + "/" + token)

    def remembers(self, browser, project, run):
        return bool(browser and run and self.db.execute(
            "SELECT 1 FROM learning WHERE browser=? AND scope=? AND grant=?",
            (browser, self._learning_key("scope", project), self._learning_key("run", run))).fetchone())

    def has_learning(self, *, browser=None, project=None):
        if browser:
            return bool(self.db.execute("SELECT 1 FROM learning WHERE browser=?", (browser,)).fetchone())
        return bool(project and self.db.execute("SELECT 1 FROM learning WHERE scope=?",
                                               (self._learning_key("scope", project),)).fetchone())

    def remember(self, browser, project, run):
        if not browser or not run:
            raise ValueError()
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO learning VALUES(?,?,?)",
                            (browser, self._learning_key("scope", project), self._learning_key("run", run)))

    def forget_learning(self, *, browser=None, project=None):
        scope = self._learning_key("scope", project) if project is not None else None
        with self.db:
            self.db.execute("""DELETE FROM learning WHERE (? IS NULL OR browser=?)
                            AND (? IS NULL OR scope=?)""", (browser, browser, scope, scope))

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
            self.db.execute("DELETE FROM learning")
            self.db.execute("DELETE FROM device_permissions WHERE channel='browser'")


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
