"""Encrypted backups and workspace transfer (criteria 7.4 and 7.5, ADR 0017)."""

import hashlib
import io
import json
import shutil
import sqlite3
import stat
import tarfile
from dataclasses import replace

import pytest
from sqlalchemy import select, text

from conftest import PASSWORD, USERNAME, create_workspace, login, run_worker, upload
from nexo.crypto import keyring
from nexo.services import backup, encryption, transfer
from nexo.storage.global_models import Workspace
from nexo.storage.workspace_models import Document

PHRASE = "frase de exportación larga"


def ctx_of(app):
    return app.extensions["nexo"]


def seeded(app, client, name="Cliente Copia"):
    ws = create_workspace(client, name)
    upload(client, ws, "norma.md", b"# Norma\n\nEl codigo de prueba es KIWI-77.\n")
    run_worker(app)
    return ws


def enable(app):
    c = ctx_of(app)
    with c.global_store.session() as s:
        report = encryption.enable(s, c.settings, USERNAME, PASSWORD)
    c.workspace_store.dispose_all()
    return report


def _members(path):
    with tarfile.open(path, "r:*") as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


def _write_members(dst, members, mode="w"):
    with tarfile.open(dst, mode) as tout:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tout.addfile(info, io.BytesIO(data))


# --- Full backup ------------------------------------------------------------------------


def test_backups_require_encryption(app, client, settings):
    seeded(app, client)
    with pytest.raises(backup.BackupError, match="cifrado"):
        backup.create(settings)


def test_backup_is_encrypted_private_verified_and_restorable(app, client, settings, tmp_path):
    ws = seeded(app, client)
    report = enable(app)
    path = backup.create(settings)
    assert path.suffix == ".nexobak"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    raw = path.read_bytes()
    assert b"KIWI" not in raw and b"SQLite format 3" not in raw and b"manifest" not in raw
    check = backup.verify(path, settings)
    assert check.ok and check.workspaces == 1 and check.files == 1

    # A new machine: restore with the password, then log in to unlock.
    target = replace(settings, data_dir=tmp_path / "restaurado", runtime_dir=tmp_path / "run2")
    with pytest.raises(backup.BackupError, match="incorrecta"):
        backup.restore(path, target, USERNAME, "mala")
    backup.restore(path, target, USERNAME, PASSWORD)
    from nexo import create_app

    restored = create_app(target)
    restored.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    try:
        c = restored.test_client()
        login(c)
        assert "<mark>" in c.get(f"/w/{ws}/buscar?q=kiwi").get_data(as_text=True)
    finally:
        restored.extensions["nexo"].close()

    # Or with the recovery key, in yet another empty directory.
    other = replace(settings, data_dir=tmp_path / "otro", runtime_dir=tmp_path / "run3")
    backup.restore(path, other, None, report.recovery_key)
    assert keyring.enabled(other)


def test_backup_rotation_keeps_the_newest(app, client, settings):
    seeded(app, client)
    enable(app)
    paths = [backup.create(settings, keep=2) for _ in range(3)]
    remaining = sorted(p.name for p in backup.list_backups(settings))
    assert len(remaining) == 2
    assert paths[0].name not in remaining


