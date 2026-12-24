"""Manual CalDAV reconciliation for one approved collection. No discovery, redirects or scheduling."""
import base64
import hashlib
import re
import secrets
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET
import aiohttp

from . import personal as pe

SCHEMA="""CREATE TABLE IF NOT EXISTS dav_links(
 project TEXT,account TEXT,name TEXT,uid TEXT,card INT,etag TEXT,base TEXT,
 PRIMARY KEY(project,account,name),UNIQUE(project,account,card),UNIQUE(project,account,uid));"""
REPORT=b"""<?xml version="1.0" encoding="utf-8"?>
<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
<D:prop><D:getetag/><C:calendar-data/></D:prop>
<C:filter><C:comp-filter name="VCALENDAR"><C:comp-filter name="VEVENT"/></C:comp-filter></C:filter>
</C:calendar-query>"""
NS={"d":"DAV:","c":"urn:ietf:params:xml:ns:caldav"}
ETAG=re.compile(r'"[!#-~]{1,250}"')
RESOURCE=re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@+-]{0,192}\.ics",re.I)
UID=re.compile(r"[\w.@:+-]{1,180}",re.ASCII)
LABELS={"pull":"Lokal übernehmen","push":"Zum Server übertragen","drop":"Lokal löschen",
        "delete":"Am Server löschen","detach":"Zuordnung aufheben"}


def validate(config):
    if set(config)!={"url","username","password"}:
        raise ValueError()
    url=pe.clean(config["url"],800)
    u=urlsplit(url)
    if (u.scheme!="https" or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{1,200}",u.hostname or "")
        or u.port not in (443,8443,5232,None) or u.username is not None or u.query or u.fragment or
        not re.fullmatch(r"/(?:[A-Za-z0-9_.@+~-]+/)+",u.path) or {".",".."}&set(u.path.split("/")) or
        ":" in pe.clean(config["username"],160)):
        raise ValueError("Explizite HTTPS-Kalenderadresse mit abschließendem Schrägstrich erforderlich")
    pe.clean(config["password"],500)


def account(config):
    return hashlib.sha256((config["username"]+"\n"+config["url"]).encode()).hexdigest()


def origin(url,href):
    target=urlsplit(urljoin(url,href))
    u=urlsplit(url)
    name=target.path.removeprefix(u.path)
    if (target.scheme!=u.scheme or target.netloc!=u.netloc or target.query or target.fragment or
            not target.path.startswith(u.path) or not RESOURCE.fullmatch(name)):
        raise ValueError("Fremde Kalenderressource")
    return name


def project(item):
    return {k:item.get(k,default) for k,default in dict(kind="event",title="",body="",place="",due=0,end=0,
                      repeat="",allDay=False,exclude=[],tz="Europe/Berlin").items()}


def digest(item):
    return pe.fingerprint(project(item))


def parse_record(data,tag):
    if not ETAG.fullmatch(tag):
        raise ValueError()
    unfolded=re.sub(r"\r?\n[ \t]","",data).replace("\r","")
    uids=re.findall(r"^UID:(.*)$",unfolded,re.M)
    if len(uids)!=1 or not UID.fullmatch(uids[0]):
        raise ValueError()
    items=pe.calendar(data.encode())
    if len(items)!=1:
        raise ValueError()
    event=unfolded.split("BEGIN:VEVENT\n",1)[-1].split("\nEND:VEVENT",1)[0].splitlines()
    # Do not silently drop private provider data, meeting invitations or custom fields on PUT.
    writable=all(line.partition(":")[0].partition(";")[0] in {
        "UID","DTSTAMP","CREATED","LAST-MODIFIED","DTSTART","DTEND","SUMMARY",
        "LOCATION","DESCRIPTION","RRULE","EXDATE"} for line in event)
    return dict(item=items[0],tag=tag,uid=uids[0],writable=writable)


