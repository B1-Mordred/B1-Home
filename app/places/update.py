"""One bounded background job. Never enqueue URLs from responses, models or clients."""
import asyncio
from datetime import datetime
import json
import time

from .. import research, storage
from . import feeds, geo, queries, outlook

UNAVAILABLE=(*research.WEB_ERRORS,AttributeError,IndexError,OverflowError)
HINTS=dict(rain="Heute sind mindestens 65 % Niederschlagswahrscheinlichkeit vorhergesagt.",
           frost="Die vorhergesagte Tiefsttemperatur liegt heute bei 0 °C oder darunter.",
           dark="Die Sonne ist untergegangen.",
           warning="Warnmeldung vorhanden. Bitte die amtliche Quelle prüfen.")


class Busy(ValueError):
    """The local service has not sent a provider request."""


class Updater:
    @staticmethod
    def kinds(cfg,route=False):
        selected=set(cfg["feeds"])
        kinds=[]
        if (selected & {"weather","air"} and not cfg["precise"] or "route" in selected
                or cfg["lat"] is None and (selected or "dark" in cfg["alerts"])):
            kinds.append("center")
        if "route" in selected:
            kinds.append("target")
        return kinds+[k for k in feeds.INTERVAL if k in selected and (k!="route" or route or cfg.get("autoRoute"))]

    @staticmethod
    def params(k,cfg,cache,now):
        if k in ("center","target","news","nearby"):
            data=dict(kind="center" if k=="target" else k,
                      city=cfg["target"] if k=="target" else cfg["city"],country=cfg["country"])
            if k=="nearby":
                data.update(topic=cfg["nearby"])
            return data
        if k in ("weather","air","route"):
            def center(name):
                if not queries.current(cache.get(name),now):
                    return None
                r=cache[name]["data"]
                return r["lat"],r["lon"]
            xy=(cfg["lat"],cfg["lon"]) if cfg["precise"] and k!="route" else center("center")
            if not xy:
                return None
            data=dict(kind=k,lat=xy[0],lon=xy[1])
            if k=="route":
                goal=center("target")
                if not goal:
                    return None
                data.update(toLat=goal[0],toLon=goal[1])
            return data
        if k=="traffic" and cfg["lat"] is None and not queries.current(cache.get("center"),now):
            return None
        return dict(kind=k,code=cfg[{"traffic":"road","warnings":"district","transit":"station"}[k]])

    async def pull(self,data):
        from ..web import SEARCH
        front=self.d.front
        feeds.parameters(data)
        async with front.http.post(SEARCH+"/location",headers=front.research_headers,
                                   json=data,allow_redirects=False,timeout=25) as result:
            if result.status==429:
                raise Busy()
            if result.status!=200:
                raise ValueError()
            value=await result.json()
            geo.require(isinstance(value,dict))
            return value

    def valid(self,p,slot,version,epoch,cfg,*,operator=None):
        return self.get(p,slot)[0]==version and self.active(p,epoch,cfg,operator=operator)

    async def update(self,p,slot,version,epoch,cfg,k,cache,*,operator=None):
        now=int(time.time())
        previous=cache.get(k,{})
        value,at=previous.get("data"),previous.get("at",0)
        data=self.params(k,cfg,cache,now)
        problem="Quelle nicht erreichbar oder Daten unvollständig."
        try:
            if data is None:
                problem="Keine eindeutige aktuelle Ortsmitte verfügbar."
                raise ValueError()
            task=asyncio.create_task(self.pull(data))
            self.pending[p,slot]=task
            try:
                result=await task
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                return
            finally:
                self.pending.pop((p,slot),None)
            now=int(time.time())
            if k in ("center","target"):
                problem="Ort nicht eindeutig gefunden. Schreibweise und PLZ prüfen."
                selection=cfg if k=="center" else dict(city=data["city"],postal="")
                place=geo.choose(result["places"],selection)
                result={f:place[f] for f in ("lat","lon","zone","city")}
            elif k=="traffic":
                xy=queries.coordinate(cfg,cache)
                nearby=sorted((geo.distance(xy,(x["lat"],x["lon"])),x["text"]) for x in result["items"])
                result=dict(items=[dict(text=f"{dist:.0f} km · {name}") for dist,name in nearby if dist<=50][:8])
            if k=="weather" and not outlook.valid(result):
                problem="Widersprüchliche Wetterwerte. Letzter gültiger Stand beibehalten."
                raise ValueError()
            geo.require(queries.current(dict(kind=k,data=result,at=now),now))
            queries.display(k,result,datetime.fromtimestamp(now,geo.zone(cfg["zone"])))
            at,value=now,result
            error,failures,due="",0,now+feeds.INTERVAL[k]
        except UNAVAILABLE as exc:
            failures=min(10,previous.get("failures",0)+1)
            error=problem
            due=now+min(60*2**(failures-1),feeds.INTERVAL[k],21600)
            if isinstance(exc,Busy):
                error="Lokaler Recherchedienst ausgelastet. " + (
                    "Bitte in einer Minute erneut abrufen." if cfg["mode"]!="auto" or
                    k=="route" and not cfg.get("autoRoute") else "Neuer Versuch in einer Minute.")
                due=now+60
            elif k=="route" and data is not None:
                # Avoid repeated requests to the public routing service during outages.
                due=max(due,now+3600)
        if not self.valid(p,slot,version,epoch,cfg,operator=operator):
            return
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO location_cache VALUES(?,?,?,?,?,?,?,?)",
                            (p,slot,k,at,due,failures,error,json.dumps(value)))
        cache[k]=dict(kind=k,at=at,due=due,data=value,failures=failures,error=error)

    async def refresh(self,p,slot,version,*,manual=False,route=False,operator=None):
        async with self.lock:
            actual,epoch,cfg=self.get(p,slot)
            if (not cfg or actual!=version or cfg["mode"]=="local" or not self.active(p,epoch,cfg,operator=operator)
                    or not manual and cfg["mode"]!="auto"):
                return
            cache=self.cache(p,slot)
            for k in self.kinds(cfg,route):
                if not self.valid(p,slot,version,epoch,cfg,operator=operator):
                    return
                if route and k not in ("center","target","route"):
                    continue
                prev=cache.get(k)
                force=manual and k not in ("center","target","route")
                if prev and time.time()<prev["due"] and (not force or prev["failures"] or time.time()<prev["at"]+60):
                    continue
                await self.update(p,slot,version,epoch,cfg,k,cache,operator=operator)
                if not manual:
                    if self.requests:
                        return
                    await asyncio.sleep(.35)
            if not operator and cfg["alerts"] and self.valid(p,slot,version,epoch,cfg,operator=operator):
                self.alert(p,slot,cfg,cache,datetime.now(geo.zone(cfg["zone"])))

    def alert(self,p,slot,cfg,cache,now):
        seen=json.loads(self.db.execute("SELECT notified FROM locations WHERE project=? AND slot=?",
                                       (p,slot)).fetchone()[0])
        date=now.date().isoformat()
        hits=set()
        if queries.current(cache.get("weather"),now.timestamp()):
            for x in cache["weather"]["data"]["days"]:
                if x["day"]==date:
                    if x["rain"]>=65:
                        hits.add("rain")
                    if x["low"]<=0:
                        hits.add("frost")
        if queries.current(cache.get("warnings"),now.timestamp()) and any(
                not x["expires"] or x["expires"]>now.timestamp() for x in cache["warnings"]["data"]["items"]):
            hits.add("warning")
        if "dark" in cfg["alerts"] and (xy:=queries.coordinate(cfg,cache)):
            sun=geo.events(*xy,now)
            if not isinstance(sun,str) and 0<=now.timestamp()-sun[1].timestamp()<3600:
                hits.add("dark")
        for key in cfg["alerts"]:
            if key in hits and seen.get(key)!=date:
                seen[key]=date
                with self.db:
                    self.db.execute("UPDATE locations SET notified=? WHERE project=? AND slot=?",
                                    (json.dumps(seen),p,slot))
                    self.d.schedule.notify(p,"Standorthinweis",HINTS[key])

    async def batch(self,p,slot,version,**options):
        self.running=(p,slot,version)
        try:
            await self.refresh(p,slot,version,**options)
        except UNAVAILABLE:
            # One malformed record must not prevent other profiles from updating.
            pass
        finally:
            self.running=None

    async def tick(self):
        for key in list(self.requests):
            request=self.requests.pop(key,None)
            if request and request[2]>=time.monotonic():
                await self.batch(*key,request[0],manual=True,route=request[1],operator=request[3])
        for p,slot,version in self.db.execute("SELECT project,slot,version FROM locations").fetchall():
            if self.requests:
                break
            await self.batch(p,slot,version)

    async def loop(self):
        while True:
            self.wake.clear()
            try:
                await self.tick()
            except storage.ERRORS:
                pass
            try:
                await asyncio.wait_for(self.wake.wait(),30)
            except TimeoutError:
                pass
