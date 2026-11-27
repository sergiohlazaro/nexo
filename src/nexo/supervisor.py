"""`nexo serve`: one command, two processes (ADR 0006).

The web server (Waitress) runs in this process; the worker runs as a child process
that is restarted with increasing delays if it dies, and stopped on exit.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time

from waitress import serve

from nexo.config import Settings

log = logging.getLogger("nexo.supervisor")
MAX_BACKOFF_S = 60


class WorkerSupervisor:
    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="worker-supervisor", daemon=True)

    def _spawn(self) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            [sys.executable, "-m", "nexo", "worker"],
            env=os.environ.copy(),
            # Own process group: Ctrl+C reaches only the supervisor, which then stops
            # the worker in order (avoids a restart race on shutdown).
            start_new_session=True,
        )

    def _loop(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            started = time.monotonic()
            self._proc = self._spawn()
            log.info("worker started pid=%s", self._proc.pid)
            code = self._proc.wait()
            if self._stop.is_set():
                break
            if time.monotonic() - started > 60:
                backoff = 1.0
            log.warning("worker exited code=%s; restarting in %.0fs", code, backoff)
            self._stop.wait(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_S)

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        self._thread.join(timeout=2)


def run_web(app, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    log.info("NEXO disponible en http://%s:%s", settings.host, settings.port)
    serve(app, host=settings.host, port=settings.port, threads=8, ident="NEXO")


def run_serve(app, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    supervisor = WorkerSupervisor()

    def _terminate(_signum, _frame):  # type: ignore[no-untyped-def]
        raise KeyboardInterrupt

    # Explicit handlers: SIGINT may be inherited as ignored (e.g. when launched in the
    # background from a non-interactive shell), and SIGTERM must also stop cleanly.
    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)
    supervisor.start()
    try:
        run_web(app, settings)
    except KeyboardInterrupt:
        pass
    finally:
        log.info("stopping worker")
        supervisor.stop()
