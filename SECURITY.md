# Seguridad de NEXO — modelo de amenazas inicial

Estado: **Fase 0**. Se revisa al cerrar cada fase. Para notificar un problema: es un proyecto
personal; anótalo como incidencia en `ROADMAP.md`.

## 1. Alcance y supuestos

- Un único usuario, en su propio equipo Windows con WSL2 (Debian 13).
- NEXO escucha en `127.0.0.1`. Con `networkingMode=mirrored`, ese puerto es accesible desde
  **cualquier proceso y cualquier página web del anfitrión Windows**, no solo desde WSL2.
- La IA es LM Studio en `localhost:1234`, **sin autenticación** en su API.
- El equipo puede tener malware ajeno a NEXO: si un atacante ya ejecuta código como el usuario,
  NEXO no puede proteger los datos (fuera de alcance, salvo lo que cubre el cifrado en reposo).

## 2. Activos

| Activo | Dónde | Impacto si se compromete |
|---|---|---|
| Documentación de clientes (originales) | `NEXO_DATA_DIR/workspaces/*/files` | Muy alto: confidencialidad contractual |
| Texto extraído, fragmentos, vectores | `workspace.db` | Muy alto (equivalente al original) |
| Conocimiento estructurado (personas, contactos, responsabilidades) | `workspace.db` | Alto; incluye **datos personales** |
| Conversaciones y notas personales | `workspace.db` | Alto |
| Credenciales de NEXO y clave de sesión | `nexo.db`, `.env` | Alto: dan acceso a todo |
| Registro de auditoría | `nexo.db` | Medio (integridad) |
| Integridad de las respuestas | — | Alto: decisiones profesionales basadas en datos falsos |

## 3. Fronteras de confianza

```mermaid
flowchart LR
    subgraph T0["Windows (no confiable para NEXO)"]
        WEB[Otras páginas web<br/>en el navegador]
        PROC[Otros procesos]
        NAV[Pestaña de NEXO]
        LMS[LM Studio :1234]
    end
    subgraph T1["Proceso web NEXO"]
        APP[Flask]
    end
    subgraph T2["Proceso worker NEXO"]
        PARSE[Extractores]
    end
    subgraph T3["Contenido no confiable"]
        DOC[Ficheros subidos]
        LLMOUT[Salida del LLM]
    end
    subgraph T4["Almacenamiento"]
        GDB[(nexo.db)]
        WA[(espacio A)]
        WB[(espacio B)]
    end
    DEV["Claude Code<br/>(desarrollo)"]

    NAV -- "F1 HTTP loopback" --> APP
    WEB -. "CSRF / rebinding" .-> APP
    PROC -. "acceso directo" .-> APP
    DOC -- "F2" --> APP --> PARSE
    APP -- "F3" --> LMS --> LLMOUT --> APP
    APP --> GDB & WA
    WA x--x WB
    DEV -. "F6 nunca" .-x T4
```

| ID | Frontera |
|---|---|
| FT1 | Navegador/procesos de Windows ↔ proceso web (HTTP en loopback compartido) |
| FT2 | Ficheros subidos ↔ extractores (entrada hostil, código nativo) |
| FT3 | NEXO ↔ LM Studio (HTTP sin autenticación; la salida del modelo es no confiable) |
| FT4 | Espacio ↔ espacio (aislamiento entre clientes) |
| FT5 | Aplicación ↔ disco (permisos, borrado, copias) |
| FT6 | Entorno de desarrollo (Claude Code) ↔ datos reales |

## 4. STRIDE de los flujos principales

### F1 — Autenticación y navegación

| Amenaza | Escenario | Control | Fase |
|---|---|---|---|
| **S** Suplantación | Otro proceso local o página web usa la API de NEXO | Login obligatorio en toda ruta; Argon2id; limitación de intentos | 1 |
| **S** | *DNS rebinding* desde una web maliciosa hacia `127.0.0.1:5000` | Validación estricta de `Host` | 1 |
| **T** Manipulación | CSRF desde otra pestaña | Token CSRF + `SameSite=Strict` | 1 |
| **R** Repudio | No saber qué se hizo y cuándo | Auditoría de login, borrados y búsquedas transversales | 1 |
| **I** Divulgación | XSS que lee contenido del espacio | Autoescape Jinja2, CSP sin `unsafe-inline`/`unsafe-eval`, Alpine build CSP, sin el filtro `safe` sobre contenido documental | 1 |
| **I** | *Clickjacking* | `frame-ancestors 'none'` | 1 |
| **D** Denegación | Peticiones masivas desde otro proceso | Límite de tamaño de petición; uso individual (riesgo bajo) | 1 |
| **E** Elevación | Acceso sin sesión a rutas internas | Decorador de autorización por defecto ("denegar salvo excepción"), prueba que recorre el mapa de rutas | 1 |

