"""B1's chat subset. The router never calls the agent, only inference engines."""
import asyncio
from . import flow_schema, intent_schema, resources, model_context, model_manager, model_profile
import json
import os
import re
import ssl
import time
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from .common import (CHAT, AGENT, app_for, auth, authorized, events, fail, key, send,
                     serve, sse_response)

CONTEXT_LIMIT = web.RequestKey("observed_context", int)
FALLBACK = web.RequestKey("model_fallback", str)
ATTEMPTED = web.RequestKey("inference_attempted", bool)
FINISHED = web.ResponseKey("finished", bool)
INTERFACE = {"b1_tools", "b1_tool_max_iterations", "runtime_policy", "reasoning"}
SAFE_TOOL = re.compile(r"mcp__b1__b1_(?:status|help)\Z")


def order_format(messages):
    """Derive a closed grammar only from the day planner's bounded task IDs."""
    if (len(messages)!=2 or [m["role"] for m in messages]!=["system","user"]
            or any(set(m)!={"role","content"} or not isinstance(m["content"],str) for m in messages)
            or len(messages[1]["content"])>32768):
        raise ValueError()
    data=json.loads(messages[1]["content"])
    if (not isinstance(data,dict) or set(data)!={"now","tasks"} or type(data["now"]) is not int
            or not isinstance(data["tasks"],list) or not 1<=len(data["tasks"])<=24):
        raise ValueError()
    for task in data["tasks"]:
        if (not isinstance(task,dict) or set(task)!={"id","title","priority","due","minutes"}
                or not isinstance(task["title"],str) or not 1<=len(task["title"])<=180
                or any(type(task[k]) is not int for k in ("priority","due","minutes"))):
            raise ValueError()
    return {"type":"json_object","schema":flow_schema.order_schema([t["id"] for t in data["tasks"]])}


def endpoint(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or parsed.port == 0
            or not re.fullmatch(r"https://[a-zA-Z0-9.\-]+(:[0-9]+)?(/[a-zA-Z0-9_.-]+)*/v1/?", value)
            or ".." in value or "/./" in value):
        raise ValueError("HTTPS-Basisadresse mit /v1 erforderlich")
    return value.rstrip("/")


def remote_enabled(env):
    mode = env.get("B1_ENDPOINT_MODE", "local")
    allowed = env.get("B1_ALLOW_REMOTE", "false")
    if mode == "local" and allowed == "false":
        return False
    if mode != "remote" or allowed != "true":
        raise ValueError("Remote-Modus braucht eine getrennte Freigabe")
    return True


def translate(payload, model, hub=False):
    data = {k: v for k, v in payload.items() if k not in INTERFACE}
    data["model"] = model
    if hub:
        data["b1_tools"] = []
    return data


def tool_ok(item):
    return isinstance(item, dict) and bool(SAFE_TOOL.fullmatch(item.get("function", {}).get("name", "")))


class ToolGate:
    """Hold tool deltas until they form complete, allowed, parameterless calls."""
    def __init__(self, payload):
        self.allowed = {t["function"]["name"] for t in payload.get("tools") or [] if tool_ok(t)}
        if payload.get("tool_choice") == "none":
            self.allowed.clear()
        self.pending = {}
        self.buffer = []
        self.size = 0
        self.output = False
        self.incomplete = False

    def inspect(self, packet):
        for choice in packet.get("choices", []):
            value = choice.get("delta") or choice.get("message") or {}
            content = value.get("content")
            if isinstance(content,str) and content.strip():
                self.output = True
            if choice.get("finish_reason") not in (None,"stop","tool_calls") or value.get("refusal"):
                self.incomplete = True
            if value.get("function_call"):
                raise ValueError()
            for index, call in enumerate(value.get("tool_calls") or []):
                if not self.allowed or call.get("type") not in (None,"function"):
                    raise ValueError()
                slot = choice.get("index",0), call.get("index",index)
                entry = self.pending.setdefault(slot, ["",""])
                fn = call.get("function") or {}
                entry[0] += fn.get("name") or ""
                entry[1] += fn.get("arguments") or ""
                if len(self.pending)>2 or len(entry[0])>64 or len(entry[1])>256:
                    raise ValueError()

    def hold(self, packet, size):
        self.inspect(packet)
        if not self.pending:
            return False
        self.size += size
        if self.size > 65536 or len(self.buffer) >= 512:
            raise ValueError()
        self.buffer.append(packet)
        return True

    def completed(self):
        return bool(self.output or self.pending) and not self.incomplete

    def validated(self):
        for name, args in self.pending.values():
            if name not in self.allowed or json.loads(args.strip() or "{}") != {}:
                raise ValueError()
        return self.buffer


