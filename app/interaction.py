"""Bounded input events for the local X display and the isolated browser."""
import base64
import re
from . import personal, research, shelf

KEYS=("Tab","Return","Left","Right","Up","Down","Home","End","BackSpace","Delete","space",
      "Page_Up","Page_Down","ctrl+a","ctrl+z","ctrl+y")
BLOCKED=re.compile(r"(?i)passw|otp|cvc|cvv|secret|iban|cardnumber|cc-number|credit|one-time|token|payment|[ -]pin\b")


def desktop_job(q):
    events=q["events"]
    if not isinstance(events,list) or len(events)>48:
        raise ValueError()
    job=dict(mode="desktop",events=events)
    for name in ("editor","notes"):
        body=q.get(name,"")
        if not isinstance(body,str) or len(body)>24000 or "\0" in body:
            raise ValueError()
        job[name]=body
    for row in events:
        op=row["op"]
        if op in ("window","focus","transfer") and row["window"] not in ("editor","notes"):
            raise ValueError()
        if op in ("window","click","drag"):
            x=personal.integer(row["x"],0,1023)
            y=personal.integer(row["y"],0,687)
            if op=="window":
                personal.integer(row["w"],260,1024-x)
                personal.integer(row["h"],160,688-y)
            if op=="drag":
                personal.integer(row["toX"],0,1023)
                personal.integer(row["toY"],0,687)
        elif op=="key":
            if row["key"] not in KEYS:
                raise ValueError()
        elif op=="type":
            if "window" in row and row["window"] not in ("editor","notes"):
                raise ValueError()
            personal.clean(row["text"],360)
        elif op=="scroll":
            if type(row["up"])!=bool:
                raise ValueError()
        elif op not in ("focus","transfer"):
            raise ValueError()
    return job


def steps(events):
    if not isinstance(events,list) or len(events)>32:
        raise ValueError()
    result=[]
    for event in events:
        op=event["op"]
        if op not in ("fill","click","check","uncheck","select","expect","press","hover"):
            raise ValueError()
        name=personal.clean(event["target"],140)
        if BLOCKED.search(name):
            raise ValueError()
        value=personal.clean(event.get("value",""),1500,True,True)
        if shelf.SENSITIVE.search(value) or op=="press" and value not in ("Tab","ArrowDown","ArrowUp","Space","Escape"):
            raise ValueError()
        result.append(dict(op=op,target=name,value=value))
    return result


async def replay(job):
    from playwright.async_api import async_playwright, Error
    events=steps(job["events"])
    page_url=job["url"]
    assets=job.get("assets",{})
    html=job["html"]
    if len(assets)>8 or sum(len(a[1]) for a in assets.values())>1800000 or len(html)>800000:
        raise ValueError()
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path="/usr/bin/chromium",
                    args=["--disable-background-networking","--disable-dev-shm-usage","--disable-extensions",
                          "--disable-sync","--no-first-run"])
        try:
            ctx=await browser.new_context(offline=True,accept_downloads=False,service_workers="block",
                                      viewport=dict(width=1024,height=688),permissions=[])
            tab=await ctx.new_page()
            tab.set_default_timeout(2200)
            tab.on("dialog",lambda dialog:dialog.dismiss())
            tab.on("popup",lambda popup:popup.close())
            first=True
            async def block(route):
                nonlocal first
                req=route.request
                if first and req.url==page_url and req.resource_type=="document" and req.method=="GET":
                    first=False
                    policy=("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                            "img-src data:; form-action 'none'; connect-src 'none'; base-uri 'none'; object-src 'none'; "
                            "worker-src 'none'; frame-src 'none'")
                    return await route.fulfill(status=200,content_type="text/html; charset=utf-8",body=html,
                                 headers={"Content-Security-Policy":policy,"Referrer-Policy":"no-referrer"})
                if req.method=="GET" and req.url in assets and req.resource_type in ("script","stylesheet"):
                    kind,content=assets[req.url]
                    if kind==req.resource_type:
                        return await route.fulfill(content_type="text/javascript" if kind=="script" else "text/css",
                                                   body=content)
                await route.abort()
            await ctx.route("**/*",block)
            await tab.goto(page_url,wait_until="domcontentloaded")
            await tab.wait_for_timeout(120)
            for event in events:
                name,op,value=event["target"],event["op"],event["value"]
                if op=="expect":
                    await tab.get_by_text(name,exact=False).first.wait_for(state="visible")
                    continue
                if re.fullmatch(r"#[a-zA-Z][\w-]{0,80}",name):
                    control=tab.locator(name)
                elif name.startswith("@"):
                    key=research.field(name[1:])
                    control=tab.locator(f'[name="{key}"]')
                else:
                    control=tab.get_by_label(name,exact=True)
                    if not await control.count():
                        control=tab.get_by_text(name,exact=True)
                if await control.count()!=1:
                    raise ValueError()
                meta=await control.evaluate("""e=>[e.localName,e.type||'',e.name||'',e.id||'',
                       e.autocomplete||'',e.getAttribute('aria-label')||'']""")
                if (meta[1] in ("password","file","hidden","image") or BLOCKED.search(" ".join(meta))
                        or meta[0] in ("a","iframe","script","object")):
                    raise ValueError()
                if op=="fill":
                    await control.fill(value)
                elif op=="check":
                    await control.check()
                elif op=="uncheck":
                    await control.uncheck()
                elif op=="select":
                    await control.select_option(value)
                elif op=="press":
                    await control.press(value)
                elif op=="hover":
                    await control.hover()
                else:
                    await control.click()
                await tab.wait_for_timeout(80)
            text=(await tab.locator("body").inner_text())[:9000]
            fields=await tab.locator("input,textarea,button,select").evaluate_all("""nodes=>nodes.slice(0,80)
             .filter(e=>e.getClientRects().length && !['password','file','hidden'].includes(e.type))
             .map(e=>[e.id?'#'+e.id:(e.name?'@'+e.name:e.innerText),e.type,e.localName==='select'?
             Array.from(e.options).slice(0,16).map(o=>o.value.slice(0,48)):[]])""")
            pic=await tab.screenshot(type="png",animations="disabled",timeout=4500)
            return dict(text=text,fields=fields,image=base64.b64encode(pic).decode(),count=len(events))
        except Error as exc:
            raise ValueError("Interaktion oder Kontrollpunkt fehlgeschlagen") from exc
        finally:
            await browser.close()
