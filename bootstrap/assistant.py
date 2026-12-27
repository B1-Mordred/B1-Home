"""CPU bootstrap for B1-Home. The conversation path never runs commands."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

ALIAS = "chat-default"
KEY = Path("/keys/fast")
MODELS = Path("/models")
MANIFEST = Path(__file__).resolve().parents[1] / "config" / "models.json"
BASE = "http://fast:8080/v1"
LIMIT = 1536


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Lokale API darf nicht umleiten.")


class HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != "https" or dest.netloc not in {
                "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs.hf.co",
                "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co",
                "us.aws.cdn.hf.co"}:
            raise ValueError("Modellbezug erfordert HTTPS und ein freigegebenes Downloadziel.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(source, target, key, fetch, *, repair=False):
    """Only invoked by the install container. Never publish an unverified file."""
    expected = source["sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("Ungültige Prüfsumme im Modellverzeichnis.")
    if target.is_symlink() or (repair and target.exists() and checksum(target) != expected):
        raise ValueError("Vorhandenes Gesprächsmodell prüfen.")
    if not target.is_file() or checksum(target) != expected:
        if shutil.disk_usage(target.parent).free < 1_500_000_000:
            raise OSError("Zu wenig Speicherplatz für das Gesprächsmodell.")
        url = "https://huggingface.co/{repository}/resolve/{revision}/{file}".format(**source)
        print("Lade das lokale Sprachmodell (ca. 1,1 GB) …", flush=True)
        tmp = tempfile.NamedTemporaryFile(dir=target.parent,delete=False)
        partial = Path(tmp.name)
        try:
            with tmp as stream, fetch(url, timeout=90) as response:
                while chunk := response.read(1024 * 1024):
                    if stream.tell() + len(chunk) > 1_500_000_000:
                        raise ValueError("Gesprächsmodell zu groß.")
                    stream.write(chunk)
            if checksum(partial) != expected:
                raise ValueError("SHA-256 stimmt nicht. Modell bleibt deaktiviert.")
            partial.chmod(0o640)
            if repair:
                os.link(partial, target)
            else:
                partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    if repair:
        return
    if not key.exists():
        temp = key.with_suffix(".new")
        temp.write_text(secrets.token_hex(32) + "\n", encoding="ascii")
        temp.chmod(0o640)
        temp.replace(key)
    if not re.fullmatch("[0-9a-f]{64}", key.read_text().strip()):
        raise ValueError("Interner Schlüssel beschädigt. Keine automatische Änderung.")
    print("Gesprächsmodell geprüft.")


def api(path, payload=None):
    raw = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(BASE + path, data=raw, headers={
        "Authorization": "Bearer " + KEY.read_text().strip(),
        "Content-Type": "application/json",
    })
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(request, timeout=120) as conn:
        return json.load(conn)


def progress():
    # The installer supplies only public names and integer counters.
    phases = {"cpu":"Basischat", "gpu":"Qwen4", "voice":"Sprachdienst", "agent":"Hermes",
              "ready":"abgeschlossen", "degraded":"Teilbetrieb", "error":"Fehler"}
    try:
        item=json.loads(Path("/progress/status.json").read_text())
        phase=phases[item["stage"]]
        done,total,free,files=(max(0,int(item.get(k,0))) for k in ("done","total","free","files"))
        result=f"Einrichtung: {phase}. {free/1e9:.1f} GB frei. "
        if total:
            result+=f"{files} Dateien geprüft, {done/1e9:.2f} von ca. {total/1e9:.2f} GB. "
        if item["stage"] in ("error","degraded"):
            result+="Prüfe mit ./b1 status und ./b1 doctor die betroffene Komponente. "
        return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return ""


def status():
    gpu = os.environ.get("B1_GPU_STATUS", "nicht geprüft")
    return progress()+("Docker läuft. LFM3-1.7B Q4_K_M läuft lokal per llama.cpp auf der CPU. "
            f"NVIDIA: {gpu}. Der Basischat prüft weder Hermes noch Strata oder Qwen4. "
            "Befehle im Projekt: ./b1 doctor prüft den Basischat, ./b1 stop stoppt ihn, "
            "./b1 start startet ihn offline, ./b1 test prüft den Code. "
            "./b1 install richtet Sprachsteuerung, Hermes und Qwen4 ein. ./b1 login zeigt den Browserzugang.")


def visible(message):
    # Only use the final, visible answer. Never print tool JSON or reasoning fields.
    if message.get("tool_calls"):
        raise ValueError("Werkzeuge sind im Basischat gesperrt.")
    body = message.get("content") or ""
    body = re.sub(r"<think>.*?(?:</think>|$)", "", body, flags=re.S | re.I)
    body = re.sub(r"^.*?</think>", "", body, flags=re.S | re.I)
    body = re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", "", body).strip()
    if not body:
        raise ValueError("Keine sichtbare Antwort. Frage bitte kürzer formulieren.")
    return body


def answer(query, history):
    query = query.strip()
    if not query or len(query.encode()) > LIMIT:
        raise ValueError(f"Bitte 1 bis {LIMIT} Byte Text eingeben.")
    system = ("Du bist JARVIS, der lokale deutschsprachige Gesprächs- und Setupassistent von B1-Home. "
              "Antworte kurz und konkret auf Deutsch. Du kannst nur erklären und hast keinen "
              "Systemzugriff. Erfinde keine Messungen, Optionen oder bereits ausgeführte Aktionen. "
              "Fordere niemals Schlüssel oder Kennwörter an. Nutze für Setupfragen diesen Status: "
              + status())
    question = {"role": "user", "content": query}
    messages = [{"role": "system", "content": system}]
    # Keep whole turns within a small byte budget, independent of the model's tokenizer.
    previous = []
    remaining = 3600
    for turn in reversed(history):
        cost = sum(len(item["content"].encode()) for item in turn)
        if cost > remaining:
            break
        remaining -= cost
        previous[0:0] = turn
    result = api("/chat/completions", {
        "model": ALIAS, "messages": messages + previous + [question],
        "stream": False, "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.1,
        "max_tokens": 320, "chat_template_kwargs": {"enable_thinking": False},
    })
    content = visible(result["choices"][0]["message"])
    history.append((question, {"role": "assistant", "content": content}))
    del history[:-5]
    return content


def main(action):
    if action in ("prepare", "check-model", "repair"):
        source = json.loads(MANIFEST.read_text())[ALIAS]
        target = MODELS / (ALIAS + ".gguf")
        if action == "check-model":
            if target.is_symlink() or not target.is_file() or checksum(target) != source["sha256"]:
                raise SystemExit(3)
            return
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}), HttpsOnly())
        def fetch(url, timeout):
            local = Path("/import") / source["file"]
            if local.is_symlink() or local.parent != Path("/import"):
                raise ValueError("Ungültiger lokaler Import.")
            if local.is_file():
                return local.open("rb")
            if os.getenv("B1_IMPORT_ONLY") == "1":
                raise ValueError("Offline-Datei fehlt.")
            return client.open(url, timeout=timeout)
        prepare(source, target, KEY, fetch, repair=action == "repair")
        return
    if not any(model["id"] == ALIAS for model in api("/models")["data"]):
        raise ValueError("Alias chat-default fehlt.")
    if action == "smoke":
        answer("Antworte mit einem kurzen deutschen Gruß.", [])
        print("OK – chat-default hat eine Textantwort geliefert.")
    elif action == "ask":
        print(answer(sys.stdin.read(LIMIT + 2), []))
    elif action == "chat":
        history = []
        print("JARVIS · lokaler CPU-Chat  /status  /neu  /ende")
        while True:
            try:
                line = input("Du › ").strip()
            except EOFError:
                break
            if line == "/ende":
                break
            if line == "/neu":
                history.clear()
                print("Gespräch zurückgesetzt.")
            elif line == "/status":
                print(status())
            elif line:
                try:
                    print("JARVIS ›", answer(line, history))
                except ValueError as exc:
                    print(str(exc), file=sys.stderr)
    else:
        raise ValueError("Unbekannter Modus.")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except KeyboardInterrupt:
        sys.exit(130)
    except urllib.error.HTTPError as error:
        sys.exit(f"HTTP {error.code}. Download bzw. lokalen Dienst prüfen.")
    except (OSError, KeyError, TypeError, IndexError) as error:
        sys.exit(f"{type(error).__name__}. Modell, freien Platz und Docker-Status prüfen.")
    except ValueError as error:
        sys.exit(str(error))
