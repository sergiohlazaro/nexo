# Arquitectura de NEXO

Estado: **aprobada en la Fase 0 (27-11-2026).** Las decisiones se justifican en
[`docs/adr/`](adr/). Este documento describe el MVP (fases 1–3) en detalle y las fases 4–7 a
nivel de componentes.

## 1. Visión general

NEXO es un **monolito modular** en Python que se ejecuta como dos procesos locales:

- **Web** (Flask sobre Waitress, `127.0.0.1`): interfaz, autenticación, consultas y RAG.
- **Worker**: procesa trabajos persistentes (extracción, fragmentación, indexación,
  embeddings y, en la Fase 4, extracción de conocimiento).

Ambos comparten el mismo código y el mismo directorio de datos. La IA es un servicio externo
**local** (LM Studio en Windows) al que se accede por una API compatible con OpenAI. Si no está
disponible, NEXO sigue funcionando en **modo documental**.

```mermaid
flowchart LR
    subgraph Windows
        B[Navegador]
        LMS["LM Studio<br/>localhost:1234"]
    end
    subgraph WSL2["WSL2 (Debian)"]
        subgraph Web["Proceso web (Waitress 127.0.0.1)"]
            R[Rutas / blueprints]
            AUTH[Autenticación y<br/>autorización de espacio]
            SVC[Servicios de aplicación]
        end
        subgraph Worker["Proceso worker"]
            JR[Ejecutor de trabajos]
        end
        subgraph Core["Núcleo compartido (paquete nexo)"]
            WS[WorkspaceStore<br/>abre la base de un espacio]
            ING[Ingesta:<br/>validación, extracción, fragmentación]
            IDX[Índices:<br/>FTS5 + sqlite-vec]
            RET[Recuperación híbrida + RRF]
            RAG[Orquestador RAG +<br/>validador de citas]
            KNW[Conocimiento:<br/>entidades y aserciones]
            AI[Adaptador OpenAI-compatible<br/>LLMProvider / EmbeddingProvider]
        end
        subgraph Data["NEXO_DATA_DIR"]
            GDB[(nexo.db<br/>base global)]
            WDB[(workspaces/&lt;id&gt;/workspace.db)]
            FS[/workspaces/&lt;id&gt;/files/]
        end
    end
    B -- HTTP loopback --> R
    R --> AUTH --> SVC
    SVC --> WS & RET & RAG & KNW
    JR --> WS & ING & IDX & KNW
    RAG --> RET --> IDX
    RAG --> AI
    IDX --> AI
    AI -- HTTP loopback --> LMS
    AUTH --> GDB
    WS --> WDB
    ING --> FS
```

## 2. Componentes y responsabilidades

| Componente | Responsabilidad | No hace |
|---|---|---|
| **Rutas (blueprints)** | Validar entrada HTTP, invocar servicios, renderizar plantillas. Finas | Lógica de negocio, SQL |
| **Autenticación** | Login local (Argon2), sesión, CSRF, cabeceras, comprobación de `Host` | — |
| **Autorización de espacio** (`WorkspaceAccess`) | Resolver el espacio de la URL, comprobar pertenencia y estado (activo/archivado), devolver un `WorkspaceHandle` | Abrir rutas arbitrarias |
| **WorkspaceStore** | Construir la ruta de la base **a partir del UUID validado**, abrir el engine (caché LRU), aplicar PRAGMA, cargar `sqlite-vec`, comprobar la versión del esquema | Decidir permisos |
| **Servicios de aplicación** | Casos de uso: espacios, documentos, búsqueda, asistente, conocimiento, revisión | Conocer el proveedor de IA concreto |
| **Repositorios** | SQL parametrizado con SQLAlchemy 2 sobre la sesión de un `WorkspaceHandle` o de la base global | — |
| **Ingesta** | Validación por magic bytes, límites, almacenamiento por hash, extracción por formato (`Extractor`), estructura, fragmentación | Ejecutarse dentro de una petición HTTP |
| **Índices** | Mantener FTS5 (y trigram opcional) y `sqlite-vec` sincronizados con los fragmentos | — |
| **Recuperación** | Búsqueda léxica, semántica y estructurada en **un** espacio; fusión RRF | Recibir más de un espacio (salvo el servicio transversal explícito) |
| **Orquestador RAG** | Construir contexto delimitado con alias, llamar al LLM con salida estructurada, validar citas, componer respuesta con advertencias | Dar herramientas al LLM |
| **Conocimiento** (Fase 4) | Entidades, aserciones con procedencia, propuestas, conflictos, revisión | Convertir lo inferido en confirmado |
| **Adaptador IA** | Cliente HTTP OpenAI-compatible, restricción a loopback, timeouts, salud, manejo de modelos de razonamiento, registro del modelo de embeddings por espacio | Lógica de dominio |
| **Worker** | Reclamar trabajos con *lease*, ejecutarlos, reintentar con espera exponencial, recuperar trabajos huérfanos | Servir HTTP |
| **Supervisor** (`nexo serve`) | Arrancar web y worker con un solo comando, reiniciar el worker si cae, parar ambos limpiamente | — |
| **Auditoría** | Registrar eventos de seguridad en la base global, sin contenido documental | — |

