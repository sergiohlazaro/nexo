"""RAG evaluation with real local models (criterion 3.15). Synthetic corpus only.

Usage (LM Studio running; models are loaded on demand with a TTL):
    uv run python tests/rag_eval/run_eval.py [--embedding-model ID] [--chat-model ID]

Writes tests/rag_eval/REPORT.md. Metrics (defined, not arbitrary percentages):
- retrieval@k: the expected document is among the k fragments given to the model.
- answer: every expected key phrase appears in the validated statements.
- citations: the answer cites the expected document (other cited documents are counted
  apart: every citation is already guaranteed to point to a retrieved fragment).
- no-answer: for questions without documentation, NEXO does not give a supported
  answer (status other than "ok").
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
import unicodedata
from pathlib import Path

from nexo import open_stores
from nexo.config import Settings
from nexo.jobs.worker import Worker
from nexo.rag import context, orchestrator
from nexo.search import hybrid, semantic
from nexo.services import auth, documents, workspaces

HERE = Path(__file__).resolve().parent


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:1234/v1")
    parser.add_argument("--chat-model", default="qwen3.5-4b")
    parser.add_argument("--embedding-model", default="text-embedding-bge-m3")
    parser.add_argument("--max-distance", type=float, default=hybrid.MAX_DISTANCE)
    parser.add_argument("--fragments", type=int, default=context.MAX_FRAGMENTS)
    parser.add_argument("--per-document", type=int, default=context.MAX_PER_DOCUMENT)
    parser.add_argument("--max-chars", type=int, default=context.MAX_CHARS)
    parser.add_argument("--report", default="REPORT.md")
    args = parser.parse_args()
    hybrid.MAX_DISTANCE = args.max_distance
    context.MAX_FRAGMENTS = args.fragments
    context.MAX_PER_DOCUMENT = args.per_document
    context.MAX_CHARS = args.max_chars
    questions = json.loads((HERE / "questions.json").read_text())

    with tempfile.TemporaryDirectory(prefix="nexo-eval-") as tmp:
        settings = Settings(
            secret_key="evaluacion-" * 4,
            data_dir=Path(tmp),
            testing=True,
            llm_base_url=args.base_url,
            llm_chat_model=args.chat_model,
            llm_embedding_model=args.embedding_model,
            llm_autoload=True,
            llm_ttl_s=300,
            llm_timeout_s=240,
        )
        ctx = open_stores(settings)
        with ctx.global_store.session() as s:
            user = auth.create_user(s, "evaluacion", "evaluacion-local-123")
            ws = workspaces.create(s, ctx.workspace_store, user.id, "Evaluación RAG")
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

        rows = []
        with handle.session() as session:
            vectors = semantic.vector_count(session)
            for q in questions:
                retrieved = hybrid.search(
                    session,
                    q["question"],
                    ctx.embedder,
                    limit=context.MAX_FRAGMENTS,
                    any_term=True,
                    max_per_document=context.MAX_PER_DOCUMENT,
                )
                titles = [h.title for h in retrieved.hits]
                start = time.perf_counter()
                ans = orchestrator.answer(session, q["question"], ctx.embedder, ctx.llm)
                elapsed = time.perf_counter() - start
                statements = " ".join(s["text"] for s in ans.statements)
                cited = {src.title for src in ans.sources}
                row = {
                    "id": q["id"],
                    "question": q["question"],
                    "status": ans.status,
                    "seconds": elapsed,
                    "mode": retrieved.mode,
                    "answerable": q["doc"] is not None,
                }
                if q["doc"]:
                    row["retrieval"] = q["doc"] in titles
                    row["rank"] = titles.index(q["doc"]) + 1 if q["doc"] in titles else None
                    row["answer"] = ans.status == "ok" and all(
                        fold(k) in fold(statements) for k in q["expect"]
                    )
                    row["citations"] = q["doc"] in cited
                    row["other_docs"] = len(cited - {q["doc"]})
                else:
                    row["no_answer_ok"] = ans.status != "ok"
                row["unsupported"] = len(ans.unsupported)
                row["dropped"] = sum(1 for w in ans.warnings if "descartado" in w)
                rows.append(row)
                print(f"{q['id']} {ans.status:<16} {elapsed:5.1f}s {q['question'][:60]}")
        ctx.close()

    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    times = [r["seconds"] for r in rows if r["status"] in ("ok", "no_evidence")]

    def pct(n: int, d: int) -> str:
        return f"{n}/{d} ({100 * n / d:.0f} %)" if d else "—"

    lines = [
        "# Evaluación RAG",
        "",
        f"Modelos: chat `{args.chat_model}` · embeddings `{args.embedding_model}`. "
        f"Recuperación: umbral semántico {hybrid.MAX_DISTANCE:.2f}, "
        f"{context.MAX_FRAGMENTS} fragmentos, máximo {context.MAX_PER_DOCUMENT} por documento. "
        f"Corpus: {len(list((HERE / 'corpus').glob('*.md')))} documentos sintéticos, "
        f"{vectors} fragmentos con vector, indexados en {index_s:.0f} s. "
        f"Preguntas: {len(rows)} ({len(answerable)} con respuesta documentada, "
        f"{len(unanswerable)} sin ella).",
        "",
        "| Métrica | Resultado |",
        "|---|---|",
        f"| Recuperación@{context.MAX_FRAGMENTS} (documento esperado en el contexto) | "
        f"{pct(sum(r['retrieval'] for r in answerable), len(answerable))} |",
        f"| Respuesta correcta (frases clave presentes) | "
        f"{pct(sum(r['answer'] for r in answerable), len(answerable))} |",
        f"| Citas correctas (citan el documento esperado) | "
        f"{pct(sum(r['citations'] for r in answerable), len(answerable))} |",
        f"| Sin documentación reconocida (no responde con fundamento inventado) | "
        f"{pct(sum(r['no_answer_ok'] for r in unanswerable), len(unanswerable))} |",
        f"| Afirmaciones sin respaldo detectadas por el validador | "
        f"{sum(r['unsupported'] for r in rows)} |",
        f"| Latencia por pregunta (mediana / máxima) | "
        f"{statistics.median(times):.1f} s / {max(times):.1f} s |"
        if times
        else "| Latencia | — |",
        "",
        "## Detalle por pregunta",
        "",
        "| Id | Pregunta | Estado | Recup. (rango) | Resp. | Citas | Otras fuentes | s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if r["answerable"]:
            rec = f"{'sí' if r['retrieval'] else 'no'} ({r['rank'] or '—'})"
            res = "sí" if r["answer"] else "no"
            cit = "sí" if r["citations"] else "no"
            other = str(r["other_docs"])
        else:
            rec, cit, other = "—", "—", "—"
            res = "correcto" if r["no_answer_ok"] else "INVENTA"
        lines.append(
            f"| {r['id']} | {r['question']} | {r['status']} | {rec} | {res} | {cit} | "
            f"{other} | {r['seconds']:.1f} |"
        )
    lines += [
        "",
        "Generado por `tests/rag_eval/run_eval.py`. Solo contiene preguntas y métricas; "
        "los documentos del corpus son inventados.",
    ]
    (HERE / args.report).write_text("\n".join(lines) + "\n")
    print("\n".join(lines[6:14]))


if __name__ == "__main__":
    main()
