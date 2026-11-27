from __future__ import annotations

from flask import Blueprint, render_template

from nexo import __version__
from nexo.ai.health import check_ai
from nexo.jobs.worker import worker_alive
from nexo.web.helpers import nexo

bp = Blueprint("system", __name__)


@bp.get("/estado/ia")
def ai_status():  # type: ignore[no-untyped-def]
    return render_template("system/_ai_status.html", status=check_ai(nexo().settings.llm_base_url))


@bp.get("/configuracion")
def settings_page():  # type: ignore[no-untyped-def]
    settings = nexo().settings
    return render_template(
        "system/settings.html",
        settings=settings,
        ai=check_ai(settings.llm_base_url),
        worker_ok=worker_alive(settings),
        version=__version__,
    )
