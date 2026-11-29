# NEXO

Asistente personal de conocimiento profesional, **local y modular**. NEXO ingiere la
documentación de cada cliente, la indexa con búsqueda léxica y semántica, construye una base de
conocimiento navegable (personas, equipos, responsabilidades, procesos y procedimientos) y
responde preguntas en español **siempre con citas verificables**. Indica qué está documentado,
qué falta y qué puede haber quedado desactualizado.

> Estado: **Fase 5** implementada: espacios, repositorio documental (PDF, DOCX, Markdown,
> TXT), búsqueda híbrida, asistente con citas verificables, base de conocimiento con
> revisión, guías de procedimiento, memoria personal, comparación de documentos y búsqueda
> entre espacios, habilidades (RACI, exportación, resumen, glosario y cambios entre versiones),
> diagramas, análisis de documentos aislado, OCR, carpetas sincronizadas, copias de
> seguridad y exportación de espacios. Ver [`ROADMAP.md`](ROADMAP.md).

## Características previstas

- Espacios de trabajo aislados por cliente (una base SQLite por espacio).
- Repositorio documental: PDF, DOCX, TXT y Markdown, con procesamiento en segundo plano.
- Búsqueda híbrida: FTS5 + embeddings locales (`sqlite-vec`) fusionados con RRF.
- Asistente RAG con citas validadas en código y reconocimiento explícito de la falta de
  información.
- Base de conocimiento con procedencia y estado de revisión de cada dato.
- Interfaz web en español, modo claro y oscuro, sin recursos externos.
- Funciona sin IA en **modo documental**.

## Arquitectura

Flask + Waitress (`127.0.0.1`) y un worker separado, ambos en WSL2; IA mediante un servidor
local compatible con la API de OpenAI (por defecto LM Studio en Windows). Detalle en
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) y decisiones en [`docs/adr/`](docs/adr/).

## Requisitos previos

| Requisito | Versión / nota |
|---|---|
| Windows 11 con WSL2 | `networkingMode=mirrored` en `%UserProfile%\.wslconfig` |
| Distribución Linux | Probado en Debian 13; el proyecto debe estar en el sistema de archivos de Linux, no en `/mnt/c` |
| Python | 3.13 (mínimo 3.12) con SQLite que incluya FTS5 y carga de extensiones |
| uv | ≥ 0.13 |
| Git | — |
| LM Studio | Servidor local en el puerto 1234, **sin** servir en la red local; un modelo de chat y un modelo de embeddings **multilingüe** (ver ADR 0007) |
| Disco | Cifrado con BitLocker recomendado |
| Desarrollo con Claude Code | `bubblewrap` y `socat` para el sandbox |

## Instalación y arranque

Desde la raíz del repositorio, en WSL2:

```bash
# 1. Entorno virtual y dependencias fijadas en uv.lock
uv sync

# 2. Configuración: copia el ejemplo y genera una clave
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"   # pégala en NEXO_SECRET_KEY
#    Para desarrollo deja NEXO_DATA_DIR=./var/dev (solo datos sintéticos).
#    Para uso real: NEXO_DATA_DIR=~/.local/share/nexo

# 3. Bases de datos y usuario local
uv run nexo db upgrade
uv run nexo user create

# 4. Web + procesador en segundo plano con un solo comando
uv run nexo serve
```

Abre `http://127.0.0.1:5000` en el navegador de Windows. `Ctrl+C` detiene la web y el
worker. Si LM Studio no está en marcha, NEXO funciona en modo documental.

| Comando | Para qué |
|---|---|
| `uv run nexo serve` | Web + worker (uso normal) |
| `uv run nexo web` / `uv run nexo worker` | Cada proceso por separado (depuración) |
| `uv run nexo db upgrade` | Crea o migra la base global y todos los espacios (con copia previa) |
| `uv run nexo user create` | Crea un usuario local (contraseña de 12 caracteres o más; `--allow-weak-password` admite una más corta, queda auditado) |
| `uv run nexo backup create` / `list` / `verify FICHERO` / `restore FICHERO --data-dir DIR` | Copias de seguridad completas (se pueden hacer con NEXO en marcha) |
| `uv run nexo workspace list` / `export UUID -o F.nexo` / `import F.nexo --user U` | Exportar e importar espacios |
| `uv run nexo sync` | Sincroniza ahora las carpetas de todos los espacios |
| `uv run nexo service install [--enable]` / `status` | Servicio systemd de usuario y copia diaria |
| `uv run nexo sandbox-check` | Comprueba el aislamiento del análisis de documentos (bubblewrap) |
| `uv run pytest` | Pruebas (sin las que necesitan LM Studio) |
| `uv run pytest -m llm` | Pruebas con los modelos reales de LM Studio |
| `uv run python tests/rag_eval/run_eval.py` | Evaluación del asistente (`tests/rag_eval/REPORT.md`) |
| `uv run ruff check src tests` | Lint |

### Limitaciones conocidas (Fase 7)

- Formatos: PDF, Word, Excel, PowerPoint (formatos Office modernos, sin macros), Markdown,
  TXT, CSV y JSON en UTF-8, y correo .eml (sin abrir adjuntos).
- El resumen y el glosario con IA usan los primeros fragmentos del documento; en documentos
  largos son parciales.
- El aislamiento del análisis necesita `bubblewrap` (`sudo apt install bubblewrap`).
- El asistente responde cada pregunta por separado (no usa el historial de la conversación).
- La extracción de conocimiento se lanza a mano (por documento o espacio) y todo lo extraído
  queda pendiente de revisión, igual que los pasos de guía propuestos.
- Lo personal (notas, pasos propios, pendientes de aprendizaje) nunca es fuente del asistente.
- Con una GTX 1050 una respuesta tarda unos 10–30 s; necesita LM Studio con los modelos de
  `.env.example` (o `NEXO_LLM_AUTOLOAD=true` para que se carguen solos).
- PDF escaneados: OCR con Tesseract si está instalado (`sudo apt install tesseract-ocr
  tesseract-ocr-spa`); hasta 50 páginas por documento.
- Las copias y los archivos `.nexo` no van cifrados (ADR 0016).
- La respuesta del original en PDF no lleva CSP, para no romper el visor del navegador.

## Datos

- Uso real: `~/.local/share/nexo` (fuera del repositorio, `chmod 700`).
- Desarrollo y pruebas: `./var/dev`, solo con documentos sintéticos.

Nada sale del equipo: sin telemetría y sin LLM remoto salvo configuración explícita. Ver
[`SECURITY.md`](SECURITY.md).

## Licencias de terceros

La extracción de PDF prevista usa **PyMuPDF (AGPL-3.0)**, compatible con un uso personal y
local. Si NEXO llegara a distribuirse u ofrecerse a terceros, habría que revisar esta
dependencia (ver ADR 0008).

## Documentación

- [`docs/REQUISITOS.md`](docs/REQUISITOS.md) — requisitos del producto.
- [`docs/ENTORNO.md`](docs/ENTORNO.md) — entorno de desarrollo inspeccionado.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — arquitectura y modelo de datos.
- [`docs/adr/`](docs/adr/) — decisiones de arquitectura.
- [`SECURITY.md`](SECURITY.md) — modelo de amenazas.
- [`ROADMAP.md`](ROADMAP.md) — fases y criterios de aceptación.
- [`CHANGELOG.md`](CHANGELOG.md) — historial de cambios.
