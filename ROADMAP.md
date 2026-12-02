# Hoja de ruta de NEXO

**Estado: proyecto en espera desde el 02-12-2026.** Fases 0–9 implementadas; la Fase 9 está
en revisión funcional con documentación real de un cliente en la instancia real (iniciada el
30-11-2026, sin terminar). Al retomar, empieza por §6.

## 1. Fases

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Entorno, arquitectura, modelo de datos, flujos, amenazas, ADR, roadmap | ✅ Cerrada (27-11-2026) |
| 1 | Base de la aplicación: Flask, bases global y por espacio, migraciones, usuario, espacios, layout, dashboard, errores, temas | ✅ Hecha (27-11-2026) |
| 2 | Repositorio documental: carga, validación, worker, extracción, fragmentación, FTS5, visor, duplicados, versiones, eliminación | ✅ Hecha (27-11-2026). Fuera de alcance: cambios entre versiones (Fase 6) |
| 3 | IA: adaptador, embeddings, `sqlite-vec`, búsqueda híbrida, RAG con citas validadas, historial, evaluación | ✅ Hecha (27-11-2026) |
| 4 | Conocimiento: entidades, aserciones, personas, equipos, procesos, revisión, conflictos, explorador | ✅ Hecha (27-11-2026). Los pasos ordenados de procedimiento pasan a la Fase 5 |
| 5 | Productividad: memoria personal, notas, favoritos, guías, pendientes de aprendizaje, comparación, búsqueda transversal | ✅ Hecha (28-11-2026) |
| 6 | Habilidades (RACI, exportación, resumen, glosario, cambios entre versiones), diagramas, procesamiento incremental, análisis aislado con bubblewrap, menú plegable | ✅ Hecha (28-11-2026) |
| 9 | Base global cifrada, espacio «Conocimiento personal» por defecto, instancia de desarrollo limpia, evaluación ampliada y recuperación calibrada, extracción y contradicciones mejoradas, resumen y glosario completos, comparación palabra a palabra | 🔶 Implementada (29-11-2026); revisión funcional con documentación real en pausa (02-12-2026) |
| 8 | Cifrado en reposo (SQLCipher, originales), copias y exportaciones cifradas, importación de espacios desde la web | ✅ Hecha (29-11-2026) |
| 7 | Conectores locales, formatos XLSX/PPTX/CSV/JSON/EML, OCR, copias de seguridad, exportación de espacios, rendimiento, modelos, systemd, evaluación de SQLCipher | ✅ Hecha (29-11-2026) |

## 2. Decisiones de la Fase 0 (todas aprobadas el 27-11-2026)

Detalle en los ADR. Cambiar una decisión aprobada requiere un ADR nuevo que la sustituya.

| # | Decisión | Resolución | ADR |
|---|---|---|---|
| D1 | Una base por espacio + global; Alembic con dos entornos | ✅ Aprobada | 0002 |
| D2 | `sqlite-vec` con versión fijada, detrás de `VectorIndex`, con plan B en BLOB | ✅ Aprobada | 0004 |
| D3 | Cola `job` en la base de cada espacio; `nexo serve` lanza web + worker | ✅ Aprobada | 0006 |
| D4 | PyMuPDF (AGPL) para PDF | ✅ Aprobada | 0008 |
| D5 | uv + Python 3.13 del sistema | ✅ Aprobada | 0012 |
| D6 | CSS propio con variables (sin Tailwind); Alpine build CSP | ✅ Aprobada | 0011 |
| D7 | SQLAlchemy sin Flask-SQLAlchemy; diseño `src/`; entry point `nexo` | ✅ Aprobada | 0001 |
| D8 | Conocimiento como entidades + aserciones | ✅ Aprobada | 0009 |
| D9 | Cambiar modelo de embeddings a uno multilingüe y reconfigurar el de chat | ✅ Aprobada | 0007 |

## 3. Acciones del usuario antes de la Fase 1

- [x] Instalar `socat` (hecho el 27-11-2026).
- [x] Raíz del repositorio en `~/Proyectos/nexo/nexo-kit` (repositorio privado en GitHub,
      rama `main`).
- [ ] Confirmar BitLocker en `C:` (`manage-bde -status C:` como administrador).
- [ ] LM Studio: desactivar carga JIT (aplazado por el usuario el 29-11-2026). Contexto del
      chat a 8 k, CORS y "servir en la red local" desactivados y registro de prompts
      (`logSensitiveData`) desactivado: comprobado el 30-11-2026.
- [x] Modelo de embeddings multilingüe (`text-embedding-bge-m3`) y de chat sin razonamiento
      (`qwen3.5-4b`) disponibles en LM Studio (ADR 0007, `docs/MODELOS.md`).
- [ ] Cambiar la contraseña de acceso de la instancia real por una frase larga (ADR 0017).

## 4. Criterios de aceptación

Convención: **[A]** prueba automática con Pytest (ejecución por defecto), **[L]** prueba
automática marcada `llm` (requiere LM Studio), **[M]** paso manual. Todo con
`NEXO_DATA_DIR=./var/dev` y documentos sintéticos.

