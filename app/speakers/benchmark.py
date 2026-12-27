"""Opt-in local voice measurements. No dispatcher, action, saved audio or profile updates."""
import secrets
import time
from . import experiment, inputs, profiles
from .model import ShortSpeech, unit

# The first phrase in each pair supplies a new full, independent identity proof.
PROMPTS = ("Wie viele Termine habe ich heute", "Morgen", "Welche Schrauben liegen im Regal",
           "Die zweite", "Wie viele Batterien sind noch da", "Nur drei",
           "Darf ich noch eine Frage stellen", "Ja")


def prompt(e,reason=""):
    pos=len(e["rows"])
    prompts=experiment.BROWSER if e.get("compare") else PROMPTS
    e.update(phrase=prompts[pos] if pos<len(prompts) else "", token=secrets.token_urlsafe(24))
    return dict(test=True,compare=bool(e.get("compare")),count=pos,total=len(prompts),phrase=e["phrase"],token=e["token"],reason=reason,
                passed=sum(e["rows"]))


async def sample(hub,e,raw,mic=""):
    compare=e.get("compare",False)
    if compare:
        if not inputs.STAMP.fullmatch(mic) or e.setdefault("mic",mic)!=mic:
            raise ValueError()
        if e["version"]!=hub.optimizer.version:
            raise ValueError()
    measurement=None
    p,ident=e["p"],e["test"]
    brief=bool(len(e["rows"])%2)
    anchor=e.pop("anchor",None)
    epoch=hub.sound.epoch
    reason=""
    ok=False
    try:
        if not hub.sound.claim(raw,follow=brief):
            reason="Echo oder wiederholte Aufnahme"
        elif brief and (not anchor or anchor[0]<time.monotonic()):
            reason="Vorherige Stimmprobe fehlt oder abgelaufen"
        else:
            short=False
            try:
                if len(raw)<32000:
                    raise ShortSpeech()
                proof=await hub.worker("speaker",raw)
                person=hub.vault.identify(p,proof)
            except ShortSpeech:
                if not brief or len(raw)>128000:
                    raise
                short=True
                proof=await hub.worker("speaker-follow",raw)
                person=hub.vault.follow_match(p,proof,ident)
            if (not person or person.ident!=ident or not person.level or
                    not hub.vault.fresh(ident,raw)):
                reason="Stimme nicht eindeutig"
            elif brief and float(unit(proof["vector"]) @ anchor[1]) < (.48 if short else .37):
                reason="Sprecherwechsel möglich"
            else:
                if compare:
                    measurement=experiment.unpack(e,await hub.worker("stt-trial",bytes([len(e["rows"])])+raw))
                    ok=any(v["ok"] for v in measurement.values())
                else:
                    result=await hub.worker("stt",raw)
                    if short and not result["text"].strip() and not result.get("uncertain") and not result.get("conflict"):
                        result=await hub.worker("stt-follow",raw)
                    ok=(not result.get("uncertain") and not result.get("conflict") and profiles.normal(result["text"])==profiles.normal(e["phrase"]))
                if not ok:
                    reason="Wortlaut nicht eindeutig"
                if not brief and (compare or ok):
                    e["anchor"]=(time.monotonic()+30,unit(proof["vector"]))
    except ShortSpeech:
        reason="Probe zu kurz"
    except ValueError:
        reason="Stimmprüfung fehlgeschlagen"
    if (hub.enrollment is not e or e["expires"]<=time.monotonic()
            or hub.local(e["sid"])!=p or e["epoch"]!=hub.front.desk.policy.view(p)["epoch"]):
        raise ValueError()
    if epoch!=hub.sound.epoch or hub.sound.muted() or hub.enrollment is not e:
        raise ValueError()
    if compare:
        if e["version"]!=hub.optimizer.version:
            raise ValueError()
        if measurement is None:
            # Do not score an unidentified voice or turn it into a missing ASR result.
            if brief and anchor and anchor[0]>time.monotonic():
                e["anchor"]=anchor
            elif brief:
                e["rows"].pop()
                e["measurements"].pop()
            return prompt(e,(reason or "Probe abgelehnt")+" · Bitte erneut sprechen.")
        e["measurements"].append(measurement)
        if len(e["measurements"])==len(experiment.BROWSER):
            hub.optimizer.finish((p,ident,"browser/0",mic),e["measurements"],revision=e.get("revision",""))
    else:
        hub.quality.test(p,brief,ok)
    e["rows"].append(ok)
    return prompt(e,reason or "Erkannt")