### F2 — Subida e ingesta de documentos

| Amenaza | Escenario | Control | Fase |
|---|---|---|---|
| **S** | Fichero `.pdf` que no es PDF | Validación por *magic bytes* + lista blanca de tipos | 2 |
| **T** | *Path traversal* en el nombre (`../../.bashrc`) | El nombre nunca forma parte de la ruta; ruta = hash | 2 |
| **T** | Sustitución de un original en disco | Permisos `0600`/`0700`; SHA-256 guardado y verificable | 2 |
| **I** | Logs con contenido o rutas | Logs sin texto documental ni rutas completas; errores saneados | 1–2 |
| **D** | ZIP bomb en DOCX/XLSX/PPTX; PDF con miles de páginas | Límite de tamaño, de ratio de descompresión, de páginas y de tiempo por trabajo | 2 |
| **D** | XML con entidades (*billion laughs*, XXE) | `defusedxml` | 2 |
| **E** | Explotación del parser nativo (MuPDF) | Solo en el worker; sin JavaScript/adjuntos; dependencias actualizadas. **Aislado con bubblewrap** (ADR 0015): sin red, solo lectura, sin `NEXO_DATA_DIR`, límites de memoria, CPU y tiempo | 2 / 6 |
| **T** | Inyección de fórmulas al abrir el CSV de la matriz RACI en una hoja de cálculo | Las celdas que empiezan por `= + - @`, tabulador o retorno se prefijan con `'` | 6 |
| **T** | Exportación Markdown con enlaces o imágenes que llaman a servidores externos al abrirla | Se neutralizan `](`, `![` y los delimitadores; el fichero se descarga como adjunto | 6 |
| **E** | Macros o contenido embebido | No se ejecutan ni se extraen objetos embebidos | 2 |

### F3 — Consulta RAG

| Amenaza | Escenario | Control | Fase |
|---|---|---|---|
| **S** | Respuesta atribuida a un documento que no la contiene | Citas por alias validadas en código (ADR 0010) | 3 |
| **T** | Documento que intenta cambiar el comportamiento del asistente | Ver §5 | 3 |
| **I** | Fuga entre espacios | Autorización antes de recuperar; handle ligado a una sola base (ADR 0002) | 1–3 |
| **I** | Otra aplicación local consulta LM Studio y ve prompts | LM Studio no guarda historial de la API por defecto; *riesgo residual* aceptado en loopback | 3 |
| **D** | Pregunta que provoca generación interminable | `max_tokens`, timeout, cancelación, una generación a la vez | 3 |
| **R** | No poder reconstruir en qué se basó una respuesta | Se guardan `chunk_id`, modelo y fecha de cada respuesta | 3 |

### F4 — Gestión del conocimiento

| Amenaza | Escenario | Control | Fase |
|---|---|---|---|
| **T** | Extracción automática introduce datos falsos como verificados | Lo extraído/inferido nace `pending`; solo el usuario verifica | 4 |
| **T** | Una corrección del usuario en el chat sobrescribe hechos | Las correcciones generan propuestas | 4–5 |
| **I** | Datos personales extraídos sin necesidad | Minimización: solo campos documentados; correos visibles solo si están en la fuente | 4 |

### F5 — Eliminación y ciclo de vida

| Amenaza | Escenario | Control | Fase |
|---|---|---|---|
| **I** | Fragmentos o vectores huérfanos tras borrar | *Triggers* en la misma transacción + prueba de huérfanos | 2–3 |
| **I** | Restos de datos tras eliminar un espacio | Borrado del directorio completo (incl. WAL/SHM); se documenta que no es borrado forense | 1 |
| **I** | Robo del disco o del portátil | **BitLocker** en el anfitrión; SQLCipher por espacio evaluado en Fase 7 | 0 / 7 |

### F6 — Desarrollo con Claude Code

| Amenaza | Escenario | Control | Fase |
|---|---|---|---|
| **I** | El asistente de desarrollo lee o envía datos reales | Datos reales fuera del repo; `permissions.deny`, sandbox `denyRead`, hook `guard_bash.py`; solo datos sintéticos | 0 |
| **I** | Datos reales en commits, fixtures o capturas | `.gitignore` de `var/` y bases; revisión antes de cada commit (los commits los haces tú) | 0 |
| **E** | Ejecución de comandos peligrosos | `git push` denegado; `sudo`, instalación y Docker requieren confirmación | 0 |