def test_tampered_backup_fails_and_is_not_restored(app, client, settings, tmp_path):
    seeded(app, client)
    enable(app)
    path = backup.create(settings)
    members = _members(path)
    data = bytearray(members["datos.enc"])
    data[len(data) // 2] ^= 1
    members["datos.enc"] = bytes(data)
    bad = tmp_path / "manipulada.nexobak"
    _write_members(bad, members)
    assert not backup.verify(bad, settings).ok
    with pytest.raises(backup.BackupError, match="verificación"):
        backup.restore(bad, replace(settings, data_dir=tmp_path / "x"), USERNAME, PASSWORD)


def test_restore_refuses_a_non_empty_data_dir(app, client, settings):
    seeded(app, client)
    enable(app)
    path = backup.create(settings)
    with pytest.raises(backup.BackupError, match="vacío"):
        backup.restore(path, settings, USERNAME, PASSWORD)


def test_backups_are_refused_while_locked(app, client, settings):
    seeded(app, client)
    enable(app)
    keyring.lock(settings)
    with pytest.raises(backup.BackupError, match="bloqueado"):
        backup.create(settings)


# --- Workspace transfer -----------------------------------------------------------------


def export(app, ws, dest, phrase=PHRASE):
    c = ctx_of(app)
    with c.global_store.session() as s:
        return transfer.export_workspace(s, c.workspace_store, ws, dest, phrase)


def test_export_is_encrypted_and_imports_with_the_passphrase(app, client, tmp_path):
    ws = seeded(app, client)
    archive = export(app, ws, tmp_path / "cliente.nexo")
    raw = archive.read_bytes()
    assert raw.startswith(b"NEXOENC1") and b"KIWI" not in raw and b"manifest" not in raw
    c = ctx_of(app)
    with c.global_store.session() as s:
        with pytest.raises(transfer.TransferError, match="frase"):
            transfer.import_workspace(
                s, c.workspace_store, archive, 1, passphrase="otra frase larga"
            )
        with pytest.raises(transfer.TransferError, match="frase"):
            transfer.import_workspace(s, c.workspace_store, archive, 1)
        new = transfer.import_workspace(s, c.workspace_store, archive, 1, passphrase=PHRASE)
        s.commit()
        assert new.uuid != ws and new.name == "Cliente Copia (importado)"
        new_uuid = new.uuid
    assert "<mark>" in client.get(f"/w/{new_uuid}/buscar?q=kiwi").get_data(as_text=True)


def test_short_passphrases_are_refused(app, client, tmp_path):
    ws = seeded(app, client)
    with pytest.raises(transfer.TransferError, match="10 caracteres"):
        export(app, ws, tmp_path / "a.nexo", "corta")


def test_encrypted_installation_exports_plain_content_and_reencrypts_on_import(
    app, client, tmp_path
):
    ws = seeded(app, client)
    enable(app)
    archive = export(app, ws, tmp_path / "c.nexo")
    c = ctx_of(app)
    with c.global_store.session() as s:
        new = transfer.import_workspace(s, c.workspace_store, archive, 1, passphrase=PHRASE)
        s.commit()
        new_uuid = new.uuid
    db = c.settings.workspaces_dir / new_uuid / "workspace.db"
    with pytest.raises(sqlite3.DatabaseError):
        sqlite3.connect(db).execute("SELECT * FROM chunk").fetchall()
    assert "<mark>" in client.get(f"/w/{new_uuid}/buscar?q=kiwi").get_data(as_text=True)
    with c.workspace_store.open(new_uuid).session() as s:
        doc_id = s.scalar(select(Document.id))
    assert b"KIWI-77" in client.get(f"/w/{new_uuid}/documentos/{doc_id}/original").data


def test_web_export_needs_matching_passphrases(app, client):
    ws = seeded(app, client)
    bad = client.post(
        f"/w/{ws}/exportar-espacio", data={"passphrase": PHRASE, "passphrase_confirm": "otra"}
    )
    assert bad.status_code == 400 and "no coinciden" in bad.get_data(as_text=True)
    resp = client.post(
        f"/w/{ws}/exportar-espacio", data={"passphrase": PHRASE, "passphrase_confirm": PHRASE}
    )
    assert resp.status_code == 200
    assert "cliente-copia.nexo" in resp.headers["Content-Disposition"]
    assert resp.data.startswith(b"NEXOENC1")
    assert not list(ctx_of(app).settings.tmp_dir.glob("export-*"))


def test_web_import(app, client, tmp_path):
    ws = seeded(app, client)
    data = export(app, ws, tmp_path / "w.nexo").read_bytes()

    def post(phrase, name=""):
        return client.post(
            "/espacios/importar",
            data={"file": (io.BytesIO(data), "w.nexo"), "passphrase": phrase, "name": name},
            content_type="multipart/form-data",
        )

    bad = post("frase equivocada")
    assert bad.status_code == 400 and "frase" in bad.get_data(as_text=True)
    ok = post(PHRASE, "Cliente movido")
    assert ok.status_code == 302
    page = client.get(ok.headers["Location"], follow_redirects=True).get_data(as_text=True)
    assert "Cliente movido" in page
    assert not list(ctx_of(app).settings.tmp_dir.glob("import-*"))


def test_import_rejects_an_unexpected_database_schema(app, client, tmp_path):
    ws = seeded(app, client)
    c = ctx_of(app)
    encrypted = export(app, ws, tmp_path / "a.nexo")
    plain = tmp_path / "plano.tar.gz"
    with transfer._plain_archive(encrypted, PHRASE, tmp_path) as p:
        shutil.copy(p, plain)
    members = _members(plain)
    db = tmp_path / "w.db"
    db.write_bytes(members["workspace.db"])
    con = sqlite3.connect(db)
    con.execute("CREATE TRIGGER evil AFTER INSERT ON document BEGIN DELETE FROM chunk; END")
    con.commit()
    con.close()
    members["workspace.db"] = db.read_bytes()
    manifest = json.loads(members.pop("manifest.json"))
    manifest["files"] = {n: hashlib.sha256(d).hexdigest() for n, d in members.items()}
    members = {"manifest.json": json.dumps(manifest).encode(), **members}
    poisoned = tmp_path / "b.nexo"
    _write_members(poisoned, members, "w:gz")
    with c.global_store.session() as s, pytest.raises(transfer.TransferError, match="estructura"):
        transfer.import_workspace(s, c.workspace_store, poisoned, 1)
    with c.global_store.session() as s:
        names = s.scalars(select(Workspace.name)).all()
    assert not any("importado" in n for n in names)


def test_import_keeps_the_semantic_index(app, client, ai, tmp_path):
    ws = seeded(app, client)
    c = ctx_of(app)
    with c.workspace_store.open(ws).session() as s:
        assert s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one() >= 1
    archive = export(app, ws, tmp_path / "v.nexo")
    with c.global_store.session() as s:
        new = transfer.import_workspace(s, c.workspace_store, archive, 1, passphrase=PHRASE)
        s.commit()
        new_uuid = new.uuid
    with c.workspace_store.open(new_uuid).session() as s:
        assert s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one() >= 1