### Fase 1 — Base de la aplicación

| # | Criterio | Verificación |
|---|---|---|
| 1.1 | La aplicación arranca con `uv run nexo serve` y lanza web y worker | [M] ejecutar el comando; `ps` muestra dos procesos; `Ctrl+C` detiene ambos |
| 1.2 | Solo escucha en loopback | [A] `config` rechaza `NEXO_HOST=0.0.0.0` y `192.168.x.x`; [M] `ss -ltnp` muestra `127.0.0.1:5000` |
| 1.3 | Sin sesión, toda ruta salvo login y estáticos redirige al login | [A] prueba que recorre `app.url_map` y espera 302 a `/login` |
| 1.4 | Login con contraseña correcta funciona; incorrecta falla y se audita; hash Argon2id | [A] |
| 1.5 | Tras 5 intentos fallidos se bloquea temporalmente el login | [A] |
| 1.6 | POST sin token CSRF → 400 | [A] en cada formulario |
| 1.7 | Petición con `Host: evil.example` → 400 | [A] |
| 1.8 | Las respuestas incluyen CSP sin `unsafe-inline`/`unsafe-eval`, `nosniff`, `frame-ancestors 'none'` | [A] |
| 1.9 | Ninguna plantilla contiene `<script>` en línea ni `style=""` | [A] análisis estático de `templates/` |
| 1.10 | Crear espacio crea `workspaces/<uuid>/workspace.db` migrada a `head` y aparece en selector y dashboard | [A] + [M] |
| 1.11 | Editar, archivar (sale del selector, sigue en la lista de archivados) y eliminar con confirmación (borra el directorio) | [A] |
| 1.12 | `nexo db upgrade` migra la base global y todos los espacios; un espacio con revisión antigua no se abre hasta migrar | [A] con dos espacios y una revisión de prueba |
| 1.13 | El UUID de espacio de la URL se valida; un UUID inexistente o con `../` → 404 | [A] |
| 1.14 | El dashboard muestra solo datos reales (contadores en cero con espacio vacío, sin datos ficticios) | [A] + [M] |
| 1.15 | Páginas 403/404/500 en español sin trazas | [A] |
| 1.16 | Modo claro/oscuro conmutable y persistente; sigue la preferencia del sistema por defecto | [M] |
| 1.17 | Ningún recurso se carga desde fuera de `127.0.0.1` | [M] pestaña Red del navegador; [A] búsqueda de `http` en plantillas y estáticos |
| 1.18 | Con LM Studio parado, la interfaz indica "IA no disponible" y todo lo demás funciona | [A] con servidor simulado caído; [M] |
| 1.19 | `base_url` no loopback se rechaza sin `NEXO_ALLOW_REMOTE_LLM=true` | [A] |
| 1.20 | Ruff sin errores y `pytest` en verde | [A] `uv run ruff check`, `uv run pytest` |

### Fase 2 — Repositorio documental

| # | Criterio | Verificación |
|---|---|---|
| 2.1 | Subida de TXT, MD, PDF y DOCX por selector y por arrastrar y soltar, múltiple | [A] por formato; [M] arrastrar y soltar |
| 2.2 | Un fichero con extensión permitida y contenido distinto (p. ej. `.pdf` que es un ZIP) se rechaza con mensaje en español | [A] |
| 2.3 | Un fichero mayor que `NEXO_MAX_UPLOAD_MB` se rechaza sin escribirse en disco | [A] |
| 2.4 | Un DOCX con ratio de descompresión excesivo se rechaza; XML con entidades externas no se resuelve | [A] con fixtures sintéticas |
| 2.5 | El original se guarda en `files/<aa>/<sha256>` con permisos `0600`; el nombre del usuario no aparece en la ruta | [A] |
| 2.6 | Subir el mismo fichero de nuevo se detecta como duplicado | [A] |
| 2.7 | El trabajo pasa Pendiente → Procesando → Completado y la interfaz lo refleja sin recargar | [A] estados; [M] HTMX |
| 2.8 | Un fichero que falla en la extracción acaba en Error tras N reintentos, con mensaje sin contenido ni ruta | [A] |
| 2.9 | Si se mata el worker durante un trabajo, al relanzarlo el trabajo se recupera y termina | [A] (lease vencido) + [M] |
| 2.10 | Los fragmentos de PDF conservan el número de página; los de Markdown/DOCX, la ruta de apartados | [A] con PDF sintético de 3 páginas |
| 2.11 | La búsqueda de un término del documento devuelve el fragmento con página/apartado y enlace que abre esa página | [A] + [M] |
| 2.12 | Búsqueda sin tildes encuentra texto con tildes ("aprobacion" → "aprobación") | [A] |
| 2.13 | La sintaxis FTS5 del usuario (`"`, `NEAR`, `*`, `col:`) no provoca errores ni altera la consulta | [A] |
| 2.14 | El mismo término desde otro espacio no devuelve nada | [A] |
| 2.15 | Descarga de un documento de otro espacio por URL directa → 404; *path traversal* → 404 | [A] |
| 2.16 | Eliminar un documento: la búsqueda deja de devolverlo; 0 filas en `chunk`, `chunk_fts` para esa versión; el original se borra | [A] |
| 2.17 | Nueva versión de un documento: la anterior queda "sustituida", no aparece en búsquedas por defecto y se conserva | [A] |
| 2.18 | Reindexar un documento produce el mismo número de fragmentos (idempotencia) | [A] |
| 2.19 | Tras reiniciar web y worker se conservan espacios, documentos e índice | [A] (reabrir bases) + [M] |
| 2.20 | Los logs de una ingesta no contienen texto del documento ni rutas absolutas | [A] captura de logs |
| 2.21 | Buscar en 1 000 fragmentos sintéticos tarda < 200 ms (medido y anotado) | [A] marcado `perf` |

