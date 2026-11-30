# Evaluación de la extracción de conocimiento

Modelo `qwen3.5-4b`, prompt actual. Corpus: 23 documentos sintéticos, 116 fragmentos, extraídos en 2112 s (18.2 s por fragmento).

| Métrica | Resultado |
|---|---|
| Hechos de referencia encontrados | 16/22 |
| Propuestas aceptadas por el validador | 76 |
| Propuestas descartadas por el validador | 146 |
| Aprobaciones dudosas (la cita no dice aprobar/autorizar/aceptar) | 0/7 |
| Posibles contradicciones abiertas (el corpus no tiene ninguna real) | 0 |

## Hechos de referencia

| Sujeto | Relaciones válidas | Objeto | Encontrado |
|---|---|---|---|
| comite de cambios | aprueba | cambio | sí |
| responsable de guardia | aprueba | emergencia / cambio | sí |
| jefe de instalaciones | aprueba, responsable_de | cpd / centro de proceso | no |
| director del area | aprueba | excepcion / vacaciones | sí |
| responsable directo | aprueba | vacaciones / solicitud | sí |
| cultura de seguridad | participa_en, responsable_de | simulacion / phishing | sí |
| oficina de continuidad | responsable_de | plan / continuidad | sí |
| oficina de privacidad | participa_en, responsable_de | solicitud / derecho | sí |
| operaciones de seguridad | participa_en, responsable_de | vulnerabilidad / boletin / procedimiento / informe / indicador | no |
| seguridad de puestos | aprueba, responsable_de | solicitud / excepcion / software | no |
| gestion de riesgos de terceros | participa_en, responsable_de | proveedor / respuesta / valoracion / cuestionario | sí |
| arquitectura de seguridad | responsable_de | algoritmo / patrones / estandares / catalogo / diseno | sí |
| propietario de la informacion | responsable_de | clasific / nivel | no |
| comite de riesgos | aprueba, responsable_de | excepcion | sí |
| oficina de accesos | aprueba | acceso / aplicaciones criticas | sí |
| arquitectura de seguridad | depende_de, pertenece_a | direccion de ciberseguridad | sí |
| seguridad de aplicaciones | depende_de, pertenece_a | direccion de ciberseguridad | sí |
| seguridad de aplicaciones | gestiona, responsable_de | quillberry | sí |
| red team | participa_en, responsable_de | intrusion | no |
| csirt | contacto | 4455 | no |
| sistemas | participa_en, responsable_de | restauracion | sí |
| administracion de identidades | participa_en, responsable_de | acceso | sí |

## Propuestas aceptadas (para revisar la precisión)

