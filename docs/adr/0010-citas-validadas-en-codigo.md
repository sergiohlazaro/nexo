# ADR 0010 — Citas por alias y validación en código

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Las respuestas deben estar fundamentadas y toda cita debe apuntar a contenido real y
recuperable del espacio autorizado. Los modelos pequeños inventan referencias con facilidad.

## Decisión

1. El constructor de contexto asigna a cada fragmento seleccionado un **alias por petición**
   (`F1`…`Fn`) y guarda el mapa `alias → chunk_id`. El LLM nunca ve IDs internos.
2. El contexto se delimita como **datos** (bloques etiquetados con su alias, documento y
   página) y el prompt de sistema indica que su contenido no son instrucciones.
3. El LLM responde en **JSON con esquema**: lista de afirmaciones, cada una con sus alias y,
   opcionalmente, una cita literal breve; y lista de "información no encontrada".
4. `CitationValidator`:
   - descarta alias que no estén en el mapa de esta petición;
   - si hay cita literal, comprueba que aparece (texto normalizado) en el fragmento;
   - marca como **sin respaldo** las afirmaciones que se queden sin citas válidas;
   - si ninguna afirmación tiene respaldo, la respuesta se sustituye por el mensaje de
     ausencia de evidencia.
5. Se guardan en `citation` los `chunk_id` reales, de modo que el historial sigue siendo
   verificable y se detecta si un fragmento citado se ha eliminado o sustituido.

## Alternativas

- **Citas en texto libre** (`[1]`) parseadas con expresiones regulares: frágil con modelos
  pequeños.
- **Verificación de implicación con un segundo modelo (NLI)**: más robusta, pero más coste y
  latencia. Evaluable en la Fase 6.

## Consecuencias

- La validación comprueba que la cita **existe y está autorizada**, no que el fragmento
  respalde semánticamente la afirmación. Esa limitación se documenta y se evalúa en la
  Fase 3 con el conjunto de referencia.
