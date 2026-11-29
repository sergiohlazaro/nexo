"""Criterion 7.6: indexing, search over 10 000 chunks, sandbox cost, backup and memory.

Run with `uv run pytest -m perf -s tests/perf/test_phase7_perf.py`; the printed figures
are recorded in docs/RENDIMIENTO.md.
"""

import random
import resource
import time
from dataclasses import replace

import pytest
from test_search_perf import WORDS

from conftest import FakeEmbedder, build_pdf, create_workspace, run_worker, upload
from nexo.search import hybrid, lexical, semantic
from nexo.storage.workspace_models import Chunk, Document, DocumentVersion

pytestmark = pytest.mark.perf


def _ms(fn, repeat=20):
    fn()
    timings = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        timings.append((time.perf_counter() - start) * 1000)
    timings.sort()
    return timings[len(timings) // 2], timings[int(len(timings) * 0.95) - 1]


def test_search_over_10000_chunks(app, client):
    ws = create_workspace(client)
    handle = app.extensions["nexo"].workspace_store.open(ws)
    embedder = FakeEmbedder(dim=1024)
    rng = random.Random(7)  # noqa: S311 - synthetic data
    with handle.session() as s:
        semantic.ensure_index(s, embedder.model, embedder.dim)
        for d in range(200):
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
            chunks = [
                Chunk(
                    version_id=version.id,
                    ordinal=i,
                    text=" ".join(rng.choice(WORDS) for _ in range(150)),
                    section_path=f"S{i}",
                )
                for i in range(50)
            ]
            s.add_all(chunks)
            s.flush()
            vectors = embedder.embed([c.text for c in chunks])
            semantic.store_vectors(s, [(c.id, v) for c, v in zip(chunks, vectors, strict=True)])
        s.commit()
        lex = _ms(lambda: lexical.search(s, "aprobación responsable seguridad"))
        hyb = _ms(lambda: hybrid.search(s, "quién aprueba las excepciones de seguridad", embedder))
    print(f"\n[7.6] 10 000 fragmentos · léxica mediana {lex[0]:.1f} ms p95 {lex[1]:.1f} ms")
    print(f"[7.6] 10 000 fragmentos · híbrida mediana {hyb[0]:.1f} ms p95 {hyb[1]:.1f} ms")
    assert lex[1] < 500 and hyb[1] < 1500


@pytest.mark.parametrize("sandbox", ["off", "required"])
def test_indexing_throughput_and_memory(settings, sandbox):
    import shutil

    from conftest import add_user, login
    from nexo import create_app

    if sandbox == "required" and shutil.which("bwrap") is None:
        pytest.skip("bubblewrap no instalado")
    app = create_app(replace(settings, parser_sandbox=sandbox, max_upload_mb=50))
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    try:
        add_user(app)
        client = app.test_client()
        login(client)
        ws = create_workspace(client)
        rng = random.Random(3)  # noqa: S311
        pages = [" ".join(rng.choice(WORDS) for _ in range(400)) for _ in range(20)]
        for i in range(20):
            upload(client, ws, f"doc{i}.pdf", build_pdf([f"Documento {i}. ", *pages]))
        start = time.perf_counter()
        assert run_worker(app) == 20
        elapsed = time.perf_counter() - start
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        print(
            f"\n[7.6] sandbox={sandbox}: 20 PDF de 21 páginas en {elapsed:.1f} s "
            f"({elapsed / 20 * 1000:.0f} ms/documento) · memoria máx. del proceso {rss:.0f} MB"
        )

        from conftest import PASSWORD, USERNAME
        from nexo.services import backup, encryption

        c = app.extensions["nexo"]
        start = time.perf_counter()
        with c.global_store.session() as s:
            encryption.enable(s, c.settings, USERNAME, PASSWORD)
        c.workspace_store.dispose_all()
        print(f"[7.6] activar cifrado (20 documentos): {time.perf_counter() - start:.2f} s")
        start = time.perf_counter()
        path = backup.create(app.extensions["nexo"].settings)
        print(
            f"[7.6] copia de seguridad cifrada: {time.perf_counter() - start:.2f} s, "
            f"{path.stat().st_size / 1024:.0f} KB"
        )
    finally:
        app.extensions["nexo"].close()
