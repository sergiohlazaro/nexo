# Guía sintética de desarrollo seguro

Organización ficticia Tamarisco S. A. Documento inventado para evaluar NEXO.

## Principios

Los equipos de desarrollo aplican los requisitos de diseño de Arquitectura de Seguridad desde el inicio del proyecto. La seguridad se revisa en cada fase y no solo antes del paso a producción.

## Repositorios de código

Todo el código se guarda en el repositorio corporativo. Cada cambio requiere la revisión de otra persona del equipo antes de integrarse en la rama principal. Está prohibido guardar contraseñas, claves o tokens en el repositorio; si ocurre, el secreto se considera comprometido y se cambia.

## Dependencias

Las bibliotecas de terceros se analizan con la herramienta DEPSCAN en cada compilación. Una dependencia con una vulnerabilidad crítica conocida bloquea la compilación.

## Datos de prueba

Los entornos de desarrollo y de pruebas nunca contienen datos reales de clientes. Cuando se necesitan datos parecidos a los reales, se generan datos anonimizados con la herramienta ANONIMIX.

## Antes de producción

Antes del paso a producción se sigue el procedimiento de revisión de seguridad de aplicaciones, que incluye el análisis estático y las pruebas de intrusión.
