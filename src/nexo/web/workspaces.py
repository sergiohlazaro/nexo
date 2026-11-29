from __future__ import annotations

import os
import re
import secrets
import shutil
import unicodedata

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from nexo.services import access, audit, documents, personal, transfer, workspaces
from nexo.services.workspaces import WorkspaceError
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("workspaces", __name__)


@bp.app_context_processor
def inject_workspaces():  # type: ignore[no-untyped-def]
    user = g.get("user")
    gdb = g.get("gdb")
    if user is None or gdb is None:
        return {"nav_workspaces": [], "current_ws": None}
    active = [w for w in workspaces.list_for_user(gdb, user.id) if w.status == "active"]
    return {"nav_workspaces": active, "current_ws": g.get("workspace")}


@bp.get("/")
def home():  # type: ignore[no-untyped-def]
    candidates = [w for w in workspaces.list_for_user(g.gdb, g.user.id) if w.status == "active"]
    preferred = session.get("active_ws")
    for ws in candidates:
        if ws.uuid == preferred:
            return redirect(url_for("workspaces.dashboard", ws_uuid=ws.uuid))
    if candidates:
        return redirect(url_for("workspaces.dashboard", ws_uuid=candidates[0].uuid))
    return redirect(url_for("workspaces.index"))


@bp.get("/espacios")
def index():  # type: ignore[no-untyped-def]
    all_ws = workspaces.list_for_user(g.gdb, g.user.id)
    return render_template(
        "workspaces/index.html",
        active=[w for w in all_ws if w.status == "active"],
        archived=[w for w in all_ws if w.status == "archived"],
    )


@bp.route("/espacios/nuevo", methods=["GET", "POST"])
def create():  # type: ignore[no-untyped-def]
    form = {"name": "", "description": "", "area": ""}
    error = None
    if request.method == "POST":
        form = {k: request.form.get(k, "") for k in form}
        try:
            ws = workspaces.create(
                g.gdb,
                nexo().workspace_store,
                g.user.id,
                form["name"],
                form["description"],
                form["area"],
            )
            g.gdb.commit()
        except WorkspaceError as exc:
            g.gdb.rollback()
            error = str(exc)
        else:
            session["active_ws"] = ws.uuid
            flash(f"Espacio «{ws.name}» creado.", "success")
            return redirect(url_for("workspaces.dashboard", ws_uuid=ws.uuid))
    status = 400 if error else 200
    return render_template("workspaces/form.html", form=form, error=error, workspace=None), status


@bp.post("/espacios/seleccionar")
def select():  # type: ignore[no-untyped-def]
    ws_uuid = request.form.get("ws", "")
    try:
        ws = access.authorize(g.gdb, g.user.id, ws_uuid, "read")
    except (access.NotVisibleError, access.AccessDeniedError):
        abort(404)
    return redirect(url_for("workspaces.dashboard", ws_uuid=ws.uuid))


@bp.get("/w/<ws_uuid>/")
@workspace_view("read")
def dashboard(workspace, handle, _db):  # type: ignore[no-untyped-def]
    ctx = nexo()
    return render_template(
        "dashboard.html",
        stats=workspaces.stats(handle),
        embedding_model=ctx.embedder.model if ctx.embedder is not None else None,
        favorites=personal.favorites(_db)[:6],
        learning_pending=len(personal.learning_items(_db, status="pending")),
    )


@bp.post("/w/<ws_uuid>/reindexar-semantico")
@workspace_view("write")
def reindex_semantic(workspace, _handle, db):  # type: ignore[no-untyped-def]
    count = documents.reindex_semantic(db)
    audit.record(g.gdb, "ws_reindex", user_id=g.user.id, workspace_id=workspace.id)
    g.gdb.commit()
    flash(f"Reindexación semántica en cola: {count} versiones de documentos.", "info")
    return redirect(url_for("workspaces.dashboard", ws_uuid=workspace.uuid))


@bp.route("/w/<ws_uuid>/editar", methods=["GET", "POST"])
@workspace_view("admin")
def edit(workspace, _handle, _db):  # type: ignore[no-untyped-def]
    form = {
        "name": workspace.name,
        "description": workspace.description,
        "area": workspace.area.name if workspace.area else "",
    }
    error = None
    if request.method == "POST":
        form = {k: request.form.get(k, "") for k in form}
        try:
            workspaces.update(g.gdb, workspace, form["name"], form["description"], form["area"])
            g.gdb.commit()
        except WorkspaceError as exc:
            g.gdb.rollback()
            error = str(exc)
        else:
            flash("Cambios guardados.", "success")
            return redirect(url_for("workspaces.dashboard", ws_uuid=workspace.uuid))
    status = 400 if error else 200
    return render_template(
        "workspaces/form.html", form=form, error=error, workspace=workspace
    ), status