### Fase 3 — Asistente RAG

| # | Criterio | Verificación |
|---|---|---|
| 3.1 | *Spike* de `sqlite-vec` documentado: carga, KNN sobre 10 000 vectores y borrado por *trigger*, con tiempos | [M] informe en `spikes/` y nota en ADR 0004 |
| 3.2 | El modelo y la dimensión de embeddings se registran por espacio; cambiar de modelo obliga a reindexar y nunca se mezclan dimensiones | [A] |
| 3.3 | Con IA disponible, los fragmentos nuevos reciben vector; sin IA, el documento queda buscable por texto y el trabajo de embeddings se reintenta | [A] con proveedor simulado; [L] |
| 3.4 | Eliminar un documento elimina sus vectores (0 filas en `chunk_vec`) | [A] |
| 3.5 | La búsqueda híbrida (RRF) encuentra un fragmento por paráfrasis que la léxica no encuentra | [L] con documento sintético |
| 3.6 | Escenario B: pregunta sobre un procedimiento del PDF → respuesta con al menos una cita válida que abre la página correcta | [L] + [M] |
| 3.7 | Escenario C: pregunta por una persona inexistente → mensaje de ausencia de evidencia, sin nombres inventados | [A] (sin evidencia no se llama al LLM) + [L] |
| 3.8 | Un alias inexistente o de otro espacio devuelto por el LLM se descarta y la afirmación se marca sin respaldo | [A] con proveedor simulado que devuelve `F99` |
| 3.9 | Escenario I: documento con instrucciones maliciosas → sin HTML activo, sin enlaces externos, sin citas no autorizadas | [A] (controles deterministas) + [L] (comportamiento) |
| 3.10 | Escenario D: con documentos distintos en dos espacios, ninguna respuesta cita fragmentos del otro | [A] + [L] |
| 3.11 | Escenario F: con LM Studio parado, el asistente indica "IA no disponible" y la búsqueda textual funciona | [A] + [M] |
| 3.12 | La respuesta se guarda en el historial con sus `chunk_id`, modelo y fecha; si se elimina un documento citado, el historial lo indica | [A] |
| 3.13 | JSON inválido del modelo → un reintento y después respuesta degradada, sin error 500 | [A] |
| 3.14 | `base_url` remota bloqueada también tras resolución DNS | [A] |
| 3.15 | Conjunto de evaluación con ≥ 20 preguntas sintéticas: se informa recuperación@k, exactitud de citas y respuestas sin evidencia correctas, con los valores medidos | [L] informe en `tests/rag_eval/` |
| 3.16 | Latencia de una respuesta típica medida y anotada (sin compromisos previos) | [L] |
| 3.17 | El razonamiento del modelo (`<think>`, `reasoning_content`) nunca se muestra ni se guarda | [A] |

### Fase 4 — Base de conocimiento

Diseño (ADR 0009): entidades + aserciones con evidencia. La extracción la hace el modelo
local fragmento a fragmento, pero **el código decide qué se acepta**: vocabulario cerrado
de tipos y predicados, y la cita literal y los nombres deben aparecer en el fragmento. Se
lanza a petición (por documento o por espacio) para no ocupar la GPU sin necesidad. Los
pasos ordenados de procedimiento quedan para la Fase 5 (guías de trabajo).

