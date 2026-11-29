"""systemd user units (criterion 7.8)."""

from pathlib import Path

from click.testing import CliRunner

from nexo import deploy


def test_units_run_nexo_as_the_user_with_hardening(tmp_path):
    units = deploy.render_units(
        Path("/home/u/nexo/.venv/bin/nexo"), Path("/home/u/nexo"), Path("/home/u/nexo/.env")
    )
    service = units[deploy.SERVICE]
    assert "ExecStart=/home/u/nexo/.venv/bin/nexo serve" in service
    assert "EnvironmentFile=-/home/u/nexo/.env" in service
    for line in ("NoNewPrivileges=yes", "UMask=0077", "Restart=on-failure"):
        assert line in service
    assert "User=" not in service and "root" not in service
    assert "backup create --keep 7" in units[deploy.BACKUP_SERVICE]
    assert "OnCalendar=daily" in units[deploy.BACKUP_TIMER]
    assert "SECRET" not in "".join(units.values())


def test_cli_writes_units_without_enabling_them(tmp_path, monkeypatch):
    from nexo import cli

    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: calls.append(a))
    result = CliRunner().invoke(cli.main, ["service", "install", "--unit-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [deploy.SERVICE, deploy.BACKUP_SERVICE, deploy.BACKUP_TIMER]
    )
    assert calls == []  # nothing enabled without --enable
    assert "systemctl --user enable --now nexo.service" in result.output