def parse_report(raw,url):
    if len(raw)>6*1024**2 or b"<!" in raw.replace(b"<![CDATA[",b"").replace(b"<!--",b"") or b"\0" in raw:
        raise ValueError()
    try:
        root=ET.fromstring(raw.decode("utf-8-sig"))
    except ET.ParseError as exc:
        raise ValueError() from exc
    if root.tag!="{DAV:}multistatus" or len(root)>1000:
        raise ValueError()
    docs={}
    skipped=[]
    seen=set()
    for entry in root.findall("d:response",NS):
        href=entry.findtext("d:href","",NS)
        name=origin(url,href)
        if name in docs or name in skipped:
            raise ValueError()
        props={}
        for stat in entry.findall("d:propstat",NS):
            if " 200 " in stat.findtext("d:status","",NS)+" ":
                props.update({p.tag:p.text or "" for p in stat.findall("d:prop/*",NS)})
        try:
            doc=parse_record(props["{urn:ietf:params:xml:ns:caldav}calendar-data"],props["{DAV:}getetag"])
        except (ValueError,KeyError,OverflowError,TypeError):
            skipped.append(name)
            continue
        if doc["uid"] in seen:
            raise ValueError("Doppelte UID")
        seen.add(doc["uid"])
        docs[name]=doc
    return dict(docs=docs,skipped=skipped)


async def limited(response,limit):
    buf=bytearray()
    async for b in response.content.iter_chunked(65536):
        buf.extend(b)
        if len(buf)>limit:
            raise ValueError()
    return bytes(buf)


async def request(cfg,action,data):
    validate(cfg)
    url=cfg["url"]
    auth="Basic "+base64.b64encode((cfg["username"]+":"+cfg["password"]).encode()).decode("ascii")
    async with aiohttp.ClientSession(trust_env=False,cookie_jar=aiohttp.DummyCookieJar(),
          headers={"Authorization":auth},timeout=aiohttp.ClientTimeout(total=24)) as client:
        if action=="davScan":
            async with client.request("REPORT",url,headers={"Depth":"1","Content-Type":"application/xml; charset=utf-8"},
                                      data=REPORT,allow_redirects=False) as res:
                if res.status!=207:
                    raise ValueError()
                return parse_report(await limited(res,6*1024**2),url)
        name,tag=data["name"],data["tag"]
        if (not RESOURCE.fullmatch(name) or tag and not ETAG.fullmatch(tag) or
                action not in ("davPut","davDelete","davGet")):
            raise ValueError()
        resource=url+name
        if action=="davDelete":
            if not tag:
                raise ValueError()
            async with client.delete(resource,headers={"If-Match":tag},allow_redirects=False) as res:
                if res.status not in (200,204):
                    raise ValueError()
                return {"deleted":True}
        if action=="davPut":
            uid=data["uid"]
            if not UID.fullmatch(uid) or not tag and name!="b1-"+uid+".ics":
                raise ValueError()
            body=pe.ics(pe.card(data["item"]),uid)
            headers={"If-Match":tag} if tag else {"If-None-Match":"*"}
            headers["Content-Type"]="text/calendar; charset=utf-8"
            async with client.put(resource,headers=headers,data=body,allow_redirects=False) as res:
                if res.status not in (200,201,204):
                    raise ValueError()
        async with client.get(resource,allow_redirects=False) as res:
            if res.status==404 and action=="davGet":
                return {"missing":True}
            if res.status!=200:
                raise ValueError()
            record=parse_record((await limited(res,512000)).decode(),res.headers.get("ETag",""))
            if action=="davPut" and (record["uid"]!=uid or digest(record["item"])!=digest(data["item"])):
                raise ValueError("Nachkontrolle fehlgeschlagen")
            return record