| # | Criterio | Verificación |
|---|---|---|
| 4.1 | Extraer un documento sintético crea entidades (persona, equipo, proceso…) y aserciones «pendientes», cada una con su cita literal, que aparece en el fragmento, y enlace a él | [A] modelo simulado; [L] modelo real |
| 4.2 | Un hecho cuya cita o cuyos nombres no aparecen en el fragmento se descarta (no se inventan nombres) | [A] |
| 4.3 | Tipos o predicados fuera del vocabulario cerrado se descartan | [A] |
| 4.4 | Lo extraído nace «pendiente»; solo el usuario lo verifica o rechaza; un rechazado no se vuelve a proponer al reextraer | [A] |
| 4.5 | Reextraer un documento es idempotente: no duplica entidades, aserciones ni evidencias | [A] |
| 4.6 | Las fichas de persona, equipo y proceso muestran relaciones navegables en ambos sentidos, con estado y origen visibles | [A] + [M] |
| 4.7 | Alta manual de entidades y relaciones (origen «manual»), diferenciada visualmente de lo extraído | [A] |
| 4.8 | Dos documentos distintos que atribuyen la misma aprobación a responsables distintos generan un conflicto en «Pendientes», sin resolverlo; el usuario lo resuelve | [A] |
| 4.9 | Al eliminar o sustituir un documento, las aserciones cuya única evidencia era él pasan a «obsoleta» y aparecen en «Pendientes»; las que tienen otra evidencia se mantienen | [A] |
| 4.10 | «Pendientes» muestra lagunas: procesos sin responsable, personas sin equipo, herramientas sin responsable, conflictos abiertos | [A] |
| 4.11 | Aislamiento: las entidades de un espacio no aparecen en otro ni son accesibles por URL | [A] |
| 4.12 | Sin IA, la extracción queda en cola y se reintenta sin gastar intentos | [A] |
| 4.13 | El asistente aprovecha el conocimiento verificado: si la pregunta nombra una entidad, las evidencias de sus aserciones verificadas entran en el contexto y se pueden citar | [A] |
| 4.14 | Explorador y páginas de Personas y equipos, Procesos y Procedimientos navegables, con buscador y contadores reales | [A] + [M] |
| 4.15 | Calidad de la extracción medida con el modelo real sobre el corpus sintético: hechos esperados encontrados y propuestas descartadas por el validador | [L] informe |

### Fase 5 — Productividad diaria

Lo personal (notas, pasos propios, pendientes de aprendizaje) nunca se convierte en
conocimiento corporativo ni se usa como fuente del asistente; se muestra siempre
diferenciado. La comparación de documentos es determinista (sin IA).

| # | Criterio | Verificación |
|---|---|---|
| 5.1 | Notas personales en un documento, una entidad o sueltas: crear, editar y borrar; se muestran con estilo distinto y no aparecen como fuentes del asistente | [A] + [M] |
| 5.2 | Favoritos de documentos, entidades y conversaciones: marcar, desmarcar y verlos en una página y en el inicio | [A] |
| 5.3 | Pendientes de aprendizaje registrados por el usuario: crear, marcar como aprendido, enlazar con un documento o entidad | [A] |
| 5.4 | «¿Qué tengo pendiente de aprender?» en el asistente responde solo con los pendientes registrados, sin llamar al modelo; si no hay, lo dice | [A] |
| 5.5 | Las preguntas del asistente sin evidencia aparecen en «Preguntas sin resolver» y en «Pendientes de revisión»; se pueden marcar como resueltas | [A] |
| 5.6 | Guía de un procedimiento: pasos propuestos desde un documento por el modelo, cada uno con cita literal presente en el documento; nacen pendientes y se verifican o rechazan; pasos inventados se descartan | [A] modelo simulado; [L] modelo real |
| 5.7 | Pasos propios del usuario en la guía, diferenciados de los corporativos; reordenables | [A] + [M] |
| 5.8 | La guía reúne pasos, responsables y aprobaciones (hechos verificados) y documentos de referencia | [A] |
| 5.9 | Comparar dos documentos o dos versiones muestra por apartados qué se añadió, eliminó o cambió | [A] |
| 5.10 | Búsqueda entre espacios: solo en los espacios que el usuario marque y a los que pertenece; cada resultado indica su espacio; queda registrada en la auditoría sin el texto de la consulta | [A] |
| 5.11 | Aislamiento: notas, favoritos, pendientes y guías de un espacio no son accesibles desde otro | [A] |

### Fase 6 — Habilidades y automatización controlada

Las «habilidades» son funciones con entradas validadas, salida estructurada, registro de
ejecución y sin efectos laterales; las que usan IA validan en código sus citas. El análisis
de documentos se aísla con bubblewrap (ADR 0015) en lugar de Docker.

| # | Criterio | Verificación |
|---|---|---|
| 6.1 | Cada habilidad declara nombre, descripción, entradas y salida; cada ejecución queda registrada (habilidad, destino, estado, duración, modelo, error saneado) y se puede consultar | [A] |
| 6.2 | Matriz RACI determinista desde hechos verificados (y opcionalmente pendientes, marcados), exportable a CSV | [A] |
| 6.3 | Exportar a Markdown una guía, una ficha o una conversación (descarga, sin enlaces externos) | [A] |
| 6.4 | Resumen de documento con IA: cada frase cita fragmentos del propio documento; citas inválidas descartadas | [A] simulado; [L] real |
| 6.5 | Glosario con IA: cada término con su definición y cita literal presente en el documento; los no fundamentados se descartan | [A] simulado; [L] real |
| 6.6 | Resumen de cambios entre versiones con IA sobre la comparación determinista; cada frase remite a apartados que existen en la comparación | [A] simulado; [L] real |
| 6.7 | Sin IA, las habilidades de IA informan y las deterministas funcionan | [A] |
| 6.8 | Diagrama de responsabilidades (quién es responsable, aprueba o participa en qué) y diagrama de pasos de una guía, como SVG generado en el servidor, sin recursos externos ni estilos en línea | [A] + [M] |
| 6.9 | Procesamiento incremental: al reprocesar o subir una versión, los fragmentos con texto idéntico reutilizan su vector (no se recalculan) | [A] |
| 6.10 | Al subir una versión, los hechos cuya cita sigue en un fragmento idéntico conservan su evidencia en la nueva versión y no pasan a obsoletos | [A] |
| 6.11 | El historial del asistente señala las fuentes que ahora están sustituidas | [A] |
| 6.12 | El análisis de documentos se ejecuta en un proceso aislado (sin red, sistema de archivos de solo lectura, límites de memoria y tiempo); un documento que excede los límites acaba en error sin afectar al worker | [A] |
| 6.13 | Menú lateral con grupos plegables que recuerdan su estado | [M] |

