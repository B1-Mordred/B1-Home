"""Model observations for the local diagnostics reader. No discovery, warmup or inference."""
from collections import Counter, defaultdict
import os
import re

from .dialog_insights import times

IDENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,127}")
BLOCKS = {"battery", "ram", "cpu", "gpu_busy", "gpu_idle", "gpu_draining", "gpu_unavailable",
          "gpu_waiting", "gpu_loading", "gpu_reserved", "vram", "pool_busy", "cooldown",
          "scope", "quality", "unverified", "latency", "cold", "unavailable", "context", "resolution"}


def revision():
    value = os.getenv("B1_BUILD_REVISION", "")
    return value if re.fullmatch(r"[a-f0-9]{40}(?:-dirty)?", value) else "unknown"


def attempt(data, response):
    """Retain the selected backend only if this router actually sent a successful response."""
    headers = getattr(response, "headers", {})
    name = headers.get("X-B1-Served", "")
    native = headers.get("X-B1-Model", "")
    block = headers.get("X-B1-Fallback", "")
    if response.status == 200 and IDENT.fullmatch(name):
        data["served"] = name
        if IDENT.fullmatch(native):
            data["backend"] = native
        if block in BLOCKS:
            # A precise backend diagnosis beats an earlier generic HTTP status. Keep a
            # specific timeout or busy result when the retry only reports "unavailable".
            if block != "unavailable" or "fallback" not in data:
                data["fallback"] = block
        elif data.get("selected") and data["selected"] != name:
            data.setdefault("fallback", "selection_changed")
    elif response.status != 200:
        data["fallback"] = {429: "busy", 503: "unavailable", 504: "timeout",
                            413: "context", 403: "policy"}.get(response.status, "rejected")


def analysis_blocks(report, task, allowed, reference_quality):
    """Record concurrent constraints at selection time, independently from the final engine."""
    if not report.get("enabled"):
        return ["management_off"]
    row = next((m for m in report.get("models", []) if m.get("name") == "analysis"), None)
    if not row:
        return ["status_unavailable"]
    blocks = []
    if not allowed:
        blocks.append("voice_limit")
    if report.get("busy"):
        blocks.append("busy")
    if row.get("resourceBlock") in BLOCKS:
        blocks.append(row["resourceBlock"])
    if row.get("reviewDue"):
        blocks.append("retest")
    try:
        if not reference_quality(dict(row, paused=False), task):
            blocks.append("quality")
    except (TypeError, KeyError, ValueError):
        blocks.append("status_unavailable")
    return blocks


def by_route(events):
    buckets = defaultdict(list)
    for r in events:
        buckets[r["route"]].append(r)
    result = {}
    for key, rows in sorted(buckets.items()):
        ok = [r for r in rows if r["outcome"] == "answered"]
        result[key] = dict(total=len(rows), answered=len(ok),
                           duration=times(r["ms"] for r in ok),
                           first=times(r["first"] for r in ok if r.get("first") is not None),
                           selected=dict(Counter(r["selected"] for r in rows if r.get("selected"))),
                           served=dict(Counter(r["served"] for r in rows if r.get("served"))),
                           backends=dict(Counter(r["backend"] for r in rows if r.get("backend"))),
                           reasons=dict(Counter(r["reason"] for r in rows if r.get("reason"))),
                           analysisBlocks=dict(Counter(k for r in rows for k in r.get("analysisBlocks", ()))),
                           fallbacks=dict(Counter(r["fallback"] for r in rows if r.get("fallback"))),
                           unconfirmed=sum(not r.get("served") for r in rows))
    return result


def catalog(report):
    """Current resource availability and quality are orthogonal. Neither proves execution."""
    if not report:
        return {"available": False}
    models = []
    for row in report.get("models", []):
        if not IDENT.fullmatch(row["name"]):
            continue
        models.append(dict(name=row["name"], scope=row["scope"], origin=row["origin"],
                           tested=row["valid"], fits=row["fits"], paused=row["paused"],
                           resourceBlock=row.get("resourceBlock") or None, warm=row.get("warm"),
                           pauseReason=row.get("pauseReason"), pauseSeconds=row.get("pauseSeconds"),
                           excluded=[t for t, g in row["groups"].items() if g["excluded"]],
                           eligible=row["eligible"], candidateBlocks={
                               t: v for t, v in row.get("candidateBlocks", {}).items() if v in BLOCKS
                           }))
    return dict(available=True, revision=report.get("revision", "unknown"), enabled=report["enabled"],
                gpu=report.get("gpu"), wake=report["wake"], busy=report["busy"],
                choices=report["choices"], models=models)


async def snapshot():
    """Only GET the authenticated internal status. Never call /models or a model server."""
    import aiohttp
    from types import SimpleNamespace
    from . import model_status
    from .common import auth, key
    try:
        async with aiohttp.ClientSession(trust_env=False) as http:
            headers = {**auth(key("router-ui")), "X-B1-Diagnostics": "runtime"}
            return catalog(await model_status.query(SimpleNamespace(remote=False, http=http, router_headers=headers)))
    except (aiohttp.ClientError, TimeoutError, OSError, RuntimeError, KeyError, TypeError, ValueError, AttributeError):
        return {"available": False}
