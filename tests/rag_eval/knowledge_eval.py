"""Knowledge extraction with the real local model (criterion 4.15). Synthetic corpus.

Usage: uv run python tests/rag_eval/knowledge_eval.py [--chat-model ID]
           [--prompt FILE] [--report NAME]
Writes tests/rag_eval/KNOWLEDGE_REPORT.md (or --report). --prompt replaces the system
prompt (e.g. prompt_extraccion_v1.txt, the prompt before Phase 9) to compare.

Metrics:
- expected facts found: reference facts (subject, allowed relations, object) present
  among the accepted proposals (accent/case-insensitive substring match);
- accepted / discarded proposals: what the deterministic validator let through or
  rejected (invented names, quotes not in the fragment, wrong types or relations);
- doubtful approvals: accepted "aprueba" facts whose quote has no approval verb
  (aprobar, autorizar, aceptar) — the usual confusion with "concede" or "evalúa";
- possible contradictions: conflicts left open for review (fewer false alarms is better;
  the corpus has no real contradiction).
Accepted facts are listed in full so a person can judge precision.
"""

from __future__ import annotations

import argparse
import re
import tempfile
import time
from pathlib import Path

from sqlalchemy import select

from nexo import open_stores
from nexo.config import Settings
from nexo.jobs.worker import Worker
from nexo.knowledge import extraction
from nexo.knowledge.text import normalize
from nexo.services import auth, documents, workspaces
from nexo.storage.workspace_models import Assertion, Conflict, DocumentVersion

