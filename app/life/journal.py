"""Versioned owner records in the existing encrypted project store. No raw media."""

import json
import math
import secrets
import time
from collections import defaultdict
from datetime import datetime

from ..delegation import spec
from ..nodes import catalog as c
from ..personal import ZONE

TABLES = ("life_records", "life_events", "life_watch", "life_notices")
SCHEMA = """
CREATE TABLE IF NOT EXISTS life_records(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,kind TEXT NOT NULL,
 ref TEXT NOT NULL,rev INTEGER NOT NULL,stamp INTEGER NOT NULL,expires INTEGER NOT NULL,
 body TEXT NOT NULL, UNIQUE(project,ref,rev));
CREATE INDEX IF NOT EXISTS life_current ON life_records(project,kind,ref,rev);
CREATE TABLE IF NOT EXISTS life_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,stamp INTEGER NOT NULL,
 code TEXT NOT NULL,detail TEXT NOT NULL,fingerprint TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS life_latest ON life_events(project,stamp);
CREATE TABLE IF NOT EXISTS life_watch(project TEXT,ref TEXT,epoch INTEGER,expires INTEGER,last INTEGER,
 status TEXT,PRIMARY KEY(project,ref));
CREATE TABLE IF NOT EXISTS life_notices(project TEXT,stamp INTEGER,fingerprint TEXT);
"""
DAY = 86400
WEEK_MINUTES = 7 * 24 * 60
MAX_WEEKLY = 2400
KINDS = {"episode": "Erlebnis", "goal": "Ziel", "profile": "Profil"}
STYLES = {
    "neutral": "",
    "kurz": "Antworte knapp und nenne das Ergebnis zuerst.",
    "erklärend": "Gib eine verständliche Begründung und einen konkreten nächsten Schritt.",
}
DEFAULT = dict(style="neutral", rate=1, learn=False, brevity=0, initiative=0, days=30)


def date(t):
    return datetime.fromtimestamp(t, ZONE)


def event(db, p, code, detail, mark=""):
    db.execute(
        "INSERT INTO life_events(project,stamp,code,detail,fingerprint) VALUES(?,?,?,?,?)",
        (p, int(time.time()), code, detail[:260], mark),
    )
    db.execute(
        "DELETE FROM life_events WHERE project=? AND id NOT IN (SELECT id FROM life_events WHERE project=? ORDER BY id DESC LIMIT 200)",
        (p, p),
    )


def history(db, p):
    return [
        dict(r)
        for r in db.execute(
            "SELECT id,stamp,code,detail FROM life_events WHERE project=? AND stamp>? ORDER BY id DESC LIMIT 60",
            (p, int(time.time()) - 90 * DAY),
        )
    ]


def prune(db, now):
    db.execute("DELETE FROM life_watch WHERE expires<=?", (now,))
    db.execute("DELETE FROM life_notices WHERE stamp<?", (now - 2 * DAY,))
    db.execute("DELETE FROM life_records WHERE expires<=?", (now,))
    db.execute("DELETE FROM life_events WHERE stamp<=?", (now - 90 * DAY,))


def records(db, p, kind):
    rows = db.execute(
        """SELECT ref,rev,stamp,expires,body FROM life_records
                       WHERE project=? AND kind=? AND expires>? ORDER BY id DESC""",
        (p, kind, int(time.time())),
    )
    latest = {}
    for row in rows:
        key = row["ref"]
        if key in latest:
            latest[key]["versions"].append(row["rev"])
        else:
            latest[key] = dict(dict(row), body=json.loads(row["body"]), versions=[])
    return list(latest.values())


def get(db, p, kind, ref):
    return next((r for r in records(db, p, kind) if r["ref"] == ref), None)


