"""OpenAI-compatible adapter against a fake local server (no LM Studio needed)."""

import json
import math
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from nexo.ai.openai_compat import OpenAICompatProvider
from nexo.ai.provider import AIResponseError, AIUnavailableError
from nexo.config import Settings


class FakeLMStudio(BaseHTTPRequestHandler):
    state = "loaded"
    chat_content = '{"ok": true}'
    reasoning = ""
    requests: list = []  # noqa: RUF012 - shared on purpose between handler instances

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/v0/models":
            data = [
                {"id": "chat-m", "type": "llm", "state": FakeLMStudio.state},
                {"id": "emb-m", "type": "embeddings", "state": FakeLMStudio.state},
            ]
            self._send(200, {"data": data})
        else:
            self._send(200, {"data": [{"id": "chat-m"}, {"id": "emb-m"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeLMStudio.requests.append((self.path, body))
        if self.path == "/v1/embeddings":
            data = [
                {"index": i, "embedding": [float(len(t)), 1.0, 0.0]}
                for i, t in enumerate(body["input"])
            ]
            self._send(200, {"data": data})
        else:
            message = {"role": "assistant", "content": FakeLMStudio.chat_content}
            if FakeLMStudio.reasoning:
                message["reasoning_content"] = FakeLMStudio.reasoning
            self._send(200, {"choices": [{"message": message}], "usage": {}})

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    FakeLMStudio.state = "loaded"
    FakeLMStudio.chat_content = '{"ok": true}'
    FakeLMStudio.reasoning = ""
    FakeLMStudio.requests = []
    httpd = HTTPServer(("127.0.0.1", 0), FakeLMStudio)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_port
    httpd.shutdown()


def provider(port, **kw) -> OpenAICompatProvider:
    settings = Settings(
        secret_key="x" * 40,
        data_dir=Path("/tmp/nexo-unused"),
        llm_base_url=f"http://127.0.0.1:{port}/v1",
        llm_chat_model="chat-m",
        llm_embedding_model="emb-m",
        testing=True,
        **kw,
    )
    return OpenAICompatProvider(settings)


SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def test_chat_json_sends_schema_and_disables_reasoning(server):
    result = provider(server).chat_json([{"role": "user", "content": "hola"}], SCHEMA, "prueba")
    assert result == {"ok": True}
    path, body = FakeLMStudio.requests[-1]
    assert path == "/v1/chat/completions"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert body["reasoning_effort"] == "none"
    assert "ttl" not in body  # autoload off: never asks LM Studio to load anything


def test_reasoning_is_discarded(server):
    FakeLMStudio.reasoning = "pensamiento interno secreto"
    FakeLMStudio.chat_content = '<think>más razonamiento</think>\n{"ok": true}'
    assert provider(server).chat_json([], SCHEMA, "prueba") == {"ok": True}


def test_invalid_json_raises_response_error(server):
    FakeLMStudio.chat_content = "esto no es JSON"
    with pytest.raises(AIResponseError):
        provider(server).chat_json([], SCHEMA, "prueba")


def test_model_not_loaded_is_reported_instead_of_loading_it(server):
    FakeLMStudio.state = "not-loaded"
    with pytest.raises(AIUnavailableError, match="no está cargado"):
        provider(server).chat_json([], SCHEMA, "prueba")
    assert FakeLMStudio.requests == []


def test_autoload_requests_ttl(server):
    FakeLMStudio.state = "not-loaded"
    provider(server, llm_autoload=True, llm_ttl_s=90).chat_json([], SCHEMA, "prueba")
    assert FakeLMStudio.requests[-1][1]["ttl"] == 90


def test_embeddings_are_normalized_and_batched(server):
    p = provider(server)
    vectors = p.embed(["a", "bbb"] * 40)
    assert len(vectors) == 80
    for v in vectors:
        assert math.isclose(sum(x * x for x in v), 1.0, rel_tol=1e-6)
    assert len([r for r in FakeLMStudio.requests if r[0] == "/v1/embeddings"]) >= 2


def test_qwen3_embedding_queries_get_an_instruction():
    q = OpenAICompatProvider.query_prefix_for("text-embedding-qwen3-embedding-0.6b")
    assert q.startswith("Instruct:")
    assert OpenAICompatProvider.query_prefix_for("text-embedding-bge-m3") == ""


def test_server_down_is_unavailable():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(AIUnavailableError):
        provider(port).embed(["hola"])


def test_hostname_resolving_outside_loopback_is_blocked(server, monkeypatch):
    real = socket.getaddrinfo

    def fake(host, *args, **kwargs):
        if host == "localhost":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", server))]
        return real(host, *args, **kwargs)

    settings_port = server
    p = OpenAICompatProvider(
        Settings(
            secret_key="x" * 40,
            data_dir=Path("/tmp/nexo-unused"),
            llm_base_url=f"http://localhost:{settings_port}/v1",
            llm_chat_model="chat-m",
            llm_embedding_model="emb-m",
            testing=True,
        )
    )
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    with pytest.raises(AIUnavailableError, match="fuera del equipo"):
        p.embed(["hola"])
    assert FakeLMStudio.requests == []


def test_proxy_environment_variables_are_ignored(server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://10.9.9.9:3128")
    monkeypatch.setenv("ALL_PROXY", "http://10.9.9.9:3128")
    assert provider(server).chat_json([], SCHEMA, "prueba") == {"ok": True}
