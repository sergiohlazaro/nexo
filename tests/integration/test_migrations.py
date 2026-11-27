"""Workspace schema upgrades must keep existing documents, chunks and index intact."""

import sqlite3

from nexo.storage import migrations
from nexo.storage.db import make_engine


def test_w0001_workspace_upgrades_to_head_without_losing_data(tmp_path):
    db = tmp_path / "workspace.db"
    engine = make_engine(db)  # foreign_keys=ON, like the application
    migrations.upgrade(engine, "workspace", "w0001")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO document(id, title, created_at) VALUES (1, 'Antiguo', '2026-01-01')"
        )
        conn.exec_driver_sql(
            "INSERT INTO document_version(id, document_id, original_filename, kind, mime_type,"
            " sha256, size_bytes, status, created_at) VALUES (1, 1, 'a.md', 'markdown',"
            " 'text/markdown', 'abc', 3, 'completed', '2026-01-01')"
        )
        conn.exec_driver_sql(
            "INSERT INTO chunk(version_id, ordinal, text, section_path)"
            " VALUES (1, 0, 'Texto con PALABRACLAVE', 'Intro')"
        )

    migrations.upgrade(engine, "workspace")
    engine.dispose()

    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == (
            migrations.head_revision("workspace")
        )
        assert conn.execute("SELECT count(*) FROM chunk").fetchone()[0] == 1
        hits = conn.execute(
            "SELECT rowid FROM chunk_fts WHERE chunk_fts MATCH 'palabraclave'"
        ).fetchall()
        assert hits == [(1,)]
        conn.execute("INSERT INTO chunk_fts(chunk_fts) VALUES('integrity-check')")
        cols = {row[1] for row in conn.execute("PRAGMA table_info(document)")}
        assert {"category_id", "owner_department", "confidentiality", "valid_until"} <= cols
        version_cols = {row[1] for row in conn.execute("PRAGMA table_info(document_version)")}
        assert {"version_label", "supersedes_id", "superseded_at"} <= version_cols
    finally:
        conn.close()


def test_workspace_schema_downgrades_and_upgrades_again(tmp_path):
    engine = make_engine(tmp_path / "workspace.db")
    migrations.upgrade(engine, "workspace")
    migrations.downgrade(engine, "workspace", "w0001")
    migrations.upgrade(engine, "workspace")
    engine.dispose()
