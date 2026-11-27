# Evaluación de la extracción de conocimiento

Modelo `qwen3.5-4b`. Corpus: 6 documentos sintéticos, 26 fragmentos, extraídos en 162 s (6.2 s por fragmento).

| Métrica | Resultado |
|---|---|
| Hechos de referencia encontrados | 4/9 |
| Propuestas aceptadas por el validador | 11 |
| Propuestas descartadas por el validador | 16 |

## Hechos de referencia

| Sujeto | Relaciones válidas | Objeto | Encontrado |
|---|---|---|---|
| comite de riesgos | aprueba, responsable_de | excepcion | sí |
| oficina de accesos | aprueba | acceso / aplicaciones criticas | sí |
| arquitectura de seguridad | depende_de, pertenece_a | direccion de ciberseguridad | sí |
| seguridad de aplicaciones | depende_de, pertenece_a | direccion de ciberseguridad | sí |
| seguridad de aplicaciones | gestiona, responsable_de | quillberry | no |
| red team | participa_en, responsable_de | intrusion | no |
| csirt | contacto | 4455 | no |
| sistemas | participa_en, responsable_de | restauracion | no |
| administracion de identidades | participa_en, responsable_de | acceso | no |

## Propuestas aceptadas (para revisar la precisión)

| Sujeto | Relación | Objeto | Cita |
|---|---|---|---|
| análisis estático | usa | QUILLBERRY | Se ejecuta el análisis estático del código con la herramienta QUILLBERRY |
| propietario de la aplicación | aprueba | riesgo residual | El propietario de la aplicación acepta formalmente el riesgo residual antes del paso a producción. |
| responsable directo del empleado | aprueba | solicitud | El responsable directo del empleado aprueba la solicitud. |
| Oficina de Accesos | aprueba | aplicaciones críticas | Para las aplicaciones críticas se requiere además la aprobación de la Oficina de Accesos. |
| Administración de Identidades | aprueba | acceso | El equipo de Administración de Identidades concede el acceso |
| equipo de Seguridad de la Información | aprueba | solicitud | El equipo de Seguridad de la Información evalúa la solicitud |
| Comité de Riesgos Tecnológicos | aprueba | excepciones de seguridad | Las excepciones de seguridad las aprueba el Comité de Riesgos Tecnológicos |
| responsable del servicio afectado | aprueba | cierre del incidente | El responsable del servicio afectado aprueba el cierre del incidente |
| Arquitectura de Seguridad | depende_de | Dirección de Ciberseguridad | Ambos equipos dependen de la Dirección de Ciberseguridad |
| Seguridad de Aplicaciones | depende_de | Dirección de Ciberseguridad | Ambos equipos dependen de la Dirección de Ciberseguridad |
| copias de seguridad | usa | servidores | Las copias de seguridad de los servidores se realizan cada noche y se conservan durante treinta días. |

## Lectura (27-11-2026)

De las 11 propuestas aceptadas, 8 son correctas; 2 usan una relación equivocada
(«concede» y «evalúa» registrados como «aprueba») y 1 es dudosa («copias de seguridad usa
servidores»). Ningún nombre inventado superó el validador. El modelo de 4 B es
conservador (4 de 9 hechos de referencia): por eso todo nace «pendiente» y se revisa en
«Pendientes de revisión».

Generado por `tests/rag_eval/knowledge_eval.py` (documentos inventados).
