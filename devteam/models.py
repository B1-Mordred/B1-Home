"""Model recommendations are distinct from admission for one optional local reviewer."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from . import benchmark, board, hub
from .checkout import Checkout, read_source
from .resources import P40Capacity, boottime, capacity
from .store import exclusive, transaction

# Dedicated CPU-only development endpoint on B1. No discovery, user URL, proxy or JARVIS route.
PORT = 11436
HELPER = Path.home() / "b1-home-codex.sh"
MODELS = Path("/usr/share/ollama/.ollama/models")
QWEN = hub.QWEN
NANO = hub.NANO
BIENE = "bienenelfe-1-1-75b-32k"
HUB = {
    QWEN: "Strata Compact, 32K. Zuordnung und Version vorab prüfen.",
    NANO: "Auf P40 für die synthetischen Messungen sowie separat freigegebene Test- und Reviewhinweise.",
    BIENE: "Vorschlag für Dokumentation, Verfügbarkeit ungeprüft.",
}
# Relative preferences, not benchmarks. An unknown model is never selected on name similarity.
# Columns: targeted test ideas, code review.
RANK = {
    "hf.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:UD-Q4_K_XL": (7, 10),
    "qwen2.5-coder:7b": (10, 7), "qwen2.5-coder:14b": (9, 8),
    "deepseek-coder:6.7b": (9, 6), "DeepSeek-Coder-V2:latest": (8, 8),
    "devstral-small-2:latest": (7, 9), "qwen3.6:35b-a3b": (6, 8), "qwen3.6:27b": (6, 8),
    "hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-IQ3_S": (6, 8),
    "qwen3.5:9b": (7, 6), "qwen3:latest": (6, 5), "ministral-3-8b-reasoning:latest": (6, 6),
    "granite4.1:8b": (6, 5), "gpt-oss:latest": (6, 7),
}


def substantial(paths):
    return len(paths) >= 5 or any(p.startswith(("app/authority", "app/router", "app/delegation/",
            "app/storage", "app/workspace", "app/speakers/", "app/nodes/", "deploy/", "devteam/"))
            or p.endswith(".yaml") for p in paths)


def recommendation(role, paths):
    """A work allocation hint, never a request to reserve the shared Hub GPU."""
    if role == "docs":
        name, why = BIENE, "Deutscher Dokumentationsentwurf"
    elif role == "review" or substantial(paths):
        name, why = QWEN, "Unabhängige Prüfung oder mehrere gekoppelte Komponenten"
    else:
        name, why = QWEN, "Lokale Teilaufgabe auf B1. Die optionale P40-Hilfe wird getrennt geprüft."
    return dict(model=name, reason=why, evidence=HUB[name], automatic=False)


def helper(mode, model=None, data=b""):
    meta = HELPER.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o022):
        raise ValueError("Lokalen Helfer prüfen")
    args = ["/bin/bash", str(HELPER), mode, str(PORT)]
    if mode == "review":
        args.append(model)
    result = subprocess.run(args, input=data, capture_output=True, timeout=260 if model else 12,
                            env={"PATH": os.defpath, "HOME": str(HELPER.parent), "LANG": "C.UTF-8"})
    if result.returncode or not 0 < len(result.stdout) <= 65536:
        raise ValueError("Lokaler Helfer nicht verfügbar oder ungültige Antwort")
    return result.stdout.decode().strip()


def loaded():
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=4)
    try:
        conn.request("GET", "/api/ps")
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Keine bestätigte lokale Laufzeitliste")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("Laufzeitliste zu groß")
        rows = json.loads(raw)["models"]
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Ungültige Laufzeitliste")
        return rows
    finally:
        conn.close()


def local_files(name):
    """Match the exact Ollama name to a local manifest, model layer and non-remote config."""
    if (not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*){0,2}:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", name)
            or "cloud" in name.lower()):
        return None
    parts = name.replace(":", "/").split("/")
    if len(parts) == 2:
        parts = ["registry.ollama.ai", "library", *parts]
    elif len(parts) == 3:
        parts.insert(0, "registry.ollama.ai")
    path = MODELS.joinpath("manifests", *parts)
    try:
        if (any(p.is_symlink() for p in path.parents) or path.is_symlink() or not path.is_file()
                or path.stat().st_size > 131072 or (MODELS / "blobs").is_symlink()):
            return None
        raw = path.read_bytes()
        manifest = json.loads(raw)
        if not any(row["mediaType"] == "application/vnd.ollama.image.model" for row in manifest["layers"]):
            return None
        for row in [*manifest["layers"], manifest["config"]]:
            if not re.fullmatch("sha256:[0-9a-f]{64}", row["digest"]):
                return None
            blob = MODELS / "blobs" / row["digest"].replace(":", "-")
            if blob.is_symlink() or not blob.is_file() or blob.stat().st_size != row["size"] or not row["size"]:
                return None
        # The last entry is the small model metadata blob, never read weights or templates.
        if blob.stat().st_size > 131072:
            return None
        meta = blob.read_bytes()
        if hashlib.sha256(meta).hexdigest() != manifest["config"]["digest"][7:]:
            return None
        config = json.loads(meta)
        if not isinstance(config, dict) or any("remote" in key.lower() for key in (*manifest, *config)):
            return None
        return hashlib.sha256(raw).hexdigest()
    except (OSError, KeyError, TypeError, ValueError):
        return None


def candidates():
    ids = helper("models").splitlines()
    installed = {name: local_files(name) for name in ids}
    rows = loaded()
    confirmed = [row for row in rows if isinstance(row.get("name"), str)
                 and installed.get(row["name"]) and installed[row["name"]] == row.get("digest")
                 and not any("remote" in key.lower() for key in row)]
    return dict(listed=ids, installed=[name for name in ids if installed[name]],
                loaded_count=len(rows), confirmed=confirmed)


def select(role, rows, resources, length, *, thorough=False):
    """Rank only loaded CPU models. The Hub alone holds B1's GPU lease."""
    if role not in ("tests", "review"):
        raise ValueError("Lokale Prüfung nur für Testideen und Review")
    choices = []
    for row in rows:
        name = row["name"]
        if name not in RANK or any(type(row.get(k)) is not int for k in ("size", "size_vram", "context_length")):
            continue
        # One token per UTF-8 byte is a conservative budget plus prompt and 1500 output tokens.
        if row["size_vram"] != 0 or row["size"] <= 0 or row["context_length"] < length + 2048:
            continue
        mib = row["size"] // (1 << 20)
        try:
            resources.require(max(1024, mib // 8))
        except ValueError:
            continue
        score = RANK[name][int(role == "review" or thorough or length > 4096)]
        choices.append((score, -mib, name))
    if not choices:
        raise ValueError("Kein passendes lokal bestätigtes, geladenes CPU-Modell mit Reserve. Manuell prüfen.")
    return max(choices)[2]


def inventory(repo, local=False, gpu=False):
    catalog = json.loads(read_source(repo.root, "config/models.json"))
    resources = capacity(gpu)
    result = dict(resources=vars(resources), hub_suggestions=HUB,
                  jarvis_config={key: dict(model=row.get("family", row.get("file")),
                                           backend=row["backend"], context=row["context"])
                                 for key, row in catalog.items()},
                  advisor="aus", target=f"127.0.0.1:{PORT}")
    if local:
        info = candidates()
        result.update(listed=info["listed"], installed=info["installed"], loaded_count=info["loaded_count"],
                      confirmed=[r["name"] for r in info["confirmed"]])
        result["advisor"] = {}
        for role in ("tests", "review"):
            try:
                name = select(role, info["confirmed"], resources, 1)
                ctx = next(row["context_length"] for row in info["confirmed"] if row["name"] == name)
                result["advisor"][role] = dict(model=name, max_bytes=min(ctx - 2048, 8192))
            except ValueError as exc:
                result["advisor"][role] = str(exc)
    return result


def checked_input(raw):
    text = raw.decode()
    if (not text.strip() or len(raw) > 8192 or any(not c.isprintable() and c not in "\n\t\r" for c in text)
            or board.SENSITIVE.search(text) or re.search(
                r"(?im)/home/|/run/secrets/|^diff --git|^\s*(?:export\s+)?(?-i:[A-Z_][A-Z_0-9]+)\s*=(?!=)", text)):
        raise ValueError("Nur kurze bereinigte UTF-8-Ausschnitte oder synthetische Fälle bis 8192 Bytes")
    return raw


def assignment(db, repo, ident, ticket):
    job = board.get(db, ident)
    now = Checkout(repo.root)
    board.active(job, now)
    role = board.assignment(job, ticket)
    if now.head != repo.head or now.branch != repo.branch:
        raise ValueError("Git-Stand während des Aufrufs gewechselt")
    if role not in ("tests", "review"):
        raise ValueError("Nur die Rollen tests und review können einen Hinweis anfordern")
    if role == "review":
        board.checked(job, now)
    elif job["level"] == 1:
        board.stamp(job, now)
    return job, role


def advise(repo, ident, ticket, raw):
    data = checked_input(raw)
    with exclusive():
        with transaction(repo.root) as db:
            job, role = assignment(db, repo, ident, ticket)
        model = select(role, candidates()["confirmed"], capacity(), len(data),
                       thorough=substantial(board.scope(job)))
        with transaction(repo.root) as db:
            assignment(db, repo, ident, ticket)
        message = helper("review", model, data)
        with transaction(repo.root, write=True) as db:
            current, _ = assignment(db, repo, ident, ticket)
            current["advice"].append(dict(model=model, role=role, time=int(time.time()), round=job["round"]))
        return dict(model=model, unverified_hint=message)


def hub_status(repo):
    repo.require_branch()
    client = hub.Client(repo.root)
    listing = client.listing()
    allowed, blocked = hub.catalog(client.config, listing)
    synthetic, rejected = hub.catalog(client.config, listing, p40=True)
    if NANO in rejected and any(r.get("id") == NANO and r.get("b1_inference_host") == "P40"
                                for r in listing["data"]):
        blocked[NANO] = "Ziel P40. Auch Messung gesperrt. " + rejected[NANO]

    def profiles(entries):
        result = {}
        for name, model in entries.items():
            result[name] = dict(reference=model.reference, runtime=model.runtime, context=model.context,
                                host=model.host, loaded=None)
            if model.b1_vram_mismatch:
                result[name]["b1_vram_mismatch"] = True
        return result

    return dict(models=profiles(allowed), blocked=blocked, synthetic_only=profiles(synthetic),
                resources=vars(capacity(gpu=True)))


def compare(job, repo):
    """Offline suggestions for independently measured models, including single-GPU hosts."""
    if job["branch"] != repo.branch or job["state"] == "cancelled":
        raise ValueError("Anderer Branch oder widerrufener Auftrag")
    repo.require_base(job["base"])
    # Compare routes separately. A LAN run must never replace a B1 observation for the same alias.
    recent = {(r["model"], r.get("host", "B1"), r["runtime"]): r
              for r in job.get("benchmarks", []) if r["suite"] == benchmark.SUITE}
    roles = {}
    for role in ("tests", "review"):
        preferred = QWEN if role == "review" or substantial(board.scope(job)) else NANO
        rows = []
        for (alias, host, runtime), run in recent.items():
            points = benchmark.points(run, role, alias == preferred)
            passed = sum(run["passed"][key] for key, kind, _, _ in benchmark.CASES if kind == role)
            restricted = host != "B1" or hub.RUNTIMES.get(alias) != runtime or run.get("synthetic_only", False)
            row = dict(reference=run["reference"], host=host, runtime=runtime, synthetic_only=restricted,
                       passed=passed, elapsed_ms=run["elapsed_ms"], points=points)
            if run.get("preparation") == "hub-agent-run-v2":
                row.update(prepare_ms=run["prepare_ms"], renew_ms=run["renew_ms"])
            rows.append(row)
        rows.sort(key=lambda r: (r["points"], r["reference"]), reverse=True)
        eligible = (r["reference"] for r in rows if r["passed"] and not r["synthetic_only"])
        roles[role] = dict(results=rows, suggested=next(eligible, None))
    return dict(suite=benchmark.SUITE, automatic=False, roles=roles)


def handoff(job, repo, role):
    """Make measured recommendations available on later assignments without contacting the Hub."""
    if role in ("tests", "review") and job.get("benchmarks"):
        ranking = compare(job, repo)["roles"][role]
        evidence = [r for r in ranking["results"] if not r["synthetic_only"]]
        if evidence:
            ref = ranking["suggested"]
            return dict(model=ref.partition("=")[0] if ref else None, reference=ref, automatic=False,
                        reason="Messungen dieses Auftrags" if ref else "Kein bestandener Fall für diese Rolle",
                        evidence=evidence)
    return recommendation(role, board.scope(job))


def rank_hub(job, role, models, resources, length, *, bench=False):
    """Compare only admitted models. Prior measurements never grant access to a model."""
    preferred = QWEN if role == "review" or substantial(board.scope(job)) or length > 4096 else NANO
    choices, blocked = [], {}
    measured = benchmark.latest(job)
    for model in models:
        try:
            if not model.on_b1:
                raise ValueError("Keine zulässige B1-Route")
            resources.require_hub(compact=model.alias == QWEN, long_input=length > 4096)
            if model.context < length + 2048:
                raise ValueError("Kontext zu klein")
            latest = measured.get((model.reference, model.runtime))
            if not bench and benchmark.score(latest, role) < 0:
                raise ValueError("Kein bestandener Fall für diese Rolle. Erneut messen.")
            score = benchmark.points(latest, role, model.alias == preferred)
            choices.append((score, model.alias, model))
        except ValueError as exc:
            blocked[model.alias] = str(exc)
    if not choices:
        details = " / ".join(f"{alias} ({reason})" for alias, reason in blocked.items())
        raise ValueError("Kein geeignetes Hub-Modell. " + details)
    return max(choices)[2], dict(scores={name: score for score, name, _ in choices}, blocked=blocked)


def probe_p40(repo, ident, ticket, *, confirmed, allow_load):
    """One explicitly requested synthetic start. Only the Hub controls the P40 lease."""
    if confirmed is not True or allow_load is not True:
        raise ValueError("Private P40-Route und mögliches Laden oder Wechseln ausdrücklich bestätigen")

    def current(db, *, pending=False):
        job, role = assignment(db, repo, ident, ticket)
        if role != "tests":
            raise ValueError("P40 erfordert ein Testticket")
        if pending:
            if job.get("hub_start") != attempt:
                raise ValueError("Startversuch nicht mehr aktiv")
        elif "hub_start" in job:
            raise ValueError("Startversuch für diesen Auftrag bereits vermerkt. Keine Wiederholung.")
        return job

    @contextmanager
    def guard(*, post=False):
        capacity(gpu=True).require_hub()
        with transaction(repo.root) as db:
            current(db, pending=post)
            if post and not 0 <= boottime() - lookup <= 120:
                raise ValueError("Katalogprüfung abgelaufen. Kein Versand.")
            yield

    with exclusive():
        with transaction(repo.root) as db:
            current(db)
        capacity(gpu=True).require_hub()
        client = hub.Client(repo.root)
        lookup = boottime()
        allowed, blocked = hub.catalog(client.config, client.listing(guard()), p40=True)
        if NANO not in allowed:
            raise ValueError("Kein Start. " + blocked[NANO])
        model = allowed[NANO]
        if model.context < len(benchmark.prompt().encode()) + 2048:
            raise ValueError("P40-Kontext zu klein")
        # Commit before the POST. A crash or uncertain reply must never trigger a retry.
        attempt = dict(state="pending", host=model.host, runtime=model.runtime, reference=model.reference,
                       b1_vram_mismatch=model.b1_vram_mismatch, synthetic_only=True, time=int(time.time()))
        with transaction(repo.root, write=True) as db:
            current(db)["hub_start"] = attempt
        result = dict(state="unconfirmed")
        try:
            started = boottime()
            message = client.p40_benchmark(model, guard(post=True))
            elapsed = round((boottime() - started) * 1000)
            result = dict(state="answered", **benchmark.evaluate(message, elapsed))
        except hub.HubStatusError as exc:
            result = dict(state="http_error", http=exc.status)
            raise
        finally:
            with transaction(repo.root, write=True) as db:
                job = current(db, pending=True)
                job["hub_start"].update(result)
        return job["hub_start"]


def hub_run(repo, ident, ticket, ready, raw=None, *, p40=None):
    """Exactly one benchmark or hint. No automatic downloads, model switch or retry."""
    bench = raw is None
    if p40 is not None and (not bench or not isinstance(p40, P40Capacity)):
        raise ValueError("P40 nur für die festen synthetischen Messfälle mit aktuellen Speicherwerten")
    text = benchmark.prompt() if bench else checked_input(raw).decode()
    length = len(text.encode())
    if not 1 <= len(ready) <= (1 if bench else len(hub.RUNTIMES)) or len(set(ready)) != len(ready):
        raise ValueError("Eine eindeutige Bestätigung je Modell erforderlich, pro Messung genau eine")

    @contextmanager
    def send_guard(selected=None):
        if selected:
            capacity(gpu=True).require_hub(compact=selected.alias == QWEN, long_input=length > 4096)
        with transaction(repo.root) as db:
            assignment(db, repo, ident, ticket)
            if p40 is not None:
                p40.require()
            yield

    with exclusive():
        with transaction(repo.root) as db:
            job, role = assignment(db, repo, ident, ticket)
        if p40 is not None:
            if role != "tests" or not ready[0].startswith(NANO + "="):
                raise ValueError("P40 erfordert ein Testticket und genau die Mistral-Nano-Referenz")
            p40.require()
        config = hub.routes(repo.root)
        for reference in ready:
            alias, _, resolved = reference.partition("=")
            name, _, version = resolved.partition("@")
            if (alias not in hub.RUNTIMES or not hub.IDENTIFIER.fullmatch(name)
                    or not hub.IDENTIFIER.fullmatch(version)
                    or alias == QWEN and resolved != config.qwen_ref
                    or p40 is not None and resolved != config.p40_ref):
                raise ValueError("Exakte Referenz aus dem geprüften Hub-Status erforderlich")
        capacity(gpu=True).require_hub()
        client = hub.Client(repo.root, config=config)
        with transaction(repo.root) as db:
            assignment(db, repo, ident, ticket)
        if p40 is not None:
            allowed, _ = hub.catalog(client.config, client.listing(send_guard()), p40=True)
        else:
            allowed, _ = client.models(send_guard())
        candidates = [m for m in allowed.values() if m.reference in ready]
        if len(candidates) != len(ready):
            host = "P40" if p40 is not None else "B1"
            raise ValueError(f"Bestätigte {host}-Route oder Modellversion fehlt. Hub-Status erneut prüfen.")
        resources = capacity(gpu=True)
        if p40 is not None:
            resources.require_hub()
            model = candidates[0]
            if model.context < length + 2048:
                raise ValueError("P40-Kontext zu klein")
        else:
            model, ranking = rank_hub(job, role, candidates, resources, length, bench=bench)
            if bench:
                instruction = benchmark.INSTRUCTION
            elif role == "review":
                instruction = "Prüfe den Ausschnitt auf konkrete Fehler. Nenne Folgen und Gegenbeispiele auf Deutsch."
            else:
                instruction = "Schlage gezielte synthetische Regressionstests mit erwarteten Ergebnissen auf Deutsch vor."
        with transaction(repo.root) as db:
            assignment(db, repo, ident, ticket)
        start = time.monotonic()
        if p40 is not None:
            message = client.p40_benchmark(model, send_guard(model))
        else:
            message = client.chat(model, instruction, text, send_guard(model))
        elapsed = round((time.monotonic() - start) * 1000)
        record = dict(model=model.alias, reference=model.reference, runtime=model.runtime, host=model.host,
                      role=role, time=int(time.time()), round=job["round"])
        if bench:
            record["synthetic_only"] = p40 is not None
            if model.b1_vram_mismatch:
                record["b1_vram_mismatch"] = True
            record.update(benchmark.evaluate(message, elapsed))
        with transaction(repo.root, write=True) as db:
            current, _ = assignment(db, repo, ident, ticket)
            current.setdefault("benchmarks" if bench else "advice", []).append(record)
        if bench:
            return record
        return dict(**record, ranking=ranking, unverified_hint=message)
