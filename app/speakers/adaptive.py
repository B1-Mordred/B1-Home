"""Bounded local comparisons. Persist no audio, words, decoder groups or dialogue content."""
from contextvars import ContextVar
from dataclasses import dataclass, field
import hmac
import json
from statistics import median
import time

from . import experiment, inputs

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
    """Only equivalence classes for this one utterance. Zero means unusable."""
    if not isinstance(data, dict) or set(data) != {"revision", "critical", "models"}:
        raise ValueError()
    models=data["models"]
    if (type(data["critical"]) is not bool or not isinstance(models, dict)
            or not models.keys() <= set(experiment.MODELS) or len(models)<2):
        raise ValueError()
    for item in models.values():
        if (not isinstance(item,dict) or set(item)!={"group","ms"}
                or type(item["group"]) is not int or not 0<=item["group"]<=len(models)
                or type(item["ms"]) is not int or not 0<=item["ms"]<=60000):
            raise ValueError()
    return revision(data["revision"]), data["critical"], models


@dataclass
class Evidence:
    version: str = ""
    samples: dict = field(default_factory=dict)
    winner: str = ""
    reason: str = ""
    pending: str = ""
    recent: list = field(default_factory=list)
    legacy: bool = False

    def reset(self, reason):
        self.samples.clear()
        self.winner = self.pending = ""
        self.recent.clear()
        self.reason = reason
        self.legacy = False

    def summary(self, signals=None):
        rows = {}
        for name, samples in self.samples.items():
            n = len(samples)
            hits = sum(s[0] for s in samples)
            critical = sum(s[1] for s in samples)
            times = sorted(s[2] for s in samples)
            ms = round(median(times))
            ready = (not self.legacy and n == WINDOW and hits >= 11 and not critical
                     and times[-1] <= 4000)
            score = None
            if not self.legacy:
                pace = median(s[3] for s in samples)
                stable = 100 * sum(s[4] and s[2]<=4000 for s in samples)/n
                score = experiment.rating(speed=pace, stable=stable, **(signals or {}).get(name,{}))
            rows[name] = dict(count=n, passed=hits, missed=critical, median=ms,
                              ready=ready, score=score, legacy=self.legacy)
        return rows

    def observe(self, sample, selected, failure, elapsed, unclear, signals=None):
        version, critical, models = sample
        if self.legacy or self.version and self.version != version:
            self.reset(REASONS[7])
            selected = failure = ""
            signals = None
        self.version = version
        groups = [m["group"] for m in models.values()]
        disputed = 0 in groups or len(set(groups)) != 1
        if selected:
            if not failure and (selected not in models or disputed):
                failure=REASONS[1] if disputed else REASONS[2]
            self.recent = (self.recent + [[elapsed > 4000, unclear]])[-3:]
            if not failure and len(self.recent) == 3:
                if all(s[0] for s in self.recent):
                    failure = REASONS[3]
                elif sum(s[1] for s in self.recent) >= 2:
                    failure = REASONS[4]
            if failure:
                self.reset(failure)
                return
        fastest = min((m["ms"] for m in models.values() if m["group"]), default=0)
        for name, item in models.items():
            group = item["group"]
            # In a split pair neither decoder is presumed correct. A critical
            # dispute holds the entire comparison, including the majority.
            supported = bool(group) and groups.count(group)>=2
            point = [supported, critical and disputed, item["ms"],
                     experiment.speed(item["ms"], fastest) if group else 0, bool(group)]
            self.samples[name] = (self.samples.get(name, []) + [point])[-WINDOW:]
        stats = self.summary(signals)
        ready = [n for n, s in stats.items() if s["ready"] and n in models]
        if self.winner and self.winner not in ready:
            self.reset(REASONS[8])
            return
        # A near tie keeps the current route. No decoder has a fixed tie-break.
        def rank(n):
            return stats[n]["passed"], stats[n]["score"]
        leaders = [n for n in ready if rank(n)==max(map(rank, ready))]
        best = leaders[0] if len(leaders)==1 else self.winner if self.winner in leaders else ""
        if not self.winner or best == self.pending:
            self.winner = best
            self.pending = ""
            if best:
                self.reason = ""
        else:
            self.pending = best if best != self.winner else ""

    def dump(self):
        return json.dumps([self.version, self.samples, self.winner, REASONS.index(self.reason),
                           self.pending, self.recent, 2], separators=(",", ":"), allow_nan=False)

    @classmethod
    def load(cls, raw):
        if not isinstance(raw, str) or len(raw)>4096:
            raise ValueError()
        payload = json.loads(raw)
        if not isinstance(payload,list) or len(payload) not in (6,7):
            raise ValueError()
        legacy = len(payload)==6
        if not legacy and (type(payload[6]) is not int or payload[6]!=2):
            raise ValueError()
        version, rows, winner, reason, pending, recent = payload[:6]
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
            for point in batch:
                if not isinstance(point,list) or len(point)!=(4 if legacy else 5):
                    raise ValueError()
                ok, critical, ms, pace = point[:4]
                if (type(ok) is not bool or type(critical) is not bool or
                        type(ms) is not int or not 0<=ms<=60000 or type(pace) is not int or
                        not 0<=pace<=(60000 if legacy else 100)):
                    raise ValueError()
                if legacy:
                    point[1] = critical and not ok
                elif type(point[4]) is not bool or ok and not point[4]:
                    raise ValueError()
        state = cls(revision(version), rows, winner, REASONS[reason], pending, recent, legacy)
        if legacy:
            if winner and not rows:
                raise ValueError()
            # Preserve the previous counts for inspection until the first new
            # comparison. Never authorize today's choice using a Whisper label.
            state.winner=state.pending=""
            state.recent.clear()
            state.reason=REASONS[7]
        elif any(name and not state.summary().get(name,{}).get("ready")
                 for name in (winner,pending)):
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
