# Procedimiento sintético de gestión de vulnerabilidades

Organización ficticia Tamarisco S. A. Documento inventado para evaluar NEXO.

## Objetivo

Este procedimiento define cómo se detectan, priorizan y corrigen las vulnerabilidades técnicas de los servidores, puestos de trabajo y aplicaciones de la organización. Lo mantiene el equipo de Operaciones de Seguridad, que también lo revisa una vez al año.

## Detección

La herramienta NEBULIX analiza todos los servidores cada semana, en la noche del domingo al lunes. Los puestos de trabajo se analizan cada día al encenderse. Los resultados se cargan automáticamente en GESTORIX como tickets asignados al equipo propietario del sistema.

Además, Operaciones de Seguridad revisa a diario los boletines de los fabricantes y crea tickets manuales para las vulnerabilidades que NEBULIX todavía no detecta.

## Priorización

Cada vulnerabilidad se clasifica según su criticidad. La criticidad se calcula con la puntuación del fabricante, ajustada según la exposición del sistema: un sistema accesible desde Internet sube un nivel.

## Plazos de corrección

- Criticidad crítica: siete días naturales.
- Criticidad alta: treinta días naturales.
- Criticidad media: noventa días naturales.
- Criticidad baja: se corrige en la siguiente actualización planificada.

Si el plazo no se puede cumplir, el propietario del sistema solicita una excepción con el formulario EXC-01, que sigue la política de excepciones de seguridad.

## Verificación

Una vez aplicado el parche, NEBULIX vuelve a analizar el sistema en un plazo de cuarenta y ocho horas. El ticket solo se cierra cuando el nuevo análisis confirma que la vulnerabilidad ha desaparecido.

## Indicadores

Operaciones de Seguridad publica cada mes el porcentaje de vulnerabilidades críticas corregidas en plazo. El objetivo es superar el noventa y cinco por ciento.
