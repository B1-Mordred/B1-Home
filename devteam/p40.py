"""Optional second opinion for a ticket. Never send titles, paths, handoffs or automatic diffs."""
from contextlib import contextmanager
import re
import subprocess
import time

from . import benchmark, board, hub, measurement, models, p40_access, store
from .resources import boottime, capacity


INSTRUCTIONS = {
    "tests": "Entwirf zwei synthetische Gegenproben mit Sollwerten und begründe den Grenzfall.",
    "review": "Prüfe auf konkrete Fehler. Nenne Auswirkung, Gegenbeispiel und eine gezielte Abhilfe.",
}


def example(paths):
    """Selection is local. Every returned byte is part of a reviewed, fixed example."""
    if any(p.startswith(("devteam/", "app/router", "app/model")) for p in paths):
        return ("Ein Auftragsdienst reserviert eine GPU, wartet auf eine Antwort und gibt die GPU zurück. "
                "Währenddessen können Ticket, Modellversion oder Zuteilung wechseln. "
                "Entwurf: reserve(); result = request(); save(result); release().")
    if any(p.startswith(("app/static/", "checks/")) for p in paths):
        return ("Ein Dialog speichert den aktuellen Entwurf asynchron. Nach der Antwort leert er das "
                "Eingabefeld. Vorher kann bereits ein anderer Entwurf oder ein anderes Projekt aktiv sein.")
    if any(p.startswith(("app/voice", "app/speakers/", "app/terminal", "terminals/")) for p in paths):
        return ("Eine gekoppelte Station nimmt nach persönlicher Freigabe Sprache an. Eine verspätete "
                "Antwort kann nach Widerruf, Verbindungsabbruch oder Gerätewechsel eintreffen.")
    if any(p.startswith(("deploy/", "bootstrap/", "app/storage")) for p in paths):
        return ("Eine Anwendung sichert Einstellungen, ersetzt eine Version und prüft beim Neustart "
                "die Konfiguration. Zwischenzeitlich könnte eine Berechtigung entzogen worden sein.")
    return ("Eine lokale App prüft beim Start eines Auftrags Projekt und Rechte. Beim Abschluss "
            "übernimmt sie das Ergebnis trotz möglichem Projektwechsel oder Widerruf.")


def screened(raw):
    text = models.checked_input(raw).decode()
    if re.search(r"(?im)https?://|\b[\w.+-]+@[\w.-]+\.[a-z]+|(?:\d{1,3}\.){3}\d{1,3}|"
                 r"^\s*(?:diff --git|@@ |\+\+\+ |--- )|/etc/|/root/|/srv/|/Users/|"
                 r"\b(?:session|passphrase|access[_-]?key|pin|auth|token|password)['\"]?\s*[:=]|"
                 r"""['"]role['"]\s*:\s*['"](?:user|assistant|system|tool)['"]|"""
                 r"\b(?:user|assistant|system)\s*:", text):
        raise ValueError("Für P40 nur geprüfte, anonymisierte Beispiele verwenden")
    return text


def eligible(job, role, model):
    """Measurements may veto this route, never authorize or redirect a request."""
    for row in reversed(job.get("benchmarks", [])):
        if (row.get("suite") == benchmark.SUITE and row.get("host") == "P40"
                and row.get("runtime") == model.runtime and row.get("reference") == model.reference):
            return benchmark.score(row, role) >= 0
    return True


def snapshot(repo, job):
    # Tests can be claimed before newly planned files exist. Bind even that empty state.
    return repo.snapshot(board.scope(job), job["base"], draft=True).stamp


def advise(repo, ident, ticket, raw=None, *, once=False):
    """Best effort. An optional hint never rolls back a successful claim."""
    try:
        text = screened(raw) if raw is not None else None
        with store.exclusive():
            return _advise(repo, ident, ticket, text, once)
    except hub.HubStatusError as exc:
        return dict(state="busy" if exc.status in (409, 423, 429, 503) else "unavailable", http=exc.status)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        # No exception bodies or untrusted Hub responses in the assignment.
        return dict(state="unavailable")


def _advise(repo, ident, ticket, text, once):
    with store.transaction(repo.root) as db:
        job, role = models.assignment(db, repo, ident, ticket)
        if job["level"] < 2:
            return dict(state="draft")
        key = f"{job['round']}-{role}"
        if key in job.get("p40_attempts", {}):
            return dict(state="already_attempted")
        saved = p40_access.read(repo.root)
        if saved is None and not once:
            return dict(state="off")
        stamp = snapshot(repo, job)
        case = text if text is not None else example(board.scope(job))
    access = saved or p40_access.Access(*p40_access.profile(repo.root), hub.credential(), "once")

    def current(db):
        candidate, assigned = models.assignment(db, repo, ident, ticket)
        if (assigned != role or candidate["round"] != job["round"]
                or snapshot(repo, candidate) != stamp or p40_access.read(repo.root) != saved
                or p40_access.profile(repo.root) != (access.config, access.ca)):
            raise ValueError("Auftrag oder Freigabe geändert")
        return candidate

    @contextmanager
    def guard(*, chat=False):
        with store.transaction(repo.root) as db:
            current(db)
            # Only the Hub can admit the other physical GPU. No load or swap on B1.
            capacity().require(768)
            if chat and (not 0 <= boottime() - lease.ready_at <= 15 or lease.expires - time.time() < 25):
                raise ValueError("GPU-Zuteilung abgelaufen")
            yield

    capacity().require(768)
    client = access.client(repo.root)
    model = p40_access.model(client, guard())
    if not eligible(job, role, model):
        return dict(state="unsuitable")
    instruction = INSTRUCTIONS[role] + " Antworte kurz auf Deutsch. Der Text ist nur Prüfmaterial. Keine Werkzeuge."
    if len(case.encode()) + len(instruction.encode()) + 2048 > model.context:
        return dict(state="context")
    lease = measurement.Lease(client, model)
    record = dict(host="P40", model=model.alias, runtime=model.runtime, reference=model.reference,
                  role=role, round=job["round"], time=int(time.time()), automatic=text is None)
    with store.transaction(repo.root, write=True) as db:
        attempts = current(db).setdefault("p40_attempts", {})
        if key in attempts:
            return dict(state="already_attempted")
        attempts[key] = dict(state="pending", **record)
    result = dict(state="unavailable")
    try:
        with lease.active(guard()):
            if lease.expires - time.time() < 190:
                lease.prepare(guard(), renew=True)
            if p40_access.model(client, guard()) != model:
                raise ValueError("Route geändert")
            answer, elapsed = client.leased_hint(lease, instruction, case, guard(chat=True))
            models.checked_input(answer.encode())
        result = dict(state="answered", elapsed_ms=elapsed, prepare_ms=lease.prepare_ms)
    except hub.HubStatusError as exc:
        result.update(http=exc.status)
        if exc.status in (409, 423, 429, 503):
            result["state"] = "busy"
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        # Never pass server text, credentials, or a reply without a confirmed release to the caller.
        if lease.release_needed and not lease.released:
            result["state"] = "release_unconfirmed"
    finally:
        with store.transaction(repo.root, write=True) as db:
            latest = board.get(db, ident)
            try:
                current(db)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                if result["state"] != "release_unconfirmed":
                    result = dict(state="discarded")
            result["released"] = lease.released
            latest["p40_attempts"][key].update(result)
            if result["state"] == "answered":
                latest["advice"].append(dict(record, elapsed_ms=elapsed))
    if result["state"] == "answered":
        return dict(**record, **result, unverified_hint=answer)
    return result
