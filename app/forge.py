"""Optional GitHub adapter. One configured repository, new branches only."""
import asyncio
import base64
import os
from pathlib import Path
import re
from urllib.parse import quote

import aiohttp
from aiohttp import web
from .common import errors
from .workspace import check, TEXT


def coordinates(repo,base):
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[\w-][\w.-]{0,99}",repo,re.ASCII)
            or not re.fullmatch(r"[\w-][\w.-]{0,79}",base,re.ASCII) or ".." in repo+base):
        raise ValueError()
    return f"https://api.github.com/repos/{repo}"


def source_path(path):
    if (check(path) not in (".py",".c",".h",".cpp",".php",".js",".css",".md",".txt") or
            not re.fullmatch(r"(?:src|lib|app|tests|docs)/[a-zA-Z0-9._/-]+",path)):
        raise ValueError()
    return path


def export_name(name):
    if "/" in name or check(name,True) not in (".md",".txt",".patch"):
        raise ValueError()
    return "docs/b1-home/"+name


async def request(client,method,url,body=None):
    async with client.request(method,url,json=body,allow_redirects=False,timeout=12) as res:
        if res.status not in (200,201) or (res.content_length or 0)>1400000:
            raise ValueError()
        return await res.json()


async def multi(client,url,repo,base,msg):
    branch=msg["branch"]
    changes=msg["changes"]
    if (not re.fullmatch("b1-home/[0-9a-f]{24}",branch) or not 1<=len(changes)<=24 or
            len({source_path(f["path"]) for f in changes})!=len(changes)):
        raise ValueError()
    head=await request(client,"GET",url+"/git/ref/heads/"+base)
    sha=head["object"]["sha"]
    if not re.fullmatch("[0-9a-f]{40}",sha):
        raise ValueError()
    current=await request(client,"GET",url+"/git/commits/"+sha)
    parent=current["tree"]["sha"]
    snapshot=await request(client,"GET",url+"/git/trees/"+parent+"?recursive=1")
    if snapshot.get("truncated",True):
        raise ValueError()
    items={e["path"]:e for e in snapshot["tree"]}
    entries=[]
    for f in changes:
        path=f["path"]
        old=items.get(path)
        if ((old is None and f["expected"] is not None) or (old and (old["type"]!="blob" or
                old["mode"] not in ("100644","100755") or old["sha"]!=f["expected"])) or
                not isinstance(f["body"],str) or len(f["body"].encode())>100000):
            raise ValueError("Übernahmebasis nicht identisch")
        entries.append(dict(path=path,content=f["body"],mode=old["mode"] if old else "100644",type="blob"))
    tree=await request(client,"POST",url+"/git/trees",dict(base_tree=parent,tree=entries))
    new=await request(client,"POST",url+"/git/commits",dict(message="B1-Home · geprüfte Änderungen",
                                                           tree=tree["sha"],parents=[sha]))
    ref=await request(client,"POST",url+"/git/refs",dict(ref="refs/heads/"+branch,sha=new["sha"]))
    if ref["object"]["sha"]!=new["sha"]:
        raise ValueError()
    pr=await request(client,"POST",url+"/pulls",dict(head=branch,base=base,draft=True,
                title="B1-Home · Entwicklungsvorschlag",body="Lokal getestet. Bitte den gesamten Diff prüfen."))
    return {"text":f"https://github.com/{repo}/pull/{int(pr['number'])}","sha":new["sha"]}


async def git(client,repo,base,msg):
    url=coordinates(repo,base)
    if msg["op"]=="multi":
        return await multi(client,url,repo,base,msg)
    if msg["op"]=="read":
        path=msg["path"]
        if check(path) not in TEXT:
            raise ValueError()
        result=await request(client,"GET",url+"/contents/"+quote(path)+"?ref="+quote(base))
        if result.get("type")!="file" or result.get("encoding")!="base64" or result.get("size",1e6)>120000:
            raise ValueError()
        return {"text":base64.b64decode(result["content"]).decode(),"sha":result["sha"]}
    pr=msg["op"]=="pr"
    if not pr and msg["op"]!="publish":
        raise ValueError()
    branch=msg["branch"]
    target=source_path(msg["path"]) if pr else export_name(msg["name"])
    body=msg["body"].encode()
    if not re.fullmatch(r"b1-home/[0-9a-f]{24}",branch) or not 1<=len(body)<=64000:
        raise ValueError()
    head=await request(client,"GET",url+"/git/ref/heads/"+base)
    sha=head["object"]["sha"]
    if not re.fullmatch("[0-9a-f]{40}",sha):
        raise ValueError()
    if pr:
        actual=await request(client,"GET",url+"/contents/"+quote(target)+"?ref="+sha)
        if (actual.get("type")!="file" or actual.get("sha")!=msg["expected"] or
                not re.fullmatch("[0-9a-f]{40}",msg["expected"])):
            raise ValueError()
    # Do not create a ref until every object exists. No overwrite, force or merge.
    commit=await request(client,"GET",url+"/git/commits/"+sha)
    tree=await request(client,"POST",url+"/git/trees",{"base_tree":commit["tree"]["sha"],
          "tree":[{"path":target,"mode":"100644","type":"blob","content":msg["body"]}]})
    new=await request(client,"POST",url+"/git/commits",{"message":"B1-Home project export",
                        "tree":tree["sha"],"parents":[sha]})
    ref=await request(client,"POST",url+"/git/refs",{"ref":"refs/heads/"+branch,"sha":new["sha"]})
    if ref["object"]["sha"]!=new["sha"]:
        raise ValueError()
    if pr:
        result=await request(client,"POST",url+"/pulls",{"head":branch,"base":base,"draft":True,
                              "title":"B1-Home · "+target,"body":"Manuell freigegebener Entwurf. Bitte prüfen."})
        return {"text":f"https://github.com/{repo}/pull/{int(result['number'])}","sha":new["sha"]}
    return {"text":f"https://github.com/{repo}/blob/{branch}/"+quote(target),"sha":new["sha"]}


def service(repo,base,token):
    coordinates(repo,base)
    lock=asyncio.Lock()
    async def work(req):
        data=await req.json()
        if data.pop("repo")!=repo or data.pop("base")!=base or data.get("op") in ("publish","pr","multi") and not token:
            raise web.HTTPForbidden()
        headers={"Accept":"application/vnd.github+json","User-Agent":"B1-Home"}
        if token:
            headers["Authorization"]="Bearer "+token
        async with lock,aiohttp.ClientSession(headers=headers,trust_env=False,
                        cookie_jar=aiohttp.DummyCookieJar()) as client:
            return web.json_response(await git(client,repo,base,data))
    app=web.Application(client_max_size=420000,middlewares=[errors])
    app.router.add_post("/github",work)
    return app


if __name__=="__main__":
    os.umask(0o077)
    web.run_app(service(os.environ["B1_GITHUB_REPO"],os.environ["B1_GITHUB_BRANCH"],
                Path("/run/b1/github-token").read_text().strip()),
                path="/forge/github.sock",access_log=None)
