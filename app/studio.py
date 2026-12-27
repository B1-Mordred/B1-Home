"""Networkless, stateless document and application host. No data volumes or keys."""
import asyncio
import json
import os
import signal
import sys
import tempfile
from html import escape

from aiohttp import web
from .common import errors
from .extract import parse_article

MESH_OPS={"stepMesh","stlMesh"}
OPS={"article","barcode","world","raster","pixels","flow","interact","fill","craft","text","docx","xlsx","pdf","html","htm","ocr","markdown","statistics","browser"} | MESH_OPS


async def browse(raw, term, values=None):
    from playwright.async_api import async_playwright
    # Rebuild a passive view. Never render authored markup, forms, actions or active links.
    page=parse_article(raw)
    if sum(map(len,page.parts))>300000 or len(page.parts)>5000:
        raise ValueError()
    fragment="".join("<p>"+escape(t)+"</p>" for t in page.parts)
    html=("<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'\">"
          "<details><summary>Inhalt</summary><article>"+fragment+"</article></details>")
    if values:
        from .research import field
        if not isinstance(values,dict) or len(values)>14:
            raise ValueError()
        html=("<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; form-action 'none'\">"
              +"".join("<label>"+escape(field(name))+"<textarea></textarea></label>" for name in values))
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path="/usr/bin/chromium",
            args=["--disable-background-networking","--disable-dev-shm-usage","--disable-extensions"])
        try:
            ctx=await browser.new_context(offline=True,java_script_enabled=False,
                                          service_workers="block",accept_downloads=False)
            await ctx.route("**/*",lambda route:route.abort())
            tab=await ctx.new_page()
            tab.set_default_timeout(5000)
            await tab.set_content(html)
            if values:
                result={}
                for i,(name,value) in enumerate(values.items()):
                    if not isinstance(value,str) or len(value)>1500:
                        raise ValueError()
                    area=tab.locator("textarea").nth(i)
                    await area.fill(value)
                    result[name]=await area.input_value()
                if result!=values:
                    raise ValueError()
                return {"text":"Offline ausgefüllt · nichts gesendet\n"+json.dumps(result,ensure_ascii=False,indent=2)}
            await tab.locator("summary").click()
            rows=tab.locator("article p")
            if term:
                rows=rows.filter(has_text=term)
            texts=await rows.all_inner_texts()
            return {"text":"\n".join(texts)[:24000],"hits":len(texts),"links":page.links}
        finally:
            await browser.close()


async def process(op,blob,term=""):
    if op not in OPS or not blob or len(blob)>8*1024**2 or len(term)>120:
        raise ValueError()
    if op=="interact":
        from .interaction import replay
        return await asyncio.wait_for(replay(json.loads(blob)),30)
    if op=="fill":
        return await asyncio.wait_for(browse(b"<p>Formular</p>","",json.loads(blob)),24)
    if op=="browser":
        return await asyncio.wait_for(browse(blob,term),24)
    with tempfile.TemporaryDirectory() as d:
        module="app.worker11" if op in MESH_OPS else {"barcode":"app.pixels","article":"app.pixels","world":"app.worldlab","raster":"app.pixels","pixels":"app.pixels","craft":"app.craft","flow":"app.worker11"}.get(op,"app.extract")
        proc=await asyncio.create_subprocess_exec(sys.executable,"-B","-m",module,op,
                    stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,start_new_session=True,
                    env={"PATH":"/usr/local/bin:/usr/bin:/bin","LANG":"C.UTF-8",
                         "HOME":d,"TMPDIR":d,"OMP_THREAD_LIMIT":"2","OPENBLAS_NUM_THREADS":"1",
                         "QT_QPA_PLATFORM":"offscreen","SAL_USE_VCLPLUGIN":"svp"})
        try:
            large = op == "craft" or op in MESH_OPS
            data,_=await asyncio.wait_for(proc.communicate(blob),68 if op=="flow" else 40 if large else 28)
            if proc.returncode or len(data)>(17 if op=="flow" else 8 if large else 3)*1024**2:
                raise ValueError()
            return json.loads(data) if op in MESH_OPS or op in ("article","barcode","craft","flow","pixels","raster","world") else {"parts":json.loads(data)}
        finally:
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()


def service():
    lock=asyncio.Lock()
    async def work(req):
        async with lock:
            return web.json_response(await process(req.match_info["op"],await req.read(),req.query.get("term","")))
    app=web.Application(client_max_size=8*1024**2+1,middlewares=[errors])
    app.router.add_post("/{op}",work)
    return app


if __name__=="__main__":
    os.umask(0o077)
    web.run_app(service(),path="/studio/app.sock",access_log=None,handler_cancellation=True)
