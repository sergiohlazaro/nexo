"""Criterion 2.21: lexical search over 1 000 synthetic chunks. Run with `-m perf -s`."""

import random
import time

import pytest

from conftest import create_workspace
from nexo.search.lexical import search
from nexo.storage.workspace_models import Chunk, Document, DocumentVersion

WORDS = [
    "acceso",
    "aplicación",
    "aprobación",
    "responsable",
    "seguridad",
    "procedimiento",
    "excepción",
    "riesgo",
    "política",
    "incidente",
    "proveedor",
    "contraseña",
    "auditoría",
    "copia",
    "servidor",
    "red",
    "usuario",
    "equipo",
    "solicitud",
    "ticket",
    "revisión",
    "arquitectura",
    "control",
    "registro",
    "cambio",
    "cliente",
    "servicio",
]


@pytest.mark.perf
def test_search_over_1000_chunks_is_fast(app, client):
    ws = create_workspace(client)
    handle = app.extensions["nexo"].workspace_store.open(ws)
    rng = random.Random(42)  # noqa: S311 - synthetic data, not security
    with handle.session() as s:
        for d in range(50):
            doc = Document(title=f"doc-{d}.md")
            version = DocumentVersion(
                document=doc,
                original_filename=doc.title,
                kind="markdown",
                mime_type="text/markdown",
                sha256=f"{d:064x}",
                size_bytes=1,
                status="completed",
            )
            s.add_all([doc, version])
            s.flush()
            for i in range(20):
                body = " ".join(rng.choice(WORDS) for _ in range(150))
                s.add(Chunk(version_id=version.id, ordinal=i, text=body, section_path=f"S{i}"))
        s.commit()

        queries = ["aprobación responsable", "seguridad", "incidente proveedor red", "ticket"]
        search(s, "calentamiento")
        timings = []
        for query in queries * 5:
            start = time.perf_counter()
            hits = search(s, query)
            timings.append((time.perf_counter() - start) * 1000)
            assert hits
    timings.sort()
    median, worst = timings[len(timings) // 2], timings[-1]
    print(f"\n[2.21] 1000 fragmentos · mediana {median:.1f} ms · peor {worst:.1f} ms")
    assert worst < 200
