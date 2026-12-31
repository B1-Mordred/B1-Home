"""Read-only, versioned diagnostics for the existing local development process."""
import argparse
from collections import Counter, defaultdict
import json
import re
import sys

from . import dialog_coach as coach, dialog_detail as detail, dialog_insights as insights
from . import dialog_runtime as runtime, dialogue, dialog_trials

VIEWS = ("full", "failures", "patterns", "replay", "compare", "opportunities", "health")
SHA = re.compile("[0-9a-f]{40}")
ERRORS = {"failed","empty","lost","partial","timeout","busy","denied","unclear","transcript","short"}
FIELDS = ("revision","reason","selected","served","backend","fallback","analysisBlocks","recognition",
          "context","action","status","first","ms","phase","load","outcome","issue","rating","wish",
          "route","tool","source","task","correction","follow","complete","blockedBy")


def number(arg):
    if not re.fullmatch(r"[0-9]{1,19}",arg) or int(arg)>2**63-1:
        raise argparse.ArgumentTypeError("Ungültige Nummer")
    return int(arg)


def parse(args):
    p=argparse.ArgumentParser(prog="b1 dialog-review",allow_abbrev=False)
    opts=p.add_mutually_exclusive_group()
    for name in VIEWS:
        if name=="compare":
            opts.add_argument("--compare",nargs="*",metavar="SHA")
        elif name=="replay":
            opts.add_argument("--replay",nargs="?",const=0,type=number,metavar="EVENT")
        else:
            opts.add_argument("--"+name,action="store_true")
    p.add_argument("--since",nargs="?",type=number,const=-1,metavar="CURSOR")
    values=p.parse_args(args)
    view=next((k for k in VIEWS if getattr(values,k) is not None and getattr(values,k) is not False),"full")
    versions=values.compare
    if versions and (len(versions)!=2 or versions[0]==versions[1] or not all(SHA.fullmatch(v) for v in versions)):
        p.error("Zwei unterschiedliche vollständige Commit-IDs erforderlich")
    if values.since is not None and (view=="compare" or values.replay):
        p.error("Vergleich und einzelnes Replay brauchen das gesamte Zeitfenster")
    return dict(view=view, since=values.since, versions=versions, event=values.replay)


def diagnosis(kind, source):
    g=coach.guide(detail.GUIDE.get(kind, kind),source)
    if kind in detail.MOD:
        g["module"]=detail.MOD[kind]
    return g


def compare(rows, versions, diagnostics=None):
    # A dirty or unknown image cannot name a unique software version.
    groups=defaultdict(list)
    for r in sorted(rows,key=lambda x:x["id"]):
        rev=r.get("revision","")
        if SHA.fullmatch(rev):
            groups[rev].append(r)
    pair=versions or sorted(groups,key=lambda k:groups[k][-1]["id"])[-2:]
    result=dict(available={k:len(v) for k,v in groups.items()}, versions=pair,
                excluded=len(rows)-sum(map(len,groups.values())),status="insufficient")
    if len(pair)!=2 or not all(groups.get(v) for v in pair):
        return result
    before, after=(groups[k] for k in pair)
    same=set(map(coach.cohort,before)) & set(map(coach.cohort,after))
    matched=[]
    for key in sorted(same):
        def stats(rows):
            cohort=[r for r in rows if coach.cohort(r)==key]
            return dict(n=len(cohort), negatives=sum(r.get("rating")==-1 for r in cohort),
                        failures=sum(r["outcome"] in ERRORS for r in cohort),
                        latency=insights.times(r["ms"] for r in cohort if r["outcome"]=="answered"))
        a,b=stats(before),stats(after)
        matched.append(dict(source=key[0],route=key[1],tool=key[2],task=key[3],before=a,after=b,
                            enough=min(a["n"],b["n"])>=5))
    result.update(matched=matched, trends=coach.trends(before,after))
    if diagnostics:
        result["indicators"]=[]
        for key in sorted(same):
            def totals(rows):
                observed=[diagnostics[r["id"]] for r in rows if coach.cohort(r)==key and r["id"] in diagnostics]
                return (Counter(k for _,covered in observed for k in covered),
                        Counter(f for group,_ in observed for f in group))
            old,left=totals(before)
            new,right=totals(after)
            for flag in sorted(left.keys()|right.keys()):
                a,b=old[flag],new[flag]
                x,y=left[flag],right[flag]
                trend="pending"
                if min(a,b)>=5 and max(x,y)>=insights.MIN_CASES:
                    trend="lower" if y*a<x*b else "higher" if y*a>x*b else "same"
                result["indicators"].append(dict(kind=flag,source=key[0],route=key[1],tool=key[2],
                    task=key[3],before=[x,a],after=[y,b],trend=trend))
    if any(m["enough"] for m in matched):
        result["status"]="comparable"
    return result


