"""Narrow B1 gateway client. No runtime management, redirects, discovery or fallback."""
from contextlib import nullcontext
from dataclasses import dataclass
import getpass
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import time
import warnings
from urllib.parse import urlencode

from . import benchmark
from .resources import boottime
from .store import private, state_dir

QWEN = "qwen4-35b-a3b-strata-compact"
NANO = "mistral5-nano-mxfp4-eval"
RUNTIMES = {QWEN: "strata", NANO: "localai"}
# Exact bytes of the reviewed entwicklung-v1 request, including the empty tool list.
P40_REQUEST_SHA256 = "89228c714177df9df12b40c719df1a8d9e15b1679aabfe8ee6c2810f5f09fc48"
QWEN_REQUEST_SHA256 = "779b1f92b17dad01c0667d5fc9d12883c7236545dce01307a8ceb9e1925c7c39"
IDENTIFIER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,127}")


@dataclass(frozen=True)
class Routes:
    """Operator-approved names and pins. No address, port, key or fallback."""
    server_name: str
    qwen_ref: str | None = None
    p40_worker: str | None = None
    p40_ref: str | None = None


def read_private(root, name, limit):
    folder = os.open(state_dir(root), os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        private(os.fstat(folder), directory=True)
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(name, flags, dir_fd=folder), "rb") as file:
            private(os.fstat(file.fileno()))
            raw = file.read(limit + 1)
            if len(raw) > limit:
                raise ValueError
            return raw.decode("ascii")
    finally:
        os.close(folder)


def routes(root):
    try:
        data = benchmark.strict_json(read_private(root, "hub.json", 2048))
        if not isinstance(data, dict) or set(data) - {"server_name", "qwen_ref", "p40_worker", "p40_ref"}:
            raise ValueError
        if not all(isinstance(s, str) for s in data.values()):
            raise ValueError
        config = Routes(**data)
        labels = config.server_name.split(".")
        if (len(config.server_name) > 253 or len(labels) < 2 or not labels[-1].isalpha()
                or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in labels)):
            raise ValueError
        if ("p40_worker" in data) != ("p40_ref" in data):
            raise ValueError
        if config.p40_worker is not None and (not IDENTIFIER.fullmatch(config.p40_worker)
                                              or config.p40_worker in RUNTIMES.values()):
            raise ValueError
        for ref in (config.qwen_ref, config.p40_ref):
            if ref is not None and (ref.count("@") != 1 or not all(IDENTIFIER.fullmatch(x) for x in ref.split("@"))):
                raise ValueError
        return config
    except (OSError, ValueError, TypeError, RecursionError):
        raise ValueError("Privates Hub-Profil .git/b1-dev/hub.json (0600) fehlt oder ist ungültig") from None


class HubStatusError(ValueError):
    """Keep the numeric status without exposing the Hub's error body."""

    def __init__(self, status):
        self.status = status
        super().__init__(f"Hub meldet HTTP {status}. Kein weiterer Versuch.")


@dataclass(frozen=True)
class Model:
    alias: str
    runtime: str
    resolved: str
    context: int
    host: str = "B1"
    b1_vram_mismatch: bool = False

    @property
    def reference(self):
        return f"{self.alias}={self.resolved}"

    @property
    def on_b1(self):
        return self.host == "B1" and self.alias in RUNTIMES and RUNTIMES[self.alias] == self.runtime


def measurement_digest(model, config):
    if model.on_b1 and model.alias == QWEN and model.resolved == config.qwen_ref:
        return QWEN_REQUEST_SHA256
    if (model.host, model.alias, model.runtime, model.resolved) == ("P40", NANO, config.p40_worker, config.p40_ref):
        return P40_REQUEST_SHA256
    raise ValueError("Keine zulässige Messroute oder Modellversion")


