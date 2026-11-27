from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from nexo.ingestion.storage import TooLargeError
from nexo.services import audit, documents
from nexo.storage.workspace_models import STATUS_PENDING, STATUS_PROCESSING
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("documents", __name__, url_prefix="/w/<ws_uuid>/documentos")
MAX_FILES_PER_UPLOAD = 20

STATUS_LABELS = {
    "pending": "Pendiente",
    "processing": "Procesando",
    "completed": "Completado",
    "completed_with_warnings": "Completado con advertencias",
    "error": "Error",
}
KIND_LABELS = {"pdf": "PDF", "markdown": "Markdown", "text": "Texto"}


@bp.app_template_filter("status_label")
def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


@bp.app_template_filter("kind_label")
def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)


@bp.app_template_filter("filesize")
def filesize(size: int) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


@bp.app_template_global("is_running")
def is_running(status: str) -> bool:
    return status in (STATUS_PENDING, STATUS_PROCESSING)


def _document_or_404(db, document_id: int):  # type: ignore[no-untyped-def]
    doc = documents.get_live(db, document_id)
    if doc is None or doc.current_version is None:
        abort(404)
    return doc


@bp.get("")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    return render_template(
        "documents/index.html",
        documents=documents.list_documents(db),
        max_upload_mb=nexo().settings.max_upload_mb,
    )


@bp.post("/subir")
@workspace_view("write")
def upload(workspace, handle, _db):  # type: ignore[no-untyped-def]
    files = [f for f in request.files.getlist("files") if f and f.filename]
    if not files:
        flash("Selecciona al menos un fichero.", "error")
    if len(files) > MAX_FILES_PER_UPLOAD:
        flash(f"Como máximo {MAX_FILES_PER_UPLOAD} ficheros por subida.", "error")
        files = []
    for storage_file in files:
        try:
            result = documents.upload(
                handle, nexo().settings, storage_file.filename, storage_file.stream
            )
        except TooLargeError:
            abort(413)
        flash(f"{result.filename}: {result.message}", "success" if result.ok else "error")
    return redirect(url_for("documents.index", ws_uuid=workspace.uuid))


@bp.get("/<int:document_id>")
@workspace_view("read")
def detail(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    version = doc.current_version
    return render_template(
        "documents/detail.html",
        doc=doc,
        version=version,
        chunks=documents.chunks_of(db, version.id),
    )


@bp.get("/<int:document_id>/fila")
@workspace_view("read")
def row(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    return render_template("documents/_row.html", doc=doc, version=doc.current_version)


@bp.get("/<int:document_id>/original")
@workspace_view("read")
def original(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    version = doc.current_version
    path = documents.original_file(handle, version)
    if not path.is_file():
        abort(404)
    return send_file(
        path,
        mimetype=version.mime_type,
        as_attachment=version.kind != "pdf",  # only PDFs open inline (browser viewer)
        download_name=version.original_filename,
        max_age=0,
    )


@bp.post("/<int:document_id>/eliminar")
@workspace_view("write")
def delete(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    title = doc.title
    documents.delete_document(handle, db, doc)
    audit.record(
        g.gdb, "doc_delete", user_id=g.user.id, workspace_id=workspace.id, document_id=document_id
    )
    g.gdb.commit()
    flash(f"«{title}» eliminado junto con sus fragmentos e índice.", "success")
    return redirect(url_for("documents.index", ws_uuid=workspace.uuid))


@bp.post("/<int:document_id>/reintentar")
@workspace_view("write")
def retry(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    documents.retry(db, doc)
    flash(f"«{doc.title}» vuelve a la cola de procesamiento.", "info")
    return redirect(url_for("documents.index", ws_uuid=workspace.uuid))
