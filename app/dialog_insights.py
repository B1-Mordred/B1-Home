"""Bounded local statistics. The public review contract contains only counters."""
from collections import Counter
import json
import re
from statistics import median

ROUTES = frozenset(("fast", "analysis", "deep", "fallback", "web", "follow", "auto", "local", "room", "desk", "hermes"))
ORDER = ("missing", "speech", "negative", "unclear", "correction", "busy", "slow")
MIN_CASES = 3
SLOW_MS = 4000


def times(values):
    values = sorted(values)
    if not values:
        return {}
    return dict(n=len(values), median=median(values), p95=values[(95*len(values)-1)//100])


def observations(rows):
    """Multiple observations per response are possible. A correction is a weak signal."""
    linked = {r["previous"] for r in rows if r.get("correction") and r.get("previous")}
    for r in rows:
        result = r["outcome"]
        kinds = []
        if result in ("failed", "partial", "empty", "lost", "timeout"):
            kinds.append("missing")
        elif result in ("transcript", "short"):
            kinds.append("speech")
        elif result == "unclear":
            kinds.append("unclear")
        elif result == "busy":
            kinds.append("busy")
        if r.get("rating") == -1:
            kinds.append("negative")
        elif r["id"] in linked and r.get("rating") != 1:
            kinds.append("correction")
        if result == "answered" and r["ms"] > SLOW_MS:
            kinds.append("slow")
        yield r, kinds


def findings(rows):
    groups = Counter((kind, r["source"], r["route"], r["tool"])
                     for r, kinds in observations(rows) for kind in kinds)
    return [dict(kind=k, source=s, route=r, tool=t, n=n)
            for (k, s, r, t), n in sorted(groups.items(), key=lambda x: (
                x[1] < MIN_CASES, ORDER.index(x[0][0]), -x[1], x[0]))]


def stats(rows):
    delivered = [r for r in rows if r["outcome"] == "answered"]
    issues = findings(rows)
    return dict(outcomes=dict(Counter(r["outcome"] for r in rows)),
                corrected=sum(r["correction"] for r in rows),
                slow=sum(r["ms"] > SLOW_MS for r in delivered),
                first=times(r["first"] for r in delivered if r["first"] is not None),
                duration=times(r["ms"] for r in delivered),
                positive=sum(r.get("rating") == 1 for r in rows),
                negative=sum(r.get("rating") == -1 for r in rows),
                routes={k: times(r["ms"] for r in delivered if r["route"] == k)
                        for k in sorted({r["route"] for r in delivered})},
                findings=issues[:12], totalFindings=len(issues))


def master_state(db):
    """The web service and read-only reports must agree on a missing or invalid switch."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dialog_master'").fetchone():
        row = db.execute("SELECT enabled,revision FROM dialog_master WHERE id=1").fetchone()
        if (row and type(row[0]) is int and row[0] in (0, 1)
                and isinstance(row[1], str) and re.fullmatch("[0-9a-f]{32}", row[1])):
            return bool(row[0]), row[1]
    return False, ""


def system_grant(db):
    """Only an explicit installation-wide grant names the matching switch revision."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dialog_system'").fetchone():
        return None
    row = db.execute("""SELECT revision,started,reminded FROM dialog_system WHERE id=1""").fetchone()
    if row and type(row[1]) is int and type(row[2]) is int and master_state(db) == (True, row[0]):
        # Older installations and older clients never confirmed collection at every level.
        extended = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dialog_system_scope'").fetchone():
            extended = db.execute("SELECT since FROM dialog_system_scope WHERE id=1 AND revision=?",
                                  (row[0],)).fetchone()
        since = extended[0] if extended and type(extended[0]) is int and extended[0] >= row[1] else None
        return dict(revision=row[0], started=row[1], reminded=row[2], allLevelsSince=since)
    return None


def project_allowed(policy, project, grant=None):
    """Only explicit system diagnostics can be independent of AI autonomy."""
    if policy.stopped:
        return False
    if grant and grant.get("allLevelsSince") is not None:
        return True
    return all(policy.limit(project, tool) >= 2 for tool in ("memory", "plan", "practice"))


def eligible(db, now, maximum):
    """One current, independently authorized window per project, newest events first."""
    from . import authority
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dialog_runs'").fetchone():
        return
    if not master_state(db)[0]:
        return
    if db.execute("SELECT 1 FROM emergency").fetchone():
        return
    grant = system_grant(db)
    if grant:
        if (grant["allLevelsSince"] or grant["started"]) > now:
            return
        runs = db.execute("""SELECT project,run,epoch,first_event,1 AS system,1 AS coaching,
                             1 AS review,NULL AS prior_event FROM dialog_system_windows
                             WHERE revision=? ORDER BY project""", (grant["revision"],))
    else:
        runs = db.execute("""SELECT * FROM dialog_runs WHERE active=1 AND review=1 AND started<=?
                              AND (duration=0 OR started+duration>?) ORDER BY project""", (now, now))
    names = [c[0] for c in runs.description]
    for values in runs:
        run = dict(zip(names, values))
        p = run["project"]
        policy = object.__new__(authority.Policy)
        policy.maximum = maximum
        policy.stopped = False
        policy.rules = {p: (n, json.loads(tools), e) for n, tools, e in db.execute(
            "SELECT level,tools,epoch FROM authority WHERE project=?", (p,))}
        if run["epoch"] != policy.view(p)["epoch"] or not project_allowed(policy, p, grant):
            continue
        events = [dict(json.loads(raw), id=i) for i, raw in db.execute(
            """SELECT id,data FROM dialog_events WHERE project=? AND id>? AND stamp>? AND stamp<=?
               AND coalesce(json_extract(data,'$.system'),0)=?
               ORDER BY id DESC LIMIT 500""", (p, run["first_event"], now-30*86400, now, int(bool(grant))))]
        yield run, events


def counters(windows):
    counts = Counter()
    for _, events in windows:
        # Apply the threshold before removing project and tool. Never use the UI shortlist.
        for r in findings(events):
            if (r["n"] >= MIN_CASES and r["source"] in ("text", "voice") and r["route"] in ROUTES):
                counts[r["kind"], r["source"], r["route"]] += r["n"]
    # Fixed vocabulary bounds the output even without a second top-12 cutoff.
    return [dict(kind=k, source=s, route=r, n=min(500, n)) for (k, s, r), n in
            sorted(counts.items(), key=lambda x: (-x[1], ORDER.index(x[0][0]), x[0]))]


def review(db, now, maximum):
    return counters(eligible(db, now, maximum))


def local_read(reader, empty):
    from contextlib import closing
    from . import authority, storage
    import os
    import time
    if (os.getenv("B1_ENDPOINT_MODE", "local") != "local" or any(
            os.getenv(k, "true") != "true" for k in
            ("B1_MEMORY_ENABLED", "B1_SKILLS_ENABLED", "B1_WORKBENCH_ENABLED"))):
        return empty
    limit = authority.level(int(os.getenv("B1_AUTONOMY_MAX", "4")))
    with closing(storage.sealed("file:/state/memory.sqlite?mode=ro", storage.MASTER, uri=True, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        # Don't return a stale snapshot after a concurrent withdrawal, deletion or expiry.
        for _ in range(3):
            db.execute("BEGIN")
            version = db.execute("PRAGMA data_version").fetchone()[0]
            now = int(time.time())
            result = reader(db, now, limit)
            db.rollback()
            if now == int(time.time()) and version == db.execute("PRAGMA data_version").fetchone()[0]:
                return result
        raise RuntimeError("Dialogauswertung hat sich während des Lesens geändert.")


def local_review():
    """Backwards-compatible anonymous handoff for the existing maintenance check."""
    return local_read(review, [])
