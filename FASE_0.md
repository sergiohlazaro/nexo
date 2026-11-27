# Prompt — Fase 0: análisis, entorno y arquitectura

> Pega este texto en Claude Code con el proyecto abierto y en **modo plan**.

---

Vamos a empezar el proyecto NEXO. Lee `CLAUDE.md` y `docs/REQUISITOS.md` completos antes de
hacer nada.

En esta sesión trabajamos **solo la Fase 0**. No escribas código de la aplicación. Puedes
hacer pruebas de concepto desechables en `spikes/` si necesitas verificar una decisión, pero
pide autorización antes de instalar cualquier paquete.

## 1. Inspección del entorno

Comprueba y registra en `docs/ENTORNO.md`:

- Distribución y versión de Linux, versión de WSL y si el directorio está en el sistema de
  archivos de Linux (no bajo `/mnt/c`).
- Python disponible, `uv` o `pip`/`venv`, Git.
- SQLite que usa Python: versión, FTS5 compilado y si `enable_load_extension` está disponible
  (necesario para `sqlite-vec`).
- CPU, RAM y, si es visible desde WSL2, GPU (`nvidia-smi`). Si no lo puedes ver, pregúntame.
- `bubblewrap` y `socat` instalados (sandbox de Claude Code).
- Docker disponible (solo anotarlo; no se usa en el MVP).
- **LM Studio**: `curl -s http://localhost:1234/v1/models`. Esta llamada no funciona dentro del
  sandbox de Claude Code, porque el sandbox aísla `localhost`; cuando falle, pídeme aprobación
  para repetirla fuera del sandbox. Si no responde, comprueba si WSL2 está en
  `networkingMode=mirrored` y dime qué tengo que cambiar. **No** propongas activar el servidor
  de LM Studio en la red local.
- Modelos cargados en LM Studio: identifica cuál sirve para chat y cuál para embeddings, y si
  el de embeddings es multilingüe. No descargues ni cargues modelos: si falta uno adecuado,
  recomiéndame opciones según la RAM y GPU detectadas.

Si alguna comprobación no se puede hacer, anótala como suposición y sigue.

## 2. Validación de las decisiones de partida

Revisa la tabla de decisiones de `CLAUDE.md`. Para cada una, confírmala o propón una
alternativa con justificación (WSL2, mantenimiento, rendimiento local, coste, seguridad,
modularidad, extensibilidad y UX). Presta especial atención a:

- Una base SQLite por espacio frente a una base única con `workspace_id`: aislamiento,
  migraciones con Alembic sobre varias bases y búsqueda transversal.
- `sqlite-vec`: madurez, instalación en WSL2 y rendimiento esperado con unos miles de
  fragmentos por espacio.
- Worker: cómo se arranca junto a la web en un uso individual (un comando, dos procesos).
- Extracción de PDF: PyMuPDF (AGPL, mejor extracción con páginas) frente a `pypdf` o
  `pdfplumber`. Uso personal, pero quiero la licencia documentada.
- Gestor de dependencias: `uv` frente a `pip` + `venv`.
- CSS: Tailwind CLI standalone frente a CSS propio con variables.

## 3. Entregables

Crea estos ficheros, en español:

1. `docs/ENTORNO.md` — resultado de la inspección.
2. `docs/ARCHITECTURE.md` — componentes y responsabilidades, diagrama de componentes en
   Mermaid, estructura del repositorio propuesta, flujo de ingesta, flujo RAG (con el punto
   exacto donde se aplica la autorización y donde se validan las citas) y modelo de datos
   (diagrama ER en Mermaid de la base global y de la base por espacio).
3. `docs/adr/NNNN-titulo.md` — un ADR por decisión relevante (contexto, decisión,
   alternativas, consecuencias).
4. `SECURITY.md` — modelo de amenazas inicial: activos, fronteras de confianza, STRIDE de los
   flujos principales y riesgos específicos de LLM (inyección directa e indirecta,
   envenenamiento, fuga entre espacios, respuestas sin fundamento), con el control previsto y
   la fase en que se implementa cada uno.
5. `ROADMAP.md` — fases 0 a 7 con estado, y **criterios de aceptación verificables** de las
   fases 1, 2 y 3 (cada criterio debe poder comprobarse con una prueba o un paso manual
   concreto).
6. `README.md` — descripción y requisitos previos (instalación detallada en la Fase 1).
7. `CHANGELOG.md` — entrada inicial.
8. Actualiza la tabla de decisiones de `CLAUDE.md` con lo que hayas confirmado o cambiado.

No crees todavía subagentes ni skills de Claude Code; lo haremos cuando haya código que
revisar.

## 4. Cierre

Termina con un resumen breve:

- Decisiones que necesitan mi aprobación (numeradas, con tu recomendación).
- Acciones que tengo que hacer yo (configurar WSL, cargar un modelo, instalar paquetes del
  sistema…).
- Riesgos principales.

Después, detente. No empieces la Fase 1 hasta que apruebe.
