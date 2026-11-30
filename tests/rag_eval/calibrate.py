"""Calibrate retrieval (semantic threshold, fragments per answer, fragments per document)
with real embeddings and the synthetic corpus. No chat model needed.

Usage (LM Studio running):
    uv run python tests/rag_eval/calibrate.py [--embedding-model ID ...]

Writes tests/rag_eval/CALIBRATION.md. For every configuration it measures, over the
questions with an expected document:
- recall@k: the expected document is among the k fragments given to the model;
- MRR: mean reciprocal rank of the first fragment of the expected document;
- noise: fragments of other documents in the context (cost: tokens and distraction);
and, for every question, the cosine distance of the nearest fragment, to see how far
the unanswerable questions are from the corpus.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from nexo import open_stores
from nexo.config import Settings
from nexo.jobs.worker import Worker
from nexo.rag import context
from nexo.search import hybrid, semantic
from nexo.services import auth, documents, workspaces

HERE = Path(__file__).resolve().parent
THRESHOLDS = [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.80]
LIMITS = [4, 6, 8]
PER_DOC = [2, 3]


class CachedEmbedder:
    """Embeds each query once; the sweep re-runs retrieval many times."""

    def __init__(self, inner) -> None:  # type: ignore[no-untyped-def]
        self.inner = inner
        self.model = inner.model
        self.cache: dict[str, list[float]] = {}

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if not query:
            return self.inner.embed(texts)
        missing = [t for t in texts if t not in self.cache]
        if missing:
            for text, vec in zip(missing, self.inner.embed(missing, query=True), strict=True):
                self.cache[text] = vec
        return [self.cache[t] for t in texts]


def evaluate(model: str, base_url: str, questions: list[dict]) -> dict:
    with tempfile.TemporaryDirectory(prefix="nexo-calib-") as tmp:
        settings = Settings(
            secret_key="calibracion-" * 4,
            data_dir=Path(tmp),
            testing=True,
            llm_base_url=base_url,
            llm_embedding_model=model,
            llm_autoload=True,
            llm_ttl_s=300,
            llm_timeout_s=240,
        )
        ctx = open_stores(settings)
        with ctx.global_store.session() as s:
            user = auth.create_user(s, "calibracion", "calibracion-local-123")
            ws = workspaces.create(s, ctx.workspace_store, user.id, "Calibración")
            s.commit()
            ws_uuid = ws.uuid
        handle = ctx.workspace_store.open(ws_uuid)
        for path in sorted((HERE / "corpus").glob("*.md")):
            with path.open("rb") as fh:
                documents.upload(handle, settings, path.name, fh)
        worker = Worker(settings, ctx.global_store, ctx.workspace_store, embedder=ctx.embedder)
        t0 = time.perf_counter()
        for _ in range(40):
            if worker.run_once() == 0:
                break
        index_s = time.perf_counter() - t0
        embedder = CachedEmbedder(ctx.embedder)
        results: list[dict] = []
        nearest: list[tuple[str, bool, float]] = []
        original = hybrid.MAX_DISTANCE
        with handle.session() as session:
            chunks = semantic.vector_count(session)
            for q in questions:
                (vec,) = embedder.embed([q["question"]], query=True)
                hits = semantic.knn(session, vec, k=1)
                nearest.append((q["id"], q["doc"] is not None, hits[0][1] if hits else 2.0))
            try:
                for threshold in THRESHOLDS:
                    hybrid.MAX_DISTANCE = threshold
                    for per_doc in PER_DOC:
                        for limit in LIMITS:
                            results.append(
                                _run(session, embedder, questions, threshold, per_doc, limit)
                            )
            finally:
                hybrid.MAX_DISTANCE = original
        ctx.close()
    return {
        "model": model,
        "chunks": chunks,
        "index_s": index_s,
        "rows": results,
        "nearest": nearest,
    }


def _run(session, embedder, questions, threshold, per_doc, limit) -> dict:  # type: ignore[no-untyped-def]
    found = rr = noise = chars = 0.0
    answerable = [q for q in questions if q["doc"]]
    for q in answerable:
        res = hybrid.search(
            session,
            q["question"],
            embedder,
            limit=limit,
            any_term=True,
            max_per_document=per_doc,
        )
        ctx = context.build(res.hits, max_fragments=limit)
        titles = [h.title for h in ctx.by_alias.values()]
        if q["doc"] in titles:
            found += 1
            rr += 1 / (titles.index(q["doc"]) + 1)
        noise += sum(1 for t in titles if t != q["doc"])
        chars += len(ctx.text)
    n = len(answerable)
    return {
        "threshold": threshold,
        "per_doc": per_doc,
        "limit": limit,
        "recall": found / n,
        "mrr": rr / n,
        "noise": noise / n,
        "chars": chars / n,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:1234/v1")
    parser.add_argument(
        "--embedding-model",
        action="append",
        help="Repeat to compare models (default: text-embedding-bge-m3)",
    )
    args = parser.parse_args()
    models = args.embedding_model or ["text-embedding-bge-m3"]
    questions = json.loads((HERE / "questions.json").read_text())
    n_ans = sum(1 for q in questions if q["doc"])
    lines = [
        "# Calibración de la recuperación",
        "",
        f"Corpus: {len(list((HERE / 'corpus').glob('*.md')))} documentos sintéticos. "
        f"Preguntas: {len(questions)} ({n_ans} con documento esperado, "
        f"{len(questions) - n_ans} sin respuesta en el corpus).",
        "",
        "Recuperación@k: el documento esperado está entre los k fragmentos que recibe el "
        "modelo. MRR: inversa del puesto del primer fragmento del documento esperado. "
        "Ruido: fragmentos de otros documentos en el contexto. Caracteres: tamaño medio "
        "del contexto.",
    ]
    for model in models:
        print(f"Modelo {model}…")
        data = evaluate(model, args.base_url, questions)
        ans = sorted(d for _, a, d in data["nearest"] if a)
        una = sorted(d for _, a, d in data["nearest"] if not a)
        lines += [
            "",
            f"## `{model}`",
            "",
            f"{data['chunks']} fragmentos con vector, indexados en {data['index_s']:.0f} s.",
            "",
            "Distancia coseno del fragmento más cercano:",
            "",
            "| Preguntas | Mínima | Mediana | Percentil 90 | Máxima |",
            "|---|---|---|---|---|",
            f"| Con respuesta | {ans[0]:.3f} | {statistics.median(ans):.3f} | "
            f"{ans[int(0.9 * (len(ans) - 1))]:.3f} | {ans[-1]:.3f} |",
            f"| Sin respuesta | {una[0]:.3f} | {statistics.median(una):.3f} | "
            f"{una[int(0.9 * (len(una) - 1))]:.3f} | {una[-1]:.3f} |",
            "",
            "| Umbral | Por documento | k | Recuperación@k | MRR | Ruido | Caracteres |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in data["rows"]:
            lines.append(
                f"| {r['threshold']:.2f} | {r['per_doc']} | {r['limit']} | "
                f"{100 * r['recall']:.1f} % | {r['mrr']:.3f} | {r['noise']:.1f} | "
                f"{r['chars']:.0f} |"
            )
    lines += ["", "Generado por `tests/rag_eval/calibrate.py`."]
    (HERE / "CALIBRATION.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