### Agentes (Fase 6)

Los "agentes" de los requisitos son **servicios Python con llamadas acotadas al LLM**, no
procesos autónomos: entradas validadas, salida JSON con esquema, sin herramientas con efectos
laterales y cada resultado como **propuesta** sujeta a revisión. Se implementan como
`Skill` (nombre, descripción, esquema de entrada y salida, permisos, registro de ejecución).

## 3. Estructura del repositorio propuesta

```text
nexo/                          # raíz del repositorio
├── pyproject.toml             # dependencias fijadas, Ruff, Pytest, entry point `nexo`
├── uv.lock
├── .python-version            # 3.13
├── .env.example
├── CLAUDE.md  README.md  SECURITY.md  ROADMAP.md  CHANGELOG.md
├── docs/
│   ├── REQUISITOS.md  ARCHITECTURE.md  ENTORNO.md
│   ├── adr/NNNN-titulo.md
│   └── prompts/
├── src/nexo/
│   ├── __init__.py            # create_app()
│   ├── __main__.py            # python -m nexo
│   ├── cli.py                 # serve | web | worker | db | user
│   ├── config.py              # carga y valida .env (tipos, loopback, rutas)
│   ├── web/
│   │   ├── security.py        # cabeceras, CSP, Host, CSRF
│   │   ├── auth/  workspaces/  documents/  search/  assistant/  knowledge/  admin/
│   │   │                      # un blueprint por módulo: routes.py + forms.py
│   │   ├── templates/         # Jinja2: base, componentes, páginas, errores
│   │   └── static/
│   │       ├── css/           # tokens.css, base.css, components.css
│   │       ├── js/            # app.js (sin inline)
│   │       └── vendor/        # htmx, alpine (build CSP), iconos SVG; versión y SHA-256 anotados
│   ├── domain/                # entidades y enumeraciones puras (sin Flask ni SQL)
│   ├── services/              # casos de uso
│   ├── storage/
│   │   ├── global_db/         # modelos y repositorios de la base global
│   │   ├── workspace_db/      # modelos y repositorios de la base de espacio
│   │   ├── workspace_store.py
│   │   └── files.py           # almacenamiento por hash, permisos 0600/0700
│   ├── ingestion/
│   │   ├── validation.py      # magic bytes, tamaños, ZIP bomb
│   │   ├── extractors/        # text.py, markdown.py, pdf.py, docx.py
│   │   └── chunking.py
│   ├── search/                # lexical.py, semantic.py, structured.py, fusion.py
│   ├── rag/                   # context.py, prompts.py, citations.py, orchestrator.py
│   ├── knowledge/             # Fase 4
│   ├── ai/                    # provider.py (interfaces), openai_compat.py, health.py
│   ├── jobs/                  # queue.py, worker.py, handlers.py
│   └── supervisor.py
├── src/nexo/migrations/       # dentro del paquete para que se instalen con él (Fase 1)
│   ├── global/                # entorno Alembic de la base global
│   └── workspace/             # entorno Alembic de la plantilla de espacio
├── tests/
│   ├── unit/  integration/  security/  e2e/
│   ├── rag_eval/              # preguntas de referencia y documentos sintéticos (Fase 3)
│   └── fixtures/              # SOLO documentos sintéticos
├── spikes/                    # pruebas de concepto desechables (no se importan)
└── var/                       # ignorado por Git; var/dev = datos de desarrollo
```

