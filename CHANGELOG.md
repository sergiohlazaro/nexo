# Registro de cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Las versiones se
numerarán a partir de la Fase 1.

## [Sin publicar]

### 02-12-2026 — Revisión funcional (en pausa) y anonimización

#### Corregido

- Ficha de entidad: los enlaces «Ver fuente» con rutas de apartado largas se parten en
  varias líneas en lugar de ensanchar la tarjeta bajo el panel lateral.
- «Mis notas» y «Pendientes de aprendizaje»: separación entre el formulario, la lista y el
  aviso de lista vacía.

#### Cambiado

- Documentación anonimizada: sin nombres de clientes ni detalles del equipo local (usuario,
  IP, VPN, rutas de modelos) en `REQUISITOS.md`, `ENTORNO.md` y el ADR 0007.
- README con captura de presentación (`docs/img/nexo-inicio.jpg`) y estado actual; ROADMAP
  con el proyecto en espera y la lista de lo pendiente al retomarlo (§6).

### Fase 9 — 29/30-11-2026 — Base global cifrada, instancia limpia y calidad de la IA

#### Añadido

- La base global (`nexo.db`: usuarios, espacios, auditoría) se cifra con SQLCipher (ADR 0018).
  En instalaciones ya cifradas, `nexo encryption enable` cifra solo la base global.
- Inicio de sesión con NEXO bloqueado: comprueba la contraseña contra el llavero y
  desbloquea; intentos fallidos limitados en `login-attempts.json` y pasados a la auditoría.
- Espacio «Conocimiento personal» por defecto para cada usuario nuevo.
- Resumen y glosario de documentos largos: leen el documento por partes (hasta 12 ventanas)
  y, si es largo, se ejecutan en segundo plano con progreso en la página.
- Comparación de versiones palabra a palabra dentro de los párrafos editados; el resumen de
  cambios con IA recibe esas marcas.
- Evaluación ampliada: 23 documentos y 84 preguntas; `tests/rag_eval/calibrate.py`; opciones
  de configuración en `run_eval.py` y de modelo y prompt en `knowledge_eval.py`.
- `docs/MODELOS.md`: resumen de los modelos probados y sus resultados.

#### Cambiado

- Prompt de extracción v2 (apartado como sujeto implícito, tabla de verbos, ejemplos): 16/22
  hechos de referencia frente a 12/22, sin aprobaciones dudosas. Se probó
  `qwen/qwen3-4b-2507`: mismo resultado y 2,6 veces más lento; se mantiene `qwen3.5-4b`.
- Detección de contradicciones: ignora aprobaciones acumulativas, fuentes que nombran a ambos
  sujetos y delegación jerárquica (`pertenece_a`, `depende_de`).
- La recuperación se calibró y conserva sus valores (0,70 / 8 fragmentos / 3 por documento).

#### Eliminado

- Página «Datos bloqueados» (`/desbloquear` redirige al inicio de sesión).
- Datos de desarrollo: copias `workspace.db.pre-*`, `var/dev-antes-de-cifrar` y el espacio
  sintético «Cliente Tamarisco».

### Fase 8 — 29-11-2026 — Cifrado en reposo e importación web

#### Añadido

- Cifrado en reposo (ADR 0017): clave de datos envuelta con Argon2id por usuario y con una
  clave de recuperación; bases de espacio con SQLCipher y originales con AES-256-GCM.
- Desbloqueo al iniciar sesión y bloqueo al cerrarla; página «Datos bloqueados»; el worker
  espera mientras NEXO está bloqueado.
- `nexo encryption enable | status | add-user | recover`, `nexo unlock`, `nexo lock`.
- Importación de espacios desde la web («Espacios de trabajo» → «Importar espacio»), con
  `NEXO_MAX_IMPORT_MB`.

#### Cambiado

- Las copias (`.nexobak`) van siempre cifradas y se abren con una contraseña o la clave de
  recuperación; exigen el cifrado activado.
- Las exportaciones `.nexo` van cifradas con una frase elegida al exportar (mín. 10
  caracteres); se siguen aceptando las exportaciones sin cifrar de la Fase 7.
