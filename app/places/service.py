"""Owner-configured sites. Only the encrypted project database holds private fields."""
import asyncio
from datetime import datetime
import json
import re
import secrets
import time

from .. import authority, device_admin, manual
from . import feeds, geo, queries, outlook
from .update import Updater

SCHEMA="""
CREATE TABLE IF NOT EXISTS locations(
 project TEXT,slot TEXT,version TEXT NOT NULL,epoch INTEGER NOT NULL,config TEXT NOT NULL,
 notified TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(project,slot));
CREATE TABLE IF NOT EXISTS location_cache(
 project TEXT,slot TEXT,kind TEXT,at INTEGER NOT NULL,due INTEGER NOT NULL,
 failures INTEGER NOT NULL,error TEXT NOT NULL,value TEXT NOT NULL, PRIMARY KEY(project,slot,kind));
"""
MODES={"local":"Nur lokal","manual":"Manueller Abruf","auto":"Automatisch"}


class Problem(ValueError):
    pass


def slot_name(slot):
    geo.require(isinstance(slot,str) and re.fullmatch(r"home|term/[a-z][a-z0-9_-]{0,22}",slot))
    return slot


def guard(front,code):
    try:
        authority.credentials(front,code)
    except ValueError as exc:
        raise Problem("Bitte den lokalen Bestätigungscode prüfen.") from exc


