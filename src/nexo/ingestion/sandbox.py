"""Isolated document parsing with bubblewrap (ADR 0015).

Each extraction runs in a child process inside a bubblewrap sandbox:
- no network (all namespaces unshared), no access to NEXO_DATA_DIR or the home folder;
- read-only view of the system, the virtual environment, NEXO's source and the single
  document being parsed; private /tmp;
- memory (RLIMIT_AS), CPU and wall-clock limits.
A malicious or malformed file can at most crash or exhaust its own child; the worker
records an error and continues.
"""

from __future__ import annotations

import json
import logging
import resource
import shutil
import subprocess
import sys
from pathlib import Path

import nexo
from nexo.config import Settings
from nexo.ingestion.extractors import ExtractedDocument, ExtractionError, Unit, extract
from nexo.ingestion.ocr import options_for

log = logging.getLogger("nexo.sandbox")
MAX_OUTPUT = 64 * 1024 * 1024
INPUT = "/entrada/documento"
PRIVATE_TMP = "/tmp"  # noqa: S108 - a fresh tmpfs inside the sandbox, not the host /tmp
_warned = False


def _limits(memory_mb: int, cpu_s: int):  # type: ignore[no-untyped-def]
    def apply() -> None:  # runs in the child before exec
        memory = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply


def _bwrap_argv(bwrap: str, document: Path | None) -> list[str]:
    venv = Path(sys.prefix).resolve()
    source = Path(nexo.__file__).resolve().parents[1]  # .../src
    argv = [
        bwrap,
        "--unshare-all",  # network, IPC, PID, UTS, cgroup and user namespaces
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "OPENBLAS_NUM_THREADS",
        "1",  # one thread: predictable memory use
        "--setenv",
        "OMP_NUM_THREADS",
        "1",
        "--ro-bind",
        "/usr",
        "/usr",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        PRIVATE_TMP,
        "--chdir",
        PRIVATE_TMP,
    ]
    for optional in ("/lib", "/lib64", "/lib32", "/etc/alternatives", "/etc/ld.so.cache"):
        if Path(optional).exists():
            argv += ["--ro-bind", optional, optional]
    argv += ["--ro-bind", str(venv), str(venv), "--ro-bind", str(source), str(source)]
    if document is not None:
        argv += ["--ro-bind", str(document), INPUT]
    return argv


def _run(settings: Settings, document: Path | None, args: list[str]) -> dict:
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        raise ExtractionError(
            "No se puede analizar el documento con aislamiento: bubblewrap no está instalado."
        )
    python = str(Path(sys.prefix).resolve() / "bin" / "python")
    argv = [
        *_bwrap_argv(bwrap, document),
        python,
        "-I",
        "-m",
        "nexo.ingestion.sandbox_child",
        *args,
    ]
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            argv,
            capture_output=True,
            timeout=settings.parser_timeout_s,
            preexec_fn=_limits(settings.parser_memory_mb, settings.parser_timeout_s),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractionError(
            "El análisis del documento superó el tiempo máximo permitido."
        ) from exc
    if len(result.stdout) > MAX_OUTPUT:
        raise ExtractionError("El documento produce demasiado texto para analizarlo.")
    try:
        payload = json.loads(result.stdout.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if result.returncode != 0 or "error" in payload:
        if payload.get("error"):
            raise ExtractionError(payload["error"])
        stderr = result.stderr.decode("utf-8", errors="replace")
        if (
            "MemoryError" in stderr
            or "Memory allocation" in stderr
            or result.returncode
            in (
                -9,
                137,
            )
        ):
            raise ExtractionError("El análisis del documento superó el límite de memoria.")
        log.warning("sandbox child failed code=%s", result.returncode)
        raise ExtractionError("No se ha podido analizar el documento de forma aislada.")
    return payload


def run_extraction(kind: str, path: Path, settings: Settings) -> ExtractedDocument:
    """Extract text according to NEXO_PARSER_SANDBOX: off, auto (sandbox if available)
    or required (refuse without sandbox)."""
    global _warned
    ocr = options_for(settings.ocr, settings.ocr_language, settings.ocr_max_pages)
    mode = settings.parser_sandbox
    if mode == "off" or (mode == "auto" and shutil.which("bwrap") is None):
        if mode == "auto" and not _warned:
            log.warning("bubblewrap not found: parsing documents without isolation")
            _warned = True
        return extract(kind, path, ocr)
    args = ["extract", kind]
    if ocr is not None and kind == "pdf":
        args += [ocr.language, ocr.tessdata, str(ocr.max_pages)]
    payload = _run(settings, path, args)
    return ExtractedDocument(
        units=[Unit(u["page"], u["section_path"], u["text"]) for u in payload.get("units", [])],
        page_count=payload.get("page_count"),
        warnings=list(payload.get("warnings", [])),
    )


def run_probe(settings: Settings, args: list[str]) -> dict:
    """Run a diagnostic inside the sandbox (used by `nexo sandbox-check` and tests)."""
    return _run(settings, None, ["probe", *args])


def check(settings: Settings, probe_port: int = 9) -> dict:
    """Verify the isolation on this machine."""
    if shutil.which("bwrap") is None:
        return {"isolated": False, "reason": "bubblewrap no está instalado"}
    report = run_probe(
        settings,
        ["check", str(probe_port), str(settings.data_dir), str(Path(nexo.__file__).resolve())],
    )
    report["isolated"] = (
        report.get("network") == "bloqueada"
        and report.get("write") == "bloqueada"
        and report.get("data_dir") == "invisible"
    )
    return report
