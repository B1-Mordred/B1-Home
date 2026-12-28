"""Pinned dependency builds and networkless tests of a single immutable snapshot."""
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time

from . import board
from .checkout import TEST_FILES, Checkout, read_source, source_path
from .resources import capacity
from .store import exclusive, transaction

DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]
COMPACT_MIB = {"team": 384, "web": 512, "browser": 1024}
RECIPES = {
    "team": ("devteam/Testfile", "9aeeab3bedaab9ad7784ca4fd830a28026e57df45f230072ab3cfe83af53cd02"),
    "web": ("deploy/Dockerfile", "e54b022e7e7b5e576d73262e322c659f8da010cc9bce42a49f7d0114fdfaa111"),
    "browser": ("deploy/Browserfile", "25aa6b9421cfcfb88deb14df465bb8d29901cac17d414771704cce6e648dd91a"),
}
# The wrapper runs as the non-root image user. Its stdin is a bounded tar of regular files.
RUNNER = """
import os, signal, sys, tarfile
signal.alarm(1800)
os.mkdir('/tmp/src')
os.chdir('/tmp/src')
with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as src:
    src.extractall(filter='data')
if sys.argv[1]=='browser':
    os.execvp('sh', sys.argv[2:])
import unittest
sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.discover('devteam/tests' if sys.argv[1]=='team' else 'tests')
if not suite.countTestCases():
    sys.exit(1)
if sys.argv[1]=='web':
    for path in ('tools/B1-Modellvergleich', 'tools/B1-Medientest'):
        tests = unittest.TestLoader().discover(path)
        if not tests.countTestCases():
            sys.exit(1)
        suite.addTests(tests)
result = unittest.TextTestRunner().run(suite)
sys.exit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
"""


def recipe(suite, raw):
    if hashlib.sha256(raw).hexdigest() != RECIPES[suite][1]:
        raise ValueError(f"{RECIPES[suite][0]} geändert. Erst Buildschritte und Kontext neu prüfen.")
    if suite == "team":
        return raw, []
    # Only the reviewed package layer. No COPY, application data or further stages.
    prefix = raw.split(b"COPY app ", 1)[0]
    if suite == "web":
        # test_cinema exercises a real conversion, including metadata verification.
        prefix += (b"RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg "
                   b"&& rm -rf /var/lib/apt/lists/* && ffmpeg -version >/dev/null "
                   b"&& ffprobe -version >/dev/null\n")
    user = b"USER pwuser\n" if suite == "browser" else b"USER 65532:65532\n"
    cmd = json.loads(raw.rsplit(b"\nCMD ", 1)[1]) if suite == "browser" else []
    return prefix + user, cmd


def docker(args, data, timeout, *, quiet=False):
    with tempfile.TemporaryDirectory() as home:
        env = {"PATH": os.defpath, "HOME": home, "DOCKER_BUILDKIT": "1"}
        return subprocess.run(DOCKER + args, input=data, timeout=timeout, env=env,
                              stdout=subprocess.PIPE if quiet else sys.stderr, check=True)


def prepare(repo, suites):
    repo.require_branch()
    board.limit(2)
    images = {}
    with exclusive():
        for suite in suites:
            capacity().require_test(3072)
            dockerfile, _ = recipe(suite, read_source(repo.root, RECIPES[suite][0]))
            tag = f"b1-dev-{suite}:{secrets.token_hex(12)}"
            print(f"Baue {tag}", file=sys.stderr)
            # No directory context. A build may fetch dependencies and must be requested explicitly.
            built = docker(["build", "--pull=false", "--quiet", "-t", tag, "-"], dockerfile, 1200, quiet=True)
            ident = built.stdout.decode().strip()
            if not re.fullmatch("sha256:[a-f0-9]{64}", ident):
                raise ValueError("Image-ID fehlt")
            image = dict(tag=tag, id=ident, recipe=hashlib.sha256(dockerfile).hexdigest())
            with transaction(repo.root, write=True) as db:
                db["images"][suite] = images[suite] = image
    return images


def select(paths, browser=False):
    suites = []
    runner = "devteam/verify.py" in paths
    if any(p.startswith("devteam/") or p == "AGENTS.md" for p in paths):
        suites.append("team")
    if runner or any(not p.startswith("devteam/") and not p.endswith(".md") for p in paths) or not suites:
        suites.append("web")
    if runner or browser or any(p.startswith("app/static/") or "browser" in p.lower() for p in paths):
        suites.append("browser")
    return suites


def archive(suite, snap):
    prefixes = {
        "team": ("devteam/",), "web": ("app/", "tests/", "deploy/", "bootstrap/", "config/", "terminals/"),
        "browser": ("app/", "tests/", "deploy/", "checks/", "terminals/"),
    }
    extra = {"team": {"deploy/Dockerfile", "deploy/Browserfile", ".gitignore", ".dockerignore"},
             "web": TEST_FILES | {"compose.yaml", "stack.yaml", "audio.yaml", "remote.yaml", "docs/TERMINALS.md"}, "browser": {"docs/TERMINALS.md"}}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in snap.files.items():
            if name.startswith(prefixes[suite]) or name in extra[suite]:
                if not source_path(name):
                    raise ValueError("Unzulässiger Pfad im Testarchiv")
                entry = tarfile.TarInfo(name)
                entry.mode = 0o644 | (snap.modes[name] & 0o111)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
    return buf.getvalue()


