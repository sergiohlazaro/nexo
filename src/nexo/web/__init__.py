"""Web layer: blueprints, security hooks, error pages and template helpers."""

from __future__ import annotations

from pathlib import Path

from flask import Flask, url_for


def register(app: Flask) -> None:
    from nexo.web import (
        assistant,
        auth,
        connectors,
        diagrams,
        documents,
        errors,
        global_search,
        guides,
        knowledge,
        personal,
        search,
        security,
        skills,
        system,
        workspaces,
    )

    static_root = Path(app.static_folder or "")

    @app.template_global()
    def asset(filename: str) -> str:
        """Static URL with the file's modification time, so browsers never keep an
        outdated stylesheet or script after a change."""
        try:
            version = int((static_root / filename).stat().st_mtime)
        except OSError:
            version = 0
        return url_for("static", filename=filename, v=version)

    from nexo.web.formatting import local_datetime

    app.add_template_filter(local_datetime, "fecha")

    security.init_app(app)
    errors.init_app(app)
    for module in (
        auth,
        workspaces,
        documents,
        search,
        assistant,
        knowledge,
        personal,
        guides,
        global_search,
        skills,
        diagrams,
        connectors,
        system,
    ):
        app.register_blueprint(module.bp)
