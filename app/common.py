"""Shared mechanics for the internal services. Never inherit HTTP proxies."""
import asyncio
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sys

import aiohttp
from aiohttp import web

KEYS = Path(os.getenv("B1_KEY_DIR", "/run/b1"))
CHAT = "chat-default"
AGENT = "chat-quality"


def key(name):
    value = (KEYS / name).read_text().strip()
    if len(value) < 20:
        raise RuntimeError(f"Zugang für {name} fehlt oder ist zu kurz")
    return value


def auth(secret):
    return {"Authorization": "Bearer " + secret}


def authorized(request, secret):
    return hmac.compare_digest(request.headers.get("Authorization", "").encode(),
                               ("Bearer " + secret).encode())


def fail(code, message, *, reason=None):
    error = {"message": message, "code": str(code)}
    if reason:
        error["reason"] = reason
    return web.json_response({"error": error}, status=code)


@web.middleware
async def errors(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except (ValueError, KeyError, TypeError, IndexError, UnicodeError):
        return fail(400, "Ungültige Eingabe.")
    except (asyncio.TimeoutError, TimeoutError):
        return fail(504, "Zeitlimit des Dienstes erreicht.")
    except (aiohttp.ClientError, OSError):
        return fail(503, "Dienst derzeit nicht erreichbar.")
    except Exception as exc:
        print("Service error:", type(exc).__name__, file=sys.stderr)
        return fail(500, "Lokale Verarbeitung fehlgeschlagen.")


def app_for(service, *extra):
    app = web.Application(middlewares=[errors, *extra], client_max_size=4 * 1024**2)
    async def session(_):
        async with aiohttp.ClientSession(trust_env=False,
                timeout=aiohttp.ClientTimeout(total=None, connect=6, sock_read=180),
                read_bufsize=512 * 1024) as http:
            service.http = http
            yield
    app.cleanup_ctx.append(session)
    return app


async def events(stream):
    """Decode bounded SSE records, including comments and multiline data."""
    data = []
    size = 0
    async for raw in stream:
        line = raw.rstrip(b"\r\n")
        if not line:
            if data:
                yield b"\n".join(data)
                size, data = 0, []
        elif line.startswith(b"data:"):
            size += len(line)
            if size > 1024**2:
                raise ValueError("SSE event too long")
            data.append(line[5:].lstrip(b" "))
    if data:
        yield b"\n".join(data)


DIALOG_TRACE = web.RequestKey("dialog_trace", object)
DIALOG_RESPONSE = web.ResponseKey("dialog_trace", object)


def sse_response(request=None):
    stream = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8",
                              "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    if request is not None and (trace:=request.get(DIALOG_TRACE)):
        stream[DIALOG_RESPONSE]=trace
        if getattr(trace,"detail",None):
            stream.headers["X-B1-Turn"]=trace.detail.id
    return stream


async def send(stream, data):
    raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
    await stream.write(b"data: " + raw + b"\n\n")
    if isinstance(stream,web.StreamResponse) and (trace:=stream.get(DIALOG_RESPONSE)):
        trace.packet(data)


def serve(app, port):
    web.run_app(app, host="0.0.0.0", port=port, access_log=None, handler_cancellation=True)