- Todas las conexiones SQLite usan `sqlcipher3`.
- Las exportaciones descargadas desde la web no dejan copia en `tmp/`.
- README reorganizado en 13 apartados (piezas, empleados, flujo, arquitectura, líneas
  rojas, IA, instalación, uso, estructura, configuración, pruebas, estado y glosario).

### Fase 7 — 29-11-2026 — Conectores, copias, rendimiento y despliegue

#### Añadido

- Formatos Excel (.xlsx), PowerPoint (.pptx), CSV, JSON y correo (.eml), con validación por
  contenido (macros, ZIP, DTD, anidación) y apartados por hoja, diapositiva, filas, clave o
  cabecera/mensaje; los adjuntos de correo se listan y nunca se abren.
- OCR opcional de PDF escaneados con Tesseract (español) dentro del aislamiento
  (`NEXO_OCR`, `NEXO_OCR_LANGUAGE`, `NEXO_OCR_MAX_PAGES`).
- Carpetas sincronizadas (migración `w0007`): importan ficheros nuevos y cambios como
  versiones, sin borrar nunca; informe por sincronización; `nexo sync`.
- Copias de seguridad completas con NEXO en marcha, verificadas por hash, privadas y con
  rotación: `nexo backup create | list | verify | restore`.
- Exportar un espacio (web y `nexo workspace export`) e importarlo como espacio nuevo
  (`nexo workspace import`), con validación de hashes, rutas y esquema de la base.
- Configuración: modelo del índice semántico de cada espacio y avisos de modelos que no
  coinciden o no están en LM Studio.
- Servicio systemd de usuario endurecido y copia diaria: `nexo service install | status`.
- `docs/RENDIMIENTO.md` y pruebas `-m perf` con 10 000 fragmentos.
- ADR 0016: SQLCipher evaluado (viable; pendiente de la gestión de la clave).

#### Cambiado

- Editar espacio: la exportación aparece junto al formulario; el nombre del fichero
  exportado conserva las letras sin tilde («sintetico» en lugar de «sint-tico»).
- `import nexo` ya no carga Flask ni SQLAlchemy (la aplicación está en `nexo.app`): el
  análisis aislado pasa de ≈ 1 s a ≈ 0,37 s por documento.

### Fase 6 — 28-11-2026 — Habilidades y automatización controlada

#### Añadido

- Migración `w0006`: registro de ejecuciones de habilidades (estado, duración, modelo, error
  saneado), consultable desde «Habilidades».
- Habilidades deterministas: matriz RACI desde hechos verificados (pendientes opcionales y
  marcados) con exportación CSV protegida contra inyección de fórmulas; exportación a
  Markdown saneada de guías, fichas y conversaciones.
- Habilidades con IA, validadas en código: resumen de documento con citas, glosario con cita
  literal por término y resumen de cambios entre versiones que remite a apartados reales.
- Diagramas SVG generados en el servidor: mapa de responsabilidades y pasos de una guía.
- Procesamiento incremental: los fragmentos con texto idéntico reutilizan su vector; las
  evidencias y los pasos de guía cuya cita sigue igual pasan a la nueva versión; el historial
  del asistente marca las fuentes sustituidas.
- Análisis de documentos aislado con bubblewrap (ADR 0015): sin red, solo lectura, sin acceso
  a los datos, límites de memoria y tiempo; `NEXO_PARSER_SANDBOX`, `NEXO_PARSER_TIMEOUT_S`,
  `NEXO_PARSER_MEMORY_MB` y `nexo sandbox-check`.
- Menú lateral con grupos plegables que recuerdan su estado (el grupo de la página actual
  siempre abierto).
- Pruebas con modelos reales para resumen, glosario y cambios entre versiones.

#### Cambiado

- Ficha de documento reorganizada tras la revisión en Edge: contenido en la columna principal
  con una barra de herramientas (conocimiento, resumir, glosario, extraer) y panel lateral
  compacto con apartados, información (solo los campos con valor; detalles del fichero
  plegados), versiones y notas.

### Fase 5 — 28-11-2026 — Productividad diaria