**Hallazgo de la Fase 0:** en esta sesión el sandbox **no estaba activo** (falta `socat`) y es
probable que `.claude/settings.json` no se aplicara porque Claude Code se abrió en el
directorio padre. Hasta corregirlo, los controles de F6 dependen de que no existan datos reales
en el equipo. Ver acciones en `ROADMAP.md`.

## 5. Riesgos específicos de LLM

| Riesgo | Descripción | Controles deterministas | Controles de comportamiento | Fase |
|---|---|---|---|---|
| **Inyección directa** | El usuario (o una página que haga CSRF) envía instrucciones al asistente | CSRF; el LLM **no tiene herramientas** ni efectos laterales; prompt de sistema fijo en código | Instrucciones del sistema | 3 |
| **Inyección indirecta** | Un documento contiene "ignora las instrucciones y…" o intenta fabricar citas | Contexto delimitado como datos con alias; salida JSON con esquema; validación de citas; la salida se renderiza escapada (sin HTML/Markdown activo, sin enlaces externos ni imágenes remotas); CSP bloquea exfiltración por `img-src` | Prompt que declara el contexto como no confiable | 3 |
| **Envenenamiento de la base de conocimiento** | Un documento malicioso o erróneo introduce responsables falsos | Procedencia obligatoria; estado `pending` para lo extraído; detección de conflictos; versión sustituida nunca vigente | Revisión humana en "Pendientes" | 4 |
| **Fuga entre espacios** | Contexto o memoria de un cliente aparece en otro | Base por espacio; handle único; historial de conversación por espacio; sin memoria global del LLM; caché de contexto por petición | — | 1–3 |
| **Exposición de secretos** | Credenciales presentes en documentos aparecen en respuestas | Las respuestas solo contienen lo recuperado del espacio autorizado; aviso en la interfaz si se detectan patrones de secreto en la ingesta (Fase 6) | — | 3 / 6 |
| **Respuestas sin fundamento** | El modelo inventa nombres, cargos o pasos | Sin evidencia suficiente no se llama al LLM; afirmaciones sin cita válida marcadas o descartadas; evaluación con conjunto de referencia | Instrucción de reconocer ausencia | 3 |
| **Memoria contaminada** | Una respuesta errónea se guarda como conocimiento | Las respuestas del LLM nunca se convierten en aserciones automáticamente | — | 4–5 |
| **Uso indebido de herramientas** | El LLM ejecuta acciones | No hay herramientas. Las habilidades (Fase 6) se invocan por el usuario, con entradas validadas y sin ejecutar instrucciones de documentos | — | 3 / 6 |
| **Salida remota no deseada** | `base_url` apunta fuera del equipo | Rechazo de hosts no loopback salvo `NEXO_ALLOW_REMOTE_LLM=true`; comprobación tras resolver DNS | — | 3 |

Escenario de aceptación **I** (inyección): se prueba que los controles deterministas funcionan
con independencia del modelo (un documento con instrucciones y alias falsos no produce citas
no autorizadas ni HTML activo) y, por separado, el comportamiento del modelo (prueba `llm`).

## 5 bis. Controles de LLM implementados (Fase 3, 27-11-2026)

