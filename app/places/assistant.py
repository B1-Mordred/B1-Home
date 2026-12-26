"""Cross-source local reads. No calendar fields, sensor samples or model text go online."""
from datetime import datetime, timedelta
import hashlib
import json
import re
from .. import calendar12, personal
from . import geo, outlook, queries


def permitted(d,p,ctx,right):
    if d.initiative.private(p) or d.front.remote or d.policy.stopped:
        return False
    if ctx:
        from ..speakers import capabilities
        if ctx.source.startswith("term/") and (right=="nodes" or not ctx.workspace):
            return False
        return capabilities.permitted(ctx,right)
    return d.policy.limit(p,right)>=(3 if right in ("nodes","home") else 1)


def inside(d,p,ctx):
    """Use one unambiguous sensor pair. Never infer the speaker's room from presence."""
    if not permitted(d,p,ctx,"nodes") or not d.nodes.available(p):
        return
    pairs=[]
    for node in d.nodes.devices(p):
        try:
            d.nodes.require(p,3,node)
            values=d.nodes.ready(node)["values"]
            temp,rh=values["temperature"],values["humidity"]
            if type(temp) in (float,int) and type(rh) in (float,int) and -20<=temp<=55 and 0<=rh<=100:
                pairs.append((temp,rh))
        except (ValueError,TypeError,KeyError):
            continue
    return pairs[0] if len(pairs)==1 else None


def appointments(d,p,day,now):
    start=now.replace(year=day.year,month=day.month,day=day.day,hour=0,minute=0,second=0,microsecond=0)
    end=(start+timedelta(days=1)).timestamp()
    events=calendar12.events(personal.items(d.db,p),int(start.timestamp()),int(end))
    return [e for e in events if not e.get("allDay") and e["due"]>=now.timestamp()]


def matches(place,city):
    # A configured destination is not proof that every appointment is there.
    return bool(city and any(queries.normalize(part)==queries.normalize(city)
                             for part in re.split("[,;]",place or "")))


def journey(cfg,rows,day,now,live,buffer):
    target=cfg["target"]
    if not target or "route" not in cfg["feeds"]:
        return "Für die Abfahrt fehlen ein Zielort und eine aktivierte Fahrzeit unter Standort."
    if not rows:
        return f"Am {day:%d.%m.} gibt es keinen kommenden Termin mit Uhrzeit."
    event=rows[0]
    if not matches(event.get("place"),target):
        return "Der nächste Termin lässt sich dem eingestellten Zielort nicht eindeutig zuordnen. Ich kann keine Abfahrt berechnen."
    if len(rows)>1 and rows[1]["due"]==event["due"]:
        return "Mehrere Termine beginnen gleichzeitig. Welcher Termin ist gemeint?"
    road=live("route")
    if not road or type(road.get("minutes")) is not int or not 1<=road["minutes"]<=1440:
        return "Die Fahrzeit fehlt oder ist veraltet. Bitte die Strecke unter Standort aktualisieren."
    duration=road["minutes"]
    due=event["due"]
    leave=due-60*(duration+buffer)
    at=datetime.fromtimestamp(leave,now.tzinfo)
    clock=datetime.fromtimestamp(due,now.tzinfo)
    text=(f"Für den Termin am {clock:%d.%m.} um {clock:%H:%M} Uhr "
          f"ergibt sich {at:%d.%m. %H:%M} Uhr als Abfahrt. "
          f"Bis zur Ortsmitte etwa {duration} Minuten ohne Live-Verkehr plus {buffer} Minuten Puffer.")
    if leave<=now.timestamp():
        text+=" Die errechnete Abfahrt ist schon erreicht."
    traffic=live("traffic")
    if traffic and traffic["items"]:
        text+=" Es gibt regionale Verkehrsmeldungen. Die Strecke kann betroffen sein."
    weather=live("weather")
    if weather and outlook.valid(weather):
        hour=next((v for v in weather.get("hours",()) if v["at"]<=leave<v["at"]+3600),None)
        if hour and hour["rain"]>=50:
            text+=f" Bei Abfahrt bis {hour['rain']:g} % Regenrisiko."
    return text


def settings(ctx):
    if ctx and not ctx.source.startswith("term/"):
        from ..speakers import preferences
        if preferences.allowed(ctx):
            return set(preferences.values(ctx))
    return set()


def ranked(cfg,now,live,prefs):
    """Only per-source opt-ins may trigger a suggestion. Claims use fresh facts."""
    hints=[]
    warnings=live("warnings")
    if "warning" in cfg["alerts"] and warnings and any(
            not r["expires"] or r["expires"]>now.timestamp() for r in warnings["items"]):
        hints.append((100,"Es gibt eine amtliche Warnmeldung. Bitte prüfe die Originalquelle."))
    weather=live("weather")
    if weather and outlook.valid(weather):
        upcoming=[v for v in weather.get("hours",()) if now.timestamp()<=v["at"]<now.timestamp()+4*3600]
        if "frost" in cfg["alerts"] and any(v["temp"]<=0 for v in upcoming):
            hints.append((85,"In den nächsten vier Stunden sind Temperaturen um oder unter null Grad möglich."))
        if "rain" in cfg["alerts"] or "regenhinweise" in prefs:
            risk=next((v for v in upcoming if v["rain"]>=65),None)
            if risk:
                hints.append((80 if "regenhinweise" in prefs else 65,
                              f"Ab {outlook.stamp(risk,now)} Uhr liegt das Regenrisiko bei {risk['rain']:g} %."))
    return sorted(hints,reverse=True)


