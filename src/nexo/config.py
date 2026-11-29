"""Application settings loaded from environment variables (and `.env`).

Settings are validated at startup so that unsafe configurations fail fast with a
message in Spanish: non-loopback listening address, remote LLM without explicit
opt-in, weak secret key.
"""

from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

EXAMPLE_SECRET = "cambia-esto"  # noqa: S105 - placeholder value from .env.example


class ConfigError(ValueError):
    """Invalid configuration. The message is shown to the user as is."""


def is_loopback_host(host: str) -> bool:
    """True for `localhost` or a literal loopback IP. Other hostnames are rejected."""
    host = host.strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _as_bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "si", "sí"}


@dataclass(frozen=True)
class Settings:
    secret_key: str
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 5000
    max_upload_mb: int = 50
    max_import_mb: int = 2048  # workspace archives (.nexo) imported from the web
    llm_base_url: str = "http://localhost:1234/v1"
    llm_chat_model: str = ""
    llm_embedding_model: str = ""
    llm_timeout_s: float = 120.0
    allow_remote_llm: bool = False
    # Let LM Studio load a model on demand (JIT) when NEXO needs it; unloaded after
    # llm_ttl_s idle seconds. Off by default (ADR 0007): NEXO reports the model is not
    # loaded instead of loading it.
    llm_autoload: bool = False
    llm_ttl_s: int = 600
    # Document parsing isolation with bubblewrap (ADR 0015): "auto" isolates when bwrap is
    # available, "required" refuses to parse without it, "off" parses in-process.
    parser_sandbox: str = "auto"
    parser_timeout_s: int = 120
    parser_memory_mb: int = 1024
    # OCR of PDF pages without text (criterion 7.2): "auto" uses Tesseract if its language
    # data is installed, "off" never.
    ocr: str = "auto"
    ocr_language: str = "spa"
    ocr_max_pages: int = 50
    testing: bool = False
    # Where the unlocked data key lives (memory filesystem). None: /run/user/<uid>/nexo or
    # /dev/shm/nexo-<uid>. Tests point it to a temporary folder.
    runtime_dir: Path | None = None
    extra_allowed_hosts: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not is_loopback_host(self.host):
            raise ConfigError(
                f"NEXO_HOST={self.host} no está permitido: NEXO solo escucha en loopback "
                "(127.0.0.1)."
            )
        if not 1 <= self.port <= 65535:
            raise ConfigError("NEXO_PORT debe estar entre 1 y 65535.")
        if not self.testing and (self.secret_key == EXAMPLE_SECRET or len(self.secret_key) < 32):
            raise ConfigError(
                "NEXO_SECRET_KEY no es válida. Genera una con: "
                'python -c "import secrets; print(secrets.token_hex(32))"'
            )
        if self.parser_sandbox not in {"auto", "required", "off"}:
            raise ConfigError("NEXO_PARSER_SANDBOX debe ser auto, required u off.")
        if self.ocr not in {"auto", "off"}:
            raise ConfigError("NEXO_OCR debe ser auto u off.")
        if not re.fullmatch(r"[a-z_]{3,8}(\+[a-z_]{3,8})*", self.ocr_language):
            raise ConfigError("NEXO_OCR_LANGUAGE no es válido (p. ej. spa o spa+eng).")
        if self.parser_timeout_s <= 0 or self.parser_memory_mb < 128:
            raise ConfigError(
                "NEXO_PARSER_TIMEOUT_S debe ser mayor que cero y NEXO_PARSER_MEMORY_MB, "
                "al menos 128."
            )
        if self.max_upload_mb <= 0:
            raise ConfigError("NEXO_MAX_UPLOAD_MB debe ser mayor que cero.")
        parsed = urlparse(self.llm_base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ConfigError("NEXO_LLM_BASE_URL no es una URL http(s) válida.")
        if not self.allow_remote_llm and not is_loopback_host(parsed.hostname):
            raise ConfigError(
                f"NEXO_LLM_BASE_URL apunta a {parsed.hostname}, que no es loopback. "
                "NEXO no envía datos fuera del equipo salvo con NEXO_ALLOW_REMOTE_LLM=true."
            )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def allowed_hosts(self) -> frozenset[str]:
        base = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        return frozenset(base | set(self.extra_allowed_hosts))

    @property
    def global_db_path(self) -> Path:
        return self.data_dir / "nexo.db"

    @property
    def workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def heartbeat_path(self) -> Path:
        return self.data_dir / "worker.heartbeat"


def load_settings(env_file: str | os.PathLike[str] | None = ".env") -> Settings:
    """Build settings from the process environment, reading `.env` if present.

    Existing environment variables take precedence over `.env`.
    """
    if env_file and Path(env_file).is_file():
        load_dotenv(env_file, override=False)
    env = os.environ
    try:
        port = int(env.get("NEXO_PORT", "5000"))
        max_upload_mb = int(env.get("NEXO_MAX_UPLOAD_MB", "50"))
        timeout = float(env.get("NEXO_LLM_TIMEOUT_S", "120"))
        parser_timeout = int(env.get("NEXO_PARSER_TIMEOUT_S", "120"))
        parser_memory = int(env.get("NEXO_PARSER_MEMORY_MB", "1024"))
        ocr_max_pages = int(env.get("NEXO_OCR_MAX_PAGES", "50"))
        max_import_mb = int(env.get("NEXO_MAX_IMPORT_MB", "2048"))
    except ValueError as exc:
        raise ConfigError(
            "NEXO_PORT, NEXO_MAX_UPLOAD_MB, NEXO_LLM_TIMEOUT_S y NEXO_PARSER_* deben ser números."
        ) from exc
    data_dir = Path(env.get("NEXO_DATA_DIR", "~/.local/share/nexo")).expanduser().resolve()
    return Settings(
        secret_key=env.get("NEXO_SECRET_KEY", ""),
        data_dir=data_dir,
        host=env.get("NEXO_HOST", "127.0.0.1"),
        port=port,
        max_upload_mb=max_upload_mb,
        max_import_mb=max_import_mb,
        llm_base_url=env.get("NEXO_LLM_BASE_URL", "http://localhost:1234/v1"),
        llm_chat_model=env.get("NEXO_LLM_CHAT_MODEL", ""),
        llm_embedding_model=env.get("NEXO_LLM_EMBEDDING_MODEL", ""),
        llm_timeout_s=timeout,
        allow_remote_llm=_as_bool(env.get("NEXO_ALLOW_REMOTE_LLM")),
        llm_autoload=_as_bool(env.get("NEXO_LLM_AUTOLOAD")),
        llm_ttl_s=int(env.get("NEXO_LLM_TTL_S", "600") or 600),
        parser_sandbox=env.get("NEXO_PARSER_SANDBOX", "auto").strip().lower(),
        parser_timeout_s=parser_timeout,
        parser_memory_mb=parser_memory,
        ocr=env.get("NEXO_OCR", "auto").strip().lower(),
        ocr_language=env.get("NEXO_OCR_LANGUAGE", "spa").strip(),
        ocr_max_pages=ocr_max_pages,
    )


def ensure_data_dirs(settings: Settings) -> None:
    """Create the data directory tree with owner-only permissions."""
    for path in (settings.data_dir, settings.workspaces_dir, settings.tmp_dir):
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o700)
