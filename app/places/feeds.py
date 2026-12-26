"""Public data adapters for the existing isolated research container. No custom URLs."""
from datetime import datetime
import json
import re
import time
from urllib.parse import urlencode

from .. import public_lookup, research
from .geo import TOPICS, point, require, town, zone

SOURCES = {
    "center":"Open-Meteo / GeoNames", "target":"Open-Meteo / GeoNames",
    "weather":"Open-Meteo", "air":"CAMS / Open-Meteo", "news":"Google News RSS",
    "warnings":"BBK · warnung.bund.de", "traffic":"Autobahn GmbH", "transit":"bahn.de",
    "nearby":"Öffentliche Suche", "route":"OSRM · © OpenStreetMap-Mitwirkende",
}
INTERVAL = dict(center=30*86400, target=30*86400, weather=1800, air=3600, news=3600,
                warnings=600, traffic=900, transit=300, nearby=21600, route=86400)


def label(s,limit=96):
    require(isinstance(s,str) and 0<len(s)<=512)
    clean=research.visible(s,limit)
    require(clean and not research.SENSITIVE.search(clean))
    return clean


def num(x,lo,hi):
    require(type(x) in (float,int) and lo<=x<=hi)
    return round(x,1)


def stamp(s):
    d=datetime.fromisoformat(s)
    if d.tzinfo is None:
        d=d.replace(tzinfo=zone("Europe/Berlin"))
    return int(d.timestamp())


def parameters(data):
    require(isinstance(data,dict))
    kind=data["kind"]
    require(isinstance(kind,str) and kind in SOURCES)
    if kind in ("center","news","nearby"):
        fields={"kind","city","country"}
        if kind=="nearby":
            fields.add("topic")
            require(data["topic"] in TOPICS)
        require(set(data)==fields and re.fullmatch("[A-Z]{2}",data["country"]))
        town(data["city"])
        public_lookup.term(data["city"])
    elif kind in ("weather","air","route"):
        require(set(data)==({"kind","lat","lon","toLat","toLon"} if kind=="route"
                            else {"kind","lat","lon"}))
        point(data["lat"],data["lon"])
        if kind=="route":
            point(data["toLat"],data["toLon"])
    else:
        pattern={"warnings":r"[0-9]{5}","traffic":r"A[1-9][0-9]{0,2}","transit":r"[0-9]{6,9}"}
        require(kind in pattern and set(data)=={"kind","code"} and re.fullmatch(pattern[kind],data["code"]))
    return kind


def places(body,country):
    result=[]
    for row in body.get("results",[])[:25]:
        try:
            if row.get("country_code")!=country or not row.get("feature_code","PPL").startswith(("PPL","ADM")):
                continue
            lat,lon=point(row["latitude"],row["longitude"])
            result.append(dict(lat=lat,lon=lon,city=town(row["name"]),zone=zone(row["timezone"]).key,
                               postal=[v for v in row.get("postcodes",[])[:128] if isinstance(v,str) and len(v)<=12]))
        except (ValueError,TypeError,KeyError,AttributeError):
            continue
    return {"places":result}


def weather(body):
    cur,daily=body["current"],body["daily"]
    tz=zone(body["timezone"]) if body.get("timezone") else None

    def instant(t):
        if type(t) is int:
            require(0<t<10**11)
            return t
        return stamp(t+body["offset"])

    days=[]
    for i,day in enumerate(daily["time"][:8]):
        date=(datetime.fromtimestamp(instant(day),tz).date() if type(day) is int and tz
              else datetime.strptime(day,"%Y-%m-%d").date())
        low=num(daily["temperature_2m_min"][i],-100,75)
        high=num(daily["temperature_2m_max"][i],-100,75)
        require(low<=high and (not days or date.isoformat()>days[-1]["day"]))
        days.append(dict(day=date.isoformat(),low=low,high=high,
                         rain=num(daily["precipitation_probability_max"][i],0,100),
                         uv=num(daily["uv_index_max"][i],0,40)))
    require(days)
    # Probability is for the preceding hour. Keep absolute time across DST changes.
    hourly=body.get("hourly",{})
    hours=[]
    times=[instant(t) for t in hourly.get("time",[])[:200]]
    for i,(at,end) in enumerate(zip(times,times[1:])):
        require(end>at)
        if end-at!=3600:
            continue
        values=[hourly[name][i] for name in ("temperature_2m","relative_humidity_2m","wind_speed_10m")]
        values.append(hourly["precipitation_probability"][i+1])
        if None in values:
            continue
        require(not hours or at>hours[-1]["at"])
        hours.append(dict(at=at,temp=num(values[0],-100,75),humidity=num(values[1],0,100),
                          wind=num(values[2],0,500),rain=num(values[3],0,100)))
    return dict(temp=num(cur["temperature_2m"],-100,75),feels=num(cur["apparent_temperature"],-140,100),
                wind=num(cur["wind_speed_10m"],0,500),humidity=num(cur["relative_humidity_2m"],0,100),
                rain=num(cur["precipitation"],0,1000),code=num(cur["weather_code"],0,99),
                at=instant(cur["time"]),days=days,hours=hours)


def air(body):
    cur=body["current"]
    pollen={"alder_pollen":"Erle","birch_pollen":"Birke","grass_pollen":"Gräser",
            "mugwort_pollen":"Beifuß","ragweed_pollen":"Ambrosia"}
    return dict(at=int(num(cur["time"],1,10**11)),aqi=num(cur["european_aqi"],0,2000),
                pm=num(cur["pm2_5"],0,5000),
                pollen={name:num(cur[k],0,10**6) for k,name in pollen.items() if cur.get(k) is not None})


