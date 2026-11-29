"""Backups and workspace transfer (criteria 7.4 and 7.5)."""

import io
import json
import stat
import tarfile
from dataclasses import replace

import pytest
from sqlalchemy import select, text

from conftest import create_workspace, run_worker, upload
from nexo.services import backup, transfer
from nexo.storage.global_models import Workspace
from nexo.storage.workspace_models import Document


def ctx_of(app):
    return app.extensions["nexo"]


def seeded(app, client):
    ws = create_workspace(client, "Cliente Copia")
    upload(client, ws, "norma.md", b"# Norma\n\nEl codigo de prueba es KIWI-77.\n")
    run_worker(app)
    return ws


def _rewrite(src, dst, change):
    """Copy a tar.gz applying change(name, data) -> (name, data) | None."""
    with tarfile.open(src, "r:gz") as tin, tarfile.open(dst, "w:gz") as tout:
        for member in tin.getmembers():
            data = tin.extractfile(member).read() if member.isfile() else b""
            out = change(member.name, data)
            if out is None:
                continue
            info = tarfile.TarInfo(out[0])
            info.size = len(out[1])
            tout.addfile(info, io.BytesIO(out[1]))


def _rehash(src, dst):
    """Rewrite the manifest hashes so that only the content checks can catch a change."""
    import hashlib

    with tarfile.open(src, "r:gz") as tin:
        members = {m.name: tin.extractfile(m).read() for m in tin.getmembers() if m.isfile()}
    manifest = json.loads(members.pop("manifest.json"))
    manifest["files"] = {n: hashlib.sha256(d).hexdigest() for n, d in members.items()}
    members["manifest.json"] = json.dumps(manifest).encode()
    _rewrite_members(dst, members)


def _rewrite_members(dst, members):
    with tarfile.open(dst, "w:gz") as tout:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tout.addfile(info, io.BytesIO(data))


# --- Full backup ------------------------------------------------------------------------


def test_backup_is_private_verified_and_restorable(app, client, settings, tmp_path):
    ws = seeded(app, client)
    path = backup.create(settings)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    report = backup.verify(path)
    assert report.ok and report.workspaces == 1 and report.files >= 1

    target = replace(settings, data_dir=tmp_path / "restaurado")
    backup.restore(path, target)
    from nexo import create_app

    restored = create_app(target)
    try:
        handle = restored.extensions["nexo"].workspace_store.open(ws)
        with handle.session() as s:
            doc = s.scalars(select(Document)).one()
            assert doc.title == "norma.md"
            hits = s.execute(text("SELECT count(*) FROM chunk_fts WHERE chunk_fts MATCH 'kiwi'"))
            assert hits.scalar_one() == 1
        files = list((target.data_dir / "workspaces" / ws / "files").rglob("*"))
        assert any(f.is_file() for f in files)
    finally:
        restored.extensions["nexo"].close()


def test_backup_rotation_keeps_the_newest(app, client, settings):
    seeded(app, client)
    paths = [backup.create(settings, keep=2) for _ in range(3)]
    remaining = sorted(p.name for p in backup.list_backups(settings))
    assert len(remaining) == 2
    assert paths[0].name not in remaining


def test_tampered_backup_fails_verification_and_is_not_restored(app, client, settings, tmp_path):
    seeded(app, client)
    path = backup.create(settings)
    bad = tmp_path / "manipulada.tar.gz"
    _rewrite(path, bad, lambda n, d: (n, d + b"x") if n == "nexo.db" else (n, d))
    assert not backup.verify(bad).ok
    with pytest.raises(backup.BackupError, match="no supera la verificación"):
        backup.restore(bad, replace(settings, data_dir=tmp_path / "otro"))


def test_backup_with_path_traversal_is_rejected(app, client, settings, tmp_path):
    seeded(app, client)
    path = backup.create(settings)
    bad = tmp_path / "trampa.tar.gz"
    _rewrite(path, bad, lambda n, d: ("../../fuera.txt", d) if n == "nexo.db" else (n, d))
    report = backup.verify(bad)
    assert not report.ok and any("ruta" in e for e in report.errors)