def compare(db,p,account_key,remote):
    rows=[]
    links={r["name"]:dict(r) for r in db.execute("SELECT * FROM dav_links WHERE project=? AND account=?",(p,account_key))}
    local={c["id"]:c for c in pe.items(db,p) if c["kind"]=="event"}
    pending=local.keys()-{r["card"] for r in links.values()}
    docs=remote["docs"]
    def add(name,state,choices,item=None,server=None,link=None):
        rows.append(dict(name=name,status=state,choices=choices,local=item,server=server,link=link))
    # Match a previous manual import only when both sides are unambiguous.
    free={}
    unique={}
    for i in pending:
        free.setdefault(digest(local[i]),[]).append(i)
    for name,doc in docs.items():
        if name not in links:
            unique.setdefault(digest(doc["item"]),[]).append(name)
    for name in sorted(links.keys()|docs.keys()):
        if name in remote["skipped"]:
            continue
        link=links.get(name)
        server=docs.get(name)
        if not link:
            key=digest(server["item"])
            if len(free.get(key,()))==len(unique.get(key,()))==1:
                i=free[key][0]
                pending.discard(i)
                add(name,"Identische Einträge verknüpfen",["pull"],local[i],server)
            else:
                add(name,"Neu auf dem Server",["pull"],server=server)
            continue
        item=local.get(link["card"])
        if not server:
            add(name,"Servereintrag fehlt",["drop","detach"] if item else ["detach"],item,None,link)
        elif server["uid"]!=link["uid"]:
            add(name,"UID geändert",["detach"],item,server,link)
        elif not item:
            add(name,"Lokal entfernt",["pull"]+(["delete"] if server["tag"]==link["etag"] and
                digest(server["item"])==link["base"] and server["writable"] else []),
                None,server,link)
        else:
            local_changed=digest(item)!=link["base"]
            updated=server["tag"]!=link["etag"] or digest(server["item"])!=link["base"]
            if local_changed or updated:
                status="Konflikt" if local_changed and updated else "Lokal geändert" if local_changed else "Server geändert"
                choices=["pull"]
                if local_changed and server["writable"]:
                    choices.insert(0,"push")
                add(name,status,choices,item,server,link)
    for i in sorted(pending):
        if not local[i]["done"]:
            add("","Nur lokal",["push"],local[i])
    return rows


def summary(rows):
    return [dict(index=n,status=r["status"],choices={k:LABELS[k] for k in r["choices"]},
         title=(r["local"] or (r["server"] or {}).get("item") or {}).get("title",r["name"]),
         server=(r["server"] or {}).get("item",{}).get("title",""),
         card=(r["local"] or {}).get("id")) for n,r in enumerate(rows)]


def prepare(db,p,row,choice):
    if choice not in row["choices"]:
        raise ValueError()
    local,server=row["local"],row["server"]
    if local and pe.get(db,p,local["id"])!=local:
        raise ValueError()
    lines=[row["status"],LABELS[choice]+" · "+row["name"]]
    if local:
        lines.append("Lokal\n"+pe.outlook(local))
    if server:
        lines.append("Serverdaten · ungeprüft\n"+pe.outlook(server["item"]))
    if choice=="push":
        lines.append("Übertragen werden Titel, Zeit, Wiederholung, Ort und Beschreibung.")
    if choice=="pull":
        lines.append(pe.validate(db,p,server["item"],local["id"] if local else 0))
    return "\n".join(lines)


