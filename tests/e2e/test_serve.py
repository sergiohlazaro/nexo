"""End-to-end: `nexo serve` starts web + worker, listens only on loopback and stops both."""

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request

import psutil_free_children as children  # local helper module in this folder


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_http(url: str, timeout: float = 20) -> int:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:  # noqa: S310 - loopback
                return resp.status
        except OSError:
            time.sleep(0.2)
    raise AssertionError(f"{url} no respondió")


def test_serve_starts_web_and_worker_on_loopback(tmp_path):
    port = free_port()
    env = dict(
        os.environ,
        NEXO_SECRET_KEY="e2e-" * 10,
        NEXO_DATA_DIR=str(tmp_path / "data"),
        NEXO_PORT=str(port),
        NEXO_LLM_BASE_URL="http://127.0.0.1:9/v1",
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "nexo", "serve"],
        env=env,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        assert wait_http(f"http://127.0.0.1:{port}/login") == 200
        listening = children.listening_addresses(proc.pid, port)
        assert listening == {"127.0.0.1"}, listening
        deadline = time.time() + 10
        while time.time() < deadline and not children.child_commands(proc.pid):
            time.sleep(0.2)
        assert any("worker" in cmd for cmd in children.child_commands(proc.pid))
        heartbeat = tmp_path / "data" / "worker.heartbeat"
        deadline = time.time() + 10
        while time.time() < deadline and not heartbeat.exists():
            time.sleep(0.2)
        assert heartbeat.exists()
    finally:
        worker_pids = children.child_pids(proc.pid)
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise
    for pid in worker_pids:
        assert not children.alive(pid), f"el worker {pid} sigue vivo"
