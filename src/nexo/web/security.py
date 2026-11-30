"""Request hooks: Host validation, mandatory login, per-request DB sessions, headers."""

from __future__ import annotations

import time

from flask import Flask, Response, abort, flash, g, redirect, request, session, url_for

from nexo.crypto import keyring
from nexo.storage.global_models import User
from nexo.web.helpers import nexo

PUBLIC_ENDPOINTS = frozenset({"auth.login", "auth.unlock_page", "static"})
IDLE_TIMEOUT_S = 2 * 60 * 60

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


def init_app(app: Flask) -> None:
    @app.before_request
    def check_host() -> None:
        # Mitigates DNS rebinding: with WSL mirrored networking any web page in the
        # Windows browser can reach 127.0.0.1, but not with our Host header.
        if request.host not in nexo().settings.allowed_hosts:
            abort(400, description="Cabecera Host no permitida.")

    @app.before_request
    def open_global_session() -> None:
        g.gdb = nexo().global_store.session()

    @app.before_request
    def require_login():  # type: ignore[no-untyped-def]
        g.user = None
        ctx = nexo()
        if keyring.is_locked(ctx.settings):
            # Locked (logout elsewhere, `nexo lock`, restart): nothing encrypted may stay
            # open, and the session must log in again to unlock (ADR 0018).
            ctx.workspace_store.dispose_all()
            ctx.global_store.dispose()
            if session.get("user_id") is not None:
                session.clear()
                if request.endpoint not in PUBLIC_ENDPOINTS:
                    flash("NEXO se ha bloqueado: inicia sesión para abrir los datos.", "info")
            if request.endpoint in PUBLIC_ENDPOINTS:
                return None
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        user_id = session.get("user_id")
        last_seen = session.get("seen", 0)
        if user_id is not None and time.time() - last_seen > IDLE_TIMEOUT_S:
            session.clear()
            user_id = None
        if user_id is not None:
            user = g.gdb.get(User, user_id)
            if user is not None and user.is_active:
                g.user = user
                session["seen"] = int(time.time())
            else:
                session.clear()
        if g.user is None and request.endpoint not in PUBLIC_ENDPOINTS:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return None

    @app.teardown_request
    def close_sessions(_exc: BaseException | None) -> None:
        for name in ("wdb", "gdb"):
            db = g.pop(name, None)
            if db is not None:
                db.close()

    @app.after_request
    def security_headers(resp: Response) -> Response:
        if resp.mimetype != "application/pdf":
            # The browser's built-in PDF viewer may not render under a strict CSP.
            resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.endpoint != "static":
            resp.headers["Cache-Control"] = "no-store"
        return resp