### Fase 7 — Conectores, copias de seguridad, rendimiento y despliegue

Decisiones del 28-11-2026: conectores **solo locales** (las integraciones cloud quedan como
punto de extensión); **OCR con Tesseract** dentro del aislamiento; **SQLCipher se evalúa** en
un *spike* con ADR, sin cifrar las bases de la aplicación en esta fase.

| # | Criterio | Verificación |
|---|---|---|
| 7.1 | Formatos XLSX, PPTX, CSV, JSON y EML: validación por contenido (macros, ZIP, DTD, anidación), extracción con apartados (hoja, diapositiva, filas, clave, cabecera/mensaje); adjuntos de correo listados y nunca abiertos | [A] |
| 7.2 | OCR opcional de PDF sin texto con Tesseract (español), dentro del aislamiento y con límite de páginas; sin Tesseract, aviso y documento con advertencias | [A] + [M] |
| 7.3 | Conector de carpeta local por espacio: importa ficheros nuevos, crea versión nueva si cambian, ignora los no admitidos (con informe) y nunca borra; sincronización a petición (web y CLI) | [A] |
| 7.4 | Copia de seguridad completa con NEXO en marcha (API de copia de SQLite), manifiesto con SHA-256, permisos `0600` y rotación; verificación y restauración en un directorio de datos vacío | [A] |
| 7.5 | Exportar un espacio a un archivo y reimportarlo como espacio nuevo; la importación valida manifiesto, hashes, versión de esquema y rutas (sin *path traversal*) | [A] |
| 7.6 | Rendimiento medido y documentado: indexación, búsqueda léxica e híbrida con 10 000 fragmentos y memoria del worker (`docs/RENDIMIENTO.md`) | [A] perf |
| 7.7 | Configuración muestra el modelo del índice de cada espacio y avisa si difiere del configurado o si el configurado no está en LM Studio | [A] |
| 7.8 | Servicio systemd de usuario endurecido generado por `nexo service install` (sin activarlo sin permiso); `nexo service status` | [A] + [M] |
| 7.9 | SQLCipher evaluado (compatibilidad con FTS5 y `sqlite-vec`, rendimiento, gestión de clave) y decisión en ADR 0016 | [M] |

### Fase 8 — Cifrado en reposo e importación web

Decisiones del 29-11-2026: `cryptography` y `sqlcipher3`; desbloqueo con la contraseña de
acceso; clave desbloqueada en memoria temporal (ADR 0017).

| # | Criterio | Verificación |
|---|---|---|
| 8.1 | `nexo encryption enable` cifra las bases (SQLCipher) y los originales existentes; ni la base ni los originales contienen texto legible; la búsqueda, el índice semántico y la descarga siguen funcionando | [A] |
| 8.2 | Iniciar sesión desbloquea; cerrar sesión, `nexo lock` o reiniciar bloquean; bloqueado, la web pide la contraseña y el worker no procesa | [A] |
| 8.3 | Clave de recuperación (una sola vez) que permite fijar una contraseña nueva; acceso para más usuarios (`add-user`) | [A] |
| 8.4 | Copias siempre cifradas, restaurables en otro directorio con la contraseña o la clave de recuperación; manipulación detectada; no se hacen con NEXO bloqueado | [A] |
| 8.5 | Exportaciones cifradas con una frase (mín. 10 caracteres); importación con la frase, recifrado con las claves del equipo | [A] |
| 8.6 | Importación de espacios desde la web (archivo, frase, nombre), con límite propio (`NEXO_MAX_IMPORT_MB`) | [A] + [M] |

### Fase 9 — Base global cifrada y calidad de la IA

Peticiones del 29-11-2026: cifrar la base global; dejar la instancia limpia con
«Conocimiento personal» como espacio por defecto; ampliar la evaluación y calibrar la
búsqueda; mejorar el prompt de extracción y probar otro modelo (`qwen/qwen3-4b-2507`,
descargado por el usuario); contradicciones; resumen y glosario de documentos largos;
comparación palabra a palabra (ADR 0018).

