"""One fixed synthetic request per host, admitted by the B1 Hub's agent-run scheduler."""
from contextlib import contextmanager, nullcontext
from datetime import datetime
import secrets
import sys
import time

from . import benchmark, hub, models, store
from .resources import boottime, capacity

TARGETS = {"b1": ("B1",), "p40": ("P40",), "both": ("P40", "B1")}


def usage_counts(usage):
    if not isinstance(usage, dict):
        return {}
    counts = {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens")}
    for name, detail in (("prompt_tokens_details", "cached_tokens"),
                         ("completion_tokens_details", "reasoning_tokens")):
        if isinstance(usage.get(name), dict):
            counts[detail] = usage[name].get(detail)
    return {k: n for k, n in counts.items() if type(n) is int and 0 <= n <= 131072}


class Lease:
    """One fresh owner and acquisition. No release of unrelated or superseding runs."""

    def __init__(self, client, model):
        self.client, self.model = client, model
        self.run_id = "dev-" + secrets.token_hex(16)
        self.nonce = secrets.token_hex(16)
        self.generation = None
        self.release_needed = self.released = self.attempted = False
        self.renew_ms = 0

    def request(self, operation, guard):
        reply, _, duration = self.client.lease(self.model, self.run_id, self.nonce, self.generation,
                                               operation, guard)
        required = dict(lease_protocol=2, run_id=self.run_id, acquisition_id=self.nonce,
                        model=self.model.alias, runtime=self.model.runtime, resolved_model=self.model.resolved)
        if any(type(reply.get(k)) is not type(v) or reply[k] != v for k, v in required.items()):
            raise ValueError("Hub-Zuteilung stimmt nicht mit Modell, Version oder Laufzeit überein")
        return reply, duration

    def prepare(self, guard, *, renew=False):
        data, elapsed = self.request("renew" if renew else "acquire", guard)
        generation = data.get("generation")
        if (data.get("status") != "active" or data.get("renewed") is not renew
                or type(generation) is not int or generation < 1 or renew and self.generation != generation):
            raise ValueError("Keine eindeutige aktive GPU-Zuteilung")
        self.generation = generation
        try:
            expiry = datetime.fromisoformat(data["lease_expires_at"])
            if expiry.tzinfo is None:
                raise ValueError
            self.expires = expiry.timestamp()
        except (KeyError, ValueError, TypeError, OverflowError):
            raise ValueError("Kein gültiges Ablaufdatum der GPU-Zuteilung") from None
        self.ready_at = boottime()
        if renew:
            self.renew_ms = elapsed
        else:
            self.prepare_ms = elapsed

    def release(self):
        # Even cancellation or a lost reply must surrender just this run. The
        # server also accepts the private nonce alone after an ambiguous PUT.
        try:
            data, _ = self.request("release", nullcontext())
            # "Already inactive" may mean the scheduler lost the generation
            # without draining it. Only accept that when cleaning up a lost PUT.
            inactive = (self.generation is None and data.get("already_inactive") is True
                        and "generation" not in data)
            generation = data.get("generation")
            matched = (data.get("already_inactive", False) is False
                       and type(generation) is int and generation > 0
                       and (self.generation is None or generation == self.generation))
            if data.get("released") is not True or data.get("status") != "released" or not (inactive or matched):
                raise ValueError
            self.released = True
        except (ValueError, OSError, KeyboardInterrupt):
            # A revoked ticket can prevent writing the state below. Warn here too.
            print("Rückgabe der eigenen GPU-Zuteilung unklar. Hub-Status prüfen.", file=sys.stderr)
            raise ValueError("Keine bestätigte Rückgabe der GPU-Zuteilung") from None

    @contextmanager
    def active(self, guard):
        @contextmanager
        def sending():
            with guard:
                self.release_needed = True
                yield

        try:
            try:
                self.prepare(sending())
            except hub.HubStatusError as exc:
                if exc.status in (400, 401, 403, 404, 405, 409, 422, 423, 429):
                    self.release_needed = False  # Denied before any acquisition.
                raise
            yield
        finally:
            if self.release_needed:
                self.release()


def selected(config, listing, host):
    p40 = host == "P40"
    alias, reference = (hub.NANO, config.p40_ref) if p40 else (hub.QWEN, config.qwen_ref)
    allowed, blocked = hub.catalog(config, listing, p40=p40)
    if alias not in allowed:
        raise ValueError("Katalog gesperrt. " + blocked[alias])
    model = allowed[alias]
    if model.host != host or model.resolved != reference:
        raise ValueError("Version oder Route weicht von der bestätigten Zuordnung ab")
    if model.context < len(benchmark.prompt().encode()) + 2048:
        raise ValueError("Kontext zu klein")
    return model


def current(db, repo, ident, ticket):
    job, role = models.assignment(db, repo, ident, ticket)
    if role != "tests":
        raise ValueError("Messung über die GPU-Zuteilung erfordert ein Testticket")
    return job


def settle_gpu():
    # A model start or renewal can leave a stale busy sample. The send guard
    # still requires an idle GPU and a fresh confirmation after this short wait.
    for _ in range(10):
        if capacity(gpu=True).gpu_busy == 0:
            return
        time.sleep(0.5)


def measure_one(client, repo, ident, ticket, host):
    def match(db, expected):
        job = current(db, repo, ident, ticket)
        if job.get("warm_attempts", {}).get(host, {}).get("state") != expected:
            raise ValueError("Messung nicht mehr in der erwarteten Phase")
        return job

    @contextmanager
    def guard(expected, *, chat=False):
        nonlocal readiness
        with store.transaction(repo.root) as db:
            match(db, expected)
            readiness = capacity(gpu=True)
            readiness.require_scheduler()
            if expected == "preparing" and not 0 <= boottime() - lookup <= 60:
                raise ValueError("Katalog nicht mehr aktuell")
            if expected == "ready":
                if host == "B1":
                    readiness.require_hub(compact=True)
                else:
                    readiness.require(768)  # Only the Hub knows the remote GPU budget.
                if not 0 <= boottime() - lease.ready_at <= 15:
                    raise ValueError("Bereitschaft abgelaufen")
                if chat:
                    if lease.expires - time.time() < 25:
                        raise ValueError("GPU-Zuteilung abgelaufen oder zu kurz")
                    lease.attempted = True
            yield

    readiness = None
    lookup = boottime()
    model = selected(client.config, client.listing(guard(None)), host)
    lease = Lease(client, model)
    before = capacity(gpu=True)
    before.require_scheduler()
    phase = "preparing"
    # Persist before requesting a lease. Neither a crash nor a new ticket
    # should silently spend a second attempt.
    with store.transaction(repo.root, write=True) as db:
        job = match(db, None)
        job.setdefault("warm_attempts", {})[host] = dict(
            state=phase, time=int(time.time()), host=host, reference=model.reference, runtime=model.runtime,
            b1_ram_before_mib=before.free_mib, b1_vram_before_mib=before.vram_mib)
    print(f"{host} – der Hub prüft die Belegung und bereitet das Modell vor.", file=sys.stderr)
    try:
        with lease.active(guard(phase)):
            with store.transaction(repo.root, write=True) as db:
                job = match(db, phase)
                job["warm_attempts"][host].update(state="ready", prepare_ms=lease.prepare_ms)
            phase = "ready"
            settle_gpu()
            # The first expiry is computed *before* loading. Renew the same
            # generation once if it may not cover the bounded chat response.
            if lease.expires - time.time() < 190:
                lease.prepare(guard(phase), renew=True)
                settle_gpu()
            answer, elapsed, usage = client.measured_cases(model, lease.run_id, lease.expires,
                                                           guard(phase, chat=True))
            result = benchmark.evaluate(answer, elapsed)
        record = dict(model=model.alias, reference=model.reference, runtime=model.runtime, host=host,
                      role="tests", time=int(time.time()), round=job["round"], synthetic_only=host == "P40",
                      b1_vram_mismatch=model.b1_vram_mismatch, preparation="hub-agent-run-v2",
                      prepare_ms=lease.prepare_ms, renew_ms=lease.renew_ms, usage=usage_counts(usage), **result)
        with store.transaction(repo.root, write=True) as db:
            job = match(db, phase)
            job["warm_attempts"][host].update(state="done", released=lease.released,
                                              b1_ram_ready_mib=readiness.free_mib,
                                              b1_vram_ready_mib=readiness.vram_mib)
            job.setdefault("benchmarks", []).append(record)
    except BaseException as exc:
        with store.transaction(repo.root, write=True) as db:
            state = match(db, phase)["warm_attempts"][host]
            state.update(state="unconfirmed", phase=phase, released=lease.released, attempted=lease.attempted)
            if isinstance(exc, hub.HubStatusError):
                state["http"] = exc.status
        raise
    print(f"{host} – {sum(result['passed'].values())} von 4 richtig, Zuteilung zurückgegeben.", file=sys.stderr)
    return record


def run(repo, ident, ticket, target, *, confirmed, p40, allow_load):
    if target not in TARGETS or confirmed is not True or allow_load is not True:
        raise ValueError("Ziel, lokale Hub-Route und mögliches Laden oder Wechseln ausdrücklich bestätigen")
    needs_p40 = "P40" in TARGETS[target]
    if p40 is not needs_p40:
        raise ValueError("Nur für p40 und both die private P40-Route mit --confirmed-p40 bestätigen")
    with store.exclusive():
        with store.transaction(repo.root) as db:
            attempts = current(db, repo, ident, ticket).get("warm_attempts", {})
            if any(a.get("state") != "done" or a.get("released") is not True for a in attempts.values()):
                raise ValueError("Ungeklärter vorheriger Versuch. Kein Neuversand.")
            todo = [host for host in TARGETS[target] if host not in attempts]
        if not todo:
            raise ValueError("Messung bereits ausgeführt. Keine Wiederholung.")
        capacity(gpu=True).require_scheduler()
        client = hub.Client(repo.root)
        return [measure_one(client, repo, ident, ticket, host) for host in todo]
