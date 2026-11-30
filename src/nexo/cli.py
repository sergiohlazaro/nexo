"""Command line: `nexo serve | web | worker | db | user | backup | workspace | sandbox-check`."""

from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading
from pathlib import Path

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


class _NexoGroup(click.Group):
    def invoke(self, ctx: click.Context):  # type: ignore[no-untyped-def]
        from nexo.crypto.keyring import LockedError

        try:
            return super().invoke(ctx)
        except LockedError as exc:
            raise click.ClickException(
                "Los datos están cifrados y bloqueados: ejecuta `nexo unlock` o inicia sesión."
            ) from exc


@click.group(cls=_NexoGroup, help="NEXO: asistente local de conocimiento.")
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
    from nexo.crypto import keyring
    from nexo.services.workspaces import upgrade_all
    from nexo.storage.stores import GlobalStore, WorkspaceStore

    _logging()
    settings = _settings()
    if keyring.is_locked(settings):
        raise click.ClickException("Los datos están cifrados y bloqueados: ejecuta `nexo unlock`.")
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
    from nexo.services.workspaces import create_default

    settings = _settings()
    ctx = open_stores(settings)
    try:
        with ctx.global_store.session() as session:
            new = create_user(session, username, password, allow_weak_password=allow_weak_password)
            create_default(session, ctx.workspace_store, new.id)
            session.commit()
    except UserError as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        ctx.close()
    click.echo(f"Usuario «{username}» creado.")
    from nexo.crypto import keyring

    if keyring.enabled(settings):
        master = keyring.master_key(settings)
        if master is None:
            click.echo(
                "Los datos están cifrados y bloqueados: este usuario no podrá abrirlos hasta "
                "que alguien con acceso ejecute `nexo encryption add-user`."
            )
        else:
            keyring.add_user(settings, master, username, password)
            click.echo("Tiene acceso a los datos cifrados.")


@main.group(help="Copias de seguridad completas del directorio de datos.")
def backup() -> None:
    pass


@backup.command("create", help="Crea una copia cifrada (se puede hacer con NEXO en marcha).")
@click.option("--keep", default=7, show_default=True, help="Copias que se conservan.")
def backup_create(keep: int) -> None:
    from nexo.services import backup as svc

    settings = _settings()
    try:
        path = svc.create(settings, keep=keep)
    except svc.BackupError as exc:
        raise click.ClickException(str(exc)) from exc
    report = svc.verify(path, settings)
    click.echo(f"Copia creada: {path}")
    click.echo(
        f"Espacios: {report.workspaces} · originales: {report.files} · "
        f"verificada: {'sí' if report.ok else 'NO'}"
    )
    click.echo("Va cifrada: se abre con la contraseña de un usuario o la clave de recuperación.")


@backup.command("list", help="Lista las copias existentes.")
def backup_list() -> None:
    from nexo.services import backup as svc

    paths = svc.list_backups(_settings())
    if not paths:
        click.echo("No hay copias.")
    for path in paths:
        click.echo(f"{path.name}  {path.stat().st_size / 1024 / 1024:.1f} MB")


def _backup_secret(recovery: bool) -> tuple[str | None, str]:
    if recovery:
        return None, click.prompt("Clave de recuperación", hide_input=True)
    username = click.prompt("Usuario")
    return username, click.prompt("Contraseña", hide_input=True)


@backup.command("verify", help="Comprueba la integridad de una copia.")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--recovery", is_flag=True, help="Abrirla con la clave de recuperación.")
def backup_verify(path: Path, recovery: bool) -> None:
    from nexo.crypto import keyring
    from nexo.services import backup as svc

    settings = _settings()
    username, secret = (None, None)
    if recovery or keyring.master_key(settings) is None:
        username, secret = _backup_secret(recovery)
    report = svc.verify(path, settings, username, secret)
    if not report.ok:
        for error in report.errors[:10]:
            click.echo(f"  ✗ {error}", err=True)
        raise click.ClickException("La copia no supera la verificación.")
    click.echo(
        f"Copia correcta ({report.created_at}): {report.workspaces} espacios, "
        f"{report.files} originales."
    )


