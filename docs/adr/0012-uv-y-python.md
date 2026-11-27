# ADR 0012 — Gestor de dependencias uv y versión de Python

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

uv 0.13.9 ya está instalado; Python 3.13.5 del sistema (SQLite 3.46.1) y Python 3.12.16
gestionado por uv (SQLite 3.53.1). Ambos tienen FTS5 y `enable_load_extension` (verificado).

## Decisión

- **uv** con `pyproject.toml` y `uv.lock` versionado: resolución reproducible, `uv sync`
  rápido, `uv run` sin activar el entorno y separación de dependencias de desarrollo
  (`[dependency-groups] dev`).
- **Python 3.13 del sistema** (`.python-version` = `3.13`, `uv venv --python
  /usr/bin/python3.13`): recibe actualizaciones de seguridad de Debian (incluida
  `libsqlite3`) y ya está verificado. Requisito declarado: `requires-python = ">=3.12"` para
  poder usar el 3.12 de uv si alguna rueda nativa no estuviera disponible para 3.13.
- Versiones fijadas en el *lock*; actualizaciones deliberadas, con nota en `CHANGELOG.md`.
- `pip-audit` (o `uv` con auditoría cuando esté disponible) en la lista de comprobaciones antes
  de cerrar cada fase.

## Alternativas

- **pip + venv + pip-tools**: estándar y sin herramientas extra, pero más lento y con dos
  ficheros (`requirements.in`/`.txt`) que mantener sincronizados.
- **Poetry**: más pesado y su resolución es más lenta; sin ventaja sobre uv aquí.

## Consecuencias

- Los permisos de `.claude/settings.json` ya contemplan `uv add` como acción que requiere
  confirmación; hay que añadir `uv run pytest` y `uv run ruff` a la lista permitida en la
  Fase 1.