def parse_model(config, alias, row, *, p40=False):
    if alias not in RUNTIMES or row.get("id") != alias or (p40 and alias != NANO):
        raise ValueError("Unzulässiger Modellalias")
    host, runtime = ("P40", config.p40_worker) if p40 else ("B1", RUNTIMES[alias])
    if p40 and not config.p40_worker:
        raise ValueError("Keine private P40-Route freigegeben")
    overrides = (runtime,) if p40 else (None, runtime)
    if (row.get("object") != "model" or row.get("owned_by") != "b1-ai-hub"
            or row.get("enabled") is not True or row.get("status") != "installed"
            or row.get("modality") != "llm" or not isinstance(row.get("operations"), list)
            or "chat" not in row["operations"]):
        raise ValueError("Keine bestätigte Chat-Installation")
    if (row.get("b1_inference_host") != host or row.get("preferred_runtime") != runtime
            or row.get("preferred_runtime_override") not in overrides
            or row.get("runtimes") != [runtime]):
        if not p40 and row.get("b1_inference_host") == "P40":
            raise ValueError("Ziel P40. Für B1-Anfragen gesperrt.")
        raise ValueError(f"Keine eindeutige {host}-Route")
    # ModelCatalog._decision_for evaluates every manifest against the B1 profile.
    # The Hub checks LAN workers separately under their own GPU lease. Only the
    # exact B1 VRAM classification is inapplicable to the pinned P40 route above.
    decision = row.get("resource_decision")
    if not isinstance(decision, dict) or type(decision.get("accepted")) is not bool:
        raise ValueError("Ressourceneinstufung im Hub-Katalog fehlt oder ist ungültig")
    mismatch = (p40 and row.get("resource_label") == "incompatible" and decision == {
        "accepted": False, "label": "incompatible", "reason": "estimated VRAM exceeds physical GPU memory"})
    if not mismatch and (not decision["accepted"] or "incompatible" in
                         (decision.get("label"), row.get("resource_label"))):
        raise ValueError("Ressourceneinstufung des Hub-Katalogs nicht zulässig")
    model = row.get("resolved_model")
    if (not isinstance(model, dict) or model.get("id") != row.get("root")
            or not all(isinstance(model.get(k), str) and IDENTIFIER.fullmatch(model[k])
                       for k in ("id", "version"))):
        raise ValueError("Modellkennung oder Version unklar")
    resolved = f"{model['id']}@{model['version']}"
    if alias == QWEN and resolved != config.qwen_ref:
        raise ValueError("Abweichung vom geprüften Compact-Manifest")
    if p40 and resolved != config.p40_ref:
        raise ValueError("Abweichende P40-Modellversion")
    budget = row.get("b1_context_budget")
    if (not isinstance(budget, dict) or budget.get("schema") != "b1.context-budget.v1"
            or type(budget.get("context_tokens")) is not int or budget["context_tokens"] <= 0):
        raise ValueError("Kontextgröße unbekannt")
    if alias == QWEN and budget["context_tokens"] != 32768:
        raise ValueError("Abweichende Kontextgröße des Compact-Profils")
    return Model(alias, runtime, resolved, budget["context_tokens"], host, mismatch)


def catalog(config, data, *, p40=False):
    if (data.get("object") != "list" or not isinstance(data.get("data"), list)
            or any(not isinstance(row, dict) for row in data["data"])):
        raise ValueError("Ungültige Modellliste")
    allowed, blocked = {}, {}
    for alias in (NANO,) if p40 else RUNTIMES:
        matches = [row for row in data["data"] if row.get("id") == alias]
        if len(matches) != 1:
            blocked[alias] = "Alias fehlt oder ist mehrdeutig"
            continue
        try:
            allowed[alias] = parse_model(config, alias, matches[0], p40=p40)
        except ValueError as exc:
            blocked[alias] = str(exc)
    return allowed, blocked


def tls(root, *, expected=None):
    """Use only the operator-verified public Hub CA, never proxy, keylog or trust-store variables."""
    try:
        pem = read_private(root, "hub-ca.crt", 16384)
        if expected is not None and hashlib.sha256(pem.encode("ascii")).hexdigest() != expected:
            raise ValueError
        if not re.fullmatch(
                r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*", pem):
            raise ValueError
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cadata=pem)
        return context
    except (OSError, ValueError):
        raise ValueError("Geprüftes öffentliches Hub-CA-Zertifikat .git/b1-dev/hub-ca.crt (0600) erforderlich") from None


def validate_key(key):
    # Service API key format from the B1 control plane. Reject session and bootstrap credentials.
    if not isinstance(key, str) or not re.fullmatch(r"b1k_[a-zA-Z0-9_-]{11}\.[a-zA-Z0-9_-]{43}", key):
        raise ValueError("Ungültiger Entwicklungszugang")
    return key


