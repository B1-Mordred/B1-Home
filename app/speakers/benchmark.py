"""Opt-in local voice measurements. No dispatcher, action, saved audio or profile updates."""
import secrets
import time
from . import profiles
from .model import ShortSpeech, unit

# The first phrase in each pair supplies a new full, independent identity proof.
PROMPTS = ("Wie viele Termine habe ich heute", "Morgen", "Welche Schrauben liegen im Regal",
           "Die zweite", "Wie viele Batterien sind noch da", "Nur drei",
           "Darf ich noch eine Frage stellen", "Ja")


def prompt(e,reason=""):
    pos=len(e["rows"])
    e.update(phrase=PROMPTS[pos] if pos<len(PROMPTS) else "", token=secrets.token_urlsafe(24))
    return dict(test=True,count=pos,total=len(PROMPTS),phrase=e["phrase"],token=e["token"],reason=reason,
                passed=sum(e["rows"]))


async def sample(hub,e,raw):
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
                result=await hub.worker("stt",raw)
                if short and not result["text"].strip():
                    result=await hub.worker("stt-follow",raw)
                ok=(not result.get("uncertain") and profiles.normal(result["text"])==profiles.normal(e["phrase"]))
                if not ok:
                    reason="Wortlaut nicht eindeutig"
                elif not brief:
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
    e["rows"].append(ok)
    hub.quality.test(p,brief,ok)
    return prompt(e,reason or "Erkannt")
