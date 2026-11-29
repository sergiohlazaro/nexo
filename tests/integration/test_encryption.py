"""Encryption at rest (ADR 0017): SQLCipher databases, encrypted originals, unlock at
login, lock at logout, recovery."""

import sqlite3

import pytest
from sqlalchemy import select

from conftest import PASSWORD, USERNAME, add_user, create_workspace, login, run_worker, upload
from nexo.crypto import keyring, primitives
from nexo.services import encryption
from nexo.storage.workspace_models import Document, DocumentVersion

DOC = b"# Norma confidencial\n\nEl codigo secreto del cliente es ZORRO-41.\n"


def ctx(app):
    return app.extensions["nexo"]


def enable(app):
    c = ctx(app)
    with c.global_store.session() as s:
        report = encryption.enable(s, c.settings, USERNAME, PASSWORD)
    c.workspace_store.dispose_all()
    return report


def ws_dir(app, ws):
    return ctx(app).settings.workspaces_dir / ws


def originals(app, ws):
    return [f for f in (ws_dir(app, ws) / "files").rglob("*") if f.is_file()]


def test_enabling_encrypts_existing_databases_and_originals(app, client):
    ws = create_workspace(client)
    upload(client, ws, "norma.md", DOC)
    run_worker(app)
    report = enable(app)
    assert report.workspaces == 1 and report.files == 1
    assert len(report.recovery_key.split("-")) == 8

    raw = (ws_dir(app, ws) / "workspace.db").read_bytes()
    assert not raw.startswith(b"SQLite format 3") and b"ZORRO" not in raw
    with pytest.raises(sqlite3.DatabaseError):
        sqlite3.connect(ws_dir(app, ws) / "workspace.db").execute("SELECT * FROM chunk").fetchall()
    for f in originals(app, ws):
        assert primitives.is_encrypted(f) and b"ZORRO" not in f.read_bytes()

    assert "<mark>" in client.get(f"/w/{ws}/buscar?q=zorro").get_data(as_text=True)
    with ctx(app).workspace_store.open(ws).session() as s:
        doc_id = s.scalar(select(Document.id))
    original = client.get(f"/w/{ws}/documentos/{doc_id}/original")
    assert original.data == DOC
    assert not list(ctx(app).settings.tmp_dir.glob("original-*"))


def test_new_documents_are_encrypted_and_processed(app, client):
    enable(app)
    ws = create_workspace(client)
    upload(client, ws, "norma.md", DOC)
    assert run_worker(app) == 1
    assert all(primitives.is_encrypted(f) for f in originals(app, ws))
    assert "<mark>" in client.get(f"/w/{ws}/buscar?q=zorro").get_data(as_text=True)
    assert not list(ctx(app).settings.tmp_dir.glob("original-*"))


def test_logout_locks_and_login_unlocks(app, client):
    ws = create_workspace(client)
    enable(app)
    settings = ctx(app).settings
    client.post("/logout")
    assert keyring.is_locked(settings)
    upload_client = app.test_client()
    login(upload_client)  # logging in unlocks
    assert not keyring.is_locked(settings)
    upload(upload_client, ws, "norma.md", DOC)
    upload_client.post("/logout")
    assert keyring.is_locked(settings)
    assert run_worker(app) == 0  # locked: the worker does nothing
    login(app.test_client())
    assert run_worker(app) == 1


def test_a_locked_session_is_sent_to_the_unlock_page(app, client):
    ws = create_workspace(client)
    enable(app)
    keyring.lock(ctx(app).settings)  # e.g. the computer restarted
    resp = client.get(f"/w/{ws}/documentos")
    assert resp.status_code == 302 and "/desbloquear" in resp.headers["Location"]
    bad = client.post("/desbloquear", data={"password": "incorrecta"})
    assert bad.status_code == 401
    ok = client.post(f"/desbloquear?next=/w/{ws}/documentos", data={"password": PASSWORD})
    assert ok.status_code == 302 and ok.headers["Location"].endswith(f"/w/{ws}/documentos")
    assert client.get(f"/w/{ws}/documentos").status_code == 200


def test_a_tampered_unlock_file_counts_as_locked(app, client):
    enable(app)
    settings = ctx(app).settings
    path = next(settings.runtime_dir.glob("*.key"))
    path.write_text("00" * 32)
    assert keyring.is_locked(settings)


def test_recovery_key_resets_a_forgotten_password(app, client):
    ws = create_workspace(client)
    report = enable(app)
    client.post("/logout")
    c = ctx(app)
    with c.global_store.session() as s:
        with pytest.raises(encryption.EncryptionError):
            encryption.recover(s, c.settings, "0000-0000", USERNAME, "nueva-clave-larga")
        encryption.recover(
            s, c.settings, report.recovery_key.lower(), USERNAME, "nueva-clave-larga"
        )
    fresh = app.test_client()
    assert login(fresh, USERNAME, "nueva-clave-larga").status_code == 302
    assert not keyring.is_locked(c.settings)
    assert fresh.get(f"/w/{ws}/documentos").status_code == 200


def test_user_without_access_stays_locked(app, client):
    enable(app)
    client.post("/logout")
    add_user(app, "invitada", "otra-contraseña-larga")
    other = app.test_client()
    resp = login(other, "invitada", "otra-contraseña-larga")
    assert resp.status_code == 302
    assert keyring.is_locked(ctx(app).settings)
    c = ctx(app)
    login(app.test_client())  # the owner unlocks...
    with c.global_store.session() as s:  # ...and grants access
        encryption.add_user(s, c.settings, "invitada", "otra-contraseña-larga")
    client.post("/logout")
    third = app.test_client()
    login(third, "invitada", "otra-contraseña-larga")
    assert not keyring.is_locked(c.settings)


def test_enable_refuses_a_wrong_password_and_a_second_time(app, client):
    c = ctx(app)
    with c.global_store.session() as s:
        with pytest.raises(encryption.EncryptionError, match="incorrectos"):
            encryption.enable(s, c.settings, USERNAME, "mala")
        assert not keyring.enabled(c.settings)
        encryption.enable(s, c.settings, USERNAME, PASSWORD)
        with pytest.raises(encryption.EncryptionError, match="ya está"):
            encryption.enable(s, c.settings, USERNAME, PASSWORD)


def test_versions_are_listed_after_reprocessing(app, client):
    enable(app)
    ws = create_workspace(client)
    upload(client, ws, "norma.md", DOC)
    run_worker(app)
    with ctx(app).workspace_store.open(ws).session() as s:
        version = s.scalars(select(DocumentVersion)).one()
        assert version.status == "completed"


def test_semantic_index_works_on_encrypted_workspaces(app, client, ai):
    from sqlalchemy import text

    enable(app)
    ws = create_workspace(client)
    upload(client, ws, "norma.md", DOC)
    run_worker(app)
    with ctx(app).workspace_store.open(ws).session() as s:
        assert s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one() >= 1
    raw = (ws_dir(app, ws) / "workspace.db").read_bytes()
    assert b"ZORRO" not in raw
