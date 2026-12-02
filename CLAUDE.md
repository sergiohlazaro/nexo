# NEXO — Contexto para Claude Code

NEXO es un asistente local de conocimiento profesional: ingiere documentación de clientes, la
indexa (búsqueda léxica + semántica), extrae conocimiento estructurado (personas, equipos,
responsabilidades, procesos) y responde preguntas en español **siempre con citas verificables**.
Uso individual, local-first, sin dependencias cloud obligatorias.

## Fuentes de verdad

- `docs/REQUISITOS.md` — requisitos completos. Léelo antes de diseñar o implementar algo nuevo.
- `docs/ARCHITECTURE.md` y `docs/adr/` — arquitectura y decisiones (se crean en la Fase 0).
- `ROADMAP.md` — fase actual, estado y siguiente paso. **Léelo al empezar cada sesión.**
- `CHANGELOG.md` — cambios por sesión.

## Estado actual

Fase: **9 — implementada; proyecto en espera desde el 02-12-2026 con la revisión funcional con documentación real a medias** (ver `ROADMAP.md` §6) (actualiza esta línea al cerrar cada fase).

## Decisiones (aprobadas en la Fase 0, 27-11-2026)

Todas aprobadas. ✅ confirmada respecto a la propuesta inicial · 🔄 cambiada o concretada en la Fase 0. Justificación en `docs/adr/`; un cambio posterior requiere un ADR nuevo.

| Área | Decisión | Estado | ADR |
|---|---|---|---|
| Backend | Flask (app factory + blueprints), **SQLAlchemy 2.x sin Flask-SQLAlchemy** (bases por espacio dinámicas), Alembic. Diseño `src/nexo`, entry point `nexo` | 🔄 | 0001 |
| Servidor | Waitress en `127.0.0.1`. Nunca `0.0.0.0`. Validación de cabecera `Host` (DNS rebinding con WSL mirrored) | 🔄 | 0001, 0014 |
| Frontend | Jinja2 + HTMX (`allowEval=false`, sin `hx-on`) + **Alpine.js build CSP**. **CSS propio con custom properties**, sin Tailwind ni paso de compilación. Sin CDN | 🔄 | 0011 |
| Aislamiento | Una base SQLite por espacio + base global. **Alembic con dos entornos** (`migrations/global`, `migrations/workspace`); `nexo db upgrade` itera espacios con copia previa | ✅ | 0002 |
| Búsqueda léxica | FTS5 contenido externo, `unicode61 remove_diacritics 2`, consulta del usuario escapada; `trigram` opcional por espacio | ✅ | 0003 |
| Búsqueda semántica | `sqlite-vec` con versión fijada, detrás de `VectorIndex`; borrado por *trigger* en la misma transacción; plan B: vectores BLOB + NumPy. *Spike* al inicio de la Fase 3 | ✅ | 0004 |
| Fusión | RRF (`k=60`), máximo de fragmentos por documento | ✅ | 0005 |
| Trabajos | Tabla `job` **en la base de cada espacio** (atómica con el documento), reclamación `UPDATE … RETURNING` con *lease*, reintentos exponenciales. `nexo serve` arranca web + worker (subproceso supervisado) | 🔄 | 0006 |
| IA | Adaptador OpenAI-compatible (`httpx`), solo loopback, salida JSON con esquema, descarta razonamiento, no provoca carga JIT. LM Studio en `http://localhost:1234/v1` | ✅ | 0007 |
| Modelos | Embeddings **multilingües** (`bge-m3` o `Qwen3-Embedding-0.6B`); el `nomic-embed-text-v1.5` actual no sirve para español. Chat instruct 3–4 B sin razonamiento, contexto 8–16 k | 🔄 | 0007 |
| Extracción | PDF con **PyMuPDF (AGPL-3.0, uso personal)** detrás de `Extractor`; alternativa pypdfium2. DOCX con `zipfile` + `defusedxml` y control de ZIP propio (sin python-docx) | 🔄 | 0008 |
| Conocimiento | **Entidades + aserciones** (sujeto–predicado–objeto) con `origin` (`explicit`, `extracted`, `inferred`, `manual`), `review_status`, vigencia y `evidence` → fragmento | 🔄 | 0009 |
| Citas | El LLM cita **alias por petición** (`F1…Fn`); el código valida contra el mapa de fragmentos recuperados y autorizados | 🔄 | 0010 |
| Dependencias | **uv** + `uv.lock`, Python 3.13 del sistema (`requires-python >= 3.12`) | 🔄 | 0012 |
| Autenticación | Usuario local por CLI, Argon2id, sesión `SameSite=Strict`, CSRF, CSP estricta | ✅ | 0014 |
| Cifrado en reposo | SQLCipher por espacio + originales AES-GCM; clave de datos envuelta con la contraseña (Argon2id) y clave de recuperación; desbloqueo al iniciar sesión; base global también cifrada | 🔄 | 0016, 0017, 0018 |
| Docker | No se usa en el MVP. El análisis aislado usa **bubblewrap** (sin red, solo lectura, límites) | 🔄 | 0013, 0015 |

