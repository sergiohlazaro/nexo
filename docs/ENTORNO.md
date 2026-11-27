# Entorno de desarrollo

Inspección realizada el **27-11-2026** (Fase 0) desde Claude Code, en el propio WSL2. Los
valores marcados como *suposición* no se han podido comprobar directamente.

## 1. Sistema

| Elemento | Resultado |
|---|---|
| Windows | 11, compilación 10.0.22631 (23H2) |
| WSL | 3.0.5.0, kernel 6.18.58.1-microsoft-standard-WSL2, WSLg 1.0.79 |
| Distribución | Debian GNU/Linux 13 (trixie), 13.7 |
| systemd | Activo (`/etc/wsl.conf`: `[boot] systemd=true`) |
| `.wslconfig` | `memory=9GB`, `processors=6`, `swap=4GB`, `networkingMode=mirrored` |
| Ubicación del proyecto | `/home/ch3d1p3/Proyectos/nexo/nexo-kit`, en ext4 del disco virtual de WSL2 (`/dev/sdd`). **No** está bajo `/mnt/c` ✅ |
| Git | 2.47.3, `user.name` configurado. **El directorio aún no es un repositorio** |

## 2. Python y herramientas

| Elemento | Resultado |
|---|---|
| Python del sistema | 3.13.5 (`/usr/bin/python3.13`), `venv` y `ensurepip` disponibles |
| Python gestionado por uv | 3.12.16 instalado en `~/.local/share/uv/python` |
| uv | 0.13.9 ✅ |
| pip | 25.1.1 (del sistema; no se usará para el proyecto) |
| ripgrep | Disponible |
| CLI `sqlite3` | No instalada (no es necesaria; se usa el módulo de Python) |

## 3. SQLite desde Python

| Comprobación | Python 3.13 del sistema | Python 3.12 de uv |
|---|---|---|
| Versión de SQLite | 3.46.1 | 3.53.1 |
| FTS5 compilado | ✅ | ✅ |
| `enable_load_extension` disponible y activable | ✅ | ✅ |
| `fts5(tokenize='unicode61 remove_diacritics 2')` | ✅ | no probado |
| `fts5(tokenize='trigram')` | ✅ | no probado |

`RETURNING` (≥ 3.35) y la opción `remove_diacritics` del tokenizador `trigram` (≥ 3.45) están
disponibles en ambas. `sqlite-vec` **no se ha probado** porque requiere instalar el paquete
(pendiente de autorización; ver ADR 0004).

## 4. Hardware

| Elemento | Resultado |
|---|---|
| CPU | Intel Core i7-7700HQ @ 2.80 GHz (4 núcleos / 8 hilos en el anfitrión; 6 hilos asignados a WSL2) |
| RAM anfitrión | 15,9 GB totales; **≈ 2 GB libres** en Windows en el momento de la medición |
| RAM WSL2 | 8,7 GiB visibles (límite de 9 GB en `.wslconfig`), 6,6 GiB disponibles, 4 GiB de swap |
| GPU | NVIDIA GeForce GTX 1050, **4 GB de VRAM**, controlador 572.42. Visible desde WSL2 en `/usr/lib/wsl/lib/nvidia-smi` (no está en el `PATH`) |
| VRAM en uso | 3,6 / 4,0 GB con los dos modelos de LM Studio cargados |
| Disco | 1 TB virtual, 943 GB libres |

## 5. Sandbox de Claude Code

| Elemento | Resultado |
|---|---|
| bubblewrap | Instalado (`/usr/bin/bwrap`) ✅ |
| socat | 1.8.0.3, instalado el 27-11-2026 tras la inspección ✅ |
| AppArmor `apparmor_restrict_unprivileged_userns` | No aplica (Debian, sin `sysctl` instalado; la clave no existe) |
| Sandbox efectivo en esta sesión | **No activo**: la llamada a `localhost:1234` funcionó sin aislamiento. Además, la sesión se abrió en el directorio padre `~/Proyectos/nexo`, así que `.claude/settings.json` del kit (permisos `deny`, hooks y sandbox) probablemente **no se ha aplicado** |

## 6. Docker

