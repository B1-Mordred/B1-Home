#!/bin/sh
# Seed only this container's tmpfs. Chain to the official PID 1 / s6 dispatcher.
set -eu
umask 077
export API_SERVER_KEY="$(cat /run/b1/hermes)"
export B1_AGENT_TOKEN="$(cat /run/b1/router-agent)"
/opt/hermes/.venv/bin/python - <<'PY'
import os,json,re
from pathlib import Path
alias = os.environ.get("B1_AGENT_MODEL", "chat-quality")
if os.environ.get('B1_ENDPOINT_MODE') == 'remote':
    alias = 'chat-quality'
if not re.fullmatch(r'[A-Za-z][A-Za-z0-9._+-]{0,127}', alias):
    raise SystemExit("Invalid B1 alias")
context = "65536" if os.environ.get("B1_ENDPOINT_MODE") == "remote" else os.getenv("B1_ANALYSIS_CONTEXT","32768")
if context not in ("32768", "65536"):
    raise SystemExit("Invalid B1 context")
spec = {
    "model": {"default":alias, "provider":"custom", "base_url":"http://router:8080/v1",
              "api_key":os.environ["B1_AGENT_TOKEN"],"context_length":int(context),
              "api_mode":"chat_completions"},
    "agent":{"max_turns":6},
    "auxiliary":{"transient_retries":0},
    "memory":{"memory_enabled":False,"user_profile_enabled":False},
    "telemetry":{"enabled":False}, "fallback_providers":[],
    # Expose exactly the two MCP schemas directly, without a generic tool_call bridge.
    "tools":{"tool_search":{"enabled":"off","defer":[]}},
    "platform_toolsets":{"api_server":["b1"], "cli":[]},
    "mcp_servers":{"b1":{"protocol":"handshake","enabled":True,"command":"/opt/hermes/.venv/bin/python","args":["-IB","/b1/status_mcp.py"]}},
    "gateway":{"platforms":{"api_server":{"tool_progress_events":False}}},
}
home=Path("/opt/data")
(home/"config.yaml").write_text(json.dumps(spec))
(home/".env").write_text("API_SERVER_ENABLED=true\nAPI_SERVER_HOST=0.0.0.0\nAPI_SERVER_PORT=8642\n")
(home/"SOUL.md").write_text("JARVIS ist der lokale deutschsprachige Assistent. Lies nur den B1-Status oder die B1-Hilfe. Behaupte keine Systemänderungen.")
PY
unset B1_AGENT_TOKEN
exec /opt/hermes/docker/entrypoint-dispatch.sh gateway run