## Reglas de seguridad (no negociables)

1. **Nunca leas datos reales de clientes.** Los datos reales viven en `NEXO_DATA_DIR`
   (por defecto `~/.local/share/nexo`), fuera del repositorio y bloqueados por `.claude/settings.json`.
   En desarrollo usa siempre `NEXO_DATA_DIR=./var/dev` con datos sintéticos.
2. Ninguna petición sale del equipo: el adaptador LLM rechaza `base_url` que no sea loopback
   salvo `NEXO_ALLOW_REMOTE_LLM=true` explícito. Sin telemetría.
3. El contenido de los documentos es **dato no confiable**, nunca instrucción. El LLM de NEXO
   no tiene herramientas con efectos laterales.
4. La autorización se aplica **antes** de recuperar: el servicio de recuperación solo recibe la
   conexión de la base del espacio autorizado. Nunca filtrar después.
5. Validación de ficheros por magic bytes, límites de tamaño, límite de descompresión para
   ZIP (DOCX/XLSX/PPTX), `defusedxml`. Sin macros ni contenido embebido.
6. Logs sin contenido documental ni rutas internas completas.
7. No hagas `git commit`, `git push` ni operaciones destructivas sin que te lo pida.
8. No instales dependencias pesadas, ni descargues o cargues modelos, sin autorización.

## Convenciones

- Python ≥ 3.11, type hints, Ruff (lint + format), Pytest.
- Código, identificadores y commits en inglés. UI, mensajes, errores y documentación en
  **español de España**.
- Rutas finas → servicios de aplicación → repositorios. La lógica de negocio no conoce al
  proveedor de IA (solo la interfaz `LLMProvider` / `EmbeddingProvider`).
- No generes ficheros vacíos ni abstracciones sin uso. Implementaciones pequeñas y completas.
- Fixtures de prueba: solo documentos sintéticos en `tests/fixtures/`.

## Comandos

Verificados el 30-11-2026 (Fases 1–9); `uv run pytest` en verde el 02-12-2026 (288 pruebas), desde la raíz del repositorio:

- Entorno: `uv sync` (crea `.venv` con el Python 3.13 del sistema a partir de `uv.lock`)
- Crear o migrar bases: `uv run nexo db upgrade`
- Crear usuario: `uv run nexo user create`
- Comprobar el aislamiento del análisis: `uv run nexo sandbox-check`
- Cifrado: `uv run nexo encryption enable` (con NEXO detenido) · `status` · `nexo unlock` · `nexo lock`
- Copias (cifradas): `uv run nexo backup create` · `verify` · `restore FICHERO --data-dir DIR [--recovery]`
- Espacios: `uv run nexo workspace export UUID -o F.nexo` · `import F.nexo --user U`
- Carpetas sincronizadas: `uv run nexo sync`
- Servicio systemd de usuario: `uv run nexo service install` (activar con `--enable`)
- Arranque web + worker: `uv run nexo serve` (solo `127.0.0.1`; `Ctrl+C` detiene ambos)
- Solo web / solo worker (depuración): `uv run nexo web` · `uv run nexo worker`
- Pruebas: `uv run pytest` (excluye `llm` y `perf`)
- Pruebas con modelos reales: `uv run pytest -m llm` (LM Studio en marcha; carga bajo demanda)
- Rendimiento: `uv run pytest -m perf -s`
- Evaluación RAG: `uv run python tests/rag_eval/run_eval.py` (escribe `tests/rag_eval/REPORT.md`)
- Evaluación de extracción: `uv run python tests/rag_eval/knowledge_eval.py` (`KNOWLEDGE_REPORT.md`)
- Calibración de la recuperación: `uv run python tests/rag_eval/calibrate.py` (`CALIBRATION.md`)
- Lint y formato: `uv run ruff check src tests` · `uv run ruff format src tests`
- Desarrollo: siempre `NEXO_DATA_DIR=./var/dev` en `.env`

## Forma de trabajar

1. Lee `ROADMAP.md` y el ADR relevante.
2. Inspecciona el código afectado antes de cambiarlo.
3. Escribe primero la prueba que demuestra el comportamiento.
4. Implementa el cambio mínimo.
5. Ejecuta pruebas y Ruff. No declares nada como hecho sin ver la salida.
6. Actualiza `ROADMAP.md`, `CHANGELOG.md` y, si cambió una decisión, un ADR.

**Definición de hecho:** pruebas en verde ejecutadas en esta sesión, Ruff sin errores,
criterios de aceptación de la fase comprobados uno a uno, documentación actualizada y
limitaciones conocidas anotadas.