class Locations(Updater):
    def __init__(self,desk):
        self.d=desk
        self.db=desk.db
        self.db.executescript(SCHEMA)
        self.wake=asyncio.Event()
        self.lock=asyncio.Lock()
        self.pending={}
        self.requests={}
        self.running=None

    def get(self,p,slot):
        row=self.db.execute("SELECT version,epoch,config FROM locations WHERE project=? AND slot=?",
                            (p,slot)).fetchone()
        return (row[0],row[1],json.loads(row[2])) if row else ("",None,None)

    def cache(self,p,slot):
        return {k:dict(kind=k,at=at,due=due,error=err,failures=f,data=json.loads(value))
                for k,at,due,f,err,value in self.db.execute(
                    "SELECT kind,at,due,failures,error,value FROM location_cache WHERE project=? AND slot=?",
                    (p,slot))}

    def allowed(self,p,cfg,*,operator=None):
        automatic=cfg["mode"]=="auto"
        # A one-off lookup at a public town center uses the normal research ceiling.
        # Precision and autonomous jobs retain their existing higher limits.
        level=4 if automatic else 3 if cfg.get("precise") else 2
        limit = self.d.policy.limit if automatic else self.d.policy.manual_limit
        if operator:
            # One queued manual query, never a recurring job. Revalidate the
            # original browser on each provider and again before committing.
            grant, session = operator
            if cfg["mode"] != "manual":
                raise Problem("Manueller Abruf nicht verfügbar.")
            try:
                grant.verify(self.d, p, session)
            except (ValueError, KeyError, TypeError) as exc:
                raise Problem("Adminzugang beendet.") from exc
        if self.d.front.remote or (not operator and limit(p,"location")<level):
            raise Problem(f"Standort und Projekt benötigen mindestens Stufe {level}.")
        if automatic and (not self.d.automation or self.d.policy.limit(p,"rules")<4):
            raise Problem("Automatik benötigt aktivierte Automatisierung und Regeln auf Stufe 4.")
        if cfg["mode"]!="local" and cfg["feeds"]:
            if not self.d.front.research_enabled or (not operator and limit(p,"research")<level):
                raise Problem(f"Webzugriff und Recherche auf Stufe {level} erforderlich.")

    def defaults(self,p):
        """Use only the capabilities already enabled for this project."""
        if manual.active(self.d.policy, p) and min(
                self.d.policy.limit(p, tool) for tool in ("location", "research")) < 2:
            return dict(mode="local", feeds=[], notice="Nur lokal voreingestellt. Onlineabruf bewusst auswählen.")
        defaults=dict(feeds=["weather","air","news"])
        reasons=[]
        for mode in ("auto","manual","local"):
            try:
                self.allowed(p,dict(defaults,mode=mode))
            except Problem as exc:
                reasons.append(str(exc))
                continue
            notice=""
            if reasons:
                notice=MODES[mode]+" voreingestellt. "+reasons[-1]
            return dict(defaults,mode=mode,notice=notice)
        raise Problem("Standort nicht freigegeben.")

    def profile(self,p,data,old):
        """Saving grants data use to selected services. Missing switches never expand an edit."""
        geo.require(isinstance(data,dict))
        if old:
            return geo.profile(data)
        cfg=dict(self.defaults(p))
        cfg.pop("notice")
        cfg.update(dict(country="DE",zone="Europe/Berlin",postal="",address="",lat=None,lon=None,
                        road="",district="",station="",nearby="",target="",alerts=[]))
        cfg.update(data)
        geo.require(isinstance(cfg["feeds"],list))
        if "feeds" not in data and cfg["country"]=="DE" and cfg["district"]:
            cfg["feeds"].append("warnings")
        cfg.setdefault("precise",self.can_use_point(p) and cfg["mode"]!="local" and cfg["lat"] is not None and
                       any(k in cfg["feeds"] for k in ("weather","air")))
        cfg.setdefault("autoRoute",cfg["mode"]=="auto" and "route" in cfg["feeds"])
        return geo.profile(cfg)

    def active(self,p,epoch,cfg,*,operator=None):
        try:
            self.allowed(p,cfg,operator=operator)
            return self.d.policy.view(p)["epoch"]==epoch
        except Problem:
            return False

    def cancel(self,p,slot):
        self.requests.pop((p,slot),None)
        task=self.pending.get((p,slot))
        if task:
            task.cancel()

    def stop(self,p,slot):
        self.cancel(p,slot)
        self.db.execute("DELETE FROM location_cache WHERE project=? AND slot=?",(p,slot))

    def erase(self,p):
        for slot, in self.db.execute("SELECT slot FROM locations WHERE project=?",(p,)).fetchall():
            self.stop(p,slot)
        self.db.execute("DELETE FROM locations WHERE project=?",(p,))

    def pause(self,p,slot,cfg):
        self.stop(p,slot)
        cfg=dict(cfg,mode="local",alerts=[],precise=False,autoRoute=False)
        self.store(p,slot,cfg)

    def active_versions(self,p):
        rows=self.db.execute("SELECT slot,version,epoch,config FROM locations WHERE project=?",(p,))
        return frozenset((slot,version) for slot,version,epoch,raw in rows
                         if self.active(p,epoch,json.loads(raw)))

    def revoke(self,p,*,keep_versions=()):
        rows=self.db.execute("SELECT slot,version,epoch,config FROM locations WHERE project=?",(p,)).fetchall()
        current=self.d.policy.view(p)["epoch"]
        for slot,version,epoch,raw in rows:
            cfg=json.loads(raw)
            if ((slot,version) in keep_versions and current==epoch+1 and self.active(p,current,cfg)):
                # Change the version as well. A previous lookup must never fill this cache.
                self.cancel(p,slot)
                self.db.execute("UPDATE locations SET epoch=?,version=? WHERE project=? AND slot=? AND epoch=?",
                                (current,secrets.token_hex(12),p,slot,epoch))
                self.wake.set()
            else:
                self.pause(p,slot,cfg)

    def store(self,p,slot,cfg):
        self.db.execute("""INSERT OR REPLACE INTO locations(project,slot,version,epoch,config)
                        VALUES(?,?,?,?,?)""",(p,slot,secrets.token_hex(12),
                                              self.d.policy.view(p)["epoch"],json.dumps(cfg)))

    def can_use_point(self,p):
        return min(self.d.policy.limit(p,"research"),self.d.policy.limit(p,"location"))>=3

    def read(self,p,slot):
        self.d.policy.manual_require(p,"location",2)
        ver,epoch,cfg=self.get(p,slot)
        precise = self.can_use_point(p)
        response=dict(slot=slot,version=ver,canUsePoint=precise or manual.active(self.d.policy,p),
                      defaultPoint=precise,slots=[x[0] for x in self.db.execute(
                      "SELECT slot FROM locations WHERE project=? ORDER BY slot",(p,))],rows=[])
        if not cfg:
            response["defaults"]=self.defaults(p)
            return response
        now=datetime.now(geo.zone(cfg["zone"]))
        ok=self.active(p,epoch,cfg)
        cache=self.cache(p,slot) if ok else {}
        response.update(city=cfg["city"],mode=cfg["mode"],active=ok,zone=cfg["zone"],
                        updating=(p,slot) in self.requests or self.running==(p,slot,ver),
                        precise=cfg["precise"],route="route" in cfg["feeds"],
                        localTime=now.strftime("%d.%m.%Y %H:%M"),
                        sun=queries.render("sun",cfg,cache,now),
                        position="Private Koordinaten" if cfg["lat"] is not None else "Ortsmitte")
        if cfg["mode"]!="local" and ok:
            for k in self.kinds(cfg,True):
                row=cache.get(k,{})
                def clock(when):
                    return datetime.fromtimestamp(when,now.tzinfo).strftime("%d.%m. %H:%M") if when else ""
                label=geo.LABELS[k]
                scope={"nearby":"nearby","traffic":"road","transit":"station","warnings":"district","route":"target"}
                if k in scope:
                    label+=" · "+cfg[scope[k]]
                response["rows"].append(dict(name=label,source=feeds.SOURCES[k],
                    at=clock(row.get("at")),due=clock(row.get("due")) if cfg["mode"]=="auto" and (k!="route" or cfg.get("autoRoute")) else "",
                    stale=bool(row.get("at") and not queries.current(row,now.timestamp())),
                    error=row.get("error",""),text=queries.render(k,cfg,cache,now,history=True)))
        return response

    def select(self,p,text,source="home"):
        slot=source if source.startswith("term/") and self.get(p,source)[0] else "home"
        _,_,cfg=self.get(p,slot)
        return slot,queries.intent(text,cfg)

    def reference(self,p,slot,kind,text,ref=None):
        if kind not in outlook.GOALS|{"weather"} or kind=="briefing":
            return
        version,epoch,cfg=self.get(p,slot)
        if not cfg or not self.active(p,epoch,cfg) or cfg["mode"]=="local":
            return
        now=datetime.now(geo.zone(cfg["zone"]))
        t=queries.normalize(text)
        previous=ref[4] if outlook.follow(t,ref,slot,version) else None
        return ("site",slot,version,kind,outlook.window(t,now,previous)[0])

    async def resolve(self,p,text,ref=None,ctx=None):
        from ..speakers import semantic, capabilities, dialog, targets
        slot,kind=self.select(p,text,ctx.source if ctx else "home")
        if kind:
            return slot,kind
        version,epoch,cfg=self.get(p,slot)
        t=queries.normalize(text)
        if cfg and (kind:=outlook.follow(t,ref,slot,version)):
            return slot,kind
        choices=outlook.candidates(t)
        d=self.d
        if not choices or not cfg or not self.active(p,epoch,cfg) or cfg["mode"]=="local":
            return slot,None
        if (d.initiative.private(p) or d.policy.limit(p,"plan")<2 or d.front.remote
                or dialog.safe(text,500)=="Inhalt gesperrt" or not text.isprintable()):
            return slot,None
        if ctx and (ctx.source.startswith("term/") and not ctx.workspace
                    or not semantic.enabled(ctx,proposal=True) or not capabilities.permitted(ctx,"location")
                    or capabilities.reason(ctx)):
            return slot,None
        if "departure" in choices:
            from .assistant import permitted
            if not permitted(d,p,ctx,"calendar"):
                choices=tuple(k for k in choices if k!="departure")
        if not choices:
            return slot,None
        if ctx:
            choices=d.assistance.ranked(ctx,choices)
            name=await semantic.select(ctx,text,choices,proposal=True)
        else:
            name=await semantic.choose(d.front,text,choices,p,proposal=True)
        if (not self.valid(p,slot,version,epoch,cfg) or d.policy.limit(p,"plan")<2
                or d.initiative.private(p)):
            raise ValueError()
        return slot,targets.Target(name,(text,),(slot,version)) if name in choices else None

    def answer(self,p,slot,kind,text,*,ctx=None,ref=None):
        if kind=="private":
            return "Genaue Standortdaten kannst du nur unter Standort mit dem B1-Anmeldecode oder deiner aktiven Admin-PIN einsehen."
        if self.d.front.remote or self.d.policy.limit(p,"location")<2:
            return "Für Standortauskünfte fehlt die Projektfreigabe."
        _,epoch,cfg=self.get(p,slot)
        if not cfg:
            return "Für dieses Projekt ist noch kein Standort hinterlegt."
        if kind not in queries.LOCAL and (not self.active(p,epoch,cfg) or cfg["mode"]=="local"):
            return "Für diesen Standort ist der Datenabruf deaktiviert."
        cache=self.cache(p,slot) if self.active(p,epoch,cfg) else {}
        now=datetime.now(geo.zone(cfg["zone"]))
        if kind in outlook.GOALS:
            from . import assistant
            previous=ref[4] if outlook.follow(queries.normalize(text),ref,slot,self.get(p,slot)[0]) else None
            body=assistant.decision(self,p,cfg,cache,now,kind,text,ctx,previous)
        else:
            body=queries.render(kind,cfg,cache,now,"morgen" in queries.normalize(text).split())
        if kind=="site":
            return body
        return cfg["city"]+" · "+body

    def local_editor(self,p,s):
        return self.d.policy.manual_limit(p,"location")<2 and self.d.manual_setup_eligible(p,s)

    def require_delete(self,p,s,profile):
        if not (profile and profile["mode"]=="local" and device_admin.system(self.d,p,s)):
            self.d.policy.manual_require(p,"location",2)

    async def request(self,p,s,a):
        slot=slot_name(a["slot"])
        verb=a["verb"]
        ver,epoch,cfg=self.get(p,slot)
        if verb=="read":
            if self.local_editor(p,s):
                return {"setupOnly":True}
            return self.read(p,slot)
        if verb=="configure" and self.local_editor(p,s):
            guard(self.d.front,a.get("code",""))
            if cfg and cfg["mode"]!="local":
                raise Problem("Bestehende Abruffreigabe zuerst in den Standortrechten prüfen.")
            return dict(version=ver,config=cfg,canDelete=bool(cfg and device_admin.system(self.d,p,s)),
                        slots=[row[0] for row in self.db.execute(
                "SELECT slot FROM locations WHERE project=? ORDER BY slot",(p,))])
        if a.get("version")!=ver:
            raise Problem("Standort wurde geändert. Bitte neu laden.")
        if verb=="pause" and cfg:
            with self.db:
                self.pause(p,slot,cfg)
            return {"text":"Abrufe gestoppt. Ortsdaten der Anbieter wurden gelöscht."}
        if verb=="edit" and cfg:
            self.d.policy.manual_require(p,"location",2)
            guard(self.d.front,a.get("code",""))
            return dict(config=cfg)
        if verb in ("refresh","route") and cfg:
            self.allowed(p,cfg)
            if cfg["mode"]=="local" or not self.active(p,epoch,cfg):
                raise Problem("Abruf zuerst neu freigeben.")
            if verb=="route":
                geo.require("route" in cfg["feeds"])
            if self.running==(p,slot,ver) or (p,slot) in self.requests:
                raise Problem("Dieser Standort wird bereits aktualisiert.")
            # Queue only the confirmed version. Recheck permissions before each request.
            operator = None
            if cfg["mode"]=="manual" and manual.session(self.d,p) is s:
                operator = (self.d.device_admin(p,s), s)
            self.requests[p,slot]=(ver,verb=="route",time.monotonic()+120,operator)
            self.wake.set()
            return self.read(p,slot)
        if verb=="save" and "code" in a and self.local_editor(p,s):
            # No defaults for external requests, no queued refresh or access to cached results.
            new=geo.profile(a["config"])
            if new["mode"]!="local" or cfg and cfg["mode"]!="local":
                raise Problem("Nur lokale Standortprofile sind hier freigegeben.")
            return self.commit(p,s,(slot,ver,json.dumps(new)),a)
        if verb=="save":
            new=self.profile(p,a["config"],cfg) if "code" in a else geo.profile(a["config"])
            self.allowed(p,new)
            if "code" in a:
                # The form shows purpose, precision, destinations and cadence before saving.
                # Older clients may still use the standard two-step confirmation below.
                return self.commit(p,s,(slot,ver,json.dumps(new)),a)
            detail=slot+" · "+new["city"]+" ("+new["country"]+") · "+MODES[new["mode"]]
            if new["mode"]!="local" and new["feeds"]:
                detail+="\nExterne Abrufe · "+", ".join(feeds.SOURCES[k] for k in self.kinds(new,True))
                detail+="\nOrt und Land bzw. Ortsmitte und ausgewählte öffentliche Kennungen."
                for field in ("district","road","station","nearby","target"):
                    if new[field] and {"district":"warnings","road":"traffic","station":"transit",
                                       "nearby":"nearby","target":"route"}[field] in new["feeds"]:
                        detail+=" · "+new[field]
                if "route" in new["feeds"]:
                    frequency="alle 24 Stunden" if new["autoRoute"] else "nur auf Abruf"
                    detail+=f"\nFahrzeit {frequency} über OSRM zwischen öffentlichen Ortsmitten."
                if new["precise"]:
                    detail+="\nACHTUNG · Eigene GPS-Koordinaten für Wetter/Luft an Open-Meteo übermitteln."
            if new["alerts"]:
                detail+="\nLokale Projekthinweise aktiviert."
            detail+="\nBisherige Standortdaten und Abrufe ersetzen. Adresse und PLZ bleiben lokal."
        elif verb=="delete" and cfg:
            self.require_delete(p,s,cfg)
            new=None
            detail=slot+" · Standort und abgerufene Daten löschen?"
        else:
            raise ValueError()
        token=secrets.token_hex(20)
        payload=(slot,ver,json.dumps(new))
        s["deskPending"]=(p,token,time.monotonic()+90,"location",payload,self.d.revision.get(p,0))
        return dict(token=token,preview=p+"\n"+detail)

    def commit(self,p,s,payload,data):
        slot,ver,raw=payload
        current,_,existing=self.get(p,slot)
        if current!=ver:
            raise Problem("Veraltete Vorschau. Bitte neu laden.")
        guard(self.d.front,data.get("code",""))
        cfg=json.loads(raw)
        if cfg is None:
            self.require_delete(p,s,existing)
            self.d.require_owner_session(p,s)
            if self.d.initiative.private(p):
                raise ValueError()
        local_only=bool(cfg and self.local_editor(p,s))
        if cfg:
            valid=geo.profile(cfg)
            if local_only:
                if valid["mode"]!="local":
                    raise Problem("Nur lokale Standortprofile sind hier freigegeben.")
            else:
                self.allowed(p,valid)
            if not ver and slot!="home" and self.db.execute(
                    "SELECT COUNT(*) FROM locations WHERE project=? AND slot!='home'",(p,)).fetchone()[0]>=8:
                raise Problem("Maximal acht Terminalstandorte pro Projekt.")
        with self.db:
            self.stop(p,slot)
            if cfg:
                self.store(p,slot,cfg)
                if not local_only:
                    self.wake.set()
            else:
                self.db.execute("DELETE FROM locations WHERE project=? AND slot=?",(p,slot))
        return dict(text="Standort gespeichert." if cfg else "Standort gelöscht.")