def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60] or "espacio"


@bp.post("/w/<ws_uuid>/exportar-espacio")
@workspace_view("admin")
def export(workspace, _handle, _db):  # type: ignore[no-untyped-def]
    ctx = nexo()
    passphrase = request.form.get("passphrase", "")[:1024]
    if passphrase != request.form.get("passphrase_confirm", "")[:1024]:
        error = "Las dos frases de cifrado no coinciden."
    else:
        ctx.settings.tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = ctx.settings.tmp_dir / f"export-{secrets.token_hex(8)}{transfer.SUFFIX}"
        try:
            transfer.export_workspace(
                g.gdb, ctx.workspace_store, workspace.uuid, path, passphrase, g.user.id
            )
        except transfer.TransferError as exc:
            error = str(exc)
        else:
            # Open, then remove the name at once: the download streams from the open
            # file and nothing is left in tmp even if the connection is cut.
            handle = path.open("rb")
            path.unlink()
            return send_file(
                handle,
                mimetype="application/octet-stream",
                as_attachment=True,
                download_name=f"{_slug(workspace.name)}{transfer.SUFFIX}",
            )
    form = {
        "name": workspace.name,
        "description": workspace.description,
        "area": workspace.area.name if workspace.area else "",
    }
    return render_template(
        "workspaces/form.html", form=form, error=None, export_error=error, workspace=workspace
    ), 400


@bp.route("/espacios/importar", methods=["GET", "POST"])
def import_workspace():  # type: ignore[no-untyped-def]
    ctx = nexo()
    error, name = None, ""
    if request.method == "POST":
        request.max_content_length = ctx.settings.max_import_mb * 1024 * 1024 + 256 * 1024
        upload = request.files.get("file")
        name = request.form.get("name", "").strip()[:120]
        passphrase = request.form.get("passphrase", "")[:1024]
        if upload is None or not upload.filename:
            error = "Elige el archivo .nexo que quieres importar."
        else:
            ctx.settings.tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = ctx.settings.tmp_dir / f"import-{secrets.token_hex(8)}{transfer.SUFFIX}"
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as out:
                    shutil.copyfileobj(upload.stream, out, 1024 * 1024)
                ws = transfer.import_workspace(
                    g.gdb, ctx.workspace_store, path, g.user.id, name or None, passphrase
                )
                g.gdb.commit()
            except transfer.TransferError as exc:
                g.gdb.rollback()
                error = str(exc)
            else:
                flash(f"Espacio «{ws.name}» importado.", "success")
                return redirect(url_for("workspaces.dashboard", ws_uuid=ws.uuid))
            finally:
                path.unlink(missing_ok=True)
    return render_template(
        "workspaces/import.html",
        error=error,
        name=name,
        max_import_mb=ctx.settings.max_import_mb,
    ), (400 if error else 200)


@bp.post("/w/<ws_uuid>/archivar")
@workspace_view("admin")
def archive(workspace, _handle, _db):  # type: ignore[no-untyped-def]
    workspaces.set_archived(g.gdb, workspace, g.user.id, archived=True)
    g.gdb.commit()
    if session.get("active_ws") == workspace.uuid:
        session.pop("active_ws")
    flash(f"Espacio «{workspace.name}» archivado. Sigue disponible en modo lectura.", "info")
    return redirect(url_for("workspaces.index"))


@bp.post("/w/<ws_uuid>/desarchivar")
@workspace_view("admin")
def unarchive(workspace, _handle, _db):  # type: ignore[no-untyped-def]
    workspaces.set_archived(g.gdb, workspace, g.user.id, archived=False)
    g.gdb.commit()
    flash(f"Espacio «{workspace.name}» activo de nuevo.", "success")
    return redirect(url_for("workspaces.dashboard", ws_uuid=workspace.uuid))


@bp.route("/w/<ws_uuid>/eliminar", methods=["GET", "POST"])
@workspace_view("admin")
def delete(workspace, _handle, db):  # type: ignore[no-untyped-def]
    error = None
    if request.method == "POST":
        db.close()  # release the workspace database before removing its files
        g.pop("wdb", None)
        try:
            workspaces.delete(
                g.gdb,
                nexo().workspace_store,
                workspace,
                g.user.id,
                request.form.get("confirm_name", ""),
            )
        except WorkspaceError as exc:
            error = str(exc)
        else:
            if session.get("active_ws") == workspace.uuid:
                session.pop("active_ws")
            flash(f"Espacio «{workspace.name}» eliminado.", "success")
            return redirect(url_for("workspaces.index"))
    status = 400 if error else 200
    return render_template("workspaces/delete.html", error=error), status
