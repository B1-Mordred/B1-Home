"""Owner-managed, project-local voiceprints. No audio, words or names outside the vault."""

from dataclasses import dataclass, field
import hashlib
import hmac
import json
import re
import secrets
import time

import numpy as np

from .. import authority, storage
from .model import COMMAND_FRAMES, DIM, FOLLOW_FRAMES, FOLLOW_MODEL, MODEL, PUBLIC_FRAMES, PUBLIC_MODEL, unit

ROLES = {"guest": 2, "family": 3, "admin": 4}
RIGHTS = {"context": 2, "research": 3, "calendar": 3, "tasks": 3, "files": 3, "scene": 3, "pair": 3, "reports": 3, "initiative": 3, "delegation": 3,"partner":3,"duplex":3,"nodes":3,"world":3,"vacuum":3}
RIGHTS.update(semantic=3, preferences=3, refine=3, extended=3, handoff=3, deep=3, summary=3, autoWeb=4, expression=2)
RIGHTS.update({f"offline{i}": 3 for i in range(4)})
REQUIRES = {"refine": "research", "preferences": "context", "extended": "context", "handoff": "context", "autoWeb": "research",
            "summary": "research", **{f"offline{i}": "research" for i in range(4)}}
TERMINAL_RIGHTS = {"refine", "semantic", "world", "research", "context", "handoff", "summary", "autoWeb", "expression"}
ALPHABET = "Sonne Winter Garten Morgen Apfel Wasser Blume Himmel Tasche Feder Fenster Wolke Kaffee Regen Brille Sommer".split()
MATCH = 0.56
MARGIN = 0.10
SCHEMA = """
PRAGMA secure_delete=ON;
CREATE TABLE IF NOT EXISTS profiles(
 id TEXT PRIMARY KEY,project TEXT NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL,
 sources TEXT NOT NULL,model TEXT NOT NULL,reference BLOB NOT NULL,
 UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS replay(id TEXT,digest TEXT PRIMARY KEY,expires INTEGER);
CREATE TABLE IF NOT EXISTS protection(slot INTEGER PRIMARY KEY,secret BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS voice_rights(id TEXT PRIMARY KEY,rights TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_preferences(
 id TEXT,source TEXT,kind TEXT,value TEXT,PRIMARY KEY(id,source,kind));
CREATE TABLE IF NOT EXISTS station(slot INTEGER PRIMARY KEY,grant_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS face_reference(id TEXT PRIMARY KEY,model TEXT NOT NULL,reference BLOB NOT NULL);
"""


def phrase():
    return " ".join(secrets.SystemRandom().sample(ALPHABET, 5))


def normal(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def details(data):
    name, role, sources = data["name"], data["role"], data["sources"]
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[\w -]{1,36}", name)
        or name != name.strip()
        or role not in ROLES
        or not isinstance(sources, dict)
        or not 1 <= len(sources) <= 18
    ):
        raise ValueError()
    for k, n in sources.items():
        if (
            not re.fullmatch(r"browser|device|cam/[a-z][a-z0-9_-]{0,30}|term/[a-z][a-z0-9_-]{0,22}", k)
            or authority.level(n) > ROLES[role]
        ):
            raise ValueError()
    rights = data.get("rights", {})
    if not isinstance(rights, dict) or not rights.keys() <= sources.keys():
        raise ValueError()
    for source, choices in rights.items():
        if (
            not isinstance(choices, list)
            or len(choices) > len(RIGHTS)
            or any(
                not isinstance(key, str) or key not in RIGHTS or sources[source] < RIGHTS[key]
                for key in choices
            )
        ):
            raise ValueError()
        if any(key in choices and dep not in choices for key, dep in REQUIRES.items()):
            raise ValueError()
        if source != "browser" and any(k.startswith("offline") for k in choices):
            raise ValueError()
        if source.startswith("term/"):
            if set(choices) - TERMINAL_RIGHTS or (
                "context" in choices and not {"handoff", "research"}.intersection(choices)
            ):
                raise ValueError()
        if ("pair" in choices or "reports" in choices) and not source.startswith("cam/"):
            raise ValueError()
    return name, role, sources, rights


@dataclass(frozen=True)
class Person:
    ident: str
    name: str
    role: str
    sources: dict
    reference: np.ndarray
    rights: dict = field(default_factory=dict)

    def cap(self, source):
        return min(ROLES[self.role], authority.level(self.sources.get(source, 0)))


def measurement(data, enroll=False):
    if (data["model"] != MODEL or type(data["frames"]) is not int
            or data["frames"] < (85 if enroll else COMMAND_FRAMES) or len(data["segments"]) > 16):
        raise ValueError()
    return unit(data["vector"]), [unit(x) for x in data["segments"]]


