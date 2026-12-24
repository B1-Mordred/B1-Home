"""Optional GitHub adapter. One configured repository, new documentation branches only."""
import asyncio
import base64
import os
from pathlib import Path
import re
import secrets
from urllib.parse import quote

import aiohttp
from aiohttp import web
from .common import errors
from .workspace import check


def coordinates(repo,base):
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[\w-][\w.-]{0,99}",repo,re.ASCII)
            or not re.fullmatch(r"[\w-][\w.-]{0,79}",base,re.ASCII) or ".." in repo+base):
        raise ValueError()
    return f"https://api.github.com/repos/{repo}"


def export_name(name):
    if "/" in name or check(name,True) not in (".md",".txt",".patch"):
        raise ValueError()
    return "docs/b1-home/"+name


async def request(client,method,url,body=None):
    async with client.request(method,url,json=body,allow_redirects=False,timeout=12) as res:
        if res.status not in (200,201) or (res.content_length or 0)>1400000:
            raise ValueError()
        return await res.json()


async def git(client,repo,base,msg):
    url=coordinates(repo,base)
    if msg["op"]=="read":
        path=msg["path"]
        if check(path) in (".pdf",".docx",".xlsx"):
            raise ValueError()
        result=await request(client,"GET",url+"/contents/"+quote(path)+"?ref="+quote(base))
        if result.get("type")!="file" or result.get("encoding")!="base64" or result.get("size",1e6)>120000:
            raise ValueError()
        return {"text":base64.b64decode(result["content"]).decode(),"sha":result["sha"]}
    if msg["op"]!="publish":
        raise ValueError()
    branch=msg["branch"]
    target=export_name(msg["name"])
    body=msg["body"].encode()
    if not re.fullmatch(r"b1-home/[0-9a-f]{24}",branch) or not 1<=len(body)<=64000:
        raise ValueError()
    head=await request(client,"GET",url+"/git/ref/heads/"+base)
    sha=head["object"]["sha"]
    if not re.fullmatch("[0-9a-f]{40}",sha):
        raise ValueError()
    # Do not create a ref until every object exists. No overwrite, force, merge or PR.
    commit=await request(client,"GET",url+"/git/commits/"+sha)
    tree=await request(client,"POST",url+"/git/trees",{"base_tree":commit["tree"]["sha"],
          "tree":[{"path":target,"mode":"100644","type":"blob","content":msg["body"]}]})
    new=await request(client,"POST",url+"/git/commits",{"message":"B1-Home project export",
                        "tree":tree["sha"],"parents":[sha]})
    ref=await request(client,"POST",url+"/git/refs",{"ref":"refs/heads/"+branch,"sha":new["sha"]})
    if ref["object"]["sha"]!=new["sha"]:
        raise ValueError()
    return {"text":f"https://github.com/{repo}/blob/{branch}/"+quote(target),"sha":new["sha"]}


def service(repo,base,token):
    coordinates(repo,base)
    lock=asyncio.Lock()
    async def work(req):
        data=await req.json()
        if data.pop("repo")!=repo or data.pop("base")!=base or data.get("op")=="publish" and not token:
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
