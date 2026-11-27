"""Criterion 2.20: logs never contain document text or absolute internal paths."""

import logging
from datetime import timedelta

from sqlalchemy import select

from conftest import build_pdf, create_workspace, run_worker, upload
from nexo.storage.db import utcnow
from nexo.storage.workspace_models import Job

SECRET_WORDS = ("CONFIDENCIALISIMO", "XANTOPRESA-91", "Rodríguez")


def test_ingestion_logs_contain_no_content_or_paths(app, client, caplog, tmp_path):
    caplog.set_level(logging.DEBUG)
    ws = create_workspace(client)
    text = "Informe CONFIDENCIALISIMO de la señora Rodríguez. Referencia XANTOPRESA-91."
    upload(client, ws, "informe_rodriguez.pdf", build_pdf([text]))
    upload(client, ws, "notas.md", f"# Notas\n\n{text}\n".encode())
    upload(client, ws, "roto.pdf", b"%PDF-1.7\n\x00roto")  # failure path logs too
    for _ in range(3):
        run_worker(app)
        with app.extensions["nexo"].workspace_store.open(ws).session() as s:
            for job in s.scalars(select(Job)):
                job.run_after = utcnow() - timedelta(seconds=1)
            s.commit()
    client.get(f"/w/{ws}/buscar?q=xantopresa")

    messages = [r.getMessage() for r in caplog.records]
    assert any("job done" in m for m in messages), "the worker should have logged"
    data_dir = str(app.extensions["nexo"].settings.data_dir)
    for message in messages:
        for word in SECRET_WORDS:
            assert word not in message, message
        assert "rodriguez" not in message.lower(), message  # not even the file name
        assert data_dir not in message, message
        assert str(tmp_path) not in message, message