@backup.command("restore", help="Restaura una copia en un directorio de datos vacío.")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--data-dir",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Directorio de destino (vacío o inexistente).",
)
@click.option("--recovery", is_flag=True, help="Abrirla con la clave de recuperación.")
def backup_restore(path: Path, data_dir: Path, recovery: bool) -> None:
    from dataclasses import replace

    from nexo.services import backup as svc

    settings = replace(_settings(), data_dir=data_dir.expanduser().resolve())
    username, secret = _backup_secret(recovery)
    try:
        svc.restore(path, settings, username, secret)
    except svc.BackupError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Copia restaurada en {settings.data_dir}.")
    click.echo(
        "Para usarla: NEXO_DATA_DIR=<ese directorio>, `uv run nexo db upgrade` e inicia sesión."
    )


@main.group(help="Espacios de trabajo.")
def workspace() -> None:
    pass


@workspace.command("list", help="Lista los espacios.")
def workspace_list() -> None:
    from sqlalchemy import select

    from nexo import open_stores
    from nexo.storage.global_models import Workspace

    ctx = open_stores(_settings())
    try:
        with ctx.global_store.session() as s:
            for ws in s.scalars(select(Workspace).where(Workspace.status != "deleted")):
                click.echo(f"{ws.uuid}  {ws.name}  ({ws.status})")
    finally:
        ctx.close()


@workspace.command("export", help="Exporta un espacio a un archivo .nexo cifrado.")
@click.argument("ws_uuid")
@click.option("-o", "--output", required=True, type=click.Path(dir_okay=False, path_type=Path))
@click.password_option(
    "--passphrase", prompt="Frase de cifrado del archivo", confirmation_prompt="Repítela"
)
def workspace_export(ws_uuid: str, output: Path, passphrase: str) -> None:
    from nexo import open_stores
    from nexo.services import transfer
    from nexo.storage.stores import WorkspaceNotFoundError

    ctx = open_stores(_settings())
    try:
        with ctx.global_store.session() as s:
            transfer.export_workspace(s, ctx.workspace_store, ws_uuid, output, passphrase)
    except transfer.TransferError as exc:
        raise click.ClickException(str(exc)) from exc
    except WorkspaceNotFoundError as exc:
        raise click.ClickException("El espacio no existe.") from exc
    finally:
        ctx.close()
    click.echo(f"Espacio exportado: {output}")


@workspace.command("import", help="Importa un archivo .nexo como espacio nuevo.")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--user", "username", required=True, help="Usuario propietario del espacio.")
@click.option("--name", default=None, help="Nombre del espacio (por defecto, el original).")
def workspace_import(path: Path, username: str, name: str | None) -> None:
    from nexo.services.transfer import is_encrypted_archive

    passphrase = (
        click.prompt("Frase de cifrado del archivo", hide_input=True)
        if is_encrypted_archive(path)
        else None
    )
    from sqlalchemy import select

    from nexo import open_stores
    from nexo.services import transfer
    from nexo.storage.global_models import User

    ctx = open_stores(_settings())
    try:
        with ctx.global_store.session() as s:
            user_id = s.scalar(select(User.id).where(User.username == username))
            if user_id is None:
                raise click.ClickException(f"No existe el usuario «{username}».")
            ws = transfer.import_workspace(s, ctx.workspace_store, path, user_id, name, passphrase)
            s.commit()
            click.echo(f"Espacio importado: «{ws.name}» ({ws.uuid}).")
    except transfer.TransferError as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        ctx.close()


