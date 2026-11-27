"""Web layer: blueprints, security hooks, error pages and template helpers."""

from __future__ import annotations

from flask import Flask


def register(app: Flask) -> None:
    from nexo.web import auth, documents, errors, search, security, system, workspaces

    security.init_app(app)
    errors.init_app(app)
    for module in (auth, workspaces, documents, search, system):
        app.register_blueprint(module.bp)
