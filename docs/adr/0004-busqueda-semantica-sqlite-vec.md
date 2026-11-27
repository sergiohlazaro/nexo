# ADR 0004 — Búsqueda semántica con sqlite-vec, detrás de una interfaz

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Volumen esperado: unos miles de fragmentos por espacio (orden 10³–10⁴), dimensiones
768–1024. Se quiere que vectores y fragmentos vivan en la misma base para borrar de forma
atómica y para que el aislamiento por espacio cubra también los vectores.

## Evaluación de `sqlite-vec`

- **Madurez:** proyecto de Alex Garcia (patrocinado por Mozilla Builders), versiones 0.1.x,
  **anterior a 1.0**. La API de `vec0` (tablas virtuales, columnas de metadatos, *partition
  keys*) ha cambiado entre versiones menores. Riesgo moderado: hay que fijar versión exacta.
- **Instalación en WSL2:** paquete `sqlite-vec` de PyPI con la extensión precompilada para
  Linux x86_64; se carga con `conn.enable_load_extension(True)` + `sqlite_vec.load(conn)`. El
  Python 3.13 del sistema y el 3.12 de uv permiten cargar extensiones (verificado). **No se ha
  instalado todavía** (pendiente de autorización).
- **Rendimiento:** `vec0` hace KNN por **fuerza bruta**. Con 10 000 vectores × 1024 `float32`
  (~40 MB) una consulta recorre todo en del orden de milisegundos a pocas decenas de
  milisegundos en esta CPU. Es despreciable frente a la latencia del LLM. Debe **medirse** en
  el *spike*, no prometerse.
- Sin claves foráneas en tablas virtuales: el borrado se hace con un *trigger* `AFTER DELETE
  ON chunk` que borra de `chunk_vec` en la misma transacción.

## Decisión

- Usar `sqlite-vec` con **versión fijada**, tabla `chunk_vec` (`vec0`) con `rowid = chunk.id`,
  distancia coseno y vectores normalizados.
- Acceso a través de una interfaz `VectorIndex` (`upsert`, `delete`, `knn`), con una
  implementación `SqliteVecIndex`.
- **Plan B documentado:** `BlobVectorIndex` que guarda los vectores como BLOB en una tabla
  normal y calcula el coseno en Python/NumPy. Con estos volúmenes es viable y elimina la
  dependencia nativa. Se activa solo si el *spike* falla o `sqlite-vec` se abandona.
- *Spike* al inicio de la Fase 3 (en `spikes/`): cargar la extensión en el venv, insertar
  10 000 vectores sintéticos, medir KNN y borrado por *trigger*.

## Alternativas

- **FAISS / hnswlib**: índices aproximados más rápidos, pero ficheros aparte, sin
  transaccionalidad con SQLite y innecesarios a esta escala.
- **Chroma / LanceDB / Qdrant local**: otro almacenamiento, otro proceso o más dependencias.
- **sqlite-vss**: abandonado en favor de `sqlite-vec`.

## Consecuencias

- Cambiar de modelo de embeddings implica crear una tabla `vec0` nueva con la nueva dimensión
  y reindexar el espacio.
- Las migraciones que toquen `chunk_vec` deben cargar la extensión en `env.py`.

## Resultado del *spike* (27-11-2026, Fase 3)

`spikes/sqlite_vec_spike.py` con `sqlite-vec` 0.1.9 (fijado en `uv.lock`) sobre el Python 3.13
del sistema:

| Medida | Resultado |
|---|---|
| Carga de la extensión | Correcta (`enable_load_extension` se vuelve a desactivar tras cargarla) |
| 10 000 vectores × 1 024 `float32` | 40 MB en disco |
| KNN k = 30, distancia coseno | mediana 29,6 ms · p95 31,2 ms · peor 32,9 ms |
| Autobúsqueda | el propio vector a distancia 0 |
| Borrado de 100 fragmentos | el *trigger* elimina sus 100 vectores en la misma transacción |

Se confirma la decisión; el plan B (BLOB + NumPy) no hace falta. La tabla `chunk_vec` se crea
al indexar el primer documento con la dimensión del modelo, y el modelo y la dimensión quedan
en `workspace_meta`. Cambiar de modelo exige reindexar el espacio (botón en el panel del
espacio).