def decision(sites,p,cfg,cache,now,kind,text,ctx=None,previous=None):
    """No refresh on a read. Only the scheduled job may send configured location fields."""
    def live(k):
        row=cache.get(k)
        if k in cfg["feeds"] and queries.current(row,now.timestamp()):
            return row["data"]
    d=sites.d
    day,span=outlook.window(queries.normalize(text),now,previous)
    if kind in outlook.FORECAST:
        data=live("weather")
        if not data:
            return queries.render("weather",cfg,cache,now)
        pair=inside(d,p,ctx) if kind=="vent" else None
        return outlook.forecast(kind,data,day,span,now,pair)
    prefs=settings(ctx)
    allowed=permitted(d,p,ctx,"calendar")
    if kind=="departure":
        if not allowed:
            return "Für die Abfahrtsberechnung fehlt die Kalenderfreigabe."
        buffer=next((v for v in (5,10,15,20,30,45,60) if f"einen puffer von {v} minuten" in prefs),10)
        rows=appointments(d,p,day,now)
        if span:
            rows=[r for r in rows if span[0]<=datetime.fromtimestamp(r["due"],now.tzinfo).hour<span[1]]
            if not rows:
                return "Im genannten Zeitraum finde ich keinen kommenden Termin mit Uhrzeit."
        return journey(cfg,rows,day,now,live,buffer)
    if kind=="briefing":
        lines=[f"Stand {now:%H:%M} Uhr."]
        if allowed:
            events=appointments(d,p,day,now)
            if events:
                clock=datetime.fromtimestamp(events[0]["due"],now.tzinfo)
                lines.append(f"Nächster Termin um {clock:%H:%M} Uhr.")
            else:
                lines.append("Heute keine weiteren Termine mit Uhrzeit.")
        if permitted(d,p,ctx,"tasks"):
            n=sum(r["kind"]=="task" and not r["done"] for r in personal.items(d.db,p))
            lines.append(f"Offene Aufgaben insgesamt {n}.")
        hints=ranked(cfg,now,live,prefs)
        if hints:
            lines.append(hints[0][1])
        weather=live("weather")
        if weather and outlook.valid(weather):
            lines.append(f"Draußen {weather['temp']:g} °C.")
        return " ".join(lines) if len(lines)>1 else "Keine aktuellen freigegebenen Angaben für den Tagesüberblick."
    raise ValueError()


def hint(ctx):
    """At most one private in-dialog hint per morning/afternoon, never a new broadcast."""
    from ..initiative import signals
    from ..speakers import capabilities, dialog, privacy
    if (ctx.source!="browser" or ctx.short or ctx.overlap or ctx.stream or privacy.shared_room(ctx)
            or not dialog.Dialogue.advanced(ctx,"initiative")
            or not capabilities.permitted(ctx,"initiative") or capabilities.level(ctx,"initiative","rules")<4
            or not capabilities.permitted(ctx,"location") or capabilities.reason(ctx)):
        return ""
    d=ctx.hub.front.desk
    p=ctx.project
    if d.initiative.private(p) or not d.automation or not d.locations:
        return ""
    cfg_i,active,snooze=d.initiative.config(p)
    who=d.initiative.voice_settings(ctx)
    if (not active or not who or not who["hints"] or min(who["cap"],cfg_i["cap"])<4 or cfg_i["simulate"]
            or d.initiative.throttled(p,cfg_i,int(datetime.now().timestamp()))):
        return ""
    version,epoch,cfg=d.locations.get(p,"home")
    if not cfg or cfg["mode"]!="auto" or not d.locations.active(p,epoch,cfg):
        return ""
    now=datetime.now(geo.zone(cfg["zone"]))
    if not 7<=now.hour<21 or snooze>now.timestamp() or d.life.quiet(p):
        return ""
    stamp=int(now.timestamp())
    if signals.silence(cfg_i,stamp):
        return ""
    prefs=settings(ctx)
    if "alltagshinweise" not in prefs or "ruhe beim arbeiten" in prefs:
        return ""
    if permitted(d,p,ctx,"calendar") and any(e["due"]<=stamp<e["end"] and not e.get("allDay")
            for e in signals.calendar_events(d.db,p,stamp)):
        return ""
    cache=d.locations.cache(p,"home")
    def live(k):
        if k in cfg["feeds"] and queries.current(cache.get(k),now.timestamp()):
            return cache[k]["data"]
    hints=ranked(cfg,now,live,prefs)
    if not hints:
        return ""
    # Consume the normal initiative budget atomically. No name, location or
    # sample in the log. The same half-day stays consumed across restarts.
    bucket=f"{ctx.ident}|{now.date()}|{now.hour>=12}"
    token="outlook-"+hashlib.sha256(bucket.encode()).hexdigest()
    item=signals.Proposal(token,"routine","Alltagshinweis","Freigegebene Standortdaten im Sprachdialog.",hints[0][0])
    ctx.check()
    if not d.initiative.fresh(p,cfg_i,[item],stamp):
        return ""
    payload=d.initiative.review(p,stamp,item,cfg_i)
    payload["permissions"].update({k:d.policy.limit(p,k,ctx.cap) for k in ("location","research","speakers")})
    with d.db:
        changed=d.db.execute("""INSERT OR IGNORE INTO initiative_log
            (project,stamp,token,family,simulation,level,payload,outcome) VALUES(?,?,?,?,0,?,?,?)""",
            (p,stamp,item.token,item.family,payload["level"],json.dumps(payload),"Im Gespräch angeboten")).rowcount
    return " "+hints[0][1] if changed else ""
