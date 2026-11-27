#!/usr/bin/env python3
"""PreToolUse hook for Bash: blocks commands that would touch real client data
or expose the app beyond localhost.

Exit code 2 blocks the call and returns stderr to Claude as the reason.
Defence in depth only: the permission deny rules and the sandbox are the
primary controls; this catches indirect access (python -c, sqlite3, env vars).
"""

import json
import os
import re
import sys

# Real data directory. Development must use NEXO_DATA_DIR=./var/dev.
REAL_DATA_MARKERS = [
    ".local/share/nexo",
    os.path.expanduser("~/.local/share/nexo"),
]

BLOCKED_PATTERNS = [
    (re.compile(r"\bgit\s+push\b"), "git push está prohibido en este proyecto."),
    (
        re.compile(r"\b0\.0\.0\.0\b"),
        "NEXO solo puede escuchar en 127.0.0.1; no uses 0.0.0.0.",
    ),
    (
        re.compile(r"NEXO_ALLOW_REMOTE_LLM\s*=\s*(1|true|yes)", re.IGNORECASE),
        "No habilites un LLM remoto durante el desarrollo.",
    ),
]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0  # Nothing to inspect; normal permission flow applies.

    command = (payload.get("tool_input") or {}).get("command") or ""

    for marker in REAL_DATA_MARKERS:
        if marker and marker in command:
            print(
                "Bloqueado: el comando referencia el directorio de datos reales de NEXO. "
                "Usa NEXO_DATA_DIR=./var/dev con datos sintéticos.",
                file=sys.stderr,
            )
            return 2

    # Any NEXO_DATA_DIR assignment must point inside the project (./var/...).
    for match in re.finditer(r"NEXO_DATA_DIR\s*=\s*(['\"]?)([^\s'\"]+)\1", command):
        value = match.group(2)
        if not value.startswith(("./var/", "var/")):
            print(
                f"Bloqueado: NEXO_DATA_DIR={value} no está bajo ./var. "
                "En desarrollo solo se usa ./var/dev.",
                file=sys.stderr,
            )
            return 2

    for pattern, reason in BLOCKED_PATTERNS:
        if pattern.search(command):
            print(f"Bloqueado: {reason}", file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