def patterns(rows, flags, selected):
    groups=defaultdict(list)
    totals=Counter(coach.cohort(r) for r in rows)
    for r in rows:
        for kind in flags[r["id"]]:
            groups[kind,coach.cohort(r)].append(r)
    output=[]
    for (kind,key), matches in groups.items():
        fresh=[r for r in matches if r["id"] in selected]
        if not fresh:
            continue
        direct=any("issue" in r or r.get("rating")==-1 for r in matches)
        output.append(dict(kind=kind, source=key[0],route=key[1],tool=key[2],task=key[3],
            opportunities=totals[key],hits=len(matches),changed=len(fresh),events=[r["id"] for r in fresh],
            repeated=len(matches)>=insights.MIN_CASES,explicitFeedback=direct))
    return sorted(output,key=lambda r:(not r["explicitFeedback"],not r["repeated"],-r["hits"],r["kind"]))


def orders(groups, by_id, pairs):
    result=[]
    for g in groups:
        i=max(g["events"],key=lambda i:(bool(pairs.get(i,{}).get("expected")), "issue" in by_id[i],
                                        by_id[i].get("rating")==-1, i in pairs, i))
        check=diagnosis(g["kind"],g["source"])
        result.append(dict(event=i, kind=g["kind"], revision=by_id[i].get("revision","unknown"),
            occurrences=g["hits"], opportunities=g["opportunities"], investigation=check,
            priority="feedback" if g["explicitFeedback"] else "repeated" if g["repeated"] else "inspect",
            needsSyntheticFixture=True, roles=["reproduction","transfer","control"],
            gate="app.dialog_trials", next="reproduce" if i in pairs else "inspect_metrics",
            offlineChecks=["route","presentation"] if g["source"]=="text" else ["presentation"],
            followUp=dict(view="compare",source=g["source"],route=g["route"],tool=g["tool"],task=g["task"])))
    return result


def replay(row, pair, record, flags):
    # Pure dispatch and output checks only. Never invoke a tool, model, memory lookup or network.
    result=dict(event=row["id"], available=bool(pair), executed=False, signals=flags,
                observed={k:row[k] for k in FIELDS if k in row})
    if not pair:
        return result
    result.update(untrusted=pair, presentation=coach.hints(pair["question"],pair["answer"]))
    if row["source"]=="text" and record.get("requested") and not pair["question"].endswith("…"):
        from .speakers import recovery
        initial=dialogue.route(pair["question"],record["requested"])[0]
        if initial=="fast" and record["requested"]=="auto":
            result["freshnessRule"]=bool(recovery.fresh(pair["question"],""))
        result.update(routeNow=initial, routeThen=record["initialRoute"], changed=initial!=record["initialRoute"])
    if "beforeFilter" in record and record["beforeFilter"] and not record["beforeFilter"].endswith("…"):
        rendered=dialog_trials.present(pair["question"],record["beforeFilter"])
        result["directMatchesDelivered"]=rendered==pair["answer"]
    return result


