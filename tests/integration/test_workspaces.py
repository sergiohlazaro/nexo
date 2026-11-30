import re
import stat

from conftest import add_user, create_workspace
from nexo.storage import migrations
from nexo.storage.stores import WorkspaceNeedsMigrationError


def ws_root(app, ws):
    return app.extensions["nexo"].workspace_store.root_for(ws)


def test_create_workspace_creates_migrated_database_and_shows_everywhere(app, client):
    ws = create_workspace(client, "Cliente Uno")
    db = ws_root(app, ws) / "workspace.db"
    assert db.is_file()
    assert migrations.current_revision(db) == migrations.head_revision("workspace")
    assert stat.S_IMODE(ws_root(app, ws).stat().st_mode) == 0o700
    assert stat.S_IMODE(db.stat().st_mode) == 0o600

    dashboard = client.get(f"/w/{ws}/").get_data(as_text=True)
    assert "Cliente Uno" in dashboard  # selector + header
    listing = client.get("/espacios").get_data(as_text=True)
    assert "Cliente Uno" in listing


def test_root_redirects_to_active_workspace(client):
    assert client.get("/").headers["Location"].endswith("/espacios")
    ws = create_workspace(client)
    assert client.get("/").headers["Location"].endswith(f"/w/{ws}/")


def test_edit_workspace(client):
    ws = create_workspace(client, "Antes")
    resp = client.post(
        f"/w/{ws}/editar", data={"name": "Después", "description": "Notas", "area": "Clientes"}
    )
    assert resp.status_code == 302
    page = client.get(f"/w/{ws}/").get_data(as_text=True)
    assert "Después" in page
    assert "Clientes" in client.get("/espacios").get_data(as_text=True)


def test_archive_removes_from_selector_and_blocks_writes(client, pdf_bytes):
    ws = create_workspace(client, "Archivable")
    other = create_workspace(client, "Otro activo")
    assert client.post(f"/w/{ws}/archivar").status_code == 302
    page = client.get(f"/w/{other}/").get_data(as_text=True)
    assert f'value="{ws}"' not in page  # not offered in the selector
    assert "Archivable" in client.get("/espacios").get_data(as_text=True)
    # Still readable, but no uploads while archived.
    assert client.get(f"/w/{ws}/documentos").status_code == 200
    from conftest import upload

    assert upload(client, ws, "a.pdf", pdf_bytes).status_code == 403
    assert client.post(f"/w/{ws}/desarchivar").status_code == 302
    assert upload(client, ws, "a.pdf", pdf_bytes).status_code == 302


def test_delete_requires_typing_the_name_and_removes_directory(app, client):
    ws = create_workspace(client, "Para borrar")
    root = ws_root(app, ws)
    resp = client.post(f"/w/{ws}/eliminar", data={"confirm_name": "otro nombre"})
    assert resp.status_code == 400
    assert root.exists()
    resp = client.post(f"/w/{ws}/eliminar", data={"confirm_name": "Para borrar"})
    assert resp.status_code == 302
    assert not root.exists()
    assert client.get(f"/w/{ws}/").status_code == 404
    assert "Para borrar" not in client.get("/espacios").get_data(as_text=True)


def test_invalid_or_unknown_workspace_ids_return_404(client):
    create_workspace(client)
    for bad in [
        "00000000-0000-4000-8000-000000000000",
        "..%2F..%2Fetc",
        "../../etc/passwd",
        "NOT-A-UUID",
    ]:
        assert client.get(f"/w/{bad}/").status_code == 404, bad


def test_dashboard_shows_only_real_data(client):
    ws = create_workspace(client)
    html = client.get(f"/w/{ws}/").get_data(as_text=True)
    assert 'data-stat="documents">0<' in html
    assert 'data-stat="chunks">0<' in html
    assert "Todavía no hay documentos" in html


def test_workspace_with_old_schema_is_not_opened_until_migrated(app, client):
    ws = create_workspace(client)
    store = app.extensions["nexo"].workspace_store
    engine = store._engine(ws)
    migrations.downgrade(engine, "workspace", "base")
    store.close(ws)

    try:
        store.open(ws)
        raise AssertionError("debería exigir migración")
    except WorkspaceNeedsMigrationError:
        pass
    resp = client.get(f"/w/{ws}/")
    assert resp.status_code == 503
    assert "nexo db upgrade" in resp.get_data(as_text=True)

    from nexo.services.workspaces import upgrade_all

    with app.extensions["nexo"].global_store.session() as s:
        report = upgrade_all(s, store)
    assert report.upgraded == [ws]
    assert client.get(f"/w/{ws}/").status_code == 200
    backups = list(ws_root(app, ws).glob("workspace.db.pre-*"))
    assert backups, "debe quedar copia previa a la migración"


def test_sidebar_groups_are_collapsible_without_inline_scripts(client):
    ws = create_workspace(client)
    html = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    sections = re.findall(r'data-nav-section="([a-z]+)"', html)
    assert sections == ["espacio", "conocimiento", "personal", "general"]
    assert html.count("data-nav-toggle") == 4
    assert 'aria-expanded="true"' in html
    assert "<script>" not in html and " onclick=" not in html


def test_new_users_start_with_the_personal_workspace(app):
    from nexo.services import workspaces as svc

    user_id = add_user(app, "nueva", "contraseña-de-prueba-larga")
    c = app.extensions["nexo"]
    with c.global_store.session() as s:
        svc.create_default(s, c.workspace_store, user_id)
        s.commit()
        (ws,) = svc.list_for_user(s, user_id)
    assert ws.name == "Conocimiento personal" and ws.status == "active"
    assert c.workspace_store.open(ws.uuid).session() is not None
