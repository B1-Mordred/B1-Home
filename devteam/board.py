"""Small, deterministic work queue. Only the coordinator can record test evidence."""
import os
import re
import secrets
import time

from .checkout import TEST_FILES, source_path

ROLES = ("analysis", "code", "ui", "tests", "docs", "review")
BRIEFS = {
    "analysis": "Anforderungen, betroffene Module, bestehende Änderungen und Abnahmekriterien festhalten.",
    "code": "Implementierung auf die Schreibpfade begrenzen. Kompatibilität und Fehlerfälle prüfen.",
    "ui": "Bedienung, Tastatur, leere Zustände und Fehleranzeige prüfen. Browserfälle benennen.",
    "tests": "Synthetische Erfolgs-, Fehler- und Widerrufsfälle ergänzen. Keine echten Dienste verwenden.",
    "docs": "Voraussetzungen, Bedienung, Grenzen und Rückweg auf Deutsch beschreiben.",
    "review": "Diff und Testnachweis unabhängig prüfen. Befunde mit Datei, Zeile und Auswirkung belegen.",
}
SENSITIVE = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY|bearer\s+\S+|(?:authorization|cookie|login|credentials?|"
    r"connectionstring|passwort|zugangscode|password|passwd|secret|api[_-]?key|token)['\"]?\s*[:=]|"
    r"b1k_|gh[pousr]_|github_pat_|sk-[A-Za-z0-9_-]{16,}|"
    r"(^|[\s/])\.(env|local)(?:\b|/)|/srv/b1-home|://[^\s/]+@"
)


def note(text):
    text = text.strip()
    if not text or len(text) > 400 or not text.isprintable() or SENSITIVE.search(text):
        raise ValueError("Kurze, einzeilige und bereinigte Notiz erforderlich")
    return text


def limit(level):
    ceiling = os.environ.get("B1_AUTONOMY_MAX", "2")
    if type(level) is not int or not 0 <= level <= 4 or ceiling not in ("0", "1", "2", "3", "4"):
        raise ValueError("Stufe 0 bis 4 erforderlich")
    if not 1 <= level <= int(ceiling):
        raise ValueError("Autonomiestufe gesperrt oder abgesenkt")


def owner(path):
    if (path.startswith(("tests/", "checks/", "devteam/tests/"))
            or path in TEST_FILES and "/test_" in path and path.endswith(".py")):
        return "tests"
    if path.startswith("app/static/"):
        return "ui"
    if path.endswith(".md"):
        return "docs"
    return "code"


def review_points(paths):
    checks = ["Nur vereinbarte Änderungen und aussagekräftige Tests für den geprüften Stand"]
    if any(p.startswith(("app/", "config/", "deploy/")) or p.endswith(".yaml") for p in paths):
        checks.append("Offline-Betrieb, Datenabfluss, Projektwechsel, Stufen 0–4 und Widerruf während der Ausführung")
    if any(p.startswith(("deploy/", "devteam/", "bootstrap/")) or p == "b1" or p.endswith(".yaml") for p in paths):
        checks.append("Build-Kontext, feste Image-Tags, Docker-Rechte, Netz, Ports und Geräte")
    if any(p.startswith("app/static/") for p in paths):
        checks.append("Fremde Inhalte als Text, keine versteckten Freigaben, Browserprüfung")
    return checks


def create(board, repo, title, paths, level):
    repo.require_branch()
    limit(level)
    if not 1 <= len(paths) <= 64 or len(set(paths)) != len(paths) or not all(map(source_path, paths)):
        raise ValueError("1 bis 64 verschiedene, explizite Quellpfade erforderlich")
    repo.validate_paths(paths)
    for job in board["jobs"].values():
        if job["branch"] == repo.branch and job["state"] == "active":
            raise ValueError("Branch schon belegt. Unabhängige Arbeit auf eigenem Branch planen.")
    roles = {role: dict(paths=sorted(p for p in paths if owner(p) == role))
             for role in ROLES if role in {"analysis", "review"} or any(owner(p) == role for p in paths)}
    ident = secrets.token_hex(6)
    job = dict(id=ident, title=note(title), branch=repo.branch, base=repo.head, level=level,
               created=int(time.time()), state="active", roles=roles, contributors=[], round=1,
               checks={}, feedback=[], advice=[], review_points=review_points(paths))
    if level == 1:
        job["draft"] = repo.snapshot(paths, repo.head, draft=True).stamp
    board["jobs"][ident] = job
    return job


def get(board, ident):
    if ident not in board["jobs"]:
        raise ValueError("Auftrag in diesem Checkout unbekannt")
    return board["jobs"][ident]


def active(job, repo):
    repo.require_branch()
    if job["branch"] != repo.branch or job["state"] != "active":
        raise ValueError("Auftrag inaktiv oder anderer Branch")
    limit(job["level"])
    repo.require_base(job["base"])