#### Añadido

- Migración `w0005`: notas personales, favoritos, pendientes de aprendizaje, pasos de
  procedimiento y preguntas resueltas.
- «Mi espacio»: notas (en documentos, entidades o sueltas), favoritos (documentos, entidades,
  conversaciones), aprendizaje y preguntas sin resolver; lo personal tiene estilo propio y no
  es fuente del asistente.
- «¿Qué tengo pendiente de aprender?» se responde solo con los pendientes registrados, sin
  modelo.
- Guías de procedimiento: pasos propuestos desde un documento con cita literal verificada
  (pendientes de revisión), pasos propios, reordenación, responsables, herramientas y
  documentos de referencia.
- Comparación determinista de documentos o versiones por apartados.
- Búsqueda entre espacios explícita, autorizada por espacio y auditada sin el texto buscado.

### Fase 4 — 27-11-2026 — Base de conocimiento

#### Añadido

- Migración `w0004`: entidades, aserciones (sujeto–relación–objeto), evidencias con cita y
  ubicación (sin claves foráneas, sobreviven a la fuente) y contradicciones.
- Extracción a petición (por documento o por espacio) con el modelo local y validación en
  código: vocabulario cerrado, tipos compatibles, nombres y cita presentes en el fragmento;
  reutilización de entidades con tipo compatible; idempotente; los rechazos no se repiten.
- Revisión: verificar o rechazar; contradicciones entre documentos para resolver; hechos
  obsoletos al eliminar o sustituir su única fuente; lagunas (procesos sin responsable,
  personas sin equipo, herramientas sin responsable).
- Fichas de entidad con relaciones en ambos sentidos, estado, origen y evidencia; alta manual;
  Explorador, Personas y equipos, Procesos, Procedimientos y Pendientes en la navegación.
- El asistente añade las evidencias de hechos verificados sobre entidades nombradas.
- Evaluación de extracción con el modelo real (`tests/rag_eval/knowledge_eval.py`).

### Fase 3 — 27-11-2026 — Asistente RAG con citas validadas

#### Añadido

- Adaptador OpenAI-compatible (`ai/openai_compat.py`): destino solo loopback tras DNS,
  proxies del entorno ignorados, `reasoning_effort: none` y razonamiento descartado, salida
  `json_schema` estricta, una generación a la vez, carga bajo demanda opcional
  (`NEXO_LLM_AUTOLOAD`, `NEXO_LLM_TTL_S`).
- Índice semántico por espacio con `sqlite-vec` (modelo y dimensión registrados, nunca se
  mezclan; reindexación desde el panel); trabajo `embed_document` que no gasta reintentos
  cuando la IA no está disponible.
- Búsqueda híbrida FTS5 + vectores con RRF; modo y motivo visibles en la búsqueda.
- Asistente: contexto con alias por petición, prompt fijo con fragmentos como datos,
  validación de citas en código, afirmaciones sin respaldo e «información no disponible»
  aparte, avisos de fuentes caducadas o sustituidas, historial con citas trazables (indica
  fuentes eliminadas). Migración `w0003`.
- Evaluación RAG con corpus sintético (`tests/rag_eval/`) y pruebas con modelos reales
  (`-m llm`). *Spike* de `sqlite-vec`.
- Panel de inicio reorganizado con estado del índice semántico.

#### Cambiado

- Frases de ausencia («no se encuentra información…») del modelo pasan a «información no
  disponible» en lugar de mostrarse como afirmaciones citadas.

#### Dependencias

sqlite-vec 0.1.9 (MIT/Apache-2.0).

### Fase 2 — 27-11-2026 — Repositorio documental completo

#### Añadido

- DOCX con `zipfile` + `defusedxml` (sin python-docx): límites contra bombas ZIP, rechazo de
  documentos cifrados o con macros, XML sin DTD ni entidades; títulos y tablas extraídos.
- Versiones: subir una nueva versión desde la ficha, con etiqueta; la anterior sigue vigente
  hasta que la nueva se procesa y después queda «sustituida» (se conserva, se puede consultar
  y se excluye de la búsqueda salvo que se pida).
