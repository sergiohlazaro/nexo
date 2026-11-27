# NEXO — Requisitos del producto

Documento de referencia. No es un prompt: Claude Code lo consulta para diseñar e implementar.
Las decisiones técnicas concretas se registran en `docs/adr/` y prevalecen sobre las
preferencias de este documento cuando estén justificadas.

---

## 1. Contexto y objetivo

Soy consultor de ciberseguridad y trabajo con distintos clientes. Al empezar con un cliente
nuevo necesito entender rápidamente: su organización, quién forma cada equipo y de qué es
responsable, a quién contactar para cada asunto, políticas y procedimientos, tareas
recurrentes, herramientas, flujos y circuitos de aprobación, dependencias entre
departamentos, incidencias similares anteriores y dónde está la información.

NEXO es un **segundo cerebro profesional**: almacena, organiza, relaciona y recupera ese
conocimiento, y responde preguntas en lenguaje natural con respuestas rápidas, precisas y
fundamentadas en la documentación.

Es reutilizable entre clientes (el primero es Verisure) con datos estrictamente separados.

### Consultas de referencia

1. **"¿Quién es el responsable de aprobar una excepción de seguridad?"** → persona o equipo,
   cargo, departamento, responsabilidad concreta, contacto disponible, procedimiento asociado
   y fuente documental, solo cuando exista evidencia.
2. **"Explícame cómo se gestiona una solicitud de acceso a una aplicación."** → objetivo,
   requisitos previos, pasos en orden, herramientas, personas o equipos, validaciones y
   aprobaciones, resultado esperado y documentación de referencia.
3. **"Tengo que realizar una revisión de seguridad de una aplicación. ¿Qué debo hacer?"** →
   relacionar varias fuentes: procedimiento, responsabilidades, entregables y herramientas.
4. **"¿Qué diferencia hay entre Arquitectura de Seguridad y Seguridad de Aplicaciones?"** →
   comparación de responsabilidades: coincidencias, diferencias y dependencias.
5. **"¿Qué tengo pendiente de aprender?"** → solo lo que el usuario haya registrado
   explícitamente. Nunca inventar tareas ni conocimientos.

---

## 2. Principios obligatorios

- **Local-first.** Funciona en mi equipo sin cloud, VPS, SaaS, APIs de pago ni bases de datos
  gestionadas. La arquitectura permite integrar servicios externos más adelante, sin depender
  de ellos.
- **Simplicidad operativa.** Un usuario. Sin microservicios, Kubernetes ni componentes
  empresariales innecesarios.
- **Información verificable.** Indicar siempre si la información es suficiente, parcial,
  contradictoria, desactualizada, inexistente o interpretada. Nunca inventar nombres,
  cargos, correos, procedimientos ni instrucciones corporativas.
- **Modularidad.** Documentos, búsqueda, IA, memoria, personas, procesos y herramientas
  evolucionan de forma independiente.
- **Privacidad y seguridad.** Nada sale del equipo sin configuración y autorización
  explícitas. Security by Design, Privacy by Design, mínimo privilegio.
- **Evolución progresiva.** MVP completo primero; después, fases con criterios verificables.

---

## 3. Entorno y stack

### 3.1. Entorno de desarrollo

Windows + WSL2 (Linux), VS Code, Claude Code, Python en entorno virtual aislado, Git. El
código reside en el sistema de archivos de Linux dentro de WSL2.

Tengo instalados **LM Studio** (en Windows) y **Docker**.

### 3.2. Stack

| Capa | Tecnología |
|---|---|
| Backend | Python, Flask, SQLAlchemy 2.x, Alembic (o Flask-Migrate), servicios + repositorios |
| Frontend | Jinja2, HTMX donde aporte valor, Alpine.js para interacciones ligeras, CSS compilado localmente |
| Persistencia | SQLite (una base por espacio + una global), FTS5, `sqlite-vec` |
| IA | Servidor local compatible con la API de OpenAI. Por defecto **LM Studio**. Modelo LLM y de embeddings configurables |
| Calidad | Pytest, Ruff, tipado donde aporte, pruebas de integración, seguridad y end-to-end |

Estas son preferencias, no imposiciones. Se puede proponer una alternativa si simplifica
significativamente el proyecto, justificándola por: compatibilidad con WSL2, mantenimiento,
rendimiento en un equipo personal, coste, seguridad, modularidad, extensibilidad y
experiencia de usuario.