@main.command("sync", help="Sincroniza ahora las carpetas de todos los espacios (o de uno).")
@click.option("--workspace", "ws_uuid", default=None, help="UUID de un espacio concreto.")
def sync_command(ws_uuid: str | None) -> None:
    from sqlalchemy import select

    from nexo import open_stores
    from nexo.connectors.sync import sync_source
    from nexo.storage.global_models import Workspace
    from nexo.storage.workspace_models import ConnectorSource

    settings = _settings()
    ctx = open_stores(settings)
    try:
        with ctx.global_store.session() as s:
            query = select(Workspace).where(Workspace.status == "active")
            if ws_uuid:
                query = query.where(Workspace.uuid == ws_uuid)
            spaces = [(w.uuid, w.name) for w in s.scalars(query)]
        for uuid_, name in spaces:
            handle = ctx.workspace_store.open(uuid_)
            with handle.session() as s:
                sources = [(c.id, c.location) for c in s.scalars(select(ConnectorSource))]
            for source_id, location in sources:
                r = sync_source(handle, settings, source_id)
                status = (
                    f"error: {r.error}"
                    if r.error
                    else (
                        f"{r.imported} nuevos, {r.new_versions} versiones, "
                        f"{r.unchanged} sin cambios, {len(r.rejected)} rechazados"
                    )
                )
                click.echo(f"{name} · {location}: {status}")
        click.echo("Los documentos nuevos los procesa el worker (`nexo serve`).")
    finally:
        ctx.close()


@main.group(help="Servicio systemd de usuario (arranque automático y copia diaria).")
def service() -> None:
    pass


@service.command("install", help="Escribe las unidades systemd de usuario.")
@click.option(
    "--unit-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Directorio de unidades (por defecto ~/.config/systemd/user).",
)
@click.option("--enable", is_flag=True, help="Además, activa y arranca el servicio y la copia.")
def service_install(unit_dir: Path | None, enable: bool) -> None:
    from nexo import deploy

    workdir = Path.cwd()
    executable = Path(sys.prefix) / "bin" / "nexo"
    env_file = workdir / ".env"
    units = deploy.render_units(executable, workdir, env_file if env_file.is_file() else None)
    for path in deploy.write_units(units, unit_dir or deploy.default_unit_dir()):
        click.echo(f"Escrito: {path}")
    commands = [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", deploy.SERVICE],
        ["systemctl", "--user", "enable", "--now", deploy.BACKUP_TIMER],
    ]
    if enable:
        for command in commands:
            subprocess.run(command, check=True)  # noqa: S603 - fixed argv
        click.echo("Servicio activo: http://127.0.0.1:5000")
    else:
        click.echo("Para activarlo:")
        for command in commands:
            click.echo("  " + " ".join(command))


@service.command("status", help="Estado del servicio y de la copia diaria.")
def service_status() -> None:
    from nexo import deploy

    for unit in (deploy.SERVICE, deploy.BACKUP_TIMER):
        result = subprocess.run(  # noqa: S603 - fixed argv
            ["systemctl", "--user", "is-active", unit],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )
        click.echo(f"{unit}: {result.stdout.strip() or 'desconocido'}")


def _global_session(settings):  # type: ignore[no-untyped-def]
    from nexo.storage.stores import GlobalStore

    return GlobalStore(settings)


@main.group(help="Cifrado de los datos en reposo (SQLCipher y originales cifrados).")
def encryption() -> None:
    pass


