from __future__ import annotations

import time

from flask import Blueprint, g, redirect, render_template, request, session, url_for

from nexo.services import audit
from nexo.services.auth import AuthError, authenticate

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
            return redirect(_safe_next(request.args.get("next")))
    return render_template("login.html", error=error), 200


@bp.post("/logout")
def logout():  # type: ignore[no-untyped-def]
    audit.record(g.gdb, "logout", user_id=g.user.id)
    g.gdb.commit()
    session.clear()
    return redirect(url_for("auth.login"))
