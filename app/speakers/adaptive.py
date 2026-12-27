"""Bounded paired observations in the encrypted voice vault. Never store transcripts."""
from contextvars import ContextVar
from dataclasses import dataclass, field
import hmac
import json
from statistics import median
import time

from . import experiment, inputs

# Passed only to the internal worker request of the current authenticated turn.
REQUEST = ContextVar("speech_comparison", default=None)
HEADER = "X-B1-ASR-Compare"
WINDOW = 12
RETENTION = 30 * 86400
REASONS = ("", "Widersprüchliche Transkripte", "Erkenner nicht verfügbar",
           "Drei langsame Erkennungen", "Wiederholt unklare Sprache", "Mehrere Korrekturen",
           "Sprachdienst ausgefallen", "Modellwechsel · neue Messreihe", "Qualitätsgrenze unterschritten")


def revision(value):
    if not isinstance(value, str) or not inputs.STAMP.fullmatch(value):
        raise ValueError("Unbekannter Modellstand")
    return value


def validate(data):
    """Allow only fixed names, booleans, integer durations and the model digest."""
    if not isinstance(data, dict) or set(data) != {"revision", "critical", "models"}:
        raise ValueError()
    if type(data["critical"]) is not bool:
        raise ValueError()
    models = experiment.validate(data["models"])
    return revision(data["revision"]), data["critical"], models


@dataclass
class Evidence:
    version: str = ""
    samples: dict = field(default_factory=dict)
    winner: str = ""
    reason: str = ""
    pending: str = ""
    # No wall clock timestamps per observation or raw reliability scores.
    recent: list = field(default_factory=list)

    def reset(self, reason):
        self.samples.clear()
        self.winner = self.pending = ""
        self.recent.clear()
        self.reason = reason

    def summary(self):
        rows = {}
        for name, samples in self.samples.items():
            n = len(samples)
            hits = sum(s[0] for s in samples)
            critical = sum(s[1] for s in samples if not s[0])
            ms = round(median(s[2] for s in samples))
            baseline = round(median(s[3] for s in samples))
            ready = (name != "whisper" and n == WINDOW and hits >= 11 and not critical
                     and all(max(s[2], s[3]) <= 4000 for s in samples))
            rows[name] = dict(count=n, passed=hits, missed=critical, median=ms, reference=baseline,
                              ready=ready, faster=ready and baseline-ms >= max(40, baseline*.1))
        return rows

    def observe(self, sample, selected, failure, elapsed, unclear):
        version, critical, models = sample
        if self.version and self.version != version:
            self.reset(REASONS[7])
            selected = failure = ""
        self.version = version
        if selected:
            if (not failure and models["whisper"]["ok"]
                    and any(not item["ok"] for item in models.values())):
                failure=REASONS[1]
            self.recent = (self.recent + [[elapsed > 4000, unclear]])[-3:]
            if not failure and len(self.recent) == 3:
                if all(s[0] for s in self.recent):
                    failure = REASONS[3]
                elif sum(s[1] for s in self.recent) >= 2:
                    failure = REASONS[4]
            if failure:
                self.reset(failure)
                return
        base = models["whisper"]
        if not base["ok"]:
            return
        for name, item in models.items():
            # A row always contains latency on the same utterance for both decoders.
            point = [item["ok"], critical, item["ms"], base["ms"]]
            self.samples[name] = (self.samples.get(name, []) + [point])[-WINDOW:]
        stats = self.summary()
        ready = [n for n, s in stats.items() if s["ready"]]
        faster = [n for n in ready if stats[n]["faster"]]
        best = min(faster, key=lambda n: (-stats[n]["passed"], stats[n]["median"])) if faster else (
            "whisper" if ready else "")
        if self.winner and self.winner != "whisper" and self.winner not in ready:
            self.reset(REASONS[8])
        elif not self.winner or best == self.pending:
            self.winner = best
            self.pending = ""
            if best:
                self.reason = ""
        else:
            # One outlier must not bounce an established route between two models.
            self.pending = best if best != self.winner else ""

    def dump(self):
        return json.dumps([self.version, self.samples, self.winner, REASONS.index(self.reason),
                           self.pending, self.recent], separators=(",", ":"), allow_nan=False)

    @classmethod
    def load(cls, raw):
        if not isinstance(raw, str) or len(raw)>4096:
            raise ValueError()
        version, rows, winner, reason, pending, recent = json.loads(raw)
        allowed = ("", *experiment.MODELS)
        if (winner not in allowed or pending not in allowed or not isinstance(rows, dict)
                or not rows.keys() <= set(experiment.MODELS) or type(reason) is not int
                or not 0 <= reason < len(REASONS) or (winner and reason)
                or not isinstance(recent,list) or len(recent)>3):
            raise ValueError()
        for slow, unclear in recent:
            if type(slow) is not bool or type(unclear) is not bool:
                raise ValueError()
        for batch in rows.values():
            if not isinstance(batch, list) or not 1 <= len(batch) <= WINDOW:
                raise ValueError()
            for ok, critical, ms, baseline in batch:
                if (type(ok) is not bool or type(critical) is not bool or
                        any(type(x) is not int or not 0 <= x <= 60000 for x in (ms,baseline))):
                    raise ValueError()
        state = cls(revision(version), rows, winner, REASONS[reason], pending, recent)
        if winner and not any(s["ready"] and winner in ("whisper",name)
                              for name,s in state.summary().items()):
            raise ValueError()
        return state