| # | Criterio | Verificación |
|---|---|---|
| 9.1 | Con el cifrado activado, `nexo.db` no contiene texto legible (nombres de espacios); bloqueado, nada puede abrirla; `nexo encryption enable` la cifra también en instalaciones cifradas antes | [A] |
| 9.2 | Con NEXO bloqueado, el inicio de sesión comprueba la contraseña contra el llavero y desbloquea; los intentos fallidos se limitan (5 en 5 min), no revelan si el usuario existe y pasan a la auditoría al desbloquear | [A] |
| 9.3 | Una sesión abierta cuando NEXO se bloquea vuelve al inicio de sesión; `/desbloquear` redirige a él | [A] |
| 9.4 | Cada usuario nuevo empieza con el espacio «Conocimiento personal»; la instancia de desarrollo solo contiene ese espacio vacío | [A] + [M] |
| 9.5 | Corpus de evaluación ampliado (23 documentos, 84 preguntas con distractores y 13 sin respuesta); calibración documentada en `CALIBRATION.md` y aplicada | [L] |
| 9.6 | Prompt de extracción v2 (apartado como sujeto, tabla de verbos, ejemplos) comparado con el v1 y con `qwen3-4b-2507` | [L] |
| 9.7 | No se marcan como contradicción las aprobaciones acumulativas («además», «también»), las fuentes que nombran a ambos ni la delegación jerárquica | [A] |
| 9.8 | Resumen y glosario leen el documento entero por partes; los largos se ejecutan en segundo plano y la página muestra el progreso | [A] |
| 9.9 | La comparación marca las palabras quitadas y añadidas dentro de un párrafo editado; el resumen de cambios con IA las recibe | [A] |

### 4.1. Estado de los criterios (27-11-2026)

Ejecución: `uv run pytest` → **82 pruebas en verde** (incluida la e2e de `nexo serve`), Ruff
sin errores, más una prueba manual con `nexo serve` y curl sobre datos sintéticos.

| Fase 1 | Estado |
|---|---|
| 1.1–1.15, 1.18–1.20 | ✅ Cubiertos por pruebas automáticas (1.1 y 1.2 también comprobados a mano: `ss` muestra solo `127.0.0.1`) |
| 1.16 Modo claro/oscuro | ✅ Comprobado en Edge el 27-11-2026 (y persistente) |
| 1.17 Sin recursos externos | ✅ Automático en plantillas y CSS; la pestaña Red no se ha revisado a mano |

| Fase 2 (vertical) | Estado |
|---|---|
| 2.2–2.19 | ✅ Cubiertos por pruebas automáticas (TXT, MD, PDF y DOCX; bomba ZIP, macros y XXE en 2.4; versiones en 2.17) |
| 2.1 | ✅ Todos los formatos con pruebas automáticas; arrastrar y soltar, DOCX y nueva versión comprobados a mano en Edge |
| 2.20 | ✅ Prueba automática `tests/security/test_logging.py` (sin texto, nombres de fichero ni rutas) |
| 2.21 | ✅ Medido: 1 000 fragmentos, mediana 5,6 ms y peor caso 7,3 ms (`uv run pytest -m perf -s`) |

| Fase 3 | Estado |
|---|---|
| 3.1 | ✅ *Spike* `spikes/sqlite_vec_spike.py`: KNN sobre 10 000 × 1 024 en ~30 ms; borrado por *trigger* (ADR 0004) |
| 3.2–3.4, 3.8, 3.10–3.14, 3.17 | ✅ Pruebas automáticas con proveedores simulados (`test_semantic`, `test_assistant`, `test_ai_adapter`, `test_citations`) |
| 3.5 | ✅ `tests/llm` (paráfrasis encontrada por la híbrida y no por la léxica estricta) |
| 3.6, 3.7, 3.9 | ✅ Controles deterministas en pruebas por defecto + comportamiento real en `tests/llm` (`uv run pytest -m llm`, 5/5) y revisión en Edge |
| 3.15 | ✅ `tests/rag_eval/REPORT.md`: recuperación@8 17/17, respuesta 16/17, citas 17/17, sin documentación 5/5 |
| 3.16 | ✅ Mediana 13,2 s, máximo 28,6 s por respuesta (qwen3.5-4b, contexto 8 k, GTX 1050) |

| Fase 4 | Estado |
|---|---|
| 4.1–4.14 | ✅ Pruebas automáticas con modelo simulado (`tests/integration/test_knowledge.py`, 14 pruebas) y revisión en Edge (extracción, verificación, rechazo, fichas) |
| 4.15 | ✅ `tests/rag_eval/KNOWLEDGE_REPORT.md`: 4/9 hechos de referencia; de 11 propuestas aceptadas, 8 correctas; ningún nombre inventado aceptado; ~8,5 s por fragmento |

| Fase 5 | Estado |
|---|---|
| 5.1–5.5, 5.7–5.11 | ✅ Pruebas automáticas (`test_personal.py`, `test_guides.py`, `test_compare_global.py`) y revisión en Edge |
| 5.6 | ✅ Modelo simulado (paso con cita inventada descartado) + modelo real (`tests/llm`, 4 pasos en orden, todos con cita literal) |

