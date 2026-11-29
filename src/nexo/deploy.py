"""systemd user units for running NEXO as a service (criterion 7.8).

`nexo service install` writes the units; it only enables them with `--enable`. Units run
as the user (no root), with a private umask and no privilege escalation; the parser
isolation (bubblewrap) keeps working because it uses unprivileged user namespaces.
"""

from __future__ import annotations

import shlex
from pathlib import Path

SERVICE = "nexo.service"
BACKUP_SERVICE = "nexo-backup.service"
BACKUP_TIMER = "nexo-backup.timer"
_HARDENING = """NoNewPrivileges=yes
UMask=0077
LockPersonality=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
"""


def _env_line(env_file: Path | None) -> str:
    # "-" makes a missing file non-fatal; the values never appear in the unit itself.
    return f"EnvironmentFile=-{env_file}\n" if env_file else ""


def render_units(
    executable: Path, workdir: Path, env_file: Path | None, backup_keep: int = 7
) -> dict[str, str]:
    exe = shlex.quote(str(executable))
    serve = f"""[Unit]
Description=NEXO, asistente local de conocimiento (web + worker en 127.0.0.1)
After=default.target

[Service]
Type=simple
WorkingDirectory={workdir}
{_env_line(env_file)}ExecStart={exe} serve
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
{_HARDENING}
[Install]
WantedBy=default.target
"""
    backup = f"""[Unit]
Description=Copia de seguridad diaria de NEXO

[Service]
Type=oneshot
WorkingDirectory={workdir}
{_env_line(env_file)}ExecStart={exe} backup create --keep {int(backup_keep)}
Nice=10
IOSchedulingClass=idle
{_HARDENING}"""
    timer = """[Unit]
Description=Copia de seguridad diaria de NEXO

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=15min

[Install]
WantedBy=timers.target
"""
    return {SERVICE: serve, BACKUP_SERVICE: backup, BACKUP_TIMER: timer}


def default_unit_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def write_units(units: dict[str, str], unit_dir: Path) -> list[Path]:
    unit_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, content in units.items():
        path = unit_dir / name
        path.write_text(content)
        path.chmod(0o644)
        written.append(path)
    return written
