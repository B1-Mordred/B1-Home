"""Bounded iCalendar recurrence and wall-clock calculations for the local organizer."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import re
from dateutil.rrule import rrulestr
from . import personal as pe

UTC=timezone.utc
DAY=86400
BASIC="%Y%m%dT%H%M%S"


def local_time(value,zone=None):
    zone=zone or pe.ZONE
    date=len(value)==8
    dt=datetime.strptime(value.rstrip("Z"),"%Y%m%d" if date else BASIC)
    return pe.wall(dt,UTC if value.endswith("Z") else zone)


def rule(value):
    if not value:
        return ""
    text=pe.clean(value,260).upper()
    out={}
    for pair in text.split(";"):
        key,_,v=pair.partition("=")
        if key in out or not v:
            raise ValueError()
        if key=="FREQ":
            if v not in ("DAILY","WEEKLY","MONTHLY","YEARLY"):
                raise ValueError()
        elif key in ("COUNT","INTERVAL"):
            if not v.isdecimal() or not 1<=int(v)<=(5000 if key=="COUNT" else 365):
                raise ValueError()
        elif key=="UNTIL":
            if not re.fullmatch(r"\d{8}(?:T\d{6}Z?)?",v):
                raise ValueError()
            local_time(v)
        elif key=="BYDAY":
            if len(v.split(","))>7 or any(not re.fullmatch(r"(?:-?[1-5])?(MO|TU|WE|TH|FR|SA|SU)",n)
                                         for n in v.split(",")):
                raise ValueError()
        elif key in ("BYMONTH","BYMONTHDAY"):
            cap=12 if key=="BYMONTH" else 31
            if len(v.split(","))>cap or any(not re.fullmatch(r"-?\d{1,2}",n) or int(n)==0 or
                not (-cap if cap==31 else 1)<=int(n)<=cap for n in v.split(",")):
                raise ValueError()
        elif key!="WKST" or v not in ("MO","TU","WE","TH","FR","SA","SU"):
            raise ValueError()
        out[key]=v
    if ("FREQ" not in out or "UNTIL" in out and "COUNT" in out or
            out["FREQ"]=="WEEKLY" and "BYMONTHDAY" in out or
            out["FREQ"] in ("WEEKLY","DAILY") and re.search(r"\d",out.get("BYDAY",""))):
        raise ValueError()
    return ";".join(k+"="+out[k] for k in sorted(out,key=lambda k:k!="FREQ"))


def exceptions(due,tz,dates):
    """The editor shows Berlin dates, including for a UTC-based recurrence."""
    clock=datetime.fromtimestamp(due,UTC if tz=="UTC" else pe.ZONE).time()
    result=[]
    for value in dates:
        day=datetime.strptime(value,"%Y-%m-%d").date()
        if tz=="UTC":
            options=[pe.wall(datetime.combine(d,clock),UTC) for d in (day-timedelta(days=1),day)]
            matches=[t for t in options if datetime.fromtimestamp(t,pe.ZONE).date()==day]
            if len(matches)!=1:
                raise ValueError("Keine eindeutige Ausnahme für diese Ortszeit")
            result.append(matches[0])
        else:
            result.append(pe.wall(datetime.combine(day,clock)))
    return result


class EmptySeries(ValueError):
    """No usable start in the supported calendar range."""


def properties(data,due,end):
    tz=data.get("tz","Europe/Berlin")
    if tz not in ("UTC","Europe/Berlin") or type(data.get("allDay",False))!=bool:
        raise ValueError()
    all_day=data.get("allDay",False)
    if all_day and (tz=="UTC" or any(datetime.fromtimestamp(t,pe.ZONE).time()!=datetime.min.time() for t in (due,end))):
        raise ValueError()
    repeat=rule(data.get("repeat",""))
    skip=data.get("exclude",[])
    if not isinstance(skip,list) or len(skip)>256 or skip and not repeat:
        raise ValueError()
    if repeat:
        until=re.search(r"UNTIL=([^;]+)",repeat)
        if until:
            u=until[1]
            if (len(u)==8)!=all_day or local_time(u,UTC if tz=="UTC" else pe.ZONE)<due:
                raise ValueError("Serienende liegt vor dem Beginn")
    exclude=sorted(set(pe.integer(t,1) for t in skip))
    if repeat and first_occurrence(due,end,tz,repeat,tuple(exclude)) is None:
        raise EmptySeries("Kein gültiger Serientermin bis Ende 2099. Wochentage, Serienende und Ausnahmen prüfen.")
    result=dict(repeat=repeat,exclude=exclude,allDay=all_day,tz=tz)
    if data.get("completed"):
        completed=sorted(set(pe.integer(t,1) for t in data["completed"]))
        valid=dates(due,end,tz,repeat,tuple(exclude),completed[0]//DAY,completed[-1]//DAY+1)[0] if repeat else ()
        if not set(completed).issubset(a for a,_ in valid):
            raise EmptySeries("Betroffene einzeln erledigte Vorkommen vor dieser Serienänderung wieder öffnen.")
        result["completed"]=completed
    return result


def occurrences(due,end,tz,repeat,excluded,day_start,day_end):
    zone=UTC if tz=="UTC" else pe.ZONE
    start,finish=[datetime.fromtimestamp(t,zone).replace(tzinfo=None) for t in (due,end)]
    stop=datetime.fromtimestamp(day_end*DAY,zone).replace(tzinfo=None)
    parts=dict(piece.split("=") for piece in repeat.split(";"))
    if "UNTIL" in parts:
        u=parts["UNTIL"]
        if u.endswith("Z"):
            parts["UNTIL"]=datetime.fromtimestamp(local_time(u),zone).strftime(BASIC)
    rr=rrulestr(";".join(k+"="+v for k,v in parts.items()),dtstart=start)
    # Bound even impossible combinations such as 31 February inside dateutil.
    if "UNTIL" not in parts:
        rr=rr.replace(count=None,until=datetime(2099,12,31,23,59,59))
    limit=int(parts.get("COUNT",0))
    earliest=datetime.fromtimestamp(day_start*DAY,zone).replace(tzinfo=None)
    for i,dt in enumerate(rr):
        if dt>=stop or dt.year>2099 or limit and i>=limit:
            break
        if dt+(finish-start)<earliest:
            continue
        try:
            a=pe.wall(dt,zone)
            if a in excluded:
                continue
            b=pe.wall(dt+(finish-start),zone)
        except pe.AmbiguousOrMissingTime:
            yield False,(dt,dt+(finish-start))
            continue
        except ValueError:
            continue
        yield True,(a,b)


@lru_cache(maxsize=1024)
def first_occurrence(due,end,tz,repeat,excluded):
    rows=occurrences(due,end,tz,repeat,excluded,due//DAY,4102444800//DAY+1)
    return next((times[0] for valid,times in rows if valid),None)


@lru_cache(maxsize=1024)
def dates(due,end,tz,repeat,excluded,day_start,day_end):
    result,skipped=[],[]
    for valid,times in occurrences(due,end,tz,repeat,excluded,day_start,day_end):
        (result if valid else skipped).append(times)
    return result,skipped


def inactive_starts(item):
    # Local completion is never exported as an iCalendar exception.
    return tuple(item.get("exclude",()))+tuple(item.get("completed",()))


def window(item,lo,hi):
    return dates(item["due"],item["end"],item.get("tz","Europe/Berlin"),item["repeat"],
                 inactive_starts(item),lo//DAY,hi//DAY+1)


def series_preview(item):
    lo=item["due"]
    hi=lo+366*DAY
    valid,skipped=window(item,lo,hi)
    actual=[a for a,_ in valid if lo<=a<hi]
    label=f"Geplante Vorkommen in den ersten 366 Tagen · {len(actual)}"
    first=first_occurrence(lo,item["end"],item.get("tz","Europe/Berlin"),item["repeat"],inactive_starts(item))
    if first and first!=lo:
        label=f"Serienbeginn · {pe.stamp(lo)} · Erster Termin · {pe.stamp(first)}\n"+label
    if actual:
        label+="\n"+", ".join(pe.stamp(t) for t in actual[:8])+(" …" if len(actual)>8 else "")
    stop=datetime.fromtimestamp(hi,pe.ZONE).replace(tzinfo=None)
    missing=[f"{a:%d.%m.%Y %H:%M} – {b:%d.%m.%Y %H:%M}" for a,b in skipped if a<stop]
    if missing:
        label+="\nWegen Zeitumstellung ausgelassen · "+", ".join(missing)
        label+="\nFür diese Tage eine eindeutige Uhrzeit wählen, etwa 10 Uhr, und erneut prüfen."
    return label


def instances(item,lo,hi):
    if not item.get("repeat"):
        if item["due"]<hi and item["end"]>lo:
            yield item
        return
    if hi<=item["due"]:
        return
    for a,b in window(item,lo,hi)[0]:
        if a<hi and b>lo:
            yield dict(item,due=a,end=b)


def events(rows,lo,hi):
    return sorted((e for c in rows if c["kind"]=="event" and not c["done"]
                   for e in instances(c,lo,hi)),key=lambda e:e["due"])


def conflicts(rows,item,ident):
    start=item["due"]
    hi=start+(366*DAY if item.get("repeat") else item["end"]-start)
    proposed=list(instances(item,start,hi))
    found=set()
    if any(a["end"]>b["due"] for a,b in zip(proposed,proposed[1:])):
        found.add("eigene Serie")
    for row in rows:
        if row["kind"]!="event" or row["done"] or row["id"]==ident:
            continue
        n=0
        for other in instances(row,start,hi+31*DAY):
            while n<len(proposed) and proposed[n]["end"]<=other["due"]:
                n+=1
            if n==len(proposed):
                break
            if proposed[n]["due"]<other["end"]:
                found.add(row["title"])
                break
        if len(found)>5:
            break
    return sorted(found)


def overlaps(rows):
    """Also check the proposed events against each other, before committing any."""
    earlier=[]
    warnings=[]
    for item in rows:
        if item["kind"]!="event":
            continue
        hits=conflicts(earlier,item,0)
        if hits:
            warnings.append(item["title"]+" · "+", ".join(hits[:6]))
        earlier.append(dict(item,id=-1-len(earlier)))
    return "\n\nZeitüberschneidung innerhalb der Übernahme\n"+"\n".join(warnings) if warnings else ""


def parse(blob):
    if not 1<=len(blob)<=512000:
        raise ValueError()
    text=re.sub(r"\r?\n[ \t]","",blob.decode("utf-8-sig"))
    events=[]
    current=None
    for line in text.splitlines():
        if line.upper().startswith("METHOD:") and line.upper()!="METHOD:PUBLISH":
            raise ValueError()
        if line.upper()=="BEGIN:VEVENT":
            if current is not None or len(events)>=30:
                raise ValueError()
            current={}
            continue
        if current is None:
            continue
        if line.upper()=="END:VEVENT":
            if "due" not in current or "title" not in current:
                raise ValueError()
            if "end" not in current:
                t=current["due"]
                current["end"]=pe.wall(datetime.fromtimestamp(t,pe.ZONE).replace(tzinfo=None)+
                                      timedelta(days=1)) if current["allDay"] else t+3600
            events.append(pe.card(dict(current,kind="event")))
            current=None
            continue
        raw,_,v=line.partition(":")
        k,_,params=raw.partition(";")
        k=k.upper()
        if (k in ("EXRULE","RDATE","RECURRENCE-ID","BEGIN","ATTACH","DURATION") or
                k=="STATUS" and v.upper()=="CANCELLED"):
            raise ValueError("Nicht unterstützte Kalenderfunktion")
        if k=="RRULE":
            if "repeat" in current:
                raise ValueError()
            current["repeat"]=rule(v)
        if k in ("SUMMARY","DESCRIPTION","LOCATION"):
            current[{"SUMMARY":"title","DESCRIPTION":"body","LOCATION":"place"}[k]]=re.sub(
                      r"\\([\\,;nN])",lambda m:"\n" if m[1].lower()=="n" else m[1],v)
        if k in ("DTSTART","DTEND","EXDATE"):
            if params not in ("","VALUE=DATE","VALUE=DATE-TIME","TZID=Europe/Berlin","TZID=UTC"):
                raise ValueError()
            zone=UTC if params=="TZID=UTC" or v.endswith("Z") else pe.ZONE
            if k=="EXDATE":
                current.setdefault("exclude",[]).extend(local_time(d,zone) for d in v.split(","))
                continue
            if k=="DTSTART":
                current.update(tz="UTC" if zone==UTC else "Europe/Berlin",allDay=len(v)==8)
            field="due" if k=="DTSTART" else "end"
            if field in current or (params=="VALUE=DATE")!=(len(v)==8) or not re.fullmatch(r"\d{8}(?:T\d{6}Z?)?",v):
                raise ValueError()
            current[field]=local_time(v,zone)
    if current is not None or not events:
        raise ValueError()
    return events


BERLIN="""BEGIN:VTIMEZONE
TZID:Europe/Berlin
BEGIN:DAYLIGHT
DTSTART:19960331T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
END:DAYLIGHT
BEGIN:STANDARD
DTSTART:19961027T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
END:STANDARD
END:VTIMEZONE"""


def export_lines(item,uid,stamp):
    def esc(s):
        return s.replace("\\","\\\\").replace(",","\\,").replace(";","\\;").replace("\r","").replace("\n","\\n")
    berlin=item.get("tz")!="UTC" and not item.get("allDay")
    def field(name,t):
        dt=datetime.fromtimestamp(t,pe.ZONE if berlin or item.get("allDay") else UTC)
        if item.get("allDay"):
            return name+";VALUE=DATE:"+dt.strftime("%Y%m%d")
        return name+(";TZID=Europe/Berlin:" if berlin else ":")+dt.strftime(BASIC)+("" if berlin else "Z")
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//B1//Home//DE"]
    if berlin:
        lines.extend(BERLIN.splitlines())
    lines.extend(["BEGIN:VEVENT","UID:"+uid,"DTSTAMP:"+datetime.fromtimestamp(stamp,UTC).strftime(BASIC+"Z"),
                  field("DTSTART",item["due"]),field("DTEND",item["end"]),"SUMMARY:"+esc(item["title"]),
                  "LOCATION:"+esc(item["place"]),"DESCRIPTION:"+esc(item["body"])])
    if item.get("repeat"):
        lines.append("RRULE:"+item["repeat"])
        lines.extend(field("EXDATE",t) for t in item["exclude"])
    return lines+["END:VEVENT","END:VCALENDAR"]