def news(raw):
    from defusedxml.ElementTree import fromstring
    from xml.etree.ElementTree import ParseError
    from email.utils import parsedate_to_datetime
    try:
        feed=fromstring(raw,forbid_dtd=True)
    except ParseError as exc:
        raise ValueError() from exc
    require(feed.tag=="rss" and feed.find("channel") is not None)
    titles=[]
    now=time.time()
    for item in feed.findall("./channel/item")[:40]:
        try:
            when=parsedate_to_datetime(item.findtext("pubDate")).timestamp()
            if now-3*86400 <= when <= now+300:
                titles.append(dict(text=label(item.findtext("title"),145),at=int(when)))
        except (ValueError,TypeError,OverflowError,AttributeError):
            continue
    return dict(items=sorted(titles,key=lambda r:-r["at"])[:5])


def information(kind,body):
    if kind=="transit":
        rows=body.get("entries",body.get("bahnhofstafelAbfahrtPositionen",body.get("departures")))
        require(isinstance(rows,list))
        rows=[item for row in rows[:200] for item in (row[:100] if isinstance(row,list) else [row])]
    else:
        rows=body if kind=="warnings" else body["warning"]
    require(isinstance(rows,list))
    result=[]
    for r in rows[:800]:
        try:
            if kind=="warnings":
                payload=r["payload"]
                if r.get("msgType")=="Cancel" or payload.get("data",{}).get("msgType")=="Cancel":
                    continue
                title=payload["data"]["headline"] if "headline" in payload.get("data",{}) else r["i18nTitle"]
                if isinstance(title,dict):
                    title=title["de"]
                expires=payload.get("data",{}).get("expires")
                result.append(dict(text=label(title,140),expires=stamp(expires) if expires else None))
            elif kind=="traffic":
                xy=r["coordinate"]
                lat,lon=point(float(xy["lat"]),float(xy["long"]))
                result.append(dict(lat=lat,lon=lon,text=label(r["title"],105)))
            else:
                vehicle=r.get("verkehrsmittel") or r["verkehrmittel"]
                line=vehicle.get("name") or vehicle.get("langText") or vehicle.get("linienNummer") or vehicle["produktGattung"]
                result.append(dict(text=label(str(line),24)+" nach "+label(r.get("richtung") or r["terminus"],64),
                                   at=stamp(r.get("ezZeit") or r["zeit"]),
                                   cancelled=r.get("ausfall") is True or r.get("haltEntfaellt") is True))
        except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
            continue
    require(not rows or result)
    return {"items":result[:400]}


async def fetch(http,data,token=""):
    kind=parameters(data)
    if kind=="nearby":
        source,rows=await research.discover(http,public_lookup.term(data["topic"]+" "+data["city"]),token)
        items=[]
        for url,name in rows:
            try:
                items.append(dict(text=label(name,100),domain=research.urlsplit(research.target(url)).hostname))
            except ValueError:
                continue
        return dict(items=items[:5],source=source)
    if kind=="news":
        country=data["country"]
        url="https://news.google.com/rss/search?"+urlencode(
            dict(q='"'+data["city"]+'" when:3d',hl="de",gl=country,ceid=country+":de"))
        _,raw,_=await research.download(http,url,"feed")
        return news(raw)
    if kind=="center":
        url="https://geocoding-api.open-meteo.com/v1/search?"+urlencode(
            dict(name=data["city"],countryCode=data["country"],language="de",count=25))
    elif kind in ("weather","air"):
        params=dict(latitude=data["lat"],longitude=data["lon"])
        if kind=="weather":
            params.update(timezone="auto",timeformat="unixtime",forecast_days=8,
                hourly="temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation_probability",
                current="temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,precipitation,weather_code",
                daily="temperature_2m_min,temperature_2m_max,precipitation_probability_max,uv_index_max")
            url="https://api.open-meteo.com/v1/forecast?"+urlencode(params)
        else:
            params.update(timeformat="unixtime",forecast_days=1,
                current="european_aqi,pm2_5,alder_pollen,birch_pollen,grass_pollen,mugwort_pollen,ragweed_pollen")
            url="https://air-quality-api.open-meteo.com/v1/air-quality?"+urlencode(params)
    elif kind=="route":
        coords="{lon:.5f},{lat:.5f};{toLon:.5f},{toLat:.5f}".format(**data)
        url="https://router.project-osrm.org/route/v1/driving/"+coords+"?overview=false&steps=false"
    elif kind=="warnings":
        url="https://warnung.bund.de/api31/dashboard/"+data["code"]+"0000000.json"
    elif kind=="traffic":
        url="https://verkehr.autobahn.de/o/autobahn/"+data["code"]+"/services/warning"
    else:
        now=datetime.now(zone("Europe/Berlin"))
        products=["ICE","EC_IC","IR","REGIONAL","SBAHN","BUS","SCHIFF","UBAHN","TRAM","ANRUFPFLICHTIG"]
        url="https://int.bahn.de/web/api/reiseloesung/abfahrten?"+urlencode(
            {"ortExtId":data["code"],"datum":now.strftime("%Y-%m-%d"),"zeit":now.strftime("%H:%M:%S"),
             "verkehrsmittel[]":products},doseq=True)
    _,raw,_=await research.download(http,url,"json")
    body=json.loads(raw)
    if kind=="center":
        return places(body,data["country"])
    if kind=="weather":
        offset=num(body["utc_offset_seconds"],-43200,50400)
        h,m=divmod(abs(int(offset))//60,60)
        return weather(dict(body,offset=f"{'+' if offset>=0 else '-'}{h:02}:{m:02}"))
    if kind=="air":
        return air(body)
    if kind=="route":
        require(body["code"]=="Ok")
        route=body["routes"][0]
        return dict(km=num(route["distance"]/1000,0,50000),minutes=round(num(route["duration"]/60,0,100000)))
    return information(kind,body)