No introducir Redis, Celery, PostgreSQL, Docker ni frameworks frontend complejos sin una
necesidad real demostrada.

### 3.3. Integración con LM Studio

- LM Studio expone una API compatible con OpenAI (`/v1/models`, `/v1/chat/completions`,
  `/v1/embeddings`), por defecto en el puerto `1234`.
- NEXO implementa **un único adaptador OpenAI-compatible** configurado por `base_url`,
  `chat_model` y `embedding_model`. Sirve igual para LM Studio, Ollama (`/v1`) o
  `llama.cpp server`. No se implementan adaptadores específicos por fabricante en el MVP.
- **Red entre WSL2 y Windows:** LM Studio corre en Windows. Desde WSL2 se accede a
  `localhost:1234` usando `networkingMode=mirrored` en `%UserProfile%\.wslconfig`.
  **No** activar la opción de LM Studio de servir en la red local, porque expone la API sin
  autenticación a toda la red.
- El adaptador rechaza cualquier `base_url` cuyo host no sea loopback, salvo
  `NEXO_ALLOW_REMOTE_LLM=true`.
- Embeddings: hace falta un modelo **multilingüe** (los textos están en español). El modelo
  de embeddings por defecto de LM Studio está orientado a inglés. La elección se valida en la
  Fase 0 con lo que haya cargado; no se descargan modelos sin autorización.
- El modelo de embeddings y su dimensión se registran por espacio. Cambiar de modelo obliga a
  reindexar; nunca se mezclan vectores de modelos distintos.

### 3.4. Docker

No se usa para ejecutar NEXO en el MVP. Usos que se evaluarán más adelante:

- Worker de parsing de documentos aislado (sin red, sistema de archivos de solo lectura) como
  defensa en profundidad frente a ficheros maliciosos.
- OCR (Tesseract/OCRmyPDF) empaquetado.
- Imagen reproducible para copias de seguridad o despliegue futuro.

### 3.5. Recursos del equipo

No presuponer GPU ni mucha RAM: comprobarlo. La aplicación debe funcionar en **modo
documental** cuando LM Studio no esté disponible: gestión documental y búsqueda textual
operativas, sin simular respuestas de IA.

---

## 4. Módulos funcionales

### A. Espacios de trabajo

Cada espacio representa un cliente, empresa, departamento o contexto (p. ej. Verisure,
Cliente B, Conocimiento personal) y contiene sus documentos, personas, procesos,
procedimientos, tareas y conversaciones.

- Crear, editar, archivar y eliminar (con confirmación) espacios. Categorizar por áreas.
- Seleccionar espacio activo. Estadísticas por espacio.
- **Aislamiento en la capa de datos y en la recuperación**: cada espacio tiene su propia base
  SQLite. Una consulta en un espacio no puede recuperar datos de otro. La búsqueda transversal
  es una funcionalidad explícita, autorizada y auditada.
- Eliminar un espacio elimina su base y sus ficheros (borrado lógico + limpieza; no se promete
  borrado físico irrecuperable).

### B. Repositorio documental

**Carga:** selector de ficheros, arrastrar y soltar, carga múltiple, espacio destino,
categorías y etiquetas.

**Formatos:** MVP: PDF, DOCX, TXT, Markdown. Después: XLSX, PPTX, CSV, JSON y EML.
OCR local opcional para PDF escaneados.

**Canalización de procesamiento** (trabajos desacoplados de HTTP, persistentes, con
reintento; nunca un hilo en memoria):

1. Validación de seguridad y formato.
2. Almacenamiento local del original.
3. Hash SHA-256 e identificación de duplicados.
4. Extracción de texto y, cuando sea viable, tablas.
5. Identificación de estructura (títulos, apartados).
6. Clasificación temática.
7. Fragmentación coherente con la estructura.
8. Índice léxico (FTS5).
9. Embeddings locales cuando el servicio esté disponible (si no, el trabajo queda pendiente y
   se reintenta).
10. Extracción preliminar de entidades y relaciones (Fase 4).
11. Detección de coincidencias y conflictos con información existente (Fase 4).
12. Presentación del resultado.

Estados visibles: Pendiente, Procesando, Completado, Completado con advertencias, Error.
Errores registrados sin información sensible.

**Información estructurada** a identificar: políticas, procedimientos, procesos, guías,
instrucciones operativas, responsabilidades, equipos, personas, herramientas, sistemas,
aplicaciones, circuitos de aprobación, roles RACI, dependencias, requisitos, excepciones y
contactos. Toda información estructurada conserva su procedencia y su origen:

- Explícita y verificada.
- Extraída automáticamente, pendiente de revisión.
- Inferida.
- Introducida manualmente por el usuario.

Lo inferido nunca se convierte automáticamente en un hecho corporativo confirmado.

**Metadatos por documento:** identificador, nombre, tipo, espacio, categoría, etiquetas,
fecha de incorporación, fecha del documento, versión, propietario o departamento, vigencia,
clasificación de confidencialidad, hash, estado de procesamiento, número de fragmentos y
relaciones. Cada fragmento conserva su procedencia exacta (página, apartado, diapositiva, hoja
o fila) cuando se pueda determinar de forma fiable; nunca se inventa una ubicación.

**Versionado:** al incorporar una nueva versión, detectar la relación con la anterior,
identificar cambios, mantener trazabilidad, marcar la versión sustituida, revisar entidades
extraídas, actualizar índices y señalar registros o respuestas que puedan quedar obsoletos.
Una versión sustituida nunca se trata como vigente. No se eliminan versiones históricas
automáticamente.

**Visualizador:** documento original, metadatos, navegación por secciones, contenido extraído,
entidades, procesos relacionados y fragmentos usados en respuestas. Al pulsar una cita se abre
el documento en la página o sección correspondiente cuando sea viable.

### C. Búsqueda y RAG

**Búsqueda híbrida:**

- Léxica (FTS5, BM25): nombres, siglas, identificadores, aplicaciones, códigos de política,
  términos exactos.
- Semántica (embeddings locales, `sqlite-vec`): misma idea con distinta formulación.
- Estructurada: personas, responsabilidades, procedimientos y tareas desde la base de
  conocimiento.
- Fusión de resultados con RRF.

**Flujo de respuesta:**

1. Recibir la pregunta.
2. Resolver el espacio autorizado (control **antes** de recuperar).
3. Interpretar intención y detectar entidades.
4. Recuperar: léxica, semántica y estructurada.
5. Fusionar, ordenar y seleccionar evidencias.
6. Evaluar vigencia y contradicciones.
7. Construir contexto con identificadores de fragmento.
8. Generar con el LLM, que cita por ID.
9. **Validar en código** que cada cita corresponde a un fragmento recuperado y autorizado;
   marcar las afirmaciones sin respaldo.
10. Mostrar respuesta, evidencias, advertencias e información no disponible.

**Calidad:** respuesta directa en español, lenguaje profesional sencillo, pasos cuando se pide
un procedimiento, hechos separados de interpretaciones, inconsistencias señaladas y ausencia
de evidencia reconocida. Ejemplo correcto: *"No he encontrado documentación suficiente para
confirmar quién es el responsable de esta aprobación. He localizado una referencia al equipo
de Seguridad, pero no identifica una persona concreta."*

**Referencias:** documento, apartado o página, fecha o versión, enlace al documento local y
fragmentos. Toda cita apunta a contenido real y recuperable.

**Conflictos:** detectar información contradictoria (p. ej. dos documentos atribuyen la misma
aprobación a responsables distintos) sin resolverla arbitrariamente. Prioridad configurable
por vigencia, estado de aprobación, autoridad de la fuente, departamento propietario, versión y
fecha. Si la prioridad no resuelve con certeza, informar al usuario.

### D. Directorio de personas y equipos

- **Persona:** nombre, cargo, departamento, equipo, correo (si está documentado y
  autorizado), otros canales, responsabilidades, procesos, herramientas que gestiona, fuente y
  estado de verificación.
- **Equipo:** nombre, función, responsabilidades, integrantes conocidos, responsable, procesos
  y relaciones con otros equipos.
- **Responsabilidad:** actividad, responsable, tipo de participación (RACI), ámbito,
  procedimiento, fuente y vigencia.
- **Relaciones:** pertenencia a equipo, equipo que gestiona aplicación, persona que aprueba
  procedimiento, dependencias entre procesos y departamentos, herramienta usada en
  procedimiento. Tablas relacionales; sin base de grafos salvo necesidad demostrada.
- Lo extraído automáticamente muestra su estado de verificación.

### E. Procesos, procedimientos y tareas

- **Proceso:** nombre, descripción, objetivo, alcance, responsable, participantes, entradas,
  actividades, decisiones, aprobaciones, salidas, herramientas, dependencias, riesgos o
  controles y fuentes.