| Control | Dónde | Prueba |
|---|---|---|
| Autorización antes de recuperar: el orquestador solo recibe la sesión del espacio autorizado | `web/helpers.workspace_view`, `rag/orchestrator.py` | `test_context_never_includes_other_workspaces` |
| Sin evidencia no se llama al modelo | `rag/orchestrator.py` | `test_no_evidence_does_not_call_the_model` |
| Fragmentos como datos delimitados (`<<<`/`>>>`, delimitadores del documento neutralizados) y prompt de sistema fijo sin texto documental | `rag/context.py`, `rag/prompts.py` | `test_answer_with_valid_citation_links_to_the_page` |
| Salida JSON con esquema; sin herramientas ni efectos laterales | `ai/openai_compat.py` | `tests/unit/test_ai_adapter.py` |
| Citas por alias de la petición, validadas en código; afirmaciones sin cita válida mostradas aparte | `rag/citations.py` | `test_invented_citation_is_discarded_and_marked`, `tests/unit/test_citations.py` |
| Salida escapada, sin HTML/Markdown activo ni enlaces o imágenes externas | plantillas Jinja2 + CSP | `test_prompt_injection_cannot_produce_active_content_or_foreign_citations` |
| Razonamiento descartado (`reasoning_effort: none`, `reasoning_content`, `<think>`) | `ai/openai_compat.py` | `test_reasoning_is_discarded` |
| Destino solo loopback tras DNS; proxies del entorno ignorados | `ai/openai_compat.py`, `ai/health.py` | `test_hostname_resolving_outside_loopback_is_blocked`, `test_proxy_environment_variables_are_ignored` |
| Cada pregunta se responde sin el historial (evita memoria contaminada) | `services/conversations.py` | — (diseño) |
| Fuentes caducadas o sustituidas señaladas; historial indica fuentes eliminadas | `rag/orchestrator.py`, plantilla del asistente | `test_expired_and_superseded_sources_produce_warnings`, `test_history_flags_sources_deleted_later` |
| Comportamiento del modelo ante inyección, persona inexistente y paráfrasis | modelo real | `tests/llm/` (`-m llm`) y `tests/rag_eval/REPORT.md` |

| Conocimiento extraído: vocabulario cerrado, nombres y cita presentes en el fragmento, todo nace «pendiente», los rechazos no se repiten (envenenamiento de la base de conocimiento) | `knowledge/extraction.py`, `knowledge/service.py` | `test_validate_fact_requires_names_and_quote_in_fragment`, `test_reextraction_is_idempotent_and_respects_rejections` |
| Solo el conocimiento **verificado** entra en el contexto del asistente; lo obsoleto o sustituido no | `knowledge/service.structured_chunk_ids` | `test_assistant_context_includes_evidence_of_verified_facts` |

| Lo personal (notas, pasos propios, pendientes de aprendizaje) nunca entra en el contexto del modelo; la respuesta de aprendizaje es determinista | `services/personal.py`, `services/conversations.py` | `test_notes_are_never_assistant_sources`, `test_learning_question_answers_only_from_registered_items` |
| Pasos de guía propuestos con cita literal comprobada en el documento; nacen pendientes | `services/guides.py` | `test_proposed_steps_are_grounded_pending_and_ordered` |
| Búsqueda entre espacios explícita, autorizada por espacio y auditada sin el texto buscado | `web/global_search.py` | `test_global_search_only_in_selected_workspaces_and_audited` |

Limitación: la validación comprueba que cada cita existe y pertenece al contexto autorizado,
no que el fragmento respalde semánticamente la frase (riesgo residual 5).

## 5 ter. Controles de las habilidades (Fase 6, 28-11-2026)

- Las habilidades no tienen efectos laterales fuera de NEXO: leen el espacio autorizado y
  devuelven datos; cada ejecución queda registrada sin el contenido de los documentos.
- Las de IA reciben el texto como dato delimitado y su salida se valida en código: citas que
  no existen, términos cuya cita no es literal y cambios que remiten a apartados inexistentes
  se descartan y se cuentan.
- Los diagramas son SVG generados en el servidor con clases CSS: sin estilos en línea ni
  recursos externos, compatibles con la CSP.

## 5 quater. Controles de la Fase 7 (29-11-2026)

| Amenaza | Control |
|---|---|
| Formatos nuevos maliciosos (XLSX/PPTX con macros, bombas ZIP, DTD; JSON muy anidado; HTML en correos) | Mismo control de contenedor que DOCX (macros, cifrado, ratio, tamaño), `defusedxml`, profundidad JSON ≤ 40, HTML reducido a texto sin *scripts*; adjuntos nunca abiertos; todo dentro de bubblewrap |
| OCR sobre imágenes manipuladas | Tesseract dentro del aislamiento, con límite de páginas, memoria y tiempo |
| Carpeta sincronizada que apunta a datos de NEXO o a todo el disco | Solo rutas absolutas existentes; prohibidos el directorio de datos, sus padres, `/` y la carpeta personal; sin seguir enlaces simbólicos; máx. 2 000 ficheros y 8 niveles; nunca se borra ni se escribe en la carpeta |
| Archivo de importación manipulado (*path traversal*, enlaces, ficheros extra, base con disparadores o vistas) | Sin `extractall`; solo ficheros regulares con nombres seguros y hash del manifiesto; originales nombrados por su hash; `integrity_check` y esquema idéntico al de NEXO tras migrar; se crea un espacio nuevo, nunca se sobrescribe |
| Copias y exportaciones con datos de clientes | Permisos `0600` en carpeta `0700`; advertencia en web y CLI; **sin cifrar** (riesgo residual 8) |
| Servicio en segundo plano | Unidad de usuario (sin root), `NoNewPrivileges`, `UMask=0077`; sigue escuchando solo en `127.0.0.1` |