def test_budget(suite, compact, evidence=None):
    memory = COMPACT_MIB[suite] if compact else 3072
    if evidence is not None:
        evidence.update(passed=False, memory_mib=memory)
    try:
        capacity().require_test(memory + (128 if compact else 0))
    except ValueError as exc:
        if evidence is not None:
            evidence["blocked"] = str(exc)
        raise
    return memory


def run(suite, snap, image, memory=3072):
    definition, cmd = recipe(suite, snap.files[RECIPES[suite][0]])
    if (not image or not re.fullmatch(f"b1-dev-{suite}:[a-f0-9]{{24}}", image["tag"])
            or not re.fullmatch("sha256:[a-f0-9]{64}", image["id"])
            or image["recipe"] != hashlib.sha256(definition).hexdigest()):
        raise ValueError(f"Testimage fehlt oder veraltet. prepare {suite} --build erforderlich.")
    if memory not in (3072, COMPACT_MIB[suite]):
        raise ValueError("Unbekanntes Speicherlimit")
    args = ["run", "--rm", "-i", "--pull=never", "--network", "none", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:mode=1777,size=768m",
            "--pids-limit=384", "--env", "HOME=/tmp", "--entrypoint", "python"]
    if memory == 3072:
        args.extend(["--memory=3g", "--memory-swap=3g", "--cpus=2"])
    else:
        args.extend([f"--memory={memory}m", f"--memory-swap={memory}m", "--cpus=1"])
    if suite == "browser":
        args.append("--shm-size=512m")
    print(f"Prüfe {suite} mit {image['tag']} und {memory} MiB", file=sys.stderr)
    docker(args + [image["id"], "-I", "-B", "-c", RUNNER, suite, *cmd], archive(suite, snap), 1860)


def admit_suite(repo, ident, suite, compact, result, wait):
    """Wait only for admission, never retry a started test or hold the board during a wait."""
    evidence = result["suites"][suite] = {}
    deadline = time.monotonic() + wait
    waiting = False
    while True:
        with transaction(repo.root) as db:
            job = board.get(db, ident)
            now = Checkout(repo.root)
            board.active(job, now)
        try:
            memory = test_budget(suite, compact, evidence)
        except ValueError:
            left = deadline - time.monotonic()
            if left <= 0:
                raise
            if not waiting:
                print(f"Warte auf Ressourcen für {suite}. {evidence['blocked']}", file=sys.stderr)
                with transaction(repo.root, write=True) as db:
                    current = board.get(db, ident)
                    board.active(current, Checkout(repo.root))
                    current["checks"] = result
                waiting = True
            time.sleep(min(left, 5))
            continue
        evidence.pop("blocked", None)
        if waiting:
            with transaction(repo.root, write=True) as db:
                current = board.get(db, ident)
                now = Checkout(repo.root)
                board.active(current, now)
                if board.stamp(current, now).stamp != result["stamp"]:
                    raise ValueError("Arbeitsstand während der Wartezeit geändert")
                current["checks"] = result
        return memory


def verify(repo, ident, browser=False, compact=False, wait=0):
    """Lock the heavy resource, not the board. Cancellation remains possible throughout."""
    if not 0 <= wait <= 3600:
        raise ValueError("Wartezeit muss zwischen 0 und 3600 Sekunden liegen")
    with exclusive():
        with transaction(repo.root, write=True) as db:
            job = board.get(db, ident)
            board.active(job, repo)
            if any("done" not in task for role, task in job["roles"].items() if role != "review"):
                raise ValueError("Übergaben noch offen")
            if job["roles"]["review"].get("ticket"):
                raise ValueError("Laufendes Review vor erneuten Tests mit release zurückgeben")
            job["browser"] = browser or job.get("browser", False)
            job["checks"] = dict(state="running", started=int(time.time()), suites={})
            images = db["images"]
        result = job["checks"]
        try:
            snap = board.stamp(job, repo, lint=True)
            result["stamp"] = snap.stamp
            for suite in select(board.scope(job), job["browser"]):
                memory = admit_suite(repo, ident, suite, compact, result, wait)
                start = time.monotonic()
                run(suite, snap, images.get(suite), memory)
                result["suites"][suite].update(passed=True, seconds=round(time.monotonic() - start, 1),
                                              image=images[suite]["id"])
            current = Checkout(repo.root)
            board.active(job, current)
            if board.stamp(job, current).stamp != snap.stamp:
                raise ValueError("Arbeitsstand während der Tests geändert")
            result["state"] = "passed"
        finally:
            if result["state"] == "running":
                result["state"] = "failed"
            with transaction(repo.root, write=True) as db:
                target = board.get(db, ident)
                if target["state"] == "active":
                    target["checks"] = result
                else:
                    raise ValueError("Auftrag widerrufen. Testergebnis verworfen.")
        return result


def standalone(repo, suites, compact=False):
    board.limit(1)
    with exclusive():
        with transaction(repo.root) as db:
            images = db["images"]
        snap = repo.snapshot(repo.changed(), repo.head, lint=True)
        for suite in suites:
            run(suite, snap, images.get(suite), test_budget(suite, compact))
        current = Checkout(repo.root)
        if current.snapshot(current.changed(), repo.head).stamp != snap.stamp:
            raise ValueError("Arbeitsstand während der Tests geändert")
        return dict(passed=suites, stamp=snap.stamp)
