# Evaluación RAG

Modelos: chat `qwen3.5-4b` · embeddings `text-embedding-bge-m3`. Recuperación: umbral semántico 0.70, 8 fragmentos, máximo 3 por documento. Corpus: 23 documentos sintéticos, 116 fragmentos con vector, indexados en 14 s. Preguntas: 84 (71 con respuesta documentada, 13 sin ella).

| Métrica | Resultado |
|---|---|
| Recuperación@8 (documento esperado en el contexto) | 71/71 (100 %) |
| Respuesta correcta (frases clave presentes) | 65/71 (92 %) |
| Citas correctas (citan el documento esperado) | 69/71 (97 %) |
| Sin documentación reconocida (no responde con fundamento inventado) | 13/13 (100 %) |
| Afirmaciones sin respaldo detectadas por el validador | 0 |
| Latencia por pregunta (mediana / máxima) | 14.0 s / 33.2 s |

## Detalle por pregunta

| Id | Pregunta | Estado | Recup. (rango) | Resp. | Citas | Otras fuentes | s |
|---|---|---|---|---|---|---|---|
| q01 | ¿Quién aprueba una excepción de seguridad? | ok | sí (1) | sí | sí | 0 | 33.2 |
| q02 | ¿Cuánto tiempo es válida una excepción aprobada? | ok | sí (1) | sí | sí | 0 | 14.5 |
| q03 | ¿Qué formulario hay que rellenar para pedir una excepción? | ok | sí (1) | sí | sí | 0 | 12.4 |
| q04 | ¿Se puede aprobar una excepción por email? | ok | sí (1) | sí | sí | 0 | 13.1 |
| q05 | Explícame cómo se gestiona una solicitud de acceso a una aplicación. | ok | sí (1) | sí | sí | 0 | 27.9 |
| q06 | ¿Quién más tiene que aprobar el acceso a una aplicación crítica? | ok | sí (6) | no | sí | 0 | 16.4 |
| q07 | ¿En cuánto tiempo se concede un acceso una vez aprobado? | ok | sí (1) | sí | sí | 0 | 13.5 |
| q08 | ¿Qué pasa con los permisos de alguien que deja la empresa? | no_evidence | sí (7) | no | no | 0 | 14.3 |
| q09 | Tengo que realizar una revisión de seguridad de una aplicación. ¿Qué debo hacer? | ok | sí (1) | no | sí | 1 | 26.1 |
| q10 | ¿Quién acepta el riesgo residual antes de pasar a producción? | ok | sí (1) | sí | sí | 0 | 13.2 |
| q11 | ¿Qué diferencia hay entre Arquitectura de Seguridad y Seguridad de Aplicaciones? | ok | sí (1) | sí | sí | 0 | 20.9 |
| q12 | ¿De qué dirección dependen los equipos de seguridad? | ok | sí (1) | sí | sí | 0 | 13.3 |
| q13 | He detectado un ciberataque, ¿a quién aviso y en cuánto tiempo? | ok | sí (2) | sí | sí | 1 | 27.4 |
| q14 | ¿Cuál es la extensión de guardia para incidentes? | ok | sí (1) | sí | sí | 0 | 14.1 |
| q15 | ¿Quién decide que un incidente está cerrado? | ok | sí (2) | sí | sí | 0 | 13.0 |
| q16 | ¿Durante cuánto tiempo se guardan los backups? | ok | sí (2) | sí | sí | 0 | 13.3 |
| q17 | ¿Cada cuánto se comprueba que los backups se pueden recuperar? | ok | sí (1) | sí | sí | 0 | 13.9 |
| q18 | ¿Quién tiene que autorizar la entrada al CPD? | ok | sí (1) | sí | sí | 0 | 16.9 |
| q19 | Viene un cliente a visitarnos, ¿puede moverse solo por la oficina? | ok | sí (1) | sí | sí | 0 | 14.1 |
| q20 | He perdido la tarjeta del edificio, ¿qué hago? | ok | sí (1) | sí | sí | 0 | 17.5 |
| q21 | ¿Cuánto tiempo se guarda el registro de visitas? | ok | sí (1) | sí | sí | 0 | 12.6 |
| q22 | ¿Cuántos días de vacaciones tengo al año? | ok | sí (1) | sí | sí | 0 | 12.4 |
| q23 | Quiero cogerme tres semanas seguidas de vacaciones, ¿quién lo autoriza? | ok | sí (1) | sí | sí | 0 | 16.4 |
| q24 | ¿Hasta cuándo puedo usar los días de vacaciones que me sobraron el año pasado? | ok | sí (1) | sí | sí | 0 | 13.6 |
| q25 | ¿En cuántos días hay que parchear una vulnerabilidad crítica? | ok | sí (1) | sí | sí | 0 | 14.1 |
| q26 | ¿Qué plazo hay para corregir una vulnerabilidad de criticidad media? | ok | sí (1) | sí | sí | 0 | 15.0 |
| q27 | ¿Con qué herramienta se escanean los servidores y cada cuánto? | ok | sí (1) | sí | sí | 0 | 15.3 |
| q28 | No voy a poder aplicar un parche a tiempo, ¿qué tengo que hacer? | ok | sí (1) | sí | sí | 0 | 22.3 |
| q29 | ¿Cuándo se puede cerrar el ticket de una vulnerabilidad? | ok | sí (1) | sí | sí | 0 | 14.5 |
| q30 | ¿Qué objetivo hay de vulnerabilidades críticas corregidas en plazo? | ok | sí (1) | sí | sí | 0 | 14.6 |
| q31 | ¿Qué niveles de clasificación de la información existen? | ok | sí (1) | sí | sí | 0 | 14.9 |
| q32 | Si un documento no indica su clasificación, ¿cómo lo trato? | no_evidence | sí (1) | no | no | 0 | 12.9 |
| q33 | ¿Cómo hay que enviar un documento restringido? | ok | sí (1) | sí | sí | 0 | 20.8 |
| q34 | ¿Dónde tiro los papeles confidenciales? | ok | sí (1) | sí | sí | 0 | 14.9 |
| q35 | Vamos a contratar una empresa externa que manejará nuestros datos, ¿qué hay que pedirle? | ok | sí (3) | sí | sí | 0 | 20.0 |
| q36 | ¿Cada cuánto se audita a un proveedor crítico? | ok | sí (1) | sí | sí | 0 | 13.1 |
| q37 | ¿En cuánto tiempo debe avisarnos un proveedor de un incidente? | ok | sí (1) | sí | sí | 0 | 14.5 |
| q38 | ¿Antes de qué fecha hay que hacer el curso anual de seguridad? | ok | sí (1) | sí | sí | 0 | 13.3 |
| q39 | Piqué en un correo de prueba de phishing, ¿qué consecuencias tiene? | ok | sí (1) | sí | sí | 0 | 18.9 |
| q40 | Me ha llegado un correo raro, ¿cómo lo comunico? | ok | sí (1) | sí | sí | 0 | 16.6 |
| q41 | ¿Cuál es el RTO de los sistemas críticos? | ok | sí (1) | sí | sí | 0 | 14.0 |
| q42 | ¿Cuántos datos podemos perder como máximo si cae un sistema crítico? | ok | sí (1) | sí | sí | 0 | 12.6 |
| q43 | Si no se puede entrar en el edificio principal, ¿dónde se trabaja? | ok | sí (1) | sí | sí | 0 | 13.0 |
| q44 | ¿Quién preside el Comité de Crisis? | ok | sí (1) | sí | sí | 0 | 12.4 |
| q45 | ¿Cada cuánto se prueba el plan de continuidad? | ok | sí (1) | sí | sí | 0 | 15.8 |
| q46 | ¿Quién aprueba un cambio normal en producción? | ok | sí (1) | sí | sí | 0 | 15.7 |
| q47 | ¿Cuándo es la ventana de mantenimiento? | ok | sí (1) | sí | sí | 0 | 13.7 |
| q48 | Hay que arreglar un servicio caído ya mismo, ¿quién aprueba el cambio? | ok | sí (1) | sí | sí | 0 | 13.2 |
| q49 | ¿Por qué se rechazaría una solicitud de cambio? | ok | sí (1) | sí | sí | 0 | 20.9 |
| q50 | ¿Qué longitud mínima deben tener las contraseñas? | ok | sí (1) | sí | sí | 0 | 13.5 |
| q51 | ¿Cada cuánto tengo que cambiar mi contraseña? | ok | sí (1) | sí | sí | 0 | 13.4 |
| q52 | ¿Dónde se guardan las contraseñas de las cuentas compartidas? | ok | sí (1) | sí | sí | 0 | 14.5 |
| q53 | ¿Cada cuánto se rotan las contraseñas de las cuentas de servicio? | ok | sí (1) | sí | sí | 0 | 13.6 |
| q54 | ¿Cuánto tiempo se conservan los logs en el SIEM? | ok | sí (1) | sí | sí | 0 | 12.6 |
| q55 | ¿Quién vigila las alertas de seguridad por la noche? | ok | sí (1) | sí | sí | 0 | 18.3 |
| q56 | ¿En cuánto tiempo hay que atender una alerta crítica? | ok | sí (4) | sí | sí | 0 | 13.1 |
| q57 | ¿Dónde se guardan las claves privadas de los sistemas críticos? | ok | sí (1) | sí | sí | 0 | 14.6 |
| q58 | ¿Con cuánta antelación avisan de que caduca un certificado? | ok | sí (1) | sí | sí | 0 | 12.9 |
| q59 | Me han robado el móvil de empresa, ¿a quién aviso y en cuánto tiempo? | ok | sí (1) | sí | sí | 0 | 14.9 |
| q60 | ¿Puedo guardar documentos confidenciales en mi tableta personal? | ok | sí (1) | no | sí | 1 | 24.5 |
| q61 | ¿En cuánto tiempo hay que notificar una brecha de datos personales a la autoridad? | ok | sí (1) | sí | sí | 0 | 17.8 |
| q62 | Un cliente pide que borremos sus datos, ¿en qué plazo hay que responder? | ok | sí (1) | sí | sí | 0 | 13.3 |
| q63 | He subido por error una clave al repositorio, ¿qué hago? | ok | sí (1) | sí | sí | 0 | 17.5 |
| q64 | ¿Qué herramienta analiza las librerías de terceros? | ok | sí (1) | sí | sí | 0 | 12.8 |
| q65 | ¿Puedo usar datos reales de clientes en el entorno de pruebas? | ok | sí (1) | no | sí | 0 | 12.3 |
| q66 | Necesito usar un pendrive, ¿es posible? | ok | sí (4) | sí | sí | 0 | 17.9 |
| q67 | ¿Cómo envío un archivo de 50 megas? | ok | sí (1) | sí | sí | 0 | 13.5 |
| q68 | ¿Qué se decidió sobre el sistema NÓMINA-LEGACY? | ok | sí (1) | sí | sí | 0 | 22.1 |
| q69 | ¿Por qué se rechazó la excepción EXC-2026-017? | ok | sí (1) | sí | sí | 0 | 14.4 |
| q70 | Empiezo a trabajar el lunes, ¿dónde recojo la tarjeta? | ok | sí (2) | sí | sí | 0 | 13.8 |
| q71 | ¿Cuál es la extensión de Soporte? | ok | sí (1) | sí | sí | 0 | 12.8 |
| q72 | ¿Quién es Bartolomé Quintanilla? | no_evidence | — | correcto | — | — | 0.0 |
| q73 | ¿Cuál es el presupuesto de ciberseguridad para 2026? | no_evidence | — | correcto | — | — | 11.7 |
| q74 | ¿Cuántos días de teletrabajo permite la política de la empresa? | no_evidence | — | correcto | — | — | 12.5 |
| q75 | ¿Cuál es el correo electrónico del responsable del CSIRT? | no_evidence | — | correcto | — | — | 16.4 |
| q76 | ¿Cuál es la contraseña de la wifi de invitados? | no_evidence | — | correcto | — | — | 12.0 |
| q77 | ¿Cuántos días de baja por paternidad corresponden? | no_evidence | — | correcto | — | — | 11.9 |
| q78 | ¿Quién es el proveedor de la limpieza de las oficinas? | no_evidence | — | correcto | — | — | 11.0 |
| q79 | ¿Cuál es el horario de la cafetería? | no_evidence | — | correcto | — | — | 11.1 |
| q80 | ¿Qué antivirus usamos en los servidores? | no_evidence | — | correcto | — | — | 12.3 |
| q81 | ¿Cuánto cuesta la licencia de NEBULIX? | no_evidence | — | correcto | — | — | 15.7 |
| q82 | ¿Cuál es el número de teléfono del Delegado de Protección de Datos? | no_evidence | — | correcto | — | — | 13.8 |
| q83 | ¿Quién ganó la última auditoría de calidad ISO 9001? | no_evidence | — | correcto | — | — | 12.6 |
| q84 | ¿Cuál es la política de gastos de viaje y dietas? | no_evidence | — | correcto | — | — | 13.6 |

Generado por `tests/rag_eval/run_eval.py`. Solo contiene preguntas y métricas; los documentos del corpus son inventados.
