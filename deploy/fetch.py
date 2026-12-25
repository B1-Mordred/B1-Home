"""Install-only downloader. No inference credentials or Docker access."""
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import sys
import time
from urllib import request

ROOT = Path("/assets")
STATE = Path("/progress/status.json")
CONFIG = Path("/config")


def catalog(group):
    if group in ("voice","voices","embeddings","vision"):
        return json.loads((CONFIG / (group+".json")).read_text())
    if group!="gpu":
        raise ValueError("Gruppe unbekannt")
    model = json.loads((CONFIG / "models.json").read_text())["chat-quality"]
    return {Path(row["file"]).name: dict(row,
              url="https://huggingface.co/{repository}/resolve/{revision}/{file}".format(**row))
            for row in model["files"]}


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def store(file, data):
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True))
    if file == STATE:
        tmp.chmod(0o644)
    tmp.replace(file)


class SecureRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("unsicheres Ziel")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def receive(item, target, progress, source=None):
    partial = Path(str(target) + ".part")
    size, expected = item.get("bytes"), item.get("sha256")
    target.parent.mkdir(exist_ok=True, parents=True)
    if target.is_file() and expected and digest(target) == expected:
        return expected
    offset = partial.stat().st_size if partial.exists() else 0
    if size and offset >= size:
        if offset == size and expected and digest(partial) == expected:
            partial.replace(target)
            return expected
        partial.unlink()
        offset = 0
    if source and source.is_file():
        stream, offset = source.open("rb"), 0
    else:
        if os.getenv("B1_IMPORT_ONLY") == "1":
            raise ValueError("Offline-Datei fehlt")
        req = request.Request(item["url"], headers={"Range": f"bytes={offset}-"} if offset else {})
        stream = request.build_opener(SecureRedirect()).open(req, timeout=100)
        if stream.status == 200:
            offset = 0
        elif stream.status != 206 or not stream.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
            stream.close()
            raise ValueError("Ungültige Bereichsantwort")
    last = 0
    with stream, partial.open("ab" if offset else "wb") as file:
        while chunk := stream.read(1024**2):
            file.write(chunk)
            offset += len(chunk)
            if time.monotonic() - last >= 1:
                last = time.monotonic()
                progress(offset)
    actual = digest(partial)
    if (expected and actual != expected) or (size and offset != size) or not offset:
        partial.unlink()
        raise ValueError("Inhalt stimmt nicht mit Modellreferenz überein")
    partial.replace(target)
    return actual


def prepare(group):
    items = catalog(group)
    root = ROOT / ("voice" if group == "voices" else group)
    root.mkdir(exist_ok=True)
    lock = ROOT / (group + ".sha256.json")
    pins = {}
    if not all(re.fullmatch(r"[a-f0-9]{64}", item.get("sha256","")) for item in items.values()):
        raise ValueError("Prüfsumme fehlt")
    total = sum(i.get("bytes", 0) for i in items.values())
    free = shutil.disk_usage(root).free
    need = sum(max(0, i.get("bytes", 0) - sum(p.stat().st_size for p in (root/k, root/(k+".part"))
                   if p.is_file())) for k, i in items.items())
    reserve = 21_000_000_000 if group == "gpu" and not Path("/progress/packed").exists() else 1_000_000_000
    print(f"{group}: {free/1e9:.1f} GB frei, geplant {(need+reserve)/1e9:.1f} GB inkl. Reserve.")
    if group=="vision":
        need=sum(estimate for name,estimate in (("model.gguf",1_120_000_000),("projector.gguf",820_000_000))
                 if not (root/name).is_file())
    if free < need + reserve:
        raise OSError("Zu wenig Platz für Modell und Aufbereitung")
    status = json.loads(STATE.read_text()) if STATE.exists() else {}
    done = 0
    def update(n):
        status.update(stage="voice" if group == "voices" else group, done=done+n, total=total,
                      free=shutil.disk_usage(root).free, files=index)
        if group != "voices":
            store(STATE, status)
    for index, (name, spec) in enumerate(items.items()):
        dest = root / name
        print(f"[{index+1}/{len(items)}] {name}", flush=True)
        for attempt in range(3):
            try:
                pins[name] = receive(spec, dest, update, Path("/import") / group / name)
                break
            except (OSError, ValueError):
                if attempt == 2 or os.getenv("B1_IMPORT_ONLY") == "1":
                    raise
                time.sleep(2**attempt)
        store(lock, pins)
        done += dest.stat().st_size
    index = len(items)
    update(0)


if __name__ == "__main__":
    try:
        prepare(sys.argv[1])
    except Exception as exc:
        print("Modellvorbereitung abgebrochen:", type(exc).__name__,
              "– Platz, Zugang zu den Modellquellen und Prüfsummen kontrollieren.", file=sys.stderr)
        sys.exit(1)
