"""Bounded local statistics. Never use free text or identifiers as labels."""
from collections import Counter
from statistics import median


def times(values):
    values=sorted(values)
    if not values:
        return {}
    return dict(n=len(values),median=median(values),p95=values[(95*len(values)-1)//100])


def stats(rows):
    results=Counter(r["outcome"] for r in rows)
    # A correction is a weak signal about the preceding answer, never a tool authorization.
    linked={r["previous"] for r in rows if r.get("correction") and r.get("previous")}
    groups=Counter()
    for r in rows:
        route=r["route"]
        result=r["outcome"]
        kind=None
        if result in ("failed","partial","empty","lost","timeout"):
            kind="missing"
        elif result in ("transcript","short"):
            kind="speech"
        elif result=="unclear":
            kind="unclear"
        elif r.get("rating")==-1:
            kind="negative"
        elif r["id"] in linked and r.get("rating")!=1:
            kind="correction"
        elif result=="busy":
            kind="busy"
        elif result=="answered" and r["ms"]>4000:
            kind="slow"
        if kind:
            groups[kind,r["source"],route,r["tool"]]+=1
    order=["missing","speech","negative","unclear","correction","busy","slow"]
    findings=[dict(kind=k,source=s,route=r,tool=t,n=n)
              for (k,s,r,t),n in sorted(groups.items(),key=lambda x:(order.index(x[0][0]),-x[1],x[0]))]
    delivered=[r for r in rows if r["outcome"]=="answered"]
    return dict(outcomes=dict(results),corrected=sum(r["correction"] for r in rows),
                slow=sum(r["ms"]>4000 for r in delivered),
                first=times(r["first"] for r in delivered if r["first"] is not None),
                duration=times(r["ms"] for r in delivered),
                positive=sum(r.get("rating")==1 for r in rows),
                negative=sum(r.get("rating")==-1 for r in rows),
                routes={k:times(r["ms"] for r in delivered if r["route"]==k)
                        for k in sorted({r["route"] for r in delivered})},
                findings=findings[:12])


def review(db, now, maximum):
    """Read only anonymous, repeated observations from currently opted-in project runs."""
    from . import authority
    import json
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dialog_runs'").fetchone():
        return []
    if maximum<2 or db.execute("SELECT 1 FROM emergency").fetchone():
        return []
    counts=Counter()
    for p,start,epoch in db.execute("""SELECT project,first_event,epoch FROM dialog_runs
            WHERE active=1 AND review=1 AND started<=? AND (duration=0 OR started+duration>?)""",(now,now)):
        policy=object.__new__(authority.Policy)
        policy.maximum=maximum
        policy.stopped=False
        policy.rules={p:(n,json.loads(tools),e) for n,tools,e in db.execute(
            "SELECT level,tools,epoch FROM authority WHERE project=?",(p,))}
        if epoch!=policy.view(p)["epoch"] or any(policy.limit(p,t)<2 for t in ("memory","plan","practice")):
            continue
        events=[dict(id=i,**json.loads(raw)) for i,raw in db.execute("""SELECT id,data FROM dialog_events
                WHERE project=? AND id>? AND stamp>? AND stamp<=? ORDER BY id DESC LIMIT 500""",
                (p,start,now-30*86400,now))]
        for r in stats(events)["findings"]:
            if r["n"]<3:
                continue
            # This allow-list is independent of labels supplied in the database.
            if r["source"] not in ("text","voice") or r["route"] not in (
                    "fast","analysis","deep","fallback","web","follow","auto","local","room","desk","hermes"):
                continue
            counts[r["kind"],r["source"],r["route"]]+=r["n"]
    return [dict(kind=k,source=s,route=r,n=min(500,n)) for (k,s,r),n in counts.most_common(12)]


def local_review():
    """Invoked inside the web container by the owner's local maintenance check."""
    from contextlib import closing
    from . import authority, storage
    import os
    import time
    if (os.getenv("B1_ENDPOINT_MODE","local")!="local" or os.getenv("B1_MEMORY_ENABLED","true")!="true"
            or os.getenv("B1_SKILLS_ENABLED","true")!="true"):
        return []
    limit=authority.level(int(os.getenv("B1_AUTONOMY_MAX","4")))
    with closing(storage.sealed("file:/state/memory.sqlite?mode=ro",storage.MASTER,uri=True,timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        return review(db,int(time.time()),limit)