def put(db, p, kind, body, expires, ref=None):
    if ref is None:
        ref = secrets.token_hex(12)
    if kind == "profile":
        ref = "owner"
    last = db.execute(
        "SELECT COALESCE(max(rev),0) FROM life_records WHERE project=? AND ref=?", (p, ref)
    ).fetchone()[0]
    # A shorter retention also shortens all older versions. An expired value may never resurface.
    db.execute(
        "UPDATE life_records SET expires=min(?,expires) WHERE project=? AND ref=?", (expires, p, ref)
    )
    db.execute(
        "INSERT INTO life_records(project,kind,ref,rev,stamp,expires,body) VALUES(?,?,?,?,?,?,?)",
        (p, kind, ref, last + 1, int(time.time()), expires, c.dump(body)),
    )
    db.execute("DELETE FROM life_records WHERE project=? AND ref=? AND rev<=?", (p, ref, last - 9))
    if kind == "episode":
        db.execute(
            """DELETE FROM life_records WHERE project=? AND kind='episode' AND ref NOT IN
        (SELECT ref FROM life_records WHERE project=? AND kind='episode' GROUP BY ref ORDER BY MAX(id) DESC LIMIT 240)""",
            (p, p),
        )
    return ref


def profile(db, p):
    return (get(db, p, "profile", "owner") or dict(body=DEFAULT))["body"].copy()


def effective(q):
    style = q["style"]
    rate = q["rate"]
    if q["learn"]:
        if abs(q["brevity"]) >= 2:
            style = "kurz" if q["brevity"] > 0 else "erklärend"
        # Feedback never raises the approved ceiling or enables proactive messages.
        rate = max(0, rate + min(0, q["initiative"]))
    return dict(style=style, rate=rate)


def prepare(db, p, op, a, rooms, now):
    if op in ("profile", "feedback"):
        old = get(db, p, "profile", "owner")
        if op == "profile":
            c.fields(a, ("style", "rate", "learn", "days"))
            if a["style"] not in STYLES:
                raise ValueError()
            b = dict(
                DEFAULT,
                style=a["style"],
                rate=c.integer(a["rate"], 0, 4),
                learn=c.flag(a["learn"]),
                days=c.integer(a["days"], 1, 365),
            )
            end = now + b["days"] * DAY
        else:
            c.fields(a, ("vote",))
            b = profile(db, p)
            if not old or not b["learn"]:
                raise ValueError()
            key, delta = {
                "short": ("brevity", 1),
                "long": ("brevity", -1),
                "less": ("initiative", -1),
                "more": ("initiative", 1),
            }[a["vote"]]
            b[key] = min(0 if key == "initiative" else 4, max(-4, b[key] + delta))
            end = old["expires"]
        return dict(
            kind="profile",
            ref="owner",
            body=b,
            end=end,
            previous=old and old["rev"],
            outcome=effective(b),
        )
    if op in ("goal", "episode"):
        c.fields(
            a,
            ("title", "room", "steps", "days", "weekly", "minutes")
            if op == "goal"
            else ("title", "room", "detail", "days", "goal"),
        )
        title = spec.clean(a["title"], 110)
        room = a.get("room", "")
        if room and room not in rooms:
            raise ValueError()
        days = c.integer(a["days"], 1, 365)
        if op == "goal":
            steps = spec.lines(a["steps"], 24, 140)
            if not steps or len(set(steps)) != len(steps) or len(records(db, p, "goal")) >= 32:
                raise ValueError()
            b = dict(
                title=title,
                room=room,
                steps=steps,
                done=[],
                created=now,
                due=now + days * DAY,
                weekly=c.integer(a["weekly"], 10, MAX_WEEKLY),
                minutes=c.integer(a["minutes"], 5, 600),
            )
            end = b["due"] + 30 * DAY
        else:
            target = a.get("goal", "")
            if target and not get(db, p, "goal", target):
                raise ValueError()
            b = dict(
                title=title,
                room=room,
                goal=target,
                detail=spec.clean(a["detail"], 480),
                origin="Manuell",
                when=now,
            )
            end = now + days * DAY
        return dict(kind=op, ref=None, body=b, end=end)
    c.fields(a, ("kind", "ref", "rev", "version", "detail", "title", "days", "weekly"))
    k = a["kind"]
    if k not in KINDS:
        raise ValueError()
    r = get(db, p, k, a["ref"])
    if not r or c.integer(a["rev"], 1, 2**31 - 1) != r["rev"]:
        raise ValueError()
    b = r["body"]
    end = r["expires"]
    if op == "restore":
        version = c.integer(a["version"], 1, r["rev"] - 1)
        record = db.execute(
            "SELECT body FROM life_records WHERE project=? AND ref=? AND rev=? AND expires>?",
            (p, r["ref"], version, now),
        ).fetchone()
        if not record:
            raise ValueError()
        b = json.loads(record[0])
        if k == "goal":
            end = min(end, b["due"] + 30 * DAY)
    elif op == "correct" and k == "episode":
        b.update(
            title=spec.clean(a["title"], 110), detail=spec.clean(a["detail"], 480), origin="Korrigiert"
        )
    elif op == "progress" and k == "goal" and len(b["done"]) < len(b["steps"]):
        b.pop("allocation", None)
        b["done"].append(dict(when=now, evidence=spec.clean(a["detail"], 240)))
    elif op == "reschedule" and k == "goal":
        b.pop("allocation", None)
        b.update(due=now + c.integer(a["days"], 1, 365) * DAY, weekly=c.integer(a["weekly"], 10, MAX_WEEKLY))
        end = b["due"] + 30 * DAY
    elif op != "forget":
        raise ValueError()
    return dict(kind=k, body=b, previous=r["rev"], ref=r["ref"], end=end)