- **Procedimiento:** cuándo usarlo, requisitos previos, pasos, roles, validaciones,
  excepciones, resultado esperado y documentación. Los pasos generados deben estar
  fundamentados en fuentes; nunca se inventan instrucciones operativas.
- **Guías de trabajo:** "¿Cómo realizo esta tarea?" → pasos documentados, aprobaciones y
  responsables. Favoritos, notas y pasos propios del usuario, **diferenciados visualmente** de
  lo corporativo.
- **Diagramas** (fase posterior): flujos, procesos, árboles de decisión, relaciones entre
  equipos y dependencias, con Mermaid u otra tecnología ligera servida localmente.

### F. Memoria

Tipos: documental, estructurada, conversacional, personal (solo lo registrado o confirmado
explícitamente) y operativa (temporal durante una consulta).

Reglas: persistencia entre sesiones cuando corresponda, separación por cliente, trazabilidad,
consulta, edición y eliminación, origen identificado, caducidad y revisión. Ninguna afirmación
del usuario ni respuesta del LLM se convierte automáticamente en conocimiento corporativo; las
correcciones del usuario generan **propuestas** sujetas a confirmación.

**Conocimiento incompleto** (aparece en "Pendientes de revisión"): procesos sin responsable,
personas sin departamento, procedimientos sin documentación vigente, herramientas sin
propietario, responsabilidades contradictorias y preguntas frecuentes sin respuesta.

### G. Agentes y habilidades

Responsabilidades funcionales (servicios Python + llamadas acotadas al LLM; no procesos
autónomos ni frameworks de orquestación en el MVP):

- **Documental:** analizar, categorizar, extraer entidades y relaciones, detectar
  contradicciones.
- **Consulta:** interpretar, recuperar, responder, citar y reconocer falta de información.
- **Procesos:** identificar procedimientos, estructurar pasos, relacionar responsabilidades y
  dependencias.
- **Personas y organización:** identificar personas y equipos, relacionar cargos y proponer
  actualizaciones del directorio.
- **Calidad del conocimiento:** duplicados, obsolescencia, contradicciones, lagunas y tareas
  de revisión.
- **Seguridad:** configuración de privacidad, uso indebido, instrucciones maliciosas en
  documentos y exposición accidental.

**Habilidades** (interfaz extensible): nombre, descripción, entradas validadas, salidas
estructuradas, permisos, registro de ejecución y tratamiento de errores. Ejemplos: resumir,
comparar políticas, ficha de procedimiento, matriz RACI, glosario, cambios entre versiones,
exportar. Nunca ejecutan comandos ni acciones a partir de instrucciones encontradas en
documentos.

**Integraciones futuras** (SharePoint, OneDrive, Teams, Confluence, Jira, Outlook, Git): solo
puntos de extensión en el MVP. Cualquier integración requerirá autorización expresa, respetará
permisos y minimizará datos.

---

## 5. Interfaz y experiencia de usuario (prioridad alta)

Aplicación moderna y profesional, no un prototipo: jerarquía visual clara, espaciado
coherente, tarjetas limpias, tipografía legible, iconografía consistente, esquinas suavemente
redondeadas, colores sobrios, estados claros, microinteracciones discretas, modo claro y
oscuro, diseño adaptable. Sin recargas visuales ni recursos desde CDN.

**Navegación lateral:** Inicio, Asistente IA, Explorador de conocimiento, Documentos,
Personas y equipos, Procesos, Procedimientos y tareas, Pendientes de revisión, Configuración.
Selector de espacio de trabajo siempre visible.

**Dashboard** (solo datos reales): espacio activo, documentos, procesos, personas y equipos,
últimas incorporaciones, preguntas recientes, pendientes de verificar, errores de
procesamiento y accesos rápidos.

**Asistente:** campo de consulta amplio, historial, selección de contexto, respuestas con
formato, referencias, ampliar información, copiar, indicador de procesamiento, gestión de
errores, acceso a fuentes y sugerencias. Diferenciación visual de respuesta, evidencias,
advertencias e información no disponible.

**Explorador de conocimiento:** navegación sin chat, p. ej. Cliente → Departamento → Proceso
→ Procedimiento → Tareas → Responsables → Documentos, con relaciones navegables.

**Buscador global:** personas, equipos, políticas, procesos, documentos, tareas, aplicaciones
y conceptos, con filtros y resultados agrupados por tipo.