def test_restore_refuses_a_non_empty_data_dir(app, client, settings):
    seeded(app, client)
    path = backup.create(settings)
    with pytest.raises(backup.BackupError, match="vacío"):
        backup.restore(path, settings)


# --- Workspace transfer -----------------------------------------------------------------


def test_workspace_export_and_import_as_new_workspace(app, client, settings, tmp_path):
    ws = seeded(app, client)
    ctx = ctx_of(app)
    archive = tmp_path / "cliente.nexo"
    with ctx.global_store.session() as s:
        transfer.export_workspace(s, ctx.workspace_store, ws, archive)
    with tarfile.open(archive, "r:gz") as tar:
        manifest = json.loads(tar.extractfile("manifest.json").read())
    assert manifest["format"] == "nexo-workspace" and manifest["name"] == "Cliente Copia"

    with ctx.global_store.session() as s:
        user_id = s.execute(text("SELECT id FROM user")).scalar_one()
        new = transfer.import_workspace(s, ctx.workspace_store, archive, user_id)
        s.commit()
        assert new.uuid != ws and new.name == "Cliente Copia (importado)"
        new_uuid = new.uuid
    html = client.get(f"/w/{new_uuid}/buscar?q=kiwi").get_data(as_text=True)
    assert "<mark>" in html


def test_export_from_the_web_downloads_an_archive(app, client):
    ws = seeded(app, client)
    resp = client.post(f"/w/{ws}/exportar-espacio")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["Content-Disposition"]
    assert "cliente-copia.nexo" in resp.headers["Content-Disposition"]
    with tarfile.open(fileobj=io.BytesIO(resp.data), mode="r:gz") as tar:
        assert "manifest.json" in tar.getnames()


def test_import_rejects_an_unexpected_database_schema(app, client, tmp_path):
    ws = seeded(app, client)
    ctx = ctx_of(app)
    archive = tmp_path / "a.nexo"
    with ctx.global_store.session() as s:
        transfer.export_workspace(s, ctx.workspace_store, ws, archive)

    import sqlite3

    def poison(name, data):
        if name != "workspace.db":
            return name, data
        db = tmp_path / "w.db"
        db.write_bytes(data)
        con = sqlite3.connect(db)
        con.execute("CREATE TRIGGER evil AFTER INSERT ON document BEGIN DELETE FROM chunk; END")
        con.commit()
        con.close()
        return name, db.read_bytes()

    bad = tmp_path / "b.nexo"
    _rewrite(archive, bad, poison)
    # Hashes in the manifest no longer match: refused before looking at the schema.
    with ctx.global_store.session() as s, pytest.raises(transfer.TransferError):
        transfer.import_workspace(s, ctx.workspace_store, bad, 1)

    # Even with a consistent manifest, the extra trigger is detected.
    fixed = tmp_path / "d.nexo"
    _rehash(bad, fixed)
    with ctx.global_store.session() as s, pytest.raises(transfer.TransferError, match="estructura"):
        transfer.import_workspace(s, ctx.workspace_store, fixed, 1)
    with ctx.global_store.session() as s:
        names = s.scalars(select(Workspace.name)).all()
    assert not any("importado" in n for n in names)


def test_import_keeps_the_semantic_index(app, client, ai, tmp_path):
    ws = seeded(app, client)
    ctx = ctx_of(app)
    with ctx.workspace_store.open(ws).session() as s:
        assert s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one() >= 1
    archive = tmp_path / "v.nexo"
    with ctx.global_store.session() as s:
        transfer.export_workspace(s, ctx.workspace_store, ws, archive)
        new = transfer.import_workspace(s, ctx.workspace_store, archive, 1)
        s.commit()
        new_uuid = new.uuid
    with ctx.workspace_store.open(new_uuid).session() as s:
        assert s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one() >= 1
