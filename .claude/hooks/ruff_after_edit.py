#!/usr/bin/env python3
"""PostToolUse hook for Edit/Write: formats and lints the edited Python file.

Lint errors that Ruff cannot fix are returned to Claude (exit code 2) so it
corrects them in the same turn. If Ruff is not installed yet, it does nothing.
"""

import json
import os
import shutil
import subprocess
import sys


def find_ruff(project_dir: str) -> str | None:
    venv_ruff = os.path.join(project_dir, ".venv", "bin", "ruff")
    if os.path.isfile(venv_ruff) and os.access(venv_ruff, os.X_OK):
        return venv_ruff
    return shutil.which("ruff")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    file_path = (payload.get("tool_input") or {}).get("file_path") or ""
    if not file_path.endswith(".py") or not os.path.isfile(file_path):
        return 0

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())
    ruff = find_ruff(project_dir)
    if ruff is None:
        return 0

    subprocess.run([ruff, "format", "--quiet", file_path], check=False)
    result = subprocess.run(
        [ruff, "check", "--fix", "--quiet", file_path],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        output = (result.stdout + result.stderr).strip()
        print(
            f"Ruff ha encontrado problemas en {file_path}:\n{output}", file=sys.stderr
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