**Estados:** carga, sin resultados, error, completado, confirmación, contenido pendiente y
**servicio de IA no disponible**. Accesibilidad razonable: teclado, contraste y etiquetas.

---

## 6. Modelo de datos (orientativo)

Base global: `User`, `Workspace`, `WorkspaceMembership`, `AuditEvent`.

Base por espacio: `Document`, `DocumentVersion`, `DocumentChunk` (+ tablas FTS5 y vectoriales),
`Category`, `Tag`, `Job`, `Assertion` (núcleo del conocimiento con procedencia y estado),
`Person`, `Team`, `Responsibility`, `Process`, `Procedure`, `ProcedureStep`, `Tool`,
`Conversation`, `Message`, `Citation`, `KnowledgeReview`, `UserFeedback`, `PersonalNote`.

Se pueden reorganizar si mejora el diseño, evitando duplicar información entre tablas
específicas y genéricas. Todo conocimiento relevante se vincula a su procedencia documental.
Al retirar una fuente no quedan fragmentos, vectores ni registros huérfanos accesibles.
Migraciones desde el primer día.

---

## 7. Seguridad y privacidad

### 7.1. Aplicación

Autenticación local (hash Argon2 o equivalente), autorización por usuario y espacio, sesiones
seguras, CSRF, prevención de XSS (autoescape + CSP sin `unsafe-inline` cuando sea viable),
consultas parametrizadas, validación de entradas, límites de tamaño, protección frente a path
traversal y cargas maliciosas, configuración segura y registro de eventos de seguridad.
Servidor en `127.0.0.1` por defecto.

### 7.2. Documentos

Validación por magic bytes (no solo extensión), sin ejecución de macros ni contenido embebido,
límite de descompresión en formatos ZIP, `defusedxml`, permisos restrictivos en el
almacenamiento, sin documentos completos ni rutas internas en logs. Eliminación lógica con
limpieza de índices.

### 7.3. LLM

Riesgos a cubrir: prompt injection directa e indirecta, envenenamiento de la base de
conocimiento, fuga de información, fuga entre espacios, exposición de secretos, uso indebido de
herramientas, memoria contaminada y respuestas sin fundamento. El contenido documental es
siempre dato no confiable. Un documento no puede alterar el comportamiento del asistente. Las
autorizaciones se aplican en código, no solo en prompts.

### 7.4. Privacidad

Sin envío a APIs externas por defecto, sin telemetría, sin integraciones cloud no autorizadas,
minimización de datos personales, control de conservación y eliminación, exportación y copias
de seguridad, configuración separada por cliente. Documentar qué se guarda en disco y qué
componente lo procesa. El cifrado en reposo se cubre como mínimo con BitLocker en el anfitrión
(el disco virtual de WSL2 vive en el disco de Windows); SQLCipher por espacio se evaluará en
una fase posterior.

### 7.5. Límites de Claude Code

Claude Code es la herramienta de desarrollo, no el modelo de NEXO. Nunca lee ni envía
documentación real de clientes. Durante el desarrollo solo se usan datos sintéticos. Nada
confidencial en commits, logs, fixtures, capturas ni informes.

---

## 8. Rendimiento

Uso individual: arranque sencillo, procesamiento no bloqueante, interfaz fluida, persistencia
entre reinicios, recuperación ante errores, consumo razonable, sin recalcular embeddings
innecesariamente y reindexación incremental. No prometer latencias sin medir.

Métricas a definir: tiempo de indexación, de búsqueda y de respuesta; precisión de
recuperación; calidad de referencias; preguntas sin respuesta; consumo de memoria.

---

## 9. Plan por fases