class Router:
    def __init__(self, adapter=False):
        self.adapter = adapter
        self.remote = remote_enabled(os.environ)
        self.context = model_context.configured(self.remote)
        self.profile = os.getenv("B1_API_PROFILE", "b1-hub")
        if self.profile not in ("openai", "b1-hub"):
            raise ValueError("Unbekanntes API-Profil")
        self.clients = {}
        self.ssl = None
        self.remote_model = os.getenv("B1_AGENT_MODEL", AGENT)
        self.alias = os.getenv("B1_CHAT_MODEL", CHAT)
        self.quality = AGENT if self.remote else self.remote_model
        if not all(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9._+-]{0,127}", a)
                   for a in (self.alias, self.quality)) or self.alias == self.quality:
            raise ValueError("Ungültige Modellaliase")
        if adapter:
            if not self.remote:
                raise ValueError("Adapter ist nicht freigegeben")
            self.clients = {"adapter": key("link")}
            self.quality = AGENT
            self.url = endpoint(os.environ["B1_REMOTE_URL"])
            self.token = key("remote-token")
            self.ssl = ssl.create_default_context()
            if os.path.isfile("/run/b1/ca.pem") and os.path.getsize("/run/b1/ca.pem"):
                self.ssl.load_verify_locations("/run/b1/ca.pem")
        else:
            self.clients = {"web": key("router-ui"), "hermes": key("router-agent")}
            if not self.remote:
                self.clients["planner"]=key("router-plan")
            self.fast_url = "http://fast:8080/v1"
            self.fast_key = key(os.getenv("B1_FAST_KEY", "/cpu/fast"))
            self.url = "http://adapter:8080/v1" if self.remote else "http://strata:8080/v1"
            self.token = key("link" if self.remote else "strata")
        self.tool_returns = 0
        self.offered = set()
        self.timeout = int(os.getenv("B1_TIMEOUT", "300"))
        self.slot = asyncio.Lock()
        token = None
        if not self.remote and os.getenv("B1_MODEL_CATALOG"):
            try:
                token = key("/model-meta/pool.key")
            except (OSError, RuntimeError, ValueError):
                # The manager disables the optional pool if its credential is missing.
                pass
        self.manager = model_manager.Manager(self, token)

    async def discover(self, light):
        url, token = (self.fast_url, self.fast_key) if light else (self.url, self.token)
        async with self.http.get(url + "/models", headers=auth(token), ssl=self.ssl,
                                 allow_redirects=False, timeout=4) as response:
            if response.status != 200:
                raise OSError("Model catalog unavailable")
            rows = (await response.json(content_type=None))["data"]
            if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
                raise ValueError()
            choices = {item["id"]: item for item in rows if isinstance(item, dict) and isinstance(item.get("id"),str)}
            if len(choices) != len(rows):
                raise ValueError()
            expected = (model_profile.cpu() if light else self.remote_model if self.adapter
                        else AGENT if self.remote else os.getenv("B1_STRATA_ID", ""))
            if not expected and len(choices) == 1:
                expected = next(iter(choices))
            if expected not in choices:
                raise OSError("Missing or ambiguous model")
            row = choices[expected]
            cap = model_context.capacity(row, model_context.SMALL if light else self.context,
                                         1 if light else model_context.HERMES_MIN if self.remote else model_context.LOCAL)
            return url, token, expected, cap

    async def available(self, light):
        try:
            return await self.discover(light)
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError, KeyError, TypeError):
            return None

    async def models(self, request):
        if not any(authorized(request, v) for v in self.clients.values()):
            return fail(401, "Zugang fehlt.")
        flags = [False] if self.adapter else [True, False]
        results = await asyncio.gather(*(self.available(i) for i in flags))
        rows = []
        if not self.adapter and not self.remote and not results[1] and resources.gpu().get("mode") in ("idle","draining"):
            # Expose only the local alias. Always rediscover the actual engine on wake.
            results[1]=(None,None,None,self.context)
        for light, result in zip(flags, results):
            if result:
                row = {"id": self.alias if light else self.quality, "object": "model",
                       "owned_by": "b1-home", "created": 0}
                if result[3]:
                    row["context_length"] = result[3]
                if light and self.manager.enabled and authorized(request,self.clients["web"]):
                    row["b1_prefer_fast_voice"]=self.manager.prefer_fast()
                rows.append(row)
        return web.json_response({"object": "list", "data": rows})

    async def comparison(self,request):
        # The local UI service can advance the fixed suite by exactly one case.
        # Neither the target nor the message can be supplied by the caller.
        if self.remote or self.adapter or not authorized(request,self.clients["web"]):
            return fail(403,"Lokale Modellprüfung gesperrt.")
        if request.query_string or request.can_read_body:
            return fail(422,"Keine Eingaben für Modellprüfungen.")
        if request.method=="POST":
            short_due=request.headers.get("X-B1-Short-Check")=="due"
            return web.json_response({"more":await self.manager.tick(short_due=short_due)})
        report = self.manager.report()
        if request.headers.get("X-B1-Diagnostics") == "runtime":
            from .dialog_runtime import revision
            report["revision"] = revision()
        return web.json_response(report)

    async def agent_admission(self,request):
        # Hermes uses a separate connection. Admit its first automatic handoff
        # here, atomically with respect to both scheduled and requested retests.
        if self.remote or self.adapter or not authorized(request,self.clients["web"]):
            return fail(403,"Lokale Anfrage gesperrt.")
        if request.query_string or request.can_read_body:
            return fail(422,"Keine Eingaben für die Modellprüfung.")
        from .model_control import primary
        mgr=self.manager
        if not mgr.prefer_gpu or mgr.job or not primary(mgr.report(),"logic"):
            return fail(503,"Automatische Analyse derzeit nicht bereit.")
        # Never retain a prompt, identity or ticket. Even a disconnected caller
        # can delay the next benchmark by at most this short handoff interval.
        mgr.agent_until=time.monotonic()+3
        return web.Response(status=204)

    async def retest(self,request):
        if not authorized(request,self.clients["web"]):
            return fail(403,"Modellvergleich gesperrt.")
        if request.query_string or request.can_read_body:
            return fail(422,"Keine Eingaben für Modellprüfungen.")
        try:
            self.manager.restart()
        except ValueError:
            return fail(409,"Automatik pausiert oder Modell belegt.")
        return web.json_response({"queued":True})

    async def alternative(self,request,payload,role,light):
        mgr=self.manager
        if (not mgr.enabled or not mgr.candidates or role not in ("web","planner")
                or payload.get("tools") or payload.get("tool_choice")
                or set(payload)-{"model","messages","temperature","top_k","repeat_penalty","max_tokens",
                                 "stream","chat_template_kwargs","response_format"}):
            return None
        if any(not isinstance(m,dict) or m.get("role") not in ("user","system","assistant")
               or set(m)-{"role","content"} or not isinstance(m.get("content"),str) for m in payload["messages"]):
            return None
        task=request.headers.get("X-B1-Task","dialog" if light else "logic")
        if "response_format" in payload:
            task="selection"
        engine="fast" if light else "analysis"
        load=mgr.sample()
        preferred=request.headers.get("X-B1-Choice")
        if preferred is not None:
            # A preference cannot bypass approval, scope, measurements or resources.
            if reason:=mgr.candidate_block(preferred,engine,task,load):
                if preferred != engine:
                    request[FALLBACK]=reason
                return None
            chosen=preferred
        else:
            chosen=mgr.winner(engine,task,load)
        if chosen==engine or mgr.pool_busy:
            return None
        mgr.pool_busy=True
        try:
            result=await mgr.resolve(chosen)
            if model_context.fits(payload,min(result[3],model_context.SMALL if light else self.context)):
                return chosen,result
            request[FALLBACK]="context"
        except model_manager.ERRORS:
            request[FALLBACK]="resolution"
            mgr.pause(chosen, reason="resolution")
        except asyncio.CancelledError:
            mgr.pool_busy=False
            raise
        mgr.pool_busy=False
        return None

    async def short_check(self,request,payload,alias,light):
        # Fixed reference only. A stale web reading must never trigger chat's cold-start path.
        mgr=self.manager
        name="fast" if light else "analysis"
        shadow=request.headers.get("X-B1-Task")=="shadow"
        exclude=request.headers.get("X-B1-Exclude-Model","")
        def qualified():
            return (not shadow or mgr.enabled and mgr.qualified(name,"dialog")
                    and mgr.qualified(name,"logic") and bool(exclude))
        async def send_case(engine):
            url,token,model,cap=await self.discover(light)
            if (not qualified() or shadow and model==exclude or not mgr.permits(engine,mgr.sample(),True)
                    or not model_context.fits(payload,cap)):
                return None
            return await self.forward(request,payload,alias,url,token,model,None)

        if (os.getenv("B1_AUTO_BENCH","true")=="true" and mgr.trial_idle() and qualified()
                and mgr.permits(name,mgr.sample(),True)):
            response=await mgr.run_trial(name,send_case)
            if response is not None:
                return response
        return fail(503,"Kurztest pausiert.")

    def order_ready(self):
        mgr=self.manager
        return (mgr.enabled and not mgr.invalid and mgr.qualified("analysis","logic")
                and mgr.permits("analysis",mgr.sample()))

    async def chat(self, request):
        role = next((name for name, value in self.clients.items() if authorized(request, value)), None)
        if not role:
            return fail(401, "Zugang fehlt.")
        payload = await request.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list) or not payload["messages"]:
            return fail(422, "Nachrichten fehlen.")
        alias = payload.get("model", self.alias)
        if alias not in (self.alias, self.quality):
            return fail(404, "Modellalias fehlt.")
        light = alias == self.alias
        if role=="planner":
            allowed = {"messages", "model", "temperature", "max_tokens", "stream", "chat_template_kwargs",
                       "response_format"}
            if (set(payload) - allowed or any(not isinstance(m,dict) or m.get("role") not in ("system","user")
                                               for m in payload["messages"])):
                return fail(403, "Planung ohne Werkzeuge.")
            if "response_format" in payload:
                # Only the fixed workflow or a bounded subset of local intent labels.
                fixed = {"type": "json_object", "schema": flow_schema.SCHEMA}
                if request.headers.get("X-B1-Task")=="selection" and intent_schema.valid(payload["response_format"]):
                    if not self.manager.enabled:
                        return fail(503,"Keine geprüfte lokale Zielauswahl.")
                    fixed=payload["response_format"]
                if payload["response_format"] != fixed or payload.get("stream") is not False:
                    return fail(403, "Unzulässiges Ausgabeformat für die Planung.")
                payload["response_format"] = fixed
        if light != (role == "web"):
            return fail(403, "Modell für diesen Client gesperrt.")
        if payload.get("b1_tools") or payload.get("runtime_policy", "any") != "any":
            return fail(422, "Serverwerkzeuge und fremde Laufzeitvorgaben sind gesperrt.")
        if payload.get("tools"):
            if light:
                return fail(403, "Basischat hat keine Werkzeuge.")
            if role == "hermes":
                self.offered.update(t["function"]["name"] for t in payload["tools"]
                                    if isinstance(t,dict) and isinstance(t.get("function"),dict)
                                    and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",t["function"].get("name","")))
            # Even extra tools supplied by a newer agent are never offered to inference.
            payload["tools"] = [t for t in payload["tools"] if tool_ok(t)]
            if not payload["tools"]:
                payload.pop("tools")
                payload.pop("tool_choice", None)
        if isinstance(payload.get("tool_choice"), dict) and not tool_ok(payload["tool_choice"]):
            return fail(403, "Werkzeug nicht freigegeben.")
        order=request.headers.get("X-B1-Day-Order")
        if order is not None:
            if (order!="1" or role!="planner" or light or self.remote or self.adapter
                    or request.headers.get("X-B1-Task")!="logic" or request.headers.get("X-B1-Choice")!="analysis"
                    or "response_format" in payload or payload.get("stream") is not False):
                return fail(403,"Tagesplanung nur als lokaler Entwurf.")
            if not self.order_ready():
                return fail(503,"Keine geprüfte Sortierung verfügbar.")
            try:
                payload["response_format"]=order_format(payload["messages"])
            except (ValueError,KeyError,TypeError,RecursionError):
                return fail(403,"Ungültige Aufgabenliste für die Tagesplanung.")
        if request.headers.get("X-B1-Task") in ("benchmark","shadow"):
            if (self.remote or self.adapter or role not in ("web","planner") or payload.get("stream")
                    or payload.get("tools") or payload.get("tool_choice") or "response_format" in payload):
                return fail(403,"Nur lokale Kurztests ohne Werkzeuge.")
            return await self.short_check(request,payload,alias,light)
        if (self.manager.enabled and request.headers.get("X-B1-Task")=="selection" and
                (light or not self.manager.qualified("analysis","selection") or
                 not self.manager.permits("analysis",self.manager.sample()))):
            return fail(503,"Keine geprüfte lokale Zielauswahl.")
        guarded = (self.manager.prefer_gpu and role=="planner" and not light and order is None
                   and request.headers.get("X-B1-Reserve") in ("cpu","none")
                   and request.headers.get("X-B1-Choice")=="analysis"
                   and request.headers.get("X-B1-Task") in ("dialog","voice","logic")
                   and "response_format" not in payload)
        reserve = guarded and request.headers.get("X-B1-Reserve")=="cpu"

        def unavailable(code, message):
            # Only the router may certify that the request has not reached inference.
            response = fail(code, message)
            if reserve and not request.get(ATTEMPTED):
                response.headers["X-B1-Admission"] = "not-sent"
            return response

        if not light and self.slot.locked():
            return unavailable(429, "Analyse läuft bereits.")
        if not light:
            await self.slot.acquire()
        lease=None
        selected=None
        self.manager.enter()
        started=time.monotonic()
        observed=False
        try:
            pick=None if order is not None else await self.alternative(request,payload,role,light)
            if pick:
                selected,result=pick
                self.manager.ready=None
            else:
                if not light and not self.remote and not self.adapter and resources.DEMAND.parent.is_dir():
                    resources.DEMAND.touch()
                    lease=asyncio.create_task(resources.lease())
                result = await self.available(light)
            if guarded:
                # The slot is now ours. Recheck gates that can change during discovery.
                from .model_control import reference_quality
                row = next(m for m in self.manager.report()["models"] if m["name"]=="analysis")
                if not result or not row["fits"] or not reference_quality(row, request.headers["X-B1-Task"]):
                    return unavailable(503, "Analyse vor der Übergabe nicht verfügbar.")
            if lease and not result and resources.gpu().get("mode") in ("idle","draining","loading","waiting"):
                deadline=time.monotonic()+min(175,self.timeout*.6)
                while not result and time.monotonic()<deadline:
                    await asyncio.sleep(2)
                    result=await self.available(False)
            if not result:
                if lease and resources.gpu().get("mode")=="waiting":
                    return fail(503, "Analyse wartet auf die GPU. Bitte später erneut versuchen.")
                return fail(503, "Angefordertes Modell nicht bereit.")
            url, token, model, cap = result
            if (role == "hermes" and cap < model_context.HERMES_MIN and
                    (payload.get("tools") or payload.get("tool_choice") or
                     any(m.get("role") == "tool" or m.get("tool_calls") for m in payload["messages"]))):
                return fail(503, "Das Modellfenster reicht für Hermes-Werkzeuge nicht aus.")
            if not self.remote and not model_context.fits(payload, cap):
                return fail(413, "Kontextbudget überschritten. Bitte Anfrage kürzen.")
            # Recheck after asynchronous discovery, before any task titles reach inference.
            if order is not None and (selected or not self.order_ready()):
                return fail(503,"Keine geprüfte Sortierung verfügbar.")
            request[CONTEXT_LIMIT]=cap
            last = payload["messages"][-1]
            if (role == "hermes" and last.get("role") == "tool" and last.get("tool_call_id")
                    and "stage" in str(last.get("content"))):
                self.tool_returns += 1
            # Never replay a submitted prompt. Failures quarantine just that candidate.
            try:
                if role=="planner" and request.headers.get("X-B1-Task")=="review":
                    self.manager.reviewed+=1
                reply=await self.forward(request,payload,alias,url,token,model,selected)
                observed=reply.status==200 and reply.get(FINISHED,False)
                if selected:
                    if observed:
                        self.manager.ready=selected
                    else:
                        self.manager.pause(selected, reason="inference_failure")
                return reply
            except model_manager.ERRORS:
                if selected:
                    self.manager.pause(selected, reason="inference_failure")
                raise
        finally:
            if (request.get(ATTEMPTED, False) and self.manager.enabled and role!="hermes"
                    and not asyncio.current_task().cancelling()
                    and request.headers.get("X-B1-Task") in ("voice","dialog","logic","selection","review")):
                self.manager.record(selected or ("fast" if light else "analysis"),time.monotonic()-started,
                                    observed,request.headers["X-B1-Task"] in ("voice","dialog"))
            self.manager.leave()
            if selected:
                self.manager.pool_busy=False
            if lease:
                lease.cancel()
                await asyncio.gather(lease,return_exceptions=True)
            if not light:
                self.slot.release()

    async def forward(self,request,payload,alias,url,token,model,selected):
        data = translate(payload, model, self.adapter and self.profile == "b1-hub")
        gate = ToolGate(payload)
        diagnostic = {}
        # Internal only. Never copy upstream headers or let a requested preference claim execution.
        if (not self.remote and not self.adapter and request.headers.get("X-B1-Diagnostics") == "turn"
                and any(authorized(request, v) for k,v in self.clients.items() if k in ("web","planner"))):
            engine = selected or ("fast" if alias==self.alias else "analysis")
            diagnostic["X-B1-Served"] = engine
            if cap:=request.get(CONTEXT_LIMIT):
                diagnostic["X-B1-Context"]=str(cap)
            if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,127}",model):
                diagnostic["X-B1-Model"] = model
            if reason:=request.get(FALLBACK):
                diagnostic["X-B1-Fallback"] = reason
        # Local rejections (e.g. context limits) say nothing about backend health.
        request[ATTEMPTED] = True
        async with self.manager.client(selected).post(url + "/chat/completions", headers=auth(token) if token else {}, json=data,
                                  ssl=self.ssl, allow_redirects=False, timeout=self.timeout) as src:
            if src.status != 200:
                return fail(src.status if 400 <= src.status < 600 else 502, "Inferenz abgewiesen.")
            if not data.get("stream"):
                body = await src.json(content_type=None)
                try:
                    gate.inspect(body)
                    gate.validated()
                except (ValueError,TypeError,AttributeError):
                    return fail(502, "Werkzeugaufruf nicht zulässig.")
                body["model"] = alias
                out=web.json_response(body,headers=diagnostic)
                out[FINISHED]=gate.completed()
                return out
            if src.content_type != "text/event-stream":
                return fail(502, "SSE fehlt.")
            out = sse_response()
            out.headers.update(diagnostic)
            await out.prepare(request)
            try:
                async for raw in events(src.content):
                    if raw == b"[DONE]":
                        for checked in gate.validated():
                            await send(out, checked)
                        await send(out, raw)
                        out[FINISHED]=gate.completed()
                        return out
                    packet = json.loads(raw)
                    if "error" in packet:
                        break
                    packet["model"] = alias
                    if not gate.hold(packet,len(raw)):
                        await send(out, packet)
            except (ValueError, TypeError, AttributeError, aiohttp.ClientError, TimeoutError):
                pass
            await send(out, {"error": {"message": "Stream abgebrochen."}})
            await send(out, b"[DONE]")
            return out

    def app(self):
        app = app_for(self)
        app.on_cleanup.append(self.manager.close)
        app.router.add_get("/v1/models", self.models)
        app.router.add_post("/v1/chat/completions", self.chat)
        app.router.add_get("/health", self.health)
        if not self.remote and not self.adapter:
            app.router.add_post("/internal/retest", self.retest)
            app.router.add_post("/internal/agent-admission", self.agent_admission)
            app.router.add_get("/internal/models", self.comparison)
            app.router.add_post("/internal/models", self.comparison)
        return app

    async def health(self, request):
        status = {"ok": True, "remote": self.remote}
        if "hermes" in self.clients and authorized(request, self.clients["hermes"]):
            status["tool_returns"] = self.tool_returns
            status["offered"] = sorted(self.offered)[:50]
        return web.json_response(status)


if __name__ == "__main__":
    serve(Router(os.getenv("B1_ROLE") == "adapter").app(), 8080)
