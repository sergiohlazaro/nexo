# ADR 0005 — Fusión de resultados con Reciprocal Rank Fusion

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Las puntuaciones de BM25 y de distancia coseno no son comparables. Se necesita combinar léxica,
semántica y, desde la Fase 4, estructurada.

## Decisión

- **RRF**: `score(d) = Σ 1 / (k + rank_i(d))`, con `k = 60` configurable.
- Cada vía aporta como máximo `N` candidatos (p. ej. 30); se seleccionan los `top_k` (p. ej. 8)
  para el contexto, con un límite de tokens y como máximo `m` fragmentos por documento para
  evitar que un solo documento acapare el contexto.
- Pesos por vía opcionales, calibrados con el conjunto de evaluación de la Fase 3.
- Si una vía no está disponible (IA parada), RRF funciona con las restantes.

## Alternativas

- **Combinación lineal de puntuaciones normalizadas**: sensible a la normalización.
- **Reordenación con *cross-encoder***: mejora la precisión pero añade un modelo más en un
  equipo con 4 GB de VRAM. Se puede evaluar en la Fase 6 detrás de la misma interfaz.

## Consecuencias

- RRF no da una "confianza" interpretable; no se mostrarán porcentajes. La suficiencia de la
  evidencia se decide por reglas (número de fragmentos, coincidencia léxica) calibradas.