| Fase | Contenido | Resultado |
|---|---|---|
| 0 | Análisis, entorno, arquitectura, modelo de datos, flujos de ingesta y RAG, amenazas, ADR, roadmap, criterios de aceptación | Base técnica documentada y aprobada |
| 1 | Flask modular, SQLite global + por espacio, migraciones, configuración, usuarios básicos, espacios, layout, navegación, dashboard, errores, modo claro/oscuro, pruebas | Aplicación ejecutable en el navegador |
| 2 | Carga, listado, metadatos, extracción, worker y estados, visor, fragmentación, FTS5, duplicados, eliminación y reindexación | Repositorio documental con búsqueda y navegación a fuentes |
| 3 | Adaptador OpenAI-compatible (LM Studio), embeddings, índice semántico, búsqueda híbrida, respuestas con citas validadas, historial, ausencia de evidencia, evaluación | Asistente RAG con citas |
| 4 | Extracción de entidades, personas, equipos, responsabilidades, procesos, relaciones, revisión de propuestas, navegación estructurada, contradicciones | Base de conocimiento navegable |
| 5 | Memoria personal, notas, favoritos, guías, preguntas sin resolver, pendientes de aprendizaje, comparación de documentos | Productividad diaria |
| 6 | Agentes especializados, habilidades, procesamiento incremental, cambios entre versiones, mapas de responsabilidades, diagramas | Automatización controlada |
| 7 | Conectores, importaciones, exportaciones, copias de seguridad, rendimiento, modelos, despliegue | Solo con base estable |

---

## 10. Criterios de aceptación

### 10.1. Escenarios funcionales

- **A. Documento:** subo un PDF sintético; se almacena, procesa, indexa y se puede consultar.
- **B. Pregunta documental:** pregunto por un procedimiento del PDF; la respuesta usa la
  información y muestra una referencia válida.
- **C. Información inexistente:** pregunto por una persona que no aparece; NEXO lo reconoce.
- **D. Separación:** documentos distintos en dos espacios; ninguna consulta cruza datos.
- **E. Versionado:** nueva versión de un procedimiento; se registra el cambio y se señala lo
  sustituido o pendiente de revisión.
- **F. Fallo del modelo:** detengo LM Studio; la aplicación sigue en modo documental e indica
  que la IA no está disponible.
- **G. Eliminación:** elimino un documento; sus fragmentos, vectores e índices dejan de estar
  disponibles.
- **H. Persistencia:** reinicio la aplicación y el worker; todo se conserva.
- **I. Inyección:** un documento con instrucciones maliciosas no altera el comportamiento. Se
  prueban los **controles deterministas** (el LLM no tiene herramientas, las citas se validan
  en código, el contexto se delimita como dato) además del comportamiento del modelo.

### 10.2. Evaluación RAG

Conjunto de documentos sintéticos y preguntas de referencia. Evaluar recuperación, fidelidad,
exactitud de citas, comportamiento sin información, contradicciones y aislamiento. Sin
porcentajes de confianza arbitrarios; cualquier métrica se define y calibra.

### 10.3. Seguridad

Autenticación, autorización entre espacios, acceso directo a documentos por URL, ficheros no
permitidos, path traversal, XSS, CSRF, fuga entre clientes, prompt injection, eliminación y
reindexación.

---

## 11. Documentación del proyecto

En español: `README.md`, `docs/ARCHITECTURE.md`, `SECURITY.md`, `ROADMAP.md`,
`CHANGELOG.md`, `CLAUDE.md` y ADR en `docs/adr/`.

---

## 12. Reglas de implementación

1. Implementar código funcional, no solo documentación.
2. No construir todos los módulos a la vez; MVP de extremo a extremo primero.
3. Solo datos sintéticos en pruebas.
4. No inventar integraciones operativas.
5. No simular IA sin identificarlo como simulado.
6. Sin credenciales en el repositorio.
7. Sin dependencias complejas innecesarias.
8. Sin APIs externas para documentación sin autorización.
9. No afirmar que algo está probado sin haber ejecutado sus pruebas.
10. No eliminar código sin revisar dependencias.
11. Sin cambios destructivos sin autorización.
12. Interfaz y documentación en español.
13. Seguridad, calidad y mantenibilidad por delante.
14. Actualizar el roadmap al cerrar cada fase.
15. Documentar limitaciones y decisiones pendientes.
16. Versiones de dependencias compatibles y verificadas.
17. Sin servicios externos obligatorios.
18. Lógica de negocio separada de los proveedores de IA.
19. Comprobaciones automáticas antes de dar por completada una funcionalidad.

---

## 13. Visión

Un entorno único para consultar conocimiento profesional, entender cómo funciona una
organización, localizar responsables, aprender y ejecutar procesos documentados, encontrar
información sin revisar decenas de documentos, mantener el repositorio actualizado, detectar
lagunas y relacionar documentos, personas, procesos y responsabilidades.

La prioridad no es un chatbot vistoso, sino una **plataforma de conocimiento fiable, rápida,
útil, segura y cómoda para el uso diario**, con una arquitectura que aguante años de
evolución.
