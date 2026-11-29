from __future__ import annotations

import io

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
from nexo.knowledge import service as knowledge_service
from nexo.services import audit, compare, documents, personal
from nexo.services.documents import MetadataError
from nexo.storage.workspace_models import (
    CONFIDENTIALITY,
    STATUS_PENDING,
    STATUS_PROCESSING,
    DocumentVersion,
)
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("documents", __name__, url_prefix="/w/<ws_uuid>/documentos")
MAX_FILES_PER_UPLOAD = 20
ACCEPT = ".pdf,.docx,.xlsx,.pptx,.md,.markdown,.txt,.csv,.json,.eml"

STATUS_LABELS = {
    "pending": "Pendiente",
    "processing": "Procesando",
    "completed": "Completado",
    "completed_with_warnings": "Completado con advertencias",
    "error": "Error",
}
KIND_LABELS = {
    "pdf": "PDF",
    "markdown": "Markdown",
    "text": "Texto",
    "docx": "Word",
    "xlsx": "Excel",
    "pptx": "PowerPoint",
    "csv": "CSV",
    "json": "JSON",
    "eml": "Correo",
}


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


def _requested_version(doc):  # type: ignore[no-untyped-def]
    """?version=<id> must name a version of *this* document; default: effective one."""
    raw = request.args.get("version")
    if raw is None:
        return doc.effective_version
    if not raw.isdigit():
        abort(404)
    version = documents.get_version(doc, int(raw))
    if version is None:
        abort(404)
    return version


def _int_arg(name: str) -> int | None:
    raw = request.args.get(name, "")
    return int(raw) if raw.isdigit() else None


@bp.get("")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    category_id = _int_arg("categoria")
    tag = request.args.get("etiqueta", "").strip()[:60] or None
    return render_template(
        "documents/index.html",
        documents=documents.list_documents(db, category_id=category_id, tag=tag),
        categories=documents.categories(db),
        tags=documents.tags_in_use(db),
        selected_category=category_id,
        selected_tag=tag,
        max_upload_mb=nexo().settings.max_upload_mb,
        accept=ACCEPT,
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


def _live_version(db, raw: str | None):  # type: ignore[no-untyped-def]
    if raw is None or not raw.isdigit():
        return None
    version = db.get(DocumentVersion, int(raw))
    if version is None or version.document.deleted_at is not None:
        return None
    return version


@bp.get("/comparar")
@workspace_view("read")
def compare_view(workspace, handle, db):  # type: ignore[no-untyped-def]
    raw_a, raw_b = request.args.get("a"), request.args.get("b")
    choices = [
        (v, doc)
        for doc in documents.list_documents(db)
        for v in reversed(doc.versions)
        if v.chunk_count
    ]
    comparison = version_a = version_b = None
    if raw_a is not None or raw_b is not None:
        version_a, version_b = _live_version(db, raw_a), _live_version(db, raw_b)
        if version_a is None or version_b is None:
            abort(404)
        comparison = compare.compare(db, version_a, version_b)
    return render_template(
        "documents/compare.html",
        choices=choices,
        comparison=comparison,
        version_a=version_a,
        version_b=version_b,
    )


@bp.get("/<int:document_id>")
@workspace_view("read")
def detail(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    version = _requested_version(doc)
    chunks = documents.chunks_of(db, version.id)
    return render_template(
        "documents/detail.html",
        doc=doc,
        version=version,
        latest=doc.current_version,
        effective=doc.effective_version,
        chunks=chunks,
        toc=documents.table_of_contents(chunks),
        categories=documents.categories(db),
        confidentiality=CONFIDENTIALITY,
        accept=ACCEPT,
        form=None,
        error=None,
        fact_count=knowledge_service.document_assertion_count(db, doc.id),
        ai_configured=nexo().llm is not None,
        notes=personal.notes_for(db, "document", doc.id),
        is_favorite=personal.is_favorite(db, "document", doc.id),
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
    version = _requested_version(doc)
    try:
        with documents.original_file(handle, version) as path:
            data = path.read_bytes()  # uploads are size-limited; decrypted copy is removed
    except FileNotFoundError:
        abort(404)
    return send_file(
        io.BytesIO(data),
        mimetype=version.mime_type,
        as_attachment=version.kind != "pdf",  # only PDFs open inline (browser viewer)
        download_name=version.original_filename,
        max_age=0,
    )


@bp.post("/<int:document_id>/version")
@workspace_view("write")
def new_version(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    file = request.files.get("file")
    if file is None or not file.filename:
        flash("Selecciona el fichero de la nueva versión.", "error")
    else:
        try:
            result = documents.upload_version(
                handle,
                nexo().settings,
                doc.id,
                file.filename,
                file.stream,
                request.form.get("version_label", ""),
            )
        except TooLargeError:
            abort(413)
        flash(f"{result.filename}: {result.message}", "success" if result.ok else "error")
    return redirect(url_for("documents.detail", ws_uuid=workspace.uuid, document_id=doc.id))


@bp.post("/<int:document_id>/metadatos")
@workspace_view("write")
def metadata(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    fields = (
        "title",
        "category",
        "tags",
        "owner_department",
        "confidentiality",
        "document_date",
        "valid_until",
    )
    form = {k: request.form.get(k, "")[:2000] for k in fields}
    try:
        documents.update_metadata(db, doc, form)
    except MetadataError as exc:
        db.rollback()
        version = doc.effective_version
        chunks = documents.chunks_of(db, version.id)
        return render_template(
            "documents/detail.html",
            doc=doc,
            version=version,
            latest=doc.current_version,
            effective=version,
            chunks=chunks,
            toc=documents.table_of_contents(chunks),
            categories=documents.categories(db),
            confidentiality=CONFIDENTIALITY,
            accept=ACCEPT,
            form=form,
            error=str(exc),
            fact_count=knowledge_service.document_assertion_count(db, doc.id),
            ai_configured=nexo().llm is not None,
            notes=personal.notes_for(db, "document", doc.id),
            is_favorite=personal.is_favorite(db, "document", doc.id),
        ), 400
    flash("Metadatos guardados.", "success")
    return redirect(url_for("documents.detail", ws_uuid=workspace.uuid, document_id=doc.id))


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
    flash(f"«{title}» eliminado junto con sus versiones, fragmentos e índice.", "success")
    return redirect(url_for("documents.index", ws_uuid=workspace.uuid))


@bp.post("/<int:document_id>/reintentar")
@workspace_view("write")
def retry(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    documents.retry(db, doc)
    flash(f"«{doc.title}» vuelve a la cola de procesamiento.", "info")
    return redirect(url_for("documents.index", ws_uuid=workspace.uuid))


@bp.post("/<int:document_id>/extraer")
@workspace_view("write")
def extract(workspace, handle, db, document_id: int):  # type: ignore[no-untyped-def]
    doc = _document_or_404(db, document_id)
    version = doc.effective_version
    if nexo().llm is None:
        flash("No hay modelo de chat configurado para extraer conocimiento.", "error")
    elif version is None or version.chunk_count == 0:
        flash("El documento aún no tiene contenido procesado.", "error")
    else:
        documents.request_extraction(db, [version.id])
        flash(
            f"Extracción de conocimiento de «{doc.title}» en cola. Las propuestas aparecerán en "
            "«Pendientes de revisión».",
            "info",
        )
    return redirect(url_for("documents.detail", ws_uuid=workspace.uuid, document_id=doc.id))
