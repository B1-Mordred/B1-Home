"""Finite project steps, checked against the live ledger and the local calendar."""
from datetime import datetime
import time
from .. import personal
from ..inventory import workshop, Problem


def overview(d,p,steps,lines,now=None):
    """Fit ordered whole steps into real gaps. Never promise an unmodelled completion."""
    stamp=int(time.time()) if now is None else now
    slots=[]
    calendar=workshop.weekend(d,p,stamp,slots=slots)
    materials=(workshop.summary(lines) if lines or not steps else
               "Die Materiallage ist ohne erfasste Stückliste offen.")
    open_steps=[s for s in steps if not s["done"]]
    if not steps:
        return calendar+" "+materials+" Die benötigte Bauzeit ist offen. Bitte Arbeitsschritte und Werkzeugbedarf ergänzen."
    if not open_steps:
        return calendar+" "+materials+" Alle hinterlegten Schritte sind als erledigt markiert."
    tools={}
    for step in open_steps:
        if step["item"] and step["item"] not in tools:
            try:
                tool=d.inventory.get(p,step["item"])
            except (ValueError,Problem):
                tools[step["item"]]=("Werkzeugzuordnung prüfen",False)
            else:
                usable=tool["kind"]=="asset" and tool["planned"]>=1 and not tool.get("archived")
                tools[step["item"]]=(tool["name"],usable)
    missing=[name for name,ok in tools.values() if not ok]
    minutes=sum(s["minutes"] for s in open_steps)
    available=sum((b-a)//60 for a,b in slots)
    schedule=[]
    i=0
    def clock(t):
        local=datetime.fromtimestamp(t,personal.ZONE)
        return ("Sa " if local.weekday()==5 else "So ")+local.strftime("%H:%M")
    for step in open_steps:
        duration=step["minutes"]*60
        while i<len(slots) and slots[i][1]-slots[i][0]<duration:
            i+=1
        if i==len(slots):
            break
        a,b=slots[i]
        schedule.append(f"{clock(a)} · {step['name']} ({step['minutes']} Min.)")
        slots[i]=(a+duration,b)
    elapsed=f"{minutes} Min. Aufwand, {available} Min. frei. {len(steps)-len(open_steps)} von {len(steps)} Schritten erledigt."
    equipment=("Fehlende Werkzeuge · "+", ".join(missing)+"." if missing else
               "Hinterlegte Werkzeuge sind verfügbar." if tools else "Kein Werkzeugbedarf hinterlegt.")
    fits=len(schedule)==len(open_steps)
    blocked=not lines or any(not v["id"] or v.get("gap") for v in lines)
    verdict=("Die Zeit reicht für die geplanten Schritte nicht." if not fits else
             "Zeitlich möglich. Die Ausstattung muss noch geprüft werden." if missing or blocked else
             "Nach den erfassten Angaben ist die Fertigstellung möglich.")
    details=" ".join((verdict,elapsed,equipment,materials,calendar))
    if schedule:
        details+=" Zeitvorschlag bei vollständiger Ausstattung · "+" · ".join(schedule)+"."
    if not fits:
        details+=" Ohne Zeitfenster · "+", ".join(s["name"] for s in open_steps[len(schedule):])+"."
    if any(v.get("gap") for v in lines):
        details+=" Die Lieferung ist offen. Für die Preis- und Lieferzeitprüfung frag „Was würde das kosten?“."
    return details
