"""Local read routing and expiring references, shared by browser, voice and room terminals."""
import re
import time
from . import dialog, profiles

TTL = 120
# Repeatable read-only requests. Never retain or redispatch an action or a model response.
READS = {"calendar","tasks","files","inventory","world","nodes","vacuum","scene","why","info","capabilities"}
REPLAY = {"noch einmal","nochmal","noch mal","wiederhole das","prüfe das erneut","aktualisiere das"}
PRICE = {"was würde das kosten","was kostet das","wie teuer ist das","und was kostet das",
         "was kosten die","was würde das insgesamt kosten","was kosten die fehlenden teile"}


def readonly(intent):
    if intent.name not in READS or intent.name=="capabilities" and intent.arg=="private":
        return False
    return (intent.name != "nodes" or intent.arg=="raumstatus") and (
        intent.name != "scene" or intent.arg in {"presence","events","locate"}) and (
        intent.name != "world" or intent.arg in {"where","next"}) and (
        intent.name != "vacuum" or intent.arg=="status") and (
        intent.name!="inventory" or intent.arg not in {"price","sendPrice","cancelPrice"})


def scope(ctx):
    return (*dialog.Dialogue.key(ctx), getattr(ctx,"sid",""), getattr(ctx,"mic",""), ctx.serial)


def topic(ref):
    if ref[0]=="read":
        return ref[1].name
    return ref[0]


def update(previous,ref):
    # Only IDs or validated read intents can survive a topic switch. A quote
    # challenge or a clarification is exclusively for the next turn.
    now=time.monotonic()
    tail=[]
    items=int(ref[0]=="item")
    for end,r in previous:
        if end<=now or topic(r) in {"quote","choice","site","help"}:
            continue
        if r[0]=="item":
            if items>=3 or ref[0]=="item" and ref[1]==r[1]:
                continue
            items+=1
        elif topic(r)==topic(ref):
            continue
        tail.append((end,r))
    return [(now+TTL,ref),*tail[:7]]


def select(saved,text):
    if not saved:
        return None
    t=profiles.normal(text)
    latest=saved[0][1]
    topics={topic(r):r for _,r in reversed(saved)}
    if re.fullmatch(r"(?:und )?wo (?:liegen|lagern|sind) die (.+) von vorhin",t):
        items=tuple(r[1] for _,r in saved if r[0]=="item")
        if items:
            return ("items",items)
    if t in {"zurück zum vorletzten artikel","nochmal der vorletzte artikel"}:
        items=[r for _,r in saved if r[0]=="item"]
        return items[1] if len(items)>=2 else None
    if t in {"nein die anderen","nein die andere","nein den anderen","nein das andere","doch die anderen"}:
        return topics.get("choice") or topics.get("item")
    if latest[0]=="quote" and t.startswith(("ich bestätige","preissuche","preisabfrage")):
        return latest
    if t.startswith(("zurück zum projekt","zurück zur stückliste","was fehlt für das projekt")):
        return topics.get("plan")
    if t.startswith(("und die termine","und meine termine","zurück zum kalender")):
        return topics.get("calendar")
    if t.startswith(("zurück zu den aufgaben","und die aufgaben")):
        return topics.get("tasks")
    if t.startswith(("zurück zum artikel","zurück zum inventar","was steht im datenblatt","lies das datenblatt",
                     "welche eigenschaften","wo liegen die","und wo liegen","wo lagern die","und wie viele sind",
                     "wie viele sind reserviert","wie viele davon sind reserviert")):
        return topics.get("item")
    return latest


def active(saved):
    now=time.monotonic()
    return [(end,ref) for end,ref in saved if end>now]


def begin(ctx,text=""):
    store = getattr(ctx.hub, "dialog", None)
    if not store or not ctx.ident:
        return None
    store.expire()
    saved = store.references.pop(scope(ctx), None)
    if not dialog.Dialogue.allowed(ctx):
        return None
    epoch = ctx.hub.front.desk.policy.view(ctx.project)["epoch"]
    ctx.topics=active(saved[2]) if saved and saved[1]==epoch and not dialog.SHIFT.match(text) else []
    return select(ctx.topics,text)


def retain(ctx):
    """Allow a chat interlude without renewing a prior read or keeping consent alive."""
    if not dialog.Dialogue.allowed(ctx):
        return
    keep=[(end,r) for end,r in active(getattr(ctx,"topics",())) if topic(r) not in {"quote","choice","site","help"}]
    if keep:
        epoch=ctx.hub.front.desk.policy.view(ctx.project)["epoch"]
        ctx.hub.dialog.references[scope(ctx)]=(max(end for end,_ in keep),epoch,keep)


def remember(ctx, ref):
    if not ref or not dialog.Dialogue.allowed(ctx) or not getattr(ctx.hub,"dialog",None):
        return
    epoch = ctx.hub.front.desk.policy.view(ctx.project)["epoch"]
    refs = ctx.hub.dialog.references
    if len(refs)>=128:
        refs.pop(next(iter(refs)))
    refs[scope(ctx)] = (time.monotonic()+TTL, epoch, update(getattr(ctx,"topics",()),ref))


