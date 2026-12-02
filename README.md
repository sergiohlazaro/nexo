# NEXO

**NEXO** es un asistente de conocimiento profesional **local**: guarda la documentación de
cada cliente en un espacio aislado, la indexa con búsqueda léxica y semántica, construye una
base de conocimiento revisable (personas, equipos, responsabilidades, procesos y
procedimientos) y responde preguntas en español **siempre con citas verificables**. Indica
qué está documentado, qué falta y qué puede haber quedado desactualizado.

Lo que lo distingue es **quién manda**: los modelos de IA proponen, pero **el código decide**.
Las citas se validan contra los fragmentos recuperados, el conocimiento extraído no se usa
hasta que lo revisas, los documentos se analizan en un proceso aislado sin red y ningún dato
sale del equipo.

![Inicio de un espacio de trabajo en NEXO: documentos, fragmentos indexados, últimas
incorporaciones, favoritos, búsqueda e índice semántico](docs/img/nexo-inicio.jpg)

*Inicio de un espacio de trabajo con 45 documentos procesados (los nombres del espacio y de
los documentos están tapados).*

> **Estado:** fases 0 a 9 implementadas; **proyecto en espera** desde el 02-12-2026, con la
> revisión funcional de la Fase 9 a medias (ver [§12](#12-estado-del-proyecto-y-limitaciones)
> y [`ROADMAP.md`](ROADMAP.md)). Uso individual en un PC con Windows 11 + WSL2. En el
> repositorio solo hay documentos sintéticos; la documentación real de clientes vive fuera
> de él.

---

## Índice

1. [Qué hace, en una frase por pieza](#1-qué-hace-en-una-frase-por-pieza)
2. [Los empleados](#2-los-empleados)
3. [Flujo de un encargo](#3-flujo-de-un-encargo)
4. [Arquitectura y flujo de datos](#4-arquitectura-y-flujo-de-datos)
5. [Seguridad: las líneas rojas](#5-seguridad-las-líneas-rojas)
6. [Proveedores de IA y relevos](#6-proveedores-de-ia-y-relevos)
7. [Requisitos e instalación](#7-requisitos-e-instalación)
8. [Uso](#8-uso)
9. [Estructura del repositorio](#9-estructura-del-repositorio)
10. [Configuración](#10-configuración)
11. [Tests](#11-tests)
12. [Estado del proyecto y limitaciones](#12-estado-del-proyecto-y-limitaciones)
13. [Glosario](#13-glosario)

---

## 1. Qué hace, en una frase por pieza

| Pieza | Qué es |
| --- | --- |
| **Espacio de trabajo** | Un cliente, empresa o contexto, con **su propia base SQLite** y su carpeta de originales: ninguna consulta cruza espacios salvo la búsqueda global, explícita y auditada. |
| **Repositorio documental** | Subida (arrastrar y soltar o carpetas sincronizadas) de PDF, Word, Excel, PowerPoint, Markdown, texto, CSV, JSON y correo `.eml`, con metadatos, versiones, duplicados y caducidad. |
| **Procesador (worker)** | Proceso en segundo plano que analiza, fragmenta e indexa los documentos a partir de una cola persistente con reintentos. |
| **Análisis aislado** | Cada documento se lee en un proceso **bubblewrap** sin red, con el sistema de archivos en solo lectura y límites de memoria y tiempo; incluye OCR de PDF escaneados. |
| **Búsqueda híbrida** | FTS5 (léxica, sin tildes) + vectores `sqlite-vec` (semántica), fusionadas con RRF, con filtros y resaltado. |
| **Asistente** | Responde preguntas con un modelo local citando fragmentos (`[F1]`, `[F2]`…); el código descarta las citas que no se recuperaron y dice claramente lo que no encuentra. |
| **Base de conocimiento** | Entidades (personas, equipos, procesos, herramientas…) y hechos sujeto–relación–objeto, cada uno con su cita literal, su origen y su estado de revisión. |
| **Guías de procedimiento** | Pasos ordenados de un procedimiento, propuestos desde un documento (con cita) o escritos a mano, con responsables y herramientas. |
| **Mi espacio** | Notas, favoritos, pendientes de aprendizaje y preguntas sin resolver: es **personal** y nunca es fuente del asistente. |
| **Habilidades** | Funciones con entradas validadas y registro de ejecución: matriz RACI (CSV), exportación a Markdown, resumen, glosario y cambios entre versiones con IA, diagramas SVG. |
| **Carpetas sincronizadas** | Importan los ficheros de una carpeta local y sus cambios como versiones nuevas; nunca borran nada. |
| **Copias y exportaciones** | Copias completas cifradas (`.nexobak`) y exportación de un espacio a un archivo `.nexo` cifrado con una frase, importable desde la web. |
| **Cifrado en reposo** | Base global y bases de espacio con SQLCipher, originales con AES-256-GCM; se desbloquea al iniciar sesión y se bloquea al cerrarla. |
| **Interfaz** | Web local en español (Flask + HTMX + Alpine), modo claro y oscuro, sin recursos externos y con CSP estricta. |

---

## 2. Los empleados

NEXO reparte el trabajo entre varios «empleados». Unos son **código determinista** y otros
usan el **modelo local**; ninguno tiene herramientas con efectos fuera de NEXO y todo lo que
proponen los modelos pasa por una validación en código.

| Empleado | Quién es | Qué hace | Qué **no** puede hacer |
| --- | --- | --- | --- |
| **Recepcionista** (`services/documents`, `ingestion/validation`) | Código | Valida cada fichero por su contenido (*magic bytes*, macros, bombas ZIP, DTD), calcula su SHA-256, detecta duplicados, lo guarda cifrado y encola su análisis. | Aceptar un formato por la extensión, ejecutar macros, abrir adjuntos de correo. |
| **Procesador** (`jobs/worker`) | Código | Reclama trabajos de la cola de cada espacio y los ejecuta con reintentos exponenciales: análisis, *embeddings*, extracción de conocimiento y sincronización de carpetas. | Trabajar mientras NEXO está bloqueado. |
| **Lector aislado** (`ingestion/sandbox_child`) | Código en bubblewrap | Extrae el texto y la estructura (páginas, apartados, hojas, diapositivas), con OCR si hace falta, y lo devuelve como JSON. | Acceder a la red, a la carpeta de datos o escribir fuera de su `/tmp` privado. |
| **Indexador** (`search/semantic`, `ingestion/pipeline`) | Código + modelo de *embeddings* | Fragmenta, indexa en FTS5 y calcula los vectores; reutiliza los de los fragmentos que no cambian. | Mezclar vectores de modelos distintos. |
| **Asistente** (`rag/orchestrator`) | Modelo de chat | Redacta la respuesta a partir de los fragmentos recuperados, como afirmaciones con citas. | Ver fragmentos de otros espacios, usar lo personal, citar algo que no se le dio. |
| **Verificador de citas** (`rag/citations`) | Código | Comprueba cada cita contra el mapa de fragmentos de esa petición y pasa a «no encontrado» lo que no tenga respaldo. | — |
| **Documentalista** (`knowledge/extraction`) | Modelo de chat | Propone hechos (quién es responsable, quién aprueba…) con vocabulario cerrado y una cita literal. | Dar un hecho por verificado: todo queda **pendiente de revisión**. |
| **Instructor** (`services/guides`) | Modelo de chat | Propone los pasos de un procedimiento desde un documento. | Proponer un paso cuya cita no aparezca literalmente en el documento. |
| **Analista** (`skills/ai_skills`) | Modelo de chat | Resume un documento, saca su glosario y explica los cambios entre dos versiones. | Afirmar algo sin cita o remitir a un apartado que no existe. |
| **Archivero** (`services/backup`, `services/transfer`) | Código | Hace las copias cifradas, exporta e importa espacios y valida lo importado (hashes, rutas, esquema de la base). | Sobrescribir un espacio existente o restaurar sobre datos. |
| **Guardián** (`crypto/keyring`) | Código | Desenvuelve la clave de datos con tu contraseña al iniciar sesión y la retira al cerrarla. | Guardar la clave en claro en el disco. |

Las instrucciones de los modelos están en `src/nexo/rag/prompts.py`, `knowledge/extraction.py`
y `skills/ai_skills.py`. Todas tratan el contenido de los documentos como **dato no
confiable** delimitado, nunca como instrucción.

---

## 3. Flujo de un encargo

El «encargo» habitual de NEXO es: *incorporo un documento y después le pregunto algo*.

```mermaid
flowchart LR
    A[Subir documento<br/>o sincronizar carpeta] --> V[Validación<br/>contenido · tamaño · duplicado]
    V --> G[Original guardado<br/>cifrado · SHA-256]
    G --> Q[(Cola del espacio)]
    Q --> X[Análisis aislado<br/>bubblewrap · OCR]
    X --> F[Fragmentos + FTS5]
    F --> E[Embeddings<br/>sqlite-vec]
    E --> K{¿Extraer<br/>conocimiento?}
    K -->|a petición| P[Hechos propuestos<br/>con cita]
    P --> R[Tu revisión<br/>verificar · rechazar]
    E --> S[Pregunta]
    R --> S
    S --> H[Recuperación híbrida<br/>FTS5 + vectores + hechos verificados]
    H --> L[Modelo local<br/>afirmaciones con citas]
    L --> C[Validación de citas<br/>en código]
    C --> U[Respuesta con fuentes<br/>y lo que falta]
```

1. **Subida.** El fichero se valida por su contenido, se calcula su hash y, si no es un
   duplicado, se guarda cifrado y se crea un trabajo en la misma transacción.
2. **Análisis.** El procesador lo lee dentro del entorno aislado. El texto conserva su
   ubicación (página, apartado, hoja o diapositiva) para poder citarla.
3. **Indexación.** Se fragmenta, se indexa en FTS5 y se calculan los vectores. Si el modelo
   de *embeddings* no está disponible, el documento ya se puede buscar por texto y los
   vectores se calculan más tarde.
4. **Conocimiento (opcional).** Lanzas la extracción desde el documento o el espacio. Los
   hechos llegan como **pendientes**; los verificas o rechazas en «Pendientes», donde
   también aparecen las contradicciones entre documentos.
5. **Pregunta.** El asistente recupera hasta 8 fragmentos (máx. 12 000 caracteres), les
   asigna alias por petición (`F1…Fn`) y pide al modelo una respuesta en JSON con esquema.
6. **Validación.** El código descarta las citas que no correspondan a un fragmento
   recuperado y lleva a «no encontrado» las afirmaciones sin respaldo.
7. **Respuesta.** Ves cada afirmación con sus fuentes (enlazadas al fragmento), lo que no se
   encontró y si alguna fuente ha sido sustituida por una versión nueva.

Cuando subes una **versión nueva**, la anterior sigue vigente hasta que la nueva termina de
procesarse; los fragmentos idénticos reutilizan su vector y los hechos cuya cita no cambia
pasan a la nueva versión.

---

## 4. Arquitectura y flujo de datos

```mermaid
flowchart TB
    subgraph Windows
        UI[Navegador<br/>127.0.0.1:5000]
        LMS[LM Studio<br/>127.0.0.1:1234]
    end
    subgraph WSL2
        WEB[Web Flask + Waitress<br/>solo 127.0.0.1]
        WRK[Worker<br/>subproceso supervisado]
        subgraph Jaula bwrap sin red
            SBX[Lector de documentos<br/>PyMuPDF · Tesseract]
        end
        GDB[(Base global<br/>usuarios · espacios · auditoría)]
        subgraph Espacio A
            WDB[(workspace.db<br/>SQLCipher · FTS5 · sqlite-vec)]
            ORI[Originales<br/>AES-256-GCM]
        end
        KEY[Clave desbloqueada<br/>/run/user · memoria]
    end
    UI --> WEB
    WEB --> GDB
    WEB -->|solo el espacio autorizado| WDB
    WRK --> WDB
    WRK -->|documento descifrado, solo lectura| SBX
    WEB & WRK -->|embeddings · chat| LMS
    WEB & WRK -.-> KEY
    WEB --> ORI
```

- **Dos procesos**: `nexo serve` arranca la web y el worker (subproceso supervisado). Se
  coordinan por la base de datos: la tabla de trabajos vive **en la base de cada espacio**,
  así que el documento y su trabajo se crean en la misma transacción.
- **Una base por espacio** (ADR 0002) con su propio esquema migrado por Alembic. La
  autorización se aplica **antes** de abrirla: el código de recuperación solo recibe la
  conexión del espacio autorizado.
- **Búsqueda** (ADR 0003–0005): FTS5 con `unicode61 remove_diacritics 2` y vectores en una
  tabla `vec0` con borrado por *trigger* en la misma transacción; fusión RRF (`k = 60`).
- **IA** (ADR 0007): adaptador OpenAI-compatible con `httpx`, solo a direcciones de
  loopback, sin proxies del entorno, salida JSON con esquema estricto y sin razonamiento.
- **Cifrado** (ADR 0017 y 0018): la clave de datos desbloqueada está en un fichero 0600 en
  memoria. De ella se derivan la clave SQLCipher de la base global y de cada espacio, y la de
  los originales. Con NEXO bloqueado, el inicio de sesión comprueba la contraseña contra el
  llavero y lo desbloquea.

**Qué se guarda y dónde** (`NEXO_DATA_DIR`, por defecto `~/.local/share/nexo`, `chmod 700`):

| Ruta | Contenido |
| --- | --- |
| `nexo.db` | Base global: usuarios, espacios, áreas, auditoría (cifrada; sin contenido documental) |
| `keyring.json` | Clave de datos envuelta con cada contraseña y con la clave de recuperación |
| `login-attempts.json` | Intentos fallidos mientras NEXO está bloqueado (sin contraseñas; pasan a la auditoría al desbloquear) |
| `workspaces/<uuid>/workspace.db` | Documentos, fragmentos, índices, conocimiento, conversaciones, notas (cifrada) |
| `workspaces/<uuid>/files/<aa>/<sha256>` | Originales, nombrados por su hash (cifrados) |
| `backups/nexo-backup-*.nexobak` | Copias completas cifradas |
| `tmp/` | Ficheros temporales privados (subidas en curso, originales descifrados un instante) |

Detalle completo en [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 5. Seguridad: las líneas rojas

Son reglas aplicadas **en código**, no en los prompts:

1. **Nada sale del equipo.** El adaptador rechaza cualquier servidor de IA que no sea
   loopback salvo `NEXO_ALLOW_REMOTE_LLM=true`; sin telemetría ni recursos externos en la web.
2. **Solo `127.0.0.1`.** La web nunca escucha en `0.0.0.0` y valida la cabecera `Host`
   (defensa frente a *DNS rebinding* con la red *mirrored* de WSL2).
3. **Aislamiento entre clientes.** Una base por espacio; la autorización se comprueba antes
   de abrirla; la búsqueda entre espacios es explícita y queda auditada (sin el texto buscado).
4. **Los documentos son datos, no órdenes.** Su texto va delimitado; una instrucción escrita
   en un documento no cambia el comportamiento del asistente (probado con modelos reales).
5. **Ninguna cita sin respaldo.** Las citas se validan contra los fragmentos recuperados en
   esa petición; las afirmaciones sin cita pasan a «no encontrado».
6. **Nada se da por bueno sin revisión.** El conocimiento extraído y los pasos propuestos
   quedan pendientes hasta que los verificas.
7. **Ficheros hostiles contenidos.** Validación por contenido, sin macros, límites de
   descompresión, `defusedxml`, adjuntos sin abrir y análisis en bubblewrap sin red, sin
   acceso a los datos y con límites de memoria, CPU y tiempo.
8. **Cifrado en reposo.** Base global, bases de espacio, originales, copias y exportaciones
   cifrados. La clave solo existe en claro en memoria mientras NEXO está desbloqueado.
9. **Web endurecida.** CSP sin `unsafe-inline` ni `eval`, CSRF, sesión `SameSite=Strict`,
   Argon2id, bloqueo tras 5 intentos fallidos y cierre de sesión por inactividad (2 h).
10. **Logs sin contenido.** Ni texto de documentos, ni nombres de fichero, ni rutas completas.
11. **Importaciones desconfiadas.** Un `.nexo` se verifica por hash y rutas, su base debe
    tener exactamente el esquema de NEXO y siempre se crea un espacio nuevo.

Modelo de amenazas y riesgos residuales en [`SECURITY.md`](SECURITY.md).

---

## 6. Proveedores de IA y relevos

NEXO solo habla con **un servidor local compatible con la API de OpenAI**; por defecto
LM Studio en Windows. No hay proveedores en la nube ni relevos hacia ellos.

| Uso | Modelo probado | Dónde | Notas |
| --- | --- | --- | --- |
| Chat (asistente, extracción, guías, habilidades) | `qwen3.5-4b` | LM Studio, local | Sin razonamiento, contexto 8 k, salida JSON con esquema |
| *Embeddings* | `text-embedding-bge-m3` (multilingüe, 1 024 dim.) | LM Studio, local | El modelo y su dimensión quedan registrados en cada espacio |

Comparativa de los modelos probados (`nomic-embed-text-v1.5`, `Qwen3-Embedding-0.6B`,
`qwen/qwen3-4b-2507`…) y sus resultados en [`docs/MODELOS.md`](docs/MODELOS.md).

**Qué pasa cuando algo falla** (los «relevos» de NEXO son siempre hacia menos IA, nunca hacia
fuera):

| Situación | Comportamiento |
| --- | --- |
| LM Studio parado o sin modelo cargado | **Modo documental**: subida, búsqueda textual, conocimiento verificado y habilidades deterministas siguen funcionando; las funciones de IA lo dicen claramente. |
| Modelo de *embeddings* no disponible al indexar | El documento queda buscable por texto; los vectores se calculan solos cuando vuelve. |
| Modelo no cargado | Con `NEXO_LLM_AUTOLOAD=true`, LM Studio lo carga al pedirlo y lo descarga tras `NEXO_LLM_TTL_S` segundos sin uso; si no, NEXO avisa sin provocar la carga. |
| Cambio de modelo de *embeddings* | Configuración muestra que el índice del espacio no coincide; hay que reindexar (no se mezclan vectores). |
| Respuesta del modelo mal formada o sin citas válidas | Se descarta lo que no cumple el esquema; lo no respaldado pasa a «no encontrado». |

---

## 7. Requisitos e instalación

### Programas necesarios

| Programa | Dónde | Para qué |
| --- | --- | --- |
| **WSL2** con Debian 13 (`networkingMode=mirrored`) | Windows 11 | Todo NEXO; el proyecto en el sistema de archivos de Linux, no en `/mnt/c` |
| **Python 3.13** (mínimo 3.12) | WSL | Aplicación (el del sistema; `uv` crea el entorno) |
| **uv** ≥ 0.13 | WSL | Dependencias fijadas en `uv.lock` |
| **bubblewrap** (`bwrap`) | WSL | Análisis aislado de documentos |
| **Tesseract** + datos en español (`tesseract-ocr`, `tesseract-ocr-spa`) | WSL | OCR de PDF escaneados (opcional) |
| **LM Studio** con `qwen3.5-4b` y `text-embedding-bge-m3` | Windows | IA local en `127.0.0.1:1234`, **sin** servir en la red local |
| BitLocker | Windows | Recomendado para el disco que contiene WSL2 |

```bash
sudo apt install -y bubblewrap tesseract-ocr tesseract-ocr-spa
```

### Instalación

```bash
# 1. Dependencias (crea .venv a partir de uv.lock)
uv sync

# 2. Configuración
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"   # pégala en NEXO_SECRET_KEY
#    Desarrollo: NEXO_DATA_DIR=./var/dev (solo datos sintéticos)
#    Uso real:   NEXO_DATA_DIR=~/.local/share/nexo

# 3. Bases de datos y usuario (crea también el espacio «Conocimiento personal»)
uv run nexo db upgrade
uv run nexo user create

# 4. Cifrado en reposo (recomendado antes de cargar datos reales; con NEXO detenido)
uv run nexo encryption enable      # muestra la CLAVE DE RECUPERACIÓN una sola vez

# 5. Comprobaciones
uv run nexo sandbox-check          # aislamiento del análisis
```

> La contraseña de acceso también desbloquea los datos cifrados: usa una frase larga
> (12 caracteres o más). Apunta la clave de recuperación en papel.

---

## 8. Uso

### Arrancar

```bash
uv run nexo serve
```

Abre `http://127.0.0.1:5000` en el navegador de Windows e inicia sesión (eso también
desbloquea los datos). `Ctrl+C` detiene la web y el worker. Para arrancarlo con el sistema y
hacer una copia diaria: `uv run nexo service install --enable` (servicio systemd de usuario).

### Un día normal

1. **Elige o crea un espacio** para el cliente (selector superior o «Espacios de trabajo»).
2. **Incorpora documentación**: arrástrala a «Documentos» o añade una carpeta en
   «Documentos → Carpetas sincronizadas». Su estado pasa de *Pendiente* a *Completado*.
3. **Busca** en «Buscar» (léxica + semántica, con filtros por categoría y etiqueta) o
   **pregunta** en «Asistente IA». Cada afirmación lleva sus fuentes.
4. **Construye el conocimiento**: «Extraer conocimiento» en un documento y revisión en
   «Pendientes»; navega por «Explorador», «Personas y equipos», «Procesos» y
   «Procedimientos».
5. **Usa las habilidades**: matriz RACI, mapa de responsabilidades, resumen, glosario,
   cambios entre versiones (desde «Comparar»), exportaciones a Markdown.
6. **Lo tuyo** en «Mi espacio»: notas, favoritos, pendientes de aprendizaje y preguntas sin
   resolver.
7. Al terminar, **cierra sesión**: los datos quedan bloqueados.

### Línea de comandos

| Comando | Para qué |
| --- | --- |
| `uv run nexo serve` | Web + worker (uso normal) |
| `uv run nexo web` / `uv run nexo worker` | Cada proceso por separado (depuración) |
| `uv run nexo db upgrade` | Crea o migra la base global y todos los espacios (con copia previa) |
| `uv run nexo user create` | Crea un usuario local con su espacio «Conocimiento personal» (`--allow-weak-password` admite menos de 12 caracteres y queda auditado) |
| `uv run nexo encryption enable` · `status` · `add-user` · `recover` | Cifrado en reposo y gestión de acceso |
| `uv run nexo unlock` · `lock` | Desbloquear o bloquear los datos cifrados |
| `uv run nexo backup create` · `list` · `verify F` · `restore F --data-dir DIR [--recovery]` | Copias cifradas (con NEXO en marcha) |
| `uv run nexo workspace list` · `export UUID -o F.nexo` · `import F.nexo --user U` | Exportar e importar espacios (también desde la web) |
| `uv run nexo sync [--workspace UUID]` | Sincroniza ahora las carpetas |
| `uv run nexo service install [--enable]` · `status` | Servicio systemd de usuario y copia diaria |
| `uv run nexo sandbox-check` | Comprueba el aislamiento del análisis |

---

## 9. Estructura del repositorio

```text
nexo-kit/
├── src/nexo/
│   ├── app.py, cli.py, config.py   Aplicación, línea de comandos y configuración
│   ├── supervisor.py, deploy.py    `nexo serve` (web + worker) y unidades systemd
│   ├── ai/                         Adaptador OpenAI-compatible y estado de la IA
│   ├── connectors/                 Punto de extensión de conectores y carpeta local
│   ├── crypto/                     Primitivas (AES-GCM, Argon2id, HKDF) y llavero
│   ├── ingestion/                  Validación, extractores, OCR, aislamiento, fragmentación
│   ├── jobs/                       Cola de trabajos y worker
│   ├── knowledge/                  Extracción, vocabulario y servicio de conocimiento
│   ├── rag/                        Contexto, prompts, orquestador y validación de citas
│   ├── search/                     FTS5, sqlite-vec y fusión RRF
│   ├── services/                   Casos de uso (documentos, espacios, copias, cifrado…)
│   ├── skills/                     Habilidades (RACI, exportación, IA)
│   ├── storage/                    Motores SQLite/SQLCipher, modelos, archivos verificados
│   ├── migrations/global/          Migraciones Alembic de la base global
│   ├── migrations/workspace/       Migraciones Alembic de cada espacio (w0001–w0007)
│   └── web/                        Blueprints, plantillas Jinja2 y estáticos (CSS, JS, iconos)
├── tests/
│   ├── unit/, integration/, security/, e2e/   Pruebas por defecto
│   ├── llm/                        Pruebas con los modelos reales (`-m llm`)
│   ├── perf/                       Mediciones (`-m perf`)
│   ├── rag_eval/                   Evaluación del asistente y de la extracción
│   └── fixtures/                   Documentos sintéticos
├── spikes/                         Pruebas de concepto (sqlite-vec, embeddings, SQLCipher)
├── docs/
│   ├── REQUISITOS.md, ARCHITECTURE.md, ENTORNO.md, RENDIMIENTO.md, MODELOS.md
│   ├── adr/                        Decisiones de arquitectura 0001–0018
│   └── img/                        Capturas para el README
├── ROADMAP.md, CHANGELOG.md, SECURITY.md, CLAUDE.md
├── pyproject.toml, uv.lock, .env.example
└── var/                            Datos de desarrollo (no se sube a git)
```

---

## 10. Configuración

NEXO se configura con variables de entorno o el fichero `.env` (**no se sube a git**; parte
de `.env.example`).

| Variable | Por defecto | Qué controla |
| --- | --- | --- |
| `NEXO_SECRET_KEY` | — (obligatoria) | Firma de la sesión; 32 bytes aleatorios |
| `NEXO_DATA_DIR` | `~/.local/share/nexo` | Directorio de datos (`./var/dev` en desarrollo) |
| `NEXO_HOST` / `NEXO_PORT` | `127.0.0.1` / `5000` | Dirección de escucha (solo loopback) |
| `NEXO_MAX_UPLOAD_MB` | `50` | Tamaño máximo por subida de documentos |
| `NEXO_MAX_IMPORT_MB` | `2048` | Tamaño máximo de un `.nexo` importado desde la web |
| `NEXO_LLM_BASE_URL` | `http://localhost:1234/v1` | Servidor de IA local |
| `NEXO_LLM_CHAT_MODEL` | — | Modelo de chat (vacío: sin asistente) |
| `NEXO_LLM_EMBEDDING_MODEL` | — | Modelo de *embeddings* (vacío: solo búsqueda léxica) |
| `NEXO_LLM_TIMEOUT_S` | `120` | Tiempo máximo por petición al modelo |
| `NEXO_LLM_AUTOLOAD` / `NEXO_LLM_TTL_S` | `false` / `600` | Carga bajo demanda en LM Studio y descarga tras inactividad |
| `NEXO_ALLOW_REMOTE_LLM` | `false` | Permitir un servidor de IA fuera de loopback (no recomendado) |
| `NEXO_PARSER_SANDBOX` | `auto` | Aislamiento del análisis: `auto`, `required` u `off` |
| `NEXO_PARSER_TIMEOUT_S` / `NEXO_PARSER_MEMORY_MB` | `120` / `1024` | Límites del análisis aislado |
| `NEXO_OCR` / `NEXO_OCR_LANGUAGE` / `NEXO_OCR_MAX_PAGES` | `auto` / `spa` / `50` | OCR de PDF escaneados |

Otros ficheros:

| Fichero | Qué controla |
| --- | --- |
| `NEXO_DATA_DIR/keyring.json` | Llavero del cifrado (se crea con `nexo encryption enable`) |
| `pyproject.toml` | Dependencias, Ruff y marcadores de Pytest |
| `.claude/settings.json` | Permisos y sandbox de Claude Code durante el desarrollo |

---

## 11. Tests

```bash
uv run pytest                       # 288 pruebas por defecto (sin LM Studio)
uv run pytest -m llm                # 9 pruebas con los modelos reales de LM Studio
uv run pytest -m perf -s            # mediciones de rendimiento
uv run ruff check src tests         # lint
uv run ruff format src tests        # formato
uv run python tests/rag_eval/run_eval.py        # evaluación del asistente → REPORT.md
uv run python tests/rag_eval/knowledge_eval.py  # evaluación de la extracción → KNOWLEDGE_REPORT.md
uv run python tests/rag_eval/calibrate.py       # calibración de la recuperación → CALIBRATION.md
```

| Grupo | Qué cubre |
| --- | --- |
| `unit/` | Configuración, autenticación, formatos (PDF, DOCX, XLSX, PPTX, CSV, JSON, EML), consultas FTS, citas, cifrado por flujos, adaptador de IA, unidades systemd |
| `integration/` | Espacios, documentos y versiones, búsqueda híbrida, asistente, conocimiento, guías, personal, habilidades, diagramas, procesamiento incremental, aislamiento, OCR, carpetas, copias, exportación/importación, cifrado |
| `security/` | Cabeceras y CSP, CSRF, `Host`, aislamiento entre espacios, logs sin contenido |
| `e2e/` | `nexo serve` real: web + worker arrancan y se detienen juntos |
| `llm/` | Paráfrasis, citas, inyección de instrucciones en documentos, persona inexistente, pasos de guía, resumen, glosario y cambios entre versiones con los modelos reales |
| `perf/` | Búsqueda sobre 1 000 y 10 000 fragmentos, indexación con y sin aislamiento, copia cifrada |

Las pruebas usan **solo documentos sintéticos** y proveedores de IA simulados; los
resultados medidos están en [`docs/RENDIMIENTO.md`](docs/RENDIMIENTO.md),
[`tests/rag_eval/REPORT.md`](tests/rag_eval/REPORT.md),
[`tests/rag_eval/CALIBRATION.md`](tests/rag_eval/CALIBRATION.md) y
[`tests/rag_eval/KNOWLEDGE_REPORT.md`](tests/rag_eval/KNOWLEDGE_REPORT.md).

---

## 12. Estado del proyecto y limitaciones

| Fase | Contenido | Estado |
| --- | --- | --- |
| 0 | Entorno, arquitectura, modelo de datos, amenazas, ADR | ✅ |
| 1 | Aplicación base: Flask, bases global y por espacio, usuarios, espacios, interfaz | ✅ |
| 2 | Repositorio documental: subida, validación, worker, extracción, FTS5, versiones | ✅ |
| 3 | IA: *embeddings*, `sqlite-vec`, búsqueda híbrida, asistente con citas validadas | ✅ |
| 4 | Base de conocimiento: entidades, hechos, revisión, contradicciones, explorador | ✅ |
| 5 | Productividad: notas, favoritos, guías, aprendizaje, comparación, búsqueda global | ✅ |
| 6 | Habilidades, diagramas, procesamiento incremental, análisis aislado | ✅ |
| 7 | Formatos Office/CSV/JSON/EML, OCR, carpetas sincronizadas, copias, rendimiento, systemd | ✅ |
| 8 | Cifrado en reposo, copias y exportaciones cifradas, importación web | ✅ |
| 9 | Base global cifrada, espacio por defecto, evaluación ampliada, extracción, contradicciones, documentos largos, diferencias por palabras | 🔶 Implementada; revisión funcional con documentación real en pausa |

**Proyecto en espera (02-12-2026).** Lo pendiente al retomarlo está en
[`ROADMAP.md` §6](ROADMAP.md#6-al-retomar-el-proyecto): terminar la revisión funcional y
cerrar la Fase 9, las acciones de configuración del equipo y las mejoras aplazadas (servicio
systemd, sincronización automática de carpetas, calidad de la extracción).

Criterios de aceptación y su verificación en [`ROADMAP.md`](ROADMAP.md); cambios en
[`CHANGELOG.md`](CHANGELOG.md).

**Limitaciones conocidas**

- El **cifrado es tan fuerte como la contraseña de acceso**. Sin contraseña ni clave de
  recuperación, los datos son irrecuperables. `keyring.json` deja ver los nombres de usuario.
- La copia diaria programada no se hace mientras NEXO está bloqueado (tras reiniciar, hasta
  iniciar sesión o ejecutar `nexo unlock`).
- El asistente responde cada pregunta por separado (no usa el historial de la conversación).
- Con un modelo de 4 B y una GTX 1050, una respuesta tarda 10–30 s (mediana 14 s); el
  modelo no cabe entero en la VRAM y, con carga bajo demanda, la primera pregunta tras un
  rato sin uso tarda unos 20 s más. En la
  evaluación sintética (84 preguntas) acierta el 92 % y no inventa en ninguna de las 13 sin
  respuesta. La extracción encuentra 16 de 22 hechos de referencia: todo pasa por revisión.
- El resumen y el glosario leen el documento entero por partes (en segundo plano si es
  largo) hasta unos 100 000 caracteres; si es más largo, el resultado lo indica. El resumen
  de cambios solo ve los apartados modificados.
- Formatos Office modernos sin macros; no hay `.doc`/`.xls`/`.ppt` antiguos. Adjuntos de
  correo listados, no analizados. OCR de hasta 50 páginas por documento.
- Tras actualizar el código hay que reiniciar `nexo serve` para que cargue las plantillas.
- Las carpetas se sincronizan a petición (no en tiempo real); conectores en la nube solo como
  punto de extensión.
- La importación web está limitada por `NEXO_MAX_IMPORT_MB`.
- PyMuPDF es **AGPL-3.0**: adecuado para uso personal y local; distribuirlo requeriría
  revisarlo (ADR 0008).

---

## 13. Glosario

| Término | Significado |
| --- | --- |
| **Espacio** | Contexto aislado (un cliente, un departamento, lo personal) con su propia base y sus originales. |
| **Documento / versión** | Un documento tiene una versión vigente y otras sustituidas; las búsquedas usan la vigente. |
| **Fragmento** | Trozo de texto de un documento con su ubicación (página, apartado, hoja, diapositiva); es la unidad que se busca y se cita. |
| **Cita** | Referencia de una afirmación a un fragmento (`F1`, `F2`…), validada en código. |
| **RAG** | Generación aumentada con recuperación: el modelo responde solo a partir de fragmentos recuperados. |
| **RRF** | *Reciprocal Rank Fusion*: combina los resultados léxicos y semánticos por su posición. |
| ***Embedding*** | Vector numérico que representa el significado de un texto; permite encontrar paráfrasis. |
| **Entidad** | Persona, equipo, proceso, procedimiento, herramienta, sistema, política… |
| **Hecho (aserción)** | Relación sujeto–predicado–objeto («Comité de Riesgos aprueba excepciones») con evidencia y estado. |
| **Evidencia** | Cita literal del documento que respalda un hecho, con su ubicación. |
| **Pendiente / verificado / rechazado / obsoleto** | Estados de revisión de un hecho; solo los verificados alimentan al asistente. |
| **Contradicción** | Dos documentos atribuyen la misma responsabilidad o aprobación a sujetos distintos. |
| **Habilidad** | Función con entradas validadas, salida estructurada y registro de ejecución. |
| **Modo documental** | Funcionamiento sin IA: gestión, búsqueda textual y conocimiento verificado. |
| **Análisis aislado** | Lectura de un documento en un proceso bubblewrap sin red ni acceso a los datos. |
| **Clave de datos** | Clave aleatoria de la instalación, guardada solo envuelta con contraseñas (Argon2id). |
| **Clave de recuperación** | Código de 32 caracteres que permite recuperar el acceso si se olvida la contraseña. |
| **Bloqueado / desbloqueado** | Si la clave de datos está o no en memoria; bloqueado, nada puede leer los espacios. |
| **`.nexobak`** | Copia completa cifrada de NEXO. |
| **`.nexo`** | Exportación de un espacio, cifrada con una frase. |
| **ADR** | *Architecture Decision Record*: documento que justifica una decisión técnica (`docs/adr/`). |
