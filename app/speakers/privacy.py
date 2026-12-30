"""Ephemeral routing exclusively to the owner's authenticated session. Fixed local reads only."""
import time
from . import capabilities, dialog, profiles, routing


class Inbox:
    def __init__(self,hub):
        self.h=hub
        self.rows={}

    def check(self,sid,p,ident):
        h=self.h
        if sid!=h.owner or p!=h.project or not h.valid() or h.state(sid)!="verified":
            raise ValueError()
        person=next((v for v in h.vault.profiles(p) if v.ident==ident),None)
        if not person or person.level<3 or not {"handoff","context"}<=set(person.rights):
            raise ValueError()
        for tool in ("speakers","memory"):
            h.front.desk.policy.require(p,tool,3,person.level)
        return person

    def manage(self,sid,p,ident,action):
        person=self.check(sid,p,ident)
        key=(sid,p,ident,self.h.serial)
        if action=="inbox":
            self.rows[key]=(time.monotonic()+900,None)
            return dict(text="Privater Empfang für dieses Profil für 15 Minuten aktiviert.")
        until,item=self.rows.get(key,(0,None))
        if not item or until<=time.monotonic():
            raise ValueError()
        expires,tool,answer=item
        self.rows[key]=(until,None)
        self.h.front.desk.policy.require(p,tool,3,person.level)
        if expires<=time.monotonic() or tool not in person.rights:
            raise ValueError()
        return dict(text=answer)

    def send(self,ctx,intent):
        """Do not generate a public answer first. No command, tool result or transcript in history."""
        if (ctx.short or ctx.overlap or intent.name not in dialog.READ or intent.level!=3
                or not dialog.Dialogue.advanced(ctx,"handoff")):
            raise ValueError()
        ctx.intent=intent
        capabilities.enforce(ctx)
        h=self.h
        self.check(h.owner,ctx.project,ctx.ident)
        key=(h.owner,ctx.project,ctx.ident,h.serial)
        until,item=self.rows.get(key,(0,None))
        now=time.monotonic()
        if until<=now or item and item[0]>now:
            return "Kein freier privater Empfang. Bitte am persönlichen Gerät prüfen."
        if capabilities.level(ctx,intent.tool)<3:
            raise ValueError()
        text=dialog.read(ctx,intent)
        ctx.check()
        self.rows[key]=(until,(now+90,intent.tool,text))
        return "Die private Antwort liegt 90 Sekunden zum Abruf bereit."

    def expire(self,now):
        self.rows={k:(end,v if v and v[0]>now else None) for k,(end,v) in self.rows.items() if end>now}


def monitored(ctx):
    stream = ctx.stream
    return bool(stream and "scene" in ctx.rights and "presence" in getattr(stream, "flags", ())
                and capabilities.level(ctx, "cameras", "vision") >= 3)


def shared_room(ctx):
    if not monitored(ctx):
        return False
    # The first observations and an expired feed have no established count.
    count = getattr(ctx.stream.scene, "count", None)
    return count is None or count > 1


def route(ctx,text,shared=False):
    from .commands import parse
    phrase=profiles.normal(text)
    explicit=phrase.startswith("antworte privat ")
    if not explicit and not shared:
        return None
    if not text.isprintable() or len(text)>500 or dialog.safe(text,500)=="Inhalt gesperrt":
        raise ValueError()
    command=phrase.removeprefix("antworte privat ")
    intent=parse(command)
    if not explicit and intent.name not in dialog.READ:
        return None
    return deliver(ctx, intent)


def deliver(ctx, intent):
    answer=ctx.hub.inbox.send(ctx,intent)
    # A subsequent "nochmal" must never turn a private read into a public reply.
    from .commands import Intent
    ctx.hub.dialog.references.pop(routing.scope(ctx),None)
    ctx.hub.dialog.room_reports.pop(dialog.Dialogue.key(ctx),None)
    ctx.intent=Intent("capabilities",1,"speakers","private")
    ctx.report=None
    return answer