HERE = Path(__file__).resolve().parent
EXPECTED = [
    ("comite de cambios", {"aprueba"}, "cambio"),
    ("responsable de guardia", {"aprueba"}, ("emergencia", "cambio")),
    ("jefe de instalaciones", {"aprueba", "responsable_de"}, ("cpd", "centro de proceso")),
    ("director del area", {"aprueba"}, ("excepcion", "vacaciones")),
    ("responsable directo", {"aprueba"}, ("vacaciones", "solicitud")),
    ("cultura de seguridad", {"responsable_de", "participa_en"}, ("simulacion", "phishing")),
    ("oficina de continuidad", {"responsable_de"}, ("plan", "continuidad")),
    ("oficina de privacidad", {"responsable_de", "participa_en"}, ("solicitud", "derecho")),
    (
        "operaciones de seguridad",
        {"responsable_de", "participa_en"},
        ("vulnerabilidad", "boletin", "procedimiento", "informe", "indicador"),
    ),
    ("seguridad de puestos", {"aprueba", "responsable_de"}, ("solicitud", "excepcion", "software")),
    (
        "gestion de riesgos de terceros",
        {"responsable_de", "participa_en"},
        ("proveedor", "respuesta", "valoracion", "cuestionario"),
    ),
    (
        "arquitectura de seguridad",
        {"responsable_de"},
        ("algoritmo", "patrones", "estandares", "catalogo", "diseno"),
    ),
    ("propietario de la informacion", {"responsable_de"}, ("clasific", "nivel")),
    ("comite de riesgos", {"aprueba", "responsable_de"}, "excepcion"),
    ("oficina de accesos", {"aprueba"}, ("acceso", "aplicaciones criticas")),
    ("arquitectura de seguridad", {"pertenece_a", "depende_de"}, "direccion de ciberseguridad"),
    ("seguridad de aplicaciones", {"pertenece_a", "depende_de"}, "direccion de ciberseguridad"),
    ("seguridad de aplicaciones", {"gestiona", "responsable_de"}, "quillberry"),
    ("red team", {"participa_en", "responsable_de"}, "intrusion"),
    ("csirt", {"contacto"}, "4455"),
    ("sistemas", {"responsable_de", "participa_en"}, "restauracion"),
    ("administracion de identidades", {"participa_en", "responsable_de"}, "acceso"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chat-model", default="qwen3.5-4b")
    parser.add_argument("--prompt", help="system prompt file to use instead of the current one")
    parser.add_argument("--report", default="KNOWLEDGE_REPORT.md")
    args = parser.parse_args()
    prompt_label = "actual"
    if args.prompt:
        extraction.SYSTEM_PROMPT = (HERE / args.prompt).read_text()
        prompt_label = args.prompt
    with tempfile.TemporaryDirectory(prefix="nexo-kn-") as tmp:
        settings = Settings(
            secret_key="evaluacion-kn-" * 3,
            data_dir=Path(tmp),
            testing=True,
            llm_chat_model=args.chat_model,
            llm_embedding_model="",
            llm_autoload=True,
            llm_ttl_s=300,
            llm_timeout_s=240,
        )
        ctx = open_stores(settings)
        with ctx.global_store.session() as s:
            user = auth.create_user(s, "kn", "evaluacion-kn-123")
            ws = workspaces.create(s, ctx.workspace_store, user.id, "Evaluación conocimiento")
            s.commit()
            uuid = ws.uuid
        handle = ctx.workspace_store.open(uuid)
        for path in sorted((HERE / "corpus").glob("*.md")):
            with path.open("rb") as fh:
                documents.upload(handle, settings, path.name, fh)
        worker = Worker(settings, ctx.global_store, ctx.workspace_store, llm=ctx.llm)
        worker.run_once()  # process documents
        with handle.session() as s:
            documents.request_extraction(s, documents.extractable_versions(s))
        start = time.perf_counter()
        while worker.run_once():
            pass
        elapsed = time.perf_counter() - start

        with handle.session() as s:
            facts = [
                (
                    a.subject.name,
                    a.predicate,
                    a.object_entity.name if a.object_entity else a.object_value,
                    a.evidence[0].quote if a.evidence else "",
                )
                for a in s.scalars(select(Assertion).order_by(Assertion.id))
            ]
            details = [v.status_detail for v in s.scalars(select(DocumentVersion))]
            conflicts = [
                (
                    c.kind,
                    c.assertion_a.subject.name,
                    c.assertion_b.subject.name,
                    c.assertion_a.object_entity.name
                    if c.assertion_a.object_entity
                    else c.assertion_a.object_value,
                )
                for c in s.scalars(select(Conflict).where(Conflict.status == "open"))
            ]
            fragments = sum(v.chunk_count for v in s.scalars(select(DocumentVersion)))
        ctx.close()

    accepted = discarded = 0
    for detail in details:
        found_counts = re.search(r"(\d+) hechos? propuestos?, (\d+) descartados?", detail)
        if found_counts:
            accepted += int(found_counts.group(1))
            discarded += int(found_counts.group(2))

    def matches(expected: tuple[str, set[str], str], fact: tuple[str, ...]) -> bool:
        subj, preds, obj = expected
        options = obj if isinstance(obj, tuple) else (obj,)
        return (
            subj in normalize(fact[0])
            and fact[1] in preds
            and any(o in normalize(fact[2]) for o in options)
        )

    found = [e for e in EXPECTED if any(matches(e, f) for f in facts)]
    approvals = [f for f in facts if f[1] == "aprueba"]
    doubtful = [
        f for f in approvals if not re.search(r"aprueb|aprob|autoriz|acept", normalize(f[3]))
    ]
    n_docs = len(list((HERE / "corpus").glob("*.md")))
    lines = [
        "# Evaluación de la extracción de conocimiento",
        "",
        f"Modelo `{args.chat_model}`, prompt {prompt_label}. "
        f"Corpus: {n_docs} documentos sintéticos, {fragments} fragmentos, "
        f"extraídos en {elapsed:.0f} s ({elapsed / max(fragments, 1):.1f} s por fragmento).",
        "",
        "| Métrica | Resultado |",
        "|---|---|",
        f"| Hechos de referencia encontrados | {len(found)}/{len(EXPECTED)} |",
        f"| Propuestas aceptadas por el validador | {accepted} |",
        f"| Propuestas descartadas por el validador | {discarded} |",
        f"| Aprobaciones dudosas (la cita no dice aprobar/autorizar/aceptar) | "
        f"{len(doubtful)}/{len(approvals)} |",
        f"| Posibles contradicciones abiertas (el corpus no tiene ninguna real) | "
        f"{len(conflicts)} |",
        "",
        "## Hechos de referencia",
        "",
        "| Sujeto | Relaciones válidas | Objeto | Encontrado |",
        "|---|---|---|---|",
    ]
    for e in EXPECTED:
        obj = " / ".join(e[2]) if isinstance(e[2], tuple) else e[2]
        relations = ", ".join(sorted(e[1]))
        lines.append(f"| {e[0]} | {relations} | {obj} | {'sí' if e in found else 'no'} |")
    lines += [
        "",
        "## Propuestas aceptadas (para revisar la precisión)",
        "",
        "| Sujeto | Relación | Objeto | Cita |",
        "|---|---|---|---|",
    ]
    for subj, pred, obj, quote in facts:
        lines.append(f"| {subj} | {pred} | {obj} | {quote[:120]} |")
    if conflicts:
        lines += [
            "",
            "## Posibles contradicciones",
            "",
            "| Relación | A | B | Objeto |",
            "|---|---|---|---|",
        ]
        lines += [f"| {k} | {a} | {b} | {o} |" for k, a, b, o in conflicts]
    lines += ["", "Generado por `tests/rag_eval/knowledge_eval.py` (documentos inventados)."]
    (HERE / args.report).write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
