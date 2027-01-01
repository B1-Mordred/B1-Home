"""Owner-managed, project-local voiceprints. No audio, words or names outside the vault."""

from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets
import time

import numpy as np

from .. import authority, storage
from . import inputs
from .model import COMMAND_FRAMES, DIM, FOLLOW_FRAMES, FOLLOW_MODEL, MODEL, PUBLIC_FRAMES, PUBLIC_MODEL, unit

ROLES = {"guest": 2, "family": 3, "admin": 4}
ACTIONS = {"timer": 2, "card": 3, "ptz": 4, "light": 4}
RIGHTS = {
    **ACTIONS, "tuya": 3, "shelly": 3, "wled": 2, "cinema": 3,
    "context": 2, "expression": 2, "location": 3, "research": 3, "autoWeb": 3, "manualWeb": 3,
    "calendar": 3, "tasks": 3, "files": 3, "scene": 3, "reports": 3,
    "initiative": 3, "delegation": 3, "partner": 3, "settings": 4, "duplex": 3, "nodes": 3, "adapterRead": 3,
    "inventory": 3, "booking": 4, "world": 3, "vacuum": 3, "semantic": 3, "preferences": 3, "refine": 3,
    "extended": 3, "handoff": 3, "deep": 2, "summary": 3,
}
REQUIRES = {
    "settings": "partner", "booking": "inventory", "adapterRead": "nodes",
    "preferences": "context", "extended": "context", "handoff": "context",
    "autoWeb": "research", "manualWeb": "research", "summary": "research", "refine": "research",
}
ALPHABET = "Sonne Winter Garten Morgen Apfel Wasser Blume Himmel Tasche Feder Fenster Wolke Kaffee Regen Brille Sommer".split()
MATCH = 0.56
MARGIN = 0.10
SCHEMA = """
PRAGMA secure_delete=ON;
CREATE TABLE IF NOT EXISTS profiles(
 id TEXT PRIMARY KEY,project TEXT NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL,
 model TEXT NOT NULL,reference BLOB NOT NULL,
 UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS replay(id TEXT,digest TEXT PRIMARY KEY,expires INTEGER);
CREATE TABLE IF NOT EXISTS protection(slot INTEGER PRIMARY KEY,secret BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS voice_rights(id TEXT PRIMARY KEY,rights TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS personal_codes(
 id TEXT PRIMARY KEY, salt BLOB NOT NULL, verifier BLOB NOT NULL, revision TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_inputs(project TEXT PRIMARY KEY,names TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_browser(
 slot INTEGER PRIMARY KEY CHECK(slot=1),project TEXT NOT NULL,epoch INTEGER NOT NULL,model TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_preferences(
 id TEXT,source TEXT,kind TEXT,value TEXT,PRIMARY KEY(id,source,kind));
CREATE TABLE IF NOT EXISTS voice_optimization(
 id TEXT PRIMARY KEY,level INTEGER NOT NULL CHECK(level BETWEEN 0 AND 4));
CREATE TABLE IF NOT EXISTS voice_evidence(
 id TEXT NOT NULL,input BLOB NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('browser','cam','device','term')),
 epoch INTEGER NOT NULL,updated INTEGER NOT NULL,data TEXT NOT NULL,PRIMARY KEY(id,input));
CREATE TABLE IF NOT EXISTS station(slot INTEGER PRIMARY KEY,grant_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS face_reference(id TEXT PRIMARY KEY,model TEXT NOT NULL,reference BLOB NOT NULL);
"""


def phrase():
    return " ".join(secrets.SystemRandom().sample(ALPHABET, 5))