class Vault:
    def __init__(self, base, master=None):
        self.db = storage.connect(base / "speakers.sqlite", master=master)
        self.db.executescript(SCHEMA)
        self.protected = bool(self.db.execute("SELECT 1 FROM protection").fetchone())

    def profiles(self, p):
        for i, name, role, sources, model, raw, rights in self.db.execute(
            """SELECT p.id,name,role,sources,model,reference,r.rights FROM profiles p
               LEFT JOIN voice_rights r ON r.id=p.id WHERE p.project=? ORDER BY name""",
            (p,),
        ):
            if model != MODEL or len(raw) != 3 * DIM * 4:
                raise ValueError()
            yield Person(
                i,
                name,
                role,
                json.loads(sources),
                np.frombuffer(raw, "<f4").reshape((3, DIM)),
                json.loads(rights or "{}"),
            )

    def enroll(self, p, details, rows):
        # Enrollment requires three independently prompted consistent samples.
        name, role, sources, *rights = details
        refs = np.stack([unit(x) for x in rows])
        if refs.shape != (3, DIM) or np.min(refs @ refs.T) < 0.42:
            raise ValueError()
        others = list(self.profiles(p))
        if len(others) >= 16 or any(
            a.name.casefold() == name.casefold()
            or float(unit(a.reference.mean(0)) @ unit(refs.mean(0))) > 0.50
            for a in others
        ):
            raise ValueError()
        ident = secrets.token_hex(16)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO protection VALUES(1,?)", (secrets.token_bytes(32),))
            self.db.execute(
                "INSERT INTO profiles VALUES(?,?,?,?,?,?,?)",
                (ident, p, name, role, json.dumps(sources), MODEL, refs.astype("<f4").tobytes()),
            )
            self.db.execute(
                "INSERT INTO voice_rights VALUES(?,?)", (ident, json.dumps(rights[0] if rights else {}))
            )
            self.db.execute("DELETE FROM station")
        self.protected = True
        return ident

    def change(self, p, ident, fields=None):
        with self.db:
            if fields is None:
                cur = self.db.execute("DELETE FROM profiles WHERE project=? AND id=?", (p, ident))
                self.db.execute("DELETE FROM replay WHERE id=?", (ident,))
                self.db.execute("DELETE FROM voice_rights WHERE id=?", (ident,))
            else:
                name, role, sources, *rights = fields
                cur = self.db.execute(
                    "UPDATE profiles SET name=?,role=?,sources=? WHERE project=? AND id=?",
                    (name, role, json.dumps(sources), p, ident),
                )
                self.db.execute(
                    "INSERT OR REPLACE INTO voice_rights VALUES(?,?)",
                    (ident, json.dumps(rights[0] if rights else {})),
                )
            if cur.rowcount != 1:
                raise ValueError()
            retained = set() if fields is None else {k for k, v in (rights[0] if rights else {}).items() if "preferences" in v}
            for src, in self.db.execute("SELECT DISTINCT source FROM voice_preferences WHERE id=?", (ident,)).fetchall():
                if src not in retained:
                    self.db.execute("DELETE FROM voice_preferences WHERE id=? AND source=?", (ident,src))
            if fields is None or not any("pair" in row for row in (rights[0] if rights else {}).values()):
                self.db.execute("DELETE FROM face_reference WHERE id=?", (ident,))
            self.db.execute("DELETE FROM station")

    def erase(self, p):
        for person in list(self.profiles(p)):
            self.change(p, person.ident)

    def protect(self):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO protection VALUES(1,?)", (secrets.token_bytes(32),))
        self.protected = True

    def disable(self):
        if self.db.execute("SELECT 1 FROM profiles").fetchone():
            raise ValueError()
        with self.db:
            self.db.execute("DELETE FROM protection")
            self.db.execute("DELETE FROM replay")
        self.protected = False

    def identify(self, p, data):
        return self._match(p, *measurement(data))

    def follow_match(self, p, data, expected):
        if (data["model"] != FOLLOW_MODEL or type(data["frames"]) is not int
                or not FOLLOW_FRAMES <= data["frames"] < COMMAND_FRAMES):
            raise ValueError()
        person = self._match(p, unit(data["vector"]), ())
        if not person or person.ident != expected:
            raise ValueError()
        return person

    def claim_public_browser(self, p, data, raw):
        """Only answer a public phrase. Never expose a Person to the command path."""
        if (data["model"] != PUBLIC_MODEL or type(data["frames"]) is not int
                or not PUBLIC_FRAMES <= data["frames"] < COMMAND_FRAMES):
            raise ValueError()
        person = self._match(p, unit(data["vector"]), ())
        return bool(person and person.cap("browser") >= 1 and self.fresh(person.ident, raw))

    def _match(self, p, vector, segments):
        # Compare *all* enrolled people before considering a channel's access rights.
        ranking = []
        for person in self.profiles(p):
            center = unit(person.reference.mean(0))
            ranking.append((float(center @ vector), person, center))
        ranking.sort(key=lambda hit: hit[0], reverse=True)
        if not ranking or ranking[0][0] < MATCH:
            return None
        score, person, center = ranking[0]
        if len(ranking) > 1 and score - ranking[1][0] < MARGIN:
            return None
        if sum(person.reference @ vector >= 0.40) < 2:
            return None
        if any(
            center @ v < 0.37 or any((other @ v) + 0.04 > center @ v for _, _, other in ranking[1:])
            for v in segments
        ):
            return None
        return person

    def fresh(self, ident, raw):
        # A keyed exact-match stamp survives a service restart. No reusable audio is stored.
        secret = self.db.execute("SELECT secret FROM protection").fetchone()[0]
        digest = hmac.digest(secret, raw, hashlib.sha256)
        now = int(time.time())
        with self.db:
            self.db.execute("DELETE FROM replay WHERE expires<=?", (now,))
            cur = self.db.execute(
                "INSERT OR IGNORE INTO replay VALUES(?,?,?)", (ident, digest, now + 86400)
            )
            self.db.execute(
                "DELETE FROM replay WHERE rowid IN (SELECT rowid FROM replay ORDER BY rowid DESC LIMIT -1 OFFSET 2048)"
            )
        return cur.rowcount == 1