Se usa diseño `src/` para que las pruebas importen el paquete instalado y no el directorio.

### Directorio de datos (`NEXO_DATA_DIR`)

```text
NEXO_DATA_DIR/                 # 0700
├── nexo.db                    # base global
├── workspaces/
│   └── <uuid>/                # 0700
│       ├── workspace.db       # base del espacio
│       └── files/<aa>/<sha256>   # originales, nombre = hash; 0600
├── logs/                      # sin contenido documental
└── backups/                   # Fase 7
```

El nombre que da el usuario a un fichero solo se guarda como metadato; **nunca** forma parte de
una ruta del disco.

## 4. Flujo de ingesta

```mermaid
sequenceDiagram
    actor U as Usuario
    participant W as Web
    participant A as WorkspaceAccess
    participant V as Validación
    participant F as Ficheros
    participant D as workspace.db
    participant K as Worker
    participant AI as LM Studio

    U->>W: POST /w/{ws}/documents (multipart + CSRF)
    W->>A: authorize(user, ws, "write")
    A-->>W: WorkspaceHandle
    W->>V: tamaño ≤ límite, magic bytes, tipo permitido, ZIP ratio
    alt rechazado
        V-->>W: error en español (sin ruta ni contenido)
    end
    W->>F: escribir en temporal, SHA-256, mover a files/aa/sha256
    W->>D: ¿existe sha256? → duplicado
    W->>D: BEGIN; INSERT document(+version, status=pending); INSERT job(process_document); COMMIT
    W-->>U: 202 + fila con estado "Pendiente" (HTMX sondea)
    K->>D: reclamar job (UPDATE … RETURNING, lease)
    K->>F: leer original
    K->>K: extraer texto con página/apartado → estructura → fragmentos
    K->>D: BEGIN; borrar fragmentos previos de la versión; INSERT chunks (+FTS por trigger); COMMIT → ya buscable por texto
    opt IA disponible y modelo de embeddings registrado en el espacio
        K->>AI: POST /v1/embeddings (lotes)
        K->>D: INSERT chunk_vec; status=completed
    end
    alt IA no disponible
        K->>D: status=completed_with_warnings; job embed_document pendiente con reintento
    end
    alt excepción
        K->>D: attempts+1; run_after = ahora + backoff; error saneado; tras N intentos status=error
    end
```

Puntos clave:

- La base del espacio guarda **documento y trabajo en la misma transacción** (ADR 0006).
- El procesamiento es **idempotente**: reprocesar una versión borra y recrea sus fragmentos.
- Los fragmentos son coherentes con la estructura (apartados de Markdown/DOCX, páginas de PDF)
  y conservan `page`, `section_path` y desplazamientos cuando son fiables; si no, quedan vacíos.
- Un documento queda buscable por texto aunque no haya IA; los embeddings se completan después.

## 5. Flujo RAG