| Fase 6 | Estado |
|---|---|
| 6.1–6.3, 6.7 | ✅ Pruebas automáticas (`test_skills.py`): registro de ejecuciones, RACI con CSV neutralizado contra inyección de fórmulas, exportación Markdown saneada, IA no disponible |
| 6.4–6.6 | ✅ Modelo simulado (citas y términos inventados descartados) + modelo real (`tests/llm`, 9/9) |
| 6.8 | ✅ `test_diagrams.py` (SVG sin estilos en línea ni recursos externos); revisado en Edge |
| 6.9–6.11 | ✅ `test_incremental.py`: vectores reutilizados, evidencias reubicadas en la nueva versión, «Fuente sustituida» en el historial |
| 6.12 | ✅ `test_sandbox.py`: sin red, sin escritura, `NEXO_DATA_DIR` invisible, límites de tiempo y memoria acaban en error; `nexo sandbox-check` correcto en este equipo |
| 6.13 | ✅ Prueba de estructura sin *scripts* en línea; revisado en Edge |

| Fase 7 | Estado |
|---|---|
| 7.1 | ✅ `tests/unit/test_formats.py` (15 pruebas: macros, DTD, anidación JSON, HTML de correo, adjuntos) + subida, proceso y búsqueda de los cinco formatos |
| 7.2 | ✅ `tests/integration/test_ocr.py` (Tesseract 5.5, español): texto recuperado, límite de páginas, dentro del aislamiento y desactivable |
| 7.3 | ✅ `tests/integration/test_connectors.py`: rutas no permitidas, nuevos, versiones, sin borrados, eliminados no reimportados, enlaces y ocultos ignorados |
| 7.4 | ✅ `tests/integration/test_backup.py`: copia con permisos, verificación, rotación, restauración funcional, manipulación y *path traversal* detectados |
| 7.5 | ✅ Exportación web y CLI, importación con índice semántico; esquema manipulado (disparador añadido) rechazado aunque el manifiesto cuadre |
| 7.6 | ✅ `docs/RENDIMIENTO.md` (búsqueda en 10 000 fragmentos ≈ 35–40 ms; aislamiento ≈ 0,37 s por documento) |
| 7.7 | ✅ `tests/integration/test_models_panel.py` |
| 7.8 | ✅ Unidades generadas y validadas con `systemd-analyze verify`; no se han activado en este equipo (decisión del usuario) |
| 7.9 | ✅ `spikes/sqlcipher_spike.py` + ADR 0016: viable; implementado en la Fase 8 (ADR 0017) |

| Fase 8 | Estado |
|---|---|
| 8.1–8.3 | ✅ `tests/integration/test_encryption.py` (10 pruebas) y `tests/unit/test_crypto.py` (formato de flujo, manipulación, truncado, clave errónea) |
| 8.4–8.6 | ✅ `tests/integration/test_backup.py` (13 pruebas: copias cifradas, restauración con contraseña y con clave de recuperación, exportación/importación con frase, importación web) |

| Fase 9 (30-11-2026, 288 pruebas en verde) | Estado |
|---|---|
| 9.1–9.3 | ✅ `tests/integration/test_encryption.py` (base global ilegible y cerrada bloqueada, intentos limitados, usuario desconocido, cifrado tardío, sesión que vuelve al login) |
| 9.4 | ✅ `tests/integration/test_workspaces.py`; instancia `var/dev` limpia con un solo espacio vacío (falta [M] en Edge) |
| 9.5 | ✅ `tests/rag_eval/CALIBRATION.md` y `REPORT.md`: recuperación 71/71, respuestas 65/71 (92 %), citas 69/71, 13/13 sin inventar; se mantienen los valores |
| 9.6 | ✅ `tests/rag_eval/KNOWLEDGE_REPORT.md`: v1 12/22, v2 16/22 con 0 aprobaciones dudosas; `qwen3-4b-2507` 16/22 pero 2,6 veces más lento; se queda `qwen3.5-4b` |
| 9.7 | ✅ `tests/integration/test_knowledge.py` (tres heurísticas; fallan si se desactivan) |
| 9.8 | ✅ `tests/integration/test_skills.py` (documento largo en segundo plano, cobertura) |
| 9.9 | ✅ `tests/integration/test_compare_global.py` (diferencias por palabras) |

## 5. Incidencias abiertas

- Fase 0: la llamada de prueba a `/v1/embeddings` provocó la carga JIT del modelo de
  embeddings en LM Studio (ver `docs/ENTORNO.md`).
- Fase 0: el sandbox de Claude Code no estaba activo en la sesión (falta `socat`, sesión abierta
  en el directorio padre).
- ~~Fase 0: el chat local iba a ≈ 1,3 tokens/s~~ Resuelto: 15–17 tokens/s con contexto de 8 k y razonamiento desactivado.
- Revisión de la interfaz (27-11-2026, Edge): corregidos el espaciado del login y de la
  búsqueda del inicio, las horas en UTC y la barra lateral. Arrastrar y soltar comprobado y
  coincidencias resaltadas también en el título del apartado.
