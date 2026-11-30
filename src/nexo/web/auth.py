from __future__ import annotations

import time

from flask import Blueprint, g, redirect, render_template, request, session, url_for

from nexo.app import check_global
from nexo.config import ConfigError
from nexo.crypto import keyring
from nexo.services import audit, unlock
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
            user = _login(username, password)
        except AuthError as exc:
            error = str(exc)
        else:
            session.clear()  # new session on login
            session.permanent = True
            session["user_id"] = user.id
            session["seen"] = int(time.time())
            return redirect(_safe_next(request.args.get("next")))
    return render_template("login.html", error=error), 200


def _login(username: str, password: str):  # type: ignore[no-untyped-def]
    """Check the password and, with encryption, unlock the data (ADR 0017, 0018).

    While locked, the password first unwraps the data key: the users table may itself
    be encrypted. Then the normal check runs on the global database."""
    ctx = nexo()
    settings = ctx.settings
    unlocked_now = False
    if keyring.enabled(settings) and keyring.is_locked(settings):
        unlock.unlock_with_password(settings, username, password)  # raises AuthError
        unlocked_now = True
        try:
            check_global(ctx.global_store)
        except ConfigError as exc:
            _relock()
            raise AuthError(str(exc)) from exc
    try:
        user = authenticate(g.gdb, username, password)
    except AuthError:
        g.gdb.commit()  # keep the failed attempt and the audit event
        if unlocked_now:
            _relock()
        raise
    if unlocked_now:
        unlock.flush_pending(settings, g.gdb)
        audit.record(g.gdb, "unlock", user_id=user.id)
    g.gdb.commit()
    return user


def _relock() -> None:
    ctx = nexo()
    g.gdb.close()
    keyring.lock(ctx.settings)
    ctx.workspace_store.dispose_all()
    ctx.global_store.dispose()


@bp.get("/desbloquear")
def unlock_page():  # type: ignore[no-untyped-def]
    """Old address: unlocking is now part of logging in."""
    return redirect(url_for("auth.login", next=request.args.get("next")))


@bp.post("/logout")
def logout():  # type: ignore[no-untyped-def]
    audit.record(g.gdb, "logout", user_id=g.user.id)
    g.gdb.commit()
    session.clear()
    ctx = nexo()
    if keyring.enabled(ctx.settings):  # logging out locks the encrypted data
        keyring.lock(ctx.settings)
        ctx.workspace_store.dispose_all()
        ctx.global_store.dispose()
    return redirect(url_for("auth.login"))
