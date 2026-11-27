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