```mermaid
sequenceDiagram
    actor U as Usuario
    participant W as Ruta /w/{ws}/assistant
    participant A as WorkspaceAccess
    participant R as Recuperación
    participant C as Constructor de contexto
    participant L as LLMProvider
    participant V as Validador de citas
    participant D as workspace.db

    U->>W: pregunta (CSRF)
    W->>A: ① authorize(user, ws, "read")
    A-->>W: WorkspaceHandle (solo esa base)
    W->>R: search(handle, pregunta)
    R->>D: FTS5 BM25 (versiones vigentes)
    R->>D: sqlite-vec KNN (si hay IA)
    R->>D: estructurada (Fase 4)
    R-->>W: candidatos fusionados con RRF (top-k)
    W->>C: build(candidatos)
    C-->>W: contexto delimitado + mapa alias→chunk_id (F1…Fn)
    alt sin evidencia suficiente
        W-->>U: "No he encontrado documentación…" (sin llamar al LLM)
    end
    W->>L: chat (system fijo + contexto como datos + pregunta), JSON con esquema
    L-->>W: {afirmaciones:[{texto, citas:[F2,F5]}], faltantes:[…]}
    W->>V: ② validate(salida, mapa_alias)
    V-->>W: citas válidas, afirmaciones sin respaldo marcadas, advertencias
    W->>D: guardar conversación, mensaje y citas (chunk_id reales)
    W-->>U: respuesta + evidencias + advertencias + "información no disponible"
```

- **① Autorización (antes de recuperar).** Ocurre en `WorkspaceAccess.authorize`, invocado
  desde la ruta antes de cualquier consulta. El servicio de recuperación **solo recibe un
  `WorkspaceHandle`** ligado a la base de ese espacio, por lo que no puede leer otro espacio
  aunque tuviera un fallo en un filtro. No existe "filtrar después".
- **② Validación de citas (después de generar, antes de mostrar).** `CitationValidator`
  comprueba que cada alias citado existe en el mapa construido a partir de los fragmentos
  recuperados en **esta** petición con **este** handle. Los alias desconocidos se eliminan y la
  afirmación pasa a "sin respaldo". Las afirmaciones sin ninguna cita válida se muestran como
  no fundamentadas o se descartan, según configuración. Si el modelo aporta una cita textual,
  se comprueba que aparece (normalizada) en el fragmento.
- El LLM ve alias cortos (`F1`…`Fn`), no IDs internos: reduce invenciones y no expone
  identificadores.
- Las versiones sustituidas se excluyen de la recuperación por defecto y, si aparecen por
  petición expresa, se etiquetan como tales.
- Contradicciones (Fase 4): el orquestador consulta los conflictos registrados entre las
  aserciones vinculadas a los fragmentos usados y los muestra como advertencia.

### Búsqueda transversal (implementada en la Fase 5)

Servicio separado `CrossWorkspaceSearch`: recibe la lista de espacios **autorizados
explícitamente** por el usuario en esa consulta, abre cada handle, busca por separado, fusiona
con RRF etiquetando el espacio de cada resultado y registra un evento de auditoría (número de
espacios y resultados, nunca el texto buscado). Nunca se usa desde el asistente.
Implementación: `web/global_search.py`, ruta `/buscar-global`.

## 6. Modelo de datos

### 6.1. Base global (`nexo.db`)

```mermaid
erDiagram
    USER ||--o{ WORKSPACE_MEMBERSHIP : tiene
    WORKSPACE ||--o{ WORKSPACE_MEMBERSHIP : concede
    USER ||--o{ AUDIT_EVENT : genera
    WORKSPACE ||--o{ AUDIT_EVENT : afecta
    AREA ||--o{ WORKSPACE : agrupa

    USER {
        int id PK
        text username UK
        text password_hash "Argon2id"
        bool is_active
        datetime created_at
        datetime last_login_at
    }
    WORKSPACE {
        int id PK
        text uuid UK "nombre del directorio"
        text name
        text description
        int area_id FK
        text status "active|archived|deleted"
        int schema_version "revisión Alembic aplicada"
        datetime created_at
        datetime archived_at
        datetime deleted_at
    }
    AREA {
        int id PK
        text name UK
    }
    WORKSPACE_MEMBERSHIP {
        int user_id FK
        int workspace_id FK
        text role "owner|reader"
    }
    AUDIT_EVENT {
        int id PK
        datetime at
        int user_id FK
        int workspace_id FK
        text action "login_ok, login_fail, ws_delete, cross_search…"
        text outcome
        text detail_json "sin contenido documental"
    }
```

