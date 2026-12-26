"""One local context contract for the proxies and the prompt builders."""
import json
import os
import re

SMALL = 8192
LOCAL = 32768
LARGE = 65536
HERMES_MIN = 64000  # Pinned Hermes custom-provider minimum for tool calling.


def configured(remote=False):
    if remote:
        return LARGE
    value = os.getenv("B1_ANALYSIS_CONTEXT", str(LARGE))
    if value not in ("32768", "65536"):
        raise ValueError("B1_ANALYSIS_CONTEXT muss 32768 oder 65536 sein.")
    return int(value)


def capacity(row, ceiling, floor):
    # Some engines expose the trained and the actual runtime limit. Honour the lower one.
    limits = [ceiling]
    for field in ("context_length", "max_model_len", "n_ctx"):
        value = row.get(field)
        if value is not None:
            if not re.fullmatch(r"[1-9][0-9]{0,8}", str(value)):
                raise ValueError("Ungültiges Kontextfenster")
            limits.append(int(value))
    if min(limits) < floor:
        raise ValueError("Kontextfenster zu klein")
    return min(limits)


def fits(payload, limit):
    # Conservative UTF-8 envelope, including tools, templates and a completion reserve.
    # Never discard a system message, tool result or policy to make a request fit.
    reserve = 0
    for field in ("max_tokens", "max_completion_tokens"):
        if field in payload:
            n = payload[field]
            if type(n) is not int or not 1 <= n < limit:
                return False
            reserve = max(reserve, n)
    if not reserve:
        reserve = 512 if limit <= SMALL else 2048
    messages = payload["messages"]
    overhead = 192 + 32 * len(messages)
    data = [messages, payload.get("tools"), payload.get("response_format"), payload.get("tool_choice")]
    size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())
    return size + overhead + reserve <= limit
