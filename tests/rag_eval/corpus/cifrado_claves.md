# Norma sintética de cifrado y gestión de claves

Organización ficticia Tamarisco S. A. Documento inventado para evaluar NEXO.

## Puestos de trabajo

Todos los portátiles tienen activado el cifrado completo del disco. Soporte comprueba el cifrado antes de entregar cada equipo y no entrega ninguno que no lo tenga.

## Claves criptográficas

Las claves de los sistemas críticos se guardan en el módulo de seguridad hardware (HSM) del centro de datos. Ninguna clave privada puede salir del HSM sin cifrar. Arquitectura de Seguridad define los algoritmos permitidos.

## Certificados

Los certificados TLS de los servicios web se renuevan cada año. El equipo de Sistemas recibe un aviso automático sesenta días antes de que caduque cada certificado.

## Algoritmos

Solo se permiten algoritmos incluidos en el catálogo de controles de seguridad. Los algoritmos obsoletos se retiran en el plazo que fije Arquitectura de Seguridad.