def habits(episodes):
    # Repeated clicks in the same day do not establish a habit.
    buckets = defaultdict(set)
    for r in episodes:
        e = r["body"]
        d = date(e["when"])
        if e["room"]:
            buckets[e["room"], d.hour // 3 * 3, e["title"]].add(d.date())
    return [
        dict(room=k[0], hour=k[1], title=k[2], days=len(v))
        for k, v in sorted(buckets.items(), key=lambda x: -len(x[1]))
        if len(v) >= 3
    ][:8]


def budget(b, now):
    done = len(b["done"])
    remain = len(b["steps"]) - done
    work = remain * b["minutes"]
    # Round positive windows to planning minutes. An expired deadline has no capacity.
    window = max(0, math.ceil((b["due"] - now) / 60))
    weekly = math.ceil(work * WEEK_MINUTES / window) if window else None
    rate = b["weekly"]
    if done >= 2 and now - b["created"] >= 7 * DAY:
        rate = min(rate, done * b["minutes"] * 7 * DAY / (now - b["created"]))
    available = math.floor(window * rate / WEEK_MINUTES)
    return dict(
        finish=now + math.ceil(7 * DAY * work / rate),
        earliest=now + math.ceil(7 * DAY * work / MAX_WEEKLY),
        required=weekly if weekly and weekly <= MAX_WEEKLY else None,
        overdue=window == 0,
        late=available < work,
        available=available,
        deficit=max(0, work - available),
        remaining=work,
    )


def forecast(goals, episodes, graph, now, adaptive=False, patterns=()):
    advice = []
    for r in goals:
        b = r["body"]
        done = len(b["done"])
        remain = len(b["steps"]) - done
        r["completed"] = done
        r["next"] = b["steps"][done] if remain else ""
        if not remain:
            continue
        r.update(budget(b, now))
        title = b["title"]
        slot = ""
        if adaptive:
            match = next((x for x in patterns if x["room"] == b["room"] and x["title"] == title), None)
            if match:
                slot = f" · üblich ab {match['hour']} Uhr"
        r["block"] = min(b["minutes"], b["weekly"])
        due = "überfällig" if r["overdue"] else "Termin gefährdet" if r["late"] else "im Zeitplan"
        advice.append(
            (
                0 if r["overdue"] else 2 if r["late"] else 5,
                b["due"],
                f"{title} · {due} · {r['next']} · {r['block']} min{slot}",
            )
        )
        r["trail"] = [e["ref"] for e in episodes if e["body"]["goal"] == r["ref"]]
    for item in graph.get("shortages", ()):
        advice.append((2, now, "Unter Mindestbestand · " + item))
    for part in graph["parts"]:
        if part["stock"] is None:
            continue
        missing = part["need"] - part["stock"]
        if missing > 0:
            advice.append((1, now, f"Material · {part['name']} · es fehlen {missing}"))
    for job in graph["jobs"]:
        if job["due"] - now <= 3 * DAY:
            advice.append((2, job["due"], job["title"] + " · Frist in weniger als drei Tagen"))
    for device in graph["devices"]:
        if device["level"] and device["warnings"]:
            advice.append((1, now, device["name"] + " · " + device["warnings"][0]))
    return [v for _, _, v in sorted(advice)][:12]
