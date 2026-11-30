# ADR 0018: Cifrado de la base global

- Estado: **aceptado** (29-11-2026). Modifica el ADR 0017 en un punto: allí la base global
  quedaba en claro.
- Fecha: 29-11-2026

## Contexto

Con el ADR 0017 los espacios y los originales quedaron cifrados, pero `nexo.db` no. Esa base
contiene los usuarios con sus *hashes* de contraseña, los nombres y descripciones de los
espacios (que suelen ser nombres de clientes), las áreas, los miembros y la auditoría.
Quien copiara el directorio de datos veía para quién se trabaja y cuándo.

El ADR 0017 la dejó en claro porque había que leerla para iniciar sesión antes de
desbloquear. El usuario pidió cifrarla el 29-11-2026.

## Decisión

- `nexo.db` se cifra con SQLCipher y una subclave propia (HKDF `nexo/global-db`) de la clave
  de datos. `keyring.json` marca `"global_db": true` cuando la conversión ha terminado.
- **Iniciar sesión con NEXO bloqueado**: la contraseña se comprueba primero desenvolviendo
  la clave de datos en `keyring.json` (Argon2id, el mismo coste que la comprobación normal).
  Si es correcta, NEXO se desbloquea, se abre la base global y se hace la comprobación
  habitual (usuario activo, *hash*, bloqueo por intentos). Si esa comprobación falla, se
  vuelve a bloquear. Con un usuario desconocido se hace igualmente una derivación Argon2id,
  para que el tiempo de respuesta no revele qué usuarios existen.
- **Intentos fallidos mientras está bloqueado**: no se pueden escribir en la auditoría
  cifrada. Se cuentan, con el mismo límite de 5 intentos y 5 minutos de bloqueo, en
  `login-attempts.json` (0600). Ese fichero no guarda contraseñas y nombra a los usuarios solo
  por un *hash*. Al siguiente desbloqueo pasan a la auditoría con el motivo
  `while_locked:<motivo>`.
- **Sesión abierta y NEXO bloqueado** (cierre de sesión en otra pestaña, `nexo lock`,
  reinicio): la web cierra las conexiones que tenían la clave, borra la sesión y lleva al
  inicio de sesión, que vuelve a desbloquear. Desaparece la página `/desbloquear`, que ahora
  redirige al inicio de sesión.
- **Conexiones**: cada conexión nueva pide la clave al llavero, así que con NEXO bloqueado no
  se abre ninguna. Al bloquear se cierran las del *pool* (web y worker), y el worker no toca
  la base global mientras está bloqueado.
- **Activación**: en una instalación nueva, `nexo encryption enable` cifra espacios,
  originales y base global. En una instalación cifrada antes de este ADR, volver a ejecutar
  `nexo encryption enable` (con NEXO detenido) cifra solo la base global y conserva la clave
  de recuperación.
- **CLI**: los comandos que necesitan la base global y la encuentran bloqueada responden
  «ejecuta `nexo unlock` o inicia sesión».
- **Copias**: la base global va en la copia con su propio cifrado, dentro del flujo cifrado
  de la copia.

## Alternativas

- **Mantener una tabla de usuarios en claro y cifrar el resto**: los *hashes* y los nombres de
  usuario seguirían a la vista y el modelo tendría dos bases globales. Se descarta.
- **Pedir una frase de desbloqueo antes del inicio de sesión**: supone dos secretos para el
  mismo usuario. Ya se descartó en el ADR 0017.

## Consecuencias

- Con NEXO bloqueado no se puede crear un usuario (`nexo user create`). Primero hay que
  desbloquear.
- Un usuario sin acceso a la clave de datos no puede iniciar sesión mientras NEXO está
  bloqueado. Puede hacerlo cuando otro usuario con acceso lo ha desbloqueado, y conviene
  darle acceso con `nexo encryption add-user`.
- Quedan en claro `keyring.json` (que contiene los nombres de usuario en las etiquetas de
  las envolturas) y `login-attempts.json` (*hashes* de nombres de usuario y horas de los
  intentos). No contienen datos de clientes.
- El cifrado sigue siendo tan fuerte como la contraseña de acceso (ADR 0017).
