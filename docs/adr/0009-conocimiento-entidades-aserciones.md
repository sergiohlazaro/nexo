# ADR 0009 — Conocimiento como entidades y aserciones con procedencia

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Se necesitan personas, equipos, responsabilidades, procesos, procedimientos, herramientas y sus
relaciones, cada dato con origen (explícito, extraído, inferido, manual), estado de revisión,
vigencia y fragmento de procedencia. Los requisitos piden evitar duplicar información entre
tablas específicas y genéricas, y no usar una base de grafos sin necesidad.

## Decisión

- **`entity`**: identidad de cualquier cosa nombrable (`type`: person, team, department,
  process, procedure, tool, system, application, policy, concept), con nombre normalizado para
  deduplicar.
- **`assertion`**: un hecho sujeto–predicado–objeto (otra entidad o un literal), con
  `qualifier_json` (rol RACI, ámbito), `origin`, `review_status`, vigencia.
- **`evidence`**: vínculo de una aserción (o de un paso) con el `chunk` y la cita literal.
- **`procedure_step`**: única tabla tipada adicional, porque los pasos tienen orden.
- **`conflict`** y **`review_item`** alimentan "Pendientes de revisión".
- Vocabulario de predicados cerrado y versionado en código (enum), no texto libre del LLM.
- Reglas: lo `extracted` o `inferred` nace `pending`; solo una acción del usuario lo pasa a
  `verified`. Las correcciones del usuario generan una aserción `manual` en estado `pending`
  o una propuesta, nunca sobrescriben la evidencia.
- Al retirar o sustituir una fuente, las aserciones cuya única evidencia era esa fuente pasan a
  `obsolete` y generan un `review_item`.

## Alternativas

- **Tablas tipadas por concepto** (`person`, `team`, `responsibility`…): más legibles, pero la
  procedencia y el estado se repiten en cada tabla y añadir un tipo exige una migración.
- **Base de grafos (Neo4j, Kùzu)**: fuera del principio de simplicidad; las consultas
  necesarias son de uno o dos saltos y SQLite las resuelve con *joins*.

## Consecuencias

- Las fichas (persona, equipo…) son vistas compuestas; requieren repositorios específicos.
- Validaciones por tipo (p. ej. `email` solo para `person`) en el servicio, no en el esquema.
- Se detalla en la Fase 4; en las fases 1–3 solo se crean las tablas que se usan.

## Implementación (27-11-2026, Fase 4)

- Tablas: `entity` (único por tipo + nombre normalizado), `assertion` (único por sujeto,
  relación y objeto; `object_key` unifica entidad o valor literal), `evidence` (cita,
  documento, versión, fragmento, página y apartado, **sin claves foráneas** para que la
  procedencia sobreviva) y `conflict`. No hay tabla `review_item`: la cola se calcula
  (propuestas pendientes, contradicciones abiertas, obsoletas y lagunas).
- Vocabulario cerrado en `knowledge/vocabulary.py`: 7 tipos y 9 relaciones con tipos de
  sujeto y objeto permitidos.
- Validación determinista de lo extraído: tipos y relación válidos, sujeto y objeto
  presentes en el fragmento y cita literal que mencione al menos uno de los dos (exigir
  ambos rechazaba correferencias y bajó la cobertura de 4/9 a 1/9 en la evaluación).
- Contradicción: misma aprobación o responsabilidad (o distinto cargo de una persona) según
  documentos distintos. NEXO no la resuelve; el usuario elige A, B o ambas.
- Los pasos ordenados de procedimiento (`procedure_step`) se aplazan a la Fase 5.
