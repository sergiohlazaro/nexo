# Prompt — Fase 1 + primera vertical documental

> Úsalo cuando hayas aprobado la Fase 0. Ajusta la lista de decisiones aprobadas antes de
> pegarlo.

---

He revisado la Fase 0. Decisiones aprobadas: **todas (D1–D9 de `ROADMAP.md`, ADR 0001–0014
aceptados), sin cambios.** En resumen:

- Una base SQLite por espacio + base global; Alembic con dos entornos (`migrations/global`,
  `migrations/workspace`) y `nexo db upgrade` que itera los espacios (ADR 0002).
- Cola `job` en la base de cada espacio, atómica con el documento; `uv run nexo serve` arranca
  web + worker supervisado (ADR 0006).
- PDF con PyMuPDF detrás de `Extractor` (ADR 0008).
- uv + Python 3.13 del sistema, diseño `src/nexo`, entry point `nexo`, SQLAlchemy 2 sin
  Flask-SQLAlchemy (ADR 0001, 0012).
- CSS propio con custom properties (sin Tailwind), HTMX sin eval y Alpine.js build CSP
  (ADR 0011).
- Autenticación local Argon2id, CSRF, validación de `Host` y CSP estricta (ADR 0014).
- `sqlite-vec`, embeddings y RAG quedan para la Fase 3 (ADR 0004, 0007, 0010).

Lee `CLAUDE.md`, `ROADMAP.md`, `docs/ARCHITECTURE.md` y los ADR. Los criterios de aceptación
de referencia son los de `ROADMAP.md` §4 (Fase 1 completa y, de la Fase 2, los que cubre la
vertical descrita abajo). Implementa la **Fase 1** y la
**primera vertical de la Fase 2**. Trabaja con TDD: prueba primero, implementación mínima,
pruebas y Ruff en verde antes de pasar al siguiente punto. Usa siempre
`NEXO_DATA_DIR=./var/dev` y documentos sintéticos.

## Alcance

**Base (Fase 1):**

- Proyecto Python con uv (`pyproject.toml` + `uv.lock`, Python 3.13 del sistema). Pide
  autorización antes de añadir dependencias y añade `uv run pytest` y `uv run ruff` a la lista
  `allow` de `.claude/settings.json`.
- Flask con app factory, blueprints, configuración desde `.env`, servidor Waitress en
  `127.0.0.1`.
- Base global y base por espacio con migraciones Alembic. Comando para crear y migrar.
- Usuario local con contraseña (hash Argon2), sesión segura, CSRF, cabeceras de seguridad y CSP.
- Espacios de trabajo: crear, editar, archivar, eliminar con confirmación, seleccionar activo.
- Layout con navegación lateral, selector de espacio, dashboard con datos reales, páginas de
  error en español y modo claro/oscuro. Recursos estáticos servidos localmente.
- Comprobación de salud del servidor de IA (`GET /v1/models`) mostrada en la interfaz. Sin
  generación todavía.

**Vertical documental (Fase 2, parcial):**

- Subida de TXT, Markdown y PDF (selector y arrastrar y soltar) con validación por magic bytes y
  límite de tamaño.
- Almacenamiento del original, SHA-256 y detección de duplicados.
- Trabajo de procesamiento en la tabla `jobs`, ejecutado por un worker separado, con estados
  visibles y reintento.
- Extracción de texto con número de página en PDF y apartados en Markdown.
- Fragmentación e índice FTS5 en la base del espacio.
- Búsqueda textual en el espacio activo con resultados que abren el documento en la
  página o apartado correspondiente.
- Eliminación de documento con limpieza de fragmentos e índice.

## Criterios de aceptación (cada uno con su prueba)

1. La aplicación arranca con `uv run nexo serve` (web + worker) y solo escucha en `127.0.0.1`.
2. Sin sesión, toda ruta salvo el login redirige al login.
3. Se crea un espacio y aparece en el selector y en el dashboard.
4. Se sube un PDF sintético; el trabajo pasa por Pendiente → Procesando → Completado.
5. Una búsqueda de un término del PDF devuelve el fragmento con su página, y el enlace abre esa
   página.
6. El mismo término buscado desde otro espacio no devuelve nada.
7. Subir el mismo fichero otra vez se detecta como duplicado.
8. Un fichero con extensión `.pdf` que no es PDF se rechaza.
9. Al eliminar el documento, la búsqueda deja de devolverlo y no quedan fragmentos en la base.
10. Tras reiniciar web y worker, espacios, documentos e índice se conservan.
11. Con LM Studio parado, la aplicación funciona e indica que la IA no está disponible.
12. Un intento de path traversal en la descarga de documentos devuelve 404.
13. Una petición POST sin token CSRF se rechaza.

Las pruebas que necesiten LM Studio deben marcarse (por ejemplo `@pytest.mark.llm`) y no
formar parte de la ejecución por defecto.

## Cierre

Completa la sección de comandos de `CLAUDE.md` con comandos reales verificados. Actualiza
`ROADMAP.md`, `CHANGELOG.md` y `README.md`.

Entrega un informe con: funcionalidades implementadas, archivos principales, dependencias
añadidas y su motivo, pruebas ejecutadas con su resultado real, criterios cumplidos y no
cumplidos, incidencias abiertas, instrucciones exactas de arranque y siguiente paso
recomendado. No hagas commits.
