"""Two fixed, read-only MCP tools. No shell, paths or URL parameters."""
import json
from pathlib import Path
import sys

TOOLS = {"b1_status":"Lies den letzten lokalen Installations- und GPU-Prüfstand von B1.",
         "b1_help":"Erkläre die lokal verfügbaren B1-Befehle."}


def call(name):
    if name == "b1_help":
        return ("./b1 status zeigt Dienste, ./b1 doctor prüft, ./b1 smoke misst. "
                "./b1 chat öffnet den CPU-Chat. /analyse wählt Hermes, /schnell den Kurzchat.")
    if name != "b1_status":
        raise ValueError()
    item = json.loads(Path("/progress/status.json").read_text())
    return json.dumps({k:item[k] for k in ("stage","free","gpu","driver","vram","files") if k in item})


def dispatch(message):
    method = message["method"]
    params = message.get("params", {})
    if method == "initialize":
        return {"protocolVersion":params.get("protocolVersion","2024-11-05"),
                "capabilities":{"tools":{}}, "serverInfo":{"name":"b1", "version":"1.0"}}
    if method == "tools/list":
        return {"tools":[{"name":k,"description":v,"inputSchema":{"type":"object","properties":{},
                         "additionalProperties":False}} for k,v in TOOLS.items()]}
    if method == "tools/call" and not params.get("arguments"):
        return {"content":[{"type":"text","text":call(params["name"])}]}
    if method == "ping":
        return {}
    raise ValueError()


if __name__ == "__main__":
    for line in sys.stdin:
        data = json.loads(line)
        if "id" not in data:
            continue
        msg = {"jsonrpc":"2.0","id":data["id"]}
        try:
            msg["result"] = dispatch(data)
        except (ValueError, KeyError, OSError):
            msg["error"] = {"code":-32602, "message":"Unbekannte oder nicht erlaubte Anfrage"}
        print(json.dumps(msg), flush=True)