CLI 29.9.3 y socket `/var/run/docker.sock` presentes, con contexto `desktop-linux` (Docker
Desktop). `docker info` no respondió en 120 s: el motor no estaba en marcha o no respondía.
Solo se anota; no se usa en el MVP.

## 7. Red WSL2 ↔ Windows

- `networkingMode=mirrored` **activo** (interfaz de bucle con `10.255.255.254`, misma IP de LAN
  que el anfitrión, `localhost:1234` responde).
- Hay una interfaz `eth0 10.2.0.2/32` con ruta `0.0.0.0/1`: parece una **VPN activa** en
  Windows, reflejada por el modo mirrored. No afecta a NEXO, pero conviene saberlo.
- Comprobación indicativa de exposición: `http://192.168.1.101:1234` (IP de LAN) **rechaza la
  conexión** → LM Studio no parece estar sirviendo en la red local ✅.
- Consecuencia del modo mirrored: un servicio de WSL2 en `127.0.0.1` es accesible también desde
  `localhost` de Windows (así funciona el navegador), y por tanto desde **cualquier proceso o
  página web** del anfitrión. Esto condiciona el modelo de amenazas (ver `SECURITY.md`).

## 8. LM Studio

`GET http://localhost:1234/v1/models` responde. Detalle vía `/api/v0/models`:

| Modelo | Tipo | Arquitectura | Cuantización | Contexto máx. | Estado inicial |
|---|---|---|---|---|---|
| `qwen3.5-4b` | chat (LLM) | qwen35 | Q4_K_S | 262 144 | cargado |
| `text-embedding-nomic-embed-text-v1.5` | embeddings | nomic-bert | Q4_K_M | 2 048 | **no cargado** |

> **Incidencia:** la prueba de embeddings provocó que LM Studio **cargara el modelo de
> embeddings bajo demanda (JIT)**. No se descargó nada, pero sí se cargó en memoria sin tu
> autorización previa. Puedes descargarlo de memoria desde LM Studio. Para evitarlo en el
> futuro, desactiva la carga JIT en la configuración del servidor de LM Studio y el adaptador
> de NEXO comprobará el estado antes de pedir embeddings.

### 8.1. Embeddings: ¿sirve para español?

`nomic-embed-text-v1.5` es un modelo **entrenado principalmente en inglés**. Prueba rápida
(dimensión 768, prefijos `search_query:` / `search_document:`), similitud coseno con la
consulta *«¿Quién aprueba una excepción de seguridad?»*:

| Frase | Coseno |
|---|---|
| Las excepciones a la política de seguridad deben ser autorizadas por el CISO. | 0,747 |
| Para dar de alta un acceso a una aplicación se abre un ticket… | 0,650 |
| La solicitud de vacaciones se tramita en el portal de RR. HH. | 0,559 |
| El comedor de la oficina abre de 13:00 a 15:30. | 0,535 |
| *Security policy exceptions must be authorized by the CISO.* (inglés) | 0,532 |

Ordena bien el caso evidente, pero el margen con frases irrelevantes es estrecho (0,53–0,65) y
la equivalencia entre idiomas es nula. **Conclusión: no es adecuado para NEXO.** Se necesita un
modelo multilingüe (recomendaciones en el ADR 0007).

### 8.2. Chat: rendimiento medido

Una petición de prueba (38 tokens de entrada, `max_tokens=200`):

- **153,7 s → ≈ 1,3 tokens/s.** Inutilizable para un asistente interactivo.
- El modelo es de **razonamiento**: gastó 193 de los 200 tokens en pensamiento y devolvió
  contenido vacío. `/no_think` en el prompt de sistema no lo desactivó.

Causas probables (una sola medición, sin aislar):

1. Contexto configurado a 262 144 tokens: la caché KV no cabe en 4 GB de VRAM y LM Studio
   descarga capas a CPU.
2. Los dos modelos compiten por la VRAM (3,6 / 4 GB en uso).
3. Windows con ≈ 2 GB de RAM libre (WSL2 reserva hasta 9 GB) → posible paginación.

### 8.3. Modelos disponibles en disco (`D:\LLMs\modelos`)

Inventario del 27-11-2026, leído de las cabeceras GGUF sin cargar nada. LM Studio los lista
todos (`/api/v0/models`) en estado `not-loaded`.