def scope(job):
    return [p for task in job["roles"].values() for p in task["paths"]]


def ready(job):
    if job["state"] != "active":
        return []
    roles = job["roles"]
    if "done" not in roles["analysis"]:
        pending = ["analysis"]
    else:
        pending = [r for r in roles if r != "review" and "done" not in roles[r]]
        if not pending:
            if job["checks"].get("state") != "passed":
                return ["check"]
            pending = ["review"]
    return [r for r in pending if not roles[r].get("agent")]


def assignment(job, ticket):
    for role, step in job["roles"].items():
        if ticket and step.get("ticket") == ticket and "done" not in step:
            return role
    raise ValueError("Zuweisung ungültig oder abgelaufen")


def stamp(job, repo, lint=False):
    draft = job["level"] == 1
    snap = repo.snapshot(scope(job), job["base"], lint=lint, draft=draft)
    if draft and snap.stamp != job["draft"]:
        raise ValueError("Arbeitsstand im Entwurfsmodus verändert")
    return snap


def checked(job, repo):
    if job["checks"].get("state") != "passed" or job["checks"]["stamp"] != stamp(job, repo).stamp:
        raise ValueError("Prüfstand veraltet. Erneut check ausführen.")


def claim(job, repo, agent, role=None):
    active(job, repo)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", agent):
        raise ValueError("Ungültige Agentenkennung")
    tasks = job["roles"]
    if any(s.get("agent") == agent and "done" not in s for s in tasks.values()):
        raise ValueError("Agent hat bereits eine offene Zuweisung")
    options = ready(job)
    role = role or next(iter(options), None)
    if role not in options or role == "check":
        raise ValueError("Kein passender freier Schritt. Status prüfen.")
    repo.validate_paths(scope(job))
    if role == "review":
        if agent in job["contributors"]:
            raise ValueError("Review benötigt einen unbeteiligten Agenten")
        checked(job, repo)
    elif agent not in job["contributors"]:
        job["contributors"].append(agent)
    step = tasks[role]
    step.update(agent=agent, since=int(time.time()), ticket=secrets.token_hex(8))
    return dict(job=job["id"], role=role, agent=agent, ticket=step["ticket"], title=job["title"], level=job["level"],
                read=scope(job), write=step["paths"] if job["level"] >= 2 else [],
                brief=BRIEFS[role], review_points=job["review_points"],
                evidence=job["checks"] if role == "review" else {},
                handoff={r: s["done"] for r, s in tasks.items() if "done" in s},
                feedback=job["feedback"][-1:])


def complete(job, repo, ticket, action, summary):
    active(job, repo)
    role = assignment(job, ticket)
    step = job["roles"][role]
    if action == "release":
        job["roles"][role] = dict(paths=step["paths"])
        return
    message = note(summary)
    if role != "review":
        if action != "done":
            raise ValueError("Nur der unabhängige Prüfer entscheidet über das Review")
    elif action == "revise":
        job["feedback"].append(dict(round=job["round"], agent=step["agent"], message=message))
        job["round"] += 1
        for key in job["roles"]:
            if key != "analysis":
                job["roles"][key] = dict(paths=job["roles"][key]["paths"])
        job["checks"] = {}
        return
    elif action == "approve":
        checked(job, repo)
        job["state"] = "draft-reviewed" if job["level"] == 1 else "approved"
    else:
        raise ValueError("Review mit approve oder revise abschließen")
    step.update(done=message, finished=int(time.time()))


def reopen(job, repo, role, summary):
    active(job, repo)
    if (role not in job["roles"] or role in {"analysis", "review"}
            or job["checks"].get("state") not in {"failed", "passed"}
            or job["roles"]["review"].get("ticket")):
        raise ValueError("Erst die Prüfung beenden und ein laufendes Review zurückgeben")
    job["feedback"].append(dict(round=job["round"], role=role, message=note(summary)))
    job["roles"][role] = dict(paths=job["roles"][role]["paths"])
    job["round"] += 1
    job["checks"] = {}


def cancel(job, repo):
    # Revocation must also work at level zero and during a slow check.
    if job["branch"] != repo.branch or job["state"] != "active":
        raise ValueError("Kein aktiver Auftrag auf diesem Branch")
    job.update(state="cancelled", cancelled=int(time.time()), checks={})


def status(job, repo):
    info = dict(job, ready=ready(job))
    if job["branch"] != repo.branch:
        info.update(ready=[], reason="Anderer Branch")
    elif job["state"] != "cancelled":
        if job["state"] == "active":
            try:
                active(job, repo)
            except ValueError as exc:
                return dict(info, ready=[], reason=str(exc))
        try:
            if job["checks"].get("state") == "passed":
                checked(job, repo)
        except (ValueError, OSError):
            next_action = "release" if job["roles"]["review"].get("ticket") else "check"
            info.update(state="stale", ready=[next_action] if job["state"] == "active" else [],
                        reason="Prüfstand veraltet")
    return info