class Archive:
    """One local, non-reversible scope per project, voice profile and audio input."""
    def __init__(self, hub):
        self.hub = hub
        self.next_cleanup = 0

    def expire(self, monotonic):
        if monotonic >= self.next_cleanup:
            now=int(time.time())
            with self.db:
                self.db.execute("DELETE FROM voice_evidence WHERE updated<? OR updated>?",(now-RETENTION,now))
            self.next_cleanup=monotonic+3600

    @property
    def db(self):
        return self.hub.vault.db

    def scope(self, key, browser=""):
        project, ident, channel, mic = key
        kind = channel.partition("/")[0]
        if kind == "browser":
            if not mic or not inputs.STAMP.fullmatch(browser):
                return None
            channel = browser  # The same microphone may move between browser slots.
        elif kind == "device":
            channel = self.hub.stations.device or "device"
        elif kind == "cam":
            channel += "/" + self.hub.stations.binding
        elif kind != "term":
            return None
        secret = self.db.execute("SELECT secret FROM protection WHERE slot=1").fetchone()
        if not secret:
            return None
        data = json.dumps(["speech-v1",project,ident,kind,channel]).encode()
        return ident,hmac.digest(secret[0], data, "sha256"),kind

    def clear(self, project, ident=None):
        with self.db:
            self.db.execute("""DELETE FROM voice_evidence WHERE id IN
                (SELECT id FROM profiles WHERE project=? AND (? IS NULL OR id=?))""", (project,ident,ident))

    def rows(self, project, ident, scope=None):
        now = int(time.time())
        epoch = self.hub.front.desk.policy.view(project)["epoch"]
        valid=[]
        with self.db:
            self.db.execute("""DELETE FROM voice_evidence WHERE id=? AND
                            (updated<? OR updated>? OR epoch<>?)""", (ident, now-RETENTION, now, epoch))
            rows = self.db.execute("""SELECT input,kind,data FROM voice_evidence WHERE id=?
                AND (? IS NULL OR input=?) ORDER BY updated DESC""",(ident,scope,scope)).fetchall()
            for token,kind,data in rows:
                try:
                    state = Evidence.load(data)
                except (TypeError, ValueError, RecursionError):
                    self.db.execute("DELETE FROM voice_evidence WHERE id=? AND input=?", (ident,token))
                    continue
                valid.append((kind,state))
        return valid

    def read(self, project, scope):
        if scope:
            for _, state in self.rows(project, scope[0], scope[1]):
                return state
        return Evidence()

    def save(self, project, scope, state):
        if not scope or not state.version:
            return
        epoch = self.hub.front.desk.policy.view(project)["epoch"]
        with self.db:
            self.db.execute("""INSERT OR REPLACE INTO voice_evidence(id,input,kind,epoch,updated,data)
                VALUES(?,?,?,?,?,?)""", (*scope,epoch,int(time.time()),state.dump()))
            self.db.execute("""DELETE FROM voice_evidence WHERE rowid IN
                (SELECT rowid FROM voice_evidence WHERE id=? ORDER BY updated DESC,rowid DESC LIMIT -1 OFFSET 16)""",
                (scope[0],))