| Fichero | Identificador en LM Studio | Tipo | Parámetros | Dimensión | Contexto | Notas |
|---|---|---|---|---|---|---|
| `gpustack/bge-m3-GGUF/bge-m3-Q8_0.gguf` (0,59 GB) | `text-embedding-bge-m3` | embeddings | 567 M | 1024 | 8 192 | Multilingüe, arquitectura BERT, *pooling* CLS. No necesita prefijos |
| `Qwen/Qwen3-Embedding-0.6B-GGUF/Qwen3-Embedding-0.6B-Q8_0.gguf` (0,60 GB) | `text-embedding-qwen3-embedding-0.6b` | embeddings | 0,6 B | 1024 | 32 768 | Multilingüe, *pooling* último token. Las consultas deben llevar una instrucción (`Instruct: …\nQuery: …`) |
| `unsloth/Qwen3.5-4B-GGUF/Qwen3.5-4B-Q4_K_S.gguf` (2,41 GB) | `qwen3.5-4b` | chat | 4 B | 2560 | 262 144 | Modelo de razonamiento; su plantilla admite `enable_thinking`, así que el razonamiento se puede desactivar desde la petición |
| `lmstudio-community/Qwen3.5-4B-GGUF/mmproj-Qwen3.5-4B-BF16.gguf` (0,63 GB) | — | proyector de visión | 334 M | — | — | Solo para imágenes; NEXO no lo necesita |

El modelo `text-embedding-nomic-embed-text-v1.5` que también aparece en LM Studio no está en
esta carpeta (está en la ubicación por defecto de LM Studio) y queda descartado (§8.1).

### 8.4. Comparación de embeddings en español (27-11-2026)

Banco sintético: 12 pasajes inventados sobre seguridad, RR. HH. y operación, y 12 preguntas
formuladas con otras palabras (11 en español y 1 en inglés). Cada pregunta tiene un único
pasaje correcto. Margen = similitud del correcto menos la del mejor incorrecto. Los modelos
se cargaron bajo demanda con TTL de 120 s (autorizado).

| Modelo | Acierto en 1.ª posición | MRR | Margen medio | Margen mínimo | Carga + 1.ª petición | 12 pasajes |
|---|---|---|---|---|---|---|
| `bge-m3` | 12/12 | 1,000 | 0,112 | **0,058** | 3,5 s | 0,49 s |
| `Qwen3-Embedding-0.6B` (con instrucción en la consulta) | 12/12 | 1,000 | **0,166** | 0,028 | 2,1 s | 0,52 s |

Lectura: los dos recuperan bien en español y entre idiomas, a diferencia de nomic (§8.1).
Qwen3 separa más en promedio; bge-m3 tiene el peor caso más holgado y no necesita
instrucción. Con 12 preguntas la diferencia **no es concluyente**: se repetirá con el
conjunto de evaluación de la Fase 3 (criterio 3.15, ≥ 20 preguntas). Con los dos cargados
a la vez, la VRAM usada fue de 2,2 / 4 GB.

Conclusión: **ya hay dos modelos de embeddings multilingües adecuados**; no hace falta
descargar nada. Para chat solo hay `qwen3.5-4b`, que se usará con el razonamiento desactivado
y contexto reducido; su velocidad real se medirá al empezar la Fase 3.

### 8.5. Chat reconfigurado (Fase 3, 27-11-2026)

Con el contexto de `qwen3.5-4b` reducido a 8 192 tokens y `reasoning_effort: "none"`:
15–17 tokens/s y respuestas del asistente de 13 s de mediana (máximo 29 s) en la evaluación
de `tests/rag_eval/REPORT.md`.

## 9. Suposiciones

- BitLocker en `C:`: **no comprobado** (`Get-BitLockerVolume` requiere privilegios de
  administrador). Compruébalo con `manage-bde -status C:` en una consola de administrador.
- El estado del motor de Docker no se ha podido confirmar.
- La velocidad del modelo de chat tras reconfigurarlo es una estimación: con un modelo de
  3–4 B en Q4 totalmente en una GTX 1050 cabe esperar del orden de 10–20 tokens/s, pero
  **hay que medirlo** (Fase 3).
