"""Spike (Fase 1, 27-11-2026; resultados en docs/ENTORNO.md §8.4).

Synthetic Spanish retrieval benchmark for embedding models served by LM Studio.

Every passage and question is invented. Each question has exactly one relevant passage,
written with different wording (paraphrase), plus distractors on nearby topics.
Models are loaded on demand with a short TTL so LM Studio unloads them afterwards.
"""

import json
import math
import sys
import time
import urllib.request

BASE = "http://localhost:1234/v1"
TTL_S = 120

PASSAGES = [
    "Las excepciones a la política de seguridad deben ser autorizadas por el Comité de Riesgos Tecnológicos, que se reúne cada dos semanas.",
    "Para dar de alta el acceso a una aplicación interna, el empleado abre un ticket en la herramienta de gestión de servicios y su responsable directo lo valida.",
    "La revisión de seguridad de una aplicación incluye análisis estático del código, pruebas de penetración y una revisión de la arquitectura antes del paso a producción.",
    "El equipo de Arquitectura de Seguridad define los patrones y estándares de diseño seguro que deben seguir los nuevos proyectos.",
    "El equipo de Seguridad de Aplicaciones ejecuta las pruebas técnicas sobre el software y acompaña a los desarrolladores en la corrección de vulnerabilidades.",
    "Las copias de seguridad de los servidores de base de datos se realizan cada noche y se conservan durante treinta días.",
    "Las vacaciones se solicitan en el portal de Recursos Humanos con al menos quince días de antelación.",
    "Ante un incidente de seguridad, el analista de guardia notifica al CSIRT en un plazo máximo de una hora y abre un registro del incidente.",
    "Las contraseñas de las cuentas privilegiadas se custodian en el gestor de secretos corporativo y se rotan cada noventa días.",
    "Los proveedores externos firman un acuerdo de confidencialidad y superan una evaluación de riesgos antes de recibir acceso a la red.",
    "El comedor de la oficina abre de 13:00 a 15:30 y ofrece menú vegetariano.",
    "La baja de un empleado obliga a revocar todos sus accesos el mismo día en que finaliza su contrato.",
]

# (question, index of the relevant passage)
QUERIES = [
    ("¿Quién tiene que aprobar una excepción de seguridad?", 0),
    ("¿Cómo pido permisos para entrar en un programa de la empresa?", 1),
    ("Tengo que revisar la seguridad de una aplicación, ¿qué pasos hay?", 2),
    ("¿Qué hace el equipo que fija las normas de diseño seguro?", 3),
    ("¿Quién realiza los tests de intrusión al software?", 4),
    ("¿Cada cuánto se hace backup de las bases de datos?", 5),
    ("¿Dónde pido días libres?", 6),
    ("He detectado un ciberataque, ¿a quién aviso y en cuánto tiempo?", 7),
    ("¿Dónde se guardan las claves de administrador?", 8),
    ("¿Qué requisitos tiene una empresa subcontratada para conectarse?", 9),
    ("¿Qué pasa con las credenciales de alguien que deja la compañía?", 11),
    ("Who must approve a security policy exception?", 0),  # cross-lingual check
]

MODELS = {
    "text-embedding-bge-m3": {"query_prefix": ""},
    "text-embedding-qwen3-embedding-0.6b": {
        "query_prefix": "Instruct: Dada una pregunta, recupera el pasaje que la responde\nQuery: "
    },
}


def embed(model: str, texts: list[str]) -> list[list[float]]:
    body = json.dumps({"model": model, "input": texts, "ttl": TTL_S}).encode()
    req = urllib.request.Request(
        f"{BASE}/embeddings", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.load(resp)["data"]
    return [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]


def cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def evaluate(model: str, query_prefix: str) -> dict:
    t0 = time.time()
    embed(model, ["calentamiento"])  # triggers JIT load
    load_s = time.time() - t0
    t0 = time.time()
    doc_vecs = embed(model, PASSAGES)
    docs_s = time.time() - t0
    q_vecs = embed(model, [query_prefix + q for q, _ in QUERIES])
    hits1 = hits3 = 0
    rr = 0.0
    margins = []
    rows = []
    for (question, gold), qv in zip(QUERIES, q_vecs, strict=True):
        scores = [cos(qv, dv) for dv in doc_vecs]
        ranking = sorted(range(len(scores)), key=lambda i: -scores[i])
        rank = ranking.index(gold) + 1
        hits1 += rank == 1
        hits3 += rank <= 3
        rr += 1 / rank
        best_other = max(s for i, s in enumerate(scores) if i != gold)
        margins.append(scores[gold] - best_other)
        rows.append((rank, round(scores[gold], 3), round(scores[gold] - best_other, 3), question))
    n = len(QUERIES)
    return {
        "model": model,
        "dim": len(doc_vecs[0]),
        "load_plus_first_s": round(load_s, 2),
        "embed_12_passages_s": round(docs_s, 2),
        "recall@1": f"{hits1}/{n}",
        "recall@3": f"{hits3}/{n}",
        "mrr": round(rr / n, 3),
        "mean_margin": round(sum(margins) / n, 3),
        "min_margin": round(min(margins), 3),
        "rows": rows,
    }


if __name__ == "__main__":
    for name in sys.argv[1:] or MODELS:
        result = evaluate(name, MODELS[name]["query_prefix"])
        rows = result.pop("rows")
        print(json.dumps(result, ensure_ascii=False))
        for rank, score, margin, question in rows:
            flag = "OK " if rank == 1 else f"#{rank} "
            print(f"   {flag} sim={score:<6} margen={margin:<7} {question}")