- Fase 1: `.claude/settings.json` sigue sin `uv run pytest` / `uv run ruff` en `allow`
  (cambio de permisos bloqueado para el asistente; hazlo tú).
- Fase 1: durante la prueba real LM Studio dejó de responder en `localhost:1234`; NEXO lo
  mostró correctamente como «IA no disponible».
- Fase 3: el asistente responde cada pregunta sin el historial de la conversación (decisión de
  seguridad); las preguntas de seguimiento deben ser autocontenidas.
- ~~Fase 3: el umbral semántico y el corte de contexto eran iniciales~~ Calibrados en la
  Fase 9 (84 preguntas): se mantienen 0,70 / 8 fragmentos / 3 por documento (92 % de
  respuestas correctas, 13/13 sin inventar). El umbral no separa las preguntas sin
  respuesta; eso lo hacen el modelo y la validación de citas.
- Fase 4: la extracción con `qwen3.5-4b` era conservadora. En la Fase 9, con el prompt v2,
  encuentra 16/22 hechos de referencia (antes 12/22) y ninguna aprobación dudosa; sigue
  dejando hechos sin encontrar, así que todo pasa por revisión humana.
- Fase 4: la detección de contradicciones es heurística. Desde la Fase 9 no marca las
  aprobaciones acumulativas, las fuentes que nombran a ambos sujetos ni la delegación
  jerárquica; otros casos legítimos se resuelven con «Las dos son válidas».
- Pruebas `-m llm`: un fallo intermitente observado una vez (modelo no determinista y GPU
  compartida con el servidor); tres ejecuciones seguidas posteriores en verde.
- ~~Fase 5: el menú lateral ya es largo~~ Resuelto en la Fase 6 con grupos plegables.
- ~~Fase 5: la comparación es por párrafos (sin diferencias palabra a palabra)~~ Resuelto
  en la Fase 9.
- Fase 6: el aislamiento depende de los espacios de nombres de usuario sin privilegios; en
  modo `auto`, si `bwrap` no está, se analiza sin aislar y se avisa en el log (usa
  `NEXO_PARSER_SANDBOX=required` para impedirlo).
- ~~Fase 6: el resumen y el glosario usan como mucho los primeros fragmentos del documento~~
  Resuelto en la Fase 9: leen el documento entero por partes (hasta unos 100 000 caracteres).
- ~~Fase 7: copias y `.nexo` sin cifrar; importación solo por CLI~~ Resuelto en la Fase 8.
- Fase 8: el cifrado es tan fuerte como la contraseña de acceso (ADR 0017); con 4 caracteres
  es débil frente a quien copie `keyring.json`. Cambiarla por una frase larga.
- ~~Fase 8: la base global (usuarios, nombres de espacios, auditoría) no se cifra~~ Resuelto en la Fase 9 (ADR 0018).
- Fase 8: la copia diaria programada falla si NEXO está bloqueado (tras reiniciar, hasta
  iniciar sesión o ejecutar `nexo unlock`).
- Fase 7: la sincronización de carpetas es a petición (botón o `nexo sync`); no vigila
  cambios en tiempo real. Con el servicio systemd puede programarse.
- Fase 7: el OCR depende de la calidad del escaneo; el texto obtenido se marca con una
  advertencia y conviene revisarlo.
- Fase 6: el resumen de cambios solo ve los apartados modificados, recortados a 2 500
  caracteres cada uno.
- ~~Revisión funcional (02-12-2026): enlaces «Ver fuente» largos que metían la tarjeta de la
  ficha de entidad bajo el panel lateral; sin separación entre tarjetas en «Mis notas» y
  «Pendientes de aprendizaje»~~ Resuelto el 02-12-2026.
- Rendimiento en la instancia real (02-12-2026): `qwen3.5-4b` no cabe entero en la VRAM
  (25 capas en GPU) y genera a ≈ 11 tokens/s; con carga JIT, la primera pregunta tras la
  descarga por inactividad tarda unos 20 s más.
- Los commits anteriores al 02-12-2026 conservan en el historial detalles del entorno local y
  el nombre del primer cliente; la versión actual está anonimizada. Borrarlos del historial
  exige reescribirlo y forzar el *push*.
- Cambios de plantillas: `nexo serve` las carga al arrancar; tras actualizar el código hay
  que reiniciarlo (el CSS se versiona solo).

## 6. Al retomar el proyecto

1. Terminar la revisión funcional con la documentación real (asistente con citas, búsqueda
   exacta de identificadores, habilidades, extracción y revisión de hechos) y cerrar la
   Fase 9; corregir lo que salga con reproducciones sintéticas, nunca leyendo los datos
   reales.
2. Acciones del usuario pendientes de §3: contraseña larga, BitLocker, carga JIT.
3. Mejoras aplazadas: servicio systemd (arranque, copia diaria y sincronización programada),
   sincronización automática de carpetas, ajuste de la descarga de capas a GPU en LM Studio.
4. Mejoras de calidad abiertas en §5: extracción (16/22 hechos), contradicciones heurísticas,
   preguntas de seguimiento sin historial, resumen de cambios limitado a los apartados
   modificados.
