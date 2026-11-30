# Modelos probados

Resumen de los modelos de IA evaluados para NEXO (27–30-11-2026). Todos se ejecutan en
LM Studio, en Windows, con una GTX 1050 de 4 GB. Las pruebas usan solo documentos
sintéticos. El detalle de cada medición está en los documentos enlazados.

## Modelos en uso

| Uso | Modelo | Motivo |
|---|---|---|
| *Embeddings* (búsqueda semántica) | `text-embedding-bge-m3` (Q8_0, 1024 dim.) | Multilingüe, no necesita instrucción en la consulta y dio el mejor MRR en la calibración |
| Chat (asistente, extracción, guías, habilidades) | `qwen3.5-4b` (Q4_K_S, contexto 8 k, sin razonamiento) | 92 % de respuestas correctas, sin inventar, y la extracción más precisa y rápida de las probadas |

## *Embeddings*

| Modelo | Prueba | Resultado | Decisión |
|---|---|---|---|
| `nomic-embed-text-v1.5` | Fase 0: 5 frases, una consulta en español | Margen estrecho con frases irrelevantes (0,53–0,65); no relaciona español e inglés | Descartado: entrenado sobre todo en inglés |
| `bge-m3` | Fase 0: 12 preguntas parafraseadas | 12/12 en 1.ª posición, margen medio 0,112, mínimo 0,058 | **Elegido** |
| `Qwen3-Embedding-0.6B` | Fase 0: las mismas 12 preguntas | 12/12, margen medio 0,166, mínimo 0,028 | Empate; se repitió con más preguntas |
| `bge-m3` | Fase 9: 23 documentos, 71 preguntas con respuesta | Recuperación 100 %, MRR 0,919 (umbral 0,70, 8 fragmentos) | Se mantiene |
| `Qwen3-Embedding-0.6B` | Fase 9: el mismo corpus | Recuperación 100 %, MRR 0,897 | Algo peor; no se cambia |

Las preguntas sin respuesta quedan a una distancia que se solapa con las que sí la tienen
(0,32–0,76 frente a 0,21–0,53 con `bge-m3`). Por eso el umbral semántico no basta para
detectarlas: lo hacen el modelo de chat y la validación de citas.

## Chat: asistente

| Modelo y configuración | Resultado | Decisión |
|---|---|---|
| `qwen3.5-4b`, contexto 262 k, con razonamiento (Fase 0) | ≈ 1,3 tokens/s; gastaba la respuesta en razonar | Inutilizable así |
| `qwen3.5-4b`, contexto 8 k, sin razonamiento (Fase 3) | 15–17 tokens/s; respuesta en 13 s de mediana | **Elegido** |
| Mismo modelo, 84 preguntas (Fase 9), 8 fragmentos | 65/71 correctas (92 %), citas 69/71, 13/13 sin inventar, 14,0 s | Se mantiene |
| Mismo modelo, 6 fragmentos, 2 por documento | 62/71 (87 %), 14,5 s | Peor; descartado |
| Mismo modelo, 6 fragmentos, 3 por documento | 63/71 (89 %), 14,1 s | Peor; descartado |

## Chat: extracción de conocimiento

Corpus de 23 documentos (116 fragmentos) y 22 hechos de referencia (Fase 9):

| Prompt · modelo | Hechos encontrados | Propuestas aceptadas | Aprobaciones dudosas | Tiempo por fragmento | Decisión |
|---|---|---|---|---|---|
| v1 · `qwen3.5-4b` | 12/22 | 81 | 5 de 14 | 12,1 s | Sustituido |
| **v2 · `qwen3.5-4b`** | **16/22** | 76 | **0 de 7** | 18,2 s | **Elegido** |
| v2 · `qwen/qwen3-4b-2507` (Instruct) | 16/22 | 90 | 3 de 12 | 46,9 s | Descartado: igual de exhaustivo, menos preciso y 2,6 veces más lento |

Ninguna configuración abrió contradicciones falsas. Con el corpus inicial de la Fase 4 (6
documentos, 9 referencias), `qwen3.5-4b` con el prompt v1 encontraba 4/9.

## Fuentes

- [`docs/ENTORNO.md`](ENTORNO.md) §8: pruebas de la Fase 0.
- [`docs/adr/0007-adaptador-ia-y-modelos.md`](adr/0007-adaptador-ia-y-modelos.md): decisión.
- [`tests/rag_eval/CALIBRATION.md`](../tests/rag_eval/CALIBRATION.md): calibración de la recuperación.
- [`tests/rag_eval/REPORT.md`](../tests/rag_eval/REPORT.md): evaluación del asistente.
- [`tests/rag_eval/KNOWLEDGE_REPORT.md`](../tests/rag_eval/KNOWLEDGE_REPORT.md): evaluación de la extracción.
