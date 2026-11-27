"""Health check of the local OpenAI-compatible server (no generation in Phase 1)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import httpx

CACHE_S = 15.0
_cache: dict[str, tuple[float, AIStatus]] = {}
_lock = threading.Lock()


@dataclass(frozen=True)
class AIStatus:
    available: bool
    message: str
    models: list[str] = field(default_factory=list)


def check_ai(base_url: str, use_cache: bool = True) -> AIStatus:
    """GET {base_url}/models with short timeouts. Never raises."""
    now = time.monotonic()
    if use_cache:
        with _lock:
            cached = _cache.get(base_url)
        if cached and now - cached[0] < CACHE_S:
            return cached[1]
    try:
        resp = httpx.get(
            base_url.rstrip("/") + "/models",
            timeout=httpx.Timeout(3.0, connect=1.5),
            follow_redirects=False,
            trust_env=False,  # never through an environment proxy
        )
        resp.raise_for_status()
        models = [m["id"] for m in resp.json().get("data", []) if isinstance(m, dict) and "id" in m]
        status = AIStatus(True, "IA disponible", models)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        status = AIStatus(
            False,
            "IA no disponible: NEXO funciona en modo documental (gestión y búsqueda textual).",
        )
    with _lock:
        _cache[base_url] = (now, status)
    return status
