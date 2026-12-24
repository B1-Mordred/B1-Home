"""Disposable runner only. Check MCP discovery without disclosing configuration values."""
from pathlib import Path
import logging
import re
from hermes_cli.config import load_config
from tools.toolsets import _get_platform_tools
from tools.mcp.schema import mcp_prefixed_tool_name
from tools.mcp.manager import discover_mcp_tools
from tools.mcp.connection import _ensure_mcp_sdk
from tools.mcp.transport import _load_mcp_config
from tools.schemas import get_tool_definitions
from tools.mcp.runtime import shutdown_mcp_servers

logging.disable(logging.CRITICAL)
cfg = load_config()
print("CI MCP SDK",_ensure_mcp_sdk(), "config",list((cfg.get("mcp_servers") or {}).keys()),
      "loaded",list(_load_mcp_config()), "name", mcp_prefixed_tool_name("b1","b1_status"),flush=True)
print("CI MCP discovery",discover_mcp_tools(),flush=True)
ts = sorted(_get_platform_tools(cfg,"api_server"))
print("CI MCP toolsets",ts,flush=True)
tools = get_tool_definitions(enabled_toolsets=ts,quiet_mode=True)
print("CI MCP schema names", [t["function"]["name"] for t in tools],flush=True)
for path in Path("/opt/data/logs").glob("*.log"):
    for line in path.read_text(errors="replace").splitlines()[-600:]:
        if not re.search(r"\bmcp\b|mcp_|status_mcp",line,re.I):
            continue
        # Only known non-sensitive failure labels and counters.
        labels = re.findall(r"(?i)\b(?:unavailable|MCP|b1|discover(?:y|ed)?|registered|unknown|timed? out|connected|"
                            r"connection|exception|denied|PermissionError|NotFoundError|ModuleNotFoundError|"
                            r"Permission|FileNotFoundError|executable|No such file|stderr|skip(?:ping|ped)?|"
                            r"failed|error|warning|timeout|tools|servers|disabled|invalid|rejected|"
                            r"unreachable|not available|[0-9]{1,3})\b",line[24:])
        if labels:
            print("CI MCP diagnostic"," ".join(labels[:22]))
shutdown_mcp_servers()