Aunque el uso es individual, `WORKSPACE_MEMBERSHIP` se mantiene: es el punto donde se evalúa la
autorización y cuesta muy poco.

### 6.2. Base por espacio (`workspace.db`)

```mermaid
erDiagram
    DOCUMENT ||--|{ DOCUMENT_VERSION : tiene
    DOCUMENT_VERSION ||--o{ CHUNK : fragmenta
    DOCUMENT_VERSION ||--o| DOCUMENT_VERSION : sustituye_a
    CATEGORY ||--o{ DOCUMENT : clasifica
    DOCUMENT ||--o{ DOCUMENT_TAG : etiqueta
    TAG ||--o{ DOCUMENT_TAG : ""
    CHUNK ||--|| CHUNK_FTS : "índice léxico (virtual)"
    CHUNK ||--o| CHUNK_VEC : "vector (virtual)"
    JOB }o--|| DOCUMENT_VERSION : procesa

    ENTITY ||--o{ ASSERTION : sujeto
    ENTITY ||--o{ ASSERTION : objeto
    ASSERTION ||--o{ EVIDENCE : respaldada_por
    CHUNK ||--o{ EVIDENCE : ""
    ASSERTION ||--o{ CONFLICT : ""
    ENTITY ||--o{ PROCEDURE_STEP : "procedimiento"
    PROCEDURE_STEP ||--o{ EVIDENCE : ""
    REVIEW_ITEM }o--o| ASSERTION : revisa

    CONVERSATION ||--o{ MESSAGE : contiene
    MESSAGE ||--o{ CITATION : cita
    CHUNK ||--o{ CITATION : ""
    MESSAGE ||--o{ FEEDBACK : recibe
    PERSONAL_NOTE }o--o| ENTITY : sobre

    WORKSPACE_META {
        text key PK "schema, embedding_model, embedding_dim, created_at"
        text value
    }
    DOCUMENT {
        int id PK
        text title
        int category_id FK
        text owner_department
        text confidentiality
        int current_version_id FK
        datetime deleted_at "borrado lógico"
    }
    DOCUMENT_VERSION {
        int id PK
        int document_id FK
        text original_filename "solo metadato"
        text mime_type
        text sha256 UK
        int size_bytes
        text version_label
        date document_date
        date valid_from
        date valid_until
        int supersedes_id FK
        text status "pending|processing|completed|completed_with_warnings|error"
        text status_detail "saneado"
        int chunk_count
        datetime created_at
    }
    CHUNK {
        int id PK "rowid compartido con FTS y vec"
        int version_id FK
        int ordinal
        text text
        int page "nulo si no es fiable"
        text section_path "Título > Subtítulo"
        int char_start
        int char_end
        int token_count
    }
    CHUNK_FTS {
        int rowid "= chunk.id"
        text text
        text section_path
    }
    CHUNK_VEC {
        int rowid "= chunk.id"
        blob embedding "float[dim]"
    }
    JOB {
        int id PK
        text kind "process_document|embed_document|extract_knowledge"
        int target_id
        text status "pending|running|done|failed|cancelled"
        int attempts
        int max_attempts
        datetime run_after
        datetime lease_until
        text last_error "saneado"
    }
    ENTITY {
        int id PK
        text type "person|team|department|process|procedure|tool|system|application|policy|concept"
        text name
        text normalized_name
        text status "proposed|verified|rejected|obsolete"
    }
    ASSERTION {
        int id PK
        int subject_id FK
        text predicate "role, member_of, responsible_for, approves, uses_tool, depends_on, email…"
        int object_entity_id FK "o"
        text object_value "literal"
        text qualifier_json "RACI, ámbito…"
        text origin "explicit|extracted|inferred|manual"
        text review_status "pending|verified|rejected|obsolete"
        date valid_from
        date valid_until
    }
    EVIDENCE {
        int id PK
        int assertion_id FK
        int step_id FK
        int chunk_id FK
        text quote "texto literal del fragmento"
    }
    CONFLICT {
        int id PK
        int assertion_a FK
        int assertion_b FK
        text status "open|resolved"
        text resolution_note
    }
    PROCEDURE_STEP {
        int id PK
        int procedure_id FK "entity type=procedure"
        int ordinal
        text text
        text origin
    }
    REVIEW_ITEM {
        int id PK
        text kind "missing_owner|contradiction|stale_source|unanswered…"
        int assertion_id FK
        text status
    }
    CONVERSATION {
        int id PK
        text title
        datetime created_at
    }
    MESSAGE {
        int id PK
        int conversation_id FK
        text role "user|assistant"
        text content
        text model "modelo usado"
        text warnings_json
    }
    CITATION {
        int message_id FK
        int chunk_id FK
        text alias "F1…"
    }
    FEEDBACK {
        int id PK
        int message_id FK
        text kind "correct|incorrect|correction"
        text proposal_json "propuesta, nunca hecho"
    }
    PERSONAL_NOTE {
        int id PK
        int entity_id FK
        text kind "note|favorite|own_step|learning_todo"
        text content
    }
```

