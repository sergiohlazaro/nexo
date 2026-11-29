# Rendimiento medido de NEXO

Equipo de desarrollo: WSL2 (Debian 13), 8 GB asignados a WSL, GPU GTX 1050 para LM Studio.
Datos sintéticos. Reproducible con `uv run pytest -m perf -s` (salvo la respuesta del
asistente, medida con `tests/rag_eval/run_eval.py`).

| Medida | Resultado | Fecha | Prueba |
|---|---|---|---|
| Búsqueda léxica, 1 000 fragmentos | mediana 6,1 ms · peor 8,1 ms | 29-11-2026 | `tests/perf/test_search_perf.py` |
| Búsqueda léxica, 10 000 fragmentos | mediana 38 ms · p95 40 ms | 29-11-2026 | `tests/perf/test_phase7_perf.py` |
| Búsqueda híbrida, 10 000 fragmentos (embeddings simulados de 1 024 dim.) | mediana 35 ms · p95 36 ms | 29-11-2026 | ídem |
| Indexación (extracción + fragmentación + FTS5) sin aislamiento | 48 ms por PDF de 21 páginas | 29-11-2026 | ídem |
| Indexación con aislamiento bubblewrap | 372 ms por PDF de 21 páginas | 29-11-2026 | ídem |
| OCR de una página escaneada (Tesseract, 200 ppp) | ≈ 0,3 s por página | 29-11-2026 | `tests/integration/test_ocr.py` |
| Copia de seguridad cifrada (20 documentos, ≈ 2,8 MB) | 0,12 s | 29-11-2026 | ídem |
| Activar el cifrado (20 documentos) | 0,11 s | 29-11-2026 | ídem |
| Desbloqueo (Argon2id 256 MiB, 3 pasadas) | ≈ 0,8 s al iniciar sesión | 29-11-2026 | — |
| Memoria máxima del proceso de pruebas (web + worker en uno) | ≈ 240 MB | 29-11-2026 | ídem |
| Embeddings reales (bge-m3) | no medido aparte; dominan el tiempo de indexación | — | — |
| Respuesta del asistente (qwen3.5-4b, contexto 8 k) | mediana 13,2 s · máx. 28,6 s | 27-11-2026 | `tests/rag_eval/REPORT.md` |

## Observaciones

- El aislamiento cuesta unos 0,3 s por documento: el arranque de un intérprete nuevo por
  documento. Se redujo de ≈ 1 s a ≈ 0,3 s haciendo ligero `import nexo` (Fase 7): el
  proceso aislado ya no carga Flask, SQLAlchemy ni Alembic.
- La búsqueda escala de forma aproximadamente lineal con FTS5 (6 ms → 38 ms al multiplicar
  por 10 los fragmentos); la parte semántica (`sqlite-vec`, KNN exacto) no es el cuello de
  botella a esta escala.
- El cuello de botella real es el modelo local: los embeddings al indexar y, sobre todo, la
  generación de respuestas (10–30 s con una GTX 1050).