def typed(session, policy, project):
    saved = session.pop("toolRef", None)
    if (saved and saved[0]>time.monotonic() and saved[1:3]==(project,policy.view(project)["epoch"])
            and policy.limit(project,"memory")>=2):
        return active(saved[3])
    return []


def follow(text, ref):
    """References carry stable IDs or a safe read intent, never a permission."""
    if not ref:
        return
    from .commands import Intent
    t = profiles.normal(text)
    if ref[0]=="choice" and (t in {"1","2","3"} or re.fullmatch(
            r"(?:nein |ich meine )?(?:den |die |das |der |nummer |mit code )?(?:erste[nr]?|zweite[nr]?|dritte[nr]?|eins|zwei|drei|[123])",t)
            or t.startswith(("mit code ","ich meine "))):
        return Intent("inventory",3,"inventory","choose",text)
    if ref[0] in ("item","items"):
        if m:=re.fullmatch(r"(?:und )?wo (?:liegen|lagern|sind) die (.+) von vorhin",t):
            return Intent("inventory",3,"inventory","back",m[1])
    if t in {"zurück zum kalender","zurück zu den aufgaben","zurück zum artikel","zurück zum inventar",
             "zurück zum vorletzten artikel","nochmal der vorletzte artikel",
             "zurück zum projekt","zurück zur stückliste","und die aufgaben"}:
        t="nochmal"
    if ref[0] == "read":
        previous = ref[1]
        if t in REPLAY and readonly(previous):
            return previous
        if (previous.name in ("calendar", "tasks") and previous.arg != "next"
                and re.fullmatch(r"(?:und )?(?:die )?(?:restlichen|weiteren|nächsten(?: drei)?)(?: bitte)?", t)):
            # Carry an offset only. The reader always rechecks access and fetches current rows.
            arg = "" if previous.arg == "count" else previous.arg.removeprefix("count-")
            offset = 0 if previous.arg.startswith("count") else int(previous.value or 0) + 3
            return Intent(previous.name, 3, previous.name, arg, str(offset))
        if previous.name in ("calendar","tasks") and t.removeprefix("und ") in ("welche","welche denn","zeige sie","welche sind das"):
            arg = "" if previous.arg == "count" else previous.arg.removeprefix("count-")
            return Intent(previous.name, 3, previous.name, arg)
        if previous.name == "tasks" and re.fullmatch(r"und (?:(?:die |meine )?aufgaben )?(?:morgen|heute|übermorgen)", t):
            return Intent("tasks", 3, "tasks", ("count-" if previous.arg.startswith("count") else "") + t.split()[-1])
        if previous.name=="calendar" and re.fullmatch(r"und (?:(?:die |meine )?termine )?(?:morgen|heute|übermorgen)",t):
            day = t.split()[-1]
            prefix = "count-" if previous.arg.startswith("count-") else ""
            if "remaining-" in previous.arg:
                prefix += "remaining-"
            return Intent("calendar", 3, "calendar", prefix + day)
        if previous.name=="files" and (m:=re.fullmatch(r"und (?:was steht dort )?(?:zu|über) (.{2,100})",t)):
            return Intent("files",3,"files",m[1])
    if ref[0]=="item":
        if t in {"was steht im datenblatt","was steht im datenblatt dazu","lies das datenblatt","was steht dazu im datenblatt"}:
            return Intent("inventory",3,"inventory","document")
        if t in {"welche eigenschaften hat das","welche eigenschaften hat der artikel","was sind die eigenschaften"}:
            return Intent("inventory",3,"inventory","properties")
    if ref[0] in ("item","shopping","plan","forecast"):
        if t in PRICE and ref[0]!="forecast":
            return Intent("inventory",3,"inventory","price")
        if t in REPLAY or t in {"und welche fehlen","welche fehlen","was fehlt davon"}:
            return Intent("inventory",3,"inventory","again")


def plan(text):
    """Compile explicit conjunctions to at most seven deterministic local reads."""
    from .. import pixels
    from ..places import queries, outlook
    from .commands import parse, Intent
    if len(text)>500 or not text.isprintable() or text.startswith("/") or pixels.SECRET.search(text):
        return ()
    parts=re.split(r"\s+(?:und|sowie|außerdem|ausserdem) (?:dann )?(?=(?:welche|was|wie|wo|habe|haben|zeige|inventar|termine|"
                   r"wann|kann|brauche|regnet|wetter|aufgaben|einkaufsliste|stückliste|meine)\b)", profiles.normal(text))
    if not 2<=len(parts)<=7:
        return ()
    steps=[]
    for part in parts:
        kind=queries.intent(part,None,allow_unset=True)
        if kind in outlook.FORECAST|{"weather","traffic","warnings","air","transit","route","sun"}:
            steps.append(Intent("location",3,"location",part,"local" if kind in queries.LOCAL else "online"))
            continue
        try:
            intent=parse(part)
        except ValueError:
            return ()
        if intent.name in dialog.READ or (intent.name=="inventory" and intent.arg in {
                "lookup","shopping","forecast","low","plan","list","place","enough","alternatives"}):
            steps.append(intent)
        else:
            return ()
    return tuple(steps)