Notas de diseño:

- **Implementado en la Fase 2 (migración `w0002`):** `category`, `tag` y `document_tag`; en
  `document`, `category_id`, `owner_department`, `confidentiality`, `document_date` y
  `valid_until`; en `document_version`, `version_label`, `supersedes_id` y `superseded_at`.
  `category_id` y `supersedes_id` no llevan `FOREIGN KEY` en el esquema: añadirla en SQLite
  exige reconstruir la tabla, lo que borraría en cascada los fragmentos (ver la migración).
  Una versión pasa a «sustituida» solo cuando la nueva termina de procesarse.

- **Entidades + aserciones** en lugar de tablas `Person`, `Team`, `Responsibility`… separadas
  (ADR 0009): una persona es una `ENTITY(type=person)`; su cargo, equipo o responsabilidades son
  `ASSERTION` con procedencia y estado. Así no se duplica la información entre tablas
  específicas y genéricas, y toda afirmación tiene evidencia. Solo los pasos ordenados de
  procedimiento tienen tabla propia. Las vistas de "fichas" se construyen sobre estas tablas.
- `CHUNK_FTS` es una tabla FTS5 de **contenido externo** (`content='chunk'`) sincronizada por
  *triggers*; `CHUNK_VEC` es una tabla `vec0`. Ninguna tabla virtual admite claves foráneas,
  así que el borrado se hace en la **misma transacción** mediante *triggers* `AFTER DELETE ON
  chunk` (ADR 0004). Una prueba verifica que no quedan filas huérfanas.
- `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`, `synchronous=NORMAL` en
  cada conexión.
- Las tablas virtuales y los *triggers* se crean con SQL explícito en las migraciones y se
  excluyen del *autogenerate* de Alembic.
- El modelo de embeddings y su dimensión se guardan en `WORKSPACE_META`. Cambiar de modelo
  crea una tabla `vec0` nueva y encola la reindexación; nunca se mezclan vectores.

## 7. Configuración

`config.py` carga `.env` y valida al arrancar (falla rápido y en español):

- `NEXO_HOST` debe ser loopback; `0.0.0.0` u otra IP se rechaza.
- `NEXO_LLM_BASE_URL` debe resolver a loopback salvo `NEXO_ALLOW_REMOTE_LLM=true`.
- `NEXO_DATA_DIR` existe o se crea con `0700`; aviso si está dentro del repositorio y no es
  `./var/...`.
- `NEXO_SECRET_KEY` distinto del valor de ejemplo y de longitud suficiente.

## 8. Decisiones abiertas

Ver la sección de decisiones pendientes en [`ROADMAP.md`](../ROADMAP.md).
