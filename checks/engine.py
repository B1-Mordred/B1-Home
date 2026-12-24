"""CI only. Stand in for a GPU engine on a CPU-only runner, never an app fallback."""
import json
from aiohttp import web

async def models(req):
    return web.json_response({"object":"list","data":[{"id":"test-qwen","context_length":65536}]})


async def reply(req):
    data=await req.json()
    names=[t["function"]["name"] for t in data.get("tools",[])]
    print("B1 test inference: tools",names,"stream",data.get("stream"),flush=True)
    ready=any(m["role"]=="tool" for m in data["messages"])
    if ready:
        # The real downloader has replaced the initial CPU marker with the voice phase.
        # Correlate with the assistant's actual call ID (some clients normalize IDs).
        ids = {call["id"] for m in data["messages"] if m["role"]=="assistant"
               for call in m.get("tool_calls") or []
               if call.get("function",{}).get("name")=="mcp__b1__b1_status"}
        results = [m for m in data["messages"] if m["role"]=="tool"]
        verified = any(m.get("tool_call_id") in ids and "stage" in str(m.get("content"))
                       and "voice" in str(m.get("content")) for m in results)
        if not verified:
            print("Status fields", [(m.get("tool_call_id") in ids, "stage" in str(m.get("content")),
                                     "voice" in str(m.get("content")), "error" in str(m.get("content")).lower())
                                     for m in results],flush=True)
        print("B1 test inference: actual status in tool response",verified,flush=True)
        if not verified:
            return web.json_response({"error":{"message":"No B1 status"}},status=422)
    tool=next((x for x in names if x.endswith("b1_status")),None)
    msg={"role":"assistant","content":"Status geprüft."}
    reason="stop"
    if tool and not ready:
        reason="tool_calls"
        msg={"role":"assistant","content":None,"tool_calls":[{"id":"call_b1","type":"function",
             "function":{"name":tool,"arguments":"{}"}}]}
    payload={"id":"chatcmpl-test","created":1,"model":"test-qwen","object":"chat.completion",
             "usage":{"prompt_tokens":50,"completion_tokens":8,"total_tokens":58}}
    choice={"index":0,"finish_reason":reason,"message":msg}
    if not data.get("stream"):
        return web.json_response({**payload,"choices":[choice]})
    payload["object"]="chat.completion.chunk"
    if tool and not ready:
        msg["tool_calls"][0]["index"]=0
    lines=[{**payload,"choices":[{"index":0,"finish_reason":None,"delta":msg}]},
           {**payload,"choices":[{"index":0,"finish_reason":reason,"delta":{}}]}]
    return web.Response(text="".join("data: "+json.dumps(x)+"\n\n" for x in lines)+"data: [DONE]\n\n",
                        content_type="text/event-stream")


app=web.Application()
app.router.add_get("/v1/models",models)
app.router.add_post("/v1/chat/completions",reply)
web.run_app(app,port=8080,access_log=None)
