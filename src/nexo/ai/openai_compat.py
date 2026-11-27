"""Single adapter for OpenAI-compatible local servers (LM Studio, Ollama /v1, llama.cpp).

Safety properties (ADR 0007, SECURITY.md §5):
- the host must resolve only to loopback addresses (checked on every request, after
  DNS) unless NEXO_ALLOW_REMOTE_LLM=true;
- proxy environment variables are ignored (`trust_env=False`);
- the model is never loaded implicitly unless NEXO_LLM_AUTOLOAD=true;
- reasoning output (`reasoning_content`, `<think>` blocks) is discarded, never shown or
  stored;
- one generation at a time (the local GPU cannot do more).
"""

from __future__ import annotations

import ipaddress
import json
import math
import re
import socket
import threading
from typing import Any
from urllib.parse import urlparse

import httpx

from nexo.ai.provider import AIResponseError, AIUnavailableError
from nexo.config import Settings

EMBED_BATCH = 32
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_generation_lock = threading.BoundedSemaphore(1)

QUERY_PREFIXES = {
    # Qwen3-Embedding expects an instruction on queries (documents go as they are).
    "qwen3-embedding": (
        "Instruct: Dada una pregunta, recupera los pasajes que la responden\nQuery: "
    ),
}


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        raise AIResponseError("El modelo de embeddings devolvió un vector nulo.")
    return [x / norm for x in vector]


class OpenAICompatProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.llm_base_url.rstrip("/")
        parsed = urlparse(self.base_url)
        self._host = parsed.hostname or ""
        self._port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self._root = f"{parsed.scheme}://{parsed.netloc}"
        self.chat_model = settings.llm_chat_model
        self.model = settings.llm_embedding_model
        self._client = httpx.Client(
            timeout=httpx.Timeout(settings.llm_timeout_s, connect=2.0),
            trust_env=False,  # never route through a proxy from the environment
            follow_redirects=False,
        )

    # --- infrastructure ----------------------------------------------------------

    @staticmethod
    def query_prefix_for(model: str) -> str:
        lowered = model.lower()
        return next((p for key, p in QUERY_PREFIXES.items() if key in lowered), "")

    def _check_destination(self) -> None:
        if self.settings.allow_remote_llm:
            return
        try:
            infos = socket.getaddrinfo(self._host, self._port, proto=socket.IPPROTO_TCP)
        except OSError as exc:
            raise AIUnavailableError("IA no disponible: no se puede resolver el servidor.") from exc
        for info in infos:
            address = info[4][0]
            if not ipaddress.ip_address(address.split("%")[0]).is_loopback:
                raise AIUnavailableError(
                    "Bloqueado: el servidor de IA resuelve a una dirección fuera del equipo."
                )

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        self._check_destination()
        try:
            resp = self._client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise AIUnavailableError("IA no disponible: el servidor tardó demasiado.") from exc
        except httpx.HTTPError as exc:
            raise AIUnavailableError(
                "IA no disponible: no se puede conectar con el servidor."
            ) from exc
        if resp.status_code >= 400:
            raise AIUnavailableError(f"IA no disponible: el servidor respondió {resp.status_code}.")
        return resp

    def _ensure_loaded(self, model: str) -> None:
        if not model:
            raise AIUnavailableError("No hay modelo configurado en .env.")
        if self.settings.llm_autoload:
            return
        try:
            resp = self._request("GET", f"{self._root}/api/v0/models")
            states = {m.get("id"): m.get("state") for m in resp.json().get("data", [])}
        except (AIUnavailableError, ValueError):
            # Not LM Studio (or no state API): we cannot know, so we just try.
            if not self._reachable():
                raise
            return
        state = states.get(model)
        if state is None:
            raise AIUnavailableError(f"El modelo «{model}» no existe en el servidor de IA.")
        if state != "loaded":
            raise AIUnavailableError(
                f"El modelo «{model}» no está cargado en LM Studio. Cárgalo o activa "
                "NEXO_LLM_AUTOLOAD."
            )

    def _reachable(self) -> bool:
        try:
            self._request("GET", f"{self.base_url}/models")
        except AIUnavailableError:
            return False
        return True

    def _extra(self) -> dict[str, Any]:
        return {"ttl": self.settings.llm_ttl_s} if self.settings.llm_autoload else {}

    # --- embeddings ---------------------------------------------------------------

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        self._ensure_loaded(self.model)
        prefix = self.query_prefix_for(self.model) if query else ""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch = [prefix + t for t in texts[start : start + EMBED_BATCH]]
            resp = self._request(
                "POST",
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": batch, **self._extra()},
            )
            try:
                data = sorted(resp.json()["data"], key=lambda d: d["index"])
                vectors.extend(_normalize([float(x) for x in d["embedding"]]) for d in data)
            except (KeyError, TypeError, ValueError) as exc:
                raise AIResponseError("Respuesta de embeddings no válida.") from exc
        if len(vectors) != len(texts):
            raise AIResponseError("El número de embeddings no coincide con el de textos.")
        return vectors

    # --- chat -----------------------------------------------------------------------

    def chat_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
        max_tokens: int = 800,
    ) -> dict[str, Any]:
        self._ensure_loaded(self.chat_model)
        body = {
            "model": self.chat_model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "reasoning_effort": "none",  # measured: disables Qwen3.5 thinking in LM Studio
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
            **self._extra(),
        }
        if not _generation_lock.acquire(timeout=self.settings.llm_timeout_s):
            raise AIUnavailableError("La IA está ocupada con otra respuesta. Inténtalo de nuevo.")
        try:
            resp = self._request("POST", f"{self.base_url}/chat/completions", json=body)
        finally:
            _generation_lock.release()
        try:
            content = resp.json()["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIResponseError("Respuesta del modelo no válida.") from exc
        content = _THINK.sub("", content).strip()
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIResponseError("El modelo no devolvió JSON válido.") from exc
        if not isinstance(parsed, dict):
            raise AIResponseError("El modelo no devolvió un objeto JSON.")
        return parsed

    def close(self) -> None:
        self._client.close()
