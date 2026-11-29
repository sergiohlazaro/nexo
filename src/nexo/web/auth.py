from __future__ import annotations

import time

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from nexo.crypto import keyring
from nexo.services import audit
from nexo.services.auth import AuthError, authenticate
from nexo.web.helpers import nexo

bp = Blueprint("auth", __name__)


def _safe_next(target: str | None) -> str:
    # Only local absolute paths: no scheme, no host, no protocol-relative URLs.
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("workspaces.home")


@bp.route("/login", methods=["GET", "POST"])
def login():  # type: ignore[no-untyped-def]
    if g.user is not None:
        return redirect(url_for("workspaces.home"))
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")[:64]
        password = request.form.get("password", "")[:1024]
        try:
            user = authenticate(g.gdb, username, password)
        except AuthError as exc:
            g.gdb.commit()  # keep the failed attempt and the audit event
            error = str(exc)
        else:
            g.gdb.commit()
            session.clear()  # new session on login
            session.permanent = True
            session["user_id"] = user.id
            session["seen"] = int(time.time())
            _unlock_after_login(user.username, password)
            return redirect(_safe_next(request.args.get("next")))
    return render_template("login.html", error=error), 200


def _unlock_after_login(username: str, password: str) -> None:
    settings = nexo().settings
    if not keyring.enabled(settings) or not keyring.is_locked(settings):
        return
    if keyring.unlock(settings, username, password):
        audit.record(g.gdb, "unlock", user_id=session["user_id"])
        g.gdb.commit()
    else:
        flash(
            "Tu usuario no tiene acceso a los datos cifrados de NEXO. Pide a quien lo "
            "administra que te dé acceso con «nexo encryption add-user».",
            "error",
        )


@bp.route("/desbloquear", methods=["GET", "POST"])
def unlock():  # type: ignore[no-untyped-def]
    """Shown when the session is alive but NEXO was locked (restart, `nexo lock`)."""
    settings = nexo().settings
    target = _safe_next(request.args.get("next"))
    if not keyring.is_locked(settings):
        return redirect(target)
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")[:1024]
        try:
            user = authenticate(g.gdb, g.user.username, password)
        except AuthError as exc:
            g.gdb.commit()
            error = str(exc)
        else:
            g.gdb.commit()
            if keyring.unlock(settings, user.username, password):
                audit.record(g.gdb, "unlock", user_id=user.id)
                g.gdb.commit()
                return redirect(target)
            error = "Tu usuario no tiene acceso a los datos cifrados de NEXO."
    return render_template("unlock.html", error=error), 401 if error else 200


@bp.post("/logout")
def logout():  # type: ignore[no-untyped-def]
    audit.record(g.gdb, "logout", user_id=g.user.id)
    g.gdb.commit()
    session.clear()
    ctx = nexo()
    if keyring.enabled(ctx.settings):  # logging out locks the encrypted data
        keyring.lock(ctx.settings)
        ctx.workspace_store.dispose_all()
    return redirect(url_for("auth.login"))
