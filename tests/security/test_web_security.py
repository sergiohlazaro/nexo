import re
from pathlib import Path

from sqlalchemy import select

from conftest import PASSWORD, add_user, create_workspace, login
from nexo.storage.global_models import AuditEvent, User

TEMPLATES = Path(__file__).resolve().parents[2] / "src" / "nexo" / "web" / "templates"
STATIC = TEMPLATES.parent / "static"
PUBLIC_ENDPOINTS = {"auth.login", "static"}


def concrete_url(rule) -> str:
    url = rule.rule
    url = url.replace("<ws_uuid>", "00000000-0000-4000-8000-000000000000")
    return re.sub(r"<(?:int:)?[a-z_]+>", "1", url)


def test_every_route_except_login_requires_session(app):
    client = app.test_client()
    checked = 0
    for rule in app.url_map.iter_rules():
        if rule.endpoint in PUBLIC_ENDPOINTS:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            resp = client.open(concrete_url(rule), method=method)
            assert resp.status_code == 302, (rule.rule, method, resp.status_code)
            assert resp.headers["Location"].startswith("/login"), rule.rule
            checked += 1
    assert checked > 15


def test_login_success_failure_audit_and_argon2(app):
    user_id = add_user(app)
    client = app.test_client()
    assert login(client, password="incorrecta").status_code == 200
    assert login(client).status_code == 302
    with app.extensions["nexo"].global_store.session() as s:
        user = s.get(User, user_id)
        assert user.password_hash.startswith("$argon2id$")
        actions = [(e.action, e.outcome) for e in s.scalars(select(AuditEvent))]
    assert ("login", "fail") in actions
    assert ("login", "ok") in actions


def test_login_is_locked_after_five_failures(app):
    add_user(app)
    client = app.test_client()
    for _ in range(5):
        login(client, password="incorrecta")
    resp = login(client)  # correct password, but locked
    assert resp.status_code == 200
    assert "bloqueado" in resp.get_data(as_text=True)


def test_logout_clears_session(client):
    assert client.post("/logout").status_code == 302
    assert client.get("/espacios").headers["Location"].startswith("/login")


def test_post_without_csrf_token_is_rejected(csrf_app):
    add_user(csrf_app)
    client = csrf_app.test_client()
    assert client.post("/login", data={"username": "ana", "password": PASSWORD}).status_code == 400
    page = client.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    resp = client.post(
        "/login", data={"username": "ana", "password": PASSWORD, "csrf_token": token}
    )
    assert resp.status_code == 302
    assert client.post("/espacios/nuevo", data={"name": "X"}).status_code == 400
    assert client.post("/logout").status_code == 400


def test_unexpected_host_header_is_rejected(app):
    client = app.test_client()
    resp = client.get("/login", headers={"Host": "evil.example"})
    assert resp.status_code == 400
    resp = client.get("/login", headers={"Host": "127.0.0.1:5000"})
    assert resp.status_code == 200


def test_security_headers(app):
    resp = app.test_client().get("/login")
    csp = resp.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["Referrer-Policy"] == "no-referrer"
    cookie = resp.headers.get("Set-Cookie", "")
    if cookie:
        assert "HttpOnly" in cookie
        assert "SameSite=Strict" in cookie


def test_templates_have_no_inline_scripts_or_styles():
    for path in TEMPLATES.rglob("*.html"):
        text = path.read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text), path
        assert "style=" not in text, path
        assert not re.search(r"\son[a-z]+=", text), path  # onclick=, onload=...
        assert "hx-on" not in text, path
        assert "|safe" not in text, path


def test_no_external_resources_in_templates_or_static():
    pattern = re.compile(r"""(?:src|href)=["']https?://""")
    for path in list(TEMPLATES.rglob("*.html")) + list(STATIC.rglob("*.css")):
        assert not pattern.search(path.read_text()), path
    for css in STATIC.rglob("*.css"):
        assert "@import url(http" not in css.read_text()


def test_error_pages_are_in_spanish_without_traces(client):
    resp = client.get("/no-existe")
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    assert "No se ha encontrado" in body
    assert "Traceback" not in body


def test_server_error_page_hides_details(app):
    @app.get("/_boom")
    def boom():
        raise RuntimeError("detalle interno /home/secreto")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    add_user(app)
    client = app.test_client()
    login(client)
    resp = client.get("/_boom")
    assert resp.status_code == 500
    body = resp.get_data(as_text=True)
    assert "secreto" not in body
    assert "Ha ocurrido un error" in body


def test_session_cookie_cannot_access_other_users_workspaces(app, client):
    ws = create_workspace(client)
    add_user(app, "berta", PASSWORD)
    other = app.test_client()
    login(other, "berta")
    assert other.get(f"/w/{ws}/").status_code == 404
