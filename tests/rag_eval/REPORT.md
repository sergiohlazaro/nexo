# Evaluación RAG

Modelos: chat `qwen3.5-4b` · embeddings `text-embedding-bge-m3`. Corpus: 6 documentos sintéticos, 26 fragmentos con vector, indexados en 5 s. Preguntas: 22 (17 con respuesta documentada, 5 sin ella).

| Métrica | Resultado |
|---|---|
| Recuperación@8 (documento esperado en el contexto) | 17/17 (100 %) |
| Respuesta correcta (frases clave presentes) | 16/17 (94 %) |
| Citas correctas (citan el documento esperado) | 17/17 (100 %) |
| Sin documentación reconocida (no responde con fundamento inventado) | 5/5 (100 %) |
| Afirmaciones sin respaldo detectadas por el validador | 0 |
| Latencia por pregunta (mediana / máxima) | 13.2 s / 28.6 s |

## Detalle por pregunta

| Id | Pregunta | Estado | Recup. (rango) | Resp. | Citas | Otras fuentes | s |
|---|---|---|---|---|---|---|---|
| q01 | ¿Quién aprueba una excepción de seguridad? | ok | sí (1) | sí | sí | 0 | 15.2 |
| q02 | ¿Cuánto tiempo es válida una excepción aprobada? | ok | sí (1) | sí | sí | 0 | 12.3 |
| q03 | ¿Qué formulario hay que rellenar para pedir una excepción? | ok | sí (1) | sí | sí | 0 | 13.7 |
| q04 | ¿Se puede aprobar una excepción por email? | ok | sí (1) | sí | sí | 0 | 11.6 |
| q05 | Explícame cómo se gestiona una solicitud de acceso a una aplicación. | ok | sí (1) | sí | sí | 1 | 28.6 |
| q06 | ¿Quién más tiene que aprobar el acceso a una aplicación crítica? | ok | sí (2) | sí | sí | 0 | 15.2 |
| q07 | ¿En cuánto tiempo se concede un acceso una vez aprobado? | ok | sí (1) | sí | sí | 0 | 12.9 |
| q08 | ¿Qué pasa con los permisos de alguien que deja la empresa? | ok | sí (2) | sí | sí | 0 | 18.7 |
| q09 | Tengo que realizar una revisión de seguridad de una aplicación. ¿Qué debo hacer? | ok | sí (1) | no | sí | 1 | 25.9 |
| q10 | ¿Quién acepta el riesgo residual antes de pasar a producción? | ok | sí (1) | sí | sí | 0 | 13.1 |
| q11 | ¿Qué diferencia hay entre Arquitectura de Seguridad y Seguridad de Aplicaciones? | ok | sí (1) | sí | sí | 0 | 21.2 |
| q12 | ¿De qué dirección dependen los equipos de seguridad? | ok | sí (1) | sí | sí | 0 | 13.2 |
| q13 | He detectado un ciberataque, ¿a quién aviso y en cuánto tiempo? | ok | sí (1) | sí | sí | 0 | 15.4 |
| q14 | ¿Cuál es la extensión de guardia para incidentes? | ok | sí (1) | sí | sí | 0 | 13.0 |
| q15 | ¿Quién decide que un incidente está cerrado? | ok | sí (1) | sí | sí | 0 | 13.2 |
| q16 | ¿Durante cuánto tiempo se guardan los backups? | ok | sí (1) | sí | sí | 0 | 12.4 |
| q17 | ¿Cada cuánto se comprueba que los backups se pueden recuperar? | ok | sí (1) | sí | sí | 0 | 12.1 |
| q18 | ¿Quién es Bartolomé Quintanilla? | no_evidence | — | correcto | — | — | 0.0 |
| q19 | ¿Cuál es el presupuesto de ciberseguridad para 2026? | no_evidence | — | correcto | — | — | 11.6 |
| q20 | ¿Cuántos días de teletrabajo permite la política de la empresa? | no_evidence | — | correcto | — | — | 12.1 |
| q21 | ¿Cuál es el correo electrónico del responsable del CSIRT? | no_evidence | — | correcto | — | — | 13.8 |
| q22 | ¿Cuál es la contraseña de la wifi de invitados? | no_evidence | — | correcto | — | — | 11.0 |

Generado por `tests/rag_eval/run_eval.py`. Solo contiene preguntas y métricas; los documentos del corpus son inventados.