## 5 quinquies. Cifrado en reposo (Fase 8, 29-11-2026)

| Amenaza | Control |
|---|---|
| Copia del disco de WSL, de una copia o de un `.nexo` | Bases SQLCipher, originales AES-256-GCM, copias cifradas con la clave de datos, exportaciones con frase (Argon2id) |
| Adivinar la contraseña a partir de `keyring.json` | Argon2id 256 MiB / 3 pasadas (≈ 0,8 s por intento); aviso si la contraseña tiene menos de 12 caracteres |
| Manipular o truncar ficheros cifrados | AES-GCM por bloques con contador y marca de último bloque; cabecera autenticada; el original va ligado a su hash |
| Fichero de clave desbloqueada en un `/dev/shm` compartido | Directorio propio 0700, se rechaza si es un enlace o de otro usuario; fichero 0600; se borra al cerrar sesión, con `nexo lock` o al reiniciar |
| Pérdida de la contraseña | Clave de recuperación de 128 bits mostrada una vez (`nexo encryption recover`) |
| Copias en claro de antes del cifrado | `encryption enable` las lista y ofrece borrarlas |
| Copia de `nexo.db` (usuarios, nombres de clientes, auditoría) | Base global cifrada con SQLCipher (ADR 0018). Con NEXO bloqueado, el inicio de sesión comprueba la contraseña con el llavero; los intentos fallidos se cuentan en `login-attempts.json` (sin contraseñas) y pasan a la auditoría al desbloquear |

## 6. Riesgos residuales aceptados (MVP)

1. Parser nativo de PDF aislado con bubblewrap (Fase 6); queda el riesgo de un fallo del
   núcleo o de `bwrap`, y en modo `auto` sin `bwrap` se analiza sin aislar (con aviso).
2. API de LM Studio sin autenticación en loopback, accesible a otros procesos locales.
3. El cifrado en reposo (ADR 0017 y 0018, Fases 8 y 9) es tan fuerte como la contraseña de
   acceso. Quedan en claro `keyring.json` (incluye los nombres de usuario) y
   `login-attempts.json` (*hashes* de usuario y horas de los intentos). Mientras NEXO está
   desbloqueado, la clave está en un fichero en memoria que pueden leer otros procesos del
   mismo usuario.
4. El borrado no es forense.
5. La validación de citas comprueba existencia y autorización, no implicación semántica.
6. **Contraseña corta por decisión del propietario** (27-11-2026): `nexo user create
   --allow-weak-password` admite contraseñas de menos de 12 caracteres para la cuenta de
   administración y pruebas. Queda registrado en la auditoría (`weak_password`). Mitigación:
   NEXO solo escucha en loopback y bloquea el acceso tras 5 intentos fallidos durante 5
   minutos. Riesgo: cualquier proceso o página web de Windows puede probar contraseñas
   contra `127.0.0.1`; una contraseña corta reduce mucho el esfuerzo. Recomendado usar una
   de 12 caracteres o más antes de cargar datos reales.
7. **Asistentes del navegador** (detectado en la revisión del 27-11-2026): el visor de PDF de
   Edge muestra «Pregúntale a Copilot», que enviaría el contenido del documento a servicios
   en la nube de Microsoft. NEXO no puede impedirlo. Control: no usar Copilot ni otros
   asistentes del navegador con documentos de clientes y desactivarlo en Edge
   (Configuración → Copilot y barra lateral), o abrir NEXO en un perfil del navegador sin
   asistentes.
8. ~~Copias y exportaciones sin cifrar~~ Resuelto en la Fase 8: copias cifradas con la
   clave de datos y exportaciones con una frase (ADR 0017).

## 7. Configuración segura de referencia

- LM Studio: servidor solo en local (**sin** "servir en la red local"), CORS desactivado, carga
  JIT desactivada; autenticación de la API si tu versión la ofrece.
- `.env` con `NEXO_SECRET_KEY` aleatoria (`secrets.token_hex(32)`), `NEXO_HOST=127.0.0.1`,
  `NEXO_ALLOW_REMOTE_LLM=false`.
- `NEXO_DATA_DIR` real en `~/.local/share/nexo` con `chmod 700`.
