"""Keep-alive-Client der Latenz-Messung gegen einen lokalen Testserver."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from finance_ai.latency.keepalive import KeepAliveClient

UA = "Test test@example.com"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # sonst schließt der Server nach jeder Antwort
    connections: set = set()
    agents: list = []

    def do_GET(self):
        Handler.connections.add(self.client_address)
        Handler.agents.append(self.headers.get("User-Agent"))
        if self.path.startswith("/slow") and not getattr(self.server, "slow_done", False):
            self.server.slow_done = True
            time.sleep(1.0)
        if self.path.startswith("/missing"):
            body, status = b"nope", 404
        elif self.path.startswith("/fail"):
            body, status = b"err", 503
        else:
            body, status = f"ok {self.path}".encode(), 200
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    Handler.connections, Handler.agents = set(), []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def test_reuses_one_connection_and_sends_user_agent(server):
    client = KeepAliveClient(UA, min_interval=0)
    assert [client.get(f"{server}/a{i}") for i in range(3)] == ["ok /a0", "ok /a1", "ok /a2"]
    assert len(Handler.connections) == 1
    assert Handler.agents == [UA] * 3


def test_404_is_none(server):
    assert KeepAliveClient(UA, min_interval=0).get(f"{server}/missing") is None


def test_server_error_raises_oserror(server):
    with pytest.raises(OSError, match="503"):
        KeepAliveClient(UA, min_interval=0).get(f"{server}/fail")


def test_slow_answer_times_out_fast_and_next_request_reconnects(server):
    client = KeepAliveClient(UA, timeout=0.2, min_interval=0)
    started = time.monotonic()
    with pytest.raises(OSError):
        client.get(f"{server}/slow")
    assert time.monotonic() - started < 0.6
    assert client.get(f"{server}/after") == "ok /after"


def test_retries_once_when_asked(server):
    client = KeepAliveClient(UA, timeout=0.2, min_interval=0, retries=1)
    assert client.get(f"{server}/slow") == "ok /slow"


def test_keeps_minimum_interval(server):
    client = KeepAliveClient(UA, min_interval=0.1)
    started = time.monotonic()
    for i in range(3):
        client.get(f"{server}/r{i}")
    assert time.monotonic() - started >= 0.2


def test_requires_contact_address():
    with pytest.raises(ValueError):
        KeepAliveClient("ohne Adresse")
