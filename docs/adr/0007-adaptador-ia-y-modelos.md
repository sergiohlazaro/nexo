# ADR 0007 — Adaptador de IA OpenAI-compatible y elección de modelos

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

LM Studio corre en Windows y es accesible desde WSL2 en `localhost:1234` gracias a
`networkingMode=mirrored` (verificado). Equipo: GTX 1050 con 4 GB de VRAM, 15,9 GB de RAM en el
anfitrión. Modelos cargados: `qwen3.5-4b` (chat, razonamiento, Q4_K_S) y
`text-embedding-nomic-embed-text-v1.5`. Medido en la Fase 0 (`docs/ENTORNO.md`):

- El modelo de embeddings **no es adecuado** para español.
- El chat va a **≈ 1,3 tokens/s** y gasta los tokens en razonamiento.

## Decisión

**Adaptador**

- Un único cliente HTTP (`httpx`) para `/v1/models`, `/v1/chat/completions` y
  `/v1/embeddings`. Interfaces `LLMProvider` y `EmbeddingProvider` en `ai/provider.py`.
- `base_url` debe resolver a loopback salvo `NEXO_ALLOW_REMOTE_LLM=true`; se comprueba al
  cargar la configuración y en cada petición (tras resolver DNS).
- Timeouts de conexión cortos (2 s) y de lectura configurables; salud con `GET /v1/models`
  en caché unos segundos.
- **Comprobación de estado antes de usar un modelo** (`/api/v0/models` si existe): si el modelo
  no está cargado, NEXO informa en lugar de provocar una carga JIT.
- **Modelos de razonamiento:** se descarta `reasoning_content` y cualquier bloque `<think>`; se
  intenta desactivar el razonamiento por parámetro cuando el servidor lo admita; los prompts no
  dependen de ello.
- **Salida estructurada** con `response_format: {type: "json_schema"}` (LM Studio la admite) y
  validación con Pydantic. Si el JSON no valida: un reintento y después respuesta degradada
  ("no se ha podido generar una respuesta fiable").
- *Streaming* (SSE) opcional para la experiencia de usuario; la validación de citas se hace
  sobre la respuesta completa antes de marcarla como fundamentada.
- Una sola petición de generación en curso (semáforo): el equipo no da para más.
- El modelo y la dimensión de embeddings se registran por espacio (ADR 0004).

**Modelos recomendados** (no se descarga nada sin autorización):

| Uso | Recomendación | Motivo |
|---|---|---|
| Embeddings | **`bge-m3`** (GGUF Q8, ~600 MB, 1024 dim) o **`Qwen3-Embedding-0.6B`** (GGUF Q8, ~650 MB, hasta 1024 dim) | Multilingües, buen rendimiento en español, caben junto al modelo de chat o pueden ir en CPU |
| Embeddings (ligero) | `multilingual-e5-small` (384 dim) o `granite-embedding-278m-multilingual` | Si la VRAM no da para ambos |
| Chat | Un modelo **instruct de 3–4 B sin razonamiento** (p. ej. variante *Instruct* de Qwen 3/3.5 de 4 B, Gemma 3 4B, Llama 3.2 3B) en Q4_K_M | Cabe completo en 4 GB con contexto 8–16 k |
| Configuración LM Studio | Contexto **8 192–16 384**, *GPU offload* máximo, *Flash Attention* si está disponible, carga JIT desactivada | La caché KV con 262 k de contexto no cabe en VRAM |

**Actualización (27-11-2026):** en la carpeta de modelos de LM Studio ya están `bge-m3` (Q8_0) y
`Qwen3-Embedding-0.6B` (Q8_0), ambos de 1024 dimensiones, además de `qwen3.5-4b`
(ver `docs/ENTORNO.md` §8.3). No hay que descargar nada. Elección provisional de
embeddings: **`bge-m3`** (no necesita instrucción en la consulta y tiene un contexto de
8 192 tokens, suficiente para fragmentos de ~1 500 caracteres), salvo que una comparación
con documentos sintéticos en español favorezca claramente a `Qwen3-Embedding-0.6B`.
Primera comparación (12 preguntas, `docs/ENTORNO.md` §8.4): empate en aciertos (12/12);
Qwen3 con más margen medio (0,166 frente a 0,112) y bge-m3 con mejor peor caso (0,058
frente a 0,028). Se mantiene `bge-m3` y se decide definitivamente con la evaluación de la
Fase 3. El
adaptador debe admitir un prefijo de consulta configurable por modelo para poder usar Qwen3.

Si `qwen3.5-4b` permite desactivar el razonamiento de forma fiable y alcanza una velocidad
aceptable (objetivo orientativo ≥ 8 tokens/s) con contexto reducido, puede mantenerse. Se
mide al inicio de la Fase 3.

## Alternativas

- **Ollama en WSL2**: evitaría depender de la red Windows↔WSL2, pero el acceso a la GPU desde
  WSL2 duplica la gestión de modelos que ya tienes en LM Studio. Queda como alternativa
  cambiando `base_url`.
- **Adaptadores específicos por fabricante**: fuera del MVP.
- **Claude Code / Codex como motor de NEXO**: descartado. Son herramientas de desarrollo y
  enviarían documentación de clientes fuera del equipo.

## Consecuencias

- Con este hardware, una respuesta RAG de 300 tokens tardará decenas de segundos incluso bien
  configurado: la interfaz debe mostrar progreso y permitir cancelar.
- El contexto disponible (8–16 k) limita el número de fragmentos por respuesta (≈ 6–10).

## Actualización (27-11-2026, Fase 3) — implementación y medidas

- **Razonamiento:** en LM Studio, `chat_template_kwargs.enable_thinking=false` no tiene efecto
  con `qwen3.5-4b`; **`reasoning_effort: "none"` sí lo desactiva** (0 tokens de razonamiento).
  El adaptador lo envía siempre y además descarta `reasoning_content` y bloques `<think>`.
- **Velocidad medida** con contexto de 8 192 tokens y sin razonamiento: 15–17 tokens/s en la
  GTX 1050 (frente a 1,3 tokens/s con 262 k de contexto en la Fase 0).
- **Carga de modelos:** por defecto NEXO no provoca la carga JIT y avisa de que el modelo no
  está cargado. `NEXO_LLM_AUTOLOAD=true` permite la carga bajo demanda con
  `ttl = NEXO_LLM_TTL_S` (600 s por defecto) para que LM Studio lo descargue solo.
- **Red:** el destino se comprueba en cada petición tras resolver el DNS (solo loopback) y
  `httpx` se usa con `trust_env=False` para que ningún proxy del entorno desvíe el tráfico.
- **Embeddings:** prefijo de consulta por modelo (instrucción para Qwen3-Embedding, ninguno
  para bge-m3); vectores normalizados; lotes de 32.
- **Generación:** salida con `json_schema` estricto, un reintento si el JSON no es válido y
  una sola generación a la vez.