def credential():
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            key = getpass.getpass("Separater Hub-Entwicklungszugang (verdeckt): ")
        except (getpass.GetPassWarning, EOFError, OSError):
            raise ValueError("Verdeckte Eingabe am eigenen Terminal erforderlich") from None
    return validate_key(key)


class Loopback(http.client.HTTPSConnection):
    def connect(self):
        # Numeric TCP destination, but keep the real hostname for SNI, certificate and Host.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout)
            sock.connect(("127.0.0.1", 443))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class Client:
    def __init__(self, root, *, config=None, access=None, expected_ca=None):
        self.config = routes(root) if config is None else config
        self.context = tls(root, expected=expected_ca) if expected_ca else tls(root)
        self._key = credential() if access is None else validate_key(access)

    def _request(self, send_guard, body=None):
        if body is None:
            return self._exchange("GET", "/v1/models", send_guard)[:2]
        return self._exchange("POST", "/v1/chat/completions", send_guard, body)[:2]

    def _exchange(self, method, path, send_guard, body=None, *, run_id=None, expires=None):
        """One exchange. Measure from the guarded send to the last response byte."""
        listing = method == "GET"
        limit = (2 << 20) if listing else 65536
        headers = {"Authorization": "Bearer " + self._key, "Accept": "application/json",
                   "Content-Type": "application/json", "Connection": "close"}
        clock = boottime if method == "PUT" or run_id is not None else time.monotonic
        if run_id is not None:
            headers["X-B1-Agent-Run"] = run_id
        conn = Loopback(self.config.server_name, 443, timeout=6, context=self.context)
        try:
            conn.connect()
            conn.auto_open = False
            # A ticket can be revoked while TLS is connecting. Guard only the write, never the reply.
            with send_guard:
                timeout = {"GET": 6, "PUT": 290, "POST": 180, "DELETE": 45}[method]
                if expires is not None:
                    timeout = min(timeout, expires - time.time() - 5)
                    if timeout < 20:
                        raise ValueError("GPU-Zuteilung abgelaufen oder zu kurz")
                started = clock()
                conn.request(method, path, body=body, headers=headers)
            if not listing:
                conn.sock.settimeout(timeout)
            response = conn.getresponse()
            if response.status != 200:
                raise HubStatusError(response.status)
            if response.headers.get_content_type() != "application/json":
                raise ValueError("Keine JSON-Antwort des Hubs")
            raw = response.read(limit + 1)
            duration = clock() - started
            # Socket timeouts apply to individual reads. Do not rank a late or
            # trickled response even if each individual read completed on time.
            if not 0 <= duration <= timeout or expires is not None and time.time() >= expires - 5:
                raise ValueError("Zeitfenster für die Hub-Antwort abgelaufen")
            elapsed = round(duration * 1000)
            if len(raw) > limit or self._key.encode() in raw:
                raise ValueError("Hub-Antwort verworfen")
            try:
                result = benchmark.strict_json(raw.decode("utf-8"))
            except (ValueError, RecursionError):
                raise ValueError("Ungültige Hub-Antwort") from None
            if not isinstance(result, dict):
                raise ValueError("Ungültiges Hub-Format")
            return result, response.headers, elapsed
        except ssl.SSLCertVerificationError:
            raise ValueError("Hub-Zertifikat nicht bestätigt. CA und Hub-Namen prüfen.") from None
        except (OSError, http.client.HTTPException):
            raise ValueError("Lokale Hub-Verbindung fehlgeschlagen. Vor erneutem Aufruf Auslastung prüfen.") from None
        finally:
            conn.close()

    def listing(self, send_guard=None):
        return self._request(send_guard if send_guard is not None else nullcontext())[0]

    def models(self, send_guard=None):
        return catalog(self.config, self.listing(send_guard))

    def chat(self, model, instruction, text, send_guard):
        if not model.on_b1:
            raise ValueError("Freie Eingaben nur auf B1")
        return self._complete(model, instruction, text, send_guard)

    def p40_benchmark(self, model, send_guard):
        if (model.host, model.alias, model.runtime, model.resolved) != (
                "P40", NANO, self.config.p40_worker, self.config.p40_ref):
            raise ValueError("Nur Mistral Nano auf der geprüften P40-Route")
        return self._complete(model, benchmark.INSTRUCTION, benchmark.prompt(), send_guard)

    def lease(self, model, run_id, nonce, generation, operation, send_guard):
        """Only the public per-run v2 protocol. No direct runtime controls."""
        measurement_digest(model, self.config)
        if not re.fullmatch(r"dev-[0-9a-f]{32}", run_id) or not re.fullmatch(r"[0-9a-f]{32}", nonce):
            raise ValueError("Ungültige Kennung der Hub-Zuteilung")
        path = f"/v1/agent-runs/{run_id}/lease"
        fields = dict(model=model.alias, acquisition_id=nonce)
        if generation is not None:
            fields["generation"] = generation
        if operation == "release":
            return self._exchange("DELETE", path + "?" + urlencode(fields), send_guard)
        if operation not in {"acquire", "renew"}:
            raise ValueError("Unbekannte Zuteilungsoperation")
        body = json.dumps(dict(fields, operation=operation)).encode()
        return self._exchange("PUT", path, send_guard, body)

    def measured_cases(self, model, run_id, expires, send_guard):
        digest = measurement_digest(model, self.config)
        if not re.fullmatch(r"dev-[0-9a-f]{32}", run_id):
            raise ValueError("Ungültige Kennung der Hub-Zuteilung")
        body = self._body(model, benchmark.INSTRUCTION, benchmark.prompt())
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError("Synthetischer Fallkatalog geändert")
        data, headers, elapsed = self._exchange("POST", "/v1/chat/completions", send_guard, body,
                                                 run_id=run_id, expires=expires)
        return self._message(model, data, headers), elapsed, data.get("usage")

    def leased_hint(self, lease, instruction, text, send_guard):
        """P40-specific path. Normal chat and the fixed benchmark stay separate."""
        model = lease.model
        if (lease.client is not self or not lease.release_needed or lease.released or lease.generation is None
                or not re.fullmatch(r"dev-[0-9a-f]{32}", lease.run_id)
                or model.host != "P40" or model.runtime != "lan-qwen-worker"
                or model.runtime != self.config.p40_worker or model.alias != NANO
                or model.resolved != self.config.p40_ref):
            raise ValueError("Keine aktive P40-Zuteilung für Nano")
        body = self._body(model, instruction, text)
        data, headers, elapsed = self._exchange("POST", "/v1/chat/completions", send_guard, body,
                                                 run_id=lease.run_id, expires=lease.expires)
        return self._message(model, data, headers), elapsed

    @staticmethod
    def _body(model, instruction, text):
        payload = dict(
            model=model.alias, stream=False, temperature=0, max_tokens=1024, b1_tools=[],
            messages=[dict(role="system", content=instruction), dict(role="user", content=text)])
        return json.dumps(payload, sort_keys=True).encode()

    def _complete(self, model, instruction, text, send_guard):
        body = self._body(model, instruction, text)
        if not model.on_b1 and hashlib.sha256(body).hexdigest() != P40_REQUEST_SHA256:
            raise ValueError("P40-Messung gesperrt. Synthetischer Fallkatalog geändert.")
        data, headers = self._request(send_guard, body)
        return self._message(model, data, headers)

    def _message(self, model, data, headers):
        # Non-streaming B1 responses identify the actual route in HTTP headers.
        for key, value in (("X-B1-Runtime", model.runtime), ("X-B1-Resolved-Model", model.resolved),
                           ("X-B1-Public-Model", model.alias)):
            if headers.get_all(key) != [value]:
                raise ValueError("Hub-Route oder Modellversion geändert. Antwort verworfen.")
        choices = data.get("choices")
        if (not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict)
                or choices[0].get("finish_reason") != "stop"):
            raise ValueError("Keine eindeutige abgeschlossene Antwort")
        message = choices[0].get("message")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or message.get("tool_calls") or message.get("function_call")
                or not isinstance(message.get("content"), str) or not message["content"].strip()
                or self._key in message["content"]
                or any(not c.isprintable() and c not in "\r\n\t" for c in message["content"])):
            raise ValueError("Keine reine Textantwort")
        return message["content"]