def normal(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def details(data):
    """Validate a complete personal policy. The client never supplies transport privileges."""
    name, role = data.get("name"), data.get("role")
    level = authority.level(data.get("level"))
    rights = data.get("rights", [])
    faces = inputs.validate(data.get("faceDevices", []))
    if (not isinstance(name, str) or not re.fullmatch(r"[\w -]{1,36}", name)
            or name != name.strip() or not isinstance(role, str) or role not in ROLES or level > ROLES[role]
            or "sources" in data or "channels" in data
            or not isinstance(rights, list) or len(rights) > len(RIGHTS)
            or any(not isinstance(k, str) or k not in RIGHTS or level < RIGHTS[k] for k in rights)
            or len(set(rights)) != len(rights)
            or "manualWeb" in rights and "autoWeb" in rights
            or any(key in rights and dep not in rights for key, dep in REQUIRES.items())
            or any(not k.startswith("cam/") for k in faces)):
        raise ValueError()
    return name, role, dict(level=level, rights=sorted(rights), faceDevices=faces)


def stored_policy(name, role, policy):
    """Eligible pre-WLED profiles inherit the default until their first explicit choice."""
    result = details(dict(policy, name=name, role=role))
    valid = result[2]
    if not policy.get("wledSet") and not policy.get("review") and valid["level"] >= RIGHTS["wled"]:
        valid["rights"] = sorted(set(valid["rights"]) | {"wled"})
    return result


@dataclass(frozen=True)
class Person:
    ident: str
    name: str
    role: str
    level: int
    reference: np.ndarray
    rights: tuple
    face_devices: tuple
    review: bool
    direct: tuple = ()
    direct_epoch: int = -1


def _legacy(role, levels, grants):
    """Use the common permissions of active inputs. Never union conflicting grants."""
    if (not isinstance(levels, dict) or not isinstance(grants, dict)
            or not grants.keys() <= levels.keys()):
        raise ValueError()
    active = {k for k in inputs.validate(list(levels)) if authority.level(levels[k])}
    level = min([ROLES[role], *(levels[k] for k in active)]) if active else 0
    selections = []
    faces = []
    review = len({levels[k] for k in active}) > 1
    for k in sorted(active):
        old = grants.get(k, [])
        if not isinstance(old, list) or not all(isinstance(v, str) for v in old):
            raise ValueError()
        if "pair" in old:
            if not k.startswith("cam/"):
                raise ValueError()
            faces.append(k)
        choices = set(old) & RIGHTS.keys()
        if set(old) - choices - {"pair"}:
            review = True  # Retired offline0…3 flags or unknown rights.
        selections.append(choices)
    common = set.intersection(*selections) if selections else set()
    review |= any(v != common for v in selections)
    # These four operations used to be implicit at the corresponding level.
    if any(not k.startswith("term/") for k in active):
        common.update(ACTIONS)
        if not any(k.startswith("cam/") for k in active):
            common.discard("ptz")
    # Never activate a previously ineffective legacy grant after lowering this minimum.
    if level < 3:
        common.discard("deep")
    common = {k for k in common if RIGHTS[k] <= level}
    common = {k for k in common if k not in REQUIRES or REQUIRES[k] in common}
    return active, dict(level=level, rights=sorted(common), faceDevices=faces, review=review)


def migrate(db):
    """Replace legacy ACLs once, inside the encrypted vault, without touching voiceprints."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DROP TABLE IF EXISTS browser_mics")
        if "sources" not in {row[1] for row in db.execute("PRAGMA table_info(profiles)")}:
            return
        rows = db.execute("""SELECT p.id,project,role,sources,r.rights FROM profiles p
            LEFT JOIN voice_rights r ON r.id=p.id""").fetchall()
        admissions = {}
        for ident, project, role, sources, grants in rows:
            active, policy = _legacy(role, json.loads(sources), json.loads(grants or "{}"))
            admissions.setdefault(project, []).append((ident, active, policy))
        for project, group in admissions.items():
            enabled = [names for _, names, _ in group if names]
            shared = set.intersection(*enabled) if enabled else set()
            inputs.save(db, project, sorted(shared))
            for ident, names, policy in group:
                policy["review"] |= bool(names and names != shared)
                db.execute("INSERT OR REPLACE INTO voice_rights VALUES(?,?)", (ident, json.dumps(policy)))
                if "preferences" not in policy["rights"]:
                    db.execute("DELETE FROM voice_preferences WHERE id=?", (ident,))
                if not policy["faceDevices"]:
                    db.execute("DELETE FROM face_reference WHERE id=?", (ident,))
        db.execute("ALTER TABLE profiles DROP COLUMN sources")
        # Old unattended sessions were approved under a different access model.
        db.execute("DELETE FROM station")
        inputs.forget_browser(db)


def measurement(data, enroll=False):
    if (data["model"] != MODEL or type(data["frames"]) is not int
            or data["frames"] < (85 if enroll else COMMAND_FRAMES) or len(data["segments"]) > 16):
        raise ValueError()
    return unit(data["vector"]), [unit(x) for x in data["segments"]]


class Vault:
    def __init__(self, base, master=None):
        self.db = storage.connect(base / "speakers.sqlite", master=master)
        self.db.executescript(SCHEMA)
        try:
            migrate(self.db)
        except Exception:
            self.db.close()
            raise
        self.protected = bool(self.db.execute("SELECT 1 FROM protection").fetchone())

    def profiles(self, p):
        for i, name, role, model, raw, rights in self.db.execute(
            """SELECT p.id,name,role,model,reference,r.rights FROM profiles p
               LEFT JOIN voice_rights r ON r.id=p.id WHERE p.project=? ORDER BY name""",
            (p,),
        ):
            if model != MODEL or len(raw) != 3 * DIM * 4:
                raise ValueError()
            policy = json.loads(rights)
            _, _, valid = stored_policy(name, role, policy)
            grant = policy.get("direct")
            if not (isinstance(grant, dict) and grant.get("project") == p
                    and type(grant.get("epoch")) is int and isinstance(grant.get("rights"), list)
                    and all(isinstance(r, str) and r in valid["rights"] for r in grant["rights"])):
                grant = {}
            yield Person(i, name, role, valid["level"], np.frombuffer(raw, "<f4").reshape((3, DIM)),
                         tuple(valid["rights"]), tuple(valid["faceDevices"]), bool(policy.get("review")),
                         tuple(grant.get("rights", ())), grant.get("epoch", -1))

    def forget_station(self, project):
        # The single restart slot belongs to the project that confirmed it.
        row = self.db.execute("SELECT grant_json FROM station WHERE slot=1").fetchone()
        if row:
            cfg = json.loads(row[0])
            if not isinstance(cfg, dict) or not isinstance(cfg.get("project"), str):
                raise ValueError()
            if cfg["project"] == project:
                self.db.execute("DELETE FROM station WHERE slot=1")

    def enroll(self, p, details, rows):
        # Enrollment requires three independently prompted consistent samples.
        name, role, policy = details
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
                "INSERT INTO profiles(id,project,name,role,model,reference) VALUES(?,?,?,?,?,?)",
                (ident, p, name, role, MODEL, refs.astype("<f4").tobytes()),
            )
            self.db.execute(
                "INSERT INTO voice_rights VALUES(?,?)", (ident, json.dumps(dict(policy, wledSet=True)))
            )
            self.forget_station(p)
            inputs.forget_browser(self.db, p)
        self.protected = True
        return ident

    def change(self, p, ident, fields=None):
        """Return whether the personal policy changed, independent of order and display name."""
        changed = True
        with self.db:
            if fields is None:
                cur = self.db.execute("DELETE FROM profiles WHERE project=? AND id=?", (p, ident))
                self.db.execute("DELETE FROM replay WHERE id=?", (ident,))
                self.db.execute("DELETE FROM voice_rights WHERE id=?", (ident,))
                if not self.db.execute("SELECT 1 FROM profiles WHERE project=?", (p,)).fetchone():
                    self.db.execute("DELETE FROM voice_inputs WHERE project=?", (p,))
            else:
                name, role, policy = fields
                previous = self.db.execute(
                    """SELECT name,role,rights FROM profiles JOIN voice_rights USING(id)
                       WHERE project=? AND id=?""", (p, ident)
                ).fetchone()
                if previous:
                    original = json.loads(previous[2])
                    old = stored_policy(previous[0], previous[1], original)
                    changed = old[1:] != fields[1:]
                    if not changed and "direct" in original and not original.get("review"):
                        policy = dict(policy, direct=original["direct"])
                cur = self.db.execute(
                    "UPDATE profiles SET name=?,role=? WHERE project=? AND id=?",
                    (name, role, p, ident),
                )
                self.db.execute(
                    "INSERT OR REPLACE INTO voice_rights VALUES(?,?)",
                    (ident, json.dumps(dict(policy, wledSet=True))),
                )
            if cur.rowcount != 1:
                raise ValueError()
            if fields is None or "preferences" not in policy["rights"]:
                self.db.execute("DELETE FROM voice_preferences WHERE id=?", (ident,))
            if fields is None or not policy["faceDevices"]:
                self.db.execute("DELETE FROM face_reference WHERE id=?", (ident,))
            self.forget_station(p)
            if changed:
                self.db.execute("DELETE FROM personal_codes WHERE id=?", (ident,))
                self.db.execute("DELETE FROM voice_evidence WHERE id=?", (ident,))
                if fields is None:
                    self.db.execute("DELETE FROM voice_optimization WHERE id=?", (ident,))
                else:
                    # Preserve a deliberate opt-out across policy changes.
                    self.db.execute("UPDATE voice_optimization SET level=2 WHERE id=? AND level>2", (ident,))
                inputs.forget_browser(self.db, p)
        return changed

    def erase(self, p):
        for person in list(self.profiles(p)):
            self.change(p, person.ident)
        with self.db:
            self.db.execute("DELETE FROM voice_inputs WHERE project=?", (p,))
            inputs.forget_browser(self.db, p)

    def protect(self):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO protection VALUES(1,?)", (secrets.token_bytes(32),))
        self.protected = True

    def disable(self):
        if self.db.execute("SELECT 1 FROM profiles").fetchone():
            raise ValueError()
        with self.db:
            self.db.execute("DELETE FROM voice_optimization")
            self.db.execute("DELETE FROM voice_evidence")
            self.db.execute("DELETE FROM protection")
            self.db.execute("DELETE FROM replay")
            inputs.forget_browser(self.db)
        self.protected = False

    def identify(self, p, data, *, observation=None):
        return self._match(p, *measurement(data), observation=observation)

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
        return bool(person and person.level >= 1 and self.fresh(person.ident, raw))

    def _match(self, p, vector, segments, *, observation=None):
        def reject(reason):
            if observation is not None:
                observation["reason"]=reason
            return None
        # Compare *all* enrolled people before considering any permissions.
        ranking = []
        for person in self.profiles(p):
            center = unit(person.reference.mean(0))
            ranking.append((float(center @ vector), person, center))
        ranking.sort(key=lambda hit: hit[0], reverse=True)
        if not ranking or ranking[0][0] < MATCH:
            return reject("threshold" if ranking else "no_profile")
        score, person, center = ranking[0]
        if len(ranking) > 1 and score - ranking[1][0] < MARGIN:
            return reject("ambiguous")
        if sum(person.reference @ vector >= 0.40) < 2:
            return reject("references")
        if any(
            center @ v < 0.37 or any((other @ v) + 0.04 > center @ v for _, _, other in ranking[1:])
            for v in segments
        ):
            return reject("segments")
        if observation is not None:
            observation.update(similarity=round(score,4), threshold=MATCH, minimumMargin=MARGIN,
                margin=round(score-ranking[1][0],4) if len(ranking)>1 else None)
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
