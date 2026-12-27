"""Restore pinned JARVIS files. Host mode only reads local sources, online runs in fetch."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time
from urllib import request
from urllib.parse import urlsplit


BLOBS = Path("/srv/b1-ai-hub/models/blobs")
LIMIT = 1024**3
HUB = "https://huggingface.co/{repository}/resolve/{revision}/{file}"
COHERE = {"nano", "2b"}
REDIRECTS = {"huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs.hf.co",
             "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co",
             "us.aws.cdn.hf.co",
             "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
NAMES = {"fast": "LFM3", "gpu": "Qwen4", "vision": "Qwen3-VL", "embeddings": "E5",
         "whisper": "Whisper", "wake": "openWakeWord", "piper": "Piper",
         "voices": "Piper Emotional", "nano": "Cohere Nano", "2b": "Cohere 2B",
         "cohere": "Cohere-Dienst", "pool": "Zusatzmodelle"}


def catalog(config):
    def read(group):
        return json.loads((config / (group + ".json")).read_bytes())

    models = read("models")
    cpu = models["chat-default"]
    result = {"fast": {cpu["file"]: dict(cpu, url=HUB.format(**cpu))},
              "gpu": {Path(f["file"]).name: dict(f, url=HUB.format(**f))
                      for f in models["chat-quality"]["files"]}}
    for name in ("vision", "embeddings", "voices"):
        result[name] = read(name)
    for name, spec in read("voice").items():
        group = "whisper" if name.startswith("whisper/") else "piper" if name.startswith("de_") else "wake"
        result.setdefault(group, {})[name] = spec
    for name, spec in read("cohere").items():
        result[name] = {file: {"url": HUB.format(**spec, file=file), "sha256": sha}
                        for file, sha in spec["files"].items()}
    if set(result) != NAMES.keys() - {"pool", "cohere"}:
        raise ValueError()
    for entries in result.values():
        if not entries:
            raise ValueError()
        for name, spec in entries.items():
            if (not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_./-]*", name) or ".." in name
                    or Path(name).as_posix() != name
                    or not re.fullmatch("[a-f0-9]{64}", spec["sha256"])
                    or not re.fullmatch(r"https://(?:huggingface\.co/[\w.-]+/[\w.-]+/resolve/[a-f0-9]{40}/"
                                        r"[\w./-]+|github\.com/dscripka/openWakeWord/releases/download/"
                                        r"v[0-9.]+/[\w.-]+)", spec["url"]) or ".." in spec["url"]):
                raise ValueError()
    return result


def selection(root, action, env):
    if action == "setup":
        return []
    if action == "voices-install":
        return ["voices"]
    install = action in {"install", "offline-import"}
    if not install and not (root / "web.ready").is_file():
        return []
    groups = []
    local = env.get("B1_ENDPOINT_MODE", "local") == "local"
    if install or (root / "voice.ready").is_file():
        groups += ["whisper", "piper", "wake"]
        if (root / "voices.enabled").is_file() or (root / "assets/voices.sha256.json").is_file():
            groups.append("voices")
        mode = env.get("B1_ASR", "auto")
        if mode not in {"auto", "nano", "whisper"}:
            raise ValueError()
        if local and mode != "whisper":
            groups += ["nano", "2b"] if mode == "auto" else ["nano"]
    if local and env.get("B1_MEMORY_ENABLED") == "true":
        groups.append("embeddings")
    if local and env.get("B1_VISION_ENABLED") == "true":
        groups.append("vision")
    if local and (install or (root / "gpu.ready").is_file()):
        groups.append("gpu")
    return groups


def stamp(specs):
    return hashlib.sha256(json.dumps(specs, sort_keys=True).encode()).hexdigest()


def regular(path):
    return path.resolve() == path and stat.S_ISREG(path.lstat().st_mode)


def approved(root, specs):
    path = root / "model-sources"
    try:
        meta = path.lstat()
        return (regular(path) and meta.st_uid == os.getuid() and meta.st_nlink == 1
                and stat.S_IMODE(meta.st_mode) == 0o600 and meta.st_size == 64
                and path.read_bytes() == stamp(specs).encode())
    except (OSError, RuntimeError):
        return False


def write(path, data, mode):
    if path.parent.resolve() != path.parent:
        raise ValueError()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def consent(root, specs, choice):
    if root.resolve() != root:
        raise ValueError()
    path = root / "model-sources"
    if choice == "allow":
        write(path, stamp(specs).encode(), 0o600)
    elif choice == "off":
        path.unlink(missing_ok=True)
    elif choice != "status":
        raise ValueError()
    print("Geprüfte Originalquellen", "freigegeben" if approved(root, specs) else "gesperrt")
    print("Bei geänderten Modellquellen ist eine neue Freigabe erforderlich.")


class Redirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != "https" or dest.netloc not in REDIRECTS:
            raise ValueError()
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def checksum(path):
    if not regular(path):
        raise ValueError()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(dest, spec, stream, reserve):
    """No overwrites, even if another run populated the file in the meantime."""
    if dest.parent.resolve() != dest.parent:
        raise ValueError()
    dest.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest.parent).free - reserve
    maximum = min(free, spec.get("bytes", 5 * LIMIT))
    start = time.monotonic()
    size = 0
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=dest.parent) as tmp:
        while chunk := stream.read(1024**2):
            size += len(chunk)
            if (size > maximum or time.monotonic() - start > 3600
                    or (size % (64 * 1024**2) == 0 and shutil.disk_usage(dest.parent).free < reserve)):
                raise OSError()
            tmp.write(chunk)
            digest.update(chunk)
        if not size or size != spec.get("bytes", size) or digest.hexdigest() != spec["sha256"]:
            raise ValueError()
        tmp.flush()
        os.fchmod(tmp.fileno(), 0o644)
        os.fsync(tmp.fileno())
        os.link(tmp.name, dest)


def supply_file(dest, spec, sources, online, reserve):
    if os.path.lexists(dest):
        if checksum(dest) != spec["sha256"]:
            raise ValueError()
        return
    invalid = False
    for path in sources:
        if os.path.lexists(path):
            try:
                if not regular(path):
                    raise ValueError()
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                    publish(dest, spec, stream, reserve)
                return
            except ValueError:
                invalid = True
    if invalid:
        raise ValueError()
    if not online:
        raise FileNotFoundError()
    client = request.build_opener(request.ProxyHandler({}), Redirect())
    with client.open(spec["url"], timeout=45) as response:
        if response.status != 200:
            raise ValueError()
        publish(dest, spec, response, reserve)


def supply(root, specs, groups, blobs=BLOBS, *, online=False):
    states = {}
    for group in groups:
        rel = {"nano": "cohere/nano", "2b": "cohere/2b", "whisper": "voice",
               "piper": "voice", "wake": "voice"}.get(group, group)
        folder = root / "assets" / ("voice" if group == "voices" else rel)
        reserve = (21_000_000_000 if group == "gpu" and not (root / "progress/packed").exists()
                   else LIMIT)
        state = "ready"
        for name, spec in specs[group].items():
            try:
                sources = [root / "import" / rel / name]
                if not online:
                    sources.append(blobs / spec["sha256"])
                supply_file(folder / name, spec, sources, online, reserve)
            except FileNotFoundError:
                state = "missing"
            except (ValueError, RuntimeError):
                state = "invalid"
                break
            except OSError:
                state = "failed"
                break
        if group in COHERE and state == "ready":
            actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*")}
            if actual != set(specs[group]) | {"alignment_tokenizer"}:
                state = "invalid"
        states[group] = state
    return states


def report(root, states, access, merge=False):
    file = root / "progress/models.json"
    changes = set(states)
    if merge and file.exists():
        if not regular(file) or file.stat().st_size>2048:
            raise ValueError()
        previous = json.loads(file.read_bytes())
        states = {**previous["models"], **states}
        if access is None:
            access = previous["access"]
    for name, state in states.items():
        if state != "ready" and (not merge or name in changes):
            reason = {"invalid": "Prüfsumme oder Dateisatz ungültig",
                      "failed": "Bereitstellung fehlgeschlagen", "missing": "Dateien fehlen",
                      "unavailable": "nicht verfügbar"}.get(state, "Prüfung erforderlich")
            print("Warnung ·", NAMES[name], "·", reason, file=sys.stderr)
    data = {"models": states, "access": access, "checked": int(time.time())}
    write(file, json.dumps(data).encode(), 0o644)


def main(args):
    command, *params = args
    if command == "download":
        specs = catalog(Path("/config"))
        ticket, *groups = params
        if (ticket != stamp(specs) or os.getenv("B1_IMPORT_ONLY") != "0"
                or not groups or not set(groups) <= specs.keys() - {"fast"}):
            raise ValueError()
        states = supply(Path("/"), specs, groups, online=True)
        report(Path("/"), states, "allowed", merge=True)
        return
    root = Path.cwd() / ".local"
    specs = catalog(Path.cwd() / "config")
    if command == "sources":
        consent(root, specs, *params)
        return
    if command == "ready":
        path = root / "progress/models.json"
        if not regular(path) or path.stat().st_size > 2048:
            raise ValueError()
        rows = json.loads(path.read_bytes())["models"]
        if not params or not all(rows.get(k) == "ready" for k in params):
            raise SystemExit(1)
        return
    if command == "notice":
        name, state = params
        if name not in NAMES or state not in {"ready", "unavailable"}:
            raise ValueError()
        report(root, {name: state}, None if (root/"progress/models.json").exists() else "local", merge=True)
        return
    action, = params
    access = ("offline" if action in {"offline", "offline-cameras", "offline-import"}
              or os.getenv("B1_IMPORT_ONLY") == "1" or os.getenv("B1_ENDPOINT_MODE", "local") != "local"
              else "allowed" if approved(root, specs) else "local")
    if command == "ticket":
        if access == "allowed":
            print(stamp(specs))
        return
    if command == "cpu":
        spec, = specs["fast"].values()
        dest = root / "import" / spec["file"]
        try:
            supply_file(dest, spec, [BLOBS / spec["sha256"]], False, LIMIT)
        except FileNotFoundError:
            if access != "allowed":
                raise
        return
    if command != "local":
        raise ValueError()
    groups = selection(root, action, os.environ)
    states = supply(root, specs, groups)
    report(root, states, access, merge=action == "voices-install")
    if access == "allowed":
        print(" ".join(k for k, v in states.items() if v == "missing"))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, KeyError, ValueError, TypeError, RuntimeError):
        sys.exit("Warnung · Modellversorgung prüfen. Freigabe, Dateien oder Speicherplatz fehlen.")
