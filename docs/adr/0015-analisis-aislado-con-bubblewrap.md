# ADR 0015 — Análisis de documentos aislado con bubblewrap

- Estado: **aceptado** (Fase 6, 28-11-2026). Concreta el uso futuro previsto en el ADR 0013.
- Fecha: 28-11-2026

## Contexto

PyMuPDF y los lectores de DOCX procesan ficheros no confiables. Hasta la Fase 5, un fichero
que explotara un fallo del analizador se ejecutaba con los permisos del usuario de WSL2
(riesgo residual de `SECURITY.md`). El ADR 0013 reservaba Docker para aislarlo, pero el motor
de Docker Desktop no siempre está en marcha, arrancar un contenedor por documento añade
segundos y la imagen tendría que mantenerse en paralelo al entorno de `uv`.

`bubblewrap` (`bwrap`) ya está instalado en WSL2 y funciona **sin privilegios** (espacios de
nombres de usuario). Se comprobó el 28-11-2026: red inaccesible, sistema de archivos de solo
lectura y PyMuPDF importable dentro del entorno aislado.

## Decisión

- Cada extracción se ejecuta en un proceso hijo (`python -I -m nexo.ingestion.sandbox_child`)
  dentro de `bwrap --unshare-all --die-with-parent --new-session --clearenv`:
  - sin red (espacio de nombres de red vacío) ni IPC/PID compartidos;
  - vista de solo lectura de `/usr`, `/lib*`, el entorno virtual y el código de NEXO;
  - el documento se monta, solo lectura, en `/entrada/documento`; **`NEXO_DATA_DIR` y la
    carpeta personal no existen** dentro del entorno; `/tmp` es un `tmpfs` privado;
  - límites `RLIMIT_AS` (`NEXO_PARSER_MEMORY_MB`, 1024 por defecto), `RLIMIT_CPU` y tiempo
    real (`NEXO_PARSER_TIMEOUT_S`, 120 s); sin volcados de memoria.
- El hijo devuelve un único objeto JSON por la salida estándar (texto + estructura); la salida
  se limita a 64 MB. Cualquier fallo, límite superado o salida inválida se convierte en
  `ExtractionError` con un mensaje en español; el worker marca el documento en error y sigue.
- `NEXO_PARSER_SANDBOX`: `auto` (por defecto: aísla si hay `bwrap`, si no avisa en el log y
  analiza en el proceso), `required` (sin `bwrap` el documento acaba en error) u `off`.
- `nexo sandbox-check` comprueba el aislamiento en el equipo.

## Alternativas

- **Docker** (`--network none`, `--read-only`): aislamiento equivalente o mayor, pero depende de
  que el motor esté arrancado, añade latencia por documento y otra imagen que mantener. Se
  mantiene como opción si se necesita OCR empaquetado (ADR 0013).
- **Solo `resource` + subproceso**: limita memoria y tiempo, pero no la red ni el acceso a
  ficheros.
- **seccomp propio**: más fino, pero más complejo de mantener; `bwrap` puede añadirse un filtro
  más adelante.

## Consecuencias

- Un fichero malicioso, como mucho, agota o hace caer su propio proceso hijo, sin red ni
  acceso a los datos de otros espacios.
- Coste: unos 150–300 ms por documento (arranque del intérprete); despreciable frente al
  cálculo de *embeddings*.
- El aislamiento depende de que el núcleo permita espacios de nombres de usuario sin
  privilegios (sí en WSL2). En `auto`, si no estuviera disponible, se registra un aviso.
- Riesgo residual: un fallo del propio núcleo o de `bwrap`. Se mitiga con actualizaciones del
  sistema.