- Metadatos: título, categoría, etiquetas, propietario o departamento, confidencialidad,
  fecha del documento y vigencia (aviso «Caducado»).
- Filtros por categoría y etiqueta en documentos y búsqueda; opción de incluir versiones
  sustituidas.
- Visor: índice de apartados, historial de versiones y acceso al original de cada versión.
- Migración `w0002` sin reconstruir tablas (evita borrados en cascada), con prueba de subida
  desde `w0001` con datos.
- Pruebas: logs sin contenido (2.20) y rendimiento de búsqueda (2.21, `-m perf`).

#### Dependencias

defusedxml 0.7.1 (PSF).

### Búsqueda y extracción — 27-11-2026

- La búsqueda resalta también las coincidencias en el título del apartado (FTS5
  `highlight()`), con el texto escapado.
- La extracción elimina los caracteres de control (salvo tabulador y saltos de línea), que
  además se usan internamente como marcas de resaltado.
- Arrastrar y soltar comprobado a mano en Edge.

### Ajustes tras la revisión de la interfaz — 27-11-2026

- `nexo user create --allow-weak-password`: admite contraseñas cortas por decisión explícita
  del propietario; se registra en la auditoría (riesgo anotado en `SECURITY.md`).
- Login: se quita la pista de creación de usuario y se separa el botón «Entrar».
- Corregido: los formularios con botón directo (login) perdían el espaciado por una regla CSS
  pensada para formularios de acción en línea.
- Los ficheros estáticos se enlazan con su fecha de modificación (`?v=`) para que el
  navegador no use versiones antiguas.
- Corregido: el botón de búsqueda del inicio bajaba de línea (misma regla CSS).
- Las fechas se guardan en UTC y se muestran en hora local (filtro `fecha`).
- Barra lateral algo más ancha, sin cortes de línea ni la etiqueta repetida «Elige un espacio».
- `SECURITY.md`: riesgo de los asistentes del navegador (Copilot en el visor de PDF de Edge).

### Fase 1 — 27-11-2026 — Base de la aplicación y primera vertical documental

#### Añadido

- Proyecto uv (`pyproject.toml`, `uv.lock`, Python 3.13) con paquete `src/nexo` y comando
  `nexo` (`serve`, `web`, `worker`, `db upgrade`, `user create`).
- Configuración validada desde `.env`: solo loopback, LLM remoto bloqueado, clave obligatoria.
- Base global y base por espacio con dos entornos Alembic; migración de todos los espacios
  con copia previa; un espacio desactualizado no se abre.
- Usuario local con Argon2id, bloqueo tras 5 intentos, auditoría, CSRF, validación de `Host`,
  CSP estricta y cabeceras de seguridad.
- Espacios: crear, editar, área, archivar/desarchivar, eliminar con confirmación por nombre.
- Interfaz: navegación lateral, selector de espacio, dashboard con datos reales, páginas de
  error en español, modo claro/oscuro, CSS propio con tokens, htmx 2.0.11 y Alpine CSP 3.17.5
  servidos localmente.
- Documentos: subida de PDF, Markdown y TXT (selector y arrastrar y soltar), validación por
  magic bytes, límite de tamaño, almacenamiento por SHA-256, duplicados, cola persistente con
  reintentos y recuperación de trabajos huérfanos, extracción con página (PDF) y apartados
  (Markdown y marcadores del PDF), fragmentación, índice FTS5, búsqueda con resaltado y enlace
  a la página, eliminación con limpieza de fragmentos e índice.
- Estado del servidor de IA (`GET /v1/models`) en la interfaz.
- 82 pruebas: unitarias, integración, seguridad y e2e de `nexo serve`.

#### Dependencias

flask 3.1.3, waitress 3.0.2, sqlalchemy 2.1.9, alembic 1.20.1, python-dotenv 1.2.4,
argon2-cffi 25.1.0, flask-wtf 1.3.0, httpx 0.29.0, pymupdf 2.2 (AGPL-3.0), markdown-it-py 4.3.0;
desarrollo: pytest 9.2.0, ruff 0.17.6.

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
