# NEXO

Asistente personal de conocimiento profesional, **local y modular**. NEXO ingiere la
documentación de cada cliente, la indexa con búsqueda léxica y semántica, construye una base de
conocimiento navegable (personas, equipos, responsabilidades, procesos y procedimientos) y
responde preguntas en español **siempre con citas verificables**. Indica qué está documentado,
qué falta y qué puede haber quedado desactualizado.

> Estado: **Fase 0 cerrada** (arquitectura aprobada). Todavía no hay código de la aplicación. Ver
> [`ROADMAP.md`](ROADMAP.md).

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

La instalación paso a paso se documentará en la Fase 1.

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