def indicators(db,run,rows):
    # Prior-window text stays inside this aggregate. Missing traces count as unknown.
    if not rows:
        return {}
    ids={r["id"] for r in rows}
    pairs={i:dict(question=q,answer=a) for i,q,a in db.execute(
        "SELECT event,question,answer FROM dialog_pairs WHERE project=?",(run["project"],)) if i in ids}
    details={i:json.loads(raw) for i,raw in db.execute(
        "SELECT event,data FROM dialog_traces WHERE project=?",(run["project"],)) if i in pairs}
    result={}
    for r in rows:
        i=r["id"]
        if i not in details:
            continue
        record=details[i]
        flags=detail.hypotheses(r,pairs[i],record,pairs.get(r.get("preceding")))
        covered=detail.KNOWN | {"tool"}
        if not record.get("audio"):
            covered.discard("playback")
        if record.get("shadow",{}).get("status")!="reviewed":
            covered.discard("better_alternative")
        result[i]=flags,covered
    return result


def audio_text(record,pair):
    # Browser offsets address UTF-16 code units. Only reconstruct from already released text.
    if not pair or not record.get("audio"):
        return
    answer=pair["answer"].encode("utf-16-le")
    for item in record["audio"]:
        if "start" not in item:
            continue
        start,end=2*item["start"],2*(item["start"]+item["length"])
        if 0<=start<end<=len(answer):
            try:
                item["spoken"]=dialogue.spoken(answer[start:end].decode("utf-16-le"))
            except (UnicodeError, ValueError):
                continue