@encryption.command("enable", help="Cifra los datos existentes (con NEXO detenido).")
@click.option("--username", prompt="Usuario")
@click.password_option(prompt="Contraseña", confirmation_prompt=False)
def encryption_enable(username: str, password: str) -> None:
    from nexo.services import encryption as svc

    settings = _settings()
    store = _global_session(settings)
    try:
        with store.session() as s:
            report = svc.enable(s, settings, username, password)
    except svc.EncryptionError as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        store.dispose()
    if not report.recovery_key:
        click.echo("Base global cifrada. Tu clave de recuperación sigue siendo la misma.")
        return
    click.echo(f"Cifrado activado: {report.workspaces} espacios, {report.files} originales.")
    click.echo("")
    click.echo("CLAVE DE RECUPERACIÓN (apúntala en papel y guárdala fuera del equipo;")
    click.echo("es la única forma de recuperar los datos si olvidas la contraseña):")
    click.echo("")
    click.echo(f"    {report.recovery_key}")
    click.echo("")
    if len(password) < 12:
        click.echo(
            "AVISO: tu contraseña tiene menos de 12 caracteres. El cifrado es tan fuerte "
            "como ella; cámbiala por una frase larga.",
            err=True,
        )
    if report.plain_leftovers:
        click.echo("Quedan copias SIN cifrar de versiones anteriores:")
        for path in report.plain_leftovers:
            click.echo(f"  {path}")
        if click.confirm("¿Borrarlas ahora?", default=True):
            for path in report.plain_leftovers:
                path.unlink(missing_ok=True)
            click.echo("Borradas (el borrado no es forense).")


@encryption.command("status", help="Muestra si el cifrado está activo y desbloqueado.")
def encryption_status() -> None:
    from nexo.crypto import keyring

    settings = _settings()
    if not keyring.enabled(settings):
        click.echo("Cifrado: desactivado (activa con `nexo encryption enable`).")
        return
    data = keyring.load(settings)
    users = sorted(k[5:] for k in data["wraps"] if k.startswith("user:"))
    click.echo(f"Cifrado: activado desde {data['created_at']}")
    click.echo(f"Estado: {'bloqueado' if keyring.is_locked(settings) else 'desbloqueado'}")
    click.echo(f"Usuarios con acceso: {', '.join(users)}")


@encryption.command("add-user", help="Da acceso a los datos cifrados a otro usuario.")
@click.option("--username", prompt="Usuario")
@click.password_option(prompt="Contraseña de ese usuario", confirmation_prompt=False)
def encryption_add_user(username: str, password: str) -> None:
    from nexo.services import encryption as svc

    settings = _settings()
    store = _global_session(settings)
    try:
        with store.session() as s:
            svc.add_user(s, settings, username, password)
    except svc.EncryptionError as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        store.dispose()
    click.echo(f"«{username}» ya puede desbloquear los datos.")


@encryption.command(
    "recover", help="Contraseña olvidada: fija una nueva con la clave de recuperación."
)
@click.option("--username", prompt="Usuario")
@click.option("--recovery-key", prompt="Clave de recuperación", hide_input=True)
@click.password_option(prompt="Nueva contraseña", confirmation_prompt="Repite la contraseña")
def encryption_recover(username: str, recovery_key: str, password: str) -> None:
    from nexo.services import encryption as svc

    settings = _settings()
    store = _global_session(settings)
    try:
        with store.session() as s:
            svc.recover(s, settings, recovery_key, username, password)
    except svc.EncryptionError as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        store.dispose()
    click.echo("Contraseña cambiada y acceso a los datos restablecido.")


@main.command("unlock", help="Desbloquea los datos cifrados (p. ej. para la copia diaria).")
@click.option("--username", prompt="Usuario")
@click.password_option(prompt="Contraseña", confirmation_prompt=False)
def unlock_command(username: str, password: str) -> None:
    from nexo.crypto import keyring

    settings = _settings()
    if not keyring.enabled(settings):
        raise click.ClickException("El cifrado no está activado.")
    if not keyring.unlock(settings, username, password):
        raise click.ClickException("Usuario o contraseña incorrectos, o sin acceso a los datos.")
    click.echo("Datos desbloqueados hasta que cierres sesión, ejecutes `nexo lock` o reinicies.")


@main.command("lock", help="Bloquea los datos cifrados ahora.")
def lock_command() -> None:
    from nexo.crypto import keyring

    keyring.lock(_settings())
    click.echo("Datos bloqueados. NEXO pedirá la contraseña para volver a abrirlos.")
