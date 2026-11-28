"""Command line: `nexo serve | web | worker | db upgrade | user create | sandbox-check`."""

from __future__ import annotations

import logging
import signal
import sys
import threading

import click

from nexo.config import ConfigError, load_settings


def _settings():  # type: ignore[no-untyped-def]
    try:
        return load_settings()
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc


def _logging() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )


@click.group(help="NEXO: asistente local de conocimiento.")
def main() -> None:
    pass


@main.command(help="Arranca la web y el worker con un solo comando (uso normal).")
def serve() -> None:
    from nexo import create_app
    from nexo.supervisor import run_serve

    settings = _settings()
    try:
        app = create_app(settings)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    run_serve(app, settings)


@main.command(help="Arranca solo el servidor web (depuración).")
def web() -> None:
    from nexo import create_app
    from nexo.supervisor import run_web

    settings = _settings()
    try:
        app = create_app(settings)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    run_web(app, settings)


@main.command(help="Arranca solo el procesador de trabajos (depuración).")
def worker() -> None:
    from nexo import open_stores
    from nexo.jobs.worker import Worker

    _logging()
    settings = _settings()
    try:
        ctx = open_stores(settings, migrate_global=False)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    stop = threading.Event()

    def _stop(_signum, _frame):  # type: ignore[no-untyped-def]
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        Worker(
            settings, ctx.global_store, ctx.workspace_store, embedder=ctx.embedder, llm=ctx.llm
        ).run_forever(stop)
    finally:
        ctx.close()


@main.command("sandbox-check", help="Comprueba el aislamiento del análisis de documentos.")
def sandbox_check() -> None:
    from nexo.ingestion import sandbox
    from nexo.ingestion.extractors import ExtractionError

    settings = _settings()
    try:
        report = sandbox.check(settings)
    except ExtractionError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Modo: {settings.parser_sandbox}")
    if not report["isolated"] and "reason" in report:
        click.echo(f"Sin aislamiento: {report['reason']}.")
    else:
        click.echo(f"Red: {report['network']}")
        click.echo(f"Escritura en el código: {report['write']}")
        click.echo(f"Directorio de datos: {report['data_dir']}")
        click.echo(f"Límites: {settings.parser_memory_mb} MB, {settings.parser_timeout_s} s")
    if not report["isolated"]:
        raise SystemExit(1)
    click.echo("Aislamiento correcto.")


@main.group(help="Base de datos.")
def db() -> None:
    pass


@db.command("upgrade", help="Crea o migra la base global y todos los espacios.")
def db_upgrade() -> None:
    from nexo.config import ensure_data_dirs
    from nexo.services.workspaces import upgrade_all
    from nexo.storage.stores import GlobalStore, WorkspaceStore

    _logging()
    settings = _settings()
    ensure_data_dirs(settings)
    global_store = GlobalStore(settings)
    global_store.upgrade()
    click.echo("Base global: al día.")
    store = WorkspaceStore(settings)
    with global_store.session() as session:
        report = upgrade_all(session, store)
    store.dispose_all()
    global_store.dispose()
    click.echo(
        f"Espacios migrados: {len(report.upgraded)} · al día: {len(report.current)} · "
        f"con error: {len(report.failed)}"
    )
    if report.failed:
        for ws in report.failed:
            click.echo(f"  ✗ {ws} (se conserva la copia previa junto a su base)", err=True)
        sys.exit(1)


@main.group(help="Usuarios locales.")
def user() -> None:
    pass


@user.command("create", help="Crea un usuario local (la contraseña se pide sin eco).")
@click.option("--username", prompt="Usuario")
@click.password_option(prompt="Contraseña", confirmation_prompt="Repite la contraseña")
@click.option(
    "--allow-weak-password",
    is_flag=True,
    help="Admite contraseñas de menos de 12 caracteres (queda registrado en la auditoría).",
)
def user_create(username: str, password: str, allow_weak_password: bool) -> None:
    from nexo import open_stores
    from nexo.services.auth import UserError, create_user

    settings = _settings()
    ctx = open_stores(settings)
    try:
        with ctx.global_store.session() as session:
            create_user(session, username, password, allow_weak_password=allow_weak_password)
            session.commit()
    except UserError as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        ctx.close()
    click.echo(f"Usuario «{username}» creado.")
