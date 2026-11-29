"""Error pages in Spanish, without stack traces or internal details."""

from __future__ import annotations

import logging

from flask import Flask, render_template, request
from werkzeug.exceptions import HTTPException, InternalServerError

log = logging.getLogger(__name__)

MESSAGES = {
    400: (
        "Petición no válida",
        "La petición no es válida o el formulario ha caducado. "
        "Recarga la página e inténtalo de nuevo.",
    ),
    403: ("Acción no permitida", "No tienes permiso para realizar esta acción."),
    404: (
        "No se ha encontrado",
        "La página o el recurso que buscas no existe o no está disponible en este espacio.",
    ),
    405: ("Método no permitido", "Esta dirección no admite esa operación."),
    413: ("Fichero demasiado grande", "El fichero supera el tamaño máximo permitido."),
    500: (
        "Ha ocurrido un error",
        "Ha ocurrido un error inesperado. Se ha registrado para "
        "su revisión; tus datos no se han modificado.",
    ),
    503: ("Servicio no disponible", "El servicio no está disponible en este momento."),
}


def _render(code: int, detail: str | None = None) -> tuple[str, int]:
    title, message = MESSAGES.get(code, MESSAGES[500])
    return render_template(
        "error.html", code=code, title=title, message=message, detail=detail
    ), code


def init_app(app: Flask) -> None:
    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException):  # type: ignore[no-untyped-def]
        code = exc.code or 500
        detail = None
        if code == 403 and exc.description and "permiso" not in exc.description:
            detail = exc.description
        if code == 503 and exc.description == "migration":
            detail = (
                "Este espacio usa un esquema de datos anterior. Detén NEXO y ejecuta "
                "«nexo db upgrade» para migrarlo; se hará una copia previa."
            )
        if code == 413:
            settings = app.extensions["nexo"].settings
            importing = request.endpoint == "workspaces.import_workspace"
            limit = settings.max_import_mb if importing else settings.max_upload_mb
            detail = f"El tamaño máximo por subida es de {limit} MB."
        return _render(code, detail)

    @app.errorhandler(Exception)
    def unhandled(exc: Exception):  # type: ignore[no-untyped-def]
        if isinstance(exc, HTTPException):  # pragma: no cover - handled above
            return http_error(exc)
        log.error("unhandled error: %s", type(exc).__name__, exc_info=exc)
        return _render(InternalServerError.code)