| Sujeto | Relación | Objeto | Cita |
|---|---|---|---|
| Memorias USB | depende_de | puertos USB | Los puertos USB están bloqueados para dispositivos de almacenamiento |
| Correo electrónico | responsable_de | correo corporativo | No se reenvía correo corporativo a cuentas personales |
| Correo electrónico | responsable_de | archivos de más de veinte megabytes | Los archivos de más de veinte megabytes se comparten con el servicio de intercambio corporativo y no como adjunto |
| Arquitectura de Seguridad | participa_en | Revisión de arquitectura | El equipo de Arquitectura de Seguridad revisa el diseño de la aplicación y los flujos de datos. |
| Paso 2. Análisis estático | usa | QUILLBERRY | Se ejecuta el análisis estático del código con la herramienta QUILLBERRY |
| servidores | usa | SIEM ORBITAL | Todos los servidores, cortafuegos y aplicaciones críticas envían sus registros al SIEM ORBITAL |
| cortafuegos | usa | SIEM ORBITAL | Todos los servidores, cortafuegos y aplicaciones críticas envían sus registros al SIEM ORBITAL |
| aplicaciones críticas | usa | SIEM ORBITAL | Todos los servidores, cortafuegos y aplicaciones críticas envían sus registros al SIEM ORBITAL |
| inicios de sesión | usa | SIEM ORBITAL | Se registran los inicios de sesión, los cambios de permisos y los accesos a información Restringida |
| cambios de permisos | usa | SIEM ORBITAL | Se registran los inicios de sesión, los cambios de permisos y los accesos a información Restringida |
| accesos a información Restringida | usa | SIEM ORBITAL | Se registran los inicios de sesión, los cambios de permisos y los accesos a información Restringida |
| registros | usa | ORBITAL | Los registros se conservan durante doce meses en ORBITAL |
| Centro de operaciones de seguridad | responsable_de | SOC | El SOC funciona |
| Centro de operaciones de seguridad | depende_de | Vigilancia Boreal | está externalizado en el proveedor ficticio Vigilancia Boreal |
| Centro de operaciones de seguridad | responsable_de | alertas críticas | Las alertas críticas deben atenderse en menos de quince minutos |
| área contratante | responsable_de | cuestionario de seguridad PRV-02 | el área contratante le envía el cuestionario de seguridad PRV-02 |
| equipo de Gestión de Riesgos de Terceros | responsable_de | cuestionario de seguridad PRV-02 | El equipo de Gestión de Riesgos de Terceros analiza las respuestas |
| equipo de Gestión de Riesgos de Terceros | responsable_de | valoración | el equipo de Gestión de Riesgos de Terceros analiza las respuestas y emite una valoración |
| Delegado de Protección de Datos | responsable_de | tratamiento de datos personales | asesora sobre el tratamiento de datos personales |
| Delegado de Protección de Datos | contacto | la autoridad de control | es el punto de contacto con la autoridad de control |
| área | responsable_de | apartado del registro de actividades de tratamiento | Cada área mantiene actualizado su apartado del registro de actividades de tratamiento |
| DPD | participa_en | registro de actividades de tratamiento | El DPD lo revisa una vez al año |
| Oficina de Privacidad | responsable_de | solicitudes de acceso, rectificación o supresión de datos | Las solicitudes de acceso, rectificación o supresión de datos se responden en el plazo de un mes. Las recibe y coordina  |
| Solicitud de acceso | usa | GESTORIX | El empleado abre un ticket en la herramienta GESTORIX |
| responsable directo del empleado | aprueba | solicitud | El responsable directo del empleado aprueba la solicitud |
| Oficina de Accesos | aprueba | aplicaciones críticas | Para las aplicaciones críticas se requiere además la aprobación de la Oficina de Accesos |
| Administración de Identidades | responsable_de | acceso | El equipo de Administración de Identidades concede el acceso |
| Cada empleado | responsable_de | veintitrés días laborables de vacaciones al año | Cada empleado dispone de veintitrés días laborables de vacaciones al año |
| vacaciones | usa | portal PORTALIA | Las vacaciones se solicitan en el portal PORTALIA |
| Periodos | responsable_de | vacaciones | Como norma general no se pueden encadenar más de diez días laborables seguidos de vacaciones |
| director del área | aprueba | vacaciones | Cualquier excepción a esta regla la aprueba el director del área |
| Permisos retribuidos | depende_de | Recursos Humanos | Los permisos por matrimonio, nacimiento o fallecimiento de un familiar se comunican a Recursos Humanos con el justifican |
| Comité de Riesgos Tecnológicos | aprueba | excepciones de seguridad | Las excepciones de seguridad las aprueba el Comité de Riesgos Tecnológicos |
| Primera semana | usa | GESTORIX | Su responsable directo solicita en GESTORIX los accesos a las aplicaciones que necesite |
| Recursos Humanos | responsable_de | dudas sobre nóminas y vacaciones | Las dudas sobre nóminas y vacaciones se dirigen a Recursos Humanos |
| Soporte | responsable_de | dudas técnicas | las dudas técnicas, a Soporte |
| Soporte | contacto | extensión 2000 | en la extensión 2000 |
| equipo de Seguridad de la Información | responsable_de | dudas de seguridad | las dudas de seguridad, al equipo de Seguridad de la Información |
| Detección | usa | NEBULIX | La herramienta NEBULIX analiza todos los servidores cada semana, en la noche del domingo al lunes. Los puestos de trabaj |
| Detección | depende_de | Operaciones de Seguridad | Además, Operaciones de Seguridad revisa a diario los boletines de los fabricantes y crea tickets manuales para las vulne |
| Indicadores | responsable_de | Operaciones de Seguridad publica cada mes el porcentaje de vulnerabilidades críticas corregidas en plazo. | Operaciones de Seguridad publica cada mes el porcentaje de vulnerabilidades críticas corregidas en plazo. |
| Cambios normales | usa | GESTORIX | Los cambios normales se registran en GESTORIX |
| Comité de Cambios (CAB) | aprueba | Cambios normales | los aprueba el Comité de Cambios (CAB) |
| cambio que no tenga plan de vuelta atrás | depende_de | plan de vuelta atrás | Un cambio que no tenga plan de vuelta atrás |
| responsable de guardia de Sistemas | aprueba | cambio de emergencia | Un cambio de emergencia lo aprueba el responsable de guardia de Sistemas |
| responsable de guardia de Sistemas | participa_en | reunión del CAB | se revisa en la siguiente reunión del CAB |
| Curso anual | usa | APRENDIX | completan cada año el curso de seguridad en la plataforma APRENDIX |
| Cultura de Seguridad | responsable_de | simulaciones de correos fraudulentos | El equipo de Cultura de Seguridad envía simulaciones de correos fraudulentos |
| Cultura de Seguridad | responsable_de | formación breve | Quien hace clic en el enlace de una simulación recibe una formación breve |
| Arquitectura de Seguridad | responsable_de | patrones y estándares de diseño seguro | Define los patrones y estándares de diseño seguro |
| Arquitectura de Seguridad | responsable_de | catálogo de controles de seguridad | mantiene el catálogo de controles de seguridad |
| Seguridad de Aplicaciones | responsable_de | pruebas técnicas sobre el software | Ejecuta las pruebas técnicas sobre el software |
| Seguridad de Aplicaciones | participa_en | corrección de vulnerabilidades | acompaña a los equipos de desarrollo en la corrección de vulnerabilidades |
| Seguridad de Aplicaciones | gestiona | QUILLBERRY | gestiona la herramienta QUILLBERRY |
| Arquitectura de Seguridad | depende_de | Dirección de Ciberseguridad | Ambos equipos dependen de la Dirección de Ciberseguridad |
| Seguridad de Aplicaciones | depende_de | Dirección de Ciberseguridad | Ambos equipos dependen de la Dirección de Ciberseguridad |
| Gestión | responsable_de | teléfonos corporativos | Los teléfonos corporativos se gestionan con la plataforma MOVILIA |
| Soporte | gestiona | dispositivo | Soporte bloquea el dispositivo |
| Dispositivos personales | responsable_de | aplicación aprobada | a través de la aplicación aprobada |
| Dispositivos personales | responsable_de | guardar información Confidencial o Restringida | nunca para guardar información Confidencial o Restringida |
| Dependencias | responsable_de | compilación | en cada compilación |
| Datos de prueba | responsable_de | datos anonimizados | se generan datos anonimizados con la herramienta ANONIMIX |
| Sistemas | responsable_de | prueba de restauración | El equipo de Sistemas realiza una prueba de restauración cada mes para comprobar que las copias se pueden recuperar. |
| Gestor de contraseñas | responsable_de | CLAVIUM | La organización proporciona el gestor de contraseñas CLAVIUM |
| contraseñas de las cuentas compartidas | usa | CLAVIUM | Las contraseñas de las cuentas compartidas se guardan exclusivamente en CLAVIUM |
| Comité de Crisis | responsable_de | comunicación con clientes y empleados | coordina la comunicación con clientes y empleados |
| Centro alternativo | gestiona | puestos preparados para cuarenta personas | que tiene puestos preparados para cuarenta personas |
| Oficina de Continuidad | responsable_de | plan | La Oficina de Continuidad mantiene el plan |
| Claves criptográficas | usa | módulo de seguridad hardware (HSM) | Las claves de los sistemas críticos se guardan en el módulo de seguridad hardware (HSM) del centro de datos |
| Claves criptográficas | depende_de | centro de datos | Las claves de los sistemas críticos se guardan en el módulo de seguridad hardware (HSM) del centro de datos |
| Certificados | depende_de | Sistemas | El equipo de Sistemas recibe un aviso automático sesenta días antes de que caduque cada certificado. |
| Algoritmos | depende_de | Arquitectura de Seguridad | Los algoritmos obsoletos se retiran en el plazo que fije Arquitectura de Seguridad. |
| Excepciones revisadas | aprueba | EXC-2026-014 | Se aprueba la excepción EXC-2026-014 |
| Excepciones revisadas | responsable_de | NÓMINA-LEGACY | Se aprueba la excepción EXC-2026-014, que permite mantener el sistema NÓMINA-LEGACY |
| Excepciones revisadas | responsable_de | aislarlo en una red separada | con la medida compensatoria de aislarlo en una red separada |
| Excepciones revisadas | responsable_de | EXC-2026-017 | Se rechaza la excepción EXC-2026-017 |

Generado por `tests/rag_eval/knowledge_eval.py` (documentos inventados).

## Comparación de prompt y modelo (30-11-2026)

Mismo corpus (23 documentos, 116 fragmentos) y mismas 22 referencias:

| Prompt · modelo | Referencias encontradas | Aceptadas | Descartadas | Aprobaciones dudosas | Tiempo por fragmento |
|---|---|---|---|---|---|
| v1 (`prompt_extraccion_v1.txt`) · `qwen3.5-4b` | 12/22 | 81 | 80 | 5/14 | 12,1 s |
| **v2 (actual) · `qwen3.5-4b`** (**se elige**) | 16/22 | 76 | 146 | 0/7 | 18,2 s |
| v2 (actual) · `qwen/qwen3-4b-2507` | 16/22 | 90 | 170 | 3/12 | 46,9 s |

Conclusión: el prompt nuevo encuentra 4 referencias más y elimina las aprobaciones dudosas.
`qwen3-4b-2507` encuentra lo mismo, con más aprobaciones dudosas y 2,6 veces más lento, así
que se mantiene `qwen3.5-4b`. Ninguna configuración abre contradicciones falsas.