async def apply(ops,p,q,call):
    account_key=q["options"]["calendar"]["key"]
    row,choice=q["dav"],q["choice"]
    db=ops.db
    prepare(db,p,row,choice)
    name,link,local,server=row["name"],row["link"],row["local"],row["server"]
    if choice=="push":
        uid=server["uid"] if server else secrets.token_hex(18)
        name=name or "b1-"+uid+".ics"
        server=await call(p,"davPut",name=name,uid=uid,tag=server["tag"] if server else "",item=project(local))
        if server["uid"]!=uid or digest(server["item"])!=digest(local):
            raise ValueError()
    elif choice=="delete":
        await call(p,"davDelete",name=name,tag=server["tag"])
    elif choice in ("pull","drop"):
        latest=await call(p,"davGet",name=name,tag="")
        if (choice=="pull" and latest!=server) or (choice=="drop" and not latest.get("missing")):
            raise ValueError("Serverstand hat sich geändert")
    ops.require(p,q)
    prepare(db,p,row,choice)
    undo=None
    with db:
        if link:
            if db.execute("DELETE FROM dav_links WHERE project=? AND account=? AND name=? AND etag=?",
                          (p,account_key,name,link["etag"])).rowcount!=1:
                raise ValueError()
        if choice=="drop":
            pe.remove(db,p,local["id"],local["rev"])
        if choice=="pull":
            incoming=project(server["item"])
            change=pe.save(db,p,dict(local or {},**incoming),local["id"] if local else 0,local["rev"] if local else "")
            undo=dict(op="dav",item=change,account=account_key,name=name,tag=server["tag"],previous=link,
                      tools=["calendar"])
            local=pe.get(db,p,change["id"])
        if choice in ("pull","push"):
            db.execute("INSERT INTO dav_links VALUES(?,?,?,?,?,?,?)",
                    (p,account_key,name,server["uid"],local["id"],server["tag"],digest(local)))
        ops.audit(p,"davApply","Freigegeben",LABELS[choice],undo)
    return {"text":"Abgleich abgeschlossen · "+LABELS[choice]+". Für weitere Änderungen erneut vergleichen."}


def undo_pull(db,p,u):
    if db.execute("DELETE FROM dav_links WHERE project=? AND account=? AND name=? AND etag=?",
                  (p,u["account"],u["name"],u["tag"])).rowcount!=1:
        raise ValueError()
    item=u["item"]
    if item["old"]:
        pe.save(db,p,item["old"],item["id"],item["rev"])
    else:
        pe.remove(db,p,item["id"],item["rev"])
    if u["previous"]:
        link=u["previous"]
        db.execute("INSERT INTO dav_links VALUES(?,?,?,?,?,?,?)",tuple(link[k] for k in
            ("project","account","name","uid","card","etag","base")))


def inbound(rows):
    # Never resolve conflicts, delete, or send changes as part of a group.
    result=[]
    length=0
    for row in rows:
        if row["status"] not in ("Server geändert","Neu auf dem Server"):
            continue
        length+=len(pe.outlook(row["server"]["item"]))+len(pe.outlook(row["local"]) if row["local"] else "")
        if length>100000 or len(result)>=50:
            break
        result.append(row)
    return result


async def pull_group(ops,p,q,call):
    result=await call(p,"davScan")
    ops.require(p,q)
    db=ops.db
    key=q["options"]["calendar"]["key"]
    rows=q["group"]
    current=compare(db,p,key,result)
    if inbound(current)!=rows:
        raise ValueError("Vergleich nicht mehr aktuell")
    changes=[]
    with db:
        for row in rows:
            name,server,local=row["name"],row["server"],row["local"]
            incoming=project(server["item"])
            change=pe.save(db,p,dict(local or {},**incoming),local["id"] if local else 0,local["rev"] if local else "")
            changes.append(dict(item=change,account=key,name=name,tag=server["tag"],previous=row["link"]))
            if row["link"]:
                db.execute("DELETE FROM dav_links WHERE project=? AND account=? AND name=?",(p,key,name))
            db.execute("INSERT INTO dav_links VALUES(?,?,?,?,?,?,?)",
                (p,key,name,server["uid"],change["id"],server["tag"],digest(incoming)))
        ops.audit(p,"davBatch","Übernommen",str(len(rows)),dict(op="davBatch",changes=changes,tools=["calendar"]))
    return {"text":f"{len(rows)} Termine lokal abgeglichen. Für weitere Änderungen erneut vergleichen."}
