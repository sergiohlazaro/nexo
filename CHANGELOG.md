# Registro de cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Las versiones se
numerarán a partir de la Fase 1.

## [Sin publicar]

### Fase 0 — 27-11-2026 — Análisis, entorno y arquitectura

#### Añadido

- `docs/ENTORNO.md`: inspección de WSL2, Python, SQLite, hardware, sandbox, Docker y LM Studio,
  con medición de embeddings en español y velocidad del modelo de chat.
- `docs/ARCHITECTURE.md`: componentes, diagrama, estructura del repositorio, flujos de ingesta
  y RAG (con los puntos de autorización y validación de citas) y diagramas ER.
- ADR 0001–0014 en `docs/adr/`.
- `SECURITY.md`: modelo de amenazas inicial (STRIDE por flujo y riesgos de LLM).
- `ROADMAP.md`: fases 0–7, decisiones pendientes y criterios de aceptación de las fases 1–3.
- `README.md` y este `CHANGELOG.md`.

#### Cambiado

- `CLAUDE.md`: tabla de decisiones actualizada con lo confirmado o propuesto en la Fase 0.

#### Aprobado

- Decisiones D1–D9 aprobadas sin cambios el 27-11-2026; ADR 0001–0014 pasan a **aceptado**.
- `docs/prompts/FASE_1.md` completado con las decisiones aprobadas y alineado con ellas
  (`uv run nexo serve`, diseño `src/`, CSS propio, Alpine build CSP).

#### Incidencias

- La prueba de embeddings provocó la carga JIT del modelo de embeddings en LM Studio.
- El sandbox de Claude Code no estaba activo durante la sesión.
