"""Synthetic Hub contracts. TLS uses a connected socket pair, never a listening port."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from email.message import Message
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from devteam import hub

KEY = "synthetic-development-only"
PROFILE = hub.Routes("hub.test.invalid", "demo-qwen@v1", "demo-worker", "demo-nano@v1")


def row(alias=hub.QWEN, **changes):
    runtime = hub.RUNTIMES[alias]
    name, version = (PROFILE.qwen_ref if alias == hub.QWEN else "demo-nano@v1").split("@")
    return dict(dict(id=alias, object="model", owned_by="b1-ai-hub", root=name,
                     modality="llm", operations=["chat"], enabled=True, status="installed",
                     preferred_runtime=runtime, runtimes=[runtime], b1_inference_host="B1",
                     resource_decision={"accepted": True}, resolved_model=dict(id=name, version=version),
                     b1_context_budget=dict(schema="b1.context-budget.v1", context_tokens=32768)), **changes)


def listed(*rows):
    return dict(object="list", data=list(rows))


class Catalog(unittest.TestCase):
    def test_only_exact_aliases_and_no_implicit_placement(self):
        accepted, blocked = hub.catalog(PROFILE, listed(row(), row(hub.NANO), {"id": "chat-default"}))
        self.assertEqual(list(accepted), [hub.QWEN, hub.NANO])
        self.assertEqual(accepted[hub.QWEN].resolved, PROFILE.qwen_ref)
        self.assertEqual(accepted[hub.NANO].reference, hub.NANO + "=demo-nano@v1")
        self.assertFalse(blocked)
        for rows in ([row(), row()], [{"id": hub.NANO}], [row(id="chat-default")]):
            accepted, blocked = hub.catalog(PROFILE, listed(*rows))
            self.assertFalse(accepted)
            self.assertEqual(set(blocked), {hub.QWEN, hub.NANO})

    def test_unavailable_changed_external_or_ambiguous_never_admitted(self):
        for alias in hub.RUNTIMES:
            for change in (dict(b1_inference_host="P40"), dict(b1_inference_host=None),
                           dict(runtimes=[hub.RUNTIMES[alias], "demo-worker"]),
                           dict(preferred_runtime_override="generic-http"), dict(enabled=1),
                           dict(status="available"), dict(preferred_runtime="openai-compatible"),
                           dict(operations=["embeddings"]), dict(modality="vlm"), dict(owned_by="other"),
                           dict(resource_decision={"accepted": False}), dict(resolved_model=None),
                           dict(root="other"), dict(b1_context_budget={}),
                           dict(b1_context_budget={"schema": "b1.context-budget.v1", "context_tokens": True})):
                with self.subTest(alias=alias, field=change):
                    self.assertFalse(hub.catalog(PROFILE, listed(row(alias, **change)))[0])
        wrong = row()
        wrong["resolved_model"]["version"] = "different"
        self.assertFalse(hub.catalog(PROFILE, listed(wrong))[0])
        wrong = row()
        wrong["b1_context_budget"]["context_tokens"] = 65536
        self.assertFalse(hub.catalog(PROFILE, listed(wrong))[0])
        with self.assertRaises(ValueError):
            hub.catalog(PROFILE, listed("unknown"))


def reply(model):
    response = Mock(status=200, headers=Message())
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["X-B1-Runtime"] = model.runtime
    response.headers["X-B1-Resolved-Model"] = model.resolved
    response.headers["X-B1-Public-Model"] = model.alias
    response.read.return_value = json.dumps(dict(choices=[
        dict(message=dict(role="assistant", content="synthetisch"), finish_reason="stop")])).encode()
    return response


class Chat(unittest.TestCase):
    def setUp(self):
        self.model = hub.parse_model(PROFILE, hub.QWEN, row())
        self.http = self.enterContext(patch.object(hub, "Loopback"))
        with patch.object(hub, "routes", return_value=PROFILE), patch.object(hub, "tls"), \
                patch.object(hub, "credential", return_value=KEY):
            self.client = hub.Client(None)
        self.conn = self.http.return_value
        self.response = self.conn.getresponse.return_value = reply(self.model)

    def test_exact_payload_and_no_hub_default_tools(self):
        self.assertEqual(self.client.chat(self.model, "system", "test", nullcontext()), "synthetisch")
        self.assertEqual(self.conn.request.call_args.args, ("POST", "/v1/chat/completions"))
        payload = json.loads(self.conn.request.call_args.kwargs["body"])
        self.assertEqual(payload, {"model": hub.QWEN, "stream": False, "b1_tools": [], "temperature": 0,
                                   "max_tokens": 1024, "messages": [{"role": "system", "content": "system"},
                                                                    {"role": "user", "content": "test"}]})
        self.assertEqual(self.response.read.call_args.args, (65537,))
        self.conn.close.assert_called_once()

    def test_no_retry_redirect_or_raw_error(self):
        for code in (301, 307, 401, 403, 423, 429, 503):
            self.conn.reset_mock()
            self.response.status = code
            with self.assertRaisesRegex(ValueError, str(code)):
                self.client.models()
            self.conn.request.assert_called_once()
            self.conn.close.assert_called_once()
            self.response.read.assert_not_called()
        self.response.status = 200
        for raw in (b"[]", b"x" * 65537, b"not-json", b'{"a":1,"a":2}', KEY.encode()):
            self.response.read.return_value = raw
            with self.assertRaises(ValueError) as caught:
                self.client.chat(self.model, "system", "case", nullcontext())
            self.assertNotIn(KEY, str(caught.exception))

    def test_runtime_headers_must_be_present_exact_and_unique(self):
        for field in ("X-B1-Runtime", "X-B1-Resolved-Model", "X-B1-Public-Model"):
            for change in ("missing", "duplicate", "changed"):
                response = self.conn.getresponse.return_value = reply(self.model)
                if change != "duplicate":
                    del response.headers[field]
                if change != "missing":
                    response.headers[field] = "other"
                with self.subTest(field=field, change=change), self.assertRaises(ValueError):
                    self.client.chat(self.model, "system", "case", nullcontext())

    def test_no_tool_calls_or_extra_choices(self):
        for choices in ([], [{}, {}], [dict(finish_reason="length")]):
            self.response.read.return_value = json.dumps(dict(choices=choices)).encode()
            with self.assertRaises(ValueError):
                self.client.chat(self.model, "system", "case", nullcontext())
        for extra in (dict(role="user"), dict(tool_calls=[{"name": "lookup"}]), dict(content=""),
                      dict(content="Text\x1b[2J"), dict(content="Test\u202e"),
                      dict(function_call={"name": "lookup"})):
            message = dict({"role": "assistant", "content": "x"}, **extra)
            self.response.read.return_value = json.dumps(
                dict(choices=[dict(message=message, finish_reason="stop")])).encode()
            with self.assertRaises(ValueError):
                self.client.chat(self.model, "system", "case", nullcontext())

    def test_tls_failure_and_timeout_are_sanitized_without_retry(self):
        for failure in (ssl.SSLCertVerificationError(KEY), TimeoutError(KEY)):
            self.conn.reset_mock()
            self.conn.request.side_effect = failure
            with self.assertRaises(ValueError) as caught:
                self.client.models()
            self.assertNotIn(KEY, str(caught.exception))
            self.conn.request.assert_called_once()
            self.conn.getresponse.assert_not_called()
            self.conn.close.assert_called_once()


class Gateway(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        directory = self.root / ".git/b1-dev"
        directory.mkdir(mode=0o700, parents=True)
        self.config = directory / "hub.json"
        self.config.write_text(json.dumps(vars(PROFILE)))
        self.config.chmod(0o600)
        self.ca = directory / "hub-ca.crt"

    def test_profile_is_local_only_and_cannot_override_transport(self):
        self.assertEqual(hub.routes(self.root), PROFILE)
        self.config.write_text('{"server_name":"hub.test.invalid"}')
        profile = hub.routes(self.root)
        self.assertFalse(hub.catalog(profile, listed(row()))[0])
        self.assertFalse(hub.catalog(profile, listed(row(hub.NANO)), p40=True)[0])
        invalid = [dict(server_name=value) for value in (
            "https://hub.invalid", "host:443", "127.0.0.1", "x\r\nHost: test", "a..b", "a.b.", "a/@host", "")]
        invalid += [dict(key="synthetic"), dict(port=80), dict(p40_ref=None),
                    dict(p40_worker="localai"), dict(p40_worker=""), dict(qwen_ref="wrong")]
        with patch.object(hub, "credential") as ask, patch.object(hub, "Loopback") as transport:
            for change in invalid:
                self.config.write_text(json.dumps(vars(PROFILE) | change))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    hub.Client(self.root)
            for raw in ('{"server_name":"a.invalid","server_name":"b.invalid"}',
                        '{"server_name":"a.invalid","p40_worker":"test"}', ' ' * 2049):
                self.config.write_text(raw)
                with self.assertRaises(ValueError):
                    hub.Client(self.root)
            ask.assert_not_called()
            transport.assert_not_called()

    def test_private_profile_rejects_links_and_unsafe_permissions(self):
        self.config.chmod(0o644)
        with self.assertRaises(ValueError):
            hub.routes(self.root)
        self.config.chmod(0o600)
        other = self.root / "other.json"
        os.link(self.config, other)
        with self.assertRaises(ValueError):
            hub.routes(self.root)
        self.config.unlink()
        self.config.symlink_to(other)
        with self.assertRaises(ValueError):
            hub.routes(self.root)
        self.config.unlink()
        other.rename(self.config)
        self.config.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            hub.routes(self.root)
        self.config.parent.chmod(0o700)
        self.assertEqual(hub.routes(self.root), PROFILE)

    def test_trust_and_credential_fail_closed(self):
        with patch.object(hub, "credential") as ask:
            with self.assertRaises(ValueError):
                hub.Client(self.root)
            self.ca.write_text("invalid")
            self.ca.chmod(0o600)
            with self.assertRaises(ValueError):
                hub.Client(self.root)
            self.ca.rename(self.root / "file")
            self.ca.symlink_to(self.root / "file")
            with self.assertRaises(ValueError):
                hub.Client(self.root)
            ask.assert_not_called()
        for value in ("", "value\r\nheader", "unrelated", hub.getpass.GetPassWarning("no tty")):
            with patch.object(hub.getpass, "getpass", side_effect=[value]), self.assertRaises(ValueError):
                hub.credential()
        synthetic = "b1k_" + "x" * 11 + "." + "y" * 43
        with patch.object(hub.getpass, "getpass", return_value=synthetic):
            self.assertEqual(hub.credential(), synthetic)

    def test_tls_on_socket_pair_keeps_host_and_ignores_environment(self):
        key = self.root / "ephemeral.key"
        subprocess.run(["openssl", "req", "-x509", "-nodes", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:prime256v1", "-days", "1",
                        "-subj", "/CN=synthetic", "-addext", "subjectAltName=DNS:" + PROFILE.server_name,
                        "-keyout", str(key), "-out", str(self.ca)], check=True, capture_output=True, timeout=5)
        self.ca.chmod(0o600)
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.load_cert_chain(self.ca, key)
        names = []
        server.set_servername_callback(lambda sock, name, ctx: names.append(name))
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        right.settimeout(5)

        def serve():
            with server.wrap_socket(right, server_side=True) as conn:
                request = b""
                while b"\r\n\r\n" not in request:
                    chunk = conn.recv(4096)
                    if not chunk:
                        raise AssertionError("Fehlende Testanfrage")
                    request += chunk
                body = json.dumps(listed(row())).encode()
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                             + str(len(body)).encode() + b"\r\n\r\n" + body)
                return request

        log = self.root / "unexpected.log"
        with ThreadPoolExecutor(max_workers=1) as pool, patch.dict(
                os.environ, HTTPS_PROXY="http://example.invalid", SSLKEYLOGFILE=str(log)):
            task = pool.submit(serve)
            with patch.object(hub, "credential", return_value=KEY), patch.object(hub, "socket") as module, \
                    patch.object(socket.socket, "connect") as connect:
                module.socket.return_value = left
                client = hub.Client(self.root)
                self.assertEqual(client.context.verify_mode, ssl.CERT_REQUIRED)
                self.assertTrue(client.context.check_hostname)
                self.assertIn(hub.QWEN, client.models()[0])
                connect.assert_called_once_with(("127.0.0.1", 443))
            request = task.result()
        self.assertIn(b"GET /v1/models HTTP/1.1", request)
        self.assertIn(b"Host: hub.test.invalid\r\n", request)
        self.assertIn(b"Authorization: Bearer " + KEY.encode(), request)
        self.assertEqual(names, [PROFILE.server_name])
        self.assertFalse(log.exists())
