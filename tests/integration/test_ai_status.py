import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from conftest import create_workspace
from nexo.ai.health import check_ai


def test_app_works_and_reports_ai_unavailable_when_server_is_down(client, pdf_bytes):
    ws = create_workspace(client)
    status = client.get("/estado/ia").get_data(as_text=True)
    assert "IA no disponible" in status
    assert client.get(f"/w/{ws}/").status_code == 200
    assert client.get(f"/w/{ws}/buscar?q=algo").status_code == 200


class _ModelsHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"object":"list","data":[{"id":"modelo-chat"},{"id":"modelo-emb"}]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_lmstudio():
    server = HTTPServer(("127.0.0.1", 0), _ModelsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def test_ai_available_lists_models(fake_lmstudio):
    status = check_ai(fake_lmstudio, use_cache=False)
    assert status.available
    assert status.models == ["modelo-chat", "modelo-emb"]


def test_ai_unavailable_message():
    status = check_ai("http://127.0.0.1:9/v1", use_cache=False)
    assert not status.available
    assert "no disponible" in status.message
