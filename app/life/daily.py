"""Opt-in local deadline checks. Persistent watches have no actuator or learning capability."""

import time

from ..nodes import catalog as c
from . import journal as j

TITLE = "Persönliche Assistenz"


def watches(life, p):
    return {
        r["ref"]: dict(last=r["last"], end=r["expires"], status=r["status"])
        for r in life.db.execute(
            "SELECT * FROM life_watch WHERE project=? AND epoch=? AND expires>?",
            (p, life.w.epoch(p), int(time.time())),
        )
    }


def preview(life, p, a):
    c.fields(a, ("ref", "rev"))
    life.w.require(p, 3, "journey", "initiative", "habits", "plan", "rules")
    goal = j.get(life.db, p, "goal", a["ref"])
    owner = j.get(life.db, p, "profile", "owner")
    if (
        not life.d.initiative.available()
        or not goal
        or not owner
        or a["ref"] in watches(life, p)
        or goal["rev"] != c.integer(a["rev"], 1, 2**31 - 1)
        or len(goal["body"]["steps"]) <= len(goal["body"]["done"])
    ):
        raise ValueError()
    return dict(
        ref=a["ref"],
        rev=a["rev"],
        title=goal["body"]["title"],
        end=min(goal["body"]["due"] + 7 * j.DAY, owner["expires"]),
        rate=j.effective(owner["body"])["rate"],
    )


def notice(db, p, now, rate, advice, reason):
    # Separate from display history so rotating audit rows cannot reset the daily allowance.
    start = int(j.date(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    seen = db.execute(
        "SELECT stamp,fingerprint FROM life_notices WHERE project=? AND stamp>=?",
        (p, min(start, now - 1800)),
    ).fetchall()
    if sum(stamp >= start for stamp, _ in seen) >= rate or any(now - stamp < 1800 for stamp, _ in seen):
        return
    for line in advice:
        mark = c.digest(line)
        if all(key != mark for _, key in seen):
            db.execute("INSERT INTO life_notices VALUES(?,?,?)", (p, now, mark))
            j.event(db, p, "Hinweis", reason, mark)
            db.execute(
                "INSERT INTO alerts(project,created,title,body) VALUES(?,?,?,?)",
                (p, now, TITLE, "Aktuelle Empfehlung in Persönliche Autonomie prüfen."),
            )
            db.execute(
                """DELETE FROM alerts WHERE project=? AND id NOT IN
                       (SELECT id FROM alerts WHERE project=? ORDER BY id DESC LIMIT 100)""",
                (p, p),
            )
            return


def cancel(db, p, ref=None):
    if ref is None:
        db.execute("DELETE FROM life_watch WHERE project=?", (p,))
    else:
        db.execute("DELETE FROM life_watch WHERE project=? AND ref=?", (p, ref))


def check(life, now):
    db = life.db
    start = int(j.date(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    if not life.d.initiative.available():
        return
    for entry in db.execute(
        "SELECT * FROM life_watch WHERE last<? AND expires>? ORDER BY last", (start, now)
    ).fetchall():
        p, ref = entry["project"], entry["ref"]
        if (
            life.d.initiative.private(p)
            or p in life.d.issuing
            or life.quiet(p)
            or not life.d.front.governor.idle()
        ):
            continue
        if (
            entry["epoch"] != life.w.epoch(p)
            or life.level(p, "initiative", "habits", "plan", "rules") < 3
        ):
            cancel(db, p, ref)
            continue
        goal = j.get(db, p, "goal", ref)
        profile = j.get(db, p, "profile", "owner")
        if not goal or not profile:
            cancel(db, p, ref)
            continue
        advice = j.forecast([goal], [], dict(parts=[], devices=[], jobs=[]), now)
        if not advice:
            cancel(db, p, ref)
            continue
        due = goal["body"]["due"] - now
        status = "Überfällig" if due <= 0 else "Zeitbudget knapp" if goal["late"] else "Im Zeitplan"
        db.execute(
            "UPDATE life_watch SET last=?,status=? WHERE project=? AND ref=?", (now, status, p, ref)
        )
        if goal["late"] or due <= 3 * j.DAY:
            notice(
                db,
                p,
                now,
                j.effective(profile["body"])["rate"],
                advice,
                "Tägliche Zielprüfung · " + status,
            )
        # One goal per cycle bounds work even with many encrypted projects.
        break