def window(db, now, run, rows, view, since, versions, event):
    p, start=run["project"],run["first_event"]
    detailed,shadow=detail.options(db,run)
    by_id={r["id"]:r for r in rows}
    updates={i:(seq,ts) for i,seq,ts in db.execute("""SELECT e.id,c.seq,e.stamp FROM dialog_events e
        LEFT JOIN dialog_changes c ON e.id=c.event WHERE e.project=? AND e.id>?""",(p,start)) if i in by_id}
    selected={i for i,(seq,_) in updates.items() if not since or (seq or 0)>since}
    if event:
        selected.intersection_update({event})
    result=dict(turns=len(rows),selected=len(selected),detail=detailed,shadowRequested=shadow)
    if view=="compare":
        earlier=[]
        if run.get("prior_event") is not None:
            earlier=[dict(json.loads(raw),id=i) for i,raw in db.execute(
                """SELECT id,data FROM dialog_events WHERE project=? AND id>? AND id<=?
                AND stamp>? AND stamp<=? AND json_extract(data,'$.system') IS NULL ORDER BY id DESC LIMIT 500""",
                (p,run["prior_event"],start,now-30*86400,now))]
        diagnostics=indicators(db,run,earlier+rows) if detailed else None
        result["comparison"]=compare(earlier+rows, versions, diagnostics)
        return result
    traces={}
    pairs={i:x for i,x in coach.examples(db,run).items() if i in by_id}
    if detailed:
        traces={i:json.loads(raw) for i,raw in db.execute("""SELECT event,data FROM dialog_traces
            WHERE project=? AND event>? ORDER BY event DESC LIMIT 100""",(p,start)) if i in pairs}
    flags={}
    for r,kinds in coach.signals(rows):
        i=r["id"]
        extra=detail.hypotheses(r,pairs.get(i),traces.get(i),pairs.get(r.get("preceding")))
        flags[i]=list(dict.fromkeys(kinds+extra))
        if r["outcome"] in ERRORS and not flags[i]:
            flags[i]=["refusal" if r["outcome"]=="denied" else "other"]
        if r.get("previous") and i in selected and r["previous"] in by_id and r["correction"]:
            selected.add(r["previous"])
    result["selected"]=len(selected)
    subset=[r for r in rows if r["id"] in selected]
    if view in ("health","full"):
        result.update(routes=runtime.by_route(subset), outcomes=insights.stats(subset)["outcomes"],
            coverage=dict(pairs=len(selected & pairs.keys()),traces=len(selected & traces.keys())),
            shadow=dict(Counter(traces[i]["shadow"]["status"] for i in selected & traces.keys()
                                if "shadow" in traces[i])),
            playback=dict(Counter(a["result"] for i in selected & traces.keys() for a in traces[i].get("audio",[]))))
        if detailed:
            observations=[traces[i] for i in selected & traces.keys()]
            result["resources"]={k:insights.times(r["load"][k] for r in subset if k in r.get("load",{}))
                                 for k in ("cpu","ram","vram","busy")}
            result["asr"]=dict(Counter(t["asr"].get("engine") or "unknown" for t in observations if "asr" in t))
            result["latenciesMs"]={
                "stt":insights.times(r["phase"]["stt"] for r in subset if "stt" in r.get("phase",{})),
                "synthesis":insights.times(a["synthesisMs"] for t in observations for a in t.get("audio",())
                                           if a["result"]=="played"),
                "playback":insights.times(a["playMs"] for t in observations for a in t.get("audio",())
                                          if a["result"]=="played")}
            result["rejections"]=dict(db.execute("""SELECT reason,sum(n) FROM dialog_rejections
                WHERE project=? AND run=? AND day>? GROUP BY reason""",(p,run["run"],now//86400-30)))
        if view=="health":
            return result
    if view in ("patterns","opportunities","full"):
        groups=patterns(rows,flags,selected)
        result["patterns"]=groups
        if view!="patterns":
            result["workOrders"]=orders(groups,by_id,pairs)
            result["spotChecks"]=[r["id"] for r in subset if not flags[r["id"]] and r["id"] in pairs
                                  and r["outcome"]=="answered"][:8]
        if view!="full":
            return result
    if view=="replay":
        result["replay"]=[replay(r,pairs.get(r["id"]),traces.get(r["id"],{}),flags[r["id"]]) for r in subset]
        return result
    entries=[]
    for r in subset:
        i=r["id"]
        if view=="failures" and not flags[i]:
            continue
        data=dict(event=i, changed=updates[i][0], stamp=updates[i][1], signals=flags[i],
                  observed={k:r[k] for k in FIELDS if k in r})
        audio_text(traces.get(i,{}),pairs.get(i))
        data["untrusted"]=dict(turn=pairs.get(i),detail=traces.get(i))
        if r.get("preceding") in pairs:
            data["preceding"]=r["preceding"]
        if flags[i]:
            data["investigation"]=diagnosis(flags[i][0],r["source"])
        entries.append(data)
    result["entries"]=entries
    return result


def report(db, now, maximum, **options):
    windows=[]
    for run, rows in insights.eligible(db,now,maximum):
        if run.get("coaching")==1:
            windows.append(window(db,now,run,rows,**options))
    result=dict(schema="b1.dialog.v2",view=options["view"],windows=windows)
    if windows:
        result["cursor"]=db.execute(
            "SELECT coalesce(max(seq),0) FROM sqlite_sequence WHERE name='dialog_changes'").fetchone()[0]
    return result


def read(**options):
    import asyncio
    def allowed(db,now,maximum):
        return any(run.get("coaching")==1 for run,_ in insights.eligible(db,now,maximum))
    status=None
    if options["view"] in ("health","full") and insights.local_read(allowed,False):
        status=asyncio.run(runtime.snapshot())
    result=insights.local_read(lambda *args:report(*args,**options),
                               dict(schema="b1.dialog.v2",view=options["view"],windows=[]))
    if result["windows"]:
        result["build"]=runtime.revision()
        if status is not None:
            result["router"]=status
    return result


def emit(data):
    print(json.dumps(data,ensure_ascii=True,separators=(",",":"),allow_nan=False),flush=True)


def main(args):
    options=parse(args)
    if options["since"]!=-1:
        emit(read(**options))
        return
    # Only the integer high-water mark lives in the web container's private tmpfs.
    # Per-view lock and acknowledgement after stdout has been flushed.
    import fcntl
    import os
    import stat
    path="/tmp/b1-dialog-"+options["view"]+".cursor"
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"r+",encoding="ascii") as file:
        meta=os.fstat(file.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.geteuid() or meta.st_nlink!=1:
            raise ValueError()
        fcntl.flock(file,fcntl.LOCK_EX)
        options["since"]=number(file.read(21).strip() or "0")
        data=read(**options)
        emit(data)
        if "cursor" in data:
            file.seek(0)
            file.write(str(data["cursor"]))
            file.truncate()


if __name__=="__main__":
    main(sys.argv[1:])