def combine(desk,project,steps,*,ctx=None,session=None,room_check=None):
    """Validate the entire plan before the first read. No external calls, writes or model prompts."""
    from ..inventory import commands as stock, Problem
    from . import capabilities
    inv=desk.inventory
    sites={}
    for step in steps:
        if step.name=="location":
            loc=desk.locations
            slot,kind=loc.select(project,step.arg,ctx.source if ctx else "home")
            _,epoch,cfg=loc.get(project,slot)
            if (not cfg or not kind or desk.initiative.private(project) or not loc.active(project,epoch,cfg)
                    or step.value=="online" and (cfg["mode"]=="local" or ctx and capabilities.reason(ctx))):
                raise Problem("Für die kombinierte Frage fehlen Standort oder Freigaben.")
            sites[step]=(slot,kind)
        if step.name=="inventory":
            inv.ensure(project,1,session)
        else:
            desk.policy.require(project,step.tool,1)
        if ctx:
            if ctx.short or ctx.overlap or not capabilities.permitted(ctx,step.name):
                raise Problem("Für die kombinierte Frage fehlen persönliche Leserechte.")
            ctx.intent=step
            capabilities.enforce(ctx)
            ctx.check()
            if room_check:
                room_check(project,3,"speakers","terminals",step.tool)
            if step.name=="inventory" and step.arg in {"plan","enough","alternatives"} and not capabilities.permitted(ctx,"partner"):
                raise Problem("Für die Materialplanung fehlt die persönliche Werkstattfreigabe.")
    answers, refs=[],[]
    for step in steps:
        if step.name=="location":
            slot,kind=sites[step]
            answer=desk.locations.answer(project,slot,kind,step.arg,ctx=ctx)
            ref=desk.locations.reference(project,slot,kind,step.arg)
        elif step.name=="inventory":
            answer,ref=stock.read(inv,project,step.arg,step.value,spoken=ctx is not None)
        else:
            answer,ref=dialog.local_read(desk,project,step),("read",step)
        if ref and ref[0]=="choice":
            return answer,[ref]
        answers.append(answer)
        if ref:
            refs.append(ref)
    return " ".join(answers),refs


def speak_plan(ctx,steps,room_check=None):
    from ..inventory import Problem
    if ctx.short or ctx.overlap:
        raise ValueError()
    try:
        full,refs=combine(ctx.hub.front.desk,ctx.project,steps,ctx=ctx,room_check=room_check)
    except Problem as exc:
        from .commands import Intent
        ctx.intent=Intent("capabilities",1,"speakers","unavailable")
        ctx.combined=True
        ctx.check()
        return str(exc)
    if refs and dialog.Dialogue.allowed(ctx):
        for ref in refs[:-1]:
            ctx.topics=update(ctx.topics,ref)
        remember(ctx,refs[-1])
    ctx.combined=True
    if len(full)>380:
        spoken=full[:379].rsplit(" ",1)[0].rstrip()+"…"
        ctx.display=(spoken,full)
        return spoken
    return full


def corrected(text):
    """Replace a false start only if both clauses are independently permitted local reads."""
    from .commands import parse
    if dialog.CORRECT.match(text):
        return text  # A leading "Bitte, nein, ich meinte …" has no first request to replace.
    parts=re.split(r"\s+nein (?:ich meinte|ich meine|stattdessen) ",profiles.normal(text))
    if len(parts)!=2:
        return text
    try:
        parse(text)  # Apply the original length, control character and secret checks before normalization.
        pair=[parse(part) for part in parts]
    except ValueError:
        raise ValueError("Bitte wiederhole die vollständige Anfrage.") from None
    if not all(i.name in dialog.READ or i.name=="inventory" and i.arg in
               {"lookup","list","shopping","low","plan","forecast"} for i in pair):
        raise ValueError("Eine Aktion bitte als neuen Auftrag stellen.")
    return parts[1]


def learned(d,p,text):
    from .commands import Intent
    if (not text.isprintable() or len(text)>80 or text.lstrip().startswith("/") or
            not re.fullmatch(r"[a-zA-ZäöüÄÖÜß ]+[.?!]?",text) or dialog.safe(text,80)=="Inhalt gesperrt"):
        return None
    target=d.assistance.resolve(p,text)
    if target in {"today","calendar","tomorrow"}:
        return Intent("calendar",3,"calendar","morgen" if target=="tomorrow" else "heute")
    if target=="tasks":
        return Intent("tasks",3,"tasks")
    if target in {"shopping","plan","forecast"}:
        return Intent("inventory",3,"inventory",target)


def brief_choice(ctx,intent):
    return bool(ctx.short and not ctx.overlap and ctx.previous=="inventory" and
                ctx.reference and ctx.reference[0]=="choice" and intent.name=="inventory"
                and intent.arg=="choose" and re.fullmatch(
                r"(?:(?:den|die|das|der|nummer) )?(?:erste[nr]?|zweite[nr]?|dritte[nr]?|eins|zwei|drei|[123])",
                profiles.normal(intent.value)))
