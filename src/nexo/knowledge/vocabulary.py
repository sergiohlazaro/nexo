"""Closed vocabulary of the knowledge base (ADR 0009). The model may only propose facts
with these entity types and predicates; anything else is discarded in code."""

from __future__ import annotations

from dataclasses import dataclass

ENTITY_TYPES: dict[str, str] = {
    "persona": "Persona",
    "equipo": "Equipo u órgano",
    "departamento": "Departamento",
    "proceso": "Proceso",
    "procedimiento": "Procedimiento",
    "herramienta": "Herramienta o sistema",
    "politica": "Política o norma",
}
ENTITY_TYPES_PLURAL: dict[str, str] = {
    "persona": "Personas",
    "equipo": "Equipos y órganos",
    "departamento": "Departamentos",
    "proceso": "Procesos",
    "procedimiento": "Procedimientos",
    "herramienta": "Herramientas y sistemas",
    "politica": "Políticas y normas",
}
VALUE = "valor"  # literal object (text such as a role or an extension number)

ORGANIZATIONAL = ("persona", "equipo", "departamento")
ACTIVITIES = ("proceso", "procedimiento", "politica")
ASSETS = ("herramienta",)


@dataclass(frozen=True)
class Predicate:
    key: str
    label: str  # subject → object
    inverse_label: str  # object ← subject (shown on the object's page)
    subjects: tuple[str, ...]
    objects: tuple[str, ...]  # entity types, or (VALUE,)


PREDICATES: dict[str, Predicate] = {
    p.key: p
    for p in (
        Predicate("cargo", "Cargo", "—", ("persona",), (VALUE,)),
        Predicate(
            "pertenece_a",
            "Pertenece a",
            "Integrantes",
            ("persona", "equipo"),
            ("equipo", "departamento"),
        ),
        Predicate(
            "responsable_de",
            "Responsable de",
            "Responsables",
            ORGANIZATIONAL,
            ACTIVITIES + ASSETS,
        ),
        Predicate("aprueba", "Aprueba", "Quién aprueba", ORGANIZATIONAL, ACTIVITIES),
        Predicate(
            "participa_en",
            "Participa en",
            "Participantes",
            ORGANIZATIONAL,
            ("proceso", "procedimiento"),
        ),
        Predicate("gestiona", "Gestiona", "Gestionada por", ORGANIZATIONAL, ASSETS),
        Predicate("usa", "Usa", "Usada en", ("proceso", "procedimiento", "equipo"), ASSETS),
        Predicate(
            "depende_de",
            "Depende de",
            "Dependen de esto",
            ("equipo", "departamento", "proceso", "procedimiento"),
            ("equipo", "departamento", "proceso", "procedimiento"),
        ),
        Predicate("contacto", "Contacto", "—", ("persona", "equipo"), (VALUE,)),
    )
}

# Predicates where two different documents naming different counterparts for the same
# key are a possible contradiction ("by_object": same object, different subjects).
CONFLICT_KEYS: dict[str, str] = {
    "aprueba": "by_object",
    "responsable_de": "by_object",
    "cargo": "by_subject",
}

ORIGINS = {
    "extracted": "Extraído",
    "manual": "Manual",
    "explicit": "Explícito",
    "inferred": "Inferido",
}
REVIEW_STATUSES = {
    "pending": "Pendiente",
    "verified": "Verificado",
    "rejected": "Rechazado",
    "obsolete": "Obsoleto",
}
